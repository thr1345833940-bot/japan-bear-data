"""Repository and consumer contract regression tests, offline by default."""

import csv
import gzip
import io
import json
import sqlite3
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from copy import deepcopy
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

from jsonschema import Draft202012Validator

from bear_data.adapters import parse_activities
from bear_data.consumer import active_database, install, open_snapshot, rollback
from bear_data.core import ROOT, date_bounds, json_bytes, read_json
from bear_data.dataset import SCHEMA, read_snapshot, subset, validate_snapshot
from bear_data.mobile import build_mobile_pack
from bear_data.query import alert_status, coverage_state, localized, matching_distance, query_reports
from bear_data.release import build_pack, describe_file, verify_pack
from bear_data.sync import stage_updates


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@contextmanager
def serve(directory):
    handler = partial(QuietHandler, directory=str(directory))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


def csv_bytes(rows):
    out = io.StringIO(newline="")
    csv.writer(out).writerows(rows)
    return out.getvalue().encode("utf-8")


class DataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dataset = read_snapshot()

    def test_mobile_pack_keeps_report_statistics_and_grid_geometry(self):
        with TemporaryDirectory() as temp:
            directory = Path(temp)
            manifest_path = build_mobile_pack(subset(self.dataset, None, "all"), directory)
            manifest = read_json(manifest_path)
            self.assertEqual({s["id"] for s in manifest["sources"]},
                             {s["id"] for s in self.dataset["sources"] if s["reuse"] == "allowed"})
            self.assertEqual(verify_pack(manifest_path)["counts"], {
                "history": 9217, "recent": 17457, "habitat": 9355, "alerts": 0,
            })
            compressed = directory / manifest["assets"]["sqlite_gzip"]["file"]
            database = directory / manifest["assets"]["sqlite"]["file"]
            database.write_bytes(gzip.decompress(compressed.read_bytes()))
            with closing(open_snapshot(database)) as db:
                reports = {r["id"]: r for r in db.execute("SELECT * FROM activities")}
                for original in self.dataset["activities"]:
                    detail = reports[original["id"]]
                    display = json.loads(detail["record_json"])
                    self.assertEqual(set(display), {"when", "location", "bear_count", "human_injury"})
                    self.assertEqual(display["when"], original["when"])
                    self.assertEqual(display["bear_count"], original["bear_count"])
                    self.assertEqual((detail["date_start"], detail["date_end"]), date_bounds(original["when"]))
                    for field in ("latitude", "longitude", "uncertainty_m", "prefecture_code", "municipality_code"):
                        self.assertEqual(detail[field], original["location"][field])
                grids = {r["id"]: json.loads(r["record_json"]) for r in db.execute("SELECT id,record_json FROM habitat")}
                for original in self.dataset["habitat"]:
                    self.assertEqual(grids[original["id"]]["geometry"], original["geometry"])
            with compressed.open("ab") as stream:
                stream.write(b"corrupt")
            with self.assertRaisesRegex(ValueError, "mobile gzip"):
                verify_pack(manifest_path)

    def test_schema_and_reviewed_snapshot(self):
        Draft202012Validator.check_schema(read_json(SCHEMA))
        validate_snapshot(self.dataset)
        self.assertEqual(len(self.dataset["activities"]), 26674)
        self.assertEqual(len(self.dataset["habitat"]), 9355)
        self.assertEqual(self.dataset["alerts"], [])
        self.assertEqual({r["review"]["status"] for r in self.dataset["activities"]}, {"source_verified"})

    def test_source_counts_and_quarantine_are_explicit(self):
        counts = {}
        for row in self.dataset["activities"]:
            counts[row["source_id"]] = counts.get(row["source_id"], 0) + 1
        self.assertEqual(counts, {
            "yamanashi.pref.sightings": 1638,
            "nagaoka.city.bear": 166,
            "tokyo.metro.sightings": 996,
            "saitama.pref.sightings": 457,
            "akita.pref.kumadas": 23417,
        })
        fy2025 = next(r for r in read_json(ROOT / "data/inputs.json")
                      if r["source_id"] == "yamanashi.pref.sightings" and r["resource_id"] == "fy2025")
        self.assertEqual(len(fy2025["excluded_rows"]), 6)
        self.assertTrue(all(row["source_row_sha256"] for row in fy2025["excluded_rows"]))

    def test_saitama_raw_time_accuracy_and_source_locator(self):
        row = next(r for r in self.dataset["activities"] if r["source_locator"] == "PostId=41425")
        self.assertEqual(row["source_report_id"], "1")
        self.assertEqual(row["location"]["municipality_code"], "11327")
        self.assertEqual(row["location"]["precision"], "approximate")
        self.assertEqual(row["when"], {"precision": "date", "value": "2024-04-11", "end": None})
        self.assertEqual(row["original"]["time_accuracy"], "unknown")
        self.assertEqual(row["original"]["external_source_id"], "1")

    def test_akita_snapshot_preserves_report_semantics_and_quarantines_conflict(self):
        row = next(r for r in self.dataset["activities"] if r["source_id"] == "akita.pref.kumadas"
                   and r["source_report_id"] == "28265")
        self.assertEqual(row["layer"], "recent")
        self.assertEqual(row["event_type"], "sighting")
        self.assertEqual(row["when"], {"precision": "datetime", "value": "2026-11-30T16:15+09:00", "end": None})
        self.assertEqual(row["location"]["municipality_code"], "05215")
        self.assertEqual(row["location"]["precision"], "approximate")
        self.assertEqual(row["original"]["sex_raw"], "不明")
        self.assertEqual(row["original"]["group_status_raw"], "単独")
        self.assertEqual(row["original"]["animal_count_raw"], "1")
        self.assertEqual(row["original"]["coordinates"]["latitude"], "39.66085021")
        self.assertEqual(row["bear_count"], 1)
        self.assertEqual(sum(r["source_id"] == "akita.pref.kumadas" and r["layer"] == "history"
                             for r in self.dataset["activities"]), 6344)
        self.assertEqual(sum(r["source_id"] == "akita.pref.kumadas" and r["layer"] == "recent"
                             for r in self.dataset["activities"]), 17073)
        source_input = next(r for r in read_json(ROOT / "data/inputs.json")
                            if r["source_id"] == "akita.pref.kumadas")
        self.assertEqual(len(source_input["excluded_rows"]), 1)
        self.assertEqual(source_input["excluded_rows"][0]["locators"], ["出没情報ID=1540"])

    def test_source_era_converts_fiscal_year_without_inventing_time(self):
        record = next(r for r in self.dataset["activities"] if r["source_id"] == "nagaoka.city.bear"
                      and r["resource_id"] == "fy2015" and r["source_report_id"] == "70")
        self.assertEqual(record["when"], {"precision": "date", "value": "2016-02-27", "end": None})
        self.assertIsNone(record["original"]["time"])
        self.assertEqual(record["event_type"], "tracks")

    def test_source_approximate_time_and_coordinates(self):
        record = next(r for r in self.dataset["activities"] if r["source_locator"] == "No.=304"
                      and r["resource_id"] == "fy2026")
        self.assertEqual(record["when"]["precision"], "date")
        self.assertEqual(record["original"]["time"], "未明")
        self.assertEqual(record["location"]["precision"], "approximate")
        self.assertIsNone(record["location"]["uncertainty_m"])
        self.assertEqual(record["source_report_id"], "304")

    def test_temporal_bounds(self):
        for precision, value, end, expected in [
            ("month", "2024-02", None, ("2024-02-01", "2024-02-29")),
            ("year", "2024", None, ("2024-01-01", "2024-12-31")),
            ("range", "2015-01-01", "2015-03-01", ("2015-01-01", "2015-03-01")),
            ("datetime", "2026-10-30T18:00:00Z", None, ("2026-10-31", "2026-10-31")),
            ("unknown", None, None, (None, None)),
        ]:
            with self.subTest(precision=precision):
                self.assertEqual(date_bounds({"precision": precision, "value": value, "end": end}), expected)
        with self.assertRaises(ValueError):
            date_bounds({"precision": "date", "value": "20260203", "end": None})

    def test_semantic_validation_rejects_unreviewed_record(self):
        dataset = deepcopy(self.dataset)
        dataset["activities"][0]["review"]["status"] = "rules_checked"
        with self.assertRaisesRegex(ValueError, "original source review"):
            validate_snapshot(dataset)

    def test_invalid_coordinates_and_admin_codes(self):
        for patch in [{"latitude": 91}, {"longitude": float("nan")},
                      {"municipality_code": "19429"}, {"precision": "municipality"}]:
            with self.subTest(patch=patch):
                dataset = deepcopy(self.dataset)
                dataset["activities"][0]["location"].update(patch)
                with self.assertRaises(ValueError):
                    validate_snapshot(dataset)

    def test_duplicate_and_revision_validation(self):
        dataset = deepcopy(self.dataset)
        record, target = dataset["activities"][:2]
        record.update(status="duplicate", duplicate_of=target["id"], revision=2, modified_on="2026-11-30")
        record["revisions"] = [{
            "number": 2, "changed_on": "2026-11-30", "reason": "test fixture",
            "evidence_url": record["source_url"], "previous_row_sha256": record["source_row_sha256"],
        }]
        validate_snapshot(dataset)
        record["duplicate_of"] = record["id"]
        with self.assertRaisesRegex(ValueError, "different active canonical"):
            validate_snapshot(dataset)
        record["duplicate_of"] = target["id"]
        record["revisions"] = []
        with self.assertRaisesRegex(ValueError, "revision"):
            validate_snapshot(dataset)

    def test_duplicate_source_rows_are_detected_without_geographic_merge(self):
        options = next(r for r in read_json(ROOT / "data/inputs.json") if r["sync"])
        source = next(s for s in self.dataset["sources"] if s["id"] == options["source_id"])
        resource = source["resources"][0]
        excerpt = (ROOT / options["file"]).read_text()
        rows = list(csv.reader(io.StringIO(excerpt)))
        duplicate = rows[1][:]
        exact, issues = parse_activities(csv_bytes([*rows, duplicate]), source, resource, options, self.dataset["regions"])
        self.assertEqual(len(exact), 315)
        self.assertEqual(issues[0]["reason"], "identical source rows")
        conflicting = duplicate.copy()
        conflicting[7] += " fixture"
        accepted, issues = parse_activities(csv_bytes([*rows, conflicting]), source, resource, options, self.dataset["regions"])
        self.assertEqual(len(accepted), 316)
        self.assertEqual(issues, [])
        self.assertEqual(len([r for r in exact if r["when"]["value"].startswith("2026-04-12")]), 2)

    def test_staging_reports_new_revision_and_missing_rows_without_publishing(self):
        options = next(r for r in read_json(ROOT / "data/inputs.json") if r["sync"])
        rows = list(csv.reader(io.StringIO((ROOT / options["file"]).read_text())))
        new = rows.pop(2)
        new[0] = "1234"
        new[3] = "11:45"
        rows[1][7] += " fixture revision"
        rows.append(new)
        with TemporaryDirectory() as staging:
            path = Path(staging) / "new.csv"
            path.write_bytes(csv_bytes(rows))
            outcome = stage_updates(staging, path, options["source_id"])
            proposed = read_json(Path(staging) / "review-candidates.json")
        self.assertEqual(outcome["added"], 1)
        self.assertEqual(outcome["possible_revisions"], 1)
        self.assertEqual(outcome["missing_from_source"], 1)
        self.assertEqual(outcome["unchanged"], 382)
        self.assertEqual(outcome["resources"], 2)
        self.assertEqual(proposed["added"][0]["review"]["status"], "normalized")
        self.assertEqual(self.dataset, read_snapshot())


class PackTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        full_dataset = read_snapshot()
        if self._testMethodName == "test_full_manifest_and_offline_queries":
            self.dataset = full_dataset
        else:
            # Most installer/query tests need only a small real recent slice;
            # the full nationwide snapshot is separately built and checked above.
            self.dataset = deepcopy(full_dataset)
            self.dataset["activities"] = [
                row for row in full_dataset["activities"]
                if row["source_id"] == "yamanashi.pref.sightings" and row["layer"] == "recent"
            ]
            self.dataset["habitat"] = [
                row for row in full_dataset["habitat"] if row["grid_id"] == "5338431"
            ]
        self.v1 = build_pack(self.dataset, self.root / "v1")
        self.cache = self.root / "cache"

    def second_release(self):
        carried = deepcopy(self.dataset)
        carried["release"].update(version="0.3.1", sequence=4)
        activity = next(r for r in carried["activities"] if r["source_locator"] == "No.=4")
        activity.update(status="withdrawn", revision=2, modified_on="2026-11-30")
        activity["revisions"] = [{
            "number": 2, "changed_on": "2026-11-30", "reason": "Test-only withdrawal",
            "evidence_url": activity["source_url"], "previous_row_sha256": activity["source_row_sha256"],
        }]
        return build_pack(carried, self.root / "v2")

    def test_full_manifest_and_offline_queries(self):
        self.assertEqual(verify_pack(self.v1)["counts"], {"history": 9217, "recent": 17457, "habitat": 9355, "alerts": 0})
        path = install(self.v1, self.cache)
        with closing(open_snapshot(path)) as db:
            history = query_reports(db, "2014-01-01", "2016-12-31", "15202")
            self.assertEqual(len(history["reports"]), 166)
            self.assertEqual(history["coverage"]["status"], "incomplete")
            uncovered = query_reports(db, "2026-04-01", "2026-11-30", "13")
            self.assertGreater(len(uncovered["reports"]), 0)
            self.assertEqual(uncovered["coverage"]["status"], "incomplete")
            month_reports = query_reports(db, "2026-11-01", "2026-11-30", "19")
            self.assertEqual(len(month_reports["reports"]), 76)
            self.assertEqual(month_reports["coverage"]["status"], "incomplete")
            month_gap = query_reports(db, "2026-12-01", "2026-12-03", "19")
            self.assertEqual(month_gap["alert_result"]["status"], "unknown")

    def test_approximate_and_area_only_are_distinct(self):
        dataset = deepcopy(self.dataset)
        sample = [r for r in dataset["activities"] if r["source_locator"] in {"No.=4", "No.=5"}]
        point = sample[0]["location"]
        center = point["latitude"], point["longitude"]
        sample[1]["location"].update(precision="municipality", method="publisher_text", latitude=None, longitude=None)
        manifest = build_pack(dataset, self.root / "reference")
        path = install(manifest, self.cache)
        with closing(open_snapshot(path)) as db:
            area = query_reports(db, "2026-04-12", "2026-04-12", "19364")
            near = query_reports(db, "2026-04-12", "2026-04-12", center=center, radius_km=3, accuracy_m=200)
            self.assertEqual(len(area["reports"]), 2)
            self.assertEqual(len(near["reports"]), 1)
            self.assertEqual(near["reports"][0]["spatial_match"], {"status": "approximate_unknown_error", "range_m": None})

    def test_accuracy_bounds(self):
        point = {"latitude": 35.71, "longitude": 138.4, "uncertainty_m": 500}
        center = (35.7, 138.4)
        self.assertEqual(matching_distance(center, 2000, 100, point)["status"], "within_radius")
        self.assertEqual(matching_distance(center, 1000, 100, point)["status"], "overlaps_radius")
        self.assertIsNone(matching_distance(center, 100, 100, point))

    def test_habitat_grid_and_localized_fallback(self):
        with closing(open_snapshot(install(self.v1, self.cache))) as db:
            report = query_reports(db, "2026-04-01", "2026-10-31", "19",
                                   center=(35.68, 138.42), radius_km=5, accuracy_m=25)
            self.assertIn("5338431", [r["grid_id"] for r in report["habitat_at_coordinate"]])
            self.assertEqual(localized(db, "region", "15202", "zh-CN")["text"], "长冈市")
            self.assertEqual(localized(db, "species", "bear_unspecified", "fr-FR")["locale"], "ja")
            self.assertEqual(localized(db, "activity", "no-translation", "en", "大原野")["text"], "大原野")

    def test_region_and_layer_packages(self):
        scoped = build_pack(subset(self.dataset, "19", "recent"), self.root / "scoped")
        self.assertEqual(verify_pack(scoped)["scope_id"], "jp19-recent")
        with self.assertRaisesRegex(ValueError, "scope"):
            install(scoped, self.cache)
        install(scoped, self.cache, expected_scope="jp19-recent")
        with self.assertRaisesRegex(ValueError, "no database installed for jp"):
            active_database(self.cache)
        with closing(open_snapshot(active_database(self.cache, "jp19-recent"))) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM habitat").fetchone()[0], 0)

    def test_http_download_update_corruption_and_rollback(self):
        v2 = self.second_release()
        with serve(self.root) as url:
            initial = install(url + "/v1/manifest.json", self.cache, allow_loopback=True)
            updated = install(url + "/v2/manifest.json", self.cache, allow_loopback=True)
            self.assertNotEqual(initial, updated)
            self.assertEqual(active_database(self.cache), updated)
            with closing(open_snapshot(updated)) as db:
                day = query_reports(db, "2026-04-12", "2026-04-12", "19364")
                self.assertEqual(len(day["reports"]), 1)
            manifest = read_json(v2)
            asset = v2.parent / manifest["assets"]["sqlite"]["file"]
            payload = asset.read_bytes()
            asset.write_bytes(payload[:-1] + bytes([payload[-1] ^ 1]))
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                install(url + "/v2/manifest.json", self.cache, allow_loopback=True)
            self.assertEqual(active_database(self.cache), updated)
        self.assertEqual(rollback(self.cache), initial)
        self.assertEqual(active_database(self.cache), initial)
        with closing(open_snapshot(initial)) as db:
            day = query_reports(db, "2026-04-12", "2026-04-12", "19364")
            self.assertEqual(len(day["reports"]), 2)
        with self.assertRaisesRegex(ValueError, "older"):
            install(self.v1, self.cache)

    def test_invalid_sqlite_schema_with_matching_hash_keeps_previous_package(self):
        installed = install(self.v1, self.cache)
        v2 = self.second_release()
        manifest = read_json(v2)
        asset = v2.parent / manifest["assets"]["sqlite"]["file"]
        with closing(sqlite3.connect(asset)) as db:
            db.execute("PRAGMA user_version = 999")
        manifest["assets"]["sqlite"] = describe_file(asset)
        v2.write_bytes(json_bytes(manifest))
        with self.assertRaisesRegex(ValueError, "incompatible SQLite schema"):
            install(v2, self.cache)
        self.assertEqual(active_database(self.cache), installed)

    def test_incompatible_manifest_fails_before_install(self):
        manifest = read_json(self.v1)
        manifest["schema_version"] += 1
        self.v1.write_bytes(json_bytes(manifest))
        with self.assertRaisesRegex(ValueError, "unsupported schema_version"):
            install(self.v1, self.cache)
        self.assertFalse((self.cache / "catalog.sqlite").exists())

    def test_retries_and_concurrent_installs_keep_a_single_active_package(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            paths = list(pool.map(lambda _: install(self.v1, self.cache), range(4)))
        self.assertEqual(len(set(paths)), 1)
        self.assertEqual(active_database(self.cache), paths[0])

    def test_explicit_complete_coverage_and_alert_freshness(self):
        data = deepcopy(self.dataset)
        source = next(s for s in data["sources"] if s["id"] == "yamanashi.pref.sightings")
        scope = {
            "id": "fixture.alert.coverage", "layer": "alerts", "source_id": source["id"], "region_code": "19",
            "starts_on": "2026-11-29", "ends_on": "2026-12-03", "status": "complete",
            "checked_on": "2026-11-30", "note": "Test-only fixture",
            "event_types": [],
        }
        data["coverage"].append(scope)
        data["alerts"] = [{
            "id": "fixture.alert", "source_id": source["id"], "resource_id": source["resources"][0]["id"],
            "source_url": source["resources"][0]["url"], "source_locator": "fixture", "issued_on": "2026-11-29",
            "effective_from": "2026-11-30", "expires_on": "2026-12-10", "revoked_on": None,
            "status": "active", "region_codes": ["19"], "title_raw": "Test-only fixture", "description_raw": None,
            "language": "ja", "review": {"status": "source_verified", "checked_on": "2026-11-30",
                                         "evidence_urls": [source["url"]]},
        }]
        manifest = build_pack(data, self.root / "alerts")
        with closing(open_snapshot(install(manifest, self.cache))) as db:
            self.assertEqual(coverage_state(db, "19364", "2026-11-30", "2026-11-30", ("alerts",))["status"], "covered")
            self.assertEqual(alert_status(db, "19364", "2026-11-30")["status"], "reported_active")
            self.assertEqual(alert_status(db, "19", "2026-12-03")["status"], "stale")
            self.assertEqual(alert_status(db, "13", "2026-11-30")["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
