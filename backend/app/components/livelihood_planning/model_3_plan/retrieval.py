"""Exact dense search, local BM25 and reciprocal-rank-fused plan retrieval."""
import argparse
import hashlib
import json
import logging
import math
import re
import time
from collections import Counter, defaultdict
from functools import lru_cache

import numpy as np

from .plan_ingest import config
from .plan_ingest.canonicalise import unit_vector, MODEL, DIMENSIONS
from .privacy import check_chunk

STOP_WORDS = set("a an and are as at be by for from has have in is it of on or that the their this to was were will with name address".split())
LOGGER = logging.getLogger(__name__)


class RetrievalError(RuntimeError):
    """Catchable Model 3 retrieval failure without document or key disclosure."""


class QueryPrivacyError(RetrievalError):
    pass


def text_values(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        yield str(value)
    elif isinstance(value, list):
        for item in value:
            yield from text_values(item)
    elif isinstance(value, dict):
        # Never recursively collect arbitrary profile dictionary fields.
        for key in ("en", "product_or_service", "service", "product", "text"):
            if key in value:
                yield from text_values(value[key])


def build_query(profile):
    allowed = ("livelihood", "livelihood_name", "district", "products", "services",
               "products_or_services", "objectives", "strengths", "opportunities", "skills", "family_size")
    parts = []
    for key in allowed:
        parts.extend(text_values(profile.get(key)))
    swot = profile.get("swot", {})
    if isinstance(swot, dict):
        for key in ("strengths", "opportunities"):
            parts.extend(text_values(swot.get(key)))
    query = "\n".join(dict.fromkeys(s.strip() for s in parts if s.strip()))
    if not query:
        raise RetrievalError("query_empty")
    if check_chunk(query, {"rare": {}, "names": [], "addresses": [], "numbers": []}):
        raise QueryPrivacyError("query_privacy_scan_failed")
    return query


def tokenize(text):
    return [w for w in re.findall(r"\b\w+\b", text.casefold()) if w not in STOP_WORDS]


def bm25(query, documents, k1=1.5, b=.75):
    docs = [Counter(tokenize(text)) for text in documents]
    lengths = [sum(d.values()) for d in docs]
    average = sum(lengths) / len(docs) if docs else 0
    frequencies = Counter(word for d in docs for word in d)
    scores = []
    for document, length in zip(docs, lengths):
        score = 0.
        for word in set(tokenize(query)):
            count = document[word]
            if count:
                idf = math.log(1 + (len(docs) - frequencies[word] + .5) / (frequencies[word] + .5))
                score += idf * count * (k1 + 1) / (count + k1 * (1 - b + b * length / average))
        scores.append(score)
    return scores


def rrf(dense_rank=None, keyword_rank=None, k=60):
    return sum(1 / (k + rank) for rank in (dense_rank, keyword_rank) if rank is not None)


def embed_query(query):
    from google.genai import types
    from app.components.livelihood_planning.model_2_swot.gemini_client import create_gemini_client
    previous = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        client = create_gemini_client()
        response = client.models.embed_content(model=MODEL, contents=query,
            config=types.EmbedContentConfig(task_type="RETRIEVAL_QUERY", output_dimensionality=DIMENSIONS,
                http_options=types.HttpOptions(timeout=2000, retry_options=types.HttpRetryOptions(attempts=1))))
        return response.embeddings[0].values
    finally:
        logging.disable(previous)


class PlanRetriever:
    def __init__(self, client=None, index=None, embed=None, cache_path=None, sleep=time.sleep):
        self.client = client
        self.embed = embed or embed_query
        self.sleep = sleep
        self.cache_path = cache_path
        self.cache = {}
        self.api_calls = 0
        self.cache_hits = 0
        if cache_path is not None and cache_path.exists():
            stored = json.loads(cache_path.read_text(encoding="utf-8"))
            if stored.get("model") == MODEL and stored.get("dimensions") == DIMENSIONS:
                self.cache = stored.get("retrieval_query_vectors", {})
        self.reload(index)

    def reload(self, index=None):
        try:
            if index is None:
                if self.client is None:
                    from app.core.database import get_supabase
                    self.client = get_supabase()
                index, offset = [], 0
                while True:
                    page = self.client.table("plan_chunks").select(
                        "chunk_id,plan_id,section,text,district,sector,embedding"
                    ).order("chunk_id").range(offset, offset + 499).execute().data or []
                    index.extend(page)
                    if len(page) < 500:
                        break
                    offset += 500
            normalised = []
            for row in index:
                vector = row["embedding"]
                if isinstance(vector, str):
                    vector = json.loads(vector)
                normalised.append({**row, "embedding": unit_vector(vector)})
            self.rows = sorted(normalised, key=lambda r: r["chunk_id"])
        except Exception:
            raise RetrievalError("plan_chunks_unavailable_or_invalid") from None

    def _vector(self, query):
        digest = hashlib.sha256(query.encode("utf-8")).hexdigest()
        if digest in self.cache:
            try:
                cached = unit_vector(self.cache[digest])
            except (ValueError, TypeError):
                del self.cache[digest]
            else:
                self.cache_hits += 1
                return cached
        started = time.perf_counter()
        for attempt in range(5):
            self.api_calls += 1
            try:
                vector = unit_vector(self.embed(query))
                break
            except Exception as exc:
                code = getattr(exc, "code", getattr(exc, "status_code", 0))
                retryable = code == 429 or isinstance(code, int) and 500 <= code <= 599
                if not retryable or attempt == 4:
                    raise RetrievalError("query_embedding_unavailable") from None
                delay = .5 * 2 ** attempt
                if time.perf_counter() - started + delay + 2 > 9:
                    raise RetrievalError("query_embedding_budget_exhausted") from None
                self.sleep(delay)
        self.cache[digest] = vector
        if self.cache_path is not None:
            try:
                stored = json.loads(self.cache_path.read_text(encoding="utf-8")) if self.cache_path.exists() else {"model": MODEL, "dimensions": DIMENSIONS, "vectors": {}}
                stored["retrieval_query_vectors"] = self.cache
                self.cache_path.write_text(json.dumps(stored), encoding="utf-8")
            except (OSError, ValueError):
                LOGGER.warning("query_cache_write_failed")
        return vector

    def retrieve(self, profile, k_plans=5, sections=None, sector=None, exclude_plan_ids=None, mode="hybrid"):
        start = time.perf_counter()
        if mode not in {"dense", "keyword", "hybrid"}:
            raise RetrievalError("retrieval_mode_invalid")
        query = build_query(profile)
        excluded = set(exclude_plan_ids or [])
        rows = [r for r in self.rows if r["plan_id"] not in excluded
                and (sections is None or r["section"] in sections)
                and (sector is None or str(r.get("sector") or "").casefold() == sector.casefold())]
        degraded, embedding_seconds = False, 0.
        vector = None
        if rows and mode != "keyword":
            embedding_start = time.perf_counter()
            try:
                vector = self._vector(query)
            except RetrievalError:
                degraded = True
            embedding_seconds = time.perf_counter() - embedding_start
        search_start = time.perf_counter()
        dense_ranks, keyword_ranks = {}, {}
        if vector is not None:
            scores = np.asarray([r["embedding"] for r in rows]) @ np.asarray(vector)
            ranked = sorted(range(len(rows)), key=lambda i: (-float(scores[i]), rows[i]["chunk_id"]))
            dense_ranks = {i: rank for rank, i in enumerate(ranked, 1)}
        if mode != "dense" or degraded:
            scores = bm25(query, [r["text"] for r in rows])
            ranked = sorted((i for i, score in enumerate(scores) if score > 0), key=lambda i: (-scores[i], rows[i]["chunk_id"]))
            keyword_ranks = {i: rank for rank, i in enumerate(ranked, 1)}
        fused = [(i, rrf(dense_ranks.get(i), keyword_ranks.get(i))) for i in dense_ranks.keys() | keyword_ranks.keys()]
        fused.sort(key=lambda pair: (-pair[1], rows[pair[0]]["chunk_id"]))
        plans = {}
        for i, score in fused[:30]:
            row = rows[i]
            plan = plans.setdefault(row["plan_id"], {"plan_id": row["plan_id"], "score": 0., "chunks": [],
                                                    "district": row.get("district"), "sector": row.get("sector")})
            plan["score"] += score
            plan["chunks"].append({"chunk_id": row["chunk_id"], "section": row["section"],
                                  "dense_rank": dense_ranks.get(i), "keyword_rank": keyword_ranks.get(i), "fused_score": score})
        ranked_plans = sorted(plans.values(), key=lambda p: (-p["score"], p["plan_id"]))[:max(0, k_plans)]
        total = time.perf_counter() - start
        timing = {"embedding_seconds": embedding_seconds, "search_seconds": time.perf_counter() - search_start,
                  "total_seconds": total, "within_10_seconds": total <= 10}
        LOGGER.info("retrieval_timing %.6f %.6f %.6f %d", embedding_seconds, timing["search_seconds"], total, total <= 10)
        return {"plans": ranked_plans, "degraded": degraded, "timing": timing}


@lru_cache(maxsize=1)
def default_retriever():
    return PlanRetriever(cache_path=config.DATA_LOCAL_DIR / "embedding_cache.json")


def retrieve_chunks(query, k=5, *, retriever=None):
    """Keep the existing placeholder API chain offline until explicit integration."""
    if retriever is None:
        return []
    result = retriever.retrieve({"objectives": query}, k_plans=k)
    return [chunk for plan in result["plans"] for chunk in plan["chunks"]][:k]


def check_index_count(client=None, path=None):
    if client is None:
        from app.core.database import get_supabase
        client = get_supabase()
    path = path or config.DATA_LOCAL_DIR / "kb" / "chunks.json"
    expected = len(json.loads(path.read_text(encoding="utf-8")))
    response = client.table("plan_chunks").select("chunk_id", count="exact").limit(1).execute()
    return response.count == expected


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["demo"])
    parser.parse_args()
    try:
        retriever = default_retriever()
        demos = [
            {"livelihood": "Test farming", "district": "Badulla", "products": ["Test vegetables"], "objectives": "Improve household income"},
            {"livelihood": "Test services", "district": "Monaragala", "skills": ["Test tailoring"], "family_size": 4},
            {"livelihood": "Test trade", "district": "Badulla", "products": ["Test groceries"], "objectives": "Serve local customers"},
        ]
        for i, profile in enumerate(demos, 1):
            result = retriever.retrieve(profile)
            print("demo", i, "degraded", int(result["degraded"]))
            for plan in result["plans"]:
                print(plan["plan_id"], plan["score"])
            print("timing", i, *result["timing"].values())
        print("embedding_api_calls", retriever.api_calls, "cache_hits", retriever.cache_hits)
        return 0
    except RetrievalError:
        print("retrieval_failed", 1)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
