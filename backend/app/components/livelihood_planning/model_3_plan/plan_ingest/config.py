"""Configuration for the local plan-ingestion tool."""

from __future__ import annotations

import base64
import binascii
import json
import os
from pathlib import Path

from app.core.config import settings
from app.components.livelihood_planning.model_2_swot.gemini_client import (
    _load_project_dotenv,
    get_gemini_api_key,
    get_gemini_text_model,
)

PLAN_INGEST_DIR = Path(__file__).resolve().parent
MODEL_3_DIR = PLAN_INGEST_DIR.parent
COMPONENT_DIR = MODEL_3_DIR.parent
BACKEND_DIR = COMPONENT_DIR.parents[2]
REPO_ROOT = BACKEND_DIR.parent

TEMPLATE_SCHEMA_PATH = MODEL_3_DIR / "template" / "template_schema.json"
MIGRATION_PATH = MODEL_3_DIR / "sql" / "20261213_create_plan_documents.sql"
REQUIREMENTS_PATH = BACKEND_DIR / "requirements.txt"

DATA_LOCAL_DIR = MODEL_3_DIR / "data_local"
DOCX_RAW_DIR = DATA_LOCAL_DIR / "docx_raw"
JSON_DIR = DATA_LOCAL_DIR / "json"
JSON_RAW_DIR = DATA_LOCAL_DIR / "json_raw"
TRUTH_DIR = DATA_LOCAL_DIR / "truth"
DOCX_INDEX_PATH = DATA_LOCAL_DIR / "docx_index.csv"
CONVERSION_REPORT_PATH = JSON_RAW_DIR / "conversion_report.json"
VALIDATION_REPORT_PATH = JSON_RAW_DIR / "validation_report.json"

DATA_DIRECTORIES = (DOCX_RAW_DIR, JSON_RAW_DIR, JSON_DIR, TRUTH_DIR)

SEED_THRESHOLD = 0.75
CANONICAL_THRESHOLD_SWEEP = (0.80, 0.82, 0.84, 0.86, 0.88, 0.90, 0.92, 0.94, 0.96)
CANONICAL_THRESHOLDS = {"variable_cost": None, "fixed_cost": None, "product": None, "asset": None}
DEFAULT_EMBED_MODEL = "gemini-embedding-001"
EMBEDDING_DIMENSIONS = 768


def supabase_key_role(key: str | None) -> str:
    value = str(key or "").strip()
    if value.startswith("sb_secret_"):
        return "service_role"
    if value.startswith("sb_publishable_"):
        return "anon"
    parts = value.split(".")
    if len(parts) != 3:
        return "unknown"
    try:
        payload = parts[1] + "=" * (-len(parts[1]) % 4)
        decoded = base64.urlsafe_b64decode(payload.encode("ascii"))
        role = str(json.loads(decoded).get("role") or "").strip()
    except (ValueError, TypeError, UnicodeDecodeError, binascii.Error):
        return "unknown"
    return role if role in {"anon", "service_role"} else "unknown"


def _project_env_value(
    name: str, default: str | None = None
) -> str | None:
    value = os.getenv(name)
    if not value:
        _load_project_dotenv()
        value = os.getenv(name)
    cleaned = str(value).strip() if value is not None else ""
    return cleaned or default


def environment_values() -> dict[str, str]:
    return {
        "GEMINI_API_KEY": str(get_gemini_api_key(required=False) or ""),
        "GEMINI_TEXT_MODEL": str(
            _project_env_value("GEMINI_TEXT_MODEL") or ""
        ),
        "GEMINI_FALLBACK_MODELS": str(
            _project_env_value("GEMINI_FALLBACK_MODELS") or ""
        ),
        "GEMINI_EMBED_MODEL": str(
            _project_env_value("GEMINI_EMBED_MODEL") or ""
        ),
        "SUPABASE_URL": str(settings.supabase_url or ""),
        "SUPABASE_KEY": str(settings.supabase_key or ""),
    }


def gemini_text_model() -> str:
    return get_gemini_text_model()


def gemini_embed_model() -> str:
    return str(
        _project_env_value("GEMINI_EMBED_MODEL", DEFAULT_EMBED_MODEL)
    )
