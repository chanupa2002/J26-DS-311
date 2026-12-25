import copy
import json
from types import SimpleNamespace
import pytest
from app.components.livelihood_planning.model_3_plan.plan_ingest.upload import upload_all
from app.components.livelihood_planning.model_3_plan.plan_ingest import config


class Fake:
    def __init__(self):
        self.rows = {}
        self.writes = 0

    def table(self, name):
        assert name == "plan_documents"
        return self

    def upsert(self, rows, on_conflict):
        assert on_conflict == "plan_id"
        self.writes += 1
        for row in rows:
            self.rows[row["plan_id"]] = copy.deepcopy(row)
        return self

    def select(self, columns):
        return self

    def order(self, column):
        return self

    def range(self, start, end):
        self.bounds = start, end
        return self

    def execute(self):
        start, end = getattr(self, "bounds", (0, 499))
        return SimpleNamespace(data=list(self.rows.values())[start:end + 1])


def write_plan(directory, pid):
    plan = {"plan_id": pid, "validation_status": "pass_with_notes", "sections": {
        "1.2": {"data": {"district": {"en": "Test district"}}},
        "2.1": {"data": {"selected": "services"}},
        "4.1": {"data": {"formula_values": {"uvc_rs": {"used": 35}}}},
    }}
    (directory / (pid + ".json")).write_text(json.dumps(plan), encoding="utf-8")
    raw_dir = directory.parent / "json_raw"
    raw_dir.mkdir(exist_ok=True)
    (raw_dir / (pid + ".json")).write_text(json.dumps(plan), encoding="utf-8")
    return plan


def test_upload_twice_is_idempotent(tmp_path):
    clean = tmp_path / "json"
    clean.mkdir()
    plan = write_plan(clean, "plan_001")
    (tmp_path / "accepted_source_errors.csv").write_text("plan_id,check,note\nplan_001,funds_4_2,private note\n", encoding="utf-8")
    client = Fake()
    for _ in range(2):
        result = upload_all(clean, client)
        assert result["rows_in_table"] == 1
        assert result["duplicates"] == 0
        assert result["private_key_check"]
    row = client.rows["plan_001"]
    assert row["data"] == plan
    assert row["data_layer"] == "observed"
    assert row["accepted_source_errors"] == ["funds_4_2"]
    assert "private note" not in json.dumps(row)


@pytest.mark.parametrize("private_key", [False, True])
def test_one_unsafe_document_blocks_entire_upload(tmp_path, private_key):
    clean = tmp_path / "json"
    clean.mkdir()
    write_plan(clean, "plan_001")
    bad = write_plan(clean, "plan_002")
    if private_key:
        bad["sections"]["1.2"]["data"]["nic_number"] = None
    else:
        bad["sections"]["3.1"] = {"data": {"text": {"en": "123456789V"}}}
    (clean / "plan_002.json").write_text(json.dumps(bad), encoding="utf-8")
    client = Fake()
    result = upload_all(clean, client)
    assert client.writes == 0
    assert result["rows_uploaded"] == 0
    assert result["failures"][0]["plan_id"] == "plan_002"
    assert ("private_key" if private_key else "nic_pattern") in result["failures"][0]["patterns"]
