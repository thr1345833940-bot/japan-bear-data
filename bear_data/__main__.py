"""Command-line tooling for the repository and reference installer."""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.error import URLError

from .consumer import active_database, install, open_snapshot, rollback
from .core import LAYERS, today_in_japan
from .query import localized, query_reports


def source_options(parser):
    parser.add_argument("--prefecture", help="JIS X 0401 prefecture code")
    parser.add_argument("--layer", choices=("all", *LAYERS), default="all")


def database_options(parser):
    values = parser.add_mutually_exclusive_group(required=True)
    values.add_argument("--db", type=Path, help="built SQLite asset")
    values.add_argument("--cache", type=Path, help="directory created by install")
    parser.add_argument("--scope", default="jp")


def arguments(argv=None):
    parser = argparse.ArgumentParser(prog="python -m bear_data")
    sub = parser.add_subparsers(dest="command", required=True)
    validate_cmd = sub.add_parser("validate", help="validate reviewed inputs or a built exchange JSON")
    validate_cmd.add_argument("exchange", nargs="?", type=Path)

    build_cmd = sub.add_parser("build", help="build one scoped snapshot")
    build_cmd.add_argument("--out", type=Path, default=Path("dist"))
    source_options(build_cmd)
    mobile_cmd = sub.add_parser("build-mobile", help="build the national Android download")
    mobile_cmd.add_argument("--out", type=Path, default=Path("dist"))
    release_cmd = sub.add_parser("build-release", help="build all release snapshots")
    release_cmd.add_argument("--out", type=Path, default=Path("dist"))
    release_cmd.add_argument("--expected-tag")
    check_cmd = sub.add_parser("verify-pack", help="verify both assets of a local manifest")
    check_cmd.add_argument("manifest", type=Path)

    sync_cmd = sub.add_parser("sync", help="stage recent source updates for review")
    sync_cmd.add_argument("--out", type=Path, default=Path(".cache/sync"))
    sync_cmd.add_argument("--input", type=Path, help="replay a local upstream CSV")
    sync_cmd.add_argument("--source", help="only synchronize this configured source ID")

    install_cmd = sub.add_parser("install", help="check and atomically install the SQLite asset")
    install_cmd.add_argument("manifest", help="local manifest path or HTTPS URL")
    install_cmd.add_argument("--cache", type=Path, required=True)
    install_cmd.add_argument("--scope", default="jp")
    install_cmd.add_argument("--allow-loopback-http", action="store_true", help="local test server only")
    rollback_cmd = sub.add_parser("rollback", help="activate the previous verified snapshot")
    rollback_cmd.add_argument("--cache", type=Path, required=True)
    rollback_cmd.add_argument("--scope", default="jp")

    query = sub.add_parser("query", help="query SQLite offline by date and area or location")
    database_options(query)
    query.add_argument("--from", dest="start", required=True)
    query.add_argument("--to", dest="end", required=True)
    query.add_argument("--as-of", default=today_in_japan(), help="JST alert evaluation date")
    query.add_argument("--region")
    query.add_argument("--center", nargs=2, type=float, metavar=("LAT", "LON"))
    query.add_argument("--radius-km", type=float)
    query.add_argument("--accuracy-m", type=float)
    translate = sub.add_parser("label", help="look up a localized label with fallback")
    database_options(translate)
    translate.add_argument("entity_type")
    translate.add_argument("entity_id")
    translate.add_argument("locale")
    translate.add_argument("--original")
    return parser, parser.parse_args(argv)


def execute(args):
    command = args.command
    if command == "validate":
        from .core import read_json
        from .dataset import read_snapshot, validate_snapshot
        dataset = read_json(args.exchange) if args.exchange else read_snapshot()
        validate_snapshot(dataset)
        return {"valid": True, "activities": len(dataset["activities"]), "habitat": len(dataset["habitat"]),
                "alerts": len(dataset["alerts"])}
    if command == "build":
        from .dataset import read_snapshot, subset
        from .release import build_pack
        return {"manifest": str(build_pack(subset(read_snapshot(), args.prefecture, args.layer), args.out))}
    if command == "build-mobile":
        from .dataset import read_snapshot, subset
        from .mobile import build_mobile_pack
        return {"manifest": str(build_mobile_pack(subset(read_snapshot(), None, "all"), args.out))}
    if command == "build-release":
        from .release import build_release
        return {"manifests": list(map(str, build_release(args.out, args.expected_tag)))}
    if command == "verify-pack":
        from .release import verify_pack
        return verify_pack(args.manifest)
    if command == "sync":
        from .sync import stage_updates
        return stage_updates(args.out, args.input, args.source)
    if command == "install":
        path = install(args.manifest, args.cache, expected_scope=args.scope, allow_loopback=args.allow_loopback_http)
        return {"installed": str(path)}
    if command == "rollback":
        return {"active": str(rollback(args.cache, args.scope))}
    path = args.db if args.db is not None else active_database(args.cache, args.scope)
    with closing(open_snapshot(path)) as db:
        if command == "label":
            return localized(db, args.entity_type, args.entity_id, args.locale, args.original)
        return query_reports(db, args.start, args.end, args.region, center=args.center, radius_km=args.radius_km,
                             accuracy_m=args.accuracy_m, as_of=args.as_of)


def main(argv=None):
    parser, args = arguments(argv)
    try:
        result = execute(args)
    except (ValueError, OSError, sqlite3.Error, URLError) as exc:
        parser.exit(1, f"japan-bear-data: {exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
