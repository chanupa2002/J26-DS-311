# 02 Statistical methods and equations

Status values: planned, implemented, evaluated, not used. S8 has a sector-proxy retrieval evaluation; this does not evaluate plan generation.

| ID | Method | Used in | Status |
|---|---|---|---|
| S1 | Per-unit values | M3.4, M3.8 | implemented |
| S2 | Robust range check (IQR) | M3.4, M3.8, M3.1 validate | implemented |
| S3 | Bootstrap interval for the median | M3.4 | implemented |
| S4 | Shrinkage for thin livelihoods | M3.4 | implemented |
| S5 | CV computation (market volatility inputs pending) | M3.4 descriptive dispersion; M3.6 market inputs pending | implemented |
| S6 | Financial formulas (from the form) | M3.6, M3.1 validate | implemented |
| S7 | Monte Carlo profit interval (optional) | M3.6 | planned |
| S8 | Retrieval scoring | M3.5 | implemented; sector-proxy evaluation |
| S9 | Item-name matching (cosine, clustering) | M3.1 canonicalise | implemented |
| S10 | Extraction accuracy | M3.1 | not used (manual transcription) |
| S11 | Evaluation statistics | M3.11 | planned |
| S12 | Derive from form formulas, then impute, with observed and completed layers | M3.1 | planned |

## S1 Per-unit value
x = plan figure / number of units. Lets small and large plans be compared.

M3.4 computation: run from backend with the existing venv:
`python -m app.components.livelihood_planning.model_3_plan.plan_stats.run_stats compute`.
Inputs are observed clean plans only, including form-derived used values.
Completed plans and values marked imputed, filled or peer_fill are excluded.
Unit-variable-cost ranges omit multi-product plans. Contribution uses the stored
derived used value; plan-level margins remain included for multi-product plans.
Monthly profit and margins use 3.1 sales less 4.1 VC and FC, following S6.
Setup uses the validator's 4.2 used total. Payback is null for non-positive profit.
Output files are feasibility_ranges.json, plan_flags.json, stats_report.json
under private data_local/stats/. No upload occurs during compute.

Plan metrics group by sector (the available source grouping, rather than a
separate inferred livelihood). Item values group by category and canonical name.
Repeated item rows within a plan are averaged so n counts independent plans.
Pooled category means and fences also weight plans equally.
Quantiles use NumPy linear percentiles. Bootstrap B=1000, seed=42 reset for each
group, resampling plans with replacement; median CI uses percentile 2.5/97.5.
CV uses population sigma (ddof=0) divided by mean, null if mean is zero.
These plan CVs describe cross-plan dispersion, not SUSTAIN temporal volatility;
market-based S5 volatility remains uncomputed because only clean plans are read.
Shrinkage m=10; store raw mean alongside the shrunk estimate for n>=5.
For n<5, store n/status/shrunk estimate only. S2 takes precedence over the prompt's
no-flags rule: thin groups can receive pooled low-evidence flags when at least
five other plans are available. Every fence excludes all observations from the
tested plan. If fewer than five other plans remain even when pooled, skip testing.
Distance is measured beyond the violated fence in reference IQR units; zero-IQR
flags have null distance and zero_iqr=true. Flags contain metric codes only.

The SQL file sql/20261225_create_feasibility_ranges.sql is manual and unapplied.
`run_stats upload-ranges` probes the table and upserts computed references by
group_type/group_key/metric/sector. It is not called by compute. Officer edits use
source=edited plus edited_by/edited_at. A later explicit recompute/upload replaces
reference values; preserve officer edits externally before that manual operation.

## S2 Robust range check
IQR = Q3 - Q1. Flag x if x < Q1 - 1.5*IQR or x > Q3 + 1.5*IQR.
Example: set-up cost per bird, median 1,500, Q1 1,200, Q3 1,800, IQR 600. Allowed range 300 to 2,700. A value of 4,000 is flagged.
Within-livelihood fences are used only when a livelihood has at least 5 plans; otherwise pooled fences with a "low evidence" label.

## S3 Bootstrap interval
Resample the plans B = 1000 times, take the median each time. Interval = 2.5th to 97.5th percentile of those medians.

## S4 Shrinkage
theta_k = n_k/(n_k+m) * xbar_k + m/(n_k+m) * xbar_all, with m = 10 (same form as Model 2; to be checked against the Model 2 code).
n_k = number of plans for livelihood k. Pulls thin categories toward the overall average.

## S5 Price volatility
CV = sigma / mu, from the SUSTAIN market data per livelihood and district.

## S6 Financial formulas (official form)
- Revenue = price * volume
- Total cost TC = variable cost VC + fixed cost FC
- UVC = VC / sales volume (unit variable cost)
- CON = USP - UVC (contribution per unit; USP = unit selling price)
- UOFBE = FC / CON (units needed to break even)
- Gross profit = sales - VC; net profit = gross profit - FC
- Payback months = set-up cost / monthly net profit
Worked check from a sample plan: volume 500, USP 120, VC 17,500, FC 21,000. UVC = 35, CON = 85, UOFBE = 21,000/85 = 247.06, monthly net profit = 60,000 - 17,500 - 21,000 = 21,500.

## S7 Monte Carlo (optional)
S7 remains planned. The retriever task called RRF S7, but in this methods
document retrieval/RRF is S8; no Monte Carlo implementation is claimed.
For b = 1..B (B = 1000): draw P_b, V_b, Q_b from triangular distributions built from the observed min, median and max. Profit_b = P_b*Q_b - (F + V_b*Q_b). Interval = 5th to 95th percentile. P(loss) = (1/B) * sum 1[Profit_b < 0].

## S8 Retrieval
Implemented: exact cosine search over the 396 cached chunk rows, BM25 k1=1.5,
b=0.75, RRF k=60, plan scores summed over top 30 fused chunks. Held-out plan
chunks are removed before both dense and keyword ranking. Evaluation uses
Hit@1/3/5 and MRR; 1000 query-bootstrap samples, seed 42, linear-percentile
95% intervals; paired two-sided Wilcoxon reciprocal-rank comparisons when scipy
is installed. Random baseline seed=42. Same-sector relevance is a coarse proxy,
not an expert relevance label. See 06_m3_5_retriever.md for timing/fallback limits.
cos(q, d) = (q . d) / (|q| |d|). Hybrid score by reciprocal rank fusion: RRF(d) = sum over rankings of 1 / (60 + rank). Quality: Hit@k and MRR = (1/N) * sum 1/rank_i.

## S9 Item-name matching (M3.1)

Thresholds are calibrated per category from cached embeddings rather than fixed
at 0.75. Gemini similarities for short names are compressed high. The sweep is
0.80 to 0.96 in steps of 0.02. Choose the lowest value with largest cluster at
most 15% of unique names and singletons at most 70% of clusters. If none passes,
choose the smallest largest cluster (lowest threshold on ties) and mark needs review.
Per-category settings and the sweep live in plan_ingest/config.py; None means
automatic calibration. Calibration uses unguarded average-linkage clusters.
Final merges require every cross-cluster pair to meet the cosine threshold and
either token_set_ratio >= 60 or cosine >= threshold + 0.03. Among eligible pairs,
merge clusters with the highest average cosine. This prevents indirect bypass
of the pair guard. guard_blocked counts eligible cosine pairs rejected by text;
guard_prevented_cluster_merges reports the increase in final cluster count.
The report includes all percentiles, sweep results, thresholds and review flags.
Embed English item names and cluster separately within their source categories.
Use the calibrated thresholds and pair guard above, then review the private CSV.
No seed-name assignment is performed.

## S10 Extraction accuracy (M3.1)
Not used because plan values are manually transcribed into the structured DOCX.

## S11 Evaluation (M3.11)
Leave-one-out: hold out each plan, build from the others. Compare retrieval-only baseline against retrieval + Gemini + engine.
Measures: ROUGE-L F = (1+b^2) R P / (R + b^2 P), R = LCS/|reference|, P = LCS/|candidate|; wrong-number rate; totals-add-up rate; flag rate (Wilson interval); seconds per plan; officer rating.
Test: Wilcoxon signed-rank on paired per-plan scores.

## S12 Observed and completed layers (M3.1)
First derive values supported by the official form formulas. Then fill remaining
gaps only for workflows that require the full template shape. The observed layer
contains entered and formula-derived values and is the only layer used for
evaluation, feasibility ranges, accuracy figures and sample counts. The
completed layer adds imputed and peer-filled values. Each filled value records
its source; peer-filled values also record the source plan ID and similarity. A
plan requires at least 6 of 12 observed template sections to enter the completed
set.

## Limits
About 30 plans over 9 livelihoods is thin; intervals will be wide. Ranges are plausibility checks, not proof that a figure is correct.
