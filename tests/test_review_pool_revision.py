"""Synthetic scope/citation regressions for the second planner call; no API or gold."""
from unittest.mock import patch

import pytest

from finontoli import adaptive_search as a, planner, retrieval, workflow
from tests.test_adaptive_search import REQ, rate
from tests.test_working_graph import base

REQ12 = dict(REQ, need="12개월 기본금리와 최고금리를 비교하는 화면을 설계")


def only_base(key):
    c = rate(key, 12)
    del c["values"]["max_rate_pct"]
    return c


@pytest.mark.parametrize("mode", ["dynamic", "dynamic_v2_no_search"])
@pytest.mark.parametrize("pin_all", [False, True])
def test_real_workflow_revision_budget_and_aliases(mode, pin_all):
    seeds = [only_base("seed" + str(i)) for i in range(10)]
    context = [rate("context" + str(i), 12, product="가상 다른예금") for i in range(3)]
    for i, c in enumerate(context):
        c["dataset_id"] = f"C{i}"
    distractor = rate("wrong-product", 12, product="유사 파생상품")
    wrong_term = rate("wrong-term", 6)
    future = rate("future", 12, known="2027-01-01")
    witness = rate("eligible", 12)
    records = {c["id"]: c for c in seeds + context + [distractor, wrong_term, future, witness]}
    graph = base(records.values())
    for c in context:
        row = graph[0][c["key"]][0]
        dataset = retrieval.NS + "id/Dataset/" + c["dataset_id"]
        graph[1][dataset] = "Dataset"
        graph[2][dataset] = c["dataset_id"]
        graph[3][row] = [("hasDataset", dataset)]

    original_prepare = a.prepare
    def prepare(*args, **kwargs):
        return original_prepare(*args, **kwargs, lookup=lambda *_: context)

    meta = {"retrieval_seconds": 0, "asof_excluded": 0, "embedding_input_tokens": 0}
    def retrieve(req, *_args, **kwargs):
        if req["need"] == REQ12["need"]:
            return seeds, [], dict(meta, static_extension_cards=context)
        return [distractor, wrong_term, future, witness], [], meta

    seen = []
    def generate(req, cards, paths, prior=None, **kwargs):
        ids = [c["id"] for c in cards]
        seen.append((ids, kwargs["focus"], [a["card_id"] for a in prior["atomic_claims"]] if prior else []))
        cited = context if pin_all else context[-1:]
        draft = workflow.no_evidence(req, "O-R1")
        draft["atomic_claims"] = [dict(kind="fact", text="", card_id="E"+str(ids.index(c["id"])+1),
                                       field="base_rate_pct", quote="3") for c in cited]
        return draft, dict(model_id=planner.MODEL, input_tokens=0, output_tokens=0, response_seconds=0)

    read = lambda ids: {k: records[k] for k in ids if k in records}
    with patch.object(a,"prepare",side_effect=prepare), patch.object(workflow,"v2_graph",return_value=graph), \
         patch.object(workflow,"read_cards",side_effect=read), patch.object(retrieval,"retrieve",side_effect=retrieve), \
         patch.object(planner,"generate",side_effect=generate):
        p = workflow.run_workflow(REQ12, config={"working_graph":mode, "trace_metrics":False})
    initial_ids, first_focus, _ = seen[0]
    revised_ids, second_focus, remapped = seen[1]
    assert len(seen) == 2 and len(initial_ids) == len(revised_ids) == a.MAX_CARDS
    assert initial_ids == [c["id"] for c in seeds + context]
    assert revised_ids[:10] == initial_ids[:10]
    assert "rate:12" in first_focus["remaining_source_gaps"]
    assert [revised_ids[int(alias[1:])-1] for alias in remapped] == [c["id"] for c in (context if pin_all else context[-1:])]
    assert all(c["id"] not in revised_ids for c in [distractor, wrong_term, future])
    if pin_all:
        assert revised_ids == initial_ids
        assert "rate:12" in second_focus["remaining_source_gaps"]
    else:
        assert set(revised_ids) - set(initial_ids) == {witness["id"]}
        assert len(set(initial_ids) - set(revised_ids)) == 1
        assert "rate:12" not in second_focus["remaining_source_gaps"]
    assert p["verification"]["final_integrity_safe"]


def test_review_preserves_unique_witnesses_even_when_they_are_uncited():
    req = dict(REQ12, need="3개월 6개월 9개월 12개월 24개월 기본금리를 비교하는 화면을 설계")
    # Ten pinned seed cards and three uncited but irreplaceable term witnesses.
    seeds = [rate("seed" + str(i), 3) for i in range(10)]
    extras = [rate("term" + str(term), term) for term in (6, 9, 12)]
    new = rate("requested-but-no-room", 24)
    cards = seeds + extras + [new]
    records = {c["id"]: c for c in cards}
    trace = {"seed_ids": [c["id"] for c in seeds]}
    result = a.review_gate(req, cards, base(cards),
                           lambda ids: {k: records[k] for k in ids}, trace)
    assert result == seeds + extras
    assert trace["review_unresolved_slots"] == ["rate:24"]
    assert not any(e["action"] == "review_field_swaps" for e in trace["events"])


def test_redundant_ranked_hit_is_not_a_reason_to_swap():
    seeds = [only_base("seed" + str(i)) for i in range(10)]
    extras = [rate("scope" + str(i), 6) for i in range(3)]
    wrong = rate("not-a-direct-witness", 12, product="다른 상품")
    duplicate = only_base("redundant-field")
    cards = seeds + extras + [wrong, duplicate]
    records = {c["id"]: c for c in cards}
    trace = {"seed_ids": [c["id"] for c in seeds]}
    result = a.review_gate(REQ12, cards, base(cards),
                           lambda ids: {k: records[k] for k in ids}, trace)
    assert result == seeds + extras
    assert trace["review_unresolved_slots"] == ["rate:12"]
