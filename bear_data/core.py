"""Shared exchange format helpers."""

import calendar
import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JST = timezone(timedelta(hours=9), "JST")
LAYERS = ("history", "recent", "habitat", "alerts")
RELEASABLE = {"source_verified", "cross_checked"}


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def fingerprint(value):
    return digest(json_bytes(value))


def today_in_japan():
    return datetime.now(JST).date().isoformat()


def now_utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def date_bounds(when):
    """Return inclusive JST calendar bounds usable by SQL without losing precision."""
    precision, value, end = (when[key] for key in ("precision", "value", "end"))
    if precision == "unknown":
        if value is not None or end is not None:
            raise ValueError("unknown date must have no value or end")
        return None, None
    if not isinstance(value, str) or (end is not None) != (precision == "range"):
        raise ValueError("date value or end is inconsistent with precision")
    if precision == "datetime":
        instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if "T" not in value or ":" not in value[11:] or instant.utcoffset() is None:
            raise ValueError("datetime requires a time and UTC offset")
        day = instant.astimezone(JST).date()
        return day.isoformat(), day.isoformat()
    if precision == "year":
        if len(value) != 4 or not value.isascii() or not value.isdigit():
            raise ValueError("year must be YYYY")
        year = int(value)
        return date(year, 1, 1).isoformat(), date(year, 12, 31).isoformat()
    if precision == "month":
        if len(value) != 7:
            raise ValueError("month must be YYYY-MM")
        start = date.fromisoformat(value + "-01")
        last = calendar.monthrange(start.year, start.month)[1]
        stop = date(start.year, start.month, last)
        return start.isoformat(), stop.isoformat()
    start = parse_day(value)
    stop = parse_day(end) if end is not None else start
    if stop < start:
        raise ValueError("date range ends before it starts")
    return start.isoformat(), stop.isoformat()


def parse_day(value):
    day = date.fromisoformat(value)
    if day.isoformat() != value:
        raise ValueError("calendar date must be YYYY-MM-DD")
    return day


def scope_id(scope):
    parts = ["jp" + (scope["prefecture_code"] or "")]
    if scope["layer"] != "all":
        parts.append(scope["layer"])
    return "-".join(parts)


def event_location_key(activity):
    loc = activity["location"]
    return loc["municipality_code"] or loc["prefecture_code"] or "JP"
