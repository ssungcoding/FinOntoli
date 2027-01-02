"""Shared formatting, redaction, URL safety, and display labels for HTML, Markdown, and PDF."""
from decimal import Decimal, InvalidOperation
from html import escape
from ipaddress import ip_address
import re
from urllib.parse import parse_qsl, urlsplit

FORBIDDEN_DISPLAY_HOSTS = (
    "localhost",
    "local",
    "internal",
    "notion.so",
    "notion.site",
    "notion.com",
    "drive.google.com",
    "docs.google.com",
    "drive.usercontent.google.com",
    "googleusercontent.com",
)
SENSITIVE_QUERY_KEY_RE = re.compile(
    r"(?i)(api.?key|service.?key|access.?token|secret|credential|auth.?key|signature)"
)
PRIVATE_LINK_OR_PATH_RE = re.compile(
    r"(?i)https?://\S+|file:/+\S+|/(?:Users|home|private|tmp)/\S+|[A-Za-z]:\\\S+"
)
PRIVATE_SECRET_RE = re.compile(
    r"(?i)\b(?:sk-|lsv2[_-])[\w-]{8,}|\b(?:api[_-]?key|secret|authorization)[=:]\s*\S+"
)
MARKDOWN_SPECIAL_RE = re.compile(r"([\\#\[\]!<>*_~|{}])")

DECISION_LABELS = {
    "propose": "제안",
    "partial": "조건부 제안",
    "abstain": "근거 부족으로 보류",
}
EXPERIMENT_FIELDS = (
    ("hypothesis", "가설"),
    ("method", "방법"),
    ("kpi", "측정 지표"),
    ("success_criterion", "판정 기준"),
)
AUDIT_STATUS = {
    "supported": ("근거 지지", "audit-good"),
    "contradicted": ("근거와 상충", "audit-bad"),
    "insufficient": ("근거 불충분", "audit-warn"),
    "out_of_scope": ("범위 밖", "audit-warn"),
    "hypothesis": ("검증할 가설", "audit-neutral"),
    "not_applicable": ("사실 검증 비대상", "audit-neutral"),
}
AUDIT_REASON = {
    "wrong_statement": "표시한 문장과 원문 재구성 불일치",
    "wrong_value": "원문 값 불일치",
    "wrong_unit": "단위 불일치",
    "wrong_period": "관측 시점 불일치",
    "wrong_subject": "측정 대상 불일치",
    "wrong_scope": "관측 범위 불일치",
    "wrong_quote": "인용 문구 불일치",
    "invalid_citation": "인용 ID 불일치",
    "future_source": "기준일 이후 자료",
    "source_provenance_missing": "출처 확인 실패",
    "unsupported_causality": "인과·효과를 뒷받침하는 근거 없음",
    "unknown_conflicts_known": "확인된 사실과 미확인 주장이 충돌",
    "unbound_claim": "사실 주장과 원문 근거 연결 없음",
    "reviewer_unavailable": "독립 검증기 이용 불가",
    "verifier_output_invalid": "검증 응답 형식 부적합",
    "model_contradiction": "독립 의미 검증에서 상충 확인",
    "model_insufficient": "독립 의미 검증에서 근거 부족 확인",
    "verified_exact": "원문 필드 일치",
    "supported_by_context": "관련 원문 맥락 지지",
    "qualification_only": "범위·한계 표시",
}


def e(value):
    return escape(str(value) if value is not None else "", quote=True)


def safe_url(value):
    raw = str(value)
    try:
        parsed = urlsplit(raw)
        host = (parsed.hostname or "").lower().rstrip(".")
        if any(SENSITIVE_QUERY_KEY_RE.search(k) for k, _ in parse_qsl(parsed.query)):
            return ""
        if (
            "." not in host
            or not re.fullmatch(r"[a-z]{2,63}", host.rsplit(".", 1)[-1])
            or not re.fullmatch(r"[a-z0-9.-]+", host)
            or any(host == blocked or host.endswith("." + blocked) for blocked in FORBIDDEN_DISPLAY_HOSTS)
        ):
            return ""
        try:
            ip_address(host)
            return ""
        except ValueError:
            pass
        if (
            parsed.scheme in {"http", "https"}
            and parsed.hostname
            and not parsed.username
            and not parsed.password
            and not any(ch.isspace() or ord(ch) < 32 for ch in raw)
            and "\\" not in raw
        ):
            return raw
    except ValueError:
        pass
    return ""


def label(value):
    if value is None or value in ("", [], {}):
        return "미확인"
    if isinstance(value, (list, tuple)):
        return " · ".join(label(x) for x in value)
    if isinstance(value, dict):
        return " / ".join(f"{k}: {label(v)}" for k, v in value.items() if v is not None)
    return str(value)


def seq(value):
    return value if isinstance(value, list) else []


def redact_private_text(obj):
    # Only structured record fields are displayed; strip local paths, raw links, and tokens.
    text = label(obj)
    text = PRIVATE_LINK_OR_PATH_RE.sub("[링크·경로 생략]", text)
    return PRIVATE_SECRET_RE.sub("[비공개]", text)


def audit_text(obj):
    return redact_private_text(obj)


def md_text(obj):
    """Plain text only: no embedded HTML, active image syntax, tokens, or local paths."""
    cleaned = " ".join(redact_private_text(obj).split())
    return MARKDOWN_SPECIAL_RE.sub(r"\\\1", cleaned)


def badge(text, css=""):
    return f'<span class="badge {css}">{e(text)}</span>'


def split_bullets(value):
    """Turn a list or newline-delimited bullet block into clean individual lines."""
    raw_items = value if isinstance(value, (list, tuple)) else [value] if value else []
    out = []
    for item in raw_items:
        for line in str(item or "").splitlines():
            cleaned = re.sub(r"^\s*(?:[-•▪▫▶▸·*]|\d+[.)])\s+", "", line).strip()
            if cleaned:
                out.append(cleaned)
    return out


def split_lead(text):
    """Split '소제목: 본문' into (lead, rest) when a concise Korean/English heading precedes ':'."""
    s = str(text or "").strip()
    match = re.match(r"^([^:：]{2,26})[:：]\s+(.+)$", s)
    if match:
        return match.group(1).strip(), match.group(2).strip()
    return "", s


def bullets(values, absent="기록 없음"):
    items = split_bullets(values) if isinstance(values, str) else seq(values)
    if not items:
        return f'<p class="muted">{e(absent)}</p>'
    rendered = []
    for item in items:
        lead, rest = split_lead(label(item))
        if lead:
            rendered.append(f"<li><b>{e(lead)}</b>: {e(rest)}</li>")
        else:
            rendered.append(f"<li>{e(rest)}</li>")
    return "<ul>" + "".join(rendered) + "</ul>"


def option_details(option):
    """The same verified field labels are used across report formats."""
    detail_fields = (
        ("description", "제안 기능"),
        ("tradeoff", "고려할 점"),
        ("preserve", "유지할 조건"),
        ("change", "변경할 내용"),
    )
    for field_name, heading in detail_fields:
        value = option.get(field_name)
        if value:
            yield heading, value if isinstance(value, list) else [value]


def audit_status_summary(ledger, sep=" / "):
    entries = [c for c in seq(ledger) if isinstance(c, dict)]
    parts = []
    for code, (title, _) in AUDIT_STATUS.items():
        count = sum(c.get("status") == code for c in entries)
        if count:
            parts.append(f"{title} {count}건")
    return sep.join(parts)


RAW_SCRAPE_PREFIX_RE = re.compile(r"(?:\*\*)?표\s+[A-Za-z0-9_-]+\s*\|\s*원문\s*표(?:\*\*)?\s*")
RAW_SCRAPE_META_RE = re.compile(
    r"(?:·\s*)?등록일\s+(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+[A-Za-z]{3}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2}\s+KST\s+\d{4}\s*(?:·\s*조회수\s*\d+\s*)?"
)
RAW_SCRAPE_SUFFIX_RE = re.compile(r"\s*첨부파일\s*$")
UNIT_DISPLAY_MAP = {
    "percent": "%",
    "point_out_of_5": "점(5점 만점)",
}
METRIC_DISPLAY_MAP = {
    "source_text": "원문 내용",
    "description": "공개 사례 설명",
    "interpretation": "해석 범위",
    "body": "공지 본문",
    "provision_text": "법령 조문",
    "reply_text": "법령해석 회신",
    "opinion_as_published": "고객 의견 내용",
    "headline": "사례 제목",
    "title": "공지 제목",
    "question": "FAQ 질문",
    "answer": "FAQ 답변",
    "event_type": "이벤트 유형",
    "accumulation_name": "적립 방식",
}
EVENT_DISPLAY_MAP = {
    "announced_temporary_interruption": "일시중단 공지",
    "service_discontinuation": "서비스 종료 공지",
    "sales_suspension": "판매 중단 공지",
}


def format_period(value):
    raw = str(value or "").strip()
    if re.fullmatch(r"\d{6}", raw):
        return f"{raw[:4]}.{raw[4:]}"
    return raw or "미확인"


def format_unit(unit):
    raw = str(unit or "").strip()
    return UNIT_DISPLAY_MAP.get(raw.lower(), raw)


def format_metric_name(name):
    raw = str(name or "").strip()
    return METRIC_DISPLAY_MAP.get(raw, raw)


def format_display_value(value, *, max_len=260):
    """Clean display-only formatting for evidence values (never mutates stored verification data)."""
    raw = str(value or "").strip()
    if not raw:
        return ""
    if re.fullmatch(r"[+-]?\d+\.\d{3,}", raw):
        try:
            rounded = f"{Decimal(raw):.2f}".rstrip("0").rstrip(".")
            return rounded
        except InvalidOperation:
            pass
    cleaned = RAW_SCRAPE_PREFIX_RE.sub("", raw)
    cleaned = RAW_SCRAPE_META_RE.sub("", cleaned)
    cleaned = RAW_SCRAPE_SUFFIX_RE.sub("", cleaned)
    cleaned = " ".join(cleaned.split())
    if len(cleaned) > max_len:
        return cleaned[: max_len - 1].rstrip() + "…"
    return cleaned


def clean_claim_display(text):
    """Polish rendered fact statement for readability without altering factual meaning."""
    s = str(text or "")
    s = RAW_SCRAPE_PREFIX_RE.sub("", s)
    s = RAW_SCRAPE_META_RE.sub("", s)
    s = RAW_SCRAPE_SUFFIX_RE.sub("", s)
    for raw_k, friendly in {**METRIC_DISPLAY_MAP, **EVENT_DISPLAY_MAP}.items():
        s = re.sub(rf"\b{re.escape(raw_k)}\b", friendly, s)
    s = re.sub(
        r"(?<![\d.])(\d+\.\d{3,})(?![\d.])",
        lambda m: f"{Decimal(m.group(1)):.2f}".rstrip("0").rstrip("."),
        s,
    )
    return " ".join(s.split())


def contextual_governance(data, *, selected=None, evidence_cards=None):
    """Derive crisp proposal-specific IT, compliance, and risk checklist items."""
    cards = [c for c in seq(evidence_cards or data.get("evidence_cards")) if isinstance(c, dict)]
    views = {c.get("view", "") for c in cards}
    selected = selected or {}
    changes = seq(selected.get("change"))
    tradeoff = str(selected.get("tradeoff") or "").strip()

    feasibility_parts = ["파일럿: 공시·안내 데이터 기반 프로토타입으로 즉시 검증 가능"]
    if changes:
        feasibility_parts.append(f"본 개발: 화면 변경 {len(changes)}건 및 기존 앱 인터페이스 연동 범위 산정 필요")
    if views & {"sem_product_rate_comparison", "sem_product_versions", "sem_product_channel"}:
        feasibility_parts.append("원장·공시: 실시간 금리·우대조건 공시 API 정합성 검증 필수")
    if views & {"sem_service_notices", "sem_service_lifecycle_events"}:
        feasibility_parts.append("관제 연동: 장애·중단 공지 발행 시스템 연계 확인")

    reg_items = []
    if views & {"sem_product_rate_comparison", "sem_product_versions", "sem_postal_product"}:
        reg_items.append("금소법 설명의무(기본·최고금리 오인 방지) 및 상품 광고 심의")
    if views & {"sem_legal_provisions", "sem_regulatory_design_review", "sem_regulatory_interpretations"}:
        reg_items.append("인용 조문 최신 시행본 및 유권해석 대조")
    if views & {"sem_complaint_observations", "sem_service_notices", "sem_service_lifecycle_events"}:
        reg_items.append("전자금융 약관 고지 요건 및 개인정보·마케팅 동의 분리")
    if not reg_items:
        reg_items.append("상품 약관·개인정보 처리·금소법 설명의무 검토")
    regulatory_review = " / ".join(reg_items) + " (최종 판정: 준법감시 부서)"

    risks = []
    if tradeoff:
        risks.append(f"설계·운영: {tradeoff}")
    if views & {"sem_product_rate_comparison", "sem_product_versions", "sem_service_notices"}:
        risks.append("공시 최신화: 스냅샷 이후 금리·우대조건 변동 가능 → 착수 전 최신 약관·공시 원문 대조")
    if views & {"sem_published_indicators", "sem_survey_answer_distribution", "sem_survey_choice_distribution"}:
        risks.append("모집단 차이: 공개 조사와 실제 은행 타깃 간 괴리 가능 → 파일럿 시 타깃 고객군 계층 검증")
    return " / ".join(feasibility_parts), regulatory_review, risks


def export_document(req, data):
    """Build a unified exportable planning document for discovery, new, and redesign results."""
    if not isinstance(data, dict):
        return None
    existing = data.get("planning_document")
    if isinstance(existing, dict) and existing:
        return existing

    mode = (req or {}).get("mode") or data.get("mode")
    decision = data.get("decision")
    if mode not in {"new", "redesign"} or decision not in {"propose", "partial", "abstain"}:
        return None
    if not data.get("summary") and not seq(data.get("alternatives")):
        return None

    alts = [alt for alt in seq(data.get("alternatives")) if isinstance(alt, dict)]
    selected_id = data.get("selected", "")
    selected = next((a for a in alts if a.get("id") == selected_id), alts[0] if alts else {})
    default_title = (
        "추가 근거 확보 후 기획 보류"
        if decision == "abstain"
        else "기존 금융 서비스 개선안" if mode == "redesign"
        else "신규 금융 서비스 기획안"
    )
    persona = str((req or {}).get("persona") or "가상 개인금융 서비스 고객").strip()
    if "가상" not in persona:
        persona = f"{persona} (가상)"

    missing_claims = [
        c["text"]
        for c in seq(data.get("atomic_claims"))
        if isinstance(c, dict) and c.get("kind") == "missing" and c.get("text")
    ]
    formatted_alts = [
        {k: alt[k] for k in ("title", "description", "tradeoff", "preserve", "change") if alt.get(k)}
        | {"selected": alt.get("id") == selected_id}
        for alt in alts
    ]
    feasibility, regulatory_review, risks = contextual_governance(
        data, selected=selected, evidence_cards=data.get("evidence_cards")
    )
    doc = {
        "service_name": selected.get("title") or default_title,
        "target_customer": persona,
        "recommended_bank": (req or {}).get("target_institution") or "업권 공통",
        "bank_supported": False,
        "bank_rationale": "요청 조건 기준의 기획안입니다. 특정 은행 적합성과 도입 효과는 별도 검증이 필요합니다.",
        "problem": data.get("summary", ""),
        "expected_impact": seq(data.get("expected_impact")),
        "proposed_functionality": selected.get("description", ""),
        "preserve_conditions": selected.get("preserve", []),
        "implementation_changes": selected.get("change", []),
        "alternatives": formatted_alts,
        "selection_reason": data.get("selection_reason", ""),
        "feasibility": feasibility,
        "regulatory_review": regulatory_review,
        "risks": risks,
        "experiment": data.get("experiment") if isinstance(data.get("experiment"), dict) else {},
        "unknowns": seq(data.get("limitations")) + missing_claims,
        "as_of": (req or {}).get("as_of") or data.get("as_of") or "",
        "decision": decision,
    }
    if mode == "redesign":
        if (req or {}).get("current_service"):
            doc["current_service"] = req["current_service"]
        if (req or {}).get("change_hypothesis"):
            doc["change_hypothesis"] = req["change_hypothesis"]
    return doc
