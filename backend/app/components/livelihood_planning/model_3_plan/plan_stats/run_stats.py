"""Manual CLI for local feasibility computation and optional reference upload."""
import argparse
import json
from datetime import datetime, timezone

from . import config
from .compute import compute_all


def print_counts(node, prefix=""):
    for key, value in node.items():
        name = prefix + key
        if isinstance(value, dict):
            print_counts(value, name + ".")
        else:
            print(name, value)


def upload_ranges(client=None):
    if client is None:
        from app.core.database import get_supabase
        client = get_supabase()
    try:
        client.table("feasibility_ranges").select("group_type").limit(1).execute()
    except Exception as exc:
        if str(getattr(exc, "code", "")) in {"42P01", "PGRST205"}:
            print("run the SQL file first")
            return 1
        print("table_check_failed", 1)
        return 1
    references = json.loads((config.OUTPUT_DIR / "feasibility_ranges.json").read_text(encoding="utf-8"))
    fields = ("group_type", "group_key", "metric", "sector", "n", "q1", "median", "q3", "lower_fence", "upper_fence",
              "median_ci_low", "median_ci_high", "shrunk_value", "status")
    now = datetime.now(timezone.utc).isoformat()
    rows = [{**{key: row.get(key) for key in fields}, "source": "computed",
             "updated_at": now, "edited_by": None, "edited_at": None} for row in references]
    if rows:
        client.table("feasibility_ranges").upsert(rows, on_conflict="group_type,group_key,metric,sector").execute()
    print("ranges_uploaded", len(rows))
    return 0


def main():
    parser = argparse.ArgumentParser(description="Observed-plan feasibility statistics")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("compute")
    commands.add_parser("upload-ranges")
    args = parser.parse_args()
    if args.command == "compute":
        print_counts(compute_all())
        return 0
    try:
        return upload_ranges()
    except Exception:
        print("ranges_upload_failed", 1)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
