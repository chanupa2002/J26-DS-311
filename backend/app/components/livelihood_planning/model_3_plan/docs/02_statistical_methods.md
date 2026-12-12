# 02 Statistical methods and equations

Status values: planned, implemented, evaluated. Nothing here has been evaluated yet.

| ID | Method | Used in | Status |
|---|---|---|---|
| S1 | Per-unit values | M3.4, M3.8 | planned |
| S2 | Robust range check (IQR) | M3.4, M3.8, M3.1 validate | planned |
| S3 | Bootstrap interval for the median | M3.4 | planned |
| S4 | Shrinkage for thin livelihoods | M3.4 | planned |
| S5 | Price volatility | M3.6 | planned |
| S6 | Financial formulas (from the form) | M3.6, M3.1 validate | planned |
| S7 | Monte Carlo profit interval (optional) | M3.6 | planned |
| S8 | Retrieval scoring | M3.5 | planned |
| S9 | Item-name matching (cosine, clustering) | M3.1 canonicalise | planned |
| S10 | Extraction accuracy | M3.1 accuracy | planned |
| S11 | Evaluation statistics | M3.11 | planned |

## S1 Per-unit value
x = plan figure / number of units. Lets small and large plans be compared.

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
For b = 1..B (B = 1000): draw P_b, V_b, Q_b from triangular distributions built from the observed min, median and max. Profit_b = P_b*Q_b - (F + V_b*Q_b). Interval = 5th to 95th percentile. P(loss) = (1/B) * sum 1[Profit_b < 0].

## S8 Retrieval
cos(q, d) = (q . d) / (|q| |d|). Hybrid score by reciprocal rank fusion: RRF(d) = sum over rankings of 1 / (60 + rank). Quality: Hit@k and MRR = (1/N) * sum 1/rank_i.

## S9 Item-name matching (M3.1)
Embed English item names. Assign to the nearest seed category if cosine similarity >= threshold (start 0.75). Cluster the rest (agglomerative clustering, distance threshold) and review by hand. Report how many items matched a seed.

## S10 Extraction accuracy (M3.1)
Hand-key numbers and tick boxes for about 5 plans. Accuracy = exact matches / fields. Wilson 95% interval:
(p + z^2/(2n) +/- z*sqrt(p(1-p)/n + z^2/(4n^2))) / (1 + z^2/n), z = 1.96.

## S11 Evaluation (M3.11)
Leave-one-out: hold out each plan, build from the others. Compare retrieval-only baseline against retrieval + Gemini + engine.
Measures: ROUGE-L F = (1+b^2) R P / (R + b^2 P), R = LCS/|reference|, P = LCS/|candidate|; wrong-number rate; totals-add-up rate; flag rate (Wilson interval); seconds per plan; officer rating.
Test: Wilcoxon signed-rank on paired per-plan scores.

## Limits
About 30 plans over 9 livelihoods is thin; intervals will be wide. Ranges are plausibility checks, not proof that a figure is correct.
