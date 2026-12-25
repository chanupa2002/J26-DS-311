import json
import pytest
from app.components.livelihood_planning.model_3_plan.plan_ingest import config
from app.components.livelihood_planning.model_3_plan.plan_ingest.mask import mask_all, check_clean
from test_docx_to_json import _make_plan
from app.components.livelihood_planning.model_3_plan.plan_ingest.docx_to_json import convert_all
from app.components.livelihood_planning.model_3_plan.plan_ingest.validate import validate_all


@pytest.mark.parametrize("text,flag", [
    ("123456789V", "nic_pattern"),
    ("0771234567", "phone_pattern"),
    ("123456789012", "nic_pattern"),
    ("test@example.org", "email_pattern"),
    ("+94 77 123 4567", "phone_pattern"),
    ("", None),
])
def test_mask_private_fields_and_refusal(tmp_path, text, flag):
    source, raw, clean = tmp_path / "docx_raw", tmp_path / "json_raw", tmp_path / "json"
    source.mkdir()
    _make_plan(source / "plan_001.docx")
    convert_all(source, raw, tmp_path / "docx_index.csv")
    validate_all(raw, raw / "validation_report.json")
    path = raw / "plan_001.json"
    plan = json.loads(path.read_text(encoding="utf-8"))
    plan["sections"]["1.2"]["data"]["district"] = {"en": "Test District"}
    plan["sections"]["1.2"]["data"]["unexpected_private"] = "private"
    plan["original_filename"] = "private.docx"
    plan["sections"]["2.5"]["data"]["test_text"] = {"en": text}
    plan["sections"]["4.1"]["data"]["test_cost_rs"] = 1350000
    path.write_text(json.dumps(plan), encoding="utf-8")
    before = path.read_bytes()
    clean.mkdir()
    (clean / "plan_001.json").write_text("old", encoding="utf-8")
    report = mask_all(raw, clean, config.TEMPLATE_SCHEMA_PATH)
    assert path.read_bytes() == before
    if flag:
        assert report["plans_saved"] == 0
        assert flag in report["plans_refused"][0]["patterns"]
        assert not (clean / "plan_001.json").exists()
    else:
        assert report["plans_saved"] == 1
        saved = json.loads((clean / "plan_001.json").read_text(encoding="utf-8"))
        assert saved["sections"]["1.2"] == {"data": {"district": {"en": "Test District"}}}
        assert "original_filename" not in saved
        assert saved["sections"]["2.2"]["data"] == {}
        assert saved["sections"]["4.1"] == plan["sections"]["4.1"]
        assert saved["validation_status"] == "pass_with_notes"
        assert check_clean(clean)
        saved["sections"]["1.2"]["data"]["nic_number"] = None
        (clean / "plan_001.json").write_text(json.dumps(saved), encoding="utf-8")
        assert not check_clean(clean)
