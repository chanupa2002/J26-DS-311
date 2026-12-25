"""Canonical item names using cached embeddings and category-local clustering."""
import csv
import json
import logging
import re
import unicodedata
from collections import Counter

import numpy as np
from sklearn.cluster import AgglomerativeClustering
from rapidfuzz.fuzz import token_set_ratio

from . import config

CATEGORIES = {
    "variable_cost": ("4.1", "variable_costs", "item"),
    "fixed_cost": ("4.1", "fixed_costs", "item"),
    "product": ("3.1", "rows", "product_or_service"),
    "asset": ("2.8", "rows", "resource_type"),
}
MODEL = "gemini-embedding-001"
DIMENSIONS = 768


def normalise(text):
    text = unicodedata.normalize("NFKC", text).lower().strip()
    if text in {"", "n/a", "na", "-", "–", "—"}:
        return ""
    text = re.sub(r"\d+(?:[.,]\d+)*", " ", text)
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\b(?:kg|g|l|ml|pcs|nos|units)\b", " ", text)
    return " ".join(text.split())


def embed_name(name):
    from google.genai import types
    from app.components.livelihood_planning.model_2_swot.gemini_client import create_gemini_client

    previous = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        client = create_gemini_client()
        response = client.models.embed_content(
            model=MODEL,
            contents=name,
            config=types.EmbedContentConfig(
                task_type="SEMANTIC_SIMILARITY",
                output_dimensionality=DIMENSIONS,
            ),
        )
    finally:
        logging.disable(previous)
    return response.embeddings[0].values


def unit_vector(values):
    vector = np.asarray(values, dtype=float)
    if vector.shape != (DIMENSIONS,) or not np.isfinite(vector).all() or np.linalg.norm(vector) == 0:
        raise ValueError("embedding_invalid")
    return (vector / np.linalg.norm(vector)).tolist()


def cluster_indices(similarities, threshold, names=None):
    size = len(similarities)
    if size < 2:
        return [list(range(size))] if size else []
    if names is None:
        distances = np.clip(1 - similarities, 0, 2)
        np.fill_diagonal(distances, 0)
        labels = AgglomerativeClustering(n_clusters=None, metric="precomputed", linkage="average", distance_threshold=1 - threshold + 1e-12).fit_predict(distances)
        return [[i for i, assigned in enumerate(labels) if assigned == label] for label in sorted(set(labels))]
    allowed = similarities >= threshold - 1e-12
    for i in range(size):
        for j in range(i):
            allowed[i, j] = allowed[j, i] = bool(allowed[i, j] and (
                token_set_ratio(names[i], names[j]) >= 60 or similarities[i, j] >= threshold + 0.03 - 1e-12
            ))
    groups = [[i] for i in range(size)]
    while True:
        best = None
        for i, left in enumerate(groups):
            for j in range(i):
                cross = np.ix_(left, groups[j])
                score = float(similarities[cross].mean())
                if allowed[cross].all() and score >= threshold - 1e-12:
                    if best is None or score > best[0]:
                        best = (score, j, i)
        if best is None:
            return groups
        _, left, right = best
        groups[left] += groups.pop(right)


def choose_threshold(sweep, unique_count):
    passing = [row for row in sweep if row["largest_cluster"] <= unique_count * .15
               and row["single_member_clusters"] <= row["clusters"] * .70]
    if passing:
        return min(passing, key=lambda row: row["threshold"])["threshold"], False
    return min(sweep, key=lambda row: (row["largest_cluster"], row["threshold"]))["threshold"], True


def canonicalise_all(directory=None, cache_path=None, review_path=None, embed=None, cache_only=False, privacy_profiles=None):
    directory = directory or config.JSON_DIR
    cache_path = cache_path or config.DATA_LOCAL_DIR / "embedding_cache.json"
    review_path = review_path or config.DATA_LOCAL_DIR / "item_clusters_review.csv"
    embed = embed or embed_name
    cache = {"model": MODEL, "dimensions": DIMENSIONS, "vectors": {}}
    if cache_path.exists():
        stored = json.loads(cache_path.read_text(encoding="utf-8"))
        if stored.get("model") == MODEL and stored.get("dimensions") == DIMENSIONS:
            cache = stored
    plans = []
    items = {category: [] for category in CATEGORIES}
    for path in sorted(directory.glob("plan_*.json")):
        if not re.fullmatch(r"plan_\d+", path.stem):
            continue
        plan = json.loads(path.read_text(encoding="utf-8"))
        plans.append((path, plan))
        for category, (section, rows_key, name_key) in CATEGORIES.items():
            for row in plan.get("sections", {}).get(section, {}).get("data", {}).get(rows_key, []):
                original = row.get(name_key)
                original = original.get("en", "") if isinstance(original, dict) else original
                name = normalise(original) if isinstance(original, str) else ""
                if name:
                    items[category].append((row, name, original))
    calls = 0
    for name in sorted({name for rows in items.values() for _, name, _ in rows}):
        if name not in cache["vectors"]:
            if cache_only:
                raise RuntimeError("embedding_cache_missing")
            calls += 1
            try:
                cache["vectors"][name] = unit_vector(embed(name))
            except Exception:
                raise RuntimeError("embedding_failed") from None
            cache_path.write_text(json.dumps(cache), encoding="utf-8")
        else:
            cache["vectors"][name] = unit_vector(cache["vectors"][name])
    report = {}
    review = []
    for category, rows in items.items():
        frequencies = Counter(name for _, name, _ in rows)
        names = sorted(frequencies)
        vectors = np.array([cache["vectors"][name] for name in names])
        similarities = np.clip(vectors @ vectors.T, -1, 1) if names else np.empty((0, 0))
        pair_values = similarities[np.triu_indices(len(names), 1)]
        distribution = np.percentile(pair_values, [0, 5, 25, 50, 75, 95, 99, 100]).tolist() if pair_values.size else [None] * 8
        sweep = []
        for candidate in config.CANONICAL_THRESHOLD_SWEEP:
            candidate_groups = cluster_indices(similarities, candidate)
            sweep.append({"threshold": candidate, "clusters": len(candidate_groups),
                          "single_member_clusters": sum(len(g) == 1 for g in candidate_groups),
                          "largest_cluster": max(map(len, candidate_groups), default=0)})
        chosen, needs_review = choose_threshold(sweep, len(names))
        threshold = config.CANONICAL_THRESHOLDS[category]
        threshold = chosen if threshold is None else threshold
        unguarded = cluster_indices(similarities, threshold)
        guarded = cluster_indices(similarities, threshold, names)
        blocked = sum(
            similarities[i, j] >= threshold - 1e-12 and token_set_ratio(names[i], names[j]) < 60
            and similarities[i, j] < threshold + .03 - 1e-12
            for i in range(len(names)) for j in range(i)
        )
        groups = [[names[i] for i in group] for group in guarded]
        mapping = {}
        flagged = 0
        for group in groups:
            canonical = min(group, key=lambda name: (-frequencies[name], len(name), name))
            mapping.update({name: canonical for name in group})
            similarities = [float(np.dot(cache["vectors"][left], cache["vectors"][right])) for i, left in enumerate(group) for right in group[i + 1:]]
            low, high = (max(-1, min(similarities)), min(1, max(similarities))) if similarities else (1.0, 1.0)
            flagged += low < 0.80
            review.append({
                "category": category, "canonical_name": canonical,
                "member_names": json.dumps(sorted({original for _, name, original in rows if name in group})),
                "member_count": len(group), "cosine_min": low, "cosine_max": high,
            })
        for row, name, _ in rows:
            row["canonical_name"] = mapping[name]
        report[category] = {
            "items": len(rows), "unique_names": len(names), "clusters": len(groups),
            "single_member_clusters": sum(len(group) == 1 for group in groups),
            "largest_cluster": max(map(len, groups), default=0),
            "clusters_flagged": flagged,
            "threshold": threshold, "needs_review": needs_review,
            "guard_blocked": int(blocked),
            "guard_prevented_cluster_merges": len(guarded) - len(unguarded),
            "distribution": distribution, "sweep": sweep,
        }
    redacted_fields, redacted_rules = Counter(), Counter()
    if privacy_profiles is not None:
        from ..privacy import scrub, scan_document
        scrubbed = []
        for path, plan in plans:
            plan, fields, rules = scrub(plan, privacy_profiles[path.stem])
            if scan_document(plan, privacy_profiles[path.stem]):
                raise RuntimeError("canonical_privacy_failed")
            redacted_fields.update(fields)
            redacted_rules.update(rules)
            scrubbed.append((path, plan))
        plans = scrubbed
    for path, plan in plans:
        path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    mask_report_path = directory / "mask_report.json"
    if privacy_profiles is not None and mask_report_path.exists():
        masked = json.loads(mask_report_path.read_text(encoding="utf-8"))
        for key, counts in (("redactions_per_field", redacted_fields), ("redactions_per_rule", redacted_rules)):
            combined = Counter(masked.get(key, {}))
            combined.update(counts)
            masked[key] = dict(combined)
        mask_report_path.write_text(json.dumps(masked, indent=2), encoding="utf-8")
    cache_path.write_text(json.dumps(cache), encoding="utf-8")
    with review_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["category", "canonical_name", "member_names", "member_count", "cosine_min", "cosine_max"])
        writer.writeheader()
        writer.writerows(review)
    (directory / "canonical_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report, calls
