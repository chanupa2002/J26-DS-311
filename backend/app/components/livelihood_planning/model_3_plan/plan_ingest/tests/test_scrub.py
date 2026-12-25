"""Shared scrubbing with fake private values; no network."""
import json
from app.components.livelihood_planning.model_3_plan.plan_ingest.mask import mask_all, check_leaks
from app.components.livelihood_planning.model_3_plan.privacy import load_profiles, scan_document
from app.components.livelihood_planning.model_3_plan.plan_ingest import config


def raw_plan(tmp_path, nic=False):
    raw, clean = tmp_path / "json_raw", tmp_path / "json"
    raw.mkdir()
    plan = {"plan_id": "plan_001", "validation_status": "pass", "sections": {
        "1.2": {"data": {"district": {"en": "Badulla"},
                         "entrepreneur_full_name": {"en": "Zorvenda Orvella"}}},
        "2.7": {"data": {"rows": [{"who": {"en": "Zorvenda Orvella"},
                                  "nature_of_activity": {"en": "Officer"},
                                  "monthly_wage_rs": 1350000}]}},
        "3.2": {"data": {"pricing": {"en": "Zorvenda Orvella. Orvella. Badulla therefore."},
                         "delivery_method": {"en": "123456789V" if nic else "Local"}}},
        "4.1": {"data": {"units": 5, "quantity": {"en": "5 kg"}, "cost_rs": 1350000,
                         "net_profit_ratio": .25, "formula_values": {"uvc_rs": {"used": 35}}}},
    }}
    (raw / "plan_001.json").write_text(json.dumps(plan), encoding="utf-8")
    return raw, clean, plan


def test_scrub_full_and_rare_names_person_cells_preserves_numbers(tmp_path):
    raw, clean, plan = raw_plan(tmp_path)
    report = mask_all(raw, clean)
    assert report["plans_saved"] == 1
    saved = json.loads((clean / "plan_001.json").read_text(encoding="utf-8"))
    assert saved["sections"]["3.2"]["data"]["pricing"]["en"] == "[NAME]. [NAME]. Badulla therefore."
    row = saved["sections"]["2.7"]["data"]["rows"][0]
    assert row["who"] == {"en": "[NAME]"}
    assert row["nature_of_activity"] == {"en": "Officer"}
    assert row["monthly_wage_rs"] == 1350000
    assert saved["sections"]["4.1"] == plan["sections"]["4.1"]
    fields = json.loads(config.TEMPLATE_SCHEMA_PATH.read_text())["private_fields"]
    profiles = load_profiles(raw, fields, [("plan_001", saved)])
    assert scan_document(saved, profiles["plan_001"]) == []
    assert check_leaks(clean, raw_dir=raw)
    assert report["redactions_per_rule"]["full_name"] == 1
    assert report["redactions_per_rule"]["name_word_rare"] == 1
    assert report["redactions_per_rule"]["person_name_cell"] == 1


def test_nic_still_refuses_after_scrub(tmp_path):
    raw, clean, _ = raw_plan(tmp_path, nic=True)
    report = mask_all(raw, clean)
    assert report["plans_saved"] == 0
    assert "number_pattern" in report["plans_refused"][0]["patterns"]
    assert not (clean / "plan_001.json").exists()


def test_canonical_label_cannot_reintroduce_another_plans_private_word(tmp_path):
    from app.components.livelihood_planning.model_3_plan.plan_ingest.canonicalise import canonicalise_all
    from collections import defaultdict
    clean = tmp_path / "json"
    clean.mkdir()
    profiles = {}
    for pid, names in (("plan_001", ["orvella"]), ("plan_002", ["zorvenda", "zorvenda"])):
        plan = {"plan_id": pid, "sections": {"4.1": {"data": {"variable_costs": [
            {"item": {"en": name}} for name in names]}}}}
        (clean / (pid + ".json")).write_text(json.dumps(plan), encoding="utf-8")
        profiles[pid] = {"rare": defaultdict(set), "names": [], "addresses": [], "numbers": []}
    profiles["plan_001"]["rare"]["zorvenda"] = {"name_word_rare"}
    canonicalise_all(clean, tmp_path / "cache.json", tmp_path / "review.csv",
                     embed=lambda _: [1.] + [0.] * 767, privacy_profiles=profiles)
    saved = json.loads((clean / "plan_001.json").read_text())
    assert saved["sections"]["4.1"]["data"]["variable_costs"][0]["canonical_name"] == "[NAME]"
    assert scan_document(saved, profiles["plan_001"]) == []
