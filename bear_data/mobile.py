"""Build and verify the compressed Android snapshot."""

import gzip
import os
import shutil
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from . import MANIFEST_VERSION, SCHEMA_VERSION
from .consumer import open_snapshot, stream_asset, verify_database
from .core import json_bytes, read_json
from .dataset import validate_snapshot
from .manifest import validate_manifest
from .release import describe_file, layer_metadata, pick, write_sqlite


def build_mobile_pack(dataset, directory):
    validate_snapshot(dataset)
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    release = dataset["release"]
    layers = layer_metadata(dataset)
    name = f"japan-bear-data-{release['version']}-jp-mobile.sqlite"
    with TemporaryDirectory(dir=directory) as temp:
        staging = Path(temp)
        database = staging / name
        compressed = staging / (name + ".gz")
        write_sqlite(database, dataset, layers, mobile=True)
        with database.open("rb") as source, compressed.open("wb") as target:
            with gzip.GzipFile(filename="", fileobj=target, mode="wb", compresslevel=6, mtime=0) as stream:
                shutil.copyfileobj(source, stream)
        manifest = {
            "manifest_version": MANIFEST_VERSION,
            "schema_version": SCHEMA_VERSION,
            "distribution": "mobile_snapshot",
            "scope": dataset["scope"],
            "scope_id": "jp",
            "release": release,
            "layers": layers,
            "counts": {layer: info["record_count"] for layer, info in layers.items()},
            "sources": [
                pick(source, "id organization_raw title_raw url license_id license_url terms_url attribution")
                for source in dataset["sources"] if source["reuse"] == "allowed"
            ],
            "assets": {"sqlite": describe_file(database), "sqlite_gzip": describe_file(compressed)},
        }
        manifest_path = staging / "manifest-mobile.json"
        manifest_path.write_bytes(json_bytes(manifest))
        verify_mobile_pack(manifest_path, manifest)
        os.replace(compressed, directory / compressed.name)
        os.replace(manifest_path, directory / manifest_path.name)
    return directory / manifest_path.name


def verify_mobile_pack(manifest_path, manifest=None):
    manifest_path = Path(manifest_path)
    manifest = read_json(manifest_path) if manifest is None else manifest
    validate_manifest(manifest, mobile=True)
    assets = manifest["assets"]
    compressed = manifest_path.parent / assets["sqlite_gzip"]["file"]
    if describe_file(compressed) != assets["sqlite_gzip"]:
        raise ValueError("mobile gzip differs from manifest")
    with TemporaryDirectory() as temp:
        database = Path(temp) / assets["sqlite"]["file"]
        with gzip.open(compressed, "rb") as stream, database.open("wb") as target:
            stream_asset(stream, target, assets["sqlite"])
        verify_database(database, manifest)
        with closing(open_snapshot(database)) as conn:
            distribution = conn.execute("SELECT value FROM metadata WHERE key='distribution'").fetchone()
            if distribution is None or distribution[0] != manifest["distribution"]:
                raise ValueError("SQLite distribution differs from manifest")
    return {"valid": True, "scope_id": "jp", "version": manifest["release"]["version"], "counts": manifest["counts"]}
