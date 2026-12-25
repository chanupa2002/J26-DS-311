# M3.3 Plan knowledge base

Masking previously removed whole private sections only; names remained in other
sections' text and 2.7 worker name cells. The new masking scrub replaces private
name/address matches before canonicalisation or embedding. Shared logic now lives
in model_3_plan/privacy.py; plan_kb/privacy.py only provides compatibility imports.
Masking, KB checks, doctor and plan_documents read-back use these same rules.
Raw JSON is read locally for private references and for the section-masked,
pre-scrub corpus frequency baseline. Freezing that baseline prevents redaction
from turning previously common words into newly rare words in later phases.
NAME/ADDRESS markers are exempt from matching. Cached prior item/chunk vectors
remain local; rechecking a cache key never permits a currently refused chunk.
The remediation chain overwrites clean plan_documents rows and rebuilds local
stats/KB; it does not apply SQL or upload plan_chunks.

Run from backend with the existing venv:

```powershell
.\.venv\Scripts\python.exe -m app.components.livelihood_planning.model_3_plan.plan_kb.run_kb build
.\.venv\Scripts\python.exe -m app.components.livelihood_planning.model_3_plan.plan_kb.run_kb report
```

Only clean data_local/json/plan_NNN.json supplies chunk text and metadata.
The schema selects objectives, products/descriptions, SWOT, worker activity,
sales market text, marketing and assumptions (including 4.1 and 4.3 assumptions
only). Private sections, resource/purchase numeric tables and cost rows are
excluded. One plan_summary combines sector, district, canonical products,
the three largest canonical costs from each cost category, and selected objectives.
Long sections and summaries split at sentence/newline/bullet boundaries where
possible, max 800 characters with exact 100-character overlap. Long uninterrupted
text uses a hard character split. Empty/N/A/dash-only values are skipped.

Raw JSON is read locally only to collect strings at private_fields paths.
The first rule refused 58% of chunks because common words were treated as private.
The revised rule counts distinct CLEAN plans containing each word (all clean
document string values), without counting private-field occurrences as corpus
evidence. A word of four or more characters refuses only when it occurs in that
plan's private fields and chunk, occurs in at most two clean plans, and is not
a district word, English stop word, month/day name or number word.
District words come from clean district fields; English words use the installed
sklearn ENGLISH_STOP_WORDS list. Reason codes are name_word_rare/address_word_rare.

Independent always-refuse checks cover the complete owner's name (a consecutive
window containing all name words in any order, at least two words; honorifics
excluded), a complete address line, NIC/phone/long-number patterns, grouped
Aswesuma/account-like numbers, complete known private numeric identifiers and
email. These full-string/number rules bypass frequency and stop-word exceptions.
Refused chunks stay local. The private, ignored data_local/kb/refused_review.csv
records plan_id, section, matched_word and rule; its contents are never printed.
It is written before any embedding call. Cached chunks are rechecked using the
current rules, and only newly allowed uncached text is embedded.
All chunks are checked before any embedding. Plan text is sent to the embedding
API only after the leak check; refused chunks stay local as metadata only.
The complete private-word list and refused chunk text are never written to disk
or sent to an API; only the matched strings are saved in refused_review.csv.
Counts and refusal reason codes alone are printed.

The existing Gemini client and backend environment loader supply authentication.
Embedding model is gemini-embedding-001, 768 dimensions, RETRIEVAL_DOCUMENT,
L2-normalised like Model 2. Calls batch at most 20 texts. The existing private
embedding_cache.json keeps item vectors untouched; kb_retrieval_document_vectors
stores full SHA256 text-hash keys in a separate task namespace. Refusals are
rechecked before using cached vectors. Completed batches persist immediately.
Build writes only allowed chunks with vectors to data_local/kb/chunks.json and
counts/refusals/sanity scores to kb_report.json. All data_local files are ignored.

Sanity checks choose three plan IDs with seed 42 and a second sample of ten
plans (or all if fewer) whose summaries were embedded, also seed 42.
Reports include individual scores and own-closer shares for both samples.
Unavailable cases count as no in the reported share. For split summaries their mean
vector is normalised; compare its mean cosine to own section chunks and mean
cosine to other plans' section chunks. Missing evidence gives an unavailable
result. This is a sanity check, not a retrieval evaluation.

sql/20261225_create_plan_chunks.sql prepares pgvector, HNSW cosine, English FTS,
GIN and plan_id indexes, and RLS without an anonymous policy. It is not applied
by build. After manually applying it, run run_kb upload to upsert chunk_id.
Repeating an unchanged build/upload creates no duplicates. Changed text produces
a new ID; upload does not delete historical chunks. Full chunk text and vectors
remain private and should be reviewed locally before this separate upload step.
