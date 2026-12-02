"""Compare the latest public Yamanashi CSV with the reviewed release."""

from pathlib import Path

from . import SCHEMA_VERSION
from .adapters import parse_activities
from .core import ROOT, digest, json_bytes, now_utc, read_json
from .dataset import read_snapshot
from .transport import fetch_bytes

MAX_UPSTREAM_BYTES = 8 * 1024 * 1024


def stage_updates(out_dir, input_file=None, source_id=None):
    snapshot = read_snapshot()
    sync_inputs = [row for row in read_json(ROOT / "data/inputs.json")
                   if row["sync"] and (source_id is None or row["source_id"] == source_id)]
    if not sync_inputs:
        raise ValueError("no source feeds are configured for update review")
    resource_reports = []
    for index, options in enumerate(sync_inputs):
        source = next(s for s in snapshot["sources"] if s["id"] == options["source_id"])
        resource = next(r for r in source["resources"] if r["id"] == options["resource_id"])
        # A local replay replaces the first feed; all other feeds use their
        # checked-in snapshots so unit tests remain offline and reproducible.
        if input_file and index == 0:
            raw = Path(input_file).read_bytes()
        elif input_file:
            raw = (ROOT / options["file"]).read_bytes()
        else:
            raw = fetch_bytes(resource["url"], MAX_UPSTREAM_BYTES)
        if len(raw) > MAX_UPSTREAM_BYTES:
            raise ValueError(f"upstream source exceeds limit: {resource['id']}")
        incoming_resource = dict(resource, collected_at=now_utc(), snapshot_sha256=digest(raw))
        records, issues = parse_activities(raw, source, incoming_resource, options, snapshot["regions"])
        if not records:
            raise ValueError(f"no valid rows in {resource['id']}; keep the published dataset and inspect the source")

        reviewed = {
            record["id"]: record for record in snapshot["activities"]
            if record["source_id"] == source["id"] and record["resource_id"] == resource["id"]
        }
        incoming_ids = {record["id"] for record in records}
        report = {
            "source_id": source["id"],
            "resource": incoming_resource,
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
        resource_reports.append(report)

    report = {
        "schema_version": SCHEMA_VERSION,
        "source_id": sorted({row["source_id"] for row in resource_reports}),
        "resources": resource_reports,
        "compared_to": snapshot["release"]["version"],
        "added": [r for feed in resource_reports for r in feed["added"]],
        "possible_revisions": [r for feed in resource_reports for r in feed["possible_revisions"]],
        "missing_from_source": [
            {"resource_id": feed["resource"]["id"], "id": identifier}
            for feed in resource_reports for identifier in feed["missing_from_source"]
        ],
        "issues": [
            {"resource_id": feed["resource"]["id"], **issue}
            for feed in resource_reports for issue in feed["issues"]
        ],
        "unchanged": sum(feed["unchanged"] for feed in resource_reports),
    }

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "review-candidates.json").write_bytes(json_bytes(report))
    return {
        "source": sorted({row["source_id"] for row in resource_reports}),
        "resources": len(resource_reports),
        "added": len(report["added"]),
        "possible_revisions": len(report["possible_revisions"]),
        "missing_from_source": len(report["missing_from_source"]),
        "issues": len(report["issues"]),
        "unchanged": report["unchanged"],
    }
