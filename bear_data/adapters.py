"""Read source rows, preserving the published values and their limitations."""

import csv
import io
import json
import math
import re
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from unicodedata import normalize

from .core import date_bounds, fingerprint

YAMANASHI_HEADER = (
    "No.", "年月日", "目撃年月日", "時間", "目撃市町村", "場所", "天候", "目撃時のクマ", "目撃時の目撃者の行動",
    "目撃した環境", "その後の対応", "人身被害の有無", "推定年齢", "目撃頭数", "注意事項", "緯度", "経度",
)
NAGAOKA_HEADER = ("No", "出没日、痕跡確認日", "区分", "地域名", "場所", "状況", "経度", "緯度", "分類")
TOKYO_HEADER = ("lat", "lon", "number", "date", "accuracy", "sightings, traces, etc.")
AKITA_HEADER = (
    "出没情報ID", "情報種別", "市町村", "地番情報", "目撃日時", "獣種", "性別", "単独か親子",
    "頭数", "目撃時の状況", "x(緯度)", "y(経度)",
)
JST = timezone(timedelta(hours=9))


def read_rows(payload, expected, encoding="utf-8-sig"):
    reader = csv.reader(io.StringIO(payload.decode(encoding), newline=""), strict=True)
    header = next(reader, [])
    if [column for column in header if column] != list(expected):
        raise ValueError("unexpected CSV header; review upstream changes")
    for position, cells in enumerate(reader, start=2):
        if not any(cell.strip() for cell in cells):
            continue
        if len(cells) != len(header):
            raise ValueError(f"invalid number of columns at CSV record {position}")
        unlabelled = [cell for column, cell in zip(header, cells) if not column and cell.strip()]
        row = {column: cell for column, cell in zip(header, cells) if column}
        if unlabelled:
            row["__unlabelled__"] = unlabelled
        yield row


def value_or_null(value):
    return value if value.strip() else None


def fiscal_date(day, fiscal_year):
    if (day.year if day.month >= 4 else day.year - 1) != fiscal_year:
        raise ValueError(f"event {day} is outside source fiscal year {fiscal_year}")


def published_location(row, prefecture, municipality, name_raw, name_normalized, area, bounds):
    latitude, longitude = (row[key].strip() for key in ("緯度", "経度"))
    point = bool(latitude and longitude)
    if point:
        try:
            latitude, longitude = float(latitude), float(longitude)
        except ValueError:
            point = False
        if point:
            south, west, north, east = bounds
            if not math.isfinite(latitude) or not math.isfinite(longitude):
                raise ValueError("non-finite source coordinates")
            if not (south <= latitude <= north and west <= longitude <= east):
                # Preserve the report and its raw coordinate, but do not
                # publish an implausible point for spatial queries.
                point = False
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
    indexed_raw = row["年月日"].strip()
    indexed_day = date(*map(int, indexed_raw.split("/"))) if indexed_raw else None
    raw_day = re.fullmatch(r"(\d{4})年(\d{1,2})月(\d{1,2})日\.?", row["目撃年月日"].strip())
    reported_day = date(*map(int, raw_day.groups())) if raw_day else None
    if indexed_day and reported_day and indexed_day != reported_day:
        raise ValueError("source date columns disagree")
    day = indexed_day or reported_day
    if day is None:
        raise ValueError("no complete event date in source date fields")
    fiscal_date(day, options["fiscal_year"])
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
    normalized_municipality = normalize("NFKC", municipality).strip()
    base_municipality = re.sub(r"[1-9]$", "", normalized_municipality)
    if municipality in municipalities:
        municipality_code = municipalities[municipality]
    elif base_municipality in municipalities:
        municipality_code = municipalities[base_municipality]
    else:
        # Retain historical or sub-municipal source names without assigning
        # them a modern municipality code we cannot verify.
        municipality_code = None
    raw_number = normalize("NFKC", row["目撃頭数"]).strip()
    count = int(raw_number) if re.fullmatch(r"[1-9][0-9]*", raw_number) else None
    injury = {"有り": "yes", "あり": "yes", "有": "yes", "無し": "no", "なし": "no", "無": "no"}.get(
        row["人身被害の有無"].strip(), "unknown",
    )
    source_key = resource["id"] + ":" + row["No."].strip()
    row_hash = fingerprint(row)
    place_name = place or municipality or None
    return {
        **activity_base(source, resource, "No.=" + row["No."], source_key, row["No."].strip(), row_hash, reviewed),
        "layer": options.get("layer", "recent"),
        "event_type": "human_injury" if injury == "yes" else "sighting",
        "species_code": "asian_black_bear",
        "when": when,
        "location": published_location(row, "19", municipality_code,
                                       name_raw or (municipality if municipality_code is None else None),
                                       place_name,
                                       "place" if municipality_code is None or place else "municipality",
                                       (35.05, 137.9, 36.1, 139.3)),
        "original": {"language": "ja", "date": value_or_null(row["目撃年月日"]) or value_or_null(indexed_raw), "time": value_or_null(row["時間"]),
                     "municipality": row["目撃市町村"], "place": name_raw,
                     "description": value_or_null(row["目撃時のクマ"]), "event_type": None,
                     "coordinates": {"latitude": value_or_null(row["緯度"]), "longitude": value_or_null(row["経度"])},
                     "location_accuracy": None},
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
    categories_agree = normalized_type == match[4] == classification
    description = row["状況"]
    event_type = "sighting" if normalized_type == "目撃" else "other_sign"
    if not categories_agree:
        event_type = "other"
    if categories_agree and normalized_type == "痕跡":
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
                     "place": name_raw, "description": value_or_null(description),
                     "event_type": " / ".join((reported_type, row["分類"].strip(), match[4])),
                     "coordinates": {"latitude": value_or_null(row["緯度"]), "longitude": value_or_null(row["経度"])},
                     "location_accuracy": None},
        "bear_count": None,
        "human_injury": "unknown",
    }


def tokyo_activity(row, source, resource, options, reviewed):
    try:
        day = date(*map(int, row["date"].strip().split("/")))
    except (ValueError, TypeError) as exc:
        raise ValueError("invalid Tokyo source date") from exc
    report_id = row["number"].strip()
    if not re.fullmatch(r"[0-9]+", report_id):
        raise ValueError("invalid Tokyo source report number")
    raw_latitude, raw_longitude = row["lat"].strip(), row["lon"].strip()
    point = bool(raw_latitude and raw_longitude)
    if point:
        try:
            latitude, longitude = float(raw_latitude), float(raw_longitude)
        except ValueError:
            point = False
        if point and not all(math.isfinite(value) for value in (latitude, longitude)):
            raise ValueError("non-finite Tokyo source coordinates")
        if point and not (35.45 <= latitude <= 36.0 and 138.7 <= longitude <= 139.9):
            raise ValueError("Tokyo coordinate outside published area")
    event_raw = row["sightings, traces, etc."].strip()
    event_type = {
        "Witness": "sighting",
        "trace": "other_sign",
        "Filming": "camera",
        "capture": "capture",
    }.get(event_raw, "other")
    source_key = resource["id"] + ":" + report_id
    row_hash = fingerprint(row)
    return {
        **activity_base(source, resource, "number=" + report_id, source_key, report_id, row_hash, reviewed),
        "layer": "history",
        "event_type": event_type,
        "species_code": "asian_black_bear",
        "when": {"precision": "date", "value": day.isoformat(), "end": None},
        "location": {
            "prefecture_code": "13", "municipality_code": None,
            "name_raw": None, "name_normalized": None,
            "precision": "approximate" if point else "prefecture",
            "method": "publisher_point" if point else "publisher_text",
            "latitude": latitude if point else None, "longitude": longitude if point else None,
            "uncertainty_m": None, "grid_id": None,
        },
        "original": {
            "language": "ja", "date": row["date"], "time": None, "municipality": None,
            "place": None, "description": None, "event_type": event_raw or None,
            "coordinates": {"latitude": raw_latitude or None, "longitude": raw_longitude or None},
            "location_accuracy": row["accuracy"].strip() or None,
        },
        "bear_count": None,
        "human_injury": "unknown",
    }


def saitama_activity(row, source, resource, regions, reviewed):
    if row.get("PostType") != "bear" or row.get("PrefectureCode") != 11:
        raise ValueError("record is outside the licensed Saitama bear feed")
    try:
        report_id = int(row["PostId"])
        code = str(row["CityCode"])
        city_code = code[:5]
        point = float(row["Latitude"]), float(row["Longitude"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("missing or malformed Saitama report identity/location") from exc
    if report_id < 1 or not re.fullmatch(r"[0-9]{6}", code):
        raise ValueError("invalid Saitama source report or administrative code")
    expected_check = (11 - sum(int(digit) * weight for digit, weight in zip(code[:5], (6, 5, 4, 3, 2))) % 11) % 10
    if int(code[-1]) != expected_check or city_code[:2] != "11":
        raise ValueError("Saitama source municipality code failed its check digit")
    city = next((region for region in regions if region["code"] == city_code), None)
    if city is None or city["parent_code"] != "11" or city["name_raw"] != row.get("CityName"):
        raise ValueError("Saitama municipality code/name is not in the reviewed region table")
    latitude, longitude = point
    if not all(math.isfinite(value) for value in point) or not (35.7 <= latitude <= 36.3 and 138.7 <= longitude <= 139.7):
        raise ValueError("Saitama publisher point is outside conservative regional bounds")
    try:
        occurred = datetime.fromisoformat(row["IssueDate"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("invalid Saitama source event timestamp") from exc
    if occurred.tzinfo is None:
        occurred = occurred.replace(tzinfo=JST)
    else:
        occurred = occurred.astimezone(JST)
    raw_time = occurred.strftime("%H:%M:%S")
    if raw_time == "00:00:01":
        when = {"precision": "date", "value": occurred.date().isoformat(), "end": None}
        time = None
        time_accuracy = "unknown"
    else:
        approximate = raw_time.endswith(":01")
        if approximate:
            occurred = occurred.replace(second=0)
        when = {"precision": "datetime", "value": occurred.isoformat(timespec="seconds"), "end": None}
        time = raw_time
        time_accuracy = "approximate" if approximate else "exact"
    comment = str(row.get("IssueComment") or "")
    attribution = comment.split("#出典:", 1)[1].split("#", 1)[0].strip() if "#出典:" in comment else None
    external = re.search(r"#外部ID:([^#\s]+)", comment)
    external_id = external.group(1) if external else None
    if attribution != "埼玉県":
        raise ValueError("Saitama record does not cite the reviewed prefectural source")
    tags = set(re.findall(r"#[^#\s]+", comment))
    event_type = (
        "human_injury" if tags.intersection({"#人身被害", "#負傷", "#死亡"}) else
        "capture" if tags.intersection({"#捕獲", "#駆除"}) else
        "other" if "#事故" in tags else
        "other_sign" if row.get("WitnessedSituation") == 2 else "sighting"
    )
    locator = f"PostId={report_id}"
    raw_place = str(row.get("SectionNameText") or "").strip() or None
    row_hash = fingerprint(row)
    return {
        **activity_base(source, resource, locator, f"post:{report_id}", external_id or str(report_id), row_hash, reviewed),
        "layer": "history",
        "event_type": event_type,
        "species_code": "asian_black_bear",
        "when": when,
        "location": {
            "prefecture_code": "11", "municipality_code": city_code,
            "name_raw": raw_place, "name_normalized": " / ".join(filter(None, (row["CityName"], raw_place))),
            "precision": "approximate", "method": "publisher_point",
            "latitude": latitude, "longitude": longitude, "uncertainty_m": None, "grid_id": None,
        },
        "original": {
            "language": "ja", "date": row["IssueDate"], "time": time,
            "municipality": row["CityName"], "place": raw_place,
            "description": comment or None, "event_type": row.get("PostTypeDetailText"),
            "coordinates": {"latitude": str(row["Latitude"]), "longitude": str(row["Longitude"])},
            "location_accuracy": None, "administrative_code": code,
            "source_attribution": attribution, "external_source_id": external_id,
            "witnessed_situation": row.get("WitnessedSituation"),
            "parent_flag": row.get("ParentFlag"), "child_flag": row.get("ChildFlag"),
            "time_accuracy": time_accuracy,
        },
        "bear_count": row.get("HeadCount") if isinstance(row.get("HeadCount"), int) and row["HeadCount"] > 0 else None,
        "human_injury": "yes" if tags.intersection({"#人身被害", "#負傷", "#死亡"}) else "unknown",
    }


def akita_activity(row, source, resource, options, municipalities, reviewed):
    report_id = row["出没情報ID"].strip()
    if not re.fullmatch(r"[0-9]+", report_id):
        raise ValueError("invalid Akita report ID")
    if row["獣種"].strip() != "ツキノワグマ":
        raise ValueError("row is not a Japanese black bear report")
    group_raw = row["単独か親子"].strip()
    if group_raw == "群れ（イノシシ、二ホンジカ）":
        raise ValueError("bear species conflicts with a group label for boar/deer")
    if group_raw not in {"単独", "親子（ツキノワグマ）"}:
        raise ValueError("unrecognized Akita bear group label")
    municipality_raw = row["市町村"].strip()
    municipality = municipalities.get(municipality_raw)
    if municipality is None:
        raise ValueError("Akita municipality name is not in the reviewed code table")
    try:
        occurred = datetime.strptime(row["目撃日時"].strip(), "%Y/%m/%d %H:%M").replace(tzinfo=JST)
    except ValueError as exc:
        raise ValueError("invalid Akita event date/time") from exc
    event_raw = row["情報種別"].strip()
    event_type = {
        "目撃": "sighting",
        "痕跡(その他)": "other_sign",
        "痕跡(食害)": "crop_damage",
        "人身被害": "human_injury",
    }.get(event_raw)
    if event_type is None:
        raise ValueError("unrecognized Akita event category")
    raw_latitude, raw_longitude = row["x(緯度)"].strip(), row["y(経度)"].strip()
    latitude = longitude = None
    point = bool(raw_latitude and raw_longitude)
    if point:
        try:
            latitude, longitude = float(raw_latitude), float(raw_longitude)
        except ValueError:
            point = False
        if point and not all(math.isfinite(value) for value in (latitude, longitude)):
            point = False
        # Bounds are deliberately broader than the prefecture polygon so points
        # near coastal/island borders are not rejected by an approximate box.
        if point and not (38.7 <= latitude <= 40.7 and 139.4 <= longitude <= 141.2):
            point = False
    raw_count = row["頭数"].strip()
    if raw_count and not re.fullmatch(r"[0-9]+", raw_count):
        raise ValueError("invalid Akita animal count")
    count = int(raw_count) if raw_count else None
    # The upstream uses 0 when a count is not available. Preserve that source
    # value while publishing a nullable normalized count.
    normalized_count = count if count is not None and count > 0 else None
    place_raw = row["地番情報"].strip() or None
    location_name = " / ".join(filter(None, (municipality_raw, place_raw))) or None
    source_key = report_id
    row_hash = fingerprint(row)
    year_boundary = options.get("history_through", "2025-03-31")
    layer = "history" if occurred.date().isoformat() <= year_boundary else "recent"
    return {
        **activity_base(source, resource, "出没情報ID=" + report_id, source_key, report_id,
                        row_hash, reviewed),
        "layer": layer,
        "event_type": event_type,
        "species_code": "asian_black_bear",
        "when": {"precision": "datetime", "value": occurred.isoformat(timespec="minutes"), "end": None},
        "location": {
            "prefecture_code": "05", "municipality_code": municipality,
            "name_raw": place_raw, "name_normalized": location_name,
            "precision": "approximate" if point else ("place" if place_raw else "municipality"),
            "method": "publisher_point" if point else "publisher_text",
            "latitude": latitude if point else None,
            "longitude": longitude if point else None,
            "uncertainty_m": None, "grid_id": None,
        },
        "original": {
            "language": "ja", "date": row["目撃日時"].strip(),
            "time": occurred.strftime("%H:%M"), "municipality": municipality_raw,
            "place": place_raw, "description": row["目撃時の状況"].strip() or None,
            "event_type": event_raw,
            "coordinates": {"latitude": raw_latitude or None, "longitude": raw_longitude or None},
            "location_accuracy": None, "administrative_code": None,
            "source_attribution": "秋田県", "external_source_id": report_id,
            "witnessed_situation": None, "parent_flag": None, "child_flag": None,
            "time_accuracy": "exact", "sex_raw": row["性別"].strip() or None,
            "group_status_raw": group_raw or None, "animal_count_raw": raw_count or None,
        },
        "bear_count": normalized_count,
        "human_injury": "yes" if event_type == "human_injury" else "unknown",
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
    elif adapter == "tokyo":
        header = TOKYO_HEADER

        def parse(row):
            return tokyo_activity(row, source, resource, options, reviewed)
    elif adapter == "saitama_json":
        rows = json.loads(payload)
        if not isinstance(rows, list):
            raise ValueError("expected an array of Sharp9110 open-data bear reports")
        for row in rows:
            locator = f"PostId={row.get('PostId')}"
            try:
                record = saitama_activity(row, source, resource, regions, reviewed)
                date_bounds(record["when"])
            except (ValueError, TypeError, OverflowError) as exc:
                issues.append({"locators": [locator], "reason": str(exc), "source_row_sha256": fingerprint(row)})
            else:
                groups[record["id"]].append(record)
        adapter = None
        header = None

        # JSON has no CSV header or blank-record handling; the common collision
        # resolution below still verifies duplicate source IDs.
        rows = []
    elif adapter == "akita_csv":
        header = AKITA_HEADER
        municipalities = {r["name_raw"]: r["code"] for r in regions if r["parent_code"] == "05"}

        def parse(row):
            return akita_activity(row, source, resource, options, municipalities, reviewed)
    else:
        raise ValueError(f"unknown activity adapter: {adapter}")
    for row in (read_rows(payload, header, options.get("encoding", "utf-8-sig")) if adapter is not None else []):
        locator = f"{header[0]}={row[header[0]]}"
        if adapter == "akita_csv" and row["獣種"].strip() != "ツキノワグマ":
            continue
        try:
            if row.get("__unlabelled__"):
                raise ValueError("non-empty value in an unnamed CSV column")
            record = parse(row)
            date_bounds(record["when"])
        except (ValueError, TypeError, OverflowError) as exc:
            issues.append({"locators": [locator], "reason": str(exc), "source_row_sha256": fingerprint(row)})
        else:
            groups[record["id"]].append(record)

    accepted = []
    for records in groups.values():
        if len(records) > 1:
            equivalent = len({record["source_row_sha256"] for record in records}) == 1
            if equivalent:
                issues.append({
                    "locators": [record["source_locator"] for record in records],
                    "reason": "identical source rows",
                    "source_row_sha256": records[0]["source_row_sha256"],
                })
                accepted.append(records[0])
                continue
            for record in records:
                record["source_key"] += ":" + record["source_row_sha256"][:16]
                record["id"] = source["id"] + ":" + record["source_key"]
                accepted.append(record)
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
