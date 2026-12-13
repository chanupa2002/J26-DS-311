# Model 3 documentation (Business Plan generation)

This folder is the living record of Model 3 of the "Livelihood Recommendation and Family Development Planning" component (J26-DS-311). Update it after every stage.

## Files
| File | What it holds |
|---|---|
| 01_scope_and_design.md | What Model 3 is, inputs, outputs, sub-components, technologies, proposal promises |
| 02_statistical_methods.md | Every equation and statistical method, with a worked example and a status |
| 03_m3_1_plan_ingestion.md | M3.1: turning the sample plans into template JSON (steps, folders, privacy, status) |
| 04_decisions_and_changes.md | Design decisions, differences from the proposal and why, verification log |
| results/ | Result tables and figures (extraction accuracy, evaluation) as they are produced |

## Status
| Part | Status |
|---|---|
| M3.1 Plan ingestion | DOCX-only Stage 0 ready; DOCX conversion, validation, canonicalisation and saving not built |
| M3.2 Template schema | Done: model_3_plan/template/template_schema.json |
| M3.3 Plan knowledge base | Not started |
| M3.4 Feasibility reference | Not started |
| M3.5 Retriever | Not started |
| M3.6 Financial engine | Not started |
| M3.7 Section writer | Not started |
| M3.8 Checkers | Not started |
| M3.9 Assembler and export | Not started |
| M3.10 API and integration | Not started |
| M3.11 Evaluation | Not started |

## Rules for this folder
- Keep it free of private data: no names, NIC numbers, addresses, bank details, source documents or raw plan text.
- Every number in a result file must come from a script output, with the script name.
