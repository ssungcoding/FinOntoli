"""Financial planning with a fixed ontology and independent source verification."""
import copy
import re
import time
from typing import TypedDict

from . import corpus as co, discovery, planner, retrieval, service, verifier as v2
from .discovery import gate_bank, gate_bank_v2, make_document, normalized_bank, re_bank

CLAIM_REF_RE = re.compile(r"(?<![A-Za-z0-9_-])(?:E|C|D)\d+(?![A-Za-z0-9_-])")
LEDGER_PUBLIC_FIELDS = (
    "claim_id", "segment_id", "section", "kind", "statement", "status",
    "reason_codes", "evidence_ids", "subject", "scope", "period",
    "metric", "field", "value", "unit", "graph_status", "source_claim_id",
)


class WorkflowState(TypedDict, total=False):
    request: dict
    arm: str
    config: dict
    req: dict
    opportunity: dict | None
    result: dict
    verification: dict
    workflow_trace: list
    started: float
    segments: list
    ledger: list
    source: dict
    extract_ok: bool
    adjudication_ok: bool
    verifier_calls: int
    iteration: int
    retrieval_count: int
    retrieval_events: list
    history: list
    review: dict | None
    certified_segments: list
    template_segments: list
    repaired: bool
    verification_failed: bool
    no_model_abstain: bool


PlanningState = WorkflowState
V2State = WorkflowState


def event(state, node, status, detail, **updates):
    trace = [*state.get("workflow_trace", []), {"node": node, "status": status, "detail": detail}]
    return {**updates, "workflow_trace": trace}


def read_cards(ids):
    return retrieval.read_cards_by_ids(ids)


def v2_graph():
    return retrieval.graph_data(str(co.ONTOLOGY), co.ONTOLOGY.stat().st_mtime_ns) if co.ONTOLOGY.is_file() else None


def _clamp_iterations(cfg):
    return min(v2.MAX_ITERATIONS, max(0, int((cfg or {}).get("max_iterations", v2.MAX_ITERATIONS))))


def validate_v2(state):
    raw = state["request"]
    raw_cfg = state.get("config", {})
    cfg = {
        "trace_metrics": bool(raw_cfg.get("trace_metrics", True)),
        "max_iterations": _clamp_iterations(raw_cfg),
    }
    if raw.get("mode") == "discovery":
        req = discovery.request(raw)
        req["mode"] = "discovery"
    else:
        req = service.normalize(raw)
    return event(
        state,
        "validate_input",
        "ok",
        "입력·기준일·모드 검증; 임의 프롬프트·외부 URL 미수용",
        req=req,
        config=cfg,
    )


def retrieve_node(state):
    req = state["req"]
    op = discovery.find_opportunity(req) if req["mode"] == "discovery" else None
    if op:
        msg = f"공개 관측 후보 {op['source_count']}개 출처; {op['topic']}"
    elif req["mode"] == "discovery":
        msg = "기준일에 적격인 주제 근거 없음"
    else:
        msg = "입력의 대상·시점 검토; 기획 노드에 실제 검색 위임"
    status = "ok" if op or req["mode"] != "discovery" else "insufficient"
    return event(state, "discover_sources", status, msg, opportunity=op)


def no_evidence(req, arm):
    return {
        "mode": req["mode"],
        "as_of": req["as_of"],
        "arm": arm,
        "decision": "abstain",
        "summary": "기준일까지 확인할 수 있는 공개 기획 근거가 충분하지 않습니다.",
        "expected_impact": [],
        "atomic_claims": [],
        "alternatives": [],
        "selected": "",
        "selection_reason": "",
        "experiment": {
            "hypothesis": "직접 근거 확보 가능 여부",
            "method": "해당 시점의 원문·공표일·모집단을 확보하고 재검토",
            "kpi": "검증된 적격 출처 수",
            "success_criterion": "실제 대상과 기간에 맞는 원천 근거 확인",
        },
        "limitations": ["공개 스냅샷을 넘어 현재의 시장 수요·법률 판단을 추정하지 않습니다."],
        "abstention_reason": "기준일 내 적격한 주제 관측 부족",
        "evidence_cards": [],
        "trace": {
            "retrieved_ids": [],
            "initial_retrieved_ids": [],
            "graph_paths": [],
            "review_flags": [],
            "events": [],
        },
        "telemetry": {
            "model_id": planner.MODEL,
            "model_called": False,
            "call_usage": [],
            "tokens": {"input": 0, "output": 0, "query_embedding_input": 0},
            "latencies_s": {"retrieval": 0, "generation": 0, "total": 0},
            "attempts": 0,
            "generation_calls": 0,
            "cost_usd": None,
            "arm": arm,
            "trace": "disabled",
        },
    }


def plan_node(state):
    req = state["req"]
    op = state.get("opportunity")
    if req["mode"] == "discovery":
        if not op:
            return event(
                state,
                "plan_service",
                "abstain",
                "공개자료 부족으로 유료 모델 호출 없음",
                result=no_evidence(req, state["arm"]),
            )
        prepared = discovery.planner_request(dict(req, mode="new"), op)
    else:
        prepared = req

    result = service.plan(prepared, config={"trace_metrics": False})
    if op:
        result = discovery.add_signals(result, op, req)
    return event(state, "plan_service", "ok", "동일 근거 검색 기반 기획 및 제한된 R1 검토", result=result)


def add_usage(result, usage, role):
    if not usage:
        return
    telemetry = result.setdefault("telemetry", {})
    calls = telemetry.setdefault("call_usage", [])
    calls.append(dict(ordinal=len(calls) + 1, role=role, **usage))
    telemetry["generation_calls"] = int(telemetry.get("generation_calls", 0)) + 1
    telemetry["attempts"] = int(telemetry.get("attempts", 0)) + 1
    telemetry["model_called"] = True
    tokens = telemetry.setdefault("tokens", {})
    times = telemetry.setdefault("latencies_s", {})
    tokens["input"] = tokens.get("input", 0) + int(usage["input_tokens"])
    tokens["output"] = tokens.get("output", 0) + int(usage["output_tokens"])
    times["generation"] = times.get("generation", 0) + float(usage["response_seconds"])


def extract_v2(state):
    draft = copy.deepcopy(state["result"])
    seg = v2.segments(draft)
    # Never trust rendered copies; fetch each known ID from the immutable index.
    ids = list(dict.fromkeys(
        card["id"]
        for card in draft.get("evidence_cards", [])
        if isinstance(card, dict) and isinstance(card.get("id"), str)
    ))[:32]
    source = {cid: card for cid, card in read_cards(ids).items() if cid == card.get("id")}
    orig_decision = draft.get("decision", "abstain")
    has_prose = any((s["structured"] or {}).get("kind") != "fact" for s in seg)

    if orig_decision == "abstain":
        # No speculative prose from an abstaining planner is exposed. Facts can be independently rebound.
        ledger = v2.structured_ledger(draft)
        ok = True
        usage = None
    else:
        ledger, ok, usage = v2.extract_claims(draft, seg)

    add_usage(draft, usage, "atomic_extractor")
    called_extractor = orig_decision != "abstain" and len(seg) <= v2.MAX_SEGMENTS and has_prose
    return event(
        state,
        "extract_claims",
        "ok" if ok else "insufficient",
        f"노출 문장 {len(seg)}개 · 원자 주장 {len(ledger)}개 · 출처 재조회 {len(source)}개",
        result=draft,
        segments=seg,
        ledger=ledger,
        source=source,
        extract_ok=ok,
        verifier_calls=int(called_extractor),
        iteration=0,
        retrieval_count=0,
        retrieval_events=[],
        history=[],
        no_model_abstain=(orig_decision == "abstain"),
    )


def bind_v2(state):
    rows = v2.bind_claims(state["ledger"], state["source"], state["req"], v2_graph())
    hard = sum(r["hard"] for r in rows)
    bound = sum(r.get("graph_status") == "row_bound" for r in rows)
    return event(
        state,
        "bind_evidence",
        "ok" if not hard else "issues",
        f"정확 원문/시점/단위/범위 대조 · 온톨로지 행 연결 {bound}개 · 강제 차단 {hard}개",
        ledger=rows,
    )


def adjudicate_v2(state):
    draft = copy.deepcopy(state["result"])
    rows = state["ledger"]
    extract_ok = state.get("extract_ok", False)
    calls = state.get("verifier_calls", 0)
    review = None
    usage = None
    failed = False

    if state.get("no_model_abstain"):
        valid = True
    elif not extract_ok or calls >= v2.MAX_VERIFIER_CALLS:
        rows = [
            dict(r, status="insufficient", reason_codes=["verifier_output_invalid"]) if v2.should_adjudicate(r) else r
            for r in rows
        ]
        valid = False
        failed = True
    else:
        review, usage = v2.adjudicate(rows, state["segments"], state["source"], state["req"])
        calls += 1
        rows, valid = v2.apply_adjudication(rows, review, state["source"], state["req"])
        graph = v2_graph()
        for row in rows:
            if not row.get("original") and row.get("proofs"):
                row_bound = any(
                    v2.graph_binding(state["source"][cid], graph) == "row_bound"
                    for cid in row["evidence_ids"]
                    if cid in state["source"]
                )
                row["graph_status"] = "row_bound" if row_bound else "table_only"
        failed = not valid
        add_usage(draft, usage, "context_adjudicator")

    iteration = state.get("iteration", 0)
    snapshot = {
        "iteration": iteration,
        "claims": [
            {k: row.get(k) for k in ("claim_id", "status", "reason_codes", "evidence_ids")}
            for row in rows
        ],
    }
    history = [*state.get("history", []), snapshot]
    good = sum(r["status"] == "supported" for r in rows)
    bad = sum(v2.requires_repair(r) for r in rows)
    node_status = "unavailable" if failed else "issues" if bad else "passed"
    return event(
        state,
        "adjudicate_claims",
        node_status,
        f"근거 지지 {good}개 · 보류/수정 대상 {bad}개 · 반복 {iteration}",
        result=draft,
        ledger=rows,
        review=review,
        adjudication_ok=valid,
        verification_failed=failed,
        verifier_calls=calls,
        history=history,
    )


def after_adjudicate(state):
    if not state.get("adjudication_ok") or state.get("no_model_abstain"):
        return "repair_or_abstain"
    max_iters = state["config"].get("max_iterations", v2.MAX_ITERATIONS)
    needs_search = any(v2.requires_repair(r) and not r.get("hard") for r in state["ledger"])
    if needs_search and state["iteration"] < max_iters and state["verifier_calls"] < v2.MAX_VERIFIER_CALLS:
        return "targeted_retrieval"
    return "repair_or_abstain"


def retrieve_counterevidence(state):
    draft = copy.deepcopy(state["result"])
    source = dict(state["source"])
    added, count, events = v2.targeted_search(state["ledger"], state["req"], source, v2_graph())
    source.update({
        cid: card
        for cid, card in added.items()
        if cid == card.get("id") and not v2.source_codes(card, state["req"])
    })
    return event(
        state,
        "targeted_retrieval",
        "ok" if added else "insufficient",
        f"동일 스냅샷 FTS·범위 제한 {count}개 질의 · 추가 원문 {len(added)}개",
        result=draft,
        source=source,
        iteration=state["iteration"] + 1,
        retrieval_count=state.get("retrieval_count", 0) + count,
        retrieval_events=[*state.get("retrieval_events", []), *events],
    )


def clear_proposal(plan_result, req, arm):
    safe = no_evidence(req, arm)
    for key in (
        "summary", "expected_impact", "alternatives", "selected", "selection_reason",
        "experiment", "limitations", "abstention_reason", "decision",
    ):
        plan_result[key] = copy.deepcopy(safe[key])
    return plan_result


def segment_key(segment):
    section = segment["section"]
    field = segment["field_path"].split(":", 1)[0]
    return section, section if section in {"limitations", "expected_impact"} else field, segment["statement"]


def template_keys(result, *sections):
    return [
        segment_key(seg)
        for seg in v2.segments(result)
        if not seg["structured"] and (not sections or seg["section"] in sections)
    ]


def _certified_field(segments, rows, section, field_path, value):
    """Only complete verified proposal/hypothesis/supported-fact fields survive partial repair."""
    if value is None or value == "":
        return None
    if ":" in field_path:
        segs = [s for s in segments if s["section"] == section and s["field_path"] == field_path]
    else:
        segs = [
            s for s in segments
            if s["section"] == section and s["field_path"].split(":", 1)[0] == field_path
        ]
    if not segs:
        return None
    seg_ids = {s["segment_id"] for s in segs}
    matched = [r for r in rows if r["segment_id"] in seg_ids]
    if {r["segment_id"] for r in matched} != seg_ids:
        return None
    for row in matched:
        if v2.requires_repair(row):
            return None
        if row["kind"] not in {"proposal", "hypothesis", "unknown"} and not (
            row["kind"] == "fact" and row["status"] == "supported"
        ):
            return None
    return copy.deepcopy(value)


def _certified_section_sentences(segments, rows, section, *, field_prefix=None):
    """Preserve individual verified sentences in a section or field instead of wiping the whole block."""
    kept = []
    for seg in segments:
        if seg["section"] != section or seg.get("structured"):
            continue
        if field_prefix is not None and seg["field_path"].split(":", 1)[0] != field_prefix:
            continue
        matched = [r for r in rows if r["segment_id"] == seg["segment_id"]]
        if not matched:
            continue
        if all(
            not v2.requires_repair(r)
            and (r["kind"] in {"proposal", "hypothesis", "unknown"} or (r["kind"] == "fact" and r["status"] == "supported"))
            for r in matched
        ):
            kept.append(seg["statement"])
    return "\n".join(kept)


def _repair_experiment(draft, segments, rows, fallback_exp):
    """Retain verified experiment fields/sentences instead of replacing the entire plan on one flagged line."""
    repaired = {}
    templates = []
    for key in ("hypothesis", "method", "kpi", "success_criterion"):
        kept = _certified_section_sentences(segments, rows, "experiment", field_prefix=key)
        if kept:
            repaired[key] = kept
        else:
            repaired[key] = fallback_exp[key]
            templates.append(("experiment", key, repaired[key]))
    return repaired, templates


def _repair_list_items(draft, segments, rows, section):
    """Retain verified list items individually without discarding the entire list."""
    kept = []
    for idx, item in enumerate(draft.get(section, [])):
        if _certified_field(segments, rows, section, str(idx), item) is not None:
            kept.append(item)
    return kept


def _repair_alternatives(draft, segments, rows, bad_sections):
    """Retain verified design fields in their original slots instead of dropping entire alternatives."""
    retained = []
    templates = []
    for pos, alt in enumerate(draft.get("alternatives", []), 1):
        section = f"alternative:{alt.get('id')}"
        if section not in bad_sections:
            retained.append(alt)
            continue

        repaired = {"id": alt["id"]}
        for field in ("title", "tradeoff"):
            repaired[field] = _certified_field(segments, rows, section, field, alt.get(field)) or ""
        repaired["description"] = (
            _certified_field(segments, rows, section, "description", alt.get("description"))
            or _certified_section_sentences(segments, rows, section, field_prefix="description")
        )
        for field in ("preserve", "change"):
            repaired[field] = [
                item
                for idx, item in enumerate(alt.get(field, []))
                if _certified_field(segments, rows, section, f"{field}:{idx}", item) is not None
            ]
        if not (repaired["description"] or repaired["change"]):
            continue
        if not repaired["title"]:
            repaired["title"] = f"검증용 시안 {pos}"
            templates.append((section, "title", repaired["title"]))
        retained.append(repaired)
    return retained, templates


def repair_v2(state):
    draft = copy.deepcopy(state["result"])
    original_claims = draft.get("atomic_claims", [])
    rows = copy.deepcopy(state["ledger"])
    source = state["source"]
    req = state["req"]

    known_fact_ids = {
        r["source_claim_id"]
        for r in rows
        if r.get("original") and r["status"] == "supported" and not r.get("hard")
    }
    for row in rows:
        if row.get("original"):
            continue
        refs = CLAIM_REF_RE.findall(row["statement"])
        if any(ref not in known_fact_ids for ref in refs):
            row["status"] = "insufficient"
            row["hard"] = True
            row["reason_codes"] = ["invalid_citation"]

    bad = [r for r in rows if v2.requires_repair(r)]
    bad_sections = {r["section"] for r in bad}
    static_templates = []
    cross_conflict = any(r.get("cross_conflict") for r in rows)
    good_exact = {
        r["source_claim_id"]: r
        for r in rows
        if r.get("original") and r["status"] == "supported" and not r.get("hard")
    }

    # Neither a missing source nor a malformed reviewer may leave dependent factual prose.
    unavailable = not state.get("adjudication_ok") or not state.get("extract_ok")
    no_model = state.get("no_model_abstain")
    if unavailable or no_model or cross_conflict:
        # Only exact deterministic source rows survive unavailable/abstaining review.
        rebound = v2.bind_claims(v2.structured_ledger(draft), source, req, v2_graph())
        good_exact = {r["source_claim_id"]: r for r in rebound if r["status"] == "supported" and not r["hard"]}
        draft["atomic_claims"] = [
            c for c in original_claims if c.get("kind") == "fact" and c.get("id") in good_exact
        ]
        clear_proposal(draft, req, state["arm"])
        if cross_conflict:
            draft["summary"] = "동일 관측 범위의 출처 값이 상충하여 단일 값이나 서비스 결론을 보류합니다."
        static_templates = template_keys(draft)
    else:
        draft["atomic_claims"] = [
            c for c in original_claims
            if (c.get("kind") == "fact" and c.get("id") in good_exact)
            or (c.get("kind") == "hypothesis" and f"hypothesis:{c.get('id')}" not in bad_sections)
            or (c.get("kind") == "missing" and f"unknown:{c.get('id')}" not in bad_sections)
        ]
        if "summary" in bad_sections:
            preserved_summary = _certified_section_sentences(state["segments"], rows, "summary")
            if preserved_summary:
                draft["summary"] = preserved_summary
            else:
                draft["summary"] = "자료에 의해 확인된 사실과 별도로 검증할 기획 제안을 제시합니다."
                static_templates.extend(template_keys(draft, "summary"))
        draft["alternatives"], alt_templates = _repair_alternatives(
            draft, state["segments"], rows, bad_sections
        )
        static_templates.extend(alt_templates)
        selection_changed = draft.get("selected") not in {a.get("id") for a in draft["alternatives"]}
        if selection_changed:
            draft["selected"] = draft["alternatives"][0]["id"] if draft["alternatives"] else ""
            bad_sections.add("selection_reason")
        if "selection_reason" in bad_sections:
            preserved_reason = (
                "" if selection_changed
                else _certified_section_sentences(state["segments"], rows, "selection_reason")
            )
            if preserved_reason:
                draft["selection_reason"] = preserved_reason
            else:
                draft["selection_reason"] = "검증된 제안 중 후속 실험으로 적합성을 판단할 후보입니다."
                static_templates.extend(template_keys(draft, "selection_reason"))
        if "experiment" in bad_sections:
            draft["experiment"], exp_templates = _repair_experiment(
                draft, state["segments"], rows, no_evidence(req, state["arm"])["experiment"]
            )
            static_templates.extend(exp_templates)
        if "expected_impact" in bad_sections:
            draft["expected_impact"] = _repair_list_items(draft, state["segments"], rows, "expected_impact")
        if "limitations" in bad_sections:
            draft["limitations"] = _repair_list_items(draft, state["segments"], rows, "limitations")
        if "abstention_reason" in bad_sections:
            draft["abstention_reason"] = ""

        if not draft.get("alternatives") or not good_exact:
            clear_proposal(draft, req, state["arm"])
            draft["atomic_claims"] = [c for c in draft["atomic_claims"] if c.get("kind") == "fact"]
            static_templates = template_keys(draft)
        elif bad:
            draft["decision"] = "partial"

    # All card copies come from trusted SQLite, never the raw draft's display URL.
    eligible_source = {cid: c for cid, c in source.items() if not v2.source_codes(c, req)}
    draft["evidence_cards"] = [service.ui_card(c) for c in eligible_source.values()]
    draft["trace"]["retrieved_ids"] = list(eligible_source)
    draft["trace"]["verification_retrieval"] = state.get("retrieval_events", [])

    graph = v2_graph()
    has_graph_keys = bool(graph) and all(c.get("key") and "rdf_class" in c for c in eligible_source.values())
    draft["trace"]["graph_paths"] = (
        [
            dict(path, card_id=card["id"])
            for card in eligible_source.values()
            for path in retrieval.paths_for(card, graph, set())
        ]
        if has_graph_keys
        else []
    )

    reviewed_ids = {r["segment_id"] for r in rows}
    failed_ids = {r["segment_id"] for r in rows if v2.requires_repair(r)}
    accepted = {segment_key(s) for s in state["segments"] if s["segment_id"] in reviewed_ids - failed_ids}
    # The final text can contain only certified unchanged full segments or controlled templates.
    changed = bool(bad or unavailable or no_model or cross_conflict)
    status = "abstained" if draft["decision"] == "abstain" else "repaired" if changed else "unchanged"
    return event(
        state,
        "repair_or_abstain",
        status,
        f"미지지 주장 {len(bad)}개 · 검증된 사실 {len(good_exact)}개 · 위험 문구 삭제/보류",
        result=draft,
        ledger=rows,
        certified_segments=list(accepted),
        template_segments=static_templates,
        repaired=changed,
    )


def final_gate(state):
    draft = copy.deepcopy(state["result"])
    req = state["req"]
    source = state["source"]
    rows = state["ledger"]

    final_seg = v2.segments(draft)
    rebound = v2.bind_claims(v2.structured_ledger(draft), source, req, v2_graph())
    bad_facts = [r for r in rebound if r["status"] != "supported" or r["hard"]]

    certified = {tuple(x) for x in state.get("certified_segments", [])} | {
        tuple(x) for x in state.get("template_segments", [])
    }
    unverified = [
        s for s in final_seg
        if (s["structured"] or {}).get("kind") != "fact" and segment_key(s) not in certified
    ]
    retained_keys = {segment_key(s) for s in final_seg}
    used_segments = {s["segment_id"] for s in state["segments"] if segment_key(s) in retained_keys}
    for row in rows:
        if row["segment_id"] in used_segments and not row.get("original") and row["status"] == "supported":
            if not row.get("proofs") or not all(v2.proof_valid(row, e, source, req) for e in row["proofs"]):
                unverified.append(row)

    selected_ok = draft["decision"] == "abstain" or draft.get("selected") in {
        a.get("id") for a in draft.get("alternatives", [])
    }
    integrity_fail = bool(bad_facts or unverified or not selected_ok)
    if integrity_fail:
        good_ids = {r["source_claim_id"] for r in rebound if r["status"] == "supported" and not r["hard"]}
        draft["atomic_claims"] = [
            c for c in draft.get("atomic_claims", [])
            if c.get("kind") == "fact" and c["id"] in good_ids
        ]
        clear_proposal(draft, req, state["arm"])
        final_seg = v2.segments(draft)
        rebound = v2.bind_claims(v2.structured_ledger(draft), source, req, v2_graph())

    any_bad = [r for r in rows if v2.requires_repair(r)]
    bank_review = (
        state.get("review")
        if state.get("adjudication_ok") and not any_bad and draft["decision"] != "abstain"
        else None
    )
    gate = gate_bank_v2(bank_review, draft, source, state.get("opportunity"))

    source_facts = [r for r in rebound if r["status"] == "supported" and not r["hard"]]
    removed = [r["claim_id"] for r in any_bad]
    if integrity_fail:
        removed.extend(r["claim_id"] for r in bad_facts)

    issues = [
        {
            "claim_id": r["claim_id"],
            "section": r["section"],
            "reason": "원문·맥락 검증 불충족",
            "reason_codes": r["reason_codes"],
        }
        for r in any_bad
    ]
    if not state.get("extract_ok") or not state.get("adjudication_ok"):
        issues.append({
            "section": "verification",
            "reason": "검증 출력이 불완전하거나 사용할 수 없어 기획 문구를 보류",
            "reason_codes": ["verifier_output_invalid"],
        })
    if any(r.get("cross_conflict") for r in rows):
        issues.append({
            "section": "source_consistency",
            "reason": "동일 관측 범위의 직접 출처 값이 서로 달라 단일 결론 보류",
            "reason_codes": ["source_discrepancy"],
        })
    if integrity_fail:
        issues.append({
            "section": "final_output",
            "reason": "최종 재검증 실패로 안전한 사실/보류만 반환",
            "reason_codes": ["final_integrity_failed"],
        })

    # Store only a public ledger; no full model messages, source excerpts, or private reasoning.
    retained = {segment_key(s) for s in final_seg}
    retained_segment_ids = {s["segment_id"] for s in state["segments"] if segment_key(s) in retained}
    entries = [
        {k: r.get(k) for k in LEDGER_PUBLIC_FIELDS}
        | {"retained": not v2.requires_repair(r) and r["segment_id"] in retained_segment_ids}
        for r in rows
    ]

    status = (
        "unavailable" if state.get("verification_failed")
        else "abstained" if draft["decision"] == "abstain"
        else "partial" if issues or state.get("repaired")
        else "passed"
    )
    semantic_review = (
        "not_run" if state.get("no_model_abstain")
        else "unavailable" if state.get("verification_failed")
        else "completed"
    )
    narrative_facts = (
        0 if integrity_fail
        else sum(
            r["kind"] == "fact"
            and not r.get("original")
            and r["status"] == "supported"
            and r["segment_id"] in used_segments
            for r in rows
        )
    )
    all_rebound_ok = all(r["status"] == "supported" and not r["hard"] for r in rebound)
    final_reverified = bool(rebound) and not integrity_fail and all_rebound_ok

    verification = {
        "version": v2.VERSION,
        "status": status,
        "source_checks": "passed" if not bad_facts else "issues_found",
        "semantic_review": semantic_review,
        "checked_claim_count": sum(r["kind"] == "fact" for r in rows),
        "verified_claim_count": len(source_facts),
        "verified_narrative_fact_count": narrative_facts,
        "removed_claims": list(dict.fromkeys(removed)),
        "issues": issues,
        "claim_ledger": entries,
        "iterations": state.get("iteration", 0),
        "retrieval_count": state.get("retrieval_count", 0),
        "retrieval_events": state.get("retrieval_events", []),
        "verifier_calls": state.get("verifier_calls", 0),
        "history": state.get("history", []),
        "final_reverified": final_reverified,
        "final_integrity_safe": all_rebound_ok,
        "review_limits": {
            "max_iterations": state["config"].get("max_iterations", v2.MAX_ITERATIONS),
            "max_focused_queries": v2.MAX_RETRIEVALS,
            "max_verifier_calls": v2.MAX_VERIFIER_CALLS,
            "max_output_tokens_per_verifier_call": v2.MAX_OUT_TOKENS,
        },
        "bank_supported": gate["supported"],
        "bank": gate,
    }
    node_status = "passed" if final_reverified and not integrity_fail else "abstained"
    return event(
        state,
        "reverify_final",
        node_status,
        f"최종 원문 사실 {len(source_facts)}개 · 유지 문구/템플릿 및 선택 대안 재검증",
        result=draft,
        verification=verification,
    )


def finalize_node(state):
    draft = copy.deepcopy(state["result"])
    verification = state["verification"]
    op = state.get("opportunity")
    draft["verification"] = verification
    if state["req"]["mode"] == "discovery":
        draft["mode"] = "discovery"
        draft["planning_document"] = make_document(draft, op, verification) if op else None
    draft["telemetry"]["latencies_s"]["total"] = round(time.monotonic() - state["started"], 3)
    if state.get("config", {}).get("trace_metrics"):
        draft["telemetry"]["trace"] = service.trace_metrics(
            state["arm"], state["req"], draft["telemetry"], draft["decision"]
        )
    detail = "검증된 출처·한계·실험 계획 포함; 기획 가설과 직접 관측 분리"
    update = event(state, "finalize", "ok" if draft["decision"] != "abstain" else "abstain", detail, result=draft)
    draft["workflow_trace"] = update["workflow_trace"]
    return update


def build_workflow(*, verify_only=False):
    from langgraph.graph import END, START, StateGraph

    graph = StateGraph(WorkflowState)
    nodes = (
        ("validate_input", validate_v2),
        ("discover_sources", retrieve_node),
        ("plan_service", plan_node),
        ("extract_claims", extract_v2),
        ("bind_evidence", bind_v2),
        ("adjudicate_claims", adjudicate_v2),
        ("targeted_retrieval", retrieve_counterevidence),
        ("repair_or_abstain", repair_v2),
        ("reverify_final", final_gate),
        ("finalize", finalize_node),
    )
    for name, fn in nodes:
        graph.add_node(name, fn)

    graph.add_edge(START, "extract_claims" if verify_only else "validate_input")
    if not verify_only:
        graph.add_edge("validate_input", "discover_sources")
        graph.add_edge("discover_sources", "plan_service")
        graph.add_edge("plan_service", "extract_claims")

    graph.add_edge("extract_claims", "bind_evidence")
    graph.add_edge("bind_evidence", "adjudicate_claims")
    graph.add_conditional_edges(
        "adjudicate_claims",
        after_adjudicate,
        {"targeted_retrieval": "targeted_retrieval", "repair_or_abstain": "repair_or_abstain"},
    )
    graph.add_edge("targeted_retrieval", "bind_evidence")
    graph.add_edge("repair_or_abstain", "reverify_final")
    graph.add_edge("reverify_final", "finalize")
    graph.add_edge("finalize", END)
    return graph.compile()


def run_workflow(request, *, config=None, on_step=None):
    from langsmith import tracing_context

    if not isinstance(request, dict):
        raise ValueError("요청 데이터는 객체여야 합니다.")
    if set(config or {}) - {"trace_metrics", "max_iterations"}:
        raise ValueError("알 수 없는 실행 설정입니다.")

    initial = {
        "request": request,
        "arm": service.PRODUCTION_ARM,
        "config": config or {},
        "workflow_trace": [],
        "started": time.monotonic(),
    }
    compiled = build_workflow()
    with tracing_context(enabled=False):
        if on_step is None:
            state = compiled.invoke(initial, config={"recursion_limit": 24})
            return state["result"]

        final_result = None
        for update in compiled.stream(initial, config={"recursion_limit": 24}, stream_mode="updates"):
            for node_name, patch in update.items():
                if not isinstance(patch, dict):
                    continue
                if "result" in patch:
                    final_result = patch["result"]
                trace = patch.get("workflow_trace") or []
                latest = trace[-1] if trace else {"node": node_name, "status": "ok", "detail": ""}
                on_step(latest.get("node", node_name), latest.get("status", "ok"), latest.get("detail", ""))
        return final_result


def verify_existing(result, req, *, config=None):
    """Verification-only entry for controlled same-draft tests. No new planning call."""
    from langsmith import tracing_context

    cfg = config or {}
    if set(cfg) - {"max_iterations", "trace_metrics"}:
        raise ValueError("알 수 없는 검증 설정입니다.")

    initial = {
        "req": req,
        "request": req,
        "arm": service.PRODUCTION_ARM,
        "config": {"trace_metrics": False, "max_iterations": _clamp_iterations(cfg)},
        "result": copy.deepcopy(result),
        "opportunity": None,
        "workflow_trace": [],
        "started": time.monotonic(),
    }
    with tracing_context(enabled=False):
        state = build_workflow(verify_only=True).invoke(initial, config={"recursion_limit": 24})
    return state["result"]


__all__ = [
    "PlanningState",
    "V2State",
    "WorkflowState",
    "build_workflow",
    "gate_bank",
    "gate_bank_v2",
    "make_document",
    "normalized_bank",
    "re_bank",
    "read_cards",
    "run_workflow",
    "v2_graph",
    "verify_existing",
]
