"""Read source rows, preserving the published values and their limitations."""

import csv
import io
import json
import math
import re
from collections import defaultdict
from datetime import date
from unicodedata import normalize

from .core import date_bounds, fingerprint

YAMANASHI_HEADER = (
    "No.", "年月日", "目撃年月日", "時間", "目撃市町村", "場所", "天候", "目撃時のクマ", "目撃時の目撃者の行動",
    "目撃した環境", "その後の対応", "人身被害の有無", "推定年齢", "目撃頭数", "注意事項", "緯度", "経度",
)
NAGAOKA_HEADER = ("No", "出没日、痕跡確認日", "区分", "地域名", "場所", "状況", "経度", "緯度", "分類")


def read_rows(payload, expected):
    reader = csv.reader(io.StringIO(payload.decode("utf-8-sig"), newline=""), strict=True)
    header = next(reader, [])
    if [column for column in header if column] != list(expected):
        raise ValueError("unexpected CSV header; review upstream changes")
    for position, cells in enumerate(reader, start=2):
        if not any(cell.strip() for cell in cells):
            continue
        if len(cells) != len(header):
            raise ValueError(f"invalid number of columns at CSV record {position}")
        unlabelled = [cell for column, cell in zip(header, cells) if not column and cell.strip()]
        if unlabelled:
            raise ValueError(f"unlabelled values at CSV record {position}")
        yield {column: cell for column, cell in zip(header, cells) if column}


def value_or_null(value):
    return value if value.strip() else None


def fiscal_date(day, fiscal_year):
    if (day.year if day.month >= 4 else day.year - 1) != fiscal_year:
        raise ValueError(f"event {day} is outside source fiscal year {fiscal_year}")


def published_location(row, prefecture, municipality, name_raw, name_normalized, area, bounds):
    latitude, longitude = (row[key].strip() for key in ("緯度", "経度"))
    if bool(latitude) != bool(longitude):
        raise ValueError("source provides only one coordinate")
    point = bool(latitude)
    if point:
        latitude, longitude = float(latitude), float(longitude)
        south, west, north, east = bounds
        if not math.isfinite(latitude) or not math.isfinite(longitude):
            raise ValueError("non-finite source coordinates")
        if not (south <= latitude <= north and west <= longitude <= east):
            raise ValueError("coordinate outside source area sanity bounds")
    return {
        "prefecture_code": prefecture,
        "municipality_code": municipality,
        "name_raw": name_raw,
        "name_normalized": name_normalized,
        "precision": "approximate" if point else area,
        "method": "publisher_point" if point else "publisher_text",
        "latitude": latitude if point else None,
        "longitude": longitude if point else None,
        "uncertainty_m": None,
        "grid_id": None,
    }


def source_details(source, resource, locator, row_hash, reviewed):
    return {
        "source_id": source["id"],
        "resource_id": resource["id"],
        "source_locator": locator,
        "source_url": resource["url"],
        "source_row_sha256": row_hash,
        "collected_at": resource["collected_at"],
        "review": {
            "status": "source_verified" if reviewed else "normalized",
            "checked_on": source["reviewed_on"] if reviewed else None,
            "evidence_urls": [source["url"], resource["url"]] if reviewed else [],
        },
    }


def activity_base(source, resource, locator, source_key, report_id, row_hash, reviewed):
    return {
        "id": source["id"] + ":" + source_key,
        **source_details(source, resource, locator, row_hash, reviewed),
        "source_key": source_key,
        "source_report_id": report_id,
        "published_on": None,
        "modified_on": None,
        "revision": 1,
        "revisions": [],
        "status": "active",
        "duplicate_of": None,
        "summary": None,
    }


def yamanashi_activity(row, source, resource, options, municipalities, reviewed):
    day = date(*map(int, row["年月日"].split("/")))
    fiscal_date(day, options["fiscal_year"])
    raw_day = re.fullmatch(r"(\d{4})年(\d{1,2})月(\d{1,2})日\.?", row["目撃年月日"].strip())
    if raw_day is None or date(*map(int, raw_day.groups())) != day:
        raise ValueError("source date columns disagree")
    raw_time = normalize("NFKC", row["時間"]).strip()
    clock = re.fullmatch(r"(\d{1,2}):(\d{2})", raw_time)
    when = {"precision": "date", "value": day.isoformat(), "end": None}
    if clock:
        hour, minute = map(int, clock.groups())
        if hour > 23 or minute > 59:
            raise ValueError("invalid source clock time")
        raw_time = f"{hour:02d}:{minute:02d}"
        when.update(precision="datetime", value=f"{day}T{raw_time}:00+09:00")
    name_raw = value_or_null(row["場所"])
    place = normalize("NFKC", row["場所"]).strip()
    municipality = row["目撃市町村"].strip()
    if municipality not in municipalities:
        raise ValueError(f"municipality unmapped: {municipality}")
    raw_number = normalize("NFKC", row["目撃頭数"]).strip()
    count = int(raw_number) if re.fullmatch(r"[1-9][0-9]*", raw_number) else None
    injury = {"有り": "yes", "あり": "yes", "有": "yes", "無し": "no", "なし": "no", "無": "no"}.get(
        row["人身被害の有無"].strip(), "unknown",
    )
    source_key = fingerprint([day.isoformat(), raw_time, municipality, place])
    row_hash = fingerprint({key: value for key, value in row.items() if key != "No."})
    return {
        **activity_base(source, resource, "No.=" + row["No."], source_key, None, row_hash, reviewed),
        "layer": "recent",
        "event_type": "human_injury" if injury == "yes" else "sighting",
        "species_code": "asian_black_bear",
        "when": when,
        "location": published_location(row, "19", municipalities[municipality], name_raw, place or None,
                                       "place" if place else "municipality", (35.05, 137.9, 36.1, 139.3)),
        "original": {"language": "ja", "date": row["目撃年月日"], "time": value_or_null(row["時間"]),
                     "municipality": row["目撃市町村"], "place": name_raw,
                     "description": value_or_null(row["目撃時のクマ"]), "event_type": None},
        "bear_count": count,
        "human_injury": injury,
    }


def nagaoka_activity(row, source, resource, options, reviewed):
    raw_date = row["出没日、痕跡確認日"]
    match = re.fullmatch(r"平成(\d{1,2})年(\d{1,2})月(\d{1,2})日\s*(目撃|痕跡)", raw_date.strip())
    if not match:
        raise ValueError("unsupported source date or type")
    era, month, day = map(int, match.groups()[:3])
    date_of_event = date(1988 + era, month, day)
    fiscal_date(date_of_event, options["fiscal_year"])
    reported_type = row["区分"].strip()
    normalized_type = reported_type.removeprefix("◆")
    classification = row["分類"].strip().removeprefix("◆")
    if not normalized_type == match[4] == classification:
        raise ValueError("source date suffix, type and classification disagree")
    description = row["状況"]
    event_type = "sighting" if normalized_type == "目撃" else "other_sign"
    if normalized_type == "痕跡":
        droppings = any(word in description for word in ("糞", "フン", "ふん"))
        tracks = "足跡" in description
        if droppings != tracks:
            event_type = "droppings" if droppings else "tracks"
    report_id = row["No"].strip()
    if not re.fullmatch(r"[0-9]+", report_id):
        raise ValueError("invalid upstream report number")
    name_raw = value_or_null(row["場所"])
    place = row["場所"].strip()
    area_name = row["地域名"].strip()
    standardized = " / ".join(filter(None, (area_name, place))) or None
    return {
        **activity_base(source, resource, "No=" + report_id, resource["id"] + ":" + report_id,
                        report_id, fingerprint(row), reviewed),
        "layer": "history",
        "event_type": event_type,
        "species_code": "bear_unspecified",
        "when": {"precision": "date", "value": date_of_event.isoformat(), "end": None},
        "location": published_location(row, "15", "15202", name_raw, standardized,
                                       "place" if standardized else "municipality", (36.9, 138.4, 37.8, 139.4)),
        "original": {"language": "ja", "date": raw_date, "time": None, "municipality": None,
                     "place": name_raw, "description": value_or_null(description), "event_type": reported_type},
        "bear_count": None,
        "human_injury": "unknown",
    }


def parse_activities(payload, source, resource, options, regions, reviewed=False):
    adapter = options["adapter"]
    groups = defaultdict(list)
    issues = []
    if adapter == "yamanashi":
        header = YAMANASHI_HEADER
        municipalities = {r["name_raw"]: r["code"] for r in regions if r["parent_code"] == "19"}

        def parse(row):
            return yamanashi_activity(row, source, resource, options, municipalities, reviewed)
    elif adapter == "nagaoka":
        header = NAGAOKA_HEADER

        def parse(row):
            return nagaoka_activity(row, source, resource, options, reviewed)
    else:
        raise ValueError(f"unknown activity adapter: {adapter}")
    for row in read_rows(payload, header):
        locator = f"{header[0]}={row[header[0]]}"
        try:
            record = parse(row)
            date_bounds(record["when"])
        except (ValueError, TypeError, OverflowError) as exc:
            issues.append({"locators": [locator], "reason": str(exc)})
        else:
            groups[record["id"]].append(record)

    accepted = []
    for records in groups.values():
        if len(records) > 1:
            locators = [record["source_locator"] for record in records]
            equivalent = len({record["source_row_sha256"] for record in records}) == 1
            reason = "identical source rows" if equivalent else "conflicting source identity"
            issues.append({"locators": locators, "reason": reason})
            if not equivalent:
                continue
        accepted.append(records[0])
    return sorted(accepted, key=lambda record: record["id"]), issues


def parse_habitat(payload, source, resource, options):
    data = json.loads(payload)
    if data["type"] != "FeatureCollection":
        raise ValueError("expected a GeoJSON FeatureCollection")
    cells = []
    for feature in data["features"]:
        properties = feature["properties"]
        mesh_id = str(properties["f5kmmesh"])
        flag = properties["f2015_2018"]
        if not re.fullmatch(r"[0-9]{7}", mesh_id) or type(flag) is not int or flag not in (0, 1):
            raise ValueError("unrecognized source mesh code or observation flag")
        polygon = feature["geometry"]
        if polygon["type"] != "Polygon" or polygon.get("crs") is not None:
            raise ValueError("expected an outSR=4326 polygon")
        cells.append({
            "id": source["id"] + ":" + mesh_id,
            **source_details(source, resource, f"F5kmMesh={mesh_id}", fingerprint(feature), reviewed=True),
            "region_code": options["region_code"],
            "species_code": "bear_unspecified",
            "survey_from_year": 2015,
            "survey_to_year": 2018,
            "survey_method": "Government survey using local agency questionnaires and records including sightings and captures.",
            "grid_system": "japan-standard-mesh-5km",
            "grid_id": mesh_id,
            "resolution_m": 5000,
            "observation": "observed" if flag == 1 else "no_information",
            "geometry": {"type": "Polygon", "coordinates": polygon["coordinates"]},
        })
    return sorted(cells, key=lambda cell: cell["id"])
