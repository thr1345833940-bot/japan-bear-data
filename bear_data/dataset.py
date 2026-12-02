"""Assemble reviewed snapshots and check cross-record relationships."""

import math
from copy import deepcopy
from datetime import datetime

from jsonschema import Draft202012Validator

from . import SCHEMA_VERSION
from .adapters import parse_activities, parse_habitat
from .core import (
    JST, LAYERS, RELEASABLE, ROOT, date_bounds, digest,
    event_location_key, parse_day, read_json,
)

SCHEMA = ROOT / "schemas/dataset.schema.json"
EVENT_CODES = set(read_json(SCHEMA)["$defs"]["activity"]["properties"]["event_type"]["enum"])
SPECIES_CODES = set(read_json(SCHEMA)["$defs"]["activity"]["properties"]["species_code"]["enum"])
REVIEW_CODES = set(read_json(SCHEMA)["$defs"]["review"]["properties"]["status"]["enum"])


def index_unique(rows, key, context):
    index = {}
    for row in rows:
        identifier = row[key]
        if identifier in index:
            raise ValueError(f"duplicate {context}: {identifier}")
        index[identifier] = row
    return index


def in_area(code, parent):
    return parent == "JP" or code == parent or (len(parent) == 2 and code.startswith(parent))


def make_translations(labels, sources, regions, coverage, date):
    source_urls = {s["id"]: s["url"] for s in sources}
    provenance = {
        "region": {r["code"]: r["name_url"] for r in regions},
        "source": source_urls,
        "source_organization": source_urls,
        "coverage": {row["id"]: source_urls[row["source_id"]] for row in coverage},
    }
    return [
        {
            "entity_type": kind,
            "entity_id": identifier,
            "locale": locale,
            "text": text,
            "status": "original" if locale == "ja" and kind in {"region", "source", "source_organization"} else "reviewed",
            "provenance": provenance.get(kind, {}).get(identifier, "japan-bear-data editorial terminology"),
            "updated_on": date,
        }
        for kind, entities in sorted(labels.items())
        for identifier, values in sorted(entities.items())
        for locale, text in sorted(values.items())
    ]


def read_snapshot(root=ROOT):
    folder = root / "data"
    source_rows = read_json(folder / "sources.json")
    sources = index_unique(source_rows, "id", "source")
    regions = read_json(folder / "regions.json")
    coverage = read_json(folder / "coverage.json")
    release = read_json(folder / "release.json")
    dataset = {
        "schema_version": SCHEMA_VERSION,
        "release": release,
        "scope": {"prefecture_code": None, "layer": "all"},
        "sources": source_rows,
        "regions": regions,
        "coverage": coverage,
        "activities": [],
        "habitat": [],
        "alerts": read_json(folder / "alerts.json"),
        "translations": make_translations(
            read_json(folder / "labels.json"), source_rows, regions, coverage,
            datetime.fromisoformat(release["released_at"]).astimezone(JST).date().isoformat(),
        ),
    }

    for options in read_json(folder / "inputs.json"):
        source = sources[options["source_id"]]
        resources = index_unique(source["resources"], "id", "resource")
        resource = resources[options["resource_id"]]
        if resource["collected_at"] is not None:
            raise ValueError(f"resource has more than one reviewed input: {source['id']}/{resource['id']}")
        resource.update(collected_at=options["collected_at"], snapshot_sha256=options["upstream_sha256"])
        evidence = (root / options["file"]).read_bytes()
        if digest(evidence) != options["excerpt_sha256"]:
            raise ValueError(f"reviewed excerpt checksum changed: {options['file']}")
        if options["adapter"] == "moe_mesh":
            records = parse_habitat(evidence, source, resource, options)
            dataset["habitat"].extend(records)
        else:
            records, issues = parse_activities(evidence, source, resource, options, regions, reviewed=True)
            expected_exclusions = options.get("excluded_rows", [])
            if issues != expected_exclusions:
                raise ValueError(
                    f"reviewed input issue list changed: {options['file']}: "
                    f"expected {expected_exclusions}, found {issues}"
                )
            dataset["activities"].extend(records)
        if sorted(r["source_locator"] for r in records) != sorted(options["reviewed_locators"]):
            raise ValueError(f"reviewed row list changed: {options['file']}")

    # Source updates, corrections, and duplicate links are explicit reviewed overrides.
    overrides = index_unique(read_json(folder / "activity_overrides.json"), "match_id", "activity override")
    base = index_unique(dataset["activities"], "id", "activity")
    for identifier, patch in overrides.items():
        try:
            base[identifier].update(patch["set"])
        except KeyError as exc:
            raise ValueError(f"override has no source activity: {identifier}") from exc
    for key in ("sources", "coverage", "activities", "habitat", "alerts"):
        dataset[key].sort(key=lambda row: row["id"])
    dataset["regions"].sort(key=lambda row: row["code"])
    return dataset


def subset(dataset, prefecture, layer):
    if prefecture is None and layer == "all":
        return dataset
    if prefecture is not None and not any(region["code"] == prefecture for region in dataset["regions"]):
        raise ValueError(f"unknown prefecture: {prefecture}")
    if layer not in (*LAYERS, "all"):
        raise ValueError(f"unknown layer: {layer}")

    def keep(layer_name, code):
        return (layer == "all" or layer == layer_name) and (prefecture is None or in_area(code, prefecture))

    scoped = deepcopy(dataset)
    scoped["scope"] = {"prefecture_code": prefecture, "layer": layer}
    scoped["activities"] = [r for r in dataset["activities"] if keep(r["layer"], event_location_key(r))]
    ids = {r["id"] for r in scoped["activities"]}
    scoped["activities"] = [r for r in scoped["activities"] if r["duplicate_of"] is None or r["duplicate_of"] in ids]
    scoped["habitat"] = [r for r in dataset["habitat"] if keep("habitat", r["region_code"])]
    scoped["alerts"] = [r for r in dataset["alerts"] if any(keep("alerts", code) for code in r["region_codes"])]
    scoped["coverage"] = [r for r in dataset["coverage"] if keep(r["layer"], r["region_code"])]
    used_sources = {r["source_id"] for key in ("activities", "habitat", "alerts", "coverage") for r in scoped[key]}
    scoped["sources"] = [
        s for s in dataset["sources"]
        if s["id"] in used_sources or (s["reuse"] == "index_only" and (prefecture is None or in_area(s["region_code"], prefecture)))
    ]
    region_codes = {"JP"}
    if prefecture is not None:
        region_codes.add(prefecture)
        region_codes.update(r["code"] for r in dataset["regions"] if in_area(r["code"], prefecture))
    else:
        region_codes.update(r["code"] for r in dataset["regions"])
    region_codes.update(code for r in scoped["alerts"] for code in r["region_codes"])
    region_codes.update(r["region_code"] for r in scoped["sources"])
    region_codes.update(code[:2] for code in list(region_codes) if len(code) == 5)
    scoped["regions"] = [r for r in dataset["regions"] if r["code"] in region_codes]

    targets = translation_targets(scoped)
    scoped["translations"] = [t for t in dataset["translations"] if t["entity_id"] in targets[t["entity_type"]]]
    return scoped


def translation_targets(dataset):
    source_ids = {s["id"] for s in dataset["sources"]}
    return {
        "region": {r["code"] for r in dataset["regions"]},
        "source": source_ids,
        "source_organization": source_ids,
        "coverage": {r["id"] for r in dataset["coverage"]},
        "event_type": EVENT_CODES,
        "species": SPECIES_CODES,
        "review_status": REVIEW_CODES,
        "alert": {r["id"] for r in dataset["alerts"]},
        "activity": {r["id"] for r in dataset["activities"]},
    }


def validate_schema(dataset):
    schema = read_json(SCHEMA)
    validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    error = next(validator.iter_errors(dataset), None)
    if error is not None:
        path = ".".join(map(str, error.absolute_path))
        raise ValueError(f"{path or 'dataset'}: {error.message}")


def validate_location(loc, identifier, regions):
    pref, municipality = loc["prefecture_code"], loc["municipality_code"]
    if pref is not None and pref not in regions:
        raise ValueError(f"{identifier}: unknown prefecture {pref}")
    if municipality is not None and (municipality not in regions or municipality[:2] != pref):
        raise ValueError(f"{identifier}: unknown or mismatched municipality {municipality}")
    point = loc["precision"] in {"exact", "approximate"}
    if any((loc[key] is not None) != point for key in ("latitude", "longitude")):
        raise ValueError(f"{identifier}: point and coordinate precision disagree")
    if point and not all(math.isfinite(loc[key]) for key in ("latitude", "longitude")):
        raise ValueError(f"{identifier}: non-finite point coordinates")
    if loc["uncertainty_m"] is not None and not point:
        raise ValueError(f"{identifier}: uncertainty can only qualify a point")
    if loc["precision"] == "exact" and loc["uncertainty_m"] is None:
        raise ValueError(f"{identifier}: exact point requires a documented uncertainty")
    if point and loc["method"] not in {"publisher_point", "geocoded"}:
        raise ValueError(f"{identifier}: point needs a point method")
    if loc["precision"] == "exact" and loc["method"] != "publisher_point":
        raise ValueError(f"{identifier}: geocoded point cannot be marked exact")
    if (loc["precision"] == "grid") != (loc["grid_id"] is not None):
        raise ValueError(f"{identifier}: grid precision and ID disagree")
    if loc["precision"] == "grid" and loc["method"] != "publisher_grid":
        raise ValueError(f"{identifier}: grid location needs a grid method")
    required = {"prefecture": pref, "municipality": municipality, "place": loc["name_raw"]}
    if loc["precision"] in required and required[loc["precision"]] is None:
        raise ValueError(f"{identifier}: location level requires its corresponding field")


def validate_snapshot(dataset):
    validate_schema(dataset)
    released = datetime.fromisoformat(dataset["release"]["released_at"])
    if released.utcoffset() is None:
        raise ValueError("release timestamp needs an offset")
    release_day = released.astimezone(JST).date().isoformat()
    regions = index_unique(dataset["regions"], "code", "region")
    if "JP" not in regions:
        raise ValueError("missing JP region")
    for code, region in regions.items():
        if code != "JP" and not 1 <= int(code[:2]) <= 47:
            raise ValueError(f"invalid Japan administrative code: {code}")
        expected = None if code == "JP" else "JP" if len(code) == 2 else code[:2]
        if region["parent_code"] != expected or (expected is not None and expected not in regions):
            raise ValueError(f"invalid region hierarchy: {code}")

    scope = dataset["scope"]
    prefecture, layer = scope["prefecture_code"], scope["layer"]
    if prefecture is not None and prefecture not in regions:
        raise ValueError("package scope prefecture is unknown")

    def in_scope(record_layer, code):
        return (layer == "all" or layer == record_layer) and (prefecture is None or in_area(code, prefecture))

    sources = index_unique(dataset["sources"], "id", "source")
    for identifier, source in sources.items():
        if source["region_code"] not in regions or source["reviewed_on"] > release_day:
            raise ValueError(f"{identifier}: invalid region or review date")
        licence = ("license_id", "license_url", "terms_url", "attribution")
        if source["reuse"] == "allowed" and not all(source[key] for key in licence):
            raise ValueError(f"{identifier}: redistributable source needs licence and attribution")
        index_unique(source["resources"], "id", f"{identifier} resource")

    coverage = index_unique(dataset["coverage"], "id", "coverage")
    for identifier, row in coverage.items():
        if row["starts_on"] > row["ends_on"] or row["checked_on"] > release_day:
            raise ValueError(f"{identifier}: invalid coverage dates")
        source = sources.get(row["source_id"])
        if not source or source["reuse"] != "allowed" or row["region_code"] not in regions:
            raise ValueError(f"{identifier}: invalid coverage source or region")
        if not in_scope(row["layer"], row["region_code"]):
            raise ValueError(f"{identifier}: coverage outside package scope")
        if not in_area(row["region_code"], source["region_code"]):
            raise ValueError(f"{identifier}: coverage outside source area")
        if bool(row["event_types"]) != (row["layer"] in {"history", "recent"}):
            raise ValueError(f"{identifier}: activity coverage needs explicit report categories")

    def check_record(record):
        identifier = record["id"]
        source = sources.get(record["source_id"])
        review = record["review"]
        if not source or source["reuse"] != "allowed":
            raise ValueError(f"{identifier}: source cannot be redistributed")
        resources = {r["id"]: r for r in source["resources"]}
        resource = resources.get(record["resource_id"])
        if resource is None or record["source_url"] != resource["url"]:
            raise ValueError(f"{identifier}: source locator resource mismatch")
        if review["status"] not in RELEASABLE or not review["checked_on"] or not review["evidence_urls"]:
            raise ValueError(f"{identifier}: original source review is required")
        if review["checked_on"] > release_day:
            raise ValueError(f"{identifier}: review occurs after release")
        if review["status"] == "cross_checked" and len(review["evidence_urls"]) < 2:
            raise ValueError(f"{identifier}: cross-check needs two source links")
        if "collected_at" in record:
            collected = datetime.fromisoformat(record["collected_at"])
            if collected.utcoffset() is None or collected > released:
                raise ValueError(f"{identifier}: invalid collection timestamp")
            if not resource["snapshot_sha256"]:
                raise ValueError(f"{identifier}: missing source snapshot digest")
        return source

    activities = index_unique(dataset["activities"], "id", "activity")
    for identifier, activity in activities.items():
        source = check_record(activity)
        if identifier != f"{source['id']}:{activity['source_key']}":
            raise ValueError(f"{identifier}: activity ID and source identity disagree")
        validate_location(activity["location"], identifier, regions)
        area = event_location_key(activity)
        if not in_scope(activity["layer"], area):
            raise ValueError(f"{identifier}: activity outside package scope")
        if not in_area(area, source["region_code"]):
            raise ValueError(f"{identifier}: activity outside source region")
        start, end = date_bounds(activity["when"])
        if start is not None and start > release_day:
            raise ValueError(f"{identifier}: future event")
        if activity["status"] == "active" and not any(
            row["source_id"] == source["id"] and row["layer"] == activity["layer"]
            and in_area(area, row["region_code"]) and row["status"] != "gap"
            and activity["event_type"] in row["event_types"]
            and (end is None or (row["starts_on"] <= end and row["ends_on"] >= start))
            for row in coverage.values()
        ):
            raise ValueError(f"{identifier}: no matching activity coverage")
        target_id = activity["duplicate_of"]
        if activity["status"] == "duplicate":
            target = activities.get(target_id)
            if not target or target_id == identifier or target["status"] != "active":
                raise ValueError(f"{identifier}: duplicate requires a different active canonical ID")
        elif target_id is not None:
            raise ValueError(f"{identifier}: duplicate link requires duplicate status")
        revisions = activity["revisions"]
        if len(revisions) + 1 != activity["revision"] or any(
            note["number"] != number for number, note in enumerate(revisions, start=2)
        ):
            raise ValueError(f"{identifier}: revision log has missing or unordered entries")
        if revisions:
            modified = activity["modified_on"]
            days = [entry["changed_on"] for entry in revisions]
            if sorted(days) != days or modified != days[-1] or modified > release_day:
                raise ValueError(f"{identifier}: revision dates or modification date disagree")

    for identifier, cell in index_unique(dataset["habitat"], "id", "habitat").items():
        source = check_record(cell)
        if cell["survey_from_year"] > cell["survey_to_year"] or cell["survey_to_year"] > int(release_day[:4]):
            raise ValueError(f"{identifier}: invalid survey years")
        if cell["region_code"] not in regions or not in_area(cell["region_code"], source["region_code"]):
            raise ValueError(f"{identifier}: cell has invalid region")
        if not any(
            row["source_id"] == source["id"] and row["layer"] == "habitat"
            and in_area(cell["region_code"], row["region_code"]) and row["status"] != "gap"
            and int(row["starts_on"][:4]) <= cell["survey_from_year"]
            and int(row["ends_on"][:4]) >= cell["survey_to_year"]
            for row in coverage.values()
        ):
            raise ValueError(f"{identifier}: no matching habitat coverage")
        if not in_scope("habitat", cell["region_code"]):
            raise ValueError(f"{identifier}: cell outside package scope")
        for ring in cell["geometry"]["coordinates"]:
            if not all(math.isfinite(number) for point in ring for number in point):
                raise ValueError(f"{identifier}: non-finite habitat coordinates")
            if ring[0] != ring[-1] or len({tuple(point) for point in ring}) < 3:
                raise ValueError(f"{identifier}: ring must close and have three distinct vertices")

    for identifier, alert in index_unique(dataset["alerts"], "id", "alert").items():
        source = check_record(alert)
        if any(code not in regions or not in_area(code, source["region_code"]) for code in alert["region_codes"]):
            raise ValueError(f"{identifier}: alert has invalid region")
        if not any(in_scope("alerts", code) for code in alert["region_codes"]):
            raise ValueError(f"{identifier}: alert outside package scope")
        dates = [alert[key] for key in ("expires_on", "revoked_on") if alert[key] is not None]
        if (alert["issued_on"] > release_day or alert["effective_from"] < alert["issued_on"]
                or any(day < alert["effective_from"] for day in dates)
                or (alert["status"] == "revoked") != (alert["revoked_on"] is not None)
                or (alert["status"] == "expired" and alert["expires_on"] is None)):
            raise ValueError(f"{identifier}: alert dates or status disagree")

    targets = translation_targets(dataset)
    keys = set()
    for translation in dataset["translations"]:
        kind, identifier, locale = (translation[k] for k in ("entity_type", "entity_id", "locale"))
        key = kind, identifier, locale.lower()
        if identifier not in targets[kind] or key in keys:
            raise ValueError(f"invalid translation target or duplicate: {key}")
        keys.add(key)
    for kind in ("event_type", "species", "review_status"):
        for identifier in targets[kind]:
            for locale in ("ja", "zh-hans", "en"):
                if (kind, identifier, locale) not in keys:
                    raise ValueError(f"missing base vocabulary translation: {kind}/{identifier}/{locale}")
