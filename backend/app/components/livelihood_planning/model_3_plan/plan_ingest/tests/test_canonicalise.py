import json
import numpy as np
from app.components.livelihood_planning.model_3_plan.plan_ingest.canonicalise import canonicalise_all, normalise
from app.components.livelihood_planning.model_3_plan.plan_ingest.canonicalise import cluster_indices, choose_threshold


def test_threshold_picks_lowest_passing_and_fallback():
    rows = [
        {"threshold": .80, "clusters": 20, "single_member_clusters": 10, "largest_cluster": 20},
        {"threshold": .82, "clusters": 30, "single_member_clusters": 15, "largest_cluster": 15},
        {"threshold": .84, "clusters": 40, "single_member_clusters": 20, "largest_cluster": 10},
    ]
    assert choose_threshold(rows, 100) == (.82, False)
    assert choose_threshold(rows, 10) == (.84, True)


def test_unrelated_078_does_not_merge_and_guard_has_strict_boundary():
    names = ["rice", "cement"]
    for similarity, expected_clusters in ((.78, 2), (.91, 2), (.93, 1)):
        matrix = np.array([[1., similarity], [similarity, 1.]])
        assert len(cluster_indices(matrix, .90, names)) == expected_clusters
    matrix = np.array([[1., .91], [.91, 1.]])
    assert len(cluster_indices(matrix, .90, ["rice flour", "rice"])) == 1
    assert normalise("rice") == normalise("rice 5kg")


def test_guard_prevents_indirect_merge_of_disallowed_pair():
    matrix = np.array([[1., .99, .91], [.99, 1., .99], [.91, .99, 1.]])
    groups = cluster_indices(matrix, .90, ["rice", "cement", "steel"])
    assert not any(0 in group and 2 in group for group in groups)


def test_clustering_categories_normalisation_and_cache(tmp_path):
    directory = tmp_path / "json"
    directory.mkdir()
    plan = {"plan_id": "plan_001", "sections": {
        "4.1": {"data": {"variable_costs": [{"item": {"en": name}} for name in ("rice", "rice 5kg", "cement", "N/A", "-")], "fixed_costs": [{"item": {"en": "rice"}}]}},
        "3.1": {"data": {"rows": [{"product_or_service": {"en": "rice"}}]}},
        "2.8": {"data": {"rows": [{"resource_type": {"en": "cement"}}]}},
    }}
    path = directory / "plan_001.json"
    path.write_text(json.dumps(plan), encoding="utf-8")
    calls = []
    def fake(name):
        calls.append(name)
        return ([1., 0.] if name == "rice" else [0., 1.]) + [0.] * 766
    report, count = canonicalise_all(directory, tmp_path / "cache.json", tmp_path / "review.csv", fake)
    assert count == len(calls) == 2
    assert report["variable_cost"]["clusters"] == 2
    assert report["variable_cost"]["items"] == 3
    assert report["fixed_cost"]["clusters"] == report["product"]["clusters"] == 1
    saved = json.loads(path.read_text(encoding="utf-8"))
    rows = saved["sections"]["4.1"]["data"]["variable_costs"]
    assert rows[0]["canonical_name"] == rows[1]["canonical_name"] == "rice"
    assert rows[2]["canonical_name"] == "cement"
    assert rows[1]["item"] == {"en": "rice 5kg"}
    assert normalise("  Rice 5kg, 10 g; 2 L 3ml 4pcs 5nos 6units! ") == "rice"
    def forbidden(name):
        raise AssertionError("API must not be called")
    second, count = canonicalise_all(directory, tmp_path / "cache.json", tmp_path / "review.csv", forbidden)
    assert count == 0
    assert second == report
