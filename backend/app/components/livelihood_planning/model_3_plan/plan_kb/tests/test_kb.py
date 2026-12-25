"""Fake texts and embeddings only; never contacts an API."""
import json
from types import SimpleNamespace

from app.components.livelihood_planning.model_3_plan.plan_kb.build import build_all, split_text
from app.components.livelihood_planning.model_3_plan.plan_kb.run_kb import upload


def fixture(tmp_path, count=1, text="Example objectives.", private="Zorvenda"):
    clean, raw, out = (tmp_path / name for name in ("json", "raw", "kb"))
    clean.mkdir()
    raw.mkdir()
    schema = tmp_path / "schema.json"
    schema.write_text(json.dumps({
        "excluded_pii": ["1.2"],
        "private_fields": ["sections.1.2.data.entrepreneur_full_name"],
        "sections": {"3.2": {"type": "texts", "fields": ["pricing"]}},
    }), encoding="utf-8")
    for i in range(count):
        pid = f"plan_{i + 1:03d}"
        plan = {"plan_id": pid, "sections": {
            "1.2": {"data": {"district": {"en": "Test District"}}},
            "2.1": {"data": {"selected": "services"}},
            "3.2": {"data": {"pricing": {"en": text}}},
        }}
        (clean / (pid + ".json")).write_text(json.dumps(plan), encoding="utf-8")
        plan["sections"]["1.2"]["data"]["entrepreneur_full_name"] = {"en": private}
        (raw / (pid + ".json")).write_text(json.dumps(plan), encoding="utf-8")
    return clean, raw, out, tmp_path / "cache.json", schema


def test_split_boundaries_overlap_and_empty():
    text = ("Example sentence with words.\n" * 120)
    chunks = split_text(text)
    assert all(len(c) <= 800 for c in chunks)
    for left, right in zip(chunks, chunks[1:]):
        assert left[-100:] == right[:100]
    assert split_text("") == []


def test_refusal_and_cache(tmp_path):
    args = fixture(tmp_path, text="Zorvenda and 123456789V.")
    calls = []
    def fake(text):
        assert "Zorvenda" not in text
        assert "123456789V" not in text
        calls.append(text)
        return [1.] + [0.] * 767
    report = build_all(*args, embed=fake)
    assert report["chunks_refused"] == 1
    assert set(report["refused"][0]["reasons"]) == {"name_word_rare", "number_pattern"}
    saved = (args[2] / "chunks.json").read_text(encoding="utf-8")
    assert "Zorvenda" not in saved and "123456789V" not in saved
    def forbidden(text):
        raise AssertionError()
    assert build_all(*args, embed=forbidden)["embedding_api_calls"] == 0


def test_common_private_word_ten_plans_is_ignored(tmp_path):
    args = fixture(tmp_path, count=10, text="Zorvenda")
    report = build_all(*args, embed=lambda _: [1.] + [0.] * 767)
    assert report["chunks_refused"] == 0
    assert report["chunks_embedded"] == 20


def test_na_text_is_skipped(tmp_path):
    args = fixture(tmp_path, text="N/A")
    report = build_all(*args, embed=lambda _: [1.] + [0.] * 767)
    assert "3.2" not in report["chunks_per_section"]
    assert report["chunks_embedded"] == 1


def test_private_words_are_matched_to_their_own_plan_only(tmp_path):
    args = fixture(tmp_path, count=2, text="Zorvenda")
    raw_path = args[1] / "plan_002.json"
    sample = json.loads(raw_path.read_text(encoding="utf-8"))
    sample["sections"]["1.2"]["data"]["entrepreneur_full_name"] = {"en": "Quorbella"}
    raw_path.write_text(json.dumps(sample), encoding="utf-8")
    report = build_all(*args, embed=lambda _: [1.] + [0.] * 767)
    assert {r["plan_id"] for r in report["refused"]} == {"plan_001"}


def test_long_unbroken_text_has_maximum_size_and_exact_overlap():
    chunks = split_text("x" * 1800)
    assert len(chunks) == 3
    assert [len(c) for c in chunks] == [800, 800, 400]
    assert all(a[-100:] == b[:100] for a, b in zip(chunks, chunks[1:]))


def test_full_name_refuses_even_common_words_and_reversed_order(tmp_path):
    args = fixture(tmp_path, text="Orvella Zorvenda", private="Zorvenda Orvella")
    report = build_all(*args, embed=lambda _: [1.] + [0.] * 767)
    assert "full_name" in report["refused"][0]["reasons"]
    assert "zorvenda" in (args[2] / "refused_review.csv").read_text(encoding="utf-8")


def test_district_english_month_day_and_number_words_do_not_refuse(tmp_path):
    args = fixture(tmp_path, text="District therefore January Monday seven", private="District therefore January Monday seven")
    # Full-name rule is independent: test each as a single private word.
    for private in ("District", "therefore", "January", "Monday", "seven"):
        raw_path = args[1] / "plan_001.json"
        raw = json.loads(raw_path.read_text(encoding="utf-8"))
        raw["sections"]["1.2"]["data"]["entrepreneur_full_name"] = {"en": private}
        raw_path.write_text(json.dumps(raw), encoding="utf-8")
        report = build_all(*args, embed=lambda _: [1.] + [0.] * 767)
        assert report["chunks_refused"] == 0


def test_three_plan_clean_frequency_is_common(tmp_path):
    args = fixture(tmp_path, count=3, text="Zorvenda")
    report = build_all(*args, embed=lambda _: [1.] + [0.] * 767)
    assert report["chunks_refused"] == 0


def test_full_address_and_email_refuse(tmp_path):
    args = fixture(tmp_path, text="Redwood Lane test@example.org", private="Harvenda")
    schema = json.loads(args[4].read_text())
    schema["private_fields"].append("sections.1.2.data.permanent_address")
    args[4].write_text(json.dumps(schema))
    raw_path = args[1] / "plan_001.json"
    raw = json.loads(raw_path.read_text(encoding="utf-8"))
    raw["sections"]["1.2"]["data"]["permanent_address"] = {"en": "Redwood Lane"}
    raw_path.write_text(json.dumps(raw), encoding="utf-8")
    report = build_all(*args, embed=lambda _: [1.] + [0.] * 767)
    assert {"full_address", "email"} <= set(report["refused"][0]["reasons"])


def test_upsert_twice_has_no_duplicates(tmp_path):
    args = fixture(tmp_path)
    build_all(*args, embed=lambda _: [1.] + [0.] * 767)
    class Fake:
        def __init__(self): self.rows = {}
        def table(self, name): return self
        def select(self, fields): return self
        def limit(self, n): return self
        def execute(self): return SimpleNamespace(data=[])
        def upsert(self, rows, on_conflict):
            assert on_conflict == "chunk_id"
            self.rows.update({r["chunk_id"]: r for r in rows})
            return self
    client = Fake()
    assert upload(client, args[2]) == upload(client, args[2]) == 0
    assert len(client.rows) == 2
