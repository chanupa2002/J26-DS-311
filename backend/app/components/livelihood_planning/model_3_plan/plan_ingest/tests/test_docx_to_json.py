"""Tests for deterministic DOCX conversion and arithmetic validation."""

from __future__ import annotations

import json
from pathlib import Path

from docx import Document

from app.components.livelihood_planning.model_3_plan.plan_ingest.docx_to_json import (
    convert_all,
)
from app.components.livelihood_planning.model_3_plan.plan_ingest.validate import (
    accept_source_error,
    validate_all,
)


def _table(document: Document, rows: list[list[str]], columns: int | None = None):
    width = columns or max(len(row) for row in rows)
    table = document.add_table(rows=len(rows), cols=width)
    for row_index, values in enumerate(rows):
        for column_index, value in enumerate(values):
            table.cell(row_index, column_index).text = value
    return table


def _make_plan(
    path: Path,
    *,
    omit_heading: str | None = None,
    bad_total: bool = False,
    alternate_uvc: bool = False,
) -> None:
    document = Document()

    def heading(value: str):
        if value != omit_heading:
            document.add_paragraph(f"{value} Test section")

    heading("1.1")
    _table(document, [["Total capital invested", "1000"], ["Gross profit ratio", "20%"]])
    heading("1.2")
    _table(document, [["Full name of the entrepreneur", "Test Person"], ["NIC number", "123456789V"], ["Telephone number", "0712345678"], ["Bank account number", "100200300"]])
    heading("2.1")
    _table(document, [["a. Agriculture", "X"], ["b. Livestock", ""], ["f. Other", ""], ["Specify other", "N/A"]])
    heading("2.2")
    heading("2.3")
    _table(document, [["Business name", "Test Business"], ["Business registration number", "BR-1"], ["Business address", "Test Address"]])
    heading("2.4")
    _table(document, [["X", "Want to earn own money"], ["", "Other (specify)"]])
    heading("2.5")
    _table(document, [["Product/Service", "Description"], ["N/A", "—"]])
    heading("2.6")
    _table(document, [["Strengths", "List strengths\nReliable supply"], ["Weaknesses", "List weaknesses\nHigh delivery cost"], ["Opportunities", "List opportunities\nLocal demand"], ["Threats", "List threats\nPrice changes"]])
    heading("2.7")
    _table(document, [["Who", "Nature of livelihood activity", "Monthly wage"], ["Owner", "Sales", "1000"], ["Total", "", "1000"]])
    heading("2.8")
    _table(document, [["a", "Tools", "1000", "0"], ["", "", "1000", "0"]])
    heading("2.9")
    _table(document, [["1", "Grant", "", ""], ["1.1", "Tool", "1", "1000"], ["1A", "", "", "1000"], ["2", "Savings", "", ""], ["2.1", "", "", "0"], ["2A", "", "", "0"], ["3", "Loan", "", ""], ["3.1", "", "", "250"], ["3A", "", "", "250"], ["4A", "", "", "1250"]])
    heading("3.1")
    _table(document, [["Product/Service", "Buyers", "How do you reach buyers?", "Expected sales volume", "Selling price", "Expected sales revenue"], ["Item", "Local", "Direct", "500", "120", "60000"], ["Total", "", "", "500", "", "60000"]])
    document.add_paragraph("Indicate assumptions: Test assumption")
    heading("3.2")
    _table(document, [["1", "Item"], ["2", "Price"], ["3", "Delivery"], ["4", "Advertising"], ["5", "Personal"], ["6", "Promotion"]])
    heading("4.1")
    uvc, contribution, break_even = ("145.83", "-25.83", "-813.01") if alternate_uvc else ("35", "85", "247.06")
    _table(document, [["Types of variable costs", "Units", "Cost per unit", "Cost"], ["Materials", "500", "35", "17500"], ["VC Total variable cost", "", "", "17500"], ["Types of fixed costs", "", "", ""], ["Salary", "1", "21000", "21000"], ["FC Total fixed cost", "", "", "21000"], ["VC Total variable cost/month", "", "", "17500"], ["FC Total fixed cost/month", "", "", "21000"], ["TC Total cost per month", "", "", "38500"], ["USP Selling price per unit", "", "", "120"], ["UVC Variable cost per unit", "", "", uvc], ["CON Contribution per unit", "", "", contribution], ["UOFBE Break even", "", "", break_even]])
    document.add_paragraph("Assumptions: Test assumption")
    heading("4.2")
    total = "900" if bad_total else "1000"
    _table(document, [["Own money", "1000"], ["Taken out a loan", "0"], ["Program grant", "0"], ["Additional personal investment", "0"], ["Additional loan", "0"], ["Total project investment", total]])
    heading("4.3")
    _table(document, [["Expected sales", "60000", "720000", "792000"], ["Variable cost", "17500", "210000", "231000"], ["Gross profit", "42500", "510000", "561000"], ["Fixed costs", "21000", "252000", "277200"], ["Net profit", "21500", "258000", "283800"]])
    heading("4.4")
    _table(document, [["Name", "Test Certifier"], ["Signature", "Signed"], ["Date", "2026-01-01"]])
    heading("5")
    _table(document, [["No", "Name", "Designation", "Task", "Signature", "Mobile phone no."], ["1", "Test Approver", "Officer", "Review", "Signed", "0700000000"]])
    document.save(path)


def test_full_conversion_keeps_private_fields_and_form_rules(tmp_path):
    source = tmp_path / "docx_raw"
    output = tmp_path / "json_raw"
    source.mkdir()
    _make_plan(source / "plan_001.docx")

    report = convert_all(source, output, tmp_path / "docx_index.csv")
    plan = json.loads((output / "plan_001.json").read_text(encoding="utf-8"))

    assert report["plans_read"] == 1
    assert plan["sections"]["1.2"]["data"]["entrepreneur_full_name"] == {"en": "Test Person"}
    assert plan["sections"]["4.4"]["data"]["certifier_signature"] == {"en": "Signed"}
    assert plan["sections"]["5"]["data"]["rows"][0]["mobile"] == {"en": "0700000000"}
    assert plan["sections"]["2.1"]["data"]["selected"] == "agriculture"
    assert plan["sections"]["2.4"]["data"]["options"][0]["ticked"] is True
    assert plan["sections"]["2.5"]["status"] == "blank_in_plan"
    assert plan["sections"]["2.6"]["data"]["strengths"] == [{"en": "Reliable supply"}]
    assert plan["sections"]["2.8"]["data"]["total_assets_rs"] == 1000
    assert plan["sections"]["2.8"]["data"]["total_liabilities_rs"] == 0
    assert plan["sections"]["2.9"]["data"]["groups"]["g3"]["subtotal_rs"] == 250
    assert plan["sections"]["2.9"]["data"]["total_rs"] == 1250
    assert plan["sections"]["4.1"]["data"]["duplicate_vc_labels"] == 2
    assert plan["sections"]["4.1"]["data"]["duplicate_fc_labels"] == 2
    assert plan["sections"]["4.1"]["data"]["list_total_variable_cost_rs"] == 17500
    assert plan["sections"]["4.1"]["data"]["total_variable_cost_rs"] == 17500
    assert plan["sections"]["4.1"]["data"]["list_total_fixed_cost_rs"] == 21000
    assert plan["sections"]["4.1"]["data"]["total_fixed_cost_rs"] == 21000


def test_correct_hard_checks_pass_and_soft_note_does_not_force_review(tmp_path):
    source = tmp_path / "docx_raw"
    output = tmp_path / "json_raw"
    source.mkdir()
    _make_plan(source / "plan_001.docx")
    convert_all(source, output, tmp_path / "docx_index.csv")

    report = validate_all(output, output / "validation_report.json")
    plan = report["plans"][0]

    assert plan["hard_failures"] == []
    assert plan["soft_notes"]
    assert plan["status"] == "pass_with_notes"


def test_wrong_uvc_is_a_note_and_derived_values_are_used(tmp_path):
    source = tmp_path / "docx_raw"
    output = tmp_path / "json_raw"
    source.mkdir()
    _make_plan(source / "plan_001.docx", alternate_uvc=True)
    convert_all(source, output, tmp_path / "docx_index.csv")

    report = validate_all(output, output / "validation_report.json")
    plan = report["plans"][0]

    assert plan["hard_failures"] == []
    assert plan["status"] == "pass_with_notes"
    mismatches = [n for n in plan["soft_notes"] if n["check"] == "typed_formula_mismatch"]
    assert {n["fields"][0] for n in mismatches} == {"uvc_rs", "con_rs", "uofbe"}
    assert next(n for n in mismatches if n["fields"] == ["uvc_rs"])["convention"] == "uvc_vc_over_usp"
    saved = json.loads((output / "plan_001.json").read_text(encoding="utf-8"))
    block = saved["sections"]["4.1"]["data"]["formula_values"]
    assert block["uvc_rs"]["typed"] == 145.83
    assert block["uvc_rs"]["used"] == block["uvc_rs"]["derived"] == 35
    assert block["con_rs"]["used"] == 85
    assert abs(block["uofbe"]["used"] - 247.0588235294) < 0.0001
    assert block["total_cost_per_month_rs"]["used"] == 38500


def test_accepted_source_error_preserves_numbers_and_note_privacy(tmp_path, capsys):
    source, output = tmp_path / "docx_raw", tmp_path / "json_raw"
    source.mkdir()
    _make_plan(source / "plan_001.docx", bad_total=True)
    convert_all(source, output, tmp_path / "docx_index.csv")
    accepted = tmp_path / "accepted_source_errors.csv"
    accept_source_error("plan_001", "funds_4_2", "Private test explanation", accepted)
    original = accepted.read_bytes()
    accept_source_error("plan_001", "funds_4_2", "Repeated test explanation", accepted)
    assert accepted.read_bytes() == original
    report = validate_all(output, output / "validation_report.json", accepted)
    result = report["plans"][0]
    assert result["hard_failures"] == []
    assert result["status"] == "pass_with_notes"
    note = next(n for n in result["soft_notes"] if n["check"] == "accepted_source_error")
    assert (note["source_check"], note["expected"], note["found"]) == ("funds_4_2", 1000, 900)
    assert report["accepted_counts"] == {"funds_4_2": 1}
    assert "Private test explanation" not in json.dumps(report)
    assert capsys.readouterr().out == ""
    saved = json.loads((output / "plan_001.json").read_text(encoding="utf-8"))
    assert saved["sections"]["4.2"]["data"]["total_values"] == {"typed": 900, "derived": 1000, "used": 1000}


def test_multi_product_marks_every_formula_approximate(tmp_path):
    source, output = tmp_path / "docx_raw", tmp_path / "json_raw"
    source.mkdir()
    path = source / "plan_001.docx"
    _make_plan(path)
    doc = Document(path)
    row = doc.tables[10].add_row()
    for cell, value in zip(row.cells, ["Test item", "Test", "Test", "100", "120", "12000"]):
        cell.text = value
    doc.save(path)
    convert_all(source, output, tmp_path / "docx_index.csv")
    report = validate_all(output, output / "validation_report.json")
    assert any(n["check"] == "multi_product" for n in report["plans"][0]["soft_notes"])
    saved = json.loads((output / "plan_001.json").read_text(encoding="utf-8"))
    costs = saved["sections"]["4.1"]["data"]
    assert costs["multi_product"] is True
    assert all(v["approximate"] for v in costs["formula_values"].values())


def test_nonpositive_contribution_is_null_and_reruns_keep_typed_values(tmp_path):
    source, output = tmp_path / "docx_raw", tmp_path / "json_raw"
    source.mkdir()
    path = source / "plan_001.docx"
    _make_plan(path)
    doc = Document(path)
    doc.tables[12].cell(9, 3).text = "30"
    doc.tables[10].cell(1, 4).text = "30"
    doc.tables[10].cell(1, 5).text = "15000"
    doc.tables[10].cell(2, 5).text = "15000"
    doc.save(path)
    convert_all(source, output, tmp_path / "docx_index.csv")
    report = validate_all(output, output / "validation_report.json")
    checks = {n["check"] for n in report["plans"][0]["soft_notes"]}
    assert {"nonpositive_contribution", "variable_cost_ge_revenue"} <= checks
    saved = json.loads((output / "plan_001.json").read_text(encoding="utf-8"))
    block = saved["sections"]["4.1"]["data"]["formula_values"]
    assert block["con_rs"]["used"] == -5
    assert block["uofbe"]["typed"] == 247.06
    assert block["uofbe"]["used"] is None
    assert block["uofbe"]["derived"] is None
    assert validate_all(output, output / "validation_report.json") == report


def test_wrong_break_even_convention_is_recorded_only_as_note(tmp_path):
    source, output = tmp_path / "docx_raw", tmp_path / "json_raw"
    source.mkdir()
    path = source / "plan_001.docx"
    _make_plan(path)
    doc = Document(path)
    doc.tables[12].cell(12, 3).text = str(38500 / 85)
    doc.save(path)
    convert_all(source, output, tmp_path / "docx_index.csv")
    report = validate_all(output, output / "validation_report.json")
    note = next(n for n in report["plans"][0]["soft_notes"] if n["check"] == "typed_formula_mismatch")
    assert note["convention"] == "uofbe_tc_over_con"
    assert report["plans"][0]["hard_failures"] == []
    saved = json.loads((output / "plan_001.json").read_text(encoding="utf-8"))
    assert saved["sections"]["4.1"]["data"]["formula_values"]["uofbe"]["used"] == 21000 / 85


def test_missing_heading_marks_section_not_in_plan(tmp_path):
    source = tmp_path / "docx_raw"
    output = tmp_path / "json_raw"
    source.mkdir()
    _make_plan(source / "plan_001.docx", omit_heading="4.4")

    convert_all(source, output, tmp_path / "docx_index.csv")
    plan = json.loads((output / "plan_001.json").read_text(encoding="utf-8"))

    assert plan["sections"]["4.4"]["status"] == "not_in_plan"


def test_duplicate_plan_id_is_reported_by_file_order(tmp_path):
    source = tmp_path / "docx_raw"
    output = tmp_path / "json_raw"
    source.mkdir()
    _make_plan(source / "plan_001_a.docx")
    _make_plan(source / "plan_001_b.docx")

    report = convert_all(source, output, tmp_path / "docx_index.csv")

    duplicates = [issue for issue in report["structural_issues"] if issue["kind"] == "duplicate_plan_id"]
    assert duplicates == [{"file_order": 2, "section": "plan_id", "kind": "duplicate_plan_id"}]
    assert report["plans_read"] == 1


def test_bad_total_is_flagged(tmp_path):
    source = tmp_path / "docx_raw"
    output = tmp_path / "json_raw"
    source.mkdir()
    _make_plan(source / "plan_001.docx", bad_total=True)
    convert_all(source, output, tmp_path / "docx_index.csv")

    report = validate_all(output, output / "validation_report.json")
    plan = report["plans"][0]
    checks = {issue["check"] for issue in plan["hard_failures"]}

    assert "funds_4_2" in checks
    assert plan["status"] == "review"
    failure = next(issue for issue in plan["hard_failures"] if issue["check"] == "funds_4_2")
    assert failure["expected"] == 1000
    assert failure["found"] == 900
