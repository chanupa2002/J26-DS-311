# 01 Scope and design

## What Model 3 does
Takes the livelihood chosen by Model 1 and writes a draft business plan in the official template. An officer reviews and can edit everything. Numbers come from code. Gemini writes wording only.

## Inputs
- From Model 1: chosen livelihood, family profile (members, skills, assets, grant, district).
- From Model 2: SWOT, viability score, district risk.
- Stored data: sample business plans (chunks and numbers in Supabase), market prices (SUSTAIN data), feasibility ranges (an editable table).

## Outputs
- All template sections in English DOCX files.
- Structured financial fields for the other components: set-up cost, monthly income, profit, payback.
- "Check this figure" flags on values outside range.
- Decision trail: which samples and numbers each section used.
- Review status: draft until an officer confirms.

## Technologies
- Gemini text is used for section wording only. Gemini embeddings and Supabase pgvector support retrieval. M3.1 DOCX conversion uses no AI.
- Python: financial engine, statistics (numpy, scipy), python-docx export. FastAPI endpoint called by services.py.
- No model training. This replaces the LoRA step in the proposal (see 04).

## How it differs from plain RAG
Template-constrained, number-grounded retrieval-augmented generation:
structured input, fixed template sections, hybrid retrieval, numbers computed by a financial engine, a grounding check that rejects numbers the engine did not produce, a range check that flags unusual figures, statistics for ranges, and an evaluation against a retrieval-only baseline.

## Sub-components

M3.5 now provides PlanRetriever with exact cached in-memory cosine search, BM25,
RRF and catchable failures. The separate plan_eval CLI runs leave-one-plan-out
retrieval evaluation using same sector as a coarse relevance proxy. See
06_m3_5_retriever.md for the interface, privacy limits, timing and settings.
| # | Part | Input to output |
|---|---|---|
| M3.1 | Plan ingestion | Manually typed English DOCX to structured JSON |
| M3.2 | Template schema | Official template to a field-level schema |
| M3.3 | Plan knowledge base | Plan JSON to chunks, embeddings, Supabase table |

M3.3 is implemented as the manual plan_kb CLI. Text chunks come only from clean
JSON. Raw JSON is read locally only to collect private words for leak checks.
Plan text is sent to the embedding API only after the leak check. Refused chunks
stay local and only their plan ID, section and reason codes are recorded.
The plan_chunks SQL is prepared for manual application; build never uploads.
| M3.4 | Feasibility reference | Plan figures to per-unit ranges per livelihood |
| M3.5 | Retriever | Section and livelihood to best sample chunks |
| M3.6 | Financial engine | Profile, ranges, prices to numbers table |
| M3.7 | Section writer | Chunks, numbers, SWOT to section text |
| M3.8 | Checkers | Grounding, range and totals checks, flags |
| M3.9 | Assembler and export | Sections to full plan, structured fields, docx/PDF |
| M3.10 | API and integration | Endpoint, chaining Models 1, 2, 3, failure handling |
| M3.11 | Evaluation | Leave-one-out test against the baseline |

## Proposal promises that must hold
- Output: a draft plan in the official template, grounded in the reviewed sample plans.
- A statistical feasibility check on the figures, with outliers flagged (FR9).
- Evaluation on held-out plans: ROUGE-L must exceed the baseline "retrieval only, no fine-tuning"; report the feasibility flag rate.
- Officer edit and override (FR10), review status (FR11), plan financials shared with other components (FR12), export in the official template (FR13).
- Under 10 seconds for the whole cycle (recommend, SWOT, plan). Model 3 failure must not block Models 1 and 2.
- Feasibility ranges as editable reference data. Private identifiers are excluded.

## Template structure (from the official form)
Part 2: 2.1 sector, 2.4 objectives, 2.5 products, 2.6 SWOT, 2.7 workers, 2.8 resources, 2.9 planned purchases.
Part 3: 3.1 sales plan, 3.2 marketing.
Part 4: 4.1 monthly costs and break-even, 4.2 source of funds, 4.3 profit and loss forecast.
Part 1.1 (summary ratios) is computed from Part 4. Personal-data sections are excluded.
The form contains its own formulas: UVC, CON, UOFBE. The financial engine uses them.
