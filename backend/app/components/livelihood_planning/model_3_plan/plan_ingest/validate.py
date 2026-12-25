"""Validate local plan JSON with deterministic arithmetic checks."""

from __future__ import annotations

import csv
import json
import re
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from . import config


@dataclass(frozen=True)
class ValidationIssue:
    plan_id: str
    level: str
    check: str
    fields: list[str]
    expected: float | None
    found: float | None
    convention: str | None = None
    source_check: str | None = None


def derive_financials(plan: dict[str, Any]) -> dict[str, Any]:
    costs = _data(plan, "4.1")
    sales = _data(plan, "3.1")
    funds = _data(plan, "4.2")
    vc = _number(costs.get("total_variable_cost_rs"))
    fc = _number(costs.get("total_fixed_cost_rs"))
    volume = _number(sales.get("total_sales_volume"))
    usp = _number(costs.get("usp_rs"))
    multi = sum((_number(row.get("expected_sales_volume")) or 0) != 0 for row in sales.get("rows", [])) > 1
    uvc = vc / volume if vc is not None and volume is not None and volume > 0 else None
    con = usp - uvc if usp is not None and uvc is not None else None
    derived = {
        "uvc_rs": uvc,
        "con_rs": con,
        "uofbe": fc / con if fc is not None and con is not None and con > 0 else None,
        "total_cost_per_month_rs": vc + fc if vc is not None and fc is not None else None,
    }
    block = {
        field: {"typed": _number(costs.get(field)), "derived": value, "used": value, "approximate": multi}
        for field, value in derived.items()
    }
    costs["formula_values"] = block
    costs["multi_product"] = multi
    fields = ("existing_own_funds_rs", "existing_loan_rs", "grant_rs", "further_personal_rs", "further_loan_rs")
    values = [_number(funds.get(field)) for field in fields]
    total = sum(values) if all(value is not None for value in values) else None
    funds["total_values"] = {"typed": _number(funds.get("total_investment_rs")), "derived": total, "used": total}
    return block


def accepted_errors(path: Path) -> set[tuple[str, str]]:
    if not path.is_file():
        return set()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return {(row["plan_id"], row["check"]) for row in csv.DictReader(stream)}


def accept_source_error(plan_id: str, check: str, note: str, path: Path | None = None) -> None:
    if not re.fullmatch(r"plan_[0-9]+", plan_id) or not re.fullmatch(r"[a-z][a-z0-9_]*", check):
        raise ValueError("invalid_accept_code")
    path = path or config.DATA_LOCAL_DIR / "accepted_source_errors.csv"
    if (plan_id, check) in accepted_errors(path):
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    exists = path.is_file() and path.stat().st_size > 0
    with path.open("a", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["plan_id", "check", "note"])
        if not exists:
            writer.writeheader()
        writer.writerow({"plan_id": plan_id, "check": check, "note": note})


def _close(actual: float, expected: float) -> bool:
    return abs(actual - expected) <= max(1.0, abs(expected) * 0.005)


def _ratio_close(actual: float, expected: float) -> bool:
    return abs(actual - expected) <= 0.5


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) else None


def _data(plan: dict[str, Any], section: str) -> dict[str, Any]:
    value = plan.get("sections", {}).get(section, {}).get("data", {})
    return value if isinstance(value, dict) else {}


def _add_if_bad(
    issues: list[ValidationIssue],
    plan_id: str,
    level: str,
    check: str,
    fields: str | list[str],
    found: Any,
    expected: Any,
    *,
    ratio: bool = False,
) -> None:
    found_number, expected_number = _number(found), _number(expected)
    if found_number is None or expected_number is None:
        return
    matches = _ratio_close(found_number, expected_number) if ratio else _close(found_number, expected_number)
    if not matches:
        issues.append(
            ValidationIssue(
                plan_id,
                level,
                check,
                [fields] if isinstance(fields, str) else fields,
                expected_number,
                found_number,
            )
        )


def _typed_ratio_values(plan: dict[str, Any]) -> dict[str, tuple[float | None, float | None]]:
    typed = _data(plan, "1.1")
    forecast = _data(plan, "4.3")
    monthly_sales = _number(forecast.get("expected_sales", {}).get("monthly"))
    monthly_gross = _number(forecast.get("gross_profit", {}).get("monthly"))
    monthly_net = _number(forecast.get("net_profit", {}).get("monthly"))
    first_year_net = _number(forecast.get("net_profit", {}).get("year1"))
    total_assets = _number(typed.get("total_capital_invested_rs"))
    loan_capital = _number(typed.get("loan_capital_rs"))
    equity = total_assets - loan_capital if total_assets is not None and loan_capital is not None else None
    expected = {
        "gross_profit_ratio": monthly_gross / monthly_sales * 100 if monthly_sales and monthly_gross is not None else None,
        "net_profit_ratio": monthly_net / monthly_sales * 100 if monthly_sales and monthly_net is not None else None,
        "return_on_total_assets": first_year_net / total_assets * 100 if total_assets and first_year_net is not None else None,
        "return_on_equity": first_year_net / equity * 100 if equity and first_year_net is not None else None,
    }
    return {field: (_number(typed.get(field)), value) for field, value in expected.items()}


def validate_plan(plan: dict[str, Any]) -> dict[str, Any]:
    plan_id = str(plan.get("plan_id") or "unknown")
    hard: list[ValidationIssue] = []
    notes: list[ValidationIssue] = []
    workers = _data(plan, "2.7")
    resources = _data(plan, "2.8")
    purchases = _data(plan, "2.9")
    sales = _data(plan, "3.1")
    costs = _data(plan, "4.1")
    funds = _data(plan, "4.2")
    forecast = _data(plan, "4.3")

    resource_rows = resources.get("rows", [])
    for key, field in (("asset_value_rs", "total_assets_rs"), ("liability_value_rs", "total_liabilities_rs")):
        values = [_number(row.get(key)) for row in resource_rows]
        values = [value for value in values if value is not None]
        if values:
            _add_if_bad(hard, plan_id, "hard", "sum_2_8", field, resources.get(field), sum(values))

    group_subtotals = []
    for group_name, group in purchases.get("groups", {}).items():
        values = [_number(row.get("cost_rs")) for row in group.get("items", [])]
        values = [value for value in values if value is not None]
        if values:
            _add_if_bad(hard, plan_id, "hard", "sum_2_9_group", f"{group_name}.subtotal_rs", group.get("subtotal_rs"), sum(values))
        subtotal = _number(group.get("subtotal_rs"))
        if subtotal is not None:
            group_subtotals.append(subtotal)
    if group_subtotals:
        _add_if_bad(hard, plan_id, "hard", "sum_2_9_total", "total_rs", purchases.get("total_rs"), sum(group_subtotals))

    sales_rows = sales.get("rows", [])
    revenues, volumes = [], []
    for index, row in enumerate(sales_rows, 1):
        volume = _number(row.get("expected_sales_volume"))
        price = _number(row.get("selling_price_rs"))
        revenue = _number(row.get("expected_sales_revenue_rs"))
        if volume is not None:
            volumes.append(volume)
        if revenue is not None:
            revenues.append(revenue)
        if volume is not None and price is not None:
            _add_if_bad(hard, plan_id, "hard", "revenue_3_1_row", f"rows.{index}.expected_sales_revenue_rs", revenue, volume * price)
    if revenues:
        _add_if_bad(hard, plan_id, "hard", "sum_3_1_total", "total_sales_revenue_rs", sales.get("total_sales_revenue_rs"), sum(revenues))
    if volumes:
        _add_if_bad(hard, plan_id, "hard", "sum_3_1_volume", "total_sales_volume", sales.get("total_sales_volume"), sum(volumes))

    cost_groups = (
        ("variable_costs", "list_total_variable_cost_rs", "total_variable_cost_rs", "sum_4_1_variable", "vc_4_1_summary"),
        ("fixed_costs", "list_total_fixed_cost_rs", "total_fixed_cost_rs", "sum_4_1_fixed", "fc_4_1_summary"),
    )
    for group_key, list_total_key, summary_key, sum_check, summary_check in cost_groups:
        values = []
        for index, row in enumerate(costs.get(group_key, []), 1):
            units = _number(row.get("units"))
            per_unit = _number(row.get("cost_per_unit_rs"))
            cost = _number(row.get("cost_rs"))
            if cost is not None:
                values.append(cost)
            if units is not None and per_unit is not None:
                _add_if_bad(hard, plan_id, "hard", "row_cost_4_1", f"{group_key}.{index}.cost_rs", cost, units * per_unit)
        if values:
            _add_if_bad(hard, plan_id, "hard", sum_check, list_total_key, costs.get(list_total_key), sum(values))
        _add_if_bad(notes, plan_id, "soft", summary_check, [list_total_key, summary_key], costs.get(summary_key), costs.get(list_total_key))

    vc = _number(costs.get("total_variable_cost_rs"))
    fc = _number(costs.get("total_fixed_cost_rs"))
    block = derive_financials(plan)
    usp = _number(costs.get("usp_rs"))
    typed_con = _number(costs.get("con_rs"))
    typed_tc = _number(costs.get("total_cost_per_month_rs"))
    conventions = {
        "uvc_rs": ("uvc_vc_over_usp", vc / usp if vc is not None and usp else None),
        "uofbe": ("uofbe_tc_over_con", typed_tc / typed_con if typed_tc is not None and typed_con else None),
    }
    for field, values in block.items():
        typed, derived = values["typed"], values["derived"]
        code, wrong_value = conventions.get(field, (None, None))
        convention = code if typed is not None and wrong_value is not None and _close(typed, wrong_value) else None
        values["convention"] = convention
        if typed is not None and (derived is None or not _close(typed, derived)):
            notes.append(ValidationIssue(plan_id, "soft", "typed_formula_mismatch", [field], derived, typed, convention))
    contribution = block["con_rs"]["derived"]
    if contribution is not None and contribution <= 0:
        notes.append(ValidationIssue(plan_id, "soft", "nonpositive_contribution", ["con_rs", "uofbe"], 0, contribution))
    elif any(values["derived"] is None for values in block.values()):
        notes.append(ValidationIssue(plan_id, "soft", "formula_inputs_missing", list(block), None, None))
    if costs["multi_product"]:
        notes.append(ValidationIssue(plan_id, "soft", "multi_product", ["expected_sales_volume"], None, sum(v != 0 for v in volumes)))
    if not any(_data(plan, "2.1").get("options", {}).values()):
        notes.append(ValidationIssue(plan_id, "soft", "sector_missing", ["2.1"], 1, 0))

    source_fields = ("existing_own_funds_rs", "existing_loan_rs", "grant_rs", "further_personal_rs", "further_loan_rs")
    sources = [_number(funds.get(field)) for field in source_fields]
    if any(value is not None for value in sources):
        _add_if_bad(hard, plan_id, "hard", "funds_4_2", [*source_fields, "total_investment_rs"], funds.get("total_investment_rs"), sum(value or 0 for value in sources))

    for column in ("monthly", "year1", "year2"):
        sales_value = _number(forecast.get("expected_sales", {}).get(column))
        variable = _number(forecast.get("variable_cost", {}).get(column))
        gross = _number(forecast.get("gross_profit", {}).get(column))
        fixed = _number(forecast.get("fixed_costs", {}).get(column))
        net = _number(forecast.get("net_profit", {}).get(column))
        if sales_value is not None and variable is not None:
            _add_if_bad(hard, plan_id, "hard", "profit_loss_4_3", [f"expected_sales.{column}", f"variable_cost.{column}", f"gross_profit.{column}"], gross, sales_value - variable)
        if gross is not None and fixed is not None:
            _add_if_bad(hard, plan_id, "hard", "profit_loss_4_3", [f"gross_profit.{column}", f"fixed_costs.{column}", f"net_profit.{column}"], net, gross - fixed)

    for row_name in ("expected_sales", "variable_cost", "gross_profit", "fixed_costs", "net_profit"):
        monthly = _number(forecast.get(row_name, {}).get("monthly"))
        year1 = _number(forecast.get(row_name, {}).get("year1"))
        if monthly is not None:
            _add_if_bad(notes, plan_id, "soft", "year1_4_3", [f"{row_name}.monthly", f"{row_name}.year1"], year1, monthly * 12)

    monthly_sales = _number(forecast.get("expected_sales", {}).get("monthly"))
    monthly_revenue = _number(sales.get("total_sales_revenue_rs"))
    if monthly_revenue is not None and vc is not None and vc >= monthly_revenue:
        notes.append(ValidationIssue(plan_id, "soft", "variable_cost_ge_revenue", ["total_variable_cost_rs", "total_sales_revenue_rs"], monthly_revenue, vc))
    _add_if_bad(notes, plan_id, "soft", "sales_4_3_vs_3_1", ["expected_sales.monthly", "total_sales_revenue_rs"], monthly_sales, sales.get("total_sales_revenue_rs"))

    wages = [_number(row.get("monthly_wage_rs")) for row in workers.get("rows", [])]
    wage_total = _number(workers.get("total_monthly_wage_rs"))
    if any(value is not None for value in wages):
        wage_total = sum(value or 0 for value in wages)
    salary_cost = next((_number(row.get("cost_rs")) for row in costs.get("fixed_costs", []) if "salary" in str(row.get("item", {})).lower() or "wage" in str(row.get("item", {})).lower()), None)
    _add_if_bad(notes, plan_id, "soft", "salary_4_1_vs_2_7", ["salary_cost", "total_monthly_wage_rs"], salary_cost, wage_total)

    ratio_values = _typed_ratio_values(plan)
    ratio_matches: dict[str, bool | None] = {}
    for field, (found, expected) in ratio_values.items():
        ratio_matches[field] = None if found is None or expected is None else _ratio_close(found, expected)
        _add_if_bad(notes, plan_id, "soft", "typed_1_1_ratio", field, found, expected, ratio=True)

    first_year_sales = _number(forecast.get("expected_sales", {}).get("year1"))
    second_year_sales = _number(forecast.get("expected_sales", {}).get("year2"))
    if first_year_sales is not None and second_year_sales is not None and second_year_sales < first_year_sales:
        notes.append(ValidationIssue(plan_id, "soft", "year2_lt_year1", ["expected_sales.year1", "expected_sales.year2"], first_year_sales, second_year_sales))
    growth = None
    if first_year_sales not in (None, 0) and second_year_sales is not None:
        growth = (second_year_sales - first_year_sales) / abs(first_year_sales) * 100

    return {
        "plan_id": plan_id,
        "hard_failures": hard,
        "soft_notes": notes,
        "second_year_growth_pct": growth,
        "ratio_matches": ratio_matches,
    }


def validate_all(
    input_dir: Path = config.JSON_RAW_DIR,
    report_path: Path = config.VALIDATION_REPORT_PATH,
    accepted_path: Path | None = None,
) -> dict[str, Any]:
    accepted_path = accepted_path or input_dir.parent / "accepted_source_errors.csv"
    if not accepted_path.exists():
        accepted_path.parent.mkdir(parents=True, exist_ok=True)
        with accepted_path.open("w", encoding="utf-8", newline="") as stream:
            csv.writer(stream).writerow(["plan_id", "check", "note"])
    accepted = accepted_errors(accepted_path)
    results = []
    for path in sorted(input_dir.glob("plan_*.json")):
        with path.open("r", encoding="utf-8") as stream:
            plan = json.load(stream)
        results.append(validate_plan(plan))
        with path.open("w", encoding="utf-8") as stream:
            json.dump(plan, stream, ensure_ascii=False, indent=2)

    ratio_definitions = {}
    for field in ("gross_profit_ratio", "net_profit_ratio", "return_on_total_assets", "return_on_equity"):
        values = [result["ratio_matches"][field] for result in results]
        compared = sum(value is not None for value in values)
        matches = sum(value is True for value in values)
        ratio_definitions[field] = {"matches": matches, "compared": compared, "kept": matches >= 8}

    plans = []
    all_hard: list[ValidationIssue] = []
    all_notes: list[ValidationIssue] = []
    accepted_counts: Counter = Counter()
    for result in results:
        notes = result["soft_notes"]
        hard = []
        for issue in result["hard_failures"]:
            if (issue.plan_id, issue.check) in accepted:
                notes.append(ValidationIssue(issue.plan_id, "soft", "accepted_source_error", issue.fields, issue.expected, issue.found, source_check=issue.check))
                accepted_counts[issue.check] += 1
            else:
                hard.append(issue)
        all_hard.extend(hard)
        all_notes.extend(notes)
        status = "review" if hard else ("pass_with_notes" if notes else "pass")
        plans.append({
            "plan_id": result["plan_id"],
            "status": status,
            "hard_failures": [asdict(issue) for issue in hard],
            "soft_notes": [asdict(issue) for issue in notes],
            "second_year_growth_pct": result["second_year_growth_pct"],
        })

    status_counts = Counter(plan["status"] for plan in plans)
    report = {
        "plans": plans,
        "status_counts": {name: status_counts.get(name, 0) for name in ("pass", "pass_with_notes", "review")},
        "hard_failure_counts": dict(Counter(issue.check for issue in all_hard)),
        "soft_note_counts": dict(Counter(issue.check for issue in all_notes)),
        "accepted_counts": dict(accepted_counts),
        "ratio_definitions": ratio_definitions,
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    with report_path.open("w", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
    return report
