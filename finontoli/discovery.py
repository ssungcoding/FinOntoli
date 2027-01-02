"""Snapshot-driven opportunity discovery and planning-document assembly.

The ranking reflects evidence coverage, never market demand.
"""
from collections import defaultdict
import datetime as dt
import json
import re
from urllib.parse import quote

from . import corpus as co, formatting, planner, retrieval, service, verifier

# Only observed/public indicators and documented service feedback/events seed opportunities.
SIGNALS = {
    "sem_published_indicators": 5,
    "sem_survey_answer_distribution": 3.5,
    "sem_survey_choice_distribution": 3.5,
    "sem_customer_feedback": 3,
    "sem_service_improvements": 2.5,
    "sem_service_notices": 1.5,
}

# Choose the field that best represents what was actually observed, not an inferred trend.
FIELDS = {
    "sem_published_indicators": "measured_value",
    "sem_survey_answer_distribution": "answer_record_share_pct",
    "sem_survey_choice_distribution": "choice_share_pct",
    "sem_customer_feedback": "opinion_as_published",
    "sem_service_improvements": "description",
    "sem_service_notices": "interpretation",
}

PRODUCT_EVIDENCE_VIEWS = frozenset({
    "sem_product_versions",
    "sem_product_channel",
    "sem_product_rate_comparison",
    "sem_ibk_product_sheet_cell",
})
CUSTOMER_EVIDENCE_VIEWS = frozenset({
    "sem_service_notices",
    "sem_complaint_observations",
    "sem_faq",
})
GENERIC_BANK_TERMS = frozenset({
    "서비스", "고객", "금융", "가상", "제안", "은행", "검증", "사용자", "기능", "해당", "조건",
})


def request(raw_input):
    raw = dict(raw_input)
    raw["mode"] = "new"
    raw["persona"] = "가상의 개인금융 서비스 이용 고객군. 구체적인 페르소나는 선택한 공공근거의 범위 안에서만 가정합니다."
    raw["need"] = raw.get("need") or "금융 소비자의 공개 관측·서비스 사례를 활용한 신규 기획"
    return service.normalize(raw)


def date_score(card, as_of):
    observed = co.date_value(card.get("observed_at", ""))
    if not observed or observed > as_of:
        return 0.15
    years = max(0, (dt.date.fromisoformat(as_of) - dt.date.fromisoformat(observed)).days) / 365.25
    return 1 / (1 + years)


def signal_rows():
    path = retrieval.filenames()[0]
    if not path.is_file():
        raise RuntimeError("검색 인덱스가 준비되지 않았습니다.")
    views = tuple(SIGNALS)
    placeholders = ",".join("?" for _ in views)
    with retrieval.connect_ro(path) as db:
        rows = db.execute(
            f"SELECT payload FROM card WHERE json_extract(payload, '$.view') IN ({placeholders})",
            views,
        )
        return [json.loads(payload) for (payload,) in rows]


def find_opportunity(req, *, signal_cards=None, graph=None):
    """Select a topic using documented RDF routes and unique source coverage, not data-volume votes."""
    if not co.ONTOLOGY.is_file() and graph is None:
        raise RuntimeError("최종 온톨로지 파일이 없습니다.")
    gd = graph or retrieval.graph_data(str(co.ONTOLOGY), co.ONTOLOGY.stat().st_mtime_ns)
    _, classes, labels, edges, theme, links, personas = gd

    raw_cards = signal_rows() if signal_cards is None else signal_cards
    eligible = [
        card
        for card in raw_cards
        if card.get("view") in SIGNALS
        and retrieval.eligible(card, req["as_of"])
        and card.get("source_url")
        and card.get("snapshot_id")
        and card.get("locator")
        # A survey observation without matching field cannot inflate source coverage.
        and card.get("values", {}).get(FIELDS[card["view"]])
    ]

    focus = set(retrieval.terms(f"{req['need']} {req.get('target_institution', '')}"))
    groups = defaultdict(dict)
    for card in eligible:
        dataset_iri = retrieval.NS + "id/Dataset/" + quote(card["dataset_id"], safe="")
        for topic_iri in theme.get(dataset_iri, []):
            recency = SIGNALS[card["view"]] * date_score(card, req["as_of"])
            focus_weight = min(4, len(focus & set(retrieval.terms(card["title"])))) * 0.15
            # Optional bank is a planning preference, not an observed suitability fact.
            bank_weight = 0.15 if req["target_institution"] and req["target_institution"] == card.get("measured_subject") else 0
            weight = recency + focus_weight + bank_weight
            current = groups[topic_iri].get(dataset_iri)
            if current is None or (weight, card["id"]) > (current[0], current[1]["id"]):
                groups[topic_iri][dataset_iri] = (weight, card)

    ranked = []
    for topic_iri, datasets in groups.items():
        if classes.get(topic_iri) != "PlanningTopic":
            continue
        label = labels[topic_iri]
        # Restrict default opportunity discovery to retail services/channel/customer/consumer topics.
        if topic_iri.rsplit("/", 1)[-1] in {"T10", "T11"} and not ({"주택", "노후", "시장"} & focus):
            continue
        evidence = sorted(datasets.values(), key=lambda x: (-x[0], x[1]["id"]))[:5]
        direct = len({card["dataset_id"] for _, card in evidence if card.get("strength") == "DIRECT"})
        if not direct:
            continue
        # The score says which topic is better documented, not which financially outperforms.
        doc_score = (
            sum(score for score, _ in evidence)
            + direct * 0.3
            + min(4, len(focus & set(retrieval.terms(label)))) * 0.5
        )
        ranked.append((doc_score, topic_iri, evidence, direct))

    if not ranked:
        return None

    ranked.sort(key=lambda item: (-item[0], item[1]))
    _, topic_iri, selected_evidence, direct = ranked[0]
    cards = [card for _, card in selected_evidence]
    paths = []
    for card in cards:
        dataset_iri = retrieval.NS + "id/Dataset/" + quote(card["dataset_id"], safe="")
        if ("topicRoutesDataset", dataset_iri) in edges.get(topic_iri, ()):
            paths.append({
                "subject": labels[topic_iri],
                "predicate": "topicRoutesDataset",
                "object": labels.get(dataset_iri, card["dataset_id"]),
                "subject_iri": topic_iri,
                "object_iri": dataset_iri,
                "type": "design_route_not_fact",
                "card_id": card["id"],
            })
        link = links.get((topic_iri, dataset_iri))
        if link and ("routeDataset", dataset_iri) in edges.get(link, ()):
            paths.append({
                "subject": labels[link],
                "predicate": "routeDataset",
                "object": labels.get(dataset_iri, card["dataset_id"]),
                "subject_iri": link,
                "object_iri": dataset_iri,
                "type": "design_route_not_fact",
                "card_id": card["id"],
            })

    # Choose a hypothetical persona from actual design routes, never a survey member.
    candidate_personas = sorted(
        personas.get(topic_iri, []),
        key=lambda iri: (-len(focus & set(retrieval.terms(labels[iri]))), iri),
    )
    person = labels[candidate_personas[0]] if candidate_personas else "개인금융 서비스 이용 고객"
    return {
        "topic": labels[topic_iri],
        "topic_id": topic_iri.rsplit("/", 1)[-1],
        "hypothetical_persona": person,
        "cards": cards,
        "graph_paths": paths,
        "source_count": len(cards),
        "direct_source_count": direct,
        "considered_topics": [
            {
                "topic": labels[t],
                "evidence_sources": len(ev),
                "direct_sources": d,
                "documentation_score": round(s, 3),
            }
            for s, t, ev, d in ranked
        ],
        "method": "기준일 내 확인 가능한 공표 관측·은행 사례 / RDF 등록 탐색 경로 / 출처별 1개·최근성 가중",
        "trend_limit": "공개 스냅샷 기반의 기획 우선 검토 신호입니다. 동일 지표·대상·기간의 비교 시계열 없이 고객수요 증가나 실시간 추세를 주장하지 않습니다.",
    }


def planner_request(req, op):
    result = dict(req)
    if not op:
        return result
    result["persona"] = f"가상 {op['hypothetical_persona']} (실측 대상자가 아님)"
    lines = [f"{c['title']} ({c['observed_at'] or '시점 미상'})" for c in op["cards"]]
    need_text = (
        f"{req['need']} | 우선 검토 주제: {op['topic']} | 공개 탐색 신호: {'; '.join(lines)} | "
        "단순 공지 배너가 아니라 고객의 금융 이용 불편을 해결하는 구체적인 서비스/UX 기획 대안 A·B(화면 흐름·유지조건·변경항목·트레이드오프)를 설계하고 "
        "비교 논리와 실행 가능한 검증 계획을 작성. 은행 특정 근거 부족 시 업권 수준."
    )
    result["need"] = co.public_text(need_text, 1800)
    return result


def add_signals(result, op, req):
    if not op:
        return result
    all_cards = {card["id"]: card for card in result["evidence_cards"]}
    for card in op["cards"]:
        all_cards.setdefault(card["id"], service.ui_card(card))
    result["evidence_cards"] = list(all_cards.values())

    fact_keys = {
        (claim["evidence_ids"][0], claim.get("field"))
        for claim in result["atomic_claims"]
        if claim.get("evidence_ids")
    }
    # Deterministic source-card facts from the selected observation, not LLM-inferred trends.
    for card in op["cards"]:
        field = FIELDS[card["view"]]
        if (card["id"], field) in fact_keys:
            continue
        value = card["values"][field]
        probe = {
            "decision": "abstain",
            "atomic_claims": [{
                "kind": "fact",
                "text": "",
                "card_id": "E1",
                "field": field,
                "quote": co.public_text(value, 340),
            }],
        }
        claims, _ = planner.audit(probe, [card], req)
        if claims and claims[0]["kind"] == "fact":
            claims[0]["id"] = f"D{len(result['atomic_claims']) + 1}"
            result["atomic_claims"].extend(claims)

    trace = result["trace"]
    trace["retrieved_ids"] = list(all_cards)
    trace["graph_paths"] = trace.get("graph_paths", []) + op["graph_paths"]
    trace["events"].insert(0, {
        "step": "opportunity_discovery",
        "topic": op["topic"],
        "source_count": op["source_count"],
        "direct_source_count": op["direct_source_count"],
    })
    result["mode"] = "discovery"
    return result


def normalized_bank(name):
    compact = "".join(str(name or "").lower().split())
    return verifier.BANK_ALIASES.get(compact, compact)


def re_bank(name):
    return bool(
        re.fullmatch(r"[\w·()\s-]{2,35}은행", name)
        and not re.search(r"다수|전체|은행권|복수|\d대|시중|모든|해당|여러", name)
    )


def gate_bank(review, result, source, op):
    """Do not use case history, a multi-bank survey, or a graph route as bank-level evidence."""
    fallback = {
        "bank": "업권 공통",
        "supported": False,
        "rationale": "특정 은행의 서비스 적합성을 비교·특정할 직접 관측 및 상품 근거가 부족합니다. 은행권 공통 실험으로 우선 검토합니다.",
        "ids": [],
    }
    if not review or not op:
        return fallback
    name = co.public_text(review.get("bank_name"), 50)
    if not re_bank(name):
        return fallback

    alias = normalized_bank(name)
    verified = {
        eid
        for claim in result["atomic_claims"]
        if claim.get("kind") == "fact"
        for eid in claim.get("evidence_ids", [])
    }
    keys = list(dict.fromkeys(review.get("bank_evidence_ids", [])))
    cards = [
        source[k]
        for k in keys
        if k in verified
        and k in source
        and normalized_bank(source[k].get("measured_subject")) == alias
        and source[k].get("strength") == "DIRECT"
    ]
    product = [c for c in cards if c["view"] in PRODUCT_EVIDENCE_VIEWS]
    customer = [c for c in cards if c["view"] in CUSTOMER_EVIDENCE_VIEWS]
    if not product or not customer or len({c["dataset_id"] for c in cards}) < 2:
        return fallback
    return {
        "bank": name,
        "supported": True,
        "rationale": f"{name}의 실제 상품/채널 공시와 직접 서비스 자료가 확인된 실험 적용 후보입니다. 다른 은행과 비교한 우월성이나 고객 수요·효과가 입증된 것은 아닙니다.",
        "ids": [product[0]["id"], customer[0]["id"]],
    }


def gate_bank_v2(review, result, source, op):
    fallback = gate_bank(None, result, source, op)
    if not review or not op:
        return fallback
    candidate = gate_bank(review, result, source, op)
    if not candidate["supported"]:
        return fallback
    # Restrict to the two *selected* distinct source datasets, not an unrelated third.
    pair = [source.get(cid) for cid in candidate["ids"]]
    if not all(pair) or pair[0]["dataset_id"] == pair[1]["dataset_id"]:
        return fallback
    selected = next((a for a in result.get("alternatives", []) if a.get("id") == result.get("selected")), {})
    terms = set(retrieval.terms(f"{selected.get('title', '')} {selected.get('description', '')}"))
    meaningful = {t for t in terms if len(t) >= 3 and t not in GENERIC_BANK_TERMS}
    if not meaningful or any(
        not (meaningful & set(retrieval.terms(f"{c.get('title', '')} {c.get('text', '')}")))
        for c in pair
    ):
        return fallback
    return candidate


def make_document(plan_result, op, verification):
    bank = verification["bank"]
    selected = next((a for a in plan_result["alternatives"] if a["id"] == plan_result["selected"]), {})
    # A hypothesis remains a hypothesis; source claims retain their independently validated identities.
    refs = {card["id"]: card for card in plan_result["evidence_cards"]}
    facts = []
    for claim in plan_result["atomic_claims"]:
        if claim["kind"] != "fact":
            continue
        ids = claim["evidence_ids"]
        facts.append({
            "claim": claim["text"],
            "evidence_ids": ids,
            "source_links": [refs[cid]["source_url"] for cid in ids if cid in refs],
            "scope_limit": claim.get("scope_limit", ""),
        })
    evidence_ids = list(dict.fromkeys(cid for fact in facts for cid in fact["evidence_ids"]))
    alternatives = [
        {k: alt[k] for k in ("title", "description", "tradeoff", "preserve", "change") if alt.get(k)}
        | {"selected": alt["id"] == plan_result["selected"]}
        for alt in plan_result["alternatives"]
    ]
    missing_texts = [c["text"] for c in plan_result["atomic_claims"] if c["kind"] == "missing"]
    feasibility, regulatory_review, risks = formatting.contextual_governance(
        plan_result, selected=selected, evidence_cards=plan_result.get("evidence_cards")
    )
    return {
        "service_name": selected.get("title", "추가 근거 확보 후 기획 보류"),
        "target_customer": f"{op['hypothetical_persona']} (가상)",
        "recommended_bank": bank["bank"],
        "bank_supported": bank["supported"],
        "bank_evidence_ids": bank["ids"],
        "bank_rationale": bank["rationale"],
        "problem": plan_result["summary"],
        "expected_impact": formatting.seq(plan_result.get("expected_impact")),
        "trend_hypothesis": f"{op['topic']} 관련 고객·서비스 신호에서 우선 검토할 기획 가설 (시장 증가 추세·실시간 예측 아님)",
        "trend_limit": op["trend_limit"],
        "proposed_functionality": selected.get("description", ""),
        "preserve_conditions": selected.get("preserve", []),
        "implementation_changes": selected.get("change", []),
        "evidence_support": facts,
        "alternatives": alternatives,
        "selection_reason": plan_result.get("selection_reason", ""),
        "feasibility": feasibility,
        "regulatory_review": regulatory_review,
        "risks": risks,
        "experiment": plan_result["experiment"],
        "unknowns": plan_result.get("limitations", []) + missing_texts,
        "evidence_ids": evidence_ids,
        "as_of": plan_result["as_of"],
        "decision": plan_result["decision"],
        "discovery_method": op["method"],
        "source_count": op["source_count"],
        "considered_topics": op["considered_topics"],
    }


def discover(raw_request, *, config=None):
    """Convenient public entry point; actual orchestration is the LangGraph workflow."""
    from .workflow import run_workflow

    return run_workflow(dict(raw_request, mode="discovery"), config=config)
