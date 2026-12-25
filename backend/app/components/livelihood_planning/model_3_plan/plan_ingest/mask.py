"""Local removal of private fields and scanning of clean plan copies."""
import copy
import json
import re
from collections import Counter
from pathlib import Path

from . import config
from ..privacy import tokens, load_profiles, scrub, scan_document

DISTRICT = "sections.1.2.data.district"
PROVENANCE = {"original_filename", "original_file_name", "filename", "file_hash", "docx_index"}


def remove(node, parts):
    if not isinstance(node, dict):
        return 0
    key = parts[0].removesuffix("[]")
    if key not in node:
        return 0
    if len(parts) == 1:
        del node[key]
        return 1
    children = node[key] if parts[0].endswith("[]") else [node[key]]
    return sum(remove(child, parts[1:]) for child in children)


def strip_provenance(node):
    count = 0
    if isinstance(node, dict):
        for key in list(node):
            if key.lower() in PROVENANCE:
                del node[key]
                count += 1
            else:
                count += strip_provenance(node[key])
    elif isinstance(node, list):
        count += sum(strip_provenance(value) for value in node)
    return count


def clean_plan(plan, private_fields):
    clean = copy.deepcopy(plan)
    counts = Counter()
    for path in private_fields:
        if path == DISTRICT:
            continue
        parts = tokens(path)
        counts[parts[1]] += remove(clean, parts)
    section = clean.get("sections", {}).get("1.2")
    if isinstance(section, dict):
        data = section.get("data", {})
        counts["1.2"] += len([k for k in data if k != "district"])
        counts["1.2"] += len([k for k in section if k != "data"])
        clean["sections"]["1.2"] = {"data": {"district": data.get("district")}}
    counts["metadata"] += strip_provenance(clean)
    return clean, counts


def scan(node, money=False):
    flags = set()
    if isinstance(node, dict):
        for key, value in node.items():
            flags.update(scan(value, money or key.endswith("_rs") or key in {"gross_profit_ratio", "net_profit_ratio", "return_on_equity", "return_on_total_assets"}))
    elif isinstance(node, list):
        for value in node:
            flags.update(scan(value, money))
    elif isinstance(node, (int, float)) and not isinstance(node, bool):
        if 100000000000 <= abs(node) < 1000000000000 and float(node).is_integer():
            flags.add("nic_pattern")
    elif isinstance(node, str):
        if money:
            numeric = node.replace(",", "").strip()
            if re.fullmatch(r"\d{12}(?:\.0+)?", numeric):
                flags.add("nic_pattern")
            return flags
        if re.search(r"(?<!\d)(?:\d{9}[VXvx]|\d{12})(?!\d)", node):
            flags.add("nic_pattern")
        if re.search(r"(?<!\d)(?:0(?:[ -]*\d){9}|\+94(?:[ -]*\d){9,10})(?!\d)", node):
            flags.add("phone_pattern")
        if re.search(r"(?<!\d)\d{10,16}(?!\d)", node):
            flags.add("long_number")
        if re.search(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", node):
            flags.add("email_pattern")
    return flags


def check_clean(directory=None, schema_path=None):
    directory = directory or config.JSON_DIR
    schema_path = schema_path or config.TEMPLATE_SCHEMA_PATH
    try:
        fields = json.loads(schema_path.read_text(encoding="utf-8"))["private_fields"]
        for path in directory.glob("*.json"):
            plan = json.loads(path.read_text(encoding="utf-8"))
            cleaned, counts = clean_plan(plan, fields)
            if sum(counts.values()) or scan(cleaned):
                return False
        return directory.is_dir()
    except (ValueError, OSError, KeyError, TypeError):
        return False


def check_leaks(directory=None, schema_path=None, raw_dir=None):
    directory = directory or config.JSON_DIR
    try:
        fields = json.loads((schema_path or config.TEMPLATE_SCHEMA_PATH).read_text(encoding="utf-8"))["private_fields"]
        plans = [(p.stem, json.loads(p.read_text(encoding="utf-8"))) for p in sorted(directory.glob("plan_*.json"))
                 if re.fullmatch(r"plan_\d+", p.stem)]
        profiles = load_profiles(raw_dir or config.JSON_RAW_DIR, fields, plans)
        return directory.is_dir() and all(not scan_document(plan, profiles[pid]) for pid, plan in plans)
    except (ValueError, OSError, KeyError, TypeError):
        return False


def mask_all(input_dir=None, output_dir=None, schema_path=None):
    input_dir = input_dir or config.JSON_RAW_DIR
    output_dir = output_dir or config.JSON_DIR
    schema_path = schema_path or config.TEMPLATE_SCHEMA_PATH
    if output_dir.resolve() == input_dir.resolve() or output_dir.is_symlink():
        raise ValueError("unsafe_output")
    fields = json.loads(schema_path.read_text(encoding="utf-8"))["private_fields"]
    for field in fields:
        tokens(field)
    statuses = {}
    report_path = input_dir / "validation_report.json"
    if report_path.exists():
        report = json.loads(report_path.read_text(encoding="utf-8"))
        statuses = {p["plan_id"]: p["status"] for p in report["plans"]}
    output_dir.mkdir(parents=True, exist_ok=True)
    for old in output_dir.iterdir():
        if old.is_file() or old.is_symlink():
            old.unlink()
    report = {"plans_read": 0, "plans_saved": 0, "plans_refused": [], "fields_removed_per_section": {}}
    counts = Counter()
    paths = [p for p in sorted(input_dir.glob("plan_*.json")) if re.fullmatch(r"plan_\d+", p.stem)]
    plans = [(p.stem, json.loads(p.read_text(encoding="utf-8"))) for p in paths]
    profiles = load_profiles(input_dir, fields, plans)
    redacted_fields, redacted_rules = Counter(), Counter()
    for path in sorted(input_dir.glob("plan_*.json")):
        if not re.fullmatch(r"plan_\d+", path.stem):
            continue
        pid = path.stem
        report["plans_read"] += 1
        try:
            plan = json.loads(path.read_text(encoding="utf-8"))
            clean, removed = clean_plan(plan, fields)
            counts.update(removed)
            clean["plan_id"] = pid
            clean["validation_status"] = statuses.get(pid, plan.get("validation_status"))
            identifier_flags = scan(clean) | {rule for _, rule in scan_document(clean, profiles[pid]) if rule in {"number_pattern", "email"}}
            clean, field_counts, rule_counts = scrub(clean, profiles[pid])
            redacted_fields.update(field_counts)
            redacted_rules.update(rule_counts)
            flags = scan(clean)
            flags.update(identifier_flags)
            flags.update(rule for _, rule in scan_document(clean, profiles[pid]))
            if clean["validation_status"] not in {"pass", "pass_with_notes", "review"}:
                flags.add("validation_status_missing")
            if flags:
                report["plans_refused"].append({"plan_id": pid, "patterns": sorted(flags)})
                continue
            (output_dir / (pid + ".json")).write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")
            report["plans_saved"] += 1
        except (ValueError, TypeError, KeyError):
            report["plans_refused"].append({"plan_id": pid, "patterns": ["invalid_plan"]})
    report["fields_removed_per_section"] = dict(counts)
    report["redactions_per_field"] = dict(redacted_fields)
    report["redactions_per_rule"] = dict(redacted_rules)
    (output_dir / "mask_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
