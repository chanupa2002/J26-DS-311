"""Small fake index and embedding tests only."""
import pytest
import json
from app.components.livelihood_planning.model_3_plan.retrieval import (
    PlanRetriever, RetrievalError, QueryPrivacyError, rrf, build_query, bm25, retrieve_chunks,
)
from app.components.livelihood_planning.model_3_plan.plan_eval.run_eval import metrics, aggregate, profile_from_plan, evaluate


def vector(index=0):
    result = [0.] * 768
    result[index] = 1.
    return result


def row(chunk, plan, text="rice", sector="test"):
    return {"chunk_id": chunk, "plan_id": plan, "section": "3.1", "text": text,
            "district": "Test", "sector": sector, "embedding": vector()}


def test_rrf_example_and_bm25():
    assert rrf(1, 3) == pytest.approx(1 / 61 + 1 / 63)
    scores = bm25("rice", ["cement tools", "rice", "rice and other text and supplies"])
    assert scores[1] > scores[2] > scores[0]


def test_leave_one_out_and_metadata():
    retriever = PlanRetriever(index=[row("c1", "plan_001"), row("c2", "plan_002")], embed=lambda _: vector())
    result = retriever.retrieve({"products": ["rice"]}, exclude_plan_ids={"plan_001"})
    assert [p["plan_id"] for p in result["plans"]] == ["plan_002"]
    assert set(result["plans"][0]["chunks"][0]) == {"chunk_id", "section", "dense_rank", "keyword_rank", "fused_score"}
    assert result["degraded"] is False


def test_query_whitelist_privacy_and_sector_exclusion():
    query = build_query({"products": ["rice"], "sector": "forbidden-sector", "name": "123456789V",
                         "swot": {"strengths": [{"text": "skills", "name": "private"}]}})
    assert query == "rice\nskills"
    assert "sector" not in profile_from_plan({"sections": {}})
    retriever = PlanRetriever(index=[row("c1", "plan_001")], embed=lambda _: pytest.fail("must not embed"))
    with pytest.raises(QueryPrivacyError):
        retriever.retrieve({"products": ["123456789V"]})


def test_embedding_failure_retries_then_degrades_to_keyword():
    class Busy(Exception):
        code = 429
    def fail(_): raise Busy()
    sleeps = []
    retriever = PlanRetriever(index=[row("c1", "plan_001"), row("c2", "plan_002", "cement")],
                              embed=fail, sleep=sleeps.append)
    result = retriever.retrieve({"products": ["rice"]}, mode="dense")
    assert result["degraded"]
    assert [p["plan_id"] for p in result["plans"]] == ["plan_001"]
    assert sleeps == [.5, 1, 2, 4]
    assert retriever.api_calls == 5


def test_transient_retry_and_persistent_cache(tmp_path):
    class Busy(Exception):
        code = 503
    calls = []
    def embed(_):
        calls.append(1)
        if len(calls) < 3: raise Busy()
        return vector()
    index = [row("c1", "plan_001")]
    path = tmp_path / "cache.json"
    retriever = PlanRetriever(index=index, embed=embed, sleep=lambda _: None, cache_path=path)
    assert not retriever.retrieve({"products": ["rice"]})["degraded"]
    again = PlanRetriever(index=index, embed=lambda _: pytest.fail("cached"), cache_path=path)
    assert not again.retrieve({"products": ["rice"]})["degraded"]
    assert again.api_calls == 0 and again.cache_hits == 1


def test_plan_sum_uses_only_top_30_chunks():
    retriever = PlanRetriever(index=[row(f"c{i:03d}", "plan_001") for i in range(31)] +
                              [row("z", "plan_002")], embed=lambda _: vector())
    plans = retriever.retrieve({"products": ["rice"]}, mode="dense")["plans"]
    assert len(plans) == 1 and len(plans[0]["chunks"]) == 30
    assert plans[0]["score"] == pytest.approx(sum(1 / (60 + i) for i in range(1, 31)))


def test_metrics_and_seeded_intervals():
    assert metrics(["p1", "p2", "p3"], {"p2"}) == {"hit1": 0, "hit3": 1, "hit5": 1, "mrr": .5}
    assert metrics(["p1"], {"p2"})["mrr"] == 0
    assert aggregate([0, 1, 1]) == aggregate([0, 1, 1])


def test_supabase_failure_is_catchable():
    class Offline:
        def table(self, _): raise OSError("fake")
    with pytest.raises(RetrievalError):
        PlanRetriever(client=Offline())


def test_filtering_and_keyword_never_embeds():
    retriever = PlanRetriever(index=[row("c1", "plan_001"), row("c2", "plan_002", sector="other")],
                              embed=lambda _: pytest.fail("no API"))
    result = retriever.retrieve({"products": ["rice"]}, mode="keyword", sections=["3.1"], sector="TEST")
    assert [p["plan_id"] for p in result["plans"]] == ["plan_001"]


def test_legacy_placeholder_chain_stays_offline_and_supports_explicit_retriever():
    assert retrieve_chunks("test plan") == []
    retriever = PlanRetriever(index=[row("c1", "plan_001")], embed=lambda _: vector())
    assert retrieve_chunks("rice", retriever=retriever)[0]["chunk_id"] == "c1"


def test_evaluation_skips_ineligible_plans_and_writes_no_query_text(tmp_path):
    clean, output = tmp_path / "json", tmp_path / "eval"
    clean.mkdir()
    for pid, sector in (("plan_001", "test"), ("plan_002", "test"), ("plan_003", "singleton"), ("plan_004", None)):
        sample = {"sections": {"2.1": {"data": {"selected": sector}},
                               "3.1": {"data": {"rows": [{"product_or_service": {"en": "rice"}}]}}}}
        (clean / (pid + ".json")).write_text(json.dumps(sample))
    index = [row(f"c{i}", f"plan_{i:03d}") for i in range(1, 5)]
    retriever = PlanRetriever(index=index, embed=lambda _: vector())
    report = evaluate(retriever, clean, output)
    assert report["queries_used"] == 2
    assert report["skipped"] == [
        {"plan_id": "plan_003", "reason": "only_plan_in_sector"},
        {"plan_id": "plan_004", "reason": "no_sector"},
    ]
    assert all(result["queries"] == 2 for result in report["methods"].values())
    assert "rice" not in (output / "retrieval_eval.json").read_text()
    assert retriever.api_calls == 1 and retriever.cache_hits == 3
