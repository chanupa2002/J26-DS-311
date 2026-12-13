# 03 M3.1 Plan ingestion

Goal: turn each manually typed English DOCX plan into structured JSON that
follows `template_schema.json`. The conversion is deterministic and uses no AI.

## Input method

- A fill-in DOCX template mirrors the sections and fields in
  `template/template_schema.json`.
- The project owner types each plan in English.
- The local conversion includes every field in the official form, including
  private sections. Private values never leave `data_local/`.
- Completed DOCX files are placed in `data_local/docx_raw/`.
- `data_local/` remains private and git-ignored.

## Folder layout

```text
model_3_plan/
  template/template_schema.json
  plan_ingest/
  sql/20261213_create_plan_documents.sql
  docs/
  data_local/
    docx_raw/
    json_raw/
    json/
    truth/
```

## Pipeline

| Stage | Operation | Purpose | Status |
|---|---|---|---|
| 0 | `init`, `doctor` | Create private folders and verify setup | Done, except any doctor items reported as FAIL |
| 1 | Prepare and fill DOCX template | Enter English plan fields without private identifiers | Planned |
| 2 | `docx-to-json` | Convert every DOCX field to private schema-shaped JSON without AI | Done |
| 3 | `validate` | Check form totals and formulas with local arithmetic | Done |
| 4 | `canonicalise` | Standardise item and livelihood names | Not built |
| 5 | `save` | Store validated plan JSON in `plan_documents` | Not built |

## Official form layout and JSON contract

The reader follows the fixed 17-table order while locating rows by their form
labels. It covers sections 1.1, 1.2, 2.1 to 2.9, 3.1, 3.2, 4.1 to 4.4 and 5.
Blank cells, `N/A`, hyphens and em dashes become null. Numeric commas and
percentages are parsed locally. Text is stored as `{ "en": "..." }`.

Each section has `status`, `data` and `extras`. Status is `value` when at least
one value is present, `blank_in_plan` when the section exists but all rows are
null or zero, and `not_in_plan` when its heading or table is missing.
Unrecognised rows are represented in `extras`. Assumptions following sections
3.1, 4.1 and 4.3 are retained.

The root object contains `schema_version`, `plan_id`, `sections` and
`structural_issues`. Structural issues contain only file order, section and
issue kind. Stable plan IDs and original file names are kept only in the private
`data_local/docx_index.csv`.

## Private and clean folders

- `data_local/json_raw/` is the private full conversion, including sections
  1.2, 2.2, 2.3, 4.4 and 5. It is git-ignored.
- `data_local/json/` is reserved for the later clean copy. Private fields will
  be removed by the paths in `template_schema.json` before anything is saved.

## Commands

Run from `backend/` with the existing virtual environment:

```powershell
.\.venv\Scripts\python.exe -m app.components.livelihood_planning.model_3_plan.plan_ingest.run_ingest docx-to-json
.\.venv\Scripts\python.exe -m app.components.livelihood_planning.model_3_plan.plan_ingest.run_ingest validate
.\.venv\Scripts\python.exe -m app.components.livelihood_planning.model_3_plan.plan_ingest.run_ingest report
```

The validator uses a tolerance of one rupee or 0.5%, whichever is larger. Hard
checks cover row arithmetic, list and summary totals, unit economics, sales,
resources, purchases, funds and profit/loss. A hard failure gives the plan
`review`; otherwise it is `pass` or `pass_with_notes`.

Soft notes never change a plan to `review`. They cover first-year
annualisation, monthly sales consistency, salary consistency and typed 1.1
ratios. Second-year sales growth is recorded as a number and is not a failure.
Each hard failure stores its field names and numeric expected and found values
in the private validation report.

The typed 1.1 definitions tested are monthly gross profit / monthly sales,
monthly net profit / monthly sales, first-year net profit / typed total assets,
and first-year net profit / (typed total assets - loan capital). A definition is
kept only when at least 8 of the 10 plans match within 0.5 percentage points.
The current matches are 5, 5, 0 and 1 respectively, so all four remain notes.

## Data layers

- `observed` contains real entered values and values derived from the form's own
  formulas. It is used for evaluation, feasibility ranges, accuracy figures and
  sample counts.
- `completed` contains the observed layer plus filled gaps. It is used only when
  a full-shape plan is required.
- Every filled field records whether its source is `derived`, `imputed` or
  `peer_fill`. A `peer_fill` also records the source plan ID and similarity.
- A plan must have at least 6 of the 12 template sections observed before it can
  join the completed set.

## Validation and reporting

Validation checks the official form formulas before saving. Reports print only
counts, plan IDs, section numbers and check or field names. Private DOCX and raw
JSON files remain under `data_local/`; only a later cleaned record may be saved.
