"""Schema-selected chunks; private words stay in memory during leak checks."""
import hashlib
import csv
import json
import logging
import random
import re
import time
from collections import Counter, defaultdict

import numpy as np

from . import config
from ..plan_ingest.canonicalise import unit_vector
from ..privacy import load_profiles, check_chunk


def strings(node):
    if isinstance(node, str):
        if node.strip().casefold() not in {"", "n/a", "na", "-", "–", "—"}:
            yield node.strip()
    elif isinstance(node, dict):
        if "en" in node:
            yield from strings(node["en"])
        else:
            for value in node.values():
                yield from strings(value)
    elif isinstance(node, list):
        for value in node:
            yield from strings(value)


def at_path(node, parts):
    if not parts:
        yield node
        return
    if not isinstance(node, dict):
        return
    key = parts[0].removesuffix("[]")
    value = node.get(key)
    if parts[0].endswith("[]"):
        for child in value or []:
            yield from at_path(child, parts[1:])
    else:
        yield from at_path(value, parts[1:])


def section_text(plan, schema):
    sections = plan.get("sections", {})
    output = {}
    private = set(schema["excluded_pii"])
    for section, definition in schema["sections"].items():
        if section in private:
            continue
        block = sections.get(section, {})
        if block.get("status") in {"not_in_plan", "blank_in_plan"}:
            continue
        data = block.get("data", {})
        text = []
        kind = definition["type"]
        if kind == "multi_choice":
            for option in data.get("options", []):
                if option.get("ticked"):
                    text.extend(strings(option.get("text")))
            for field in set(definition.get("text_fields", {}).values()) | {"other_text"}:
                text.extend(strings(data.get(field)))
        elif kind == "texts":
            for field in definition["fields"]:
                text.extend(strings(data.get(field)))
        elif kind == "lists":
            for field in definition["lists"]:
                text.extend(strings(data.get(field)))
        elif kind == "table" and section not in {"2.8"}:
            for row in data.get("rows", []):
                for field, value_type in definition["columns"].items():
                    if value_type == "text" and field != "row_code":
                        text.extend(strings(row.get(field)))
        for field in definition.get("extra_fields", {}):
            text.extend(strings(data.get(field)))
        if text:
            output[section] = "\n".join(dict.fromkeys(text))
    district = next(strings(sections.get("1.2", {}).get("data", {}).get("district")), "")
    sector = sections.get("2.1", {}).get("data", {}).get("selected") or ""
    costs = sections.get("4.1", {}).get("data", {})
    product_rows = sections.get("3.1", {}).get("data", {}).get("rows", [])
    products = [r["canonical_name"] for r in product_rows if r.get("canonical_name")]
    main_costs = []
    for key in ("variable_costs", "fixed_costs"):
        rows = sorted(costs.get(key, []), key=lambda r: r.get("cost_rs") or 0, reverse=True)
        main_costs.extend(r["canonical_name"] for r in rows[:3] if r.get("canonical_name"))
    summary = [sector, district, *products, *main_costs, output.get("2.4", "")]
    output["plan_summary"] = "\n".join(dict.fromkeys(t for t in summary if t))
    return output, district, sector


def split_text(text):
    text = text.strip()
    if not text:
        return []
    chunks, start = [], 0
    while start < len(text):
        end = min(start + config.MAX_CHARS, len(text))
        if end < len(text):
            candidates = [m.end() for m in re.finditer(r"[.!?](?:\s|$)|\n|[•]", text[start:end])]
            usable = [i for i in candidates if i > config.OVERLAP * 2]
            if usable:
                end = start + max(usable)
        chunks.append(text[start:end])
        if end == len(text):
            break
        start = end - config.OVERLAP
    return chunks


def embed_batch(texts):
    from google.genai import types
    from app.components.livelihood_planning.model_2_swot.gemini_client import create_gemini_client
    previous = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        client = create_gemini_client()
        response = client.models.embed_content(
            model=config.MODEL, contents=texts,
            config=types.EmbedContentConfig(task_type="RETRIEVAL_DOCUMENT", output_dimensionality=config.DIMENSIONS),
        )
        return [unit_vector(item.values) for item in response.embeddings]
    finally:
        logging.disable(previous)


def build_all(directory=None, raw_dir=None, output_dir=None, cache_path=None, schema_path=None, embed=None):
    directory, raw_dir = directory or config.JSON_DIR, raw_dir or config.JSON_RAW_DIR
    output_dir, cache_path = output_dir or config.OUTPUT_DIR, cache_path or config.CACHE_PATH
    schema = json.loads((schema_path or config.TEMPLATE_SCHEMA_PATH).read_text(encoding="utf-8"))
    plans = []
    for path in sorted(directory.glob("plan_*.json")):
        if re.fullmatch(r"plan_\d+", path.stem):
            plans.append((path.stem, json.loads(path.read_text(encoding="utf-8"))))
            if not (raw_dir / path.name).is_file():
                raise ValueError("leak_reference_missing")
    prepared = [(pid, *section_text(plan, schema)) for pid, plan in plans]
    profiles = load_profiles(raw_dir, schema["private_fields"], plans)
    chunks, refused = [], []
    review_rows = []
    counts = Counter()
    # Complete every leak check before creating an embedding client.
    for pid, sections, district, sector in prepared:
        for section, text in sections.items():
            for index, part in enumerate(split_text(text)):
                counts[section] += 1
                matches = check_chunk(part, profiles[pid])
                reasons = {rule for _, rule in matches}
                for word, rule in sorted(matches):
                    review_rows.append({"plan_id": pid, "section": section, "matched_word": word, "rule": rule})
                if reasons:
                    refused.append({"plan_id": pid, "section": section, "reasons": sorted(reasons)})
                    continue
                digest = hashlib.sha256(part.encode("utf-8")).hexdigest()
                chunks.append({"chunk_id": f"{pid}_{section}_{index:03d}_{digest[:16]}", "plan_id": pid,
                               "section": section, "text": part, "district": district or None,
                               "sector": sector or None, "char_count": len(part)})
    output_dir.mkdir(parents=True, exist_ok=True)
    with (output_dir / "refused_review.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["plan_id", "section", "matched_word", "rule"])
        writer.writeheader()
        writer.writerows(review_rows)
    cache = {"model": config.MODEL, "dimensions": config.DIMENSIONS, "vectors": {}}
    if cache_path.exists():
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
        if cache.get("model") != config.MODEL or cache.get("dimensions") != config.DIMENSIONS:
            raise ValueError("embedding_cache_mismatch")
    vectors = cache.setdefault("kb_retrieval_document_vectors", {})
    def key(chunk):
        return hashlib.sha256(chunk["text"].encode("utf-8")).hexdigest()
    missing = {key(chunk): chunk["text"] for chunk in chunks if key(chunk) not in vectors}
    calls = 0
    entries = list(missing.items())
    for start in range(0, len(entries), config.BATCH_SIZE):
        batch = entries[start:start + config.BATCH_SIZE]
        try:
            if embed is not None:
                values = [unit_vector(embed(text)) for _, text in batch]
                calls += len(batch)
            else:
                calls += 1
                try:
                    values = embed_batch([text for _, text in batch])
                except Exception as exc:
                    status = getattr(exc, "code", 0)
                    if status not in (429, 500, 503):
                        raise
                    time.sleep(2)
                    calls += 1
                    values = embed_batch([text for _, text in batch])
            if len(values) != len(batch):
                raise ValueError()
        except Exception as exc:
            status = getattr(exc, "code", 0)
            status = status if isinstance(status, int) else 0
            raise RuntimeError(f"kb_embedding_failed {status}") from None
        vectors.update({digest: value for (digest, _), value in zip(batch, values)})
        cache_path.write_text(json.dumps(cache), encoding="utf-8")
    for chunk in chunks:
        chunk["embedding"] = unit_vector(vectors[key(chunk)])
    by_plan = defaultdict(list)
    for chunk in chunks:
        by_plan[chunk["plan_id"]].append(chunk)
    def sanity_checks(ids, size):
        return [sanity_score(pid) for pid in random.Random(config.SEED).sample(ids, min(size, len(ids)))]

    def sanity_score(pid):
        own = by_plan[pid]
        summaries = [c for c in own if c["section"] == "plan_summary"]
        sections = [c for c in own if c["section"] != "plan_summary"]
        others = [c for c in chunks if c["plan_id"] != pid and c["section"] != "plan_summary"]
        score = {"plan_id": pid, "own": None, "other": None, "closer": None}
        if summaries and sections and others:
            vector = np.mean([c["embedding"] for c in summaries], axis=0)
            vector /= np.linalg.norm(vector)
            score["own"] = float(np.mean([np.dot(vector, c["embedding"]) for c in sections]))
            score["other"] = float(np.mean([np.dot(vector, c["embedding"]) for c in others]))
            score["closer"] = score["own"] > score["other"]
        return score
    sanity = sanity_checks([pid for pid, _ in plans], 3)
    eligible = [pid for pid, _ in plans if any(c["section"] == "plan_summary" for c in by_plan[pid])]
    sanity_ten = sanity_checks(eligible, 10)
    lengths = [c["char_count"] for c in chunks]
    report = {"plans": len(plans), "chunks_per_section": dict(sorted(counts.items())),
              "chunks_embedded": len(chunks), "chunks_refused": len(refused), "refused": refused,
              "embedding_api_calls": calls,
              "characters": {"min": min(lengths, default=0), "median": float(np.median(lengths)) if lengths else 0, "max": max(lengths, default=0)},
              "sanity": sanity, "sanity_ten": sanity_ten,
              "sanity_share": sum(s["closer"] is True for s in sanity) / len(sanity) if sanity else 0,
              "sanity_ten_share": sum(s["closer"] is True for s in sanity_ten) / len(sanity_ten) if sanity_ten else 0,
              "plans_without_summary": [pid for pid, _ in plans if pid not in eligible],
              "refusals_by_rule": dict(Counter(rule for item in refused for rule in item["reasons"]))}
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "chunks.json").write_text(json.dumps(chunks, ensure_ascii=False, indent=2), encoding="utf-8")
    (output_dir / "kb_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
