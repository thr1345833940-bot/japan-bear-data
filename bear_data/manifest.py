"""Consumer manifest checks shared by the builder and update tool."""

import re
from datetime import datetime

from .core import LAYERS, scope_id
from . import MANIFEST_VERSION, SCHEMA_VERSION

MAX_MANIFEST_BYTES = 1024 * 1024
# A national SQLite snapshot with all current official report text is larger
# than 100 MiB. Keep the ceiling bounded while allowing the verified pilot.
MAX_ASSET_BYTES = 256 * 1024 * 1024
MAX_MOBILE_ASSET_BYTES = 100 * 1024 * 1024
FILE_NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,139}")
SHA256 = re.compile(r"[a-f0-9]{64}")
VERSION = re.compile(r"(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}")
PREFECTURE = re.compile(r"(0[1-9]|[1-3][0-9]|4[0-7])")


def require(condition, description):
    if not condition:
        raise ValueError(f"invalid manifest: {description}")


def validate_manifest(manifest, *, mobile=False):
    require(isinstance(manifest, dict), "expected an object")
    for field, version in (("manifest_version", MANIFEST_VERSION), ("schema_version", SCHEMA_VERSION)):
        actual = manifest.get(field)
        require(type(actual) is int and actual == version, f"unsupported {field}")
    require(manifest.get("distribution") == ("mobile_snapshot" if mobile else "snapshot"),
            "unsupported distribution type")
    release = manifest.get("release")
    require(isinstance(release, dict), "missing release")
    version, sequence, timestamp = (release.get(key) for key in ("version", "sequence", "released_at"))
    require(isinstance(version, str) and VERSION.fullmatch(version), "invalid release version")
    require(type(sequence) is int and 0 < sequence < 2**63, "invalid release sequence")
    require(isinstance(timestamp, str) and datetime.fromisoformat(timestamp).utcoffset() is not None,
            "invalid release timestamp")
    require(release.get("profile") in ("pilot", "production"), "unsupported release profile")
    scope = manifest.get("scope")
    require(isinstance(scope, dict) and set(scope) == {"prefecture_code", "layer"}, "missing or malformed scope")
    prefecture = scope["prefecture_code"]
    require(prefecture is None or (isinstance(prefecture, str) and PREFECTURE.fullmatch(prefecture)),
            "invalid prefecture scope")
    require(scope["layer"] in (*LAYERS, "all") and manifest.get("scope_id") == scope_id(scope), "scope ID mismatch")
    assets = manifest.get("assets")
    formats = {"sqlite": ".sqlite", **({"sqlite_gzip": ".sqlite.gz"} if mobile else {"exchange": ".json"})}
    limit = MAX_MOBILE_ASSET_BYTES if mobile else MAX_ASSET_BYTES
    require(isinstance(assets, dict) and set(assets) == set(formats), "missing or malformed assets")
    for kind, suffix in formats.items():
        asset = assets.get(kind)
        require(isinstance(asset, dict), f"missing {kind} asset")
        name, length, digest = (asset.get(key) for key in ("file", "bytes", "sha256"))
        require(isinstance(name, str) and FILE_NAME.fullmatch(name) and name.endswith(suffix), f"invalid {kind} path")
        require(type(length) is int and 0 < length <= limit, f"invalid {kind} size")
        require(isinstance(digest, str) and SHA256.fullmatch(digest), f"invalid {kind} SHA-256")
    if mobile:
        name = f"japan-bear-data-{version}-jp-mobile.sqlite"
        require(manifest["scope_id"] == "jp" and assets["sqlite"]["file"] == name
                and assets["sqlite_gzip"]["file"] == name + ".gz", "invalid national mobile assets")
    counts = manifest.get("counts")
    require(isinstance(counts, dict), "missing record counts")
    for field in ("history", "recent", "habitat", "alerts"):
        value = counts.get(field)
        require(type(value) is int and value >= 0, f"invalid {field} count")
