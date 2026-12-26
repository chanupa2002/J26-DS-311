"""Sector-proxy retrieval evaluation; no plan text in reports."""
import argparse
import json
import random
import time
from collections import Counter

import numpy as np

from . import config
from ..retrieval import PlanRetriever, RetrievalError, build_query


def metrics(ranking, relevant):
    first = next((i for i, pid in enumerate(ranking, 1) if pid in relevant), None)
    return {"hit1": int(first is not None and first <= 1),
            "hit3": int(first is not None and first <= 3),
            "hit5": int(first is not None and first <= 5),
            "mrr": 1 / first if first else 0.}


def aggregate(values):
    if not values:
        return {"mean": None, "ci_low": None, "ci_high": None}
    a = np.asarray(values, dtype=float)
    rng = np.random.default_rng(config.SEED)
    samples = rng.choice(a, (config.BOOTSTRAP_SAMPLES, len(a)), replace=True).mean(axis=1)
    low, high = np.percentile(samples, [2.5, 97.5], method="linear")
    return {"mean": float(a.mean()), "ci_low": float(low), "ci_high": float(high)}


def profile_from_plan(plan):
    def data(section):
        return plan.get("sections", {}).get(section, {}).get("data", {})
    swot = data("2.6")
    return {
        "products_or_services": [row.get("product_or_service") for row in data("3.1").get("rows", [])],
        "objectives": [row.get("text") for row in data("2.4").get("options", []) if row.get("ticked")],
        "district": data("1.2").get("district"),
        "swot": {"strengths": swot.get("strengths", []), "opportunities": swot.get("opportunities", [])},
    }


def evaluate(retriever, directory=None, output_dir=None):
    directory, output_dir = directory or config.JSON_DIR, output_dir or config.OUTPUT_DIR
    plans = {}
    for path in sorted(directory.glob("plan_*.json")):
        plan = json.loads(path.read_text(encoding="utf-8"))
        plans[path.stem] = plan
    truth = {pid: p.get("sections", {}).get("2.1", {}).get("data", {}).get("selected") for pid, p in plans.items()}
    sector_counts = Counter(s for s in truth.values() if s)
    sector_codes = {sector: index for index, sector in enumerate(sorted(sector_counts), 1)}
    candidates = sorted({r["plan_id"] for r in retriever.rows})
    if any(pid not in candidates for pid in plans):
        raise RetrievalError("evaluation_index_missing_plans")
    rng = random.Random(config.SEED)
    records, skipped = [], []
    for pid, plan in plans.items():
        sector = truth[pid]
        if not sector or sector_counts[sector] < 2:
            skipped.append({"plan_id": pid, "reason": "no_sector" if not sector else "only_plan_in_sector"})
            continue
        profile = profile_from_plan(plan)
        assert "sector" not in profile
        build_query(profile)
        relevant = {other for other in candidates if other != pid and truth.get(other) == sector}
        methods = {}
        for method in ("random", "keyword", "dense", "hybrid"):
            start = time.perf_counter()
            if method == "random":
                ranking = [p for p in candidates if p != pid]
                rng.shuffle(ranking)
                degraded = False
                timing = {"embedding_seconds": 0., "search_seconds": 0.}
            else:
                result = retriever.retrieve(profile, k_plans=len(candidates), exclude_plan_ids={pid}, mode=method)
                ranking = [p["plan_id"] for p in result["plans"]]
                degraded, timing = result["degraded"], result["timing"]
            elapsed = time.perf_counter() - start
            methods[method] = {**metrics(ranking, relevant), "latency_seconds": elapsed,
                               "embedding_seconds": timing["embedding_seconds"], "search_seconds": timing["search_seconds"],
                               "within_10_seconds": elapsed <= 10, "degraded": degraded}
        records.append({"plan_id": pid, "sector_code": sector_codes[sector], "methods": methods})
    results = {}
    for method in ("random", "keyword", "dense", "hybrid"):
        samples = [r["methods"][method] for r in records]
        latencies = [s["latency_seconds"] for s in samples]
        results[method] = {
            **{metric: aggregate([s[metric] for s in samples]) for metric in ("hit1", "hit3", "hit5", "mrr")},
            "queries": len(samples), "mean_latency_seconds": float(np.mean(latencies)) if latencies else None,
            "max_latency_seconds": max(latencies, default=None),
            "degraded_queries": sum(s["degraded"] for s in samples),
            "queries_over_10_seconds": sum(not s["within_10_seconds"] for s in samples),
        }
    wilcoxon = {}
    try:
        from scipy.stats import wilcoxon as paired_wilcoxon
        for other in ("dense", "keyword"):
            delta = [r["methods"]["hybrid"]["mrr"] - r["methods"][other]["mrr"] for r in records]
            if not delta:
                wilcoxon[other] = {"statistic": None, "p_value": None}
            elif all(d == 0 for d in delta):
                wilcoxon[other] = {"statistic": 0., "p_value": 1.}
            else:
                test = paired_wilcoxon(delta, zero_method="wilcox", alternative="two-sided", method="auto")
                wilcoxon[other] = {"statistic": float(test.statistic), "p_value": float(test.pvalue)}
    except ImportError:
        wilcoxon["scipy_installed"] = False
    report = {"queries_used": len(records), "skipped": skipped, "methods": results,
              "per_sector_query_counts": dict(sorted(Counter(r["sector_code"] for r in records).items())),
              "wilcoxon": wilcoxon, "embedding_api_calls": retriever.api_calls, "cache_hits": retriever.cache_hits,
              "per_query": records}
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "retrieval_eval.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    return report


def print_report(report):
    print("queries", report["queries_used"])
    for method, result in report["methods"].items():
        for metric in ("hit1", "hit3", "hit5", "mrr"):
            print(method, metric, *result[metric].values(), result["queries"])
        print(method, "latency", result["mean_latency_seconds"], result["max_latency_seconds"],
              "degraded", result["degraded_queries"], "over_10", result["queries_over_10_seconds"])
    for item in report["skipped"]:
        print(item["plan_id"], item["reason"])
    for sector, count in report["per_sector_query_counts"].items():
        print("sector", sector, count)
    for method, test in report["wilcoxon"].items():
        print("wilcoxon", method, test)
    print("embedding_api_calls", report["embedding_api_calls"], "cache_hits", report["cache_hits"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["retrieval"])
    parser.parse_args()
    try:
        retriever = PlanRetriever(cache_path=config.CACHE_PATH)
        print_report(evaluate(retriever))
        return 0
    except RetrievalError:
        print("retrieval_evaluation_failed", 1)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
