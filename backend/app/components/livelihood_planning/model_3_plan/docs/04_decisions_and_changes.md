# 04 Decisions, changes and verification log

## Decisions

- 2026-12-26: Implement M3.5 exact in-memory search for 396 chunks with BM25, RRF and leave-one-plan-out same-sector-proxy evaluation. Keep pgvector/GIN indexes for scale. S8 is retrieval in the methods document; S7 Monte Carlo remains planned. Query patterns are scanned before cached/retried embeddings; final service failures degrade to keyword-only retrieval.

- 2026-12-26: Read-only provenance audit reconstructed the pre-scrub canonical labels in memory using raw item occurrences and cached vectors, reproducing 47 unique matched names. All 47 matched business-name words; 1 also matched owner-name words; 0 matched address words. Full owner-name matches: 0. Distinct matched words: 33; matches in the installed sklearn English stop-word list: 0 (this is not a general English dictionary). No API calls, uploads or data changes; only this audit note was added.

- 2026-12-25: Names remained in other text after section-only masking. Move privacy rules to shared Model 3 code, scrub names/addresses and 2.7 person-name cells, preserve financial fields, reject remaining identifiers, and rescan all clean copies and Supabase read-back. Re-upload overwrites plan_documents by plan_id; SQL and KB upload are not run. Corpus frequencies use a stable pre-scrub section-masked baseline.

- 2026-12-25: The first M3.3 leak rule refused 58% of chunks because common words were treated as private. Replace it with same-plan private-word matching and clean-corpus frequency <=2, district/calendar/number-word and installed English-stop-word exclusions, while always refusing full owner names, full addresses and identifiers. Refused chunks stay local; the private review CSV stores matches. Reuse cached vectors and add seed-42 ten-plan sanity checks.

- 2026-12-25: Implement M3.3 with clean schema-selected section chunks, local raw-private-word checks before embeddings, RETRIEVAL_DOCUMENT vectors, task-specific hash caching and private counts-only reporting. Refused text is never saved or sent. SQL and optional upload are separate manual steps.

- 2026-12-25: Implement local S1–S6 feasibility computations from observed clean plans and used financial values. Seed 42, bootstrap 1000, m=10, linear quartiles, leave-one-plan-out IQR fences; S2 pooled low-evidence fallback overrides the prompt's thin-group no-flag rule. CV is descriptive across plans; SUSTAIN volatility requires separate market inputs. Feasibility SQL is written but not applied or uploaded.

- 2026-12-25: Upload only preflighted clean plans with plan_id upsert, observed layer, accepted check codes and read-back privacy verification. Keep acceptance notes local; report RLS/anon verification limits explicitly.

- 2026-12-25: Calibrate S9 thresholds separately by category from cached cosine distributions; apply a pairwise RapidFuzz/cosine guard and report fallback categories for review. Canonicalise requires cached embeddings and makes no API calls.

- 2026-12-25: Implement S9 canonicalisation on clean JSON only, with cached semantic embeddings, separate category clusters and a private review CSV.

- 2026-12-25: Mask raw JSON locally using private_fields, with district as the sole section 1.2 exception. Preserve derived values and validation status; refuse pattern matches before saving the clean copy.

- 2026-12-23: Derive the break-even block and used 4.2 total; keep typed values for comparison. Formula discrepancies are soft notes. Explicit plan/check acknowledgements in the private accepted-source-errors CSV move source failures to notes while preserving their numeric evidence.
| Date | Decision | Reason |
|---|---|---|
| 2026-12-12 | Model 3 = retrieval + Gemini section writing + financial engine + checkers; no training | About 30 plans are too few to train on; numbers must be controlled |
| 2026-12-12 | Baseline for evaluation = retrieval only, no Gemini rewriting | Matches the proposal's baseline logic; Gemini takes the place of fine-tuning |
| 2026-12-12 | Plan ingestion is a manual command-line tool, never an API endpoint | One-time batch; source documents contain private data |
| 2026-12-13 | template_schema.json is the single source of truth, in model_3_plan/template/ | Used by ingestion, writer and exporter |
| 2026-12-13 | All Model 3 work lives inside model_3_plan/ | Keeps Models 1 and 2 untouched |
| 2026-12-14 | DOCX-only plan ingestion | Automatic page labelling on handwritten Sinhala phone photos with a local reader was not reliable: 18 of 42 plans kept fewer than 4 pages after five fix rounds, and costs and funds sections were found in only 16 to 19 plans. The old scan code was deleted. |
| 2026-12-14 | Keep observed and completed data layers | `observed` contains real values and values derived from the form's own formulas and is used for evaluation, feasibility ranges, accuracy figures and sample counts. `completed` adds filled gaps only where a full-shape plan is needed. Each filled field records `derived`, `imputed` or `peer_fill`; peer fills also record source plan ID and similarity. At least 6 of 12 sections must be observed. Reports state the shares of observed, derived and filled fields. |
| 2026-12-14 | Plans typed into the official form layout by the project owner | Full conversion happens first; private fields are removed by name afterwards. |
| 2026-12-14 | Split validation into hard failures and soft notes | Only arithmetic failures set `review`; soft consistency notes use `pass_with_notes`, and second-year growth is numeric information only. |

## Differences from the proposal
| Proposal | Now | Why |
|---|---|---|
| LoRA fine-tuning on an open model | Gemini section writing with retrieval, no training | Too few plans; control over numbers |
| Open model on own server | Gemini API | Cost and effort for a student project; private identifiers are excluded before ingestion |
State both openly in the report and the viva.

## Verification log
| Date | Check | Result |
|---|---|---|
| 2026-12-13 | model_1_recommend and model_2_swot git diff | No differences |
| 2026-12-13 | Component tests | 74 passed, 0 failed |
| 2026-12-13 | app.main import | Pass |
| 2026-12-13 | Gemini text and embedding (768) calls | Pass |
