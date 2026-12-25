"""Deterministic statistics from observed clean plans only."""
import json
import math
import re
from collections import defaultdict

import numpy as np

from . import config


def numeric(value):
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        return None
    return float(value) if math.isfinite(value) else None


def divide(left, right):
    return left / right if left is not None and right is not None and right > 0 else None


def data(plan, section):
    return plan.get("sections", {}).get(section, {}).get("data", {})


def observed(value):
    if isinstance(value, dict):
        if value.get("source") in {"imputed", "peer_fill", "filled"}:
            return None
        value = value.get("used", value.get("value"))
    return numeric(value)


def plan_values(plan):
    costs, sales, funds = data(plan, "4.1"), data(plan, "3.1"), data(plan, "4.2")
    block = costs.get("formula_values", {})
    revenue = observed(sales.get("total_sales_revenue_rs"))
    vc = observed(costs.get("total_variable_cost_rs"))
    fc = observed(costs.get("total_fixed_cost_rs"))
    net = revenue - vc - fc if None not in (revenue, vc, fc) else None
    gross = revenue - vc if None not in (revenue, vc) else None
    setup = observed(funds.get("total_values", {}).get("used"))
    return {
        "unit_selling_price": observed(costs.get("usp_rs")),
        "unit_variable_cost": None if costs.get("multi_product") else observed(block.get("uvc_rs")),
        "contribution": observed(block.get("con_rs")),
        "monthly_sales": revenue,
        "monthly_variable_cost": vc,
        "monthly_fixed_cost": fc,
        "monthly_net_profit": net,
        "setup_cost": setup,
        "payback_months": divide(setup, net),
        "gross_margin_ratio": divide(gross, revenue),
        "net_margin_ratio": divide(net, revenue),
    }


def bootstrap(values):
    values = np.asarray(values, dtype=float)
    rng = np.random.default_rng(config.SEED)
    medians = np.median(rng.choice(values, (config.BOOTSTRAP_SAMPLES, len(values)), replace=True), axis=1)
    return [float(x) for x in np.percentile(medians, [2.5, 97.5], method="linear")]


def shrinkage(n, mean, pooled_mean):
    return (n * mean + config.SHRINKAGE_M * pooled_mean) / (n + config.SHRINKAGE_M)


def summary(values, pooled):
    a = np.asarray(values, dtype=float)
    result = {"n": len(a), "shrunk_value": shrinkage(len(a), float(a.mean()), float(np.mean(pooled))),
              "status": "ok" if len(a) >= config.MIN_PLANS else "insufficient_n"}
    if result["status"] != "ok":
        return result
    q1, median, q3 = np.percentile(a, [25, 50, 75], method="linear")
    iqr = q3 - q1
    ci_low, ci_high = bootstrap(a)
    mean = float(a.mean())
    result.update(min=float(a.min()), q1=float(q1), median=float(median), q3=float(q3), max=float(a.max()),
                  mean=mean, iqr=float(iqr), lower_fence=float(q1 - config.FENCE_MULTIPLIER * iqr),
                  upper_fence=float(q3 + config.FENCE_MULTIPLIER * iqr),
                  cv=float(np.std(a, ddof=0) / mean) if mean != 0 else None,
                  median_ci_low=ci_low, median_ci_high=ci_high)
    return result


def fences(values):
    q1, q3 = np.percentile(values, [25, 75], method="linear")
    iqr = float(q3 - q1)
    return float(q1 - 1.5 * iqr), float(q3 + 1.5 * iqr), iqr


def compute_all(directory=None, output_dir=None):
    directory, output_dir = directory or config.JSON_DIR, output_dir or config.OUTPUT_DIR
    groups, pools, main = defaultdict(list), defaultdict(list), defaultdict(list)
    plans = []
    excluded = 0
    for path in sorted(directory.glob("plan_*.json")):
        if not re.fullmatch(r"plan_\d+", path.stem):
            continue
        plan = json.loads(path.read_text(encoding="utf-8"))
        if plan.get("data_layer", "observed") != "observed":
            excluded += 1
            continue
        pid = path.stem
        plans.append(pid)
        sector = data(plan, "2.1").get("selected") or "unclassified"
        for metric, value in plan_values(plan).items():
            if value is not None:
                groups[("plan", sector, metric, sector)].append((pid, value))
                pools[("plan", metric)].append((pid, value))
                main[metric].append(value)
        for category, section, rows_key, value_key in (
            ("variable_cost", "4.1", "variable_costs", "cost_per_unit_rs"),
            ("fixed_cost", "4.1", "fixed_costs", "cost_rs"),
            ("asset", "2.8", "rows", "asset_value_rs"),
        ):
            per_item = defaultdict(list)
            for row in data(plan, section).get(rows_key, []):
                canonical = row.get("canonical_name")
                if not canonical or row.get("source") in {"imputed", "peer_fill", "filled"}:
                    continue
                value = observed(row.get(value_key))
                if category == "variable_cost":
                    calculated = divide(observed(row.get("cost_rs")), observed(row.get("units")))
                    value = calculated if calculated is not None else value
                if value is not None:
                    per_item[canonical].append(value)
            # One independent observation per plan/item, rather than counting repeated rows as plans.
            for canonical, values in per_item.items():
                value = float(np.mean(values))
                groups[(category, canonical, "item_value", "")].append((pid, value))
                pools[(category, "item_value")].append((pid, value))
    references = []
    flags = {pid: [] for pid in plans}
    tested, flagged = defaultdict(int), defaultdict(int)
    for (kind, key, metric, sector), entries in sorted(groups.items()):
        pooled_entries = pools[(kind, metric)]
        values = [v for _, v in entries]
        # The pooled category mean weights plans equally.
        by_plan = defaultdict(list)
        for pid, value in pooled_entries:
            by_plan[pid].append(value)
        pooled = [float(np.mean(v)) for v in by_plan.values()]
        stats = summary(values, pooled)
        references.append({"group_type": kind, "group_key": key, "metric": metric, "sector": sector, **stats})
        for pid, value in entries:
            local = [v for other, v in entries if other != pid]
            low_evidence = len(local) < config.MIN_PLANS
            reference = [float(np.mean(v)) for other, v in by_plan.items() if other != pid] if low_evidence else local
            if len(reference) < config.MIN_PLANS:
                continue
            low, high, iqr = fences(reference)
            report_metric = metric if kind == "plan" else kind
            tested[report_metric] += 1
            if value < low or value > high:
                flagged[report_metric] += 1
                distance = (low - value if value < low else value - high)
                flags[pid].append({"metric": report_metric, "direction": "low" if value < low else "high",
                                   "distance_iqr": distance / iqr if iqr > 0 else None,
                                   "zero_iqr": iqr == 0, "low_evidence": low_evidence})
    ns = [row["n"] for row in references]
    total_tested, total_flagged = sum(tested.values()), sum(flagged.values())
    report = {
        "plans": len(plans), "excluded_completed_plans": excluded,
        "groups": len(references), "ok": sum(row["status"] == "ok" for row in references),
        "insufficient_n": sum(row["status"] == "insufficient_n" for row in references),
        "n_distribution": {"min": min(ns, default=0), "median": float(np.median(ns)) if ns else 0, "max": max(ns, default=0)},
        "values_tested": total_tested, "flagged": total_flagged,
        "flag_rate": total_flagged / total_tested if total_tested else 0,
        "per_metric": {m: {"tested": tested[m], "flagged": flagged[m], "flag_rate": flagged[m] / tested[m] if tested[m] else 0} for m in sorted(set(tested) | set(flagged))},
        "plans_flagged": sum(bool(v) for v in flags.values()),
        "medians": {m: float(np.median(v)) for m, v in sorted(main.items())},
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    for name, payload in (("feasibility_ranges.json", references), ("plan_flags.json", flags), ("stats_report.json", report)):
        (output_dir / name).write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    return report
