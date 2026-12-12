"""Tests for the isolated Stage 0 plan-ingestion setup."""

from types import SimpleNamespace

import pytest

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


def test_embedding_model_uses_the_plan_ingest_default(monkeypatch):
    monkeypatch.delenv("GEMINI_EMBED_MODEL", raising=False)
    monkeypatch.setattr(config, "_load_project_dotenv", lambda: None)

    assert config.gemini_embed_model() == "gemini-embedding-001"
    assert config.EMBEDDING_DIMENSIONS == 768


def test_vision_model_is_required(monkeypatch):
    monkeypatch.delenv("GEMINI_VISION_MODEL", raising=False)
    monkeypatch.setattr(config, "_load_project_dotenv", lambda: None)

    with pytest.raises(RuntimeError, match="GEMINI_VISION_MODEL"):
        config.gemini_vision_model()


def test_vision_test_image_is_an_in_memory_png():
    image = run_ingest._vision_test_image()

    assert image.startswith(b"\x89PNG\r\n\x1a\n")
    assert len(image) > 100


def test_doctor_vision_check_reads_test_text(monkeypatch, capsys):
    captured = {}

    class FakeModels:
        calls = 0

        def generate_content(self, **kwargs):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("503 UNAVAILABLE")
            captured.update(kwargs)
            return SimpleNamespace(text="TEST 123")

    models = FakeModels()
    monkeypatch.setattr(
        run_ingest,
        "create_gemini_client",
        lambda: SimpleNamespace(models=models),
    )
    monkeypatch.setattr(run_ingest.time, "sleep", lambda delay: None)
    monkeypatch.setattr(
        config, "gemini_vision_model", lambda: "test-vision-model"
    )

    assert run_ingest._check_gemini_vision() is True
    assert models.calls == 2
    assert captured["model"] == "test-vision-model"
    assert "PASS Gemini vision call (test-vision-model)" in capsys.readouterr().out
