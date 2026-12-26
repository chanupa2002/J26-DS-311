# M3.5 Retriever and sector-proxy evaluation

PlanRetriever loads every Supabase plan_chunks row with pagination once on
construction. reload() refreshes the snapshot on demand. Injecting an index or
client supports tests and a later SQL/vector implementation without changing
retrieve(profile, k_plans, sections, sector, exclude_plan_ids, mode).
Supabase failures raise RetrievalError; callers can catch it without blocking
Models 1 or 2. No API/router integration is added here.
The existing retrieve_chunks helper remains offline and returns [] by default,
because services.py still uses it in the placeholder plan chain. It can opt in
with an explicitly supplied retriever. The real PlanRetriever is used directly
by evaluation and demo; endpoint integration remains a later task.

Modes are dense, keyword and hybrid. Dense is exact cosine over L2-normalised
768-dimensional vectors. BM25 uses lowercase word tokens, the code-level small
English stop list, k1=1.5, b=0.75, log(1+(N-df+0.5)/(df+0.5)) IDF, and no
stemming. Recompute keyword corpus statistics after filters and exclusions.
Keyword ranks include positive matches only. RRF k=60 fuses chunk ranks;
single-mode scoring uses its one reciprocal rank. Each plan's score sums only
its contributing chunks within the top 30 chunk results. Ties use chunk_id then
plan_id ordering. The return envelope has plans, degraded and timing; returned
chunks contain IDs, section and rank/score metadata, never text.

Query fields are livelihood/livelihood_name, district, products, services,
products_or_services, objectives, strengths, opportunities, skills, family_size
and SWOT strengths/opportunities. Nested text uses only en/product/service/
product_or_service/text keys. Sector, name, NIC, phone, address, bank and arbitrary
dictionary fields are excluded. A generic shared privacy-pattern scan refuses
NIC, phone, account/Aswesuma-like digit groups, long digit runs and email before
any embedding call. This is an allowlist and pattern check, not name recognition.

Use the existing backend loader, authenticated Gemini factory and
gemini-embedding-001 with RETRIEVAL_QUERY, output_dimensionality=768, L2 normalisation.
Retry 429 and 5xx up to five total attempts, waiting 0.5, 1, 2 and 4 seconds.
SDK automatic retries are disabled; each HTTP request has a 2000 ms timeout.
Stop retrying when another delay plus a request would exceed a nine-second
embedding budget, leaving room for local search against the ten-second target.
Final embedding failure uses keyword-only results with degraded=true, including
when dense mode was requested. Timing reports embedding, search and total seconds
against the 10-second target; it is a measured target, not a hard timeout.
Query embeddings are cached in memory and the private existing embedding cache,
using a separate retrieval_query_vectors text-hash namespace. No query text is
persisted. Cached documents and query vectors use separate task namespaces.

From backend, with the existing venv:

```powershell
.\.venv\Scripts\python.exe -m app.components.livelihood_planning.model_3_plan.plan_eval.run_eval retrieval
.\.venv\Scripts\python.exe -m app.components.livelihood_planning.model_3_plan.retrieval demo
.\.venv\Scripts\python.exe -m app.components.livelihood_planning.model_3_plan.plan_ingest.run_ingest doctor
```

Evaluation queries use clean structured products, ticked objectives, district
and SWOT strengths/opportunities, without sector or livelihood labels. Each
query excludes every indexed chunk of its own plan. A same-sector plan is relevant;
this is a coarse proxy for relevance, not officer judgement or a held-out
generation evaluation. Different plans may also share wording. Random uses seed
42 over remaining indexed plan IDs. No same-sector retrieval filter is applied.
Plans lacking sector or another same-sector plan are skipped. Sector count keys
are numeric codes assigned by sorted sector labels; labels are never printed.

Report Hit@1/3/5 and MRR over the returned plan ranking, with 1000 query-bootstrap
samples, seed 42, percentile 95% intervals. MRR is bounded by the top-30-chunk
retrieval budget; a relevant plan outside the returned ranking contributes zero.
When scipy is installed, paired two-sided Wilcoxon tests compare reciprocal
ranks of hybrid with dense and keyword, zero_method=wilcox, method=auto;
all-zero differences return statistic 0 and p=1. Degraded query counts are
reported so fallback results cannot silently be described as dense retrieval.
Latency excludes initial index loading. Dense runs before hybrid and pays query
embedding cost; hybrid reuses that vector, so timings are not independent cold
service benchmarks. Demo profiles are fixed fake values.

data_local/eval/retrieval_eval.json contains only IDs, numeric sector codes,
metric values, timings and reason codes. Reports and caches remain git-ignored.
Doctor compares the live plan_chunks row count to local kb/chunks.json.
Exact in-memory search is appropriate for the current 396 chunks; existing
pgvector HNSW and GIN indexes are retained for scale. No schema changes or
document uploads occur during retrieval/evaluation.
