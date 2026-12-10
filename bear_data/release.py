"""Build downloadable JSON and portable SQLite data packs."""

import hashlib
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from . import APPLICATION_ID, MANIFEST_VERSION, SCHEMA_VERSION
from .core import LAYERS, ROOT, date_bounds, fingerprint, json_bytes, read_json, scope_id
from .dataset import read_snapshot, subset, validate_snapshot
from .manifest import validate_manifest


def stored_json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


def pick(row, fields):
    return {key: row[key] for key in fields.split()}


def insert(connection, table, rows):
    for row in rows:
        names = ", ".join(row)
        markers = ", ".join("?" for _ in row)
        connection.execute(f"INSERT INTO {table} ({names}) VALUES ({markers})", tuple(row.values()))


def activity_row(activity, mobile=False):
    start, end = date_bounds(activity["when"])
    loc = activity["location"]
    record = activity
    if mobile:
        record = {
            **pick(activity, "when bear_count human_injury"),
            "location": {"name_normalized": loc["name_normalized"] or activity["original"].get("municipality")},
        }
    return {
        **pick(activity, "id layer source_id event_type species_code status duplicate_of"),
        **pick(loc, "prefecture_code municipality_code latitude longitude uncertainty_m"),
        "date_start": start,
        "date_end": end,
        "date_precision": activity["when"]["precision"],
        "location_precision": loc["precision"],
        "record_json": stored_json(record),
    }


def habitat_row(cell, mobile=False):
    points = [point for ring in cell["geometry"]["coordinates"] for point in ring]
    longitude, latitude = zip(*points)
    record = cell
    if mobile:
        record = pick(cell, "id source_id region_code survey_from_year survey_to_year species_code "
                      "grid_id observation geometry resolution_m")
    return {
        **pick(cell, "id source_id region_code survey_from_year survey_to_year species_code grid_id observation"),
        "south": min(latitude), "north": max(latitude),
        "west": min(longitude), "east": max(longitude),
        "record_json": stored_json(record),
    }


def layer_metadata(dataset):
    info = {}
    for layer in LAYERS:
        if layer in {"history", "recent"}:
            records = [r for r in dataset["activities"] if r["layer"] == layer]
        else:
            records = dataset[layer]
        ranges = [r for r in dataset["coverage"] if r["layer"] == layer]
        info[layer] = {
            "content_sha256": fingerprint({"records": records, "coverage": ranges}),
            "record_count": len(records),
            "covered_through": max((r["ends_on"] for r in ranges if r["status"] != "gap"), default=None),
            "coverage_checked_on": max((r["checked_on"] for r in ranges), default=None),
            "coverage_statuses": sorted({r["status"] for r in ranges}),
        }
    return info


def write_sqlite(path, dataset, layers, *, mobile=False):
    release = dataset["release"]
    schema = (ROOT / "schemas/sqlite-v2.sql").read_text(encoding="utf-8")
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("PRAGMA page_size = 16384")
        conn.execute(f"PRAGMA application_id = {APPLICATION_ID}")
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        conn.executescript(schema)
        with conn:
            metadata = {
                "schema_version": str(SCHEMA_VERSION),
                "release_version": release["version"],
                "release_sequence": str(release["sequence"]),
                "release_profile": release["profile"],
                "released_at": release["released_at"],
                "scope_id": scope_id(dataset["scope"]),
                "layers_json": stored_json(layers),
            }
            if mobile:
                metadata["distribution"] = "mobile_snapshot"
            conn.executemany("INSERT INTO metadata VALUES (?, ?)", metadata.items())
            index_order = sorted(dataset["regions"], key=lambda row: (row["code"] != "JP", len(row["code"]), row["code"]))
            insert(conn, "regions", index_order)
            insert(conn, "sources", (
                {
                    **pick(s, "id organization_raw title_raw region_code url reuse license_id license_url attribution"),
                    "record_json": stored_json(s),
                } for s in dataset["sources"]
            ))
            insert(conn, "coverage", (
                {
                    **pick(r, "id layer source_id region_code starts_on ends_on status checked_on note"),
                    "event_types_json": stored_json(r["event_types"]),
                } for r in dataset["coverage"]
            ))
            insert(conn, "activities", (activity_row(r, mobile) for r in dataset["activities"]))
            insert(conn, "habitat", (habitat_row(r, mobile) for r in dataset["habitat"]))
            insert(conn, "alerts", (
                {
                    **pick(r, "id source_id status effective_from expires_on revoked_on"),
                    "checked_on": r["review"]["checked_on"], "record_json": stored_json(r),
                } for r in dataset["alerts"]
            ))
            insert(conn, "alert_regions", (
                {"alert_id": row["id"], "region_code": code}
                for row in dataset["alerts"] for code in row["region_codes"]
            ))
            insert(conn, "translations", dataset["translations"])
        conn.execute("VACUUM")
        if conn.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise ValueError("SQLite integrity check failed")
        if conn.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise ValueError("SQLite foreign key check failed")


def describe_file(path):
    with path.open("rb") as stream:
        return {"file": path.name, "bytes": path.stat().st_size, "sha256": hashlib.file_digest(stream, "sha256").hexdigest()}


def build_pack(dataset, directory):
    validate_snapshot(dataset)
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    release = dataset["release"]
    identifier = scope_id(dataset["scope"])
    basename = f"japan-bear-data-{release['version']}-{identifier}"
    manifest_name = "manifest.json" if identifier == "jp" else f"manifest-{identifier}.json"
    layers = layer_metadata(dataset)
    with TemporaryDirectory(dir=directory) as staging:
        staging = Path(staging)
        exchange = staging / f"{basename}.json"
        exchange.write_bytes(json_bytes(dataset))
        database = staging / f"{basename}.sqlite"
        write_sqlite(database, dataset, layers)
        manifest = {
            "manifest_version": MANIFEST_VERSION,
            "schema_version": SCHEMA_VERSION,
            "release": release,
            "scope": dataset["scope"],
            "scope_id": identifier,
            "distribution": "snapshot",
            "counts": {layer: info["record_count"] for layer, info in layers.items()},
            "layers": layers,
            "coverage": dataset["coverage"],
            "quality_note": (
                "Verified official or licensed source snapshots with explicit coverage gaps, "
                "row exclusions, and location precision. Coverage describes published files, "
                "not complete wildlife detection."
            ),
            "sources": [
                pick(s, "id organization_raw title_raw url license_id license_url terms_url attribution")
                for s in dataset["sources"] if s["reuse"] == "allowed"
            ],
            "assets": {"exchange": describe_file(exchange), "sqlite": describe_file(database)},
        }
        validate_manifest(manifest)
        manifest_path = staging / manifest_name
        manifest_path.write_bytes(json_bytes(manifest))
        for path in (database, exchange, manifest_path):
            os.replace(path, directory / path.name)
    return directory / manifest_name


def build_release(directory, expected_tag=None):
    from .mobile import build_mobile_pack

    dataset = read_snapshot()
    tag = f"v{dataset['release']['version']}"
    if expected_tag is not None and expected_tag != tag:
        raise ValueError(f"release metadata expects {tag}, received tag {expected_tag}")
    locations = {r["region_code"][:2] for r in dataset["coverage"] if r["region_code"] != "JP" and r["status"] != "gap"}
    layers = sorted({r["layer"] for r in dataset["coverage"]})
    scopes = [(None, "all"), *[(code, "all") for code in sorted(locations)], *[(None, layer) for layer in layers]]
    manifests = [build_pack(subset(dataset, prefecture, layer), directory) for prefecture, layer in scopes]
    return [*manifests, build_mobile_pack(subset(dataset, None, "all"), directory)]


def verify_pack(manifest_path):
    from .consumer import open_snapshot, verify_database

    manifest_path = Path(manifest_path)
    manifest = read_json(manifest_path)
    if isinstance(manifest, dict) and manifest.get("distribution") == "mobile_snapshot":
        from .mobile import verify_mobile_pack
        return verify_mobile_pack(manifest_path, manifest)
    validate_manifest(manifest)
    files = {kind: manifest_path.parent / data["file"] for kind, data in manifest["assets"].items()}
    for kind, path in files.items():
        if describe_file(path) != manifest["assets"][kind]:
            raise ValueError(f"{kind} asset differs from manifest")
    dataset = read_json(files["exchange"])
    validate_snapshot(dataset)
    if dataset["release"] != manifest["release"] or dataset["scope"] != manifest["scope"]:
        raise ValueError("exchange metadata differs from manifest")
    if layer_metadata(dataset) != manifest["layers"] or dataset["coverage"] != manifest["coverage"]:
        raise ValueError("exchange layer metadata or coverage differs from manifest")
    verify_database(files["sqlite"], manifest)
    with closing(open_snapshot(files["sqlite"])) as conn:
        for table in ("activities", "habitat", "alerts"):
            rows = [r["record_json"] for r in conn.execute(
                f"SELECT record_json FROM {table} ORDER BY id",
            )]
            expected = sorted(dataset[table], key=lambda row: row["id"])
            if [json.loads(row) for row in rows] != expected:
                raise ValueError(f"SQLite {table} content differs from exchange")
    return {"valid": True, "scope_id": manifest["scope_id"], "version": manifest["release"]["version"],
            "counts": manifest["counts"]}
