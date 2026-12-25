"""Tests for the isolated Stage 0 plan-ingestion setup."""

from app.components.livelihood_planning.model_3_plan.plan_ingest import (
    config,
    run_ingest,
)


def test_paths_stay_inside_model_3():
    assert config.PLAN_INGEST_DIR.parent == config.MODEL_3_DIR
    assert config.DATA_LOCAL_DIR.parent == config.MODEL_3_DIR
    assert config.TEMPLATE_SCHEMA_PATH.parent == config.MODEL_3_DIR / "template"
    assert config.MIGRATION_PATH.parent == config.MODEL_3_DIR / "sql"
    assert config.REQUIREMENTS_PATH == config.BACKEND_DIR / "requirements.txt"
    assert config.DOCX_RAW_DIR.parent == config.DATA_LOCAL_DIR


def test_embedding_model_uses_the_plan_ingest_default(monkeypatch):
    monkeypatch.delenv("GEMINI_EMBED_MODEL", raising=False)
    monkeypatch.setattr(config, "_load_project_dotenv", lambda: None)

    assert config.gemini_embed_model() == "gemini-embedding-001"
    assert config.EMBEDDING_DIMENSIONS == 768


def test_docx_raw_check_allows_an_empty_folder(monkeypatch, tmp_path, capsys):
    docx_raw = tmp_path / "docx_raw"
    docx_raw.mkdir()
    monkeypatch.setattr(config, "DOCX_RAW_DIR", docx_raw)

    assert run_ingest._check_docx_raw() is True
    assert "PASS docx_raw exists (0 DOCX files)" in capsys.readouterr().out


def test_parser_keeps_local_ingestion_commands():
    parser = run_ingest.build_parser()

    assert parser.parse_args(["init"]).command == "init"
    assert parser.parse_args(["doctor"]).command == "doctor"
    assert parser.parse_args(["docx-to-json"]).command == "docx-to-json"
    assert parser.parse_args(["validate"]).command == "validate"
    assert parser.parse_args(["report"]).command == "report"
