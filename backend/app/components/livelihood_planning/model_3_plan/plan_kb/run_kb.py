"""Manual build, report and optional upload commands."""
import argparse
import json
from . import config
from .build import build_all


def report_counts(report):
    for field in ("plans", "chunks_embedded", "chunks_refused", "embedding_api_calls"):
        print(field, report[field])
    for section, count in report["chunks_per_section"].items():
        print(section, count)
    for item in report["refused"]:
        print(item["plan_id"], item["section"], *item["reasons"])
    print("characters", *report["characters"].values())
    for check in report["sanity"]:
        print(check["plan_id"], -1 if check["closer"] is None else int(check["closer"]), check["own"], check["other"])
    for check in report.get("sanity_ten", []):
        print("sanity_ten", check["plan_id"], -1 if check["closer"] is None else int(check["closer"]), check["own"], check["other"])
    for key in ("sanity_share", "sanity_ten_share"):
        print(key, report.get(key, 0))
    for rule, count in report.get("refusals_by_rule", {}).items():
        print(rule, count)
    for pid in report.get("plans_without_summary", []):
        print(pid, "summary_missing")


def upload(client=None, directory=None):
    directory = directory or config.OUTPUT_DIR
    if client is None:
        from app.core.database import get_supabase
        client = get_supabase()
    try:
        client.table("plan_chunks").select("chunk_id").limit(1).execute()
    except Exception as exc:
        if str(getattr(exc, "code", "")) in {"42P01", "PGRST205"}:
            print("run the SQL file first")
        else:
            print("table_check_failed", 1)
        return 1
    chunks = json.loads((directory / "chunks.json").read_text(encoding="utf-8"))
    for start in range(0, len(chunks), 100):
        client.table("plan_chunks").upsert(chunks[start:start + 100], on_conflict="chunk_id").execute()
    print("chunks_uploaded", len(chunks))
    return 0


def main():
    parser = argparse.ArgumentParser(description="Plan knowledge base")
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("build", "upload", "report"):
        commands.add_parser(command)
    args = parser.parse_args()
    try:
        if args.command == "build":
            report_counts(build_all())
        elif args.command == "report":
            report_counts(json.loads((config.OUTPUT_DIR / "kb_report.json").read_text(encoding="utf-8")))
        else:
            return upload()
    except RuntimeError as exc:
        code = str(exc)
        print(code if code.startswith("kb_embedding_failed ") else "kb_check_failed 1")
        return 1
    except Exception:
        print("kb_check_failed", 1)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
