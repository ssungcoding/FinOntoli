"""Shared formatting, redaction, URL safety, and display labels for HTML, Markdown, and PDF."""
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
MARKDOWN_SPECIAL_RE = re.compile(r"([\\#\[\]!()<>*_~|{}])")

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


def bullets(values, absent="기록 없음"):
    items = seq(values)
    if not items:
        return f'<p class="muted">{e(absent)}</p>'
    return "<ul>" + "".join(f"<li>{e(label(item))}</li>" for item in items) + "</ul>"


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
