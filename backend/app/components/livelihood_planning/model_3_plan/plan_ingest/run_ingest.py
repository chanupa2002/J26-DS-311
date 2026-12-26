"""Command-line entry point for local plan ingestion."""

from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[5]))

from app.components.livelihood_planning.model_3_plan.plan_ingest import config
from app.components.livelihood_planning.model_3_plan.plan_ingest.docx_to_json import (
    SECTION_ORDER,
    convert_all,
)
from app.components.livelihood_planning.model_3_plan.plan_ingest.validate import (
    accept_source_error,
    validate_all,
)

PACKAGE_IMPORTS = {"RapidFuzz": "rapidfuzz", "python-docx": "docx"}


def _result(name: str, passed: bool, next_step: str = "") -> bool:
    status = "PASS" if passed else "FAIL"
    message = f"{status} {name}"
    if not passed and next_step:
        message += f" - {next_step}"
    print(message)
    return passed


def _is_ignored(path: Path) -> bool:
    relative_path = path.relative_to(config.REPO_ROOT)
    process = subprocess.run(
        [
            "git",
            "-C",
            str(config.REPO_ROOT),
            "check-ignore",
            "--quiet",
            str(relative_path),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    return process.returncode == 0


def init_workspace() -> int:
    for directory in config.DATA_DIRECTORIES:
        directory.mkdir(parents=True, exist_ok=True)
    ignored = _is_ignored(config.DATA_LOCAL_DIR / "ignore-check.txt")
    _result(
        "private paths are ignored by git",
        ignored,
        "Check model_3_plan/.gitignore.",
    )
    print(f"Created {len(config.DATA_DIRECTORIES)} private data folders.")
    return 0 if ignored else 1


def _check_packages() -> bool:
    missing = []
    for package, module in PACKAGE_IMPORTS.items():
        try:
            installed = importlib.util.find_spec(module) is not None
        except (ImportError, ModuleNotFoundError):
            installed = False
        if not installed:
            missing.append(package)
    return _result(
        "Python packages",
        not missing,
        "Install backend/requirements.txt. Missing: " + ", ".join(missing),
    )


def _check_environment() -> bool:
    values = config.environment_values()
    missing = [name for name, value in values.items() if not value]
    return _result(
        "environment variable names are present",
        not missing,
        "Add missing names to backend/.env: " + ", ".join(missing),
    )


def _check_supabase_key_role() -> bool:
    role = config.supabase_key_role(config.environment_values()["SUPABASE_KEY"])
    return _result(
        f"SUPABASE_KEY role is {role}",
        role == "service_role",
        "SUPABASE_KEY must be service_role; stop before adding another secret.",
    )


def _check_template() -> bool:
    return _result(
        "Model 3 template schema exists",
        config.TEMPLATE_SCHEMA_PATH.is_file(),
        "Place template_schema.json in model_3_plan/template/.",
    )


def _check_git_ignore() -> bool:
    passed = _is_ignored(config.DATA_LOCAL_DIR / "ignore-check.txt")
    return _result(
        "Model 3 data_local is ignored by git",
        passed,
        "Inspect model_3_plan/.gitignore.",
    )


def _check_json_raw_ignore() -> bool:
    return _result(
        "Model 3 json_raw is ignored by git",
        _is_ignored(config.JSON_RAW_DIR / "ignore-check.json"),
        "Inspect model_3_plan/.gitignore.",
    )


def _check_no_tracked_private_data() -> bool:
    relative = config.DATA_LOCAL_DIR.relative_to(config.REPO_ROOT)
    process = subprocess.run(
        ["git", "-C", str(config.REPO_ROOT), "ls-files", str(relative)],
        check=False,
        capture_output=True,
        text=True,
    )
    return _result(
        "no file under Model 3 data_local is tracked by git",
        process.returncode == 0 and not process.stdout.strip(),
        "Remove private data from the Git index without deleting local files.",
    )


def _check_docx_raw() -> bool:
    exists = config.DOCX_RAW_DIR.is_dir()
    count = len(list(config.DOCX_RAW_DIR.glob("*.docx"))) if exists else 0
    return _result(
        f"docx_raw exists ({count} DOCX files)",
        exists,
        "Run init to create data_local/docx_raw.",
    )


def doctor() -> int:
    from .mask import check_clean, check_leaks
    from .upload import database_checks
    try:
        count_ok = database_checks()["row_count_matches"]
    except Exception:
        count_ok = False
    try:
        from ..retrieval import check_index_count
        chunks_ok = check_index_count()
    except Exception:
        chunks_ok = False
    checks = [
        _result("plan_chunks_row_count", chunks_ok),
        _result("plan_documents_row_count", count_ok),
        _result("clean_json_private_fields", check_clean()),
        _result("clean_json_leak_scan", check_leaks()),
        _check_packages(),
        _check_environment(),
        _check_supabase_key_role(),
        _check_template(),
        _check_git_ignore(),
        _check_json_raw_ignore(),
        _check_no_tracked_private_data(),
        _check_docx_raw(),
    ]
    return 0 if all(checks) else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Local business-plan ingestion")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init")
    commands.add_parser("doctor")
    commands.add_parser("docx-to-json")
    commands.add_parser("validate")
    commands.add_parser("report")
    commands.add_parser("mask")
    commands.add_parser("canonicalise")
    commands.add_parser("upload")
    accept = commands.add_parser("accept")
    accept.add_argument("--plan", required=True)
    accept.add_argument("--check", required=True)
    accept.add_argument("--note", required=True)
    return parser


def convert_command() -> int:
    report = convert_all()
    print(f"Plans read: {report['plans_read']}")
    print(f"Structural issues: {len(report['structural_issues'])}")
    for issue in report["structural_issues"]:
        print(f"File {issue['file_order']} | section {issue['section']} | {issue['kind']}")
    return 0


def validate_command() -> int:
    report = validate_all()
    for plan in report["plans"]:
        print(f"{plan['plan_id']}: {plan['status']}")
        for issue in plan["hard_failures"]:
            fields = ",".join(issue["fields"])
            print(
                f"{plan['plan_id']} | {issue['check']} | {fields} | "
                f"expected={issue['expected']} | found={issue['found']}"
            )
        if plan["second_year_growth_pct"] is not None:
            print(
                f"{plan['plan_id']} | second_year_growth_pct | "
                f"{plan['second_year_growth_pct']}"
            )
    return 0


def report_command() -> int:
    paths = sorted(config.JSON_RAW_DIR.glob("plan_*.json"))
    section_counts = {section: Counter() for section in SECTION_ORDER}
    for path in paths:
        with path.open("r", encoding="utf-8") as stream:
            plan = json.load(stream)
        for section in SECTION_ORDER:
            section_counts[section][plan.get("sections", {}).get(section, {}).get("status", "not_in_plan")] += 1
    validation = {
        "status_counts": {"pass": 0, "pass_with_notes": 0, "review": 0},
        "hard_failure_counts": {},
        "soft_note_counts": {},
        "ratio_definitions": {},
    }
    if config.VALIDATION_REPORT_PATH.is_file():
        with config.VALIDATION_REPORT_PATH.open("r", encoding="utf-8") as stream:
            validation = json.load(stream)
    print(f"Plans read: {len(paths)}")
    for section in SECTION_ORDER:
        counts = section_counts[section]
        print(f"{section}: value={counts['value']} blank_in_plan={counts['blank_in_plan']} not_in_plan={counts['not_in_plan']}")
    statuses = validation.get("status_counts", {})
    print(
        "Validation status: "
        f"pass={statuses.get('pass', 0)} "
        f"pass_with_notes={statuses.get('pass_with_notes', 0)} "
        f"review={statuses.get('review', 0)}"
    )
    for check, count in sorted(validation.get("hard_failure_counts", {}).items()):
        print(f"hard {check}: {count}")
    for check, count in sorted(validation.get("soft_note_counts", {}).items()):
        print(f"soft {check}: {count}")
    print(f"accepted_source_error: {sum(validation.get('accepted_counts', {}).values())}")
    for check, count in sorted(validation.get("accepted_counts", {}).items()):
        print(f"accepted_source_error {check}: {count}")
    for check in ("typed_formula_mismatch", "sector_missing", "variable_cost_ge_revenue", "year2_lt_year1", "multi_product"):
        ids = [p["plan_id"] for p in validation.get("plans", []) if any(n["check"] == check for n in p["soft_notes"])]
        print(f"{check}: {len(ids)} " + " ".join(ids))
    for field, result in sorted(validation.get("ratio_definitions", {}).items()):
        print(
            f"ratio {field}: matches={result['matches']} "
            f"compared={result['compared']} kept={result['kept']}"
        )
    return 0


def main() -> int:
    args = build_parser().parse_args()
    if args.command == "upload":
        from .upload import upload_all, database_checks
        try:
            result = upload_all()
            for failure in result["failures"]:
                print(failure["plan_id"], *failure["patterns"])
            for key in ("files_checked", "plans_checked", "rows_uploaded", "rows_in_table", "duplicates", "private_key_check", "uploaded_ids_present", "leak_hits"):
                if key in result:
                    print(key, int(result[key]))
            if result["failures"] or not result["rows_uploaded"]:
                return 1
            checks = database_checks()
            print("rls", checks["rls"])
            print("anon_read", checks["anon_read"])
            return 0 if result["private_key_check"] and result["uploaded_ids_present"] and result["leak_hits"] == 0 else 1
        except Exception:
            print("upload_check_failed", 1)
            return 1
    if args.command == "canonicalise":
        from .canonicalise import canonicalise_all
        if not all(_is_ignored(config.DATA_LOCAL_DIR / name) for name in ("embedding_cache.json", "item_clusters_review.csv")):
            print("canonical_private_paths 0")
            return 1
        try:
            from .mask import check_leaks
            if not check_leaks():
                print("clean_json_leak_scan", 0)
                return 1
            from ..privacy import load_profiles
            fields = json.loads(config.TEMPLATE_SCHEMA_PATH.read_text(encoding="utf-8"))["private_fields"]
            plans = [(p.stem, json.loads(p.read_text(encoding="utf-8"))) for p in config.JSON_DIR.glob("plan_*.json")]
            profiles = load_profiles(config.JSON_RAW_DIR, fields, plans)
            report, calls = canonicalise_all(privacy_profiles=profiles)
        except RuntimeError:
            print("embedding_failed 1")
            return 1
        for category, counts in report.items():
            print(category, *counts["distribution"])
            for row in counts["sweep"]:
                print(category, row["threshold"], row["clusters"], row["single_member_clusters"], row["largest_cluster"])
            print(category, counts["threshold"], int(counts["needs_review"]), counts["items"], counts["unique_names"],
                  counts["clusters"], counts["single_member_clusters"], counts["largest_cluster"], counts["guard_blocked"])
        print("embedding_api_calls", calls)
        return 0
    if args.command == "mask":
        from .mask import mask_all
        report = mask_all()
        print("plans_read", report["plans_read"])
        print("plans_saved", report["plans_saved"])
        print("plans_refused", len(report["plans_refused"]))
        for plan in report["plans_refused"]:
            print(plan["plan_id"], *plan["patterns"])
        for section, count in report["fields_removed_per_section"].items():
            print(section, count)
        return 0
    if args.command == "init":
        return init_workspace()
    if args.command == "doctor":
        return doctor()
    if args.command == "docx-to-json":
        return convert_command()
    if args.command == "validate":
        return validate_command()
    if args.command == "report":
        return report_command()
    if args.command == "accept":
        path = config.DATA_LOCAL_DIR / "accepted_source_errors.csv"
        if not _is_ignored(path):
            print("accepted_source_errors_not_ignored")
            return 1
        try:
            accept_source_error(args.plan, args.check, args.note, path)
        except ValueError:
            print("invalid_accept_code")
            return 1
        print(f"{args.plan} {args.check} 1")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
