"""Convert private local DOCX business plans into schema-shaped JSON."""

from __future__ import annotations

import csv
import hashlib
import json
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Callable

from docx import Document

from . import config

SECTION_ORDER = (
    "1.1", "1.2", "2.1", "2.2", "2.3", "2.4", "2.5", "2.6",
    "2.7", "2.8", "2.9", "3.1", "3.2", "4.1", "4.2", "4.3",
    "4.4", "5",
)
TABLE_INDEX = {
    "1.1": 0, "1.2": 1, "2.1": 2, "2.2": 3, "2.3": 3,
    "2.4": 4, "2.5": 5, "2.6": 6, "2.7": 7, "2.8": 8,
    "2.9": 9, "3.1": 10, "3.2": 11, "4.1": 12, "4.2": 13,
    "4.3": 14, "4.4": 15, "5": 16,
}
BLANKS = {"", "n/a", "na", "-", "–", "—", "none"}


@dataclass(frozen=True)
class StructuralIssue:
    file_order: int
    section: str
    kind: str


def _normalise(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value or ""))
    return " ".join(text.replace("\u00a0", " ").split()).strip()


def _key(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", _normalise(value).lower()).strip()


def _blank(value: Any) -> bool:
    return _normalise(value).lower() in BLANKS


def _text(value: Any) -> dict[str, str] | None:
    cleaned = _normalise(value)
    return None if _blank(cleaned) else {"en": cleaned}


def _number(value: Any) -> float | None:
    cleaned = _normalise(value)
    if _blank(cleaned):
        return None
    numeric_text = re.sub(r"(?i)\b(?:rs\.?|lkr)\b", "", cleaned).strip(" :")
    if not re.fullmatch(r"\(?\s*[-+]?\d[\d,]*(?:\.\d+)?\s*%?\s*\)?", numeric_text):
        return None
    negative = numeric_text.startswith("(") and numeric_text.endswith(")")
    match = re.search(r"[-+]?\d[\d,]*(?:\.\d+)?", numeric_text)
    if not match:
        return None
    number = float(match.group(0).replace(",", ""))
    if negative:
        number = -abs(number)
    return number


def _cells(row: Any) -> list[str]:
    return [_normalise(cell.text) for cell in row.cells]


def _last_value(cells: list[str], label_index: int = 0) -> str:
    for value in reversed(cells[label_index + 1 :]):
        if not _blank(value):
            return value
    return ""


def _has_value(value: Any) -> bool:
    if value is None or value is False:
        return False
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return not _blank(value)
    if isinstance(value, dict):
        if set(value) == {"en"}:
            return _has_value(value["en"])
        return any(_has_value(item) for item in value.values())
    if isinstance(value, list):
        return any(_has_value(item) for item in value)
    return True


def _section(data: Any, exists: bool, extras: list[Any] | None = None) -> dict[str, Any]:
    status = "not_in_plan" if not exists else ("value" if _has_value(data) else "blank_in_plan")
    return {"status": status, "data": data, "extras": extras or []}


def _field_rows(table: Any, definitions: list[tuple[str, tuple[str, ...], Callable[[Any], Any]]]) -> tuple[dict[str, Any], list[Any]]:
    data = {name: None for name, _, _ in definitions}
    extras: list[Any] = []
    for row in table.rows:
        cells = _cells(row)
        joined = _key(" ".join(cells))
        matched = False
        for name, patterns, converter in definitions:
            if any(pattern in joined for pattern in patterns):
                label_index = next((i for i, value in enumerate(cells) if any(pattern in _key(value) for pattern in patterns)), 0)
                data[name] = converter(_last_value(cells, label_index))
                matched = True
                break
        if not matched and any(not _blank(value) for value in cells):
            extras.append({
                "row": len(extras) + 1,
                "cells": [_text(value) for value in cells],
            })
    return data, extras


def _typed_summary(table: Any) -> tuple[dict[str, Any], list[Any]]:
    definitions = [
        ("total_capital_invested_rs", ("total capital invested",), _number),
        ("owner_capital_rs", ("owner invested capital", "owner capital"), _number),
        ("loan_capital_rs", ("loan capital",), _number),
        ("monthly_operating_expenses_rs", ("total operating expenses",), _number),
        ("gross_profit_ratio", ("gross profit ratio",), _number),
        ("net_profit_ratio", ("net profit ratio",), _number),
        ("return_on_total_assets", ("return on total assets",), _number),
        ("return_on_equity", ("return on equity",), _number),
    ]
    return _field_rows(table, definitions)


def _private_details(table: Any) -> tuple[dict[str, Any], list[Any]]:
    definitions = [
        ("entrepreneur_full_name", ("full name of the entrepreneur",), _text),
        ("permanent_address", ("permanent address",), _text),
        ("district", ("district",), _text),
        ("divisional_secretariat", ("divisional secretariat",), _text),
        ("grama_niladhari_division", ("grama niladhari",), _text),
        ("nic_number", ("nic number", "identity card"), _text),
        ("aswesuma_household_number", ("aswesuma",), _text),
        ("telephone", ("telephone number",), _text),
        ("samurdhi_bank_customer_id", ("customer identification number",), _text),
        ("member_savings_account_number", ("member savings account number",), _text),
        ("bank_account_holder_name", ("name of the account holder",), _text),
        ("bank_name_and_number", ("bank name and number",), _text),
        ("bank_branch_and_number", ("bank branch and number",), _text),
        ("bank_account_number", ("bank account number",), _text),
    ]
    return _field_rows(table, definitions)


def _business_details(table: Any) -> tuple[dict[str, Any], dict[str, Any], list[Any]]:
    definitions = [
        ("business_name", ("business name",), _text),
        ("business_registration_number", ("business registration number",), _text),
        ("business_registration_date", ("business registration date",), _text),
        ("planned_registration_date", ("planned date of registration",), _text),
        ("business_address", ("business address",), _text),
    ]
    data, extras = _field_rows(table, definitions)
    return ({key: data[key] for key in list(data)[:4]}, {"business_address": data["business_address"]}, extras)


def _sector(table: Any) -> tuple[dict[str, Any], list[Any]]:
    options = {"agriculture": False, "livestock": False, "fisheries": False, "manufacturing": False, "services": False, "other": False}
    other = None
    for row in table.rows:
        cells = _cells(row)
        for index, value in enumerate(cells):
            label = _key(value)
            for option in options:
                if re.search(rf"\b{option}\b", label):
                    following = cells[index + 1] if index + 1 < len(cells) else ""
                    options[option] = _key(following) in {"x", "yes", "checked"}
            if "specify other" in label:
                other = _text(_last_value(cells, index))
    selected = next((name for name, checked in options.items() if checked), None)
    return {"selected": selected, "options": options, "other_text": other}, []


def _objectives(table: Any) -> tuple[dict[str, Any], list[Any]]:
    rows = []
    for index, row in enumerate(table.rows, 1):
        cells = _cells(row)
        if len(cells) < 2 or not any(not _blank(value) for value in cells):
            continue
        label = next((value for value in cells[1:] if not _blank(value)), "")
        if not label or _key(label) in {"description", "objective"}:
            continue
        checked = _key(cells[0]) in {"x", "yes", "checked"}
        rows.append({"option": f"o{len(rows) + 1}", "text": _text(label), "ticked": checked})
    return {"options": rows, "other_text": None}, []


def _simple_rows(table: Any, columns: tuple[str, ...], numeric: set[str] | None = None, skip_total: bool = False) -> tuple[list[dict[str, Any]], dict[str, float | None], list[Any]]:
    numeric = numeric or set()
    rows: list[dict[str, Any]] = []
    totals: dict[str, float | None] = {}
    extras: list[Any] = []
    for raw in table.rows:
        cells = _cells(raw)
        joined = _key(" ".join(cells))
        if not any(not _blank(value) for value in cells) or any(word in joined for word in ("description product", "product service description", "nature of livelihood activity", "expected sales volume selling price", "resource type total value", "no name designation")):
            continue
        if "total" in joined:
            numbers = [_number(value) for value in cells]
            totals = {f"total_{name}": value for name, value in zip(columns[-len(numbers):], numbers) if value is not None}
            if skip_total:
                continue
        values = cells[-len(columns):] if len(cells) >= len(columns) else cells + [""] * (len(columns) - len(cells))
        item = {name: (_number(value) if name in numeric else _text(value)) for name, value in zip(columns, values)}
        if _has_value(item):
            rows.append(item)
    return rows, totals, extras


def _products(table: Any) -> tuple[dict[str, Any], list[Any]]:
    rows, _, extras = _simple_rows(table, ("product_or_service", "description"))
    return {"rows": rows}, extras


def _swot(table: Any) -> tuple[dict[str, Any], list[Any]]:
    output = {"strengths": [], "weaknesses": [], "opportunities": [], "threats": []}
    singular = {"strength": "strengths", "weakness": "weaknesses", "opportunity": "opportunities", "threat": "threats"}
    for row_index, row in enumerate(table.rows):
        for index, cell in enumerate(row.cells):
            cell_key = _key(cell.text)
            category = next(
                (target for word, target in singular.items() if cell_key in {word, target}),
                None,
            )
            if not category:
                continue
            same_row = row.cells[index + 1] if index + 1 < len(row.cells) else None
            if same_row is not None and _key(same_row.text) in {"strengths", "weaknesses", "opportunities", "threats"} and row_index + 1 < len(table.rows):
                content_cell = table.rows[row_index + 1].cells[index]
            else:
                content_cell = same_row or cell
            lines = []
            for paragraph in content_cell.paragraphs:
                lines.extend(_normalise(line) for line in re.split(r"[\r\n•]+", paragraph.text) if not _blank(line))
            if lines and any(word in _key(lines[0]) for word in ("strength", "weakness", "opportun", "threat", "consider", "identify", "list")):
                lines = lines[1:]
            output[category].extend(_text(line) for line in lines if _text(line))
    return output, []


def _workers(table: Any) -> tuple[dict[str, Any], list[Any]]:
    raw_rows = list(table.rows)
    rows = []
    for raw in raw_rows[1:-1]:
        cells = _cells(raw)
        values = cells[-3:] if len(cells) >= 3 else cells + [""] * (3 - len(cells))
        item = {
            "who": _text(values[0]),
            "nature_of_activity": _text(values[1]),
            "monthly_wage_rs": _number(values[2]),
        }
        if _has_value(item):
            rows.append(item)
    total = None
    if len(raw_rows) > 1:
        total = next(
            (_number(value) for value in reversed(_cells(raw_rows[-1])) if _number(value) is not None),
            None,
        )
    return {"rows": rows, "total_monthly_wage_rs": total}, []


def _resources(table: Any) -> tuple[dict[str, Any], list[Any]]:
    rows = []
    totals = {"total_assets_rs": None, "total_liabilities_rs": None}
    for raw in table.rows:
        cells = _cells(raw)
        joined = _key(" ".join(cells))
        has_asset_total = "total value of assets" in joined or "total assets" in joined
        has_liability_total = "total value of liabilities" in joined or "total liabilities" in joined
        if has_asset_total or has_liability_total:
            if has_asset_total and has_liability_total:
                totals["total_assets_rs"] = _number(cells[-2]) if len(cells) > 1 else _number(cells[-1])
                totals["total_liabilities_rs"] = _number(cells[-1])
            elif has_asset_total:
                totals["total_assets_rs"] = next((_number(v) for v in reversed(cells) if _number(v) is not None), None)
            else:
                totals["total_liabilities_rs"] = next((_number(v) for v in reversed(cells) if _number(v) is not None), None)
            continue
        if not cells or _key(cells[0]) not in set("abcdefghijklmn"):
            continue
        rows.append({"row_code": _text(cells[0]), "resource_type": _text(cells[1] if len(cells) > 1 else ""), "asset_value_rs": _number(cells[-2] if len(cells) > 2 else ""), "liability_value_rs": _number(cells[-1] if len(cells) > 1 else "")})
    if table.rows and (totals["total_assets_rs"] is None or totals["total_liabilities_rs"] is None):
        final_cells = _cells(table.rows[-1])
        if len(final_cells) >= 2 and _number(final_cells[-2]) is not None and _number(final_cells[-1]) is not None:
            totals["total_assets_rs"] = _number(final_cells[-2])
            totals["total_liabilities_rs"] = _number(final_cells[-1])
    return {"rows": rows, **totals}, []


def _purchases(table: Any) -> tuple[dict[str, Any], list[Any]]:
    groups = {"g1": {"items": [], "subtotal_rs": None}, "g2": {"items": [], "subtotal_rs": None}, "g3": {"items": [], "subtotal_rs": None}}
    current = None
    total = None
    for raw in table.rows:
        cells = _cells(raw)
        code = _key(cells[0]) if cells else ""
        joined = _key(" ".join(cells))
        value = _number(cells[-1]) if cells else None
        if code == "4a":
            total = value
            continue
        if code in {"1a", "2a", "3a"}:
            group_name = {"1a": "g1", "2a": "g2", "3a": "g3"}[code]
            groups[group_name]["subtotal_rs"] = value
            current = group_name
            continue
        if code == "1" or "using the grant" in joined:
            current = "g1"
        elif code == "2" or "family savings" in joined:
            current = "g2"
        elif code == "3" or "financial institution" in joined:
            current = "g3"
        if code in {"1", "2", "3"}:
            continue
        if "subtotal" in joined and current:
            groups[current]["subtotal_rs"] = value
            continue
        if re.fullmatch(r"[123] \d+", code) and current:
            groups[current]["items"].append({"item": _text(cells[1] if len(cells) > 1 else ""), "quantity": _text(cells[-2] if len(cells) > 2 else ""), "cost_rs": _number(cells[-1])})
    return {"groups": groups, "total_rs": total}, []


def _sales(table: Any, assumptions: dict[str, str] | None) -> tuple[dict[str, Any], list[Any]]:
    rows = []
    total_volume = None
    total_revenue = None
    for raw in table.rows:
        cells = _cells(raw)
        joined = _key(" ".join(cells))
        if "total" in joined:
            nums = [_number(value) for value in cells]
            present = [value for value in nums if value is not None]
            if present:
                total_volume = present[-2] if len(present) > 1 else None
                total_revenue = present[-1]
            continue
        if any(header in joined for header in ("product service buyers", "expected sales volume", "how do you reach buyers")):
            continue
        if len(cells) < 6:
            continue
        values = cells[-6:]
        item = {"product_or_service": _text(values[0]), "buyers": _text(values[1]), "how_reach_buyers": _text(values[2]), "expected_sales_volume": _number(values[3]), "selling_price_rs": _number(values[4]), "expected_sales_revenue_rs": _number(values[5])}
        if _has_value(item):
            rows.append(item)
    return {"rows": rows, "total_sales_volume": total_volume, "total_sales_revenue_rs": total_revenue, "assumptions": assumptions}, []


def _marketing(table: Any) -> tuple[dict[str, Any], list[Any]]:
    fields = ("product_or_service", "pricing", "delivery_method", "advertisements", "personal_promotion", "sales_promotion")
    data = {name: None for name in fields}
    index = 0
    for row in table.rows:
        cells = _cells(row)
        if len(cells) < 2 or not any(not _blank(value) for value in cells):
            continue
        label = _key(cells[0])
        if label in {"no", "description"}:
            continue
        if index < len(fields):
            data[fields[index]] = _text(_last_value(cells, 0))
            index += 1
    return data, []


def _costs(table: Any, assumptions: list[dict[str, str]] | None) -> tuple[dict[str, Any], list[Any]]:
    variable_rows: list[dict[str, Any]] = []
    fixed_rows: list[dict[str, Any]] = []
    data = {"variable_costs": variable_rows, "fixed_costs": fixed_rows, "list_total_variable_cost_rs": None, "list_total_fixed_cost_rs": None, "total_variable_cost_rs": None, "total_fixed_cost_rs": None, "total_cost_per_month_rs": None, "usp_rs": None, "uvc_rs": None, "con_rs": None, "uofbe": None, "assumptions": assumptions or []}
    state = "variable"
    vc_seen = fc_seen = 0
    for raw in table.rows:
        cells = _cells(raw)
        joined = _key(" ".join(cells))
        label = _key(cells[1] if len(cells) > 1 and not _blank(cells[1]) else cells[0])
        plain_label = re.sub(r"^(?:vc|fc|tc|usp|uvc|con|uofbe)\s+", "", label)
        value = next((_number(item) for item in reversed(cells) if _number(item) is not None), None)
        if plain_label.startswith("types of fixed costs"):
            state = "fixed"
            continue
        if plain_label.startswith("total variable cost month"):
            vc_seen += 1
            data["total_variable_cost_rs"] = value
            continue
        if plain_label.startswith("total fixed cost month"):
            fc_seen += 1
            data["total_fixed_cost_rs"] = value
            continue
        if plain_label == "total variable cost":
            vc_seen += 1
            data["list_total_variable_cost_rs"] = value
            continue
        if plain_label in {"total fixed cost", "total fixed costs"}:
            fc_seen += 1
            data["list_total_fixed_cost_rs"] = value
            continue
        if plain_label.startswith("total cost per month"):
            data["total_cost_per_month_rs"] = value
            continue
        if plain_label.startswith("selling price per unit"):
            data["usp_rs"] = value
            continue
        if plain_label.startswith("variable cost per unit"):
            data["uvc_rs"] = value
            continue
        if plain_label.startswith("contribution per unit"):
            data["con_rs"] = value
            continue
        if "uofbe" in label or "break even" in plain_label or "breakeven" in plain_label:
            data["uofbe"] = value
            continue
        if any(word in joined for word in ("types of variable costs", "cost per unit", "unit number")):
            continue
        if len(cells) >= 4:
            nums = [_number(item) for item in cells[-3:]]
            item_text = next((item for item in cells[:-3] if not _blank(item) and not re.fullmatch(r"\d+", item)), "")
            item = {"item": _text(item_text), "units": nums[0], "cost_per_unit_rs": nums[1], "cost_rs": nums[2]}
            if _has_value(item):
                (fixed_rows if state == "fixed" else variable_rows).append(item)
    data["duplicate_vc_labels"] = vc_seen
    data["duplicate_fc_labels"] = fc_seen
    return data, []


def _funds(table: Any) -> tuple[dict[str, Any], list[Any]]:
    definitions = [
        ("existing_own_funds_rs", ("own money",), _number),
        ("existing_loan_rs", ("taken out a loan",), _number),
        ("grant_rs", ("program grant", "programme grant"), _number),
        ("further_personal_rs", ("personal investment", "additional personal"), _number),
        ("further_loan_rs", ("additional loan",), _number),
        ("total_investment_rs", ("total project investment",), _number),
    ]
    return _field_rows(table, definitions)


def _forecast(table: Any, assumptions: dict[str, str] | None) -> tuple[dict[str, Any], list[Any]]:
    labels = {"expected sales": "expected_sales", "variable cost": "variable_cost", "gross profit": "gross_profit", "fixed cost": "fixed_costs", "net profit": "net_profit"}
    data = {name: {"monthly": None, "year1": None, "year2": None} for name in labels.values()}
    for raw in table.rows:
        cells = _cells(raw)
        joined = _key(" ".join(cells))
        row_name = next((name for label, name in labels.items() if label in joined), None)
        if not row_name:
            continue
        numbers = [_number(value) for value in cells]
        present = [value for value in numbers if value is not None]
        for column, value in zip(("monthly", "year1", "year2"), present[-3:]):
            data[row_name][column] = value
    data["assumptions"] = assumptions
    return data, []


def _certification(table: Any) -> tuple[dict[str, Any], list[Any]]:
    definitions = [
        ("certifier_name", ("name",), _text),
        ("certifier_signature", ("signature",), _text),
        ("certification_date", ("date",), _text),
    ]
    return _field_rows(table, definitions)


def _approvals(table: Any) -> tuple[dict[str, Any], list[Any]]:
    rows = []
    for raw in table.rows:
        cells = _cells(raw)
        joined = _key(" ".join(cells))
        if any(header in joined for header in ("name designation", "mobile phone")) or len(cells) < 6:
            continue
        item = {"no": _number(cells[0]), "name": _text(cells[1]), "designation": _text(cells[2]), "task": _text(cells[3]), "signature": _text(cells[4]), "mobile": _text(cells[5])}
        if _has_value(item):
            rows.append(item)
    return {"rows": rows}, []


def _assumption(document: Any, prefix: str, as_list: bool = False) -> Any:
    for paragraph in document.paragraphs:
        value = _normalise(paragraph.text)
        if _key(value).startswith(_key(prefix)):
            remainder = re.sub(rf"^\s*{re.escape(prefix)}\s*:?[\s-]*", "", value, flags=re.I)
            if as_list:
                return [_text(part) for part in re.split(r"[;•\n]+", remainder) if _text(part)]
            return _text(remainder)
    return [] if as_list else None


def _headings(document: Any) -> set[str]:
    found = set()
    for paragraph in document.paragraphs:
        match = re.match(r"^\s*(\d+(?:\.\d+){0,2})\b", _normalise(paragraph.text))
        if match and match.group(1) in SECTION_ORDER:
            found.add(match.group(1))
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                match = re.match(r"^\s*(\d+(?:\.\d+){0,2})\b", _normalise(cell.text))
                if match and match.group(1) in SECTION_ORDER:
                    found.add(match.group(1))
    return found


def _parse_document(path: Path, plan_id: str, file_order: int) -> tuple[dict[str, Any], list[StructuralIssue]]:
    document = Document(path)
    headings = _headings(document)
    issues: list[StructuralIssue] = []
    tables = document.tables
    table_for: dict[str, Any | None] = {}
    for section, index in TABLE_INDEX.items():
        table = tables[index] if index < len(tables) else None
        table_for[section] = table
        if section not in headings:
            issues.append(StructuralIssue(file_order, section, "missing_heading"))
        if table is None:
            issues.append(StructuralIssue(file_order, section, "missing_table"))

    sections: dict[str, Any] = {}
    parsers: dict[str, Callable[..., tuple[Any, list[Any]]]] = {
        "1.1": _typed_summary, "1.2": _private_details, "2.1": _sector,
        "2.4": _objectives, "2.5": _products, "2.6": _swot,
        "2.7": _workers, "2.8": _resources, "2.9": _purchases,
        "3.2": _marketing, "4.2": _funds, "4.4": _certification,
        "5": _approvals,
    }
    business_cache = _business_details(table_for["2.2"]) if table_for["2.2"] else ({}, {}, [])
    for section in SECTION_ORDER:
        table = table_for[section]
        exists = section in headings and table is not None
        if table is None:
            sections[section] = _section({}, False)
            continue
        if section == "2.2":
            data, extras = business_cache[0], business_cache[2]
        elif section == "2.3":
            data, extras = business_cache[1], []
        elif section == "3.1":
            data, extras = _sales(table, _assumption(document, "Indicate assumptions"))
        elif section == "4.1":
            data, extras = _costs(table, _assumption(document, "Assumptions", True))
        elif section == "4.3":
            data, extras = _forecast(table, _assumption(document, "Assumptions"))
        else:
            data, extras = parsers[section](table)
        sections[section] = _section(data, exists, extras)

    return {
        "schema_version": "1.0",
        "plan_id": plan_id,
        "sections": sections,
        "structural_issues": [asdict(issue) for issue in issues],
    }, issues


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _existing_index(path: Path) -> tuple[dict[str, dict[str, str]], set[int]]:
    by_hash: dict[str, dict[str, str]] = {}
    used: set[int] = set()
    if not path.is_file():
        return by_hash, used
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            plan_id = str(row.get("plan_id") or "")
            match = re.fullmatch(r"plan_(\d+)", plan_id, re.I)
            if match:
                used.add(int(match.group(1)))
            if row.get("file_hash"):
                by_hash[str(row["file_hash"])] = dict(row)
    return by_hash, used


def convert_all(
    docx_dir: Path = config.DOCX_RAW_DIR,
    output_dir: Path = config.JSON_RAW_DIR,
    index_path: Path = config.DOCX_INDEX_PATH,
) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = sorted(docx_dir.glob("*.docx"), key=lambda item: item.name.lower())
    previous, used_numbers = _existing_index(index_path)
    assignments: list[tuple[int, Path, str, str]] = []
    issues: list[StructuralIssue] = []
    claimed: dict[str, int] = {}

    explicit = []
    for order, path in enumerate(paths, 1):
        match = re.search(r"plan[_ -]?(\d{1,})", path.stem, re.I)
        explicit.append((order, path, f"plan_{int(match.group(1)):03d}" if match else None))
        if match:
            used_numbers.add(int(match.group(1)))
    next_number = 1
    for order, path, candidate in explicit:
        file_hash = _sha256(path)
        if not candidate and file_hash in previous:
            candidate = previous[file_hash]["plan_id"]
        if not candidate:
            while next_number in used_numbers:
                next_number += 1
            candidate = f"plan_{next_number:03d}"
            used_numbers.add(next_number)
        lowered = candidate.lower()
        if lowered in claimed:
            issues.append(StructuralIssue(order, "plan_id", "duplicate_plan_id"))
            continue
        claimed[lowered] = order
        assignments.append((order, path, candidate, file_hash))

    index_rows = []
    plans_read = 0
    for order, path, plan_id, file_hash in assignments:
        plan, plan_issues = _parse_document(path, plan_id, order)
        issues.extend(plan_issues)
        from .validate import derive_financials

        derive_financials(plan)
        with (output_dir / f"{plan_id}.json").open("w", encoding="utf-8") as stream:
            json.dump(plan, stream, ensure_ascii=False, indent=2)
        index_rows.append({"plan_id": plan_id, "file_hash": file_hash, "original_filename": path.name})
        plans_read += 1
    with index_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["plan_id", "file_hash", "original_filename"])
        writer.writeheader()
        writer.writerows(index_rows)

    report = {
        "plans_read": plans_read,
        "files_seen": len(paths),
        "structural_issues": [asdict(issue) for issue in issues],
        "issue_counts": dict(Counter(issue.kind for issue in issues)),
    }
    with (output_dir / "conversion_report.json").open("w", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
    return report
