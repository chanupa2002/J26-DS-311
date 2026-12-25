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

Masking originally removed whole private sections but left owner names in
worker name cells and other sections' text. It now calls the shared
model_3_plan/privacy.py rules after section removal and replaces full owner
names, two consecutive name words and rare private name words with [NAME].
Full addresses and rare address words become [ADDRESS]. Section 2.7's who cells
are person-name cells and become [NAME]; adjacent activity/role and wage columns
are preserved. Money, quantity and ratio fields are never rewritten.
NIC/phone/account/Aswesuma/email matches refuse the plan, even if a name-cell
redaction would hide them. The shared rules rescan each result before saving.
mask_report.json records redaction counts by template field path and rule.
Doctor includes clean_json_leak_scan; upload uses the same scan before writing
and after reading rows back. The clean plan_documents rows are overwritten by
plan_id after this scrub; no new SQL or KB upload is needed.

Run `run_ingest upload` after masking and canonicalisation. It checks every clean
JSON file before any write, then upserts plan_NNN files by plan_id into
plan_documents. District is the explicit masking exception; private paths and
PII patterns block the entire batch. Validation status and derived values stay
in the clean document. Accepted-error check codes come from the private
accepted_source_errors.csv; its free-text notes are never uploaded.
Rows store district, sector, status, data_layer=observed, accepted check codes,
and the document in data. The command reads back all rows using pagination
and checks private fields, row count and duplicate IDs. Doctor checks remote
row count against clean plan file count. RLS is reported as not_confirmed when
the REST connection cannot inspect pg_catalog; anon reads are checked only
when SUPABASE_ANON_KEY is configured. No schema changes are applied by upload.

After masking, run `run_ingest canonicalise`. It reads only clean plan JSON.
Variable costs, fixed costs, products and assets cluster separately using
768-dimensional gemini-embedding-001 semantic-similarity embeddings, L2
normalisation, cosine distance and average-linkage agglomeration at similarity
the category threshold calibrated by the sweep in S9. The final pair guard also
requires token_set_ratio >= 60 unless cosine exceeds that threshold by 0.03.
Names are lowercased and stripped of numbers, units and punctuation.
The most frequent normalised member names each cluster; ties prefer shortest,
then alphabetical order. Original text stays intact beside canonical_name.
Embeddings are cached across categories and reruns in the private
data_local/embedding_cache.json. The private item_clusters_review.csv contains
original members and cosine ranges for local review; canonical_report.json
contains category counts only. Cluster sizes count unique normalised members.
Clusters with minimum pairwise similarity below 0.80 are flagged for review.

Run `run_ingest mask` after validation to rebuild `data_local/json/`.
The command removes the schema's private paths, retaining only district in
section 1.2 (an explicit exception to the private-field list). It removes
source-file metadata, preserves derived values, and joins validation status
from the private validation report. All other sections remain intact.
Existing clean files are deleted before rebuilding; raw files remain unchanged.
Text is scanned locally for NIC, phone, long-number and email patterns.
Money values are checked for 12-digit NIC-like numbers. Refused plans are
not saved; mask_report.json contains counts and pattern codes only.
Doctor checks all clean JSON files for remaining private paths, allowing district.

Run from `backend/` with the existing virtual environment:

```powershell
.\.venv\Scripts\python.exe -m app.components.livelihood_planning.model_3_plan.plan_ingest.run_ingest docx-to-json
.\.venv\Scripts\python.exe -m app.components.livelihood_planning.model_3_plan.plan_ingest.run_ingest validate
.\.venv\Scripts\python.exe -m app.components.livelihood_planning.model_3_plan.plan_ingest.run_ingest report
```

The validator uses a tolerance of one rupee or 0.5%, whichever is larger. Hard
checks cover row arithmetic, list totals, sales,
resources, purchases, funds and profit/loss. A hard failure gives the plan
`review`; otherwise it is `pass` or `pass_with_notes`.

Soft notes never change a plan to `review`. They cover first-year
annualisation, monthly sales consistency, salary consistency and typed 1.1
ratios. Second-year sales growth is recorded as a number and is not a failure.
Each hard failure stores its field names and numeric expected and found values
in the private validation report.

The break-even block is derived: UVC = VC / total sales volume from 3.1;
CON = typed USP - derived UVC; UOFBE = FC / derived CON; TC = VC + FC.
Non-positive contribution gives null UOFBE and a soft note. Missing inputs
also give null derived values and a note. No typed formula is used in place
of a derived result.

Section 4.1 stores each formula in `formula_values` with `typed`, `derived`,
`used` (always derived), `approximate`, and a nullable `convention` code.
Original numeric fields retain the typed values. More than one non-zero-volume
product sets `multi_product` and marks all four derived results approximate.
Section 4.2 stores `total_values` with typed, derived, and used totals; the
derived total requires all five source amounts.

Typed formula differences are soft `typed_formula_mismatch` notes. Codes
`uvc_vc_over_usp` and `uofbe_tc_over_con` identify known incorrect formulas
only; they never select a used value. Other notes include `sector_missing`,
`multi_product`, `variable_cost_ge_revenue`, and `year2_lt_year1`.
The cost/revenue note compares monthly VC from 4.1 with total monthly revenue
from 3.1, so a conflicting forecast cannot hide the warning.

The private, git-ignored `data_local/accepted_source_errors.csv` has columns
`plan_id,check,note`. To acknowledge a source error, run:

```powershell
.\.venv\Scripts\python.exe -m app.components.livelihood_planning.model_3_plan.plan_ingest.run_ingest accept --plan plan_036 --check funds_4_2 --note "Reviewed source error"
```

Then rerun validate and report. Each listed plan/check pair moves its hard
failures to `accepted_source_error` notes, retaining expected/found numbers and
the source check. Free-text acceptance notes remain only in the private CSV.
Unaccepted hard failures still give review. Otherwise notes give pass_with_notes,
and no notes gives pass. Reports include accepted counts per original check.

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
