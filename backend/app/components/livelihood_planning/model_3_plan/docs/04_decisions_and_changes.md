# 04 Decisions, changes and verification log

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-12-12 | Model 3 = retrieval + Gemini section writing + financial engine + checkers; no training | About 30 plans are too few to train on; numbers must be controlled |
| 2026-12-12 | Baseline for evaluation = retrieval only, no Gemini rewriting | Matches the proposal's baseline logic; Gemini takes the place of fine-tuning |
| 2026-12-12 | Plan ingestion is a manual command-line tool, never an API endpoint | One-time batch; scans hold personal data |
| 2026-12-12 | Mask locally before anything is sent; approve by hand | NDA and proposal privacy requirement |
| 2026-12-13 | template_schema.json is the single source of truth, in model_3_plan/template/ | Used by ingestion, writer and exporter |
| 2026-12-13 | All Model 3 work lives inside model_3_plan/ | Keeps Models 1 and 2 untouched |

## Differences from the proposal
| Proposal | Now | Why |
|---|---|---|
| LoRA fine-tuning on an open model | Gemini section writing with retrieval, no training | Too few plans; control over numbers |
| Open model on own server | Gemini API | Cost and effort for a student project; identifiers masked first |
State both openly in the report and the viva.

## Verification log
| Date | Check | Result |
|---|---|---|
| 2026-12-13 | model_1_recommend and model_2_swot git diff | No differences |
| 2026-12-13 | Component tests | 74 passed, 0 failed |
| 2026-12-13 | app.main import | Pass |
| 2026-12-13 | Gemini text, embedding (768) and vision calls | Pass |
