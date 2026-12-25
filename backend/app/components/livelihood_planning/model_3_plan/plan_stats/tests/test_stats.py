"""Known arithmetic and leave-one-plan-out tests; no network."""
import json
import pytest

from app.components.livelihood_planning.model_3_plan.plan_stats.compute import (
    summary, shrinkage, bootstrap, compute_all, plan_values,
)
from app.components.livelihood_planning.model_3_plan.plan_stats.run_stats import upload_ranges


def test_quartiles_fences_and_shrinkage():
    result = summary([1, 2, 3, 4, 100], [1, 2, 3, 4, 100])
    assert (result["q1"], result["median"], result["q3"], result["iqr"]) == (2, 3, 4, 2)
    assert (result["lower_fence"], result["upper_fence"]) == (-1, 7)
    assert shrinkage(5, 100, 200) == pytest.approx(166.6666667)
    assert bootstrap([1, 2, 3, 4, 100]) == bootstrap([1, 2, 3, 4, 100])
    assert summary([1, 2, 3, 4], [1, 2, 3, 4]) == {
        "n": 4, "shrunk_value": 2.5, "status": "insufficient_n",
    }


def plan(value, multi=False):
    return {"sections": {
        "2.1": {"data": {"selected": "test"}},
        "3.1": {"data": {"total_sales_revenue_rs": value}},
        "4.1": {"data": {"multi_product": multi, "formula_values": {
            "uvc_rs": {"used": 35}, "con_rs": {"used": 85}},
            "usp_rs": 120, "total_variable_cost_rs": 17500, "total_fixed_cost_rs": 21000}},
        "4.2": {"data": {"total_values": {"used": 100000}}},
    }}


def write_plans(directory, values):
    directory.mkdir()
    for i, value in enumerate(values, 1):
        (directory / f"plan_{i:03d}.json").write_text(json.dumps(plan(value)), encoding="utf-8")


def test_leave_one_out_extreme_and_insufficient(tmp_path):
    source, output = tmp_path / "json", tmp_path / "stats"
    write_plans(source, [1, 2, 3, 4])
    report = compute_all(source, output)
    assert report["flagged"] == report["values_tested"] == 0
    for i, value in ((5, 5), (6, 100)):
        (source / f"plan_{i:03d}.json").write_text(json.dumps(plan(value)), encoding="utf-8")
    compute_all(source, output)
    flags = json.loads((output / "plan_flags.json").read_text())
    note = next(f for f in flags["plan_006"] if f["metric"] == "monthly_sales")
    # Without the held-out 100: Q1=2 Q3=4, upper=7.
    assert note["direction"] == "high"
    assert note["distance_iqr"] == 46.5
    assert note["low_evidence"] is False


def test_multi_product_exclusion_and_financials():
    values = plan_values(plan(60000, multi=True))
    assert values["unit_variable_cost"] is None
    assert values["monthly_net_profit"] == 21500
    assert values["net_margin_ratio"] == pytest.approx(21500 / 60000)
    assert values["payback_months"] == pytest.approx(100000 / 21500)
    assert plan_values(plan(60000))["unit_variable_cost"] == 35


def test_s2_thin_sector_uses_pooled_low_evidence(tmp_path):
    source, output = tmp_path / "json", tmp_path / "stats"
    write_plans(source, [1, 2, 3, 4, 5, 100])
    path = source / "plan_006.json"
    sample = json.loads(path.read_text())
    sample["sections"]["2.1"]["data"]["selected"] = "thin"
    path.write_text(json.dumps(sample), encoding="utf-8")
    compute_all(source, output)
    flags = json.loads((output / "plan_flags.json").read_text())
    assert next(f for f in flags["plan_006"] if f["metric"] == "monthly_sales")["low_evidence"]


def test_missing_table_upload_stops_without_write(capsys):
    class Missing(Exception):
        code = "42P01"
    class Fake:
        def table(self, name): return self
        def select(self, fields): return self
        def limit(self, n): return self
        def execute(self): raise Missing()
    assert upload_ranges(Fake()) == 1
    assert capsys.readouterr().out.strip() == "run the SQL file first"
