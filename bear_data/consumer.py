"""Reference snapshot installer for local and HTTPS integration tests."""

import hashlib
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urljoin

from . import APPLICATION_ID, SCHEMA_VERSION
from .manifest import MAX_MANIFEST_BYTES, validate_manifest
from .transport import fetch_bytes, open_url

TABLES = {"metadata", "regions", "sources", "coverage", "activities", "habitat",
          "alerts", "alert_regions", "translations"}


def manifest_and_asset(location, *, allow_loopback=False):
    network = location.startswith(("https://", "http://"))
    if network:
        payload = fetch_bytes(location, MAX_MANIFEST_BYTES, allow_loopback=allow_loopback)
    else:
        with Path(location).open("rb") as stream:
            payload = stream.read(MAX_MANIFEST_BYTES + 1)
        if len(payload) > MAX_MANIFEST_BYTES:
            raise ValueError("manifest exceeds limit")
    manifest = json.loads(payload)
    validate_manifest(manifest)
    filename = manifest["assets"]["sqlite"]["file"]
    if network:
        stream = open_url(urljoin(location, filename), allow_loopback=allow_loopback)
    else:
        stream = (Path(location).parent / filename).open("rb")
    return manifest, stream


def open_snapshot(path):
    connection = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only = ON")
    connection.execute("PRAGMA trusted_schema = OFF")
    return connection


def verify_database(path, manifest):
    with closing(open_snapshot(path)) as conn:
        if conn.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID:
            raise ValueError("unexpected SQLite application_id")
        if conn.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
            raise ValueError("incompatible SQLite schema")
        if conn.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("damaged SQLite file")
        tables = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if not TABLES <= tables:
            raise ValueError("incomplete SQLite data tables")
        metadata = dict(conn.execute("SELECT key, value FROM metadata"))
        release = manifest["release"]
        required = {
            "schema_version": str(SCHEMA_VERSION), "release_version": release["version"],
            "release_sequence": str(release["sequence"]), "release_profile": release["profile"],
            "released_at": release["released_at"], "scope_id": manifest["scope_id"],
        }
        if any(metadata.get(key) != value for key, value in required.items()):
            raise ValueError("SQLite metadata differs from the manifest")
        for layer in ("history", "recent"):
            count = conn.execute("SELECT COUNT(*) FROM activities WHERE layer = ?", (layer,)).fetchone()[0]
            if count != manifest["counts"][layer]:
                raise ValueError(f"SQLite {layer} count differs from manifest")
        for table in ("habitat", "alerts"):
            count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            if count != manifest["counts"][table]:
                raise ValueError(f"SQLite {table} count differs from manifest")


def stream_asset(stream, target, asset):
    size = 0
    sha256 = hashlib.sha256()
    while chunk := stream.read(min(65536, asset["bytes"] - size + 1)):
        size += len(chunk)
        if size > asset["bytes"]:
            raise ValueError("downloaded SQLite size exceeds manifest")
        sha256.update(chunk)
        target.write(chunk)
    if size != asset["bytes"] or sha256.hexdigest() != asset["sha256"]:
        raise ValueError("downloaded SQLite size or SHA-256 differs from manifest")
    target.flush()
    os.fsync(target.fileno())


def ensure_state(conn):
    conn.executescript("""
        PRAGMA foreign_keys = ON;
        CREATE TABLE IF NOT EXISTS installed (
            scope TEXT NOT NULL,
            sequence INTEGER NOT NULL,
            version TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            PRIMARY KEY (scope, sequence),
            UNIQUE (scope, version)
        );
        CREATE TABLE IF NOT EXISTS selected (
            scope TEXT PRIMARY KEY,
            sequence INTEGER NOT NULL,
            FOREIGN KEY (scope, sequence) REFERENCES installed (scope, sequence)
        );
    """)


def remember_file(cache, staged, manifest):
    asset = manifest["assets"]["sqlite"]
    sha256 = asset["sha256"]
    release, scope = manifest["release"], manifest["scope_id"]
    sequence, version = release["sequence"], release["version"]
    path = cache / "assets" / (sha256 + ".sqlite")
    with closing(sqlite3.connect(cache / "catalog.sqlite", timeout=15)) as conn, conn:
        ensure_state(conn)
        conn.execute("BEGIN IMMEDIATE")
        highest = conn.execute(
            "SELECT sequence, version, sha256 FROM installed WHERE scope = ? ORDER BY sequence DESC LIMIT 1", (scope,),
        ).fetchone()
        if highest and sequence < highest[0]:
            raise ValueError("release is older than the newest already installed")
        if highest and sequence == highest[0] and highest != (sequence, version, sha256):
            raise ValueError("release sequence reused for different content")
        if highest and sequence > highest[0]:
            version_key = tuple(map(int, version.split(".")))
            latest_key = tuple(map(int, highest[1].split(".")))
            if version_key <= latest_key:
                raise ValueError("release version must rise with its sequence")
        os.replace(staged, path)
        if hasattr(os, "O_DIRECTORY"):
            descriptor = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
        conn.execute(
            "INSERT INTO installed VALUES (?, ?, ?, ?) ON CONFLICT(scope, sequence) DO NOTHING",
            (scope, sequence, version, sha256),
        )
        conn.execute(
            "INSERT INTO selected VALUES (?, ?) ON CONFLICT(scope) DO UPDATE SET sequence = excluded.sequence",
            (scope, sequence),
        )
    return path


def install(location, cache, *, expected_scope="jp", allow_loopback=False):
    cache = Path(cache)
    assets = cache / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    manifest, stream = manifest_and_asset(str(location), allow_loopback=allow_loopback)
    staged = None
    try:
        with stream:
            if manifest["scope_id"] != expected_scope:
                raise ValueError("unexpected package scope")
            with NamedTemporaryFile(dir=assets, prefix=".download-", delete=False) as file:
                staged = Path(file.name)
                stream_asset(stream, file, manifest["assets"]["sqlite"])
        verify_database(staged, manifest)
        return remember_file(cache, staged, manifest)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


def active_database(cache, scope="jp"):
    cache = Path(cache)
    catalog = cache / "catalog.sqlite"
    if not catalog.is_file():
        raise ValueError("no database installed")
    with closing(sqlite3.connect(catalog.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        current = conn.execute(
            """SELECT installed.sha256
               FROM selected JOIN installed USING (scope, sequence)
               WHERE selected.scope = ?""", (scope,),
        ).fetchone()
    if current is None:
        raise ValueError(f"no database installed for {scope}")
    path = cache / "assets" / (current[0] + ".sqlite")
    if not path.is_file():
        raise ValueError(f"cached SQLite file unavailable for {scope}")
    return path


def rollback(cache, scope="jp"):
    cache = Path(cache)
    catalog = cache / "catalog.sqlite"
    if not catalog.is_file():
        raise ValueError("no database installed")
    with closing(sqlite3.connect(catalog, timeout=15)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        earlier = conn.execute(
            """SELECT installed.sequence, installed.sha256
               FROM installed JOIN selected USING (scope)
               WHERE installed.scope = ? AND installed.sequence < selected.sequence
               ORDER BY installed.sequence DESC LIMIT 1""", (scope,),
        ).fetchone()
        if earlier is None:
            raise ValueError("no earlier verified snapshot")
        path = cache / "assets" / (earlier[1] + ".sqlite")
        if not path.is_file():
            raise ValueError("earlier snapshot file is unavailable")
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != earlier[1]:
                raise ValueError("earlier snapshot file is damaged")
        conn.execute("UPDATE selected SET sequence = ? WHERE scope = ?", (earlier[0], scope))
    return path
