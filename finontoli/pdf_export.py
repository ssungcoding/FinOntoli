"""Local, faithful PDF rendering for a completed FinOntoli planning document."""
from __future__ import annotations

from collections import OrderedDict
import io
import os
from pathlib import Path
from urllib.parse import urlsplit
from xml.sax.saxutils import escape, quoteattr

from .formatting import (
    DECISION_LABELS,
    audit_status_summary,
    option_details,
    redact_private_text,
    safe_url,
    seq,
)

# Explicit local font overrides support other OSes without bundling a proprietary font.
FONT = "FinOntoliKorean"

METRIC_ALIASES = {
    "source_text": "원문 내용",
    "description": "공개 사례 설명",
}
DIMENSION_LABELS = {
    "answer_raw": "응답",
    "choice_text": "선택지",
    "nonblank_answer_record_count": "유효 응답 분모",
    "denominator_answer_count": "유효 응답 분모",
    "population": "관측 모집단",
    "sample_n": "표본수",
    "denominator_scope": "분모 범위",
    "event_type": "공개 이벤트 유형",
}


def register_font():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfbase.ttfonts import TTFont

    if FONT in pdfmetrics.getRegisteredFontNames():
        return FONT
    paths = (
        os.environ.get("FINONTOLI_PDF_FONT"),
        "/System/Library/Fonts/Supplemental/AppleGothic.ttf",
        "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
        "C:/Windows/Fonts/malgun.ttf",
    )
    for path in paths:
        if path and Path(path).is_file():
            try:
                pdfmetrics.registerFont(TTFont(FONT, path))
                return FONT
            except Exception:
                continue
    fallback = "HYSMyeongJo-Medium"
    if fallback not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(UnicodeCIDFont(fallback))
    return fallback


def public_text(obj):
    # Render stored content as text, never as a link or markup authored by the model.
    return " ".join(redact_private_text(obj).replace("**", "").split())


def _build_styles(font, colors):
    from reportlab.lib.styles import ParagraphStyle

    ink, green, muted, gold = map(colors.HexColor, ("#142E2B", "#167268", "#60746F", "#8A5927"))
    return {
        "eyebrow": ParagraphStyle("eyebrow", fontName=font, fontSize=9.5, leading=14, textColor=green, spaceAfter=8),
        "title": ParagraphStyle("title", fontName=font, fontSize=27, leading=35, textColor=ink, wordWrap="CJK", spaceAfter=14),
        "heading": ParagraphStyle("heading", fontName=font, fontSize=13.5, leading=18, textColor=green, spaceBefore=7, spaceAfter=4, keepWithNext=True, wordWrap="CJK"),
        "sub": ParagraphStyle("sub", fontName=font, fontSize=10.7, leading=15, textColor=ink, spaceBefore=1, spaceAfter=3, keepWithNext=True, wordWrap="CJK"),
        "body": ParagraphStyle("body", fontName=font, fontSize=10.2, leading=14.6, textColor=ink, spaceAfter=4, wordWrap="CJK"),
        "small": ParagraphStyle("small", fontName=font, fontSize=9.1, leading=13.3, textColor=muted, spaceAfter=4, wordWrap="CJK"),
        "ref": ParagraphStyle("ref", fontName=font, fontSize=9.4, leading=13.6, textColor=ink, spaceAfter=4, wordWrap="CJK"),
        "note": ParagraphStyle("note", fontName=font, fontSize=9.6, leading=14, textColor=gold, spaceAfter=4, wordWrap="CJK"),
    }


def _reconciliation_warning(unknowns, cards, refs, nums):
    # A missing-value assertion may coexist with recovered factual rows in the saved output.
    # Show a neutral reconciliation warning rather than remove either actual generated statement.
    for unknown in seq(unknowns):
        if not isinstance(unknown, str) or "값" not in unknown or "없" not in unknown:
            continue
        norm_unknown = unknown.replace("이용 중 ", "")
        mentioned = [
            cards[cid].get("title")
            for cid in refs
            if cards[cid].get("title") and cards[cid]["title"].replace("이용 중 ", "") in norm_unknown
        ]
        if mentioned:
            mismatch = [
                f"[{nums[cid]:02d}] {public_text(claim.get('value'))}"
                for cid in refs
                if cards[cid].get("title") in mentioned
                for claim in refs[cid]
                if claim.get("metric") == "측정값"
            ]
            return (
                f"검수 메모: 값이 없다는 위 문구와 근거 장부의 측정값 {', '.join(mismatch)}이 함께 남아 있습니다. "
                "원문과 해당 문구의 불일치는 도입 전 확인 대상입니다."
            )
    return ""


def build_pdf(req, result):
    """Render one already generated result in memory; this path never invokes an agent."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    data = result.get("planning_document")
    if not isinstance(data, dict) or not data:
        raise ValueError("저장할 기획 문서가 없습니다.")

    font = register_font()
    muted = colors.HexColor("#60746F")
    line = colors.HexColor("#D6E2DE")
    pale = colors.HexColor("#F1F7F2")
    styles = _build_styles(font, colors)

    def p(obj, style="body"):
        return Paragraph(escape(public_text(obj)), styles[style])

    def raw(markup, style="body"):
        return Paragraph(markup, styles[style])

    def link(url):
        cleaned = safe_url(url)
        if not cleaned or any(ch in cleaned for ch in '<>"'):
            return ""
        host = escape(urlsplit(cleaned).hostname or "")
        return f"<link href={quoteattr(cleaned)} color='#167268'>원문 열기 · {host}</link>"

    def add_section(items, title, field_name):
        value = data.get(field_name)
        if value is None or value == "" or value == []:
            return
        items.append(p(title, "heading"))
        if isinstance(value, list):
            items.extend(p("• " + public_text(item)) for item in value)
        else:
            items.append(p(value))

    facts = [c for c in seq(result.get("atomic_claims")) if isinstance(c, dict) and c.get("kind") == "fact"]
    cards = {str(c.get("id")): c for c in seq(result.get("evidence_cards")) if isinstance(c, dict) and c.get("id")}
    refs = OrderedDict()
    for claim in facts:
        for cid in seq(claim.get("evidence_ids")):
            key = str(cid)
            if key in cards:
                refs.setdefault(key, []).append(claim)
    nums = {cid: idx for idx, cid in enumerate(refs, 1)}

    decision = DECISION_LABELS.get(result.get("decision"), "상태 미확인")
    as_of = req.get("as_of") or data.get("as_of") or result.get("as_of")
    project = public_text(data.get("service_name"))
    bank = (
        public_text(data.get("recommended_bank"))
        if data.get("bank_supported")
        else "업권 공통 (특정 은행 추천 근거 미확인)"
    )

    story = [p("FINANCIAL SERVICE PROPOSAL  /  01", "eyebrow"), p(project, "title")]
    banner = Table(
        [
            [p(f"기획 상태  |  {decision}", "sub"), p(f"자료 기준일  |  {as_of}", "sub")],
            [p(f"대상  |  {public_text(data.get('target_customer'))}", "small"), p(f"적용 범위  |  {bank}", "small")],
        ],
        colWidths=[235, 254],
    )
    banner.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), pale),
        ("BOX", (0, 0), (-1, -1), 0.7, line),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.extend([banner, Spacer(1, 10)])

    if result.get("abstention_reason"):
        story.append(p("보류 사유: " + public_text(result["abstention_reason"]), "note"))
    add_section(story, "01  |  기획 배경", "problem")
    add_section(story, "02  |  제안 기능", "proposed_functionality")
    add_section(story, "유지할 조건", "preserve_conditions")
    add_section(story, "변경할 내용", "implementation_changes")
    add_section(story, "03  |  서비스 선정 이유", "selection_reason")

    rationale = public_text(data.get("selection_reason"))
    selected_refs = [
        f"[{nums[cid]:02d}]"
        for cid in refs
        if cards[cid].get("measured_subject") and cards[cid]["measured_subject"] in rationale
    ]
    if selected_refs:
        story.append(p("관련 근거 장부: " + " ".join(selected_refs), "small"))
    add_section(story, "적용 범위 판단", "bank_rationale")

    alts = seq(data.get("alternatives"))
    if alts:
        story.append(p("검토한 대안", "heading"))
        for alt in alts:
            if not isinstance(alt, dict):
                continue
            prefix = "선정안" if alt.get("selected") else "비교안"
            story.append(p(f"{prefix}  |  {public_text(alt.get('title'))}", "sub"))
            for name, values in option_details(alt):
                story.extend(p(f"{name} · {public_text(val)}", "small") for val in values)
    add_section(story, "관측자료의 범위와 한계", "trend_limit")

    story.extend([PageBreak(), p("FINANCIAL SERVICE PROPOSAL  /  02", "eyebrow"), p("실행 및 성과 검증 계획", "title")])
    add_section(story, "실행 가능성", "feasibility")
    exp = data.get("experiment")
    if isinstance(exp, dict):
        story.append(p("04  |  실험 설계와 KPI", "heading"))
        exp_fields = (
            ("hypothesis", "가설"),
            ("method", "실험 방법"),
            ("kpi", "측정할 지표"),
            ("success_criterion", "후속 검증 기준 (실측 효과 아님)"),
        )
        for key, heading in exp_fields:
            if exp.get(key):
                story.extend((p(heading, "sub"), p(exp[key])))
    add_section(story, "05  |  준법 담당자 확인 사항", "regulatory_review")
    add_section(story, "주요 위험", "risks")
    add_section(story, "아직 확인할 수 없는 점", "unknowns")

    warning = _reconciliation_warning(data.get("unknowns"), cards, refs, nums)
    if warning:
        story.append(p(warning, "note"))

    story.extend([PageBreak(), p("FINANCIAL SERVICE PROPOSAL / SUPPORT", "eyebrow"), p("근거 장부", "title")])
    verification = result.get("verification") or {}
    is_v2 = str(verification.get("version", "")).startswith("2")
    checked_count = verification.get("checked_claim_count", len(facts))
    story.append(p(
        f"{'검토 사실 주장' if is_v2 else '원문 대조 주장'} {checked_count}개 · "
        f"최종 사실 {len(facts)}개 · 인용 근거 {len(refs)}개 (조회 근거 {len(cards)}개)",
        "sub",
    ))
    if is_v2:
        counts = audit_status_summary(verification.get("claim_ledger"))
        story.append(p(f"검증기 v{verification.get('version')} · 검토 장부 판정: {counts or '기록 없음'}", "small"))
        metrics = [
            f"{title} {verification[key]}회"
            for key, title in (("iterations", "검증 반복"), ("retrieval_count", "재검색"), ("verifier_calls", "검증기 호출"))
            if isinstance(verification.get(key), int)
        ]
        if isinstance(verification.get("final_reverified"), bool):
            reverified = "완료(유지 문구·원문 무결성)" if verification["final_reverified"] else "미확인"
            metrics.append(f"최종 재검증 {reverified}")
        if metrics:
            story.append(p(" · ".join(metrics), "small"))

    story.append(p(
        "아래는 실제 생성한 기획서의 확인된 사실입니다. 특정 상품 만족도, 고객 효과 또는 서비스 실제 운영을 증명하지는 않습니다. "
        "각 번호가 해당 근거의 관측 범위와 원문을 연결합니다.",
        "small",
    ))

    for card_id, claims in refs.items():
        card = cards[card_id]
        group = [p(f"[{nums[card_id]:02d}] {public_text(card.get('title'))}", "sub")]
        meta = (
            f"관측 대상: {public_text(card.get('measured_subject'))}  |  "
            f"시점: {public_text(card.get('observed_at'))}  |  {public_text(card.get('scope'))}"
        )
        group.append(p(meta, "small"))
        for claim in claims:
            # Use stored field values/conditions, not a new interpretive summary.
            metric = public_text(claim.get("metric") or claim.get("field"))
            dims = claim.get("dimensions") or {}
            conditions = " / ".join(
                f"{DIMENSION_LABELS[k]}: {public_text(val)}"
                for k, val in dims.items()
                if k in DIMENSION_LABELS
            )
            unit = public_text(claim.get("unit")) if claim.get("unit") else ""
            if unit == "percent":
                unit = "%"
            actual = public_text(claim.get("value")) if claim.get("value") is not None else public_text(claim.get("text"))
            fact_line = f"{public_text(claim.get('id'))} · {METRIC_ALIASES.get(metric, metric)} = {actual}"
            if unit:
                fact_line += f" {unit}"
            if conditions:
                fact_line += f"  [{conditions}]"
            group.append(p(fact_line, "ref"))
        group.append(p("해석 한계: " + public_text(card.get("limit")), "small"))
        uri = link(card.get("source_url"))
        if uri:
            group.append(raw(f"{uri} &nbsp; {escape('근거 ID: ' + public_text(card_id))}", "small"))
        else:
            group.append(p(f"근거 ID: {public_text(card_id)} / 원문 링크 미확인", "small"))
        group.append(Spacer(1, 8))
        story.append(KeepTogether(group))

    # The footer on every page identifies the artifact as a service-design proposal, not system/evaluation metrics.
    out = io.BytesIO()
    doc = SimpleDocTemplate(
        out,
        pagesize=A4,
        leftMargin=53,
        rightMargin=53,
        topMargin=54,
        bottomMargin=47,
        title=project,
        author="FinOntoli",
        subject="공공자료 근거 기반 금융 서비스 기획서",
    )

    def header_footer(canvas, document):
        width, height = A4
        canvas.setStrokeColor(line)
        canvas.line(53, height - 39, width - 53, height - 39)
        canvas.line(53, 37, width - 53, 37)
        canvas.setFont(font, 9)
        canvas.setFillColor(muted)
        canvas.drawString(53, height - 30, "FinOntoli  |  금융 서비스 기획서")
        canvas.drawString(53, 23, "기획 가설 · 직접적인 금융 조언 및 준법 판정 아님")
        canvas.drawRightString(width - 53, 23, f"{document.page:02d}")

    doc.build(story, onFirstPage=header_footer, onLaterPages=header_footer)
    return out.getvalue()
