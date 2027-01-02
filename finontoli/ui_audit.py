"""HTML verification audit, iteration trace, and LangGraph workflow panels."""
from .formatting import (
    AUDIT_REASON,
    AUDIT_STATUS,
    audit_text,
    badge,
    bullets,
    e,
    label,
    seq,
)

CLAIM_KIND_LABELS = {
    "fact": "사실 주장",
    "hypothesis": "기획 가설",
    "missing": "근거 공백",
    "unknown": "미확인 진술",
    "proposal": "제안",
}
GRAPH_STATUS_LABELS = {
    "row_bound": "근거 행과 온톨로지 연결 확인",
    "table_only": "테이블 연결 (개별 사실 증명 아님)",
    "no_asserted_binding": "확인된 사실 관계 없음",
    "not_checked": "검토되지 않음",
}
CLAIM_META_FIELDS = (
    ("subject", "측정 대상"),
    ("scope", "관측 범위"),
    ("period", "관측 시점"),
    ("metric", "지표"),
    ("field", "원문 필드"),
    ("value", "검증 값"),
    ("unit", "단위"),
    ("graph_status", "온톨로지 관계 확인"),
)
ITERATION_FIELDS = (
    ("status", "상태"),
    ("reason", "수행 사유"),
    ("claim_id", "대상 주장"),
    ("target_claim_ids", "검토 대상 주장"),
    ("candidates", "검색 후보 수"),
    ("query", "재검색 질의"),
    ("queries", "재검색 질의"),
    ("retrieval_count", "추가 조회 수"),
    ("repaired_claim_ids", "수정된 주장"),
    ("dropped_claim_ids", "제외된 주장"),
    ("unresolved_claim_ids", "미해결 주장"),
    ("reverified", "재검증"),
)
NODE_NAMES = {
    "extract_claims": "원자 주장 추출",
    "bind_evidence": "원문·시점·범위 대조",
    "adjudicate_claims": "독립 의미 검증",
    "targeted_retrieval": "문제 주장 대상 재검색",
    "repair_or_abstain": "검증 실패 항목 수정·제외",
    "reverify_final": "최종 문구 및 근거 재검증",
    "decompose_claims": "원자 주장 분해",
    "deterministic_check": "원문·범위·시점 검증",
    "semantic_adjudicate": "의미 독립 판정",
    "targeted_retrieve": "문제 주장 대상 재검색",
    "repair": "근거 기반 수정·삭제",
    "reverify": "수정안 재검증",
    "final_gate": "최종 적격 판정",
    "validate_input": "입력·기준일 확인",
    "discover_sources": "근거 신호 탐색",
    "plan_service": "서비스 기획",
    "verify_evidence": "원문·의미 독립 검증",
    "revise_or_abstain": "수정 또는 보류",
    "detect_intent": "의도 확인",
    "route": "경로 선택",
    "discovery": "기회 탐색",
    "retrieve": "근거 검색",
    "plan": "기획안 작성",
    "draft": "초안 작성",
    "generate": "기획안 생성",
    "verify": "근거 검증",
    "verifier": "검증 에이전트",
    "revise": "검토 후 수정",
    "publish": "결과 확정",
    "finalize": "결과 정리",
}
STATUS_LABELS = {
    "issues": "문제 발견",
    "repaired": "수정 완료",
    "unchanged": "수정 없음",
    "abstained": "보류",
    "unavailable": "검증 미완료",
    "insufficient": "근거 부족",
    "propose": "제안",
    "ok": "완료",
    "passed": "통과",
    "pass": "통과",
    "warning": "조건부",
    "filtered": "일부 제외",
    "failed": "실패",
    "revised": "수정",
    "abstain": "보류",
    "complete": "완료",
    "completed": "완료",
    "verified": "검증 통과",
    "partial": "조건부",
}
SEMANTIC_REVIEW_LABELS = {
    "completed": "독립 의미 검증 완료",
    "not_run": "독립 의미 검증 미실행",
    "unavailable": "독립 의미 검증 미완료",
}
LIMIT_LABELS = {
    "max_iterations": "최대 반복",
    "max_focused_queries": "최대 재검색",
    "max_verifier_calls": "최대 검증 호출",
    "max_output_tokens_per_verifier_call": "호출당 출력 토큰 상한",
}
SCOPE_ERROR_CODES = frozenset({"wrong_subject", "wrong_scope", "wrong_period", "future_source"})


def audit_links(items, card_ids):
    parts = []
    for key in seq(items):
        if not isinstance(key, str):
            continue
        shown = e(audit_text(key))
        if key in card_ids:
            parts.append(f'<a class="cite" href="#e-{card_ids[key]}">{shown}</a>')
        else:
            parts.append(badge(f"{audit_text(key)} · 표시 카드 없음"))
    return " ".join(parts)


def claim_audit_panel(verification, card_ids):
    ledger = verification.get("claim_ledger")
    if not isinstance(ledger, list):
        return ""
    entries = [item for item in ledger if isinstance(item, dict)]

    counts = []
    for code, (title, css) in AUDIT_STATUS.items():
        total = sum(item.get("status") == code for item in entries)
        if total:
            counts.append(f'<div class="audit-stat {css}"><b>{total}</b><small>{e(title)}</small></div>')
    scope_count = sum(bool(set(seq(c.get("reason_codes"))) & SCOPE_ERROR_CODES) for c in entries)
    if scope_count:
        counts.append(f'<div class="audit-stat audit-warn"><b>{scope_count}</b><small>범위·시점 오류 (중복)</small></div>')

    groups = {"needs": [], "supported": [], "other": []}
    removed = {str(k) for k in seq(verification.get("removed_claims")) if isinstance(k, str)}

    for claim in entries:
        code = claim.get("status")
        name, color = AUDIT_STATUS.get(code, ("판정 미확인", "audit-neutral"))
        cid = audit_text(claim.get("claim_id") or claim.get("id"))
        kind = CLAIM_KIND_LABELS.get(claim.get("kind"), audit_text(claim.get("kind")))
        stmt = audit_text(claim.get("statement") or claim.get("text"))
        where = audit_text(claim.get("section"))

        reasons = [AUDIT_REASON.get(k, audit_text(k)) for k in seq(claim.get("reason_codes")) if isinstance(k, str)]
        why = claim.get("reason_detail")
        if isinstance(why, str) and why:
            reasons.append(audit_text(why))

        is_removed = claim.get("retained") is False or any(
            str(claim.get(k) or "") in removed for k in ("claim_id", "source_claim_id", "segment_id")
        )
        final_note = "최종안에서 제외" if is_removed else "최종안 유지" if claim.get("retained") is True else ""

        meta = []
        for field_key, heading in CLAIM_META_FIELDS:
            if field_key in claim and claim[field_key] not in (None, "", [], {}):
                val = claim[field_key]
                if field_key == "graph_status":
                    val = GRAPH_STATUS_LABELS.get(str(val), val)
                meta.append(f"<dt>{heading}</dt><dd>{e(audit_text(val))}</dd>")

        citations = audit_links(claim.get("evidence_ids"), card_ids)
        proofs = []
        for proof in seq(claim.get("proofs")):
            if not isinstance(proof, dict) or not proof.get("quote"):
                continue
            link = audit_links([str(proof.get("card_id", ""))], card_ids)
            proofs.append(f"<p><b>{e(audit_text(proof.get('field')))}</b> {e(audit_text(proof.get('quote')))} {link}</p>")
        quote_block = f"<details><summary>검증에 사용한 원문 인용</summary>{''.join(proofs)}</details>" if proofs else ""

        kind_badge = badge(kind) if kind != "미확인" else ""
        meta_html = f"<dl>{''.join(meta)}</dl>" if meta else ""
        reason_html = (
            f'<p class="audit-why"><b>판정 사유</b>\u3000{e(" · ".join(dict.fromkeys(reasons)))}</p>'
            if reasons
            else '<p class="muted">저장된 별도 사유 없음</p>'
        )
        tags_html = f'<div class="tags">{citations}</div>' if citations else ""

        group_key = "needs" if code in {"contradicted", "insufficient", "out_of_scope"} else "supported" if code == "supported" else "other"
        groups[group_key].append(
            f'<article class="audit-claim">'
            f'<div class="audit-top"><span class="cap">{e(cid)} · {e(where)}</span>'
            f"{badge(name, color)}{kind_badge}<small>{e(final_note)}</small></div>"
            f"<p>{e(stmt)}</p>{meta_html}{reason_html}{tags_html}{quote_block}</article>"
        )

    grouped = []
    for key, title in (
        ("needs", "상충·근거 불충분"),
        ("supported", "근거로 지지된 주장"),
        ("other", "가설·기타 평가 대상"),
    ):
        vals = groups[key]
        if vals:
            open_attr = "open" if key == "needs" else ""
            grouped.append(f"<details {open_attr}><summary>{title} ({len(vals)}건)</summary>{''.join(vals)}</details>")

    body = "".join(grouped) or '<p class="muted">기록된 주장 판정 없음</p>'
    return (
        f'<div id="claim-audit"><div class="audit-stats">{"".join(counts)}</div>'
        f'<details class="audit-ledger"><summary>주장별 독립 검증 장부 ({len(entries)}건)</summary>'
        '<p class="muted">범위·시점 오류에는 상충·불충분 판정이 포함될 수 있습니다. '
        "검토 과정의 모순이나 보류 항목이 최종 사실이라는 뜻이 아니며, 가설은 별도 표시합니다.</p>"
        f"{body}</details></div>"
    )


def audit_iteration_panel(verification, card_ids):
    records = seq(
        verification.get("retrieval_events")
        or verification.get("iteration_trace")
        or verification.get("retrieval_trace")
    )
    history = seq(verification.get("history"))
    if not records and not history:
        return ""

    results = []
    previous = {}
    for idx, cycle in enumerate(history, 1):
        if not isinstance(cycle, dict):
            continue
        claims = [c for c in seq(cycle.get("claims")) if isinstance(c, dict)]
        counts = " · ".join(
            f"{title} {sum(c.get('status') == code for c in claims)}건"
            for code, (title, _) in AUDIT_STATUS.items()
            if any(c.get("status") == code for c in claims)
        )
        changes = []
        for claim in claims:
            cid = claim.get("claim_id")
            if isinstance(cid, str) and cid in previous and previous[cid] != claim.get("status"):
                prev_label = AUDIT_STATUS.get(previous[cid], ("미확인", ""))[0]
                curr_label = AUDIT_STATUS.get(claim.get("status"), ("미확인", ""))[0]
                changes.append(f"{audit_text(cid)}: {prev_label} → {curr_label}")
        previous = {c["claim_id"]: c.get("status") for c in claims if isinstance(c.get("claim_id"), str)}
        change_html = (
            f"<details><summary>판정 변경 ({len(changes)}건)</summary>{bullets(changes)}</details>"
            if changes
            else ""
        )
        results.append(
            f'<div class="audit-claim">'
            f'<div class="cap">검증 판정 ROUND {e(audit_text(cycle.get("iteration", idx - 1)))}</div>'
            f'<p>{e(counts or "판정 없음")}</p>{change_html}</div>'
        )

    for idx, record in enumerate(records, 1):
        if not isinstance(record, dict):
            continue
        stage = record.get("iteration", record.get("round", idx))
        details = []
        for key, title in ITERATION_FIELDS:
            if key in record and record[key] not in (None, "", [], {}):
                val = record[key]
                if isinstance(val, bool):
                    val = "확인" if val else "미확인"
                details.append(f"<dt>{title}</dt><dd>{e(audit_text(val))}</dd>")
        links = audit_links(
            record.get("additional_evidence_ids")
            or record.get("retrieved_ids")
            or record.get("source_ids")
            or record.get("evidence_ids"),
            card_ids,
        )
        extra_html = f'<p><b>추가 근거</b></p><div class="tags">{links}</div>' if links else ""
        results.append(
            f'<div class="audit-claim"><div class="cap">ROUND {e(audit_text(stage))}</div>'
            f"<dl>{''.join(details)}</dl>{extra_html}</div>"
        )

    body = "".join(results) or '<p class="muted">기록된 추가 검증 사이클 없음</p>'
    return f"<details><summary>재검색 · 수정 · 재검증 기록</summary>{body}</details>"


def workflow_panel(data, card_ids=None):
    card_ids = card_ids or {}
    steps = seq(data.get("workflow_trace"))
    verification = data.get("verification")
    if not steps and not isinstance(verification, dict):
        return ""

    rows = []
    for idx, step in enumerate(steps, 1):
        if not isinstance(step, dict):
            continue
        raw_node = label(step.get("node"))
        raw_status = label(step.get("status"))
        detail = step.get("detail")
        detail_text = audit_text(detail) if isinstance(detail, (str, int, float)) else ""
        rows.append(
            f'<li><span class="cap">NODE {idx:02d}</span>'
            f'<b title="{e(raw_node)}">{e(NODE_NAMES.get(raw_node, raw_node))}</b>'
            f'{badge(STATUS_LABELS.get(raw_status, raw_status))}'
            f"<small>{e(detail_text)}</small></li>"
        )

    check = ""
    if isinstance(verification, dict):
        st = label(verification.get("status"))
        count = verification.get("checked_claim_count")
        removed = verification.get("removed_claims", [])
        removed_count = len(removed) if isinstance(removed, list) else removed
        check = (
            f"<p><b>검증 결과</b>\u3000{e(STATUS_LABELS.get(st, st))} · "
            f"확인한 사실 주장 {e(label(count))}개 · 제외 {e(label(removed_count))}개</p>"
        )
        issue_notes = []
        for issue in seq(verification.get("issues")):
            if not isinstance(issue, dict):
                continue
            who = audit_text(issue.get("claim_id") or issue.get("section"))
            reason = audit_text(issue.get("reason"))
            codes = [AUDIT_REASON.get(k, audit_text(k)) for k in seq(issue.get("reason_codes")) if isinstance(k, str)]
            suffix = f" ({' / '.join(codes)})" if codes else ""
            issue_notes.append(f"{who} · {reason}{suffix}")
        if issue_notes:
            check += f"<details><summary>확인할 사항</summary>{bullets(issue_notes)}</details>"

    version = verification.get("version") if isinstance(verification, dict) else None
    is_v2 = isinstance(verification, dict) and str(version or "").startswith("2")
    audit = ""
    if is_v2:
        metadata = []
        for key, caption in (
            ("verifier_calls", "독립 확인 호출"),
            ("retrieval_count", "추가 검색 수"),
            ("iterations", "검증 반복"),
        ):
            val = verification.get(key)
            if isinstance(val, list):
                val = len(val)
            if isinstance(val, int) and not isinstance(val, bool):
                metadata.append(badge(f"{caption} {val}회"))
        if isinstance(verification.get("final_reverified"), bool):
            reverified_text = (
                "최종 재검증 완료 · 유지 문구/원문 무결성"
                if verification["final_reverified"]
                else "최종 재검증 미확인"
            )
            metadata.append(badge(reverified_text))
        sem_label = SEMANTIC_REVIEW_LABELS.get(verification.get("semantic_review"))
        if sem_label:
            metadata.append(badge(sem_label))
        if metadata:
            check += f'<div class="tags">{"".join(metadata)}</div>'
        if isinstance(verification.get("final_reverified"), bool):
            check += (
                '<p class="muted">최종 재검증은 유지한 문구와 원문 근거의 무결성 검사입니다. '
                "초기 모든 주장을 지지하거나 독립 의미 검증의 성공을 보증하지 않습니다.</p>"
            )
        limits = verification.get("review_limits")
        if isinstance(limits, dict):
            bound = [
                f"{title}: {limits[key]}"
                for key, title in LIMIT_LABELS.items()
                if key in limits and isinstance(limits[key], int)
            ]
            if bound:
                check += f'<p class="muted">실행 상한 · {e(" / ".join(bound))}</p>'
        elif isinstance(limits, str):
            check += f'<p class="muted">{e(audit_text(limits))}</p>'
        check += (
            f'<p class="muted">최종 원문 대조 사실 {e(label(verification.get("verified_claim_count")))}개 · '
            f'장부 총 {len(seq(verification.get("claim_ledger")))}개</p>'
        )
        audit = claim_audit_panel(verification, card_ids) + audit_iteration_panel(verification, card_ids)
    else:
        check += '<p class="muted">검증 상세 기록 없음. 주장별 판정 장부나 재검색 반복 기록은 이 결과에 저장되지 않았습니다.</p>'

    ver_label = f"검증기 v{version}" if is_v2 else "상세 검증 기록 없음"
    nodes_html = f'<ol class="workflow">{"".join(rows)}</ol>'
    path_html = (
        f"<details><summary>실행된 노드 경로 ({len(rows)}단계)</summary>{nodes_html}</details>"
        if is_v2
        else f"<h3>실행된 노드 경로</h3>{nodes_html}"
    )
    return (
        f'<section id="workflow" class="panel report">'
        f'<div class="cap">AGENT / LANGGRAPH · {e(ver_label)}</div>'
        "<h2>에이전트 검증 기록</h2>"
        '<p class="muted">실제로 실행된 단계와 점검 결과입니다. 모델의 내부 추론이나 준법 인증이 아닙니다.</p>'
        f"{check}{audit}{path_html}</section>"
    )
