"""Illustrative offline queries over the SQLite exchange contract."""

import json
import math
from datetime import date

from .core import parse_day

EARTH_RADIUS_M = 6371008.8


def related_regions(left, right):
    return left == right or "JP" in (left, right) or left[:2] == right[:2] and min(len(left), len(right)) == 2


def is_ancestor(ancestor, region):
    return ancestor == region or ancestor == "JP" or len(ancestor) == 2 and region.startswith(ancestor)


def coverage_state(conn, code, start, end, layers, event_types=()):
    if code is None:
        return {"status": "unknown", "ranges": []}
    rows = [
        dict(row) for row in conn.execute(
            "SELECT * FROM coverage WHERE starts_on <= ? AND ends_on >= ? ORDER BY starts_on, id", (end, start),
        ) if row["layer"] in layers and related_regions(row["region_code"], code)
    ]
    for row in rows:
        row["event_types"] = json.loads(row.pop("event_types_json"))

    if not rows:
        return {"status": "no_coverage", "ranges": []}

    complete = [r for r in rows if r["status"] == "complete" and is_ancestor(r["region_code"], code)]
    start_ord, end_ord = date.fromisoformat(start).toordinal(), date.fromisoformat(end).toordinal()

    def filled(report_type):
        next_day = start_ord
        for row in complete:
            if report_type is not None and report_type not in row["event_types"]:
                continue
            if date.fromisoformat(row["starts_on"]).toordinal() > next_day:
                break
            next_day = max(next_day, date.fromisoformat(row["ends_on"]).toordinal() + 1)
            if next_day > end_ord:
                return True
        return False

    supported = all(filled(code) for code in (list(event_types) or [None]))
    return {"status": "covered" if supported else "incomplete", "ranges": rows}


def haversine_m(first, second):
    lat1, lon1 = map(math.radians, first)
    lat2, lon2 = map(math.radians, second)
    chord = math.sin((lat2 - lat1) / 2)**2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2)**2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(min(1, max(0, chord))))


def matching_distance(center, radius_m, accuracy_m, row):
    distance = haversine_m(center, (row["latitude"], row["longitude"]))
    uncertainty = row["uncertainty_m"]
    if accuracy_m is None or uncertainty is None:
        if distance <= radius_m + (accuracy_m or 0) + (uncertainty or 0):
            return {"status": "approximate_unknown_error", "range_m": None}
        return None
    possible_error = accuracy_m + uncertainty
    minimum, maximum = max(0, distance - possible_error), distance + possible_error
    if minimum > radius_m:
        return None
    return {
        "status": "within_radius" if maximum <= radius_m else "overlaps_radius",
        "range_m": [math.floor(minimum / 100) * 100, math.ceil(maximum / 100) * 100],
    }


def in_ring(lon, lat, vertices):
    inside = False
    for (x1, y1), (x2, y2) in zip(vertices, vertices[1:]):
        cross = (x2 - x1) * (lat - y1) - (y2 - y1) * (lon - x1)
        if abs(cross) < 1e-12 and min(x1, x2) <= lon <= max(x1, x2) and min(y1, y2) <= lat <= max(y1, y2):
            return True
        if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def habitat_at(conn, center):
    lat, lon = center
    result = []
    for row in conn.execute(
        "SELECT record_json FROM habitat WHERE south <= ? AND north >= ? AND west <= ? AND east >= ? ORDER BY id",
        (lat, lat, lon, lon),
    ):
        record = json.loads(row["record_json"])
        outer, *holes = record["geometry"]["coordinates"]
        if in_ring(lon, lat, outer) and not any(in_ring(lon, lat, ring) for ring in holes):
            result.append(record)
    return result


def alert_status(conn, region, day, max_review_age_days=2):
    coverage = coverage_state(conn, region, day, day, ("alerts",))
    current = []
    stale = False
    as_of = date.fromisoformat(day)
    if region is not None:
        for row in conn.execute("""
            SELECT a.id, a.record_json, a.checked_on, r.region_code
            FROM alerts a JOIN alert_regions r ON a.id = r.alert_id
            WHERE a.status = 'active' AND a.effective_from <= ?
              AND (a.expires_on IS NULL OR a.expires_on >= ?)
              AND (a.revoked_on IS NULL OR a.revoked_on > ?)
            ORDER BY a.id, r.region_code
        """, (day, day, day)):
            if not is_ancestor(row["region_code"], region):
                continue
            age = (as_of - date.fromisoformat(row["checked_on"])).days
            if 0 <= age <= max_review_age_days:
                record = json.loads(row["record_json"])
                if not current or current[-1]["id"] != record["id"]:
                    current.append(record)
            elif age > max_review_age_days:
                stale = True
    complete_is_fresh = coverage["status"] == "covered" and any(
        row["status"] == "complete" and is_ancestor(row["region_code"], region)
        and 0 <= (as_of - date.fromisoformat(row["checked_on"])).days <= max_review_age_days
        for row in coverage["ranges"]
    )
    status = "reported_active" if current else "stale" if stale else "none_listed" if complete_is_fresh else "unknown"
    return {"status": status, "coverage": coverage["status"], "alerts": current}


def query_reports(conn, start, end, region=None, *, center=None, radius_km=None, accuracy_m=None, as_of=None):
    if parse_day(start) > parse_day(end):
        raise ValueError("date range is inverted")
    if as_of is not None:
        parse_day(as_of)
    if region is None and center is None:
        raise ValueError("supply an administrative region or coordinate")
    if region is not None and not conn.execute("SELECT 1 FROM regions WHERE code = ?", (region,)).fetchone():
        raise ValueError(f"unknown region: {region}")
    parameters = [start, end]
    clauses = ["status = 'active'", "date_end >= ?", "date_start <= ?"]
    if center is not None:
        lat, lon = center
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("invalid query coordinates")
        if radius_km is None or not 0 < radius_km <= 1000:
            raise ValueError("radius must be greater than 0 and at most 1000 km")
        if accuracy_m is not None and (not math.isfinite(accuracy_m) or accuracy_m < 0):
            raise ValueError("position accuracy must be a finite nonnegative value")
        clauses += ["latitude IS NOT NULL", "longitude IS NOT NULL"]
    elif radius_km is not None or accuracy_m is not None:
        raise ValueError("radius and accuracy require a query coordinate")
    elif region != "JP":
        column = "prefecture_code" if len(region) == 2 else "municipality_code"
        clauses.append(column + " = ?")
        parameters.append(region)

    types = tuple(row["entity_id"] for row in conn.execute(
        "SELECT entity_id FROM translations WHERE entity_type = 'event_type' AND locale = 'ja' ORDER BY entity_id",
    ))
    coverage = coverage_state(conn, region, start, end, ("history", "recent"), types)
    items = []
    sql = "SELECT * FROM activities WHERE " + " AND ".join(clauses) + " ORDER BY date_start DESC, id"
    for row in conn.execute(sql, parameters):
        distance = None
        if center is not None:
            distance = matching_distance(center, radius_km * 1000, accuracy_m, row)
            if distance is None:
                continue
        certainty = "in_window" if start <= row["date_start"] and row["date_end"] <= end else "overlaps_window"
        items.append({"date_match": certainty, "spatial_match": distance, "report": json.loads(row["record_json"])})

    return {
        "reports": items,
        "coverage": coverage,
        "coverage_basis": "administrative_area" if region is not None else "unresolved",
        "alert_result": alert_status(conn, region, as_of or end),
        "habitat_at_coordinate": habitat_at(conn, center) if center is not None else [],
    }


def localized(conn, entity_type, entity_id, locale, original=None, original_locale="ja"):
    locale = locale.lower().replace("_", "-")
    language = locale.split("-")[0]
    variants = [locale]
    if locale == "zh" or locale in {"zh-cn", "zh-sg"} or locale.startswith("zh-hans-"):
        variants.append("zh-hans")
    if language != "zh":
        variants.append(language)
    variants.append(original_locale.lower())
    for candidate in dict.fromkeys(variants):
        row = conn.execute(
            """SELECT text, locale FROM translations
               WHERE entity_type = ? AND entity_id = ? AND locale = ? AND status <> 'draft'""",
            (entity_type, entity_id, candidate),
        ).fetchone()
        if row:
            return {"text": row["text"], "locale": row["locale"]}
    if original is not None:
        return {"text": original, "locale": original_locale}
    return {"text": entity_id, "locale": None}
