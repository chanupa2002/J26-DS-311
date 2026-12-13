# 03 M3.1 Plan ingestion

Goal: turn each manually typed English DOCX plan into structured JSON that
follows `template_schema.json`. The conversion is deterministic and uses no AI.

## Input method

- A fill-in DOCX template mirrors the sections and fields in
  `template/template_schema.json`.
- The project owner types each plan in English.
- Names, NIC numbers, addresses, phone numbers, bank details, signatures and
  other private identifiers are left out.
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
    json/
    truth/
```

## Pipeline

| Stage | Operation | Purpose | Status |
|---|---|---|---|
| 0 | `init`, `doctor` | Create private folders and verify setup | Done, except any doctor items reported as FAIL |
| 1 | Prepare and fill DOCX template | Enter English plan fields without private identifiers | Planned |
| 2 | `docx_to_json` | Convert DOCX fields to schema-shaped JSON without AI | Not built |
| 3 | `validate` | Check required fields, types, totals and form formulas | Not built |
| 4 | `canonicalise` | Standardise item and livelihood names | Not built |
| 5 | `save` | Store validated plan JSON in `plan_documents` | Not built |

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

Validation will check schema types, required sections and the official form
formulas before saving. Reports will state the shares of observed, derived and
filled fields. Private DOCX and JSON files remain under `data_local/`; Supabase
receives only the validated structured record without private identifiers.
