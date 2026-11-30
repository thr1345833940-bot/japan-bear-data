"""Compare the latest public Yamanashi CSV with the reviewed release."""

from pathlib import Path

from . import SCHEMA_VERSION
from .adapters import parse_activities
from .core import ROOT, digest, json_bytes, now_utc, read_json
from .dataset import read_snapshot
from .transport import fetch_bytes

MAX_UPSTREAM_BYTES = 4 * 1024 * 1024


def stage_updates(out_dir, input_file=None):
    snapshot = read_snapshot()
    options = next(row for row in read_json(ROOT / "data/inputs.json") if row["sync"])
    source = next(s for s in snapshot["sources"] if s["id"] == options["source_id"])
    resource = next(r for r in source["resources"] if r["id"] == options["resource_id"])
    raw = Path(input_file).read_bytes() if input_file else fetch_bytes(resource["url"], MAX_UPSTREAM_BYTES)
    if len(raw) > MAX_UPSTREAM_BYTES:
        raise ValueError("upstream CSV exceeds limit")
    timestamp = now_utc()
    incoming_resource = dict(resource, collected_at=timestamp, snapshot_sha256=digest(raw))
    records, issues = parse_activities(raw, source, incoming_resource, options, snapshot["regions"])
    if not records:
        raise ValueError("no valid source rows; keep the published dataset and inspect the source")

    reviewed = {
        record["id"]: record for record in snapshot["activities"]
        if record["source_id"] == source["id"] and record["resource_id"] == resource["id"]
    }
    incoming_ids = {record["id"] for record in records}
    report = {
        "schema_version": SCHEMA_VERSION,
        "source_id": source["id"],
        "resource": incoming_resource,
        "compared_to": snapshot["release"]["version"],
        "added": [],
        "possible_revisions": [],
        "missing_from_source": sorted(set(reviewed) - incoming_ids),
        "issues": issues,
        "unchanged": 0,
    }
    for row in records:
        old = reviewed.get(row["id"])
        if old is None:
            report["added"].append(row)
        elif row["source_row_sha256"] != old["source_row_sha256"]:
            report["possible_revisions"].append({
                "id": old["id"], "previous_sha256": old["source_row_sha256"], "candidate": row,
            })
        else:
            report["unchanged"] += 1

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "review-candidates.json").write_bytes(json_bytes(report))
    return {
        "source": source["id"],
        "added": len(report["added"]),
        "possible_revisions": len(report["possible_revisions"]),
        "missing_from_source": len(report["missing_from_source"]),
        "issues": len(issues),
        "unchanged": report["unchanged"],
    }
