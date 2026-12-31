"""Independent data provenance and retrieval regression tests, no paid API calls."""
import json
import sqlite3

import numpy as np
import pytest

from finontoli import corpus, planner, retrieval


def _indexed_cards():
    db, vec, manifest = retrieval.filenames()
    if not all(p.is_file() for p in (db, vec, manifest)):
        pytest.skip("Private materialized source index not installed")
    with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as conn:
        return [json.loads(p) for (p,) in conn.execute("SELECT payload FROM card ORDER BY idx")]


def test_materialized_card_provenance():
    """Verify every evidence card independently against the private on-device CSVs.

    Tests skip if the public checkout has no local source package. No evidence
    data or source credentials are bundled with this test.
    """
    cards = _indexed_cards()
    folder = corpus.view_dir()
    files = {r["source_file_id"]: r for r in corpus.rows(folder / "sem_source_files.csv")}
    datasets = {r["dataset_id"]: r for r in corpus.rows(folder / "sem_dataset_coverage.csv")}
    scopes = {r["scope_id"]: r for r in corpus.rows(folder / "sem_survey_scopes.csv")}
    raw = {}
    for suffix, (keys, *_unused) in corpus.SPECS.items():
        view = "sem_" + suffix
        raw[view] = {
            "|".join(r.get(k, "") for k in keys.split("|")): r
            for r in corpus.rows(folder / (view + ".csv"))
        }
    assert len({c["id"] for c in cards}) == len(cards)
    for card in cards:
        row = raw[card["view"]][card["key"]]
        source = files[card["source_file_id"]]
        scope = scopes.get(row.get("scope_id"), {})
        assert card["id"] == card["view"] + ":" + card["key"]
        assert source["sha256"] == card["snapshot_id"] and card["snapshot_id"]
        assert source["dataset_id"] == card["dataset_id"]
        assert (row.get("dataset_id") or scope.get("dataset_id")) == card["dataset_id"]
        assert not row.get("source_file_id") or row["source_file_id"] == card["source_file_id"]
        assert card["locator"] and card["known_by"]
        assert card["source_url"] == retrieval.safe_url(datasets[card["dataset_id"]]["source_url"])
        assert card["source_url"]
        for field, value in card["values"].items():
            assert row.get(field)
            assert len(value) <= 1000
            assert value in {corpus.public_text(row[field], n) for n in (400, 900, 1000)}


def _mock_dense_from_local_fts(monkeypatch):
    """Mock query-embedding computation without network or additional API cost."""
    db, vec, _manifest = retrieval.filenames()
    arr = np.load(vec, mmap_mode="r")

    def query_vector(query):
        words = retrieval.terms(query)[:100]
        with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as conn:
            matches = [i - 1 for (i,) in conn.execute(
                "SELECT rowid FROM lex WHERE lex MATCH ? ORDER BY bm25(lex) LIMIT 8",
                (' OR '.join('"' + w + '"' for w in words) or '""',),
            )]
        if not matches:
            return np.zeros((1, retrieval.DIM), dtype=np.float32), 0
        v = np.mean(arr[matches], axis=0)
        return (v / max(np.linalg.norm(v), 1e-8)).reshape(1, -1), 0

    monkeypatch.setattr(retrieval, "query_vector", query_vector)


def test_real_index_common_candidates_and_asserted_graph(monkeypatch):
    _indexed_cards()
    if not corpus.ONTOLOGY.is_file():
        pytest.skip("Private ontology not installed")
    from rdflib import Graph, URIRef

    _mock_dense_from_local_fts(monkeypatch)
    graph = Graph().parse(str(corpus.ONTOLOGY), format="turtle")
    queries = [
        "금융 상품 예금 가입조건 기본금리 우대금리",
        "디지털 앱 만족도 설문 응답자 모집단",
        "대출 관련 서비스 일시 중단 안내",
        "판매종료상품 목록 신규가입 중단 기존 계약",
        "민원 건수 분기 공시 비교",
        "금융소비자보호법 설명의무 적합성원칙",
    ]
    for query in queries:
        req = {"need": query, "persona": "가상 금융 서비스 고객", "as_of": "2027-01-01"}
        rag, bpaths, bt = retrieval.retrieve(req, graph=False)
        ont, opaths, ot = retrieval.retrieve(req, graph=True)
        assert not bpaths
        assert bt["candidate_count"] == ot["candidate_count"]
        assert bt["asof_excluded"] == ot["asof_excluded"]
        assert len(rag) <= retrieval.K and len(ont) <= retrieval.K
        assert rag and ont
        assert all(retrieval.eligible(c, req["as_of"]) for c in rag + ont)
        ids = {c["id"] for c in ont}
        for path in opaths:
            assert path["card_id"] in ids
            assert (
                URIRef(path["subject_iri"]),
                URIRef(retrieval.NS + path["predicate"]),
                URIRef(path["object_iri"]),
            ) in graph
            if path["predicate"] in {"routeDataset", "topicRoutesDataset", "routeTopic", "personaHasTopic"}:
                assert path["type"] == "design_route_not_fact"
    req = {"need": queries[0], "persona": "가상 고객", "as_of": "1900-01-01"}
    cards, paths, stats = retrieval.retrieve(req, graph=True)
    assert not cards and not paths and stats["asof_excluded"] == stats["candidate_count"]


def test_field_specific_audit_units_and_limits():
    card = {
        "id": "synthetic:survey", "view": "sem_survey_answer_distribution",
        "title": "가상 설문 문항", "scope": "가상 조사 응답자",
        "measured_subject": "가상 제공기관", "observed_at": "2026",
        "values": {"question_text": "가상 문항", "answer_raw": "만족",
                   "answer_record_count": "7", "nonblank_answer_record_count": "10",
                   "answer_record_share_pct": "70"},
        "source_url": "https://example.org/", "locator": "synthetic row",
        "snapshot_id": "fake-test-hash", "unit": "건",
        "denominator": "10", "limit": "개별 은행으로 일반화 금지",
    }
    draft = {
        "decision": "abstain", "atomic_claims": [
            {"kind": "fact", "card_id": "E1", "field": "answer_record_share_pct",
             "quote": "70", "text": "가상 은행 고객 전체의 실측 비율"},
        ],
        "alternatives": [], "selected": "",
    }
    claims, flags = planner.audit(draft, [card], {"mode": "new", "as_of": "2027-01-01"})
    claim = claims[0]
    assert not flags and claim["kind"] == "fact"
    assert claim["unit"] == "%" and claim["denominator"] == "10"
    assert claim["scope_limit"] == card["limit"]
    assert card["measured_subject"] in claim["text"]
    assert "가상 은행 고객 전체" not in claim["text"]
    assert claim["dimensions"]["answer_raw"] == "만족"
    assert claim["dimensions"]["nonblank_answer_record_count"] == "10"
    assert "만족" in claim["text"]
