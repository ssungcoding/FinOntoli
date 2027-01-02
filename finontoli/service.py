"""Fixed-ontology draft generation and bounded revision."""
import datetime as dt
import json
import os
import time
import uuid

from . import corpus as co, planner, retrieval

PRODUCTION_ARM = "O-R1"
FIELDS = (
    "persona",
    "need",
    "current_service",
    "change_hypothesis",
    "target_institution",
    "target_product",
)


def normalize(request):
    if not isinstance(request, dict):
        raise ValueError("입력은 구조화된 기획 요청이어야 합니다.")
    mode = request.get("mode", "new")
    if mode not in {"new", "redesign"}:
        raise ValueError("신규 기획 또는 기존 서비스 개선을 선택해 주세요.")
    as_of = str(request.get("as_of", ""))
    try:
        if dt.date.fromisoformat(as_of).isoformat() != as_of:
            raise ValueError("ISO date required")
    except ValueError:
        raise ValueError("기준일은 YYYY-MM-DD로 입력하세요.") from None

    normalized = {"mode": mode, "as_of": as_of}
    for key in FIELDS:
        value = request.get(key, "") or ""
        if not isinstance(value, str) or len(value) > 2000:
            raise ValueError("각 입력은 2,000자 이하의 텍스트로 입력하세요.")
        normalized[key] = co.public_text(value, 2000)

    if not normalized["persona"] or not normalized["need"]:
        raise ValueError("가상의 고객군과 기획 목적을 입력해 주세요.")
    if mode == "redesign" and not (normalized["current_service"] and normalized["change_hypothesis"]):
        raise ValueError("개선할 서비스와 변경 가설을 입력하세요.")
    return normalized


def status():
    db_path, vec_path, manifest_path = retrieval.filenames()
    info = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
    index_ready = bool(db_path.is_file() and vec_path.is_file() and info)
    ontology_ready = co.ONTOLOGY.is_file()
    return {
        "ready": index_ready and ontology_ready,
        "index_ready": index_ready,
        "ontology_ready": ontology_ready,
        "model_id": planner.MODEL,
        "model_live_verified": False,
        "model_state": "설정된 모델 · 요청 시 실호출",
        "embedding_model": retrieval.EMBED,
        "index": info,
        "card_count": info.get("card_count", 0),
        "strategy": "static_ontology",
        "ontology_validation": "data/ontology/final_validation.json",
        "trace_policy": "집계 지표만 선택 전송",
    }


def trace_metrics(arm, req, telemetry, decision):
    if os.getenv("FINONTOLI_TRACE_METRICS", "").lower() not in {"1", "true", "yes"}:
        return "disabled"
    if not os.getenv("LANGSMITH_API_KEY"):
        return "missing_key"
    try:
        from langsmith import Client

        client = Client(
            api_url="https://api.smith.langchain.com",
            api_key=os.environ["LANGSMITH_API_KEY"],
            auto_batch_tracing=False,
            hide_inputs=True,
        )
        now = dt.datetime.now(dt.timezone.utc)
        elapsed = telemetry["latencies_s"]["total"]
        client.create_run(
            name="finontoli.plan.metrics",
            run_type="chain",
            inputs={},
            outputs={
                "arm": arm,
                "mode": req["mode"],
                "decision": decision,
                "model": telemetry["model_id"],
                "input_tokens": telemetry["tokens"]["input"],
                "output_tokens": telemetry["tokens"]["output"],
                "elapsed_s": elapsed,
            },
            id=uuid.uuid4(),
            start_time=now - dt.timedelta(seconds=elapsed),
            end_time=now,
            project_name="FinOntoli",
        )
        return "sent"
    except Exception:
        return "unavailable"


def ui_card(card):
    return {k: v for k, v in card.items() if k not in ("snapshot_url", "rdf_class", "key")}


def _empty_abstain_draft():
    summary = "이 기준일까지 확인할 수 있는 자료를 찾지 못했습니다."
    draft = {
        "decision": "abstain",
        "summary": summary,
        "expected_impact": [],
        "alternatives": [],
        "selected": "",
        "selection_reason": "",
        "experiment": {
            "hypothesis": "기준일까지 공개된 직접 근거가 있는지 확인합니다.",
            "method": "대상 기관의 원문 공표일과 관측 시점을 확보해 같은 질문을 다시 검증하세요.",
            "kpi": "날짜와 모집단을 확인한 근거 수",
            "success_criterion": "요구한 대상과 시점의 직접 근거를 한 건 이상 확인",
        },
        "limitations": ["공표되지 않은 자료나 다른 모집단의 관측을 대입하지 않습니다."],
        "abstention_reason": "기준일 내 적격 근거 없음",
    }
    claims = [{"id": "C1", "kind": "missing", "text": summary, "evidence_ids": []}]
    return draft, claims


def _merge_review_pool(draft, claims, old_cards, new_cards, old_paths, new_paths):
    # Keep previously used evidence resolvable even if a revision discovers new material.
    used = {eid for claim in claims for eid in claim["evidence_ids"]}
    pool = [c for c in old_cards if c["id"] in used] + old_cards[:5] + new_cards + old_cards
    merged_cards = list({card["id"]: card for card in pool}.values())[:retrieval.K]

    aliases = {card["id"]: f"E{idx}" for idx, card in enumerate(merged_cards, 1)}
    for claim in draft["atomic_claims"]:
        old_alias = claim["card_id"]
        if old_alias.startswith("E") and old_alias[1:].isdigit():
            old_idx = int(old_alias[1:]) - 1
            claim["card_id"] = aliases.get(old_cards[old_idx]["id"], "") if 0 <= old_idx < len(old_cards) else ""

    allowed = set(aliases)
    merged_paths = {
        (p["subject_iri"], p["predicate"], p["object_iri"], p["card_id"]): p
        for p in old_paths + new_paths
        if p["card_id"] in allowed
    }
    return merged_cards, list(merged_paths.values())[:45]


def plan(request, *, config=None):
    """No gold labels, prompts, or external URLs are accepted from the caller."""
    start = time.monotonic()
    req = normalize(request)
    cfg = config or {}
    if set(cfg) - {"trace_metrics"}:
        raise ValueError("알 수 없는 실행 설정입니다.")

    cards, paths, ret = retrieval.retrieve(req)
    events = [{
        "step": "retrieve",
        "strategy": "RDF+hybrid",
        "count": len(cards),
        "asof_excluded": ret["asof_excluded"],
    }]
    calls = []
    all_flags = []
    query_tokens = ret["embedding_input_tokens"]
    retrieval_s = ret["retrieval_seconds"]
    initial_ids = [card["id"] for card in cards]

    if not cards:
        draft, claims = _empty_abstain_draft()
    else:
        draft, call = planner.generate(req, cards, paths)
        calls.append(call)
        claims, flags = planner.audit(draft, cards, req)
        all_flags.extend(flags)
        events.append({"step": "generate", "model": call["model_id"], "count": len(claims)})

        missing = [c["text"] for c in claims if c["kind"] == "missing"]
        focused = dict(req)
        focused["need"] = co.public_text(
            f"{req['need']} {' '.join(missing[:2])} 대상 시점 조건 분모 원문 확인",
            1600,
        )
        more_cards, more_paths, ret2 = retrieval.retrieve(focused)
        query_tokens += ret2["embedding_input_tokens"]
        retrieval_s += ret2["retrieval_seconds"]

        cards, paths = _merge_review_pool(draft, claims, cards, more_cards, paths, more_paths)
        events.append({
            "step": "review_retrieve",
            "count": len(cards),
            "flags": len(flags),
            "scope_checks": ["대상", "시점", "단위", "분모", "출처"],
        })

        draft, call = planner.generate(req, cards, paths, prior=draft, issues=flags)
        calls.append(call)
        claims, flags = planner.audit(draft, cards, req)
        all_flags.extend(flags)
        events.append({"step": "review_revision", "model": call["model_id"], "remaining": len(flags)})

        if flags and draft["decision"] != "abstain":
            draft["decision"] = "partial" if any(c["kind"] == "fact" for c in claims) else "abstain"
            draft["limitations"] = list(draft["limitations"]) + list(dict.fromkeys(flags))
            if draft["decision"] == "abstain":
                draft["abstention_reason"] = "확인 가능한 사실이 남지 않아 보류했습니다."

    telemetry = {
        "model_id": calls[-1]["model_id"] if calls else planner.MODEL,
        "model_called": bool(calls),
        "call_usage": [dict(ordinal=idx, **call) for idx, call in enumerate(calls, 1)],
        "tokens": {
            "input": sum(c["input_tokens"] for c in calls),
            "output": sum(c["output_tokens"] for c in calls),
            "query_embedding_input": query_tokens,
        },
        "latencies_s": {
            "retrieval": round(retrieval_s, 3),
            "generation": round(sum(c["response_seconds"] for c in calls), 3),
            "total": round(time.monotonic() - start, 3),
        },
        "attempts": len(calls),
        "generation_calls": len(calls),
        "cost_usd": None,
        "arm": PRODUCTION_ARM,
        "trace": "disabled",
    }
    if cfg.get("trace_metrics", True):
        telemetry["trace"] = trace_metrics(PRODUCTION_ARM, req, telemetry, draft["decision"])

    result = {k: v for k, v in draft.items() if k != "atomic_claims"}
    result.update({
        "mode": req["mode"],
        "as_of": req["as_of"],
        "arm": PRODUCTION_ARM,
        "atomic_claims": claims,
        "evidence_cards": [ui_card(c) for c in cards],
        "trace": {
            "retrieved_ids": [c["id"] for c in cards],
            "initial_retrieved_ids": initial_ids,
            "graph_paths": paths,
            "review_flags": list(dict.fromkeys(all_flags)),
            "events": events,
        },
        "telemetry": telemetry,
    })
    return result
