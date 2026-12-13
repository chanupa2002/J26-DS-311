"""Command-line entry point for local plan ingestion."""

from __future__ import annotations

import argparse
import importlib.util
import subprocess
import sys
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[5]))

from app.core.database import get_supabase
from app.components.livelihood_planning.model_2_swot.gemini_client import (
    create_gemini_client,
)
from app.components.livelihood_planning.model_2_swot.writer import (
    _safe_exception_message,
)
from app.components.livelihood_planning.model_3_plan.plan_ingest import config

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


def _check_gemini_text() -> bool:
    try:
        from google.genai import types

        client = create_gemini_client()
        response = client.models.generate_content(
            model=config.gemini_text_model(),
            contents="Reply with OK.",
            config=types.GenerateContentConfig(
                temperature=0,
                max_output_tokens=8,
            ),
        )
        passed = bool(str(response.text or "").strip())
    except Exception as exception:
        return _result(
            "Gemini text call",
            False,
            "Check the key and GEMINI_TEXT_MODEL "
            f"({type(exception).__name__}: "
            f"{_safe_exception_message(exception)}).",
        )
    return _result("Gemini text call", passed, "Check GEMINI_TEXT_MODEL.")


def _check_gemini_embedding() -> bool:
    try:
        from google.genai import types

        client = create_gemini_client()
        response = client.models.embed_content(
            model=config.gemini_embed_model(),
            contents="plan ingestion health check",
            config=types.EmbedContentConfig(
                task_type="RETRIEVAL_QUERY",
                output_dimensionality=config.EMBEDDING_DIMENSIONS,
            ),
        )
        values = response.embeddings[0].values
        passed = len(values) == config.EMBEDDING_DIMENSIONS
    except Exception as exception:
        return _result(
            "Gemini embedding call",
            False,
            "Check the key and GEMINI_EMBED_MODEL "
            f"({type(exception).__name__}: "
            f"{_safe_exception_message(exception)}).",
        )
    return _result(
        "Gemini embedding call",
        passed,
        "The embedding response must contain 768 values.",
    )


def _check_supabase() -> bool:
    try:
        get_supabase().table("plan_documents").select("plan_id").limit(1).execute()
    except Exception as exception:
        return _result(
            "Supabase and plan_documents table",
            False,
            "Run model_3_plan/sql/20261213_create_plan_documents.sql in Supabase "
            f"and check shared credentials ({type(exception).__name__}).",
        )
    return _result("Supabase and plan_documents table", True)


def _check_git_ignore() -> bool:
    passed = _is_ignored(config.DATA_LOCAL_DIR / "ignore-check.txt")
    return _result(
        "Model 3 data_local is ignored by git",
        passed,
        "Inspect model_3_plan/.gitignore.",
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
    checks = [
        _check_packages(),
        _check_environment(),
        _check_supabase_key_role(),
        _check_template(),
        _check_gemini_text(),
        _check_gemini_embedding(),
        _check_supabase(),
        _check_git_ignore(),
        _check_docx_raw(),
    ]
    return 0 if all(checks) else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Local business-plan ingestion")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init")
    commands.add_parser("doctor")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if args.command == "init":
        return init_workspace()
    if args.command == "doctor":
        return doctor()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
