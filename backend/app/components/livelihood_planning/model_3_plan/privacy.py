"""Local rare-private-word and complete-identifier checks."""
import calendar
import json
import re
from collections import Counter, defaultdict

from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS

NUMBER_WORDS = set("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred thousand million billion first second third fourth fifth".split())
COMMON = set(ENGLISH_STOP_WORDS) | NUMBER_WORDS | {"name", "address"}
COMMON |= {s.casefold() for s in (*calendar.month_name, *calendar.month_abbr, *calendar.day_name, *calendar.day_abbr) if s}


def tokens(path):
    match = re.fullmatch(r"sections\.(\d+(?:\.\d+)?)\.(.+)", path)
    if not match:
        raise ValueError("private_schema_invalid")
    return ["sections", match[1], *match[2].split(".")]


def word_list(text):
    return re.findall(r"[^\W_]+", text.casefold())


def private_profiles(raw_dir, fields, plans, strings, at_path, frequency_plans=None):
    frequency = defaultdict(set)
    district_words = set()
    for pid, plan in frequency_plans if frequency_plans is not None else plans:
        for text in strings(plan):
            for word in set(word_list(text)):
                frequency[word].add(pid)
        district = plan.get("sections", {}).get("1.2", {}).get("data", {}).get("district")
        for text in strings(district):
            district_words.update(word_list(text))
    profiles = {}
    for pid, _ in plans:
        raw = json.loads((raw_dir / (pid + ".json")).read_text(encoding="utf-8"))
        profile = {"rare": defaultdict(set), "names": [], "addresses": [], "numbers": []}
        for field in fields:
            if field == "sections.1.2.data.district":
                continue
            rule = "address_word_rare" if any(s in field for s in ("address", "division", "secretariat")) else "name_word_rare"
            for value in at_path(raw, tokens(field)):
                for text in strings(value):
                    parts = word_list(text)
                    for word in set(parts):
                        if len(word) >= 4 and len(frequency[word]) <= 2 and word not in COMMON and word not in district_words:
                            profile["rare"][word].add(rule)
                    if field.endswith(".entrepreneur_full_name"):
                        parts = [p for p in parts if p not in {"mr", "mrs", "ms", "dr"}]
                        if len(parts) >= 2:
                            profile["names"].append(parts)
                    if field.endswith((".permanent_address", ".business_address")):
                        for line in text.splitlines():
                            address = word_list(line)
                            if address and address != ["same", "as", "permanent", "address"]:
                                profile["addresses"].append(address)
                    if any(k in field for k in ("telephone", "nic_number", "household_number", "account_number", "customer_id")):
                        digits = re.sub(r"\D", "", text)
                        if len(digits) >= 6:
                            profile["numbers"].append(digits)
        profiles[pid] = profile
    return profiles


def matches(text, profile):
    positions = list(re.finditer(r"[^\W_]+", text))
    parts = [m.group().casefold() for m in positions]
    placeholders = [m.span() for m in re.finditer(r"\[(?:NAME|ADDRESS)\]", text)]
    found = set()
    def add(start, end, rule):
        if not any(start >= a and end <= b for a, b in placeholders):
            found.add((start, end, rule))
    for position, word in zip(positions, parts):
        for rule in profile["rare"].get(word, ()):
            add(position.start(), position.end(), rule)
    for name in profile["names"]:
        for i in range(len(parts) - len(name) + 1):
            if Counter(parts[i:i + len(name)]) == Counter(name):
                add(positions[i].start(), positions[i + len(name) - 1].end(), "full_name")
        for i in range(len(parts) - 1):
            if parts[i] in name and parts[i + 1] in name:
                add(positions[i].start(), positions[i + 1].end(), "full_name")
    for address in profile["addresses"]:
        for i in range(len(parts) - len(address) + 1):
            if parts[i:i + len(address)] == address:
                add(positions[i].start(), positions[i + len(address) - 1].end(), "full_address")
    patterns = (
        r"(?<!\d)(?:\d{9}[VXvx]|\d{12})(?!\d)",
        r"(?<!\d)(?:0(?:[ -]*\d){9}|\+94(?:[ -]*\d){9,10})(?!\d)",
        r"(?<!\d)\d{10,16}(?!\d)",
        r"(?<!\d)\d{1,3}(?:[ \-|]+\d{1,3}){5,}(?!\d)",
        r"(?<!\d)\d(?:[ |]+\d){7,}(?!\d)",
    )
    for pattern in patterns:
        for match in re.finditer(pattern, text):
            add(match.start(), match.end(), "number_pattern")
    for match in re.finditer(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", text):
        add(match.start(), match.end(), "email")
    # Complete private number strings are checked even when shorter than a public pattern.
    for match in re.finditer(r"\d(?:[\d -]*\d)?", text):
        if re.sub(r"\D", "", match.group()) in profile["numbers"]:
            add(match.start(), match.end(), "number_pattern")
    return found


def check_chunk(text, profile):
    return {(text[a:b].casefold(), rule) for a, b, rule in matches(text, profile)}


def text_values(node, path=""):
    if isinstance(node, dict):
        for key, value in node.items():
            yield from text_values(value, path + "." + key if path else key)
    elif isinstance(node, list):
        for value in node:
            yield from text_values(value, path + "[]")
    elif isinstance(node, str):
        yield path, node


def scan_document(document, profile):
    return [(path, rule) for path, text in text_values(document)
            for _, _, rule in matches(text, profile)]


def scrub(document, profile):
    per_field, per_rule = Counter(), Counter()
    protected = {"units", "quantity", "expected_sales_volume", "gross_profit_ratio", "net_profit_ratio",
                 "return_on_total_assets", "return_on_equity", "formula_values", "total_values"}
    def visit(node, path="", numeric=False):
        if isinstance(node, dict):
            return {key: visit(value, path + "." + key if path else key,
                               numeric or key in protected or key.endswith("_rs"))
                    for key, value in node.items()}
        if isinstance(node, list):
            return [visit(value, path + "[]", numeric) for value in node]
        if not isinstance(node, str) or numeric:
            return node
        if path in {"sections.2.7.data.rows[].who", "sections.2.7.data.rows[].who.en"}:
            if node.strip() and node.strip().casefold() not in {"n/a", "-", "—"} and node != "[NAME]":
                per_field[path] += 1
                per_rule["person_name_cell"] += 1
                return "[NAME]"
            return node
        candidates = [m for m in matches(node, profile) if m[2] not in {"number_pattern", "email"}]
        selected, end = [], -1
        for a, b, rule in sorted(candidates, key=lambda m: (m[0], -(m[1] - m[0]), m[2])):
            if a >= end:
                selected.append((a, b, rule))
                end = b
        for a, b, rule in reversed(selected):
            marker = "[ADDRESS]" if rule in {"full_address", "address_word_rare"} else "[NAME]"
            node = node[:a] + marker + node[b:]
            per_field[path] += 1
            per_rule[rule] += 1
        return node
    return visit(document), per_field, per_rule


def load_profiles(raw_dir, fields, plans):
    from .plan_ingest.mask import clean_plan
    from .plan_kb.build import strings, at_path
    baseline = []
    for pid, _ in plans:
        raw = json.loads((raw_dir / (pid + ".json")).read_text(encoding="utf-8"))
        baseline.append((pid, clean_plan(raw, fields)[0]))
    return private_profiles(raw_dir, fields, plans, strings, at_path, frequency_plans=baseline)
