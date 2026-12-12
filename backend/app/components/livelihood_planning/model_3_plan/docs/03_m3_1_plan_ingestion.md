# 03 M3.1 Plan ingestion

Goal: turn each scanned Sinhala sample plan into one masked English JSON that follows template_schema.json. Gemini only reads and translates. Masking, mapping, item matching and checks are plain code and statistics.

## Folder layout (inside model_3_plan)
```
model_3_plan/
  template/template_schema.json     single source of truth for the form structure
  plan_ingest/                      code, requirements, tests
  sql/                              plan_documents table
  docs/                             this documentation
  data_local/                       private, git-ignored: scans_raw/, scans/, masked/, json/, truth/, overrides/, plans_index.csv
```

## Steps
| Stage | Command | What it does | Status |
|---|---|---|---|
| 0 | init, doctor | Setup and checks | Done (doctor still shows manual setup items) |
| 1 | register, mask, approve | IDs, local masking, preview approval | Not built |
| 2 | read | Gemini vision, two passes, English JSON | Not built |
| 3 | map, validate | Map to schema, arithmetic and outlier checks | Not built |
| 4 | canonicalise | Item names to standard categories | Not built |
| 5 | accuracy, save | Accuracy figure, save masked JSON to Supabase | Not built |

## Privacy
- Cover, title sheet, Part One, approvals pages are dropped. Fields 2.2, 2.3 and the 4.4 name/signature strip are blanked locally.
- Only masked pages go to Gemini, and only after the plan is approved by hand.
- Scans and JSON stay in data_local/ (git-ignored). Supabase gets masked JSON only.
- Original filenames appear only in plans_index.csv.

## Results to record here (after the stages run)
- Plans registered, plans masked, pages dropped.
- Extraction accuracy with Wilson interval.
- Hard issues found by validate, by type.
- Items matched to seeds, items clustered.
