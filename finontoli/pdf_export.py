"""Executive corporate-style Korean banking proposal PDF renderer."""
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
    export_document,
    format_display_value,
    format_metric_name,
    format_period,
    format_unit,
    option_details,
    redact_private_text,
    safe_url,
    seq,
    split_bullets,
    split_lead,
)

# Explicit local font overrides support other OSes without bundling a proprietary font.
FONT = "FinOntoliKorean"
FONT_BOLD = "FinOntoliKoreanBold"

DIMENSION_LABELS = {
    "answer_raw": "응답",
    "choice_text": "선택지",
    "nonblank_answer_record_count": "유효 응답 분모",
    "denominator_answer_count": "유효 응답 분모",
    "population": "관측 모집단",
    "sample_n": "표본수",
    "denominator_scope": "분모 범위",
    "event_type": "이벤트 유형",
    "deposit_term_months": "기간(개월)",
    "rate_type_name": "이자 방식",
    "accumulation_name": "적립 방식",
}


def register_font():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfbase.pdfmetrics import registerFontFamily
    from reportlab.pdfbase.ttfonts import TTFont

    if FONT in pdfmetrics.getRegisteredFontNames():
        return FONT
    regular_paths = (
        os.environ.get("FINONTOLI_PDF_FONT"),
        "/System/Library/Fonts/Supplemental/AppleGothic.ttf",
        "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
        "C:/Windows/Fonts/malgun.ttf",
    )
    bold_paths = (
        os.environ.get("FINONTOLI_PDF_FONT_BOLD"),
        "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf",
        "C:/Windows/Fonts/malgunbd.ttf",
    )
    registered = ""
    for path in regular_paths:
        if path and Path(path).is_file():
            try:
                pdfmetrics.registerFont(TTFont(FONT, path))
                registered = FONT
                break
            except Exception:
                continue
    if registered:
        bold_name = FONT
        for path in bold_paths:
            if path and Path(path).is_file():
                try:
                    pdfmetrics.registerFont(TTFont(FONT_BOLD, path))
                    bold_name = FONT_BOLD
                    break
                except Exception:
                    continue
        registerFontFamily(FONT, normal=FONT, bold=bold_name, italic=FONT, boldItalic=bold_name)
        return FONT

    fallback = "HYSMyeongJo-Medium"
    if fallback not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(UnicodeCIDFont(fallback))
    return fallback


def public_text(obj):
    # Render stored content as text, never as a link or markup authored by the model.
    return " ".join(redact_private_text(obj).replace("**", "").split())


def _clean_lines(value):
    """Preserve explicit bullet line breaks while redacting private paths, links, and secrets."""
    raw_items = value if isinstance(value, (list, tuple)) else [value] if value else []
    cleaned = []
    for item in raw_items:
        for line in split_bullets(item):
            safe_line = public_text(line)
            if safe_line:
                cleaned.append(safe_line)
    return cleaned


def _bullet_markup(value, bullet="▪ "):
    """Format items as crisp Korean corporate bullets with navy-highlighted [소제목] leads."""
    entries = _clean_lines(value)
    if not entries:
        return "—"
    lines = []
    for item in entries:
        lead, rest = split_lead(item)
        if lead:
            lines.append(f"{bullet}<font color='#1B365D'><b>[{escape(lead)}]</b></font> {escape(rest)}")
        else:
            lines.append(f"{bullet}{escape(rest)}")
    return "<br/>".join(lines)


def _build_styles(font, colors):
    from reportlab.lib.styles import ParagraphStyle

    navy = colors.HexColor("#1B365D")
    slate = colors.HexColor("#1E293B")
    muted = colors.HexColor("#52606D")
    amber = colors.HexColor("#8A4B08")
    return {
        "doc_type": ParagraphStyle("doc_type", fontName=font, fontSize=8.3, leading=11.5, textColor=muted, spaceAfter=2),
        "title": ParagraphStyle("title", fontName=font, fontSize=17.5, leading=23, textColor=navy, spaceAfter=5),
        "sec_head": ParagraphStyle("sec_head", fontName=font, fontSize=10.8, leading=14.8, textColor=navy),
        "sub": ParagraphStyle("sub", fontName=font, fontSize=9.2, leading=13, textColor=navy, spaceBefore=2, spaceAfter=2, keepWithNext=True),
        "body": ParagraphStyle("body", fontName=font, fontSize=9.0, leading=14.2, textColor=slate, spaceAfter=2),
        "small": ParagraphStyle("small", fontName=font, fontSize=8.0, leading=11.8, textColor=muted, spaceAfter=2),
        "th": ParagraphStyle("th", fontName=font, fontSize=8.4, leading=12.0, textColor=navy),
        "th_inv": ParagraphStyle("th_inv", fontName=font, fontSize=8.4, leading=12.0, textColor=colors.white),
        "td": ParagraphStyle("td", fontName=font, fontSize=8.6, leading=13.2, textColor=slate),
        "td_small": ParagraphStyle("td_small", fontName=font, fontSize=8.0, leading=12.2, textColor=slate),
        "step_head": ParagraphStyle("step_head", fontName=font, fontSize=8.2, leading=11.5, textColor=navy),
        "step_body": ParagraphStyle("step_body", fontName=font, fontSize=8.3, leading=12.4, textColor=slate),
        "note": ParagraphStyle("note", fontName=font, fontSize=8.4, leading=12.2, textColor=amber, spaceAfter=3),
    }


def _reconciliation_warning(unknowns, cards, refs, nums):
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
                f"※ 검수 비고: 미확인 문구와 별첨 근거 장부의 측정값 {', '.join(mismatch)} 간 불일치 여부를 착수 전 재확인 필요."
            )
    return ""


def _section_bar(title_text, styles, colors, width=505):
    from reportlab.platypus import Paragraph, Table, TableStyle

    navy = colors.HexColor("#1B365D")
    tint = colors.HexColor("#F1F5F9")
    bar = Table([[Paragraph(f"<b>{escape(title_text)}</b>", styles["sec_head"])]], colWidths=[width])
    bar.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), tint),
        ("LINEBEFORE", (0, 0), (0, -1), 3.2, navy),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return bar


def _fact_highlights(refs, cards, nums, limit=3):
    """Extract up to `limit` crisp 1-line evidence highlights for the Page 1 'Why' section."""
    items = []
    seen = set()
    for card_id, claims in refs.items():
        card = cards[card_id]
        subject = public_text(card.get("measured_subject"))
        period = format_period(card.get("observed_at"))
        for claim in claims:
            metric = format_metric_name(public_text(claim.get("metric") or claim.get("field")))
            unit = format_unit(public_text(claim.get("unit")) if claim.get("unit") else "")
            raw_actual = claim.get("value") if claim.get("value") is not None else claim.get("text")
            actual = format_display_value(public_text(raw_actual), max_len=70)
            key = (subject, metric, actual, unit)
            if key in seen or not actual:
                continue
            seen.add(key)
            val_str = f"{actual} {unit}".strip()
            items.append(
                f"▪ <font color='#1B365D'><b>[{nums[card_id]:02d} · {escape(subject)}]</b></font> "
                f"{escape(metric)} = {escape(val_str)} <font color='#64748B'>({escape(period)})</font>"
            )
            break
        if len(items) >= limit:
            break
    return items


def _step_cards(steps, styles, colors, width=505):
    """Render 2-4 process steps as a horizontal executive process flow strip."""
    from reportlab.platypus import Paragraph, Table, TableStyle

    navy = colors.HexColor("#1B365D")
    border = colors.HexColor("#CBD5E1")
    head_bg = colors.HexColor("#E8EEF5")
    count = len(steps)
    col_w = width / count
    headers = []
    bodies = []
    for idx, line in enumerate(steps, 1):
        lead, rest = split_lead(line)
        title = lead if lead else f"STEP {idx:02d}"
        if not any(tag in title.upper() for tag in ("STEP", "단계")):
            title = f"STEP {idx:02d} · {title}"
        headers.append(Paragraph(f"<b>{escape(title)}</b>", styles["step_head"]))
        bodies.append(Paragraph(escape(rest), styles["step_body"]))

    tbl = Table([headers, bodies], colWidths=[col_w] * count)
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), head_bg),
        ("BACKGROUND", (0, 1), (-1, 1), colors.white),
        ("LINEABOVE", (0, 0), (-1, 0), 1.4, navy),
        ("BOX", (0, 0), (-1, -1), 0.5, border),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, border),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return tbl


def build_pdf(req, result):
    """Render one already generated result in memory; this path never invokes an agent."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    data = export_document(req, result)
    if not isinstance(data, dict) or not data:
        raise ValueError("저장할 기획 문서가 없습니다.")

    font = register_font()
    navy = colors.HexColor("#1B365D")
    accent_blue = colors.HexColor("#0F4C81")
    slate = colors.HexColor("#334155")
    muted = colors.HexColor("#64748B")
    border = colors.HexColor("#CBD5E1")
    light_bg = colors.HexColor("#F8FAFC")
    header_bg = colors.HexColor("#E8EEF5")
    accent_bg = colors.HexColor("#F0F6FC")
    styles = _build_styles(font, colors)
    W = 505  # A4(595) - 45*2 margins

    def p(obj, style="body"):
        return Paragraph(escape(public_text(obj)), styles[style])

    def raw(markup, style="td"):
        return Paragraph(markup, styles[style])

    def link(url, label_text="원문"):
        cleaned = safe_url(url)
        if not cleaned or any(ch in cleaned for ch in '<>"'):
            return ""
        host = escape(urlsplit(cleaned).hostname or "")
        return f"<link href={quoteattr(cleaned)} color='#1B365D'>{label_text} ({host})</link>"

    facts = [c for c in seq(result.get("atomic_claims")) if isinstance(c, dict) and c.get("kind") == "fact"]
    cards = {str(c.get("id")): c for c in seq(result.get("evidence_cards")) if isinstance(c, dict) and c.get("id")}
    refs = OrderedDict()
    for claim in facts:
        for cid in seq(claim.get("evidence_ids")):
            key = str(cid)
            if key in cards:
                refs.setdefault(key, []).append(claim)
    nums = {cid: idx for idx, cid in enumerate(refs, 1)}

    mode = (req or {}).get("mode") or result.get("mode") or "new"
    mode_tag = {"new": "신규 기획", "redesign": "서비스 개선", "discovery": "기회 발굴"}.get(mode, "서비스 기획")
    decision = DECISION_LABELS.get(result.get("decision"), "상태 미확인")
    as_of = req.get("as_of") or data.get("as_of") or result.get("as_of")
    project = public_text(data.get("service_name"))
    bank = (
        public_text(data.get("recommended_bank"))
        if data.get("bank_supported")
        else "업권 공통 (개별 은행 직접 근거 미확인)"
    )

    # =========================================================================
    # PAGE 1: 핵심 기획 제안서 (1. 왜 기획했는가 · 2. 무엇을 기획하는가 · 3. 기대 효과)
    # =========================================================================
    story = []

    top_bar = Table(
        [[
            Paragraph(f"금융 서비스 기획 제안서  |  {escape(mode_tag)}", styles["doc_type"]),
            Paragraph(f"기준일: {escape(str(as_of))}  |  검토 상태: {escape(decision)}", styles["doc_type"]),
        ]],
        colWidths=[305, 200],
    )
    top_bar.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (-1, 0), 1.8, navy),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("ALIGN", (1, 0), (1, 0), "RIGHT"),
    ]))
    story.extend([top_bar, Spacer(1, 5), p(f"[{mode_tag}] {project}", "title")])

    meta_tbl = Table(
        [[
            p("타깃 고객", "th"),
            p(data.get("target_customer"), "td_small"),
            p("적용 범위", "th"),
            p(bank, "td_small"),
        ]],
        colWidths=[58, 205, 58, 184],
    )
    meta_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), header_bg),
        ("BACKGROUND", (2, 0), (2, -1), header_bg),
        ("BOX", (0, 0), (-1, -1), 0.7, navy),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, border),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.extend([meta_tbl, Spacer(1, 7)])

    if result.get("abstention_reason"):
        story.append(p("※ 보류 사유: " + public_text(result["abstention_reason"]), "note"))

    # --- 1. 왜 기획했는가 (추진 배경 및 핵심 근거) ---
    why_items = []
    if data.get("problem"):
        why_items.extend(_clean_lines(data["problem"]))
    if data.get("current_service"):
        why_items.append(f"현행 서비스: {public_text(data['current_service'])}")
    if data.get("change_hypothesis"):
        why_items.append(f"개선 가설: {public_text(data['change_hypothesis'])}")
    fact_lines = _fact_highlights(refs, cards, nums, limit=3)

    if why_items or fact_lines:
        story.extend([_section_bar("1. 추진 배경 및 문제 정의 (Why)", styles, colors, W), Spacer(1, 4)])
        why_rows = []
        if why_items:
            why_rows.append([raw(_bullet_markup(why_items), "body")])
        if fact_lines:
            why_rows.append([
                raw(
                    "<font color='#1B365D'><b>핵심 객관 근거 (별첨 원문 대조)</b></font><br/>"
                    + "<br/>".join(fact_lines),
                    "td_small",
                )
            ])
        why_tbl = Table(why_rows, colWidths=[W])
        why_style = [
            ("BOX", (0, 0), (-1, -1), 0.5, border),
            ("INNERGRID", (0, 0), (-1, -1), 0.4, border),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]
        if fact_lines:
            why_style.append(("BACKGROUND", (0, len(why_rows) - 1), (-1, len(why_rows) - 1), light_bg))
        why_tbl.setStyle(TableStyle(why_style))
        story.extend([why_tbl, Spacer(1, 7)])

    # --- 2. 무엇을 기획하는가 (이용 흐름 + 핵심 구현 사항 vs 유지 원칙) ---
    steps = _clean_lines(data.get("proposed_functionality"))
    pres = _clean_lines(data.get("preserve_conditions"))
    chgs = _clean_lines(data.get("implementation_changes"))
    if steps or pres or chgs:
        story.extend([_section_bar("2. 핵심 기획 내용 및 구현 방안 (What & How)", styles, colors, W), Spacer(1, 4)])
        if 2 <= len(steps) <= 4:
            story.extend([_step_cards(steps, styles, colors, W), Spacer(1, 5)])
        elif steps:
            story.extend([raw(_bullet_markup(steps), "body"), Spacer(1, 4)])
        if chgs or pres:
            spec_tbl = Table(
                [
                    [p("핵심 구현 사항 (To-Be)", "th_inv"), p("유지 원칙 · 준수 요건 (Preserve)", "th_inv")],
                    [raw(_bullet_markup(chgs), "td"), raw(_bullet_markup(pres), "td")],
                ],
                colWidths=[270, 235],
            )
            spec_tbl.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), navy),
                ("BOX", (0, 0), (-1, -1), 0.6, border),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, border),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]))
            story.extend([spec_tbl, Spacer(1, 7)])

    # --- 3. 기대 효과 (Expected Impact — 핵심 포인트 박스) ---
    exp = data.get("experiment") if isinstance(data.get("experiment"), dict) else {}
    impact_items = _clean_lines(data.get("expected_impact"))
    if not impact_items and exp.get("hypothesis"):
        impact_items = [f"핵심 기대 가설: {public_text(exp['hypothesis'])}"]
    if impact_items:
        impact_block = [
            _section_bar("3. 기대 효과 (Expected Impact)", styles, colors, W),
            Spacer(1, 4),
        ]
        impact_box = Table(
            [
                [raw(_bullet_markup(impact_items), "body")],
                [Paragraph("※ 기대 효과는 파일럿 검증 대상인 기획 가설이며, 본 개발 전 실측 KPI로 확인합니다.", styles["small"])],
            ],
            colWidths=[W],
        )
        impact_box.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), accent_bg),
            ("LINEBEFORE", (0, 0), (0, -1), 3.2, accent_blue),
            ("BOX", (0, 0), (-1, -1), 0.5, border),
            ("LEFTPADDING", (0, 0), (-1, -1), 9),
            ("RIGHTPADDING", (0, 0), (-1, -1), 9),
            ("TOPPADDING", (0, 0), (-1, 0), 6),
            ("BOTTOMPADDING", (0, 0), (-1, 0), 2),
            ("TOPPADDING", (0, 1), (-1, 1), 1),
            ("BOTTOMPADDING", (0, 1), (-1, 1), 5),
        ]))
        impact_block.append(impact_box)
        story.append(KeepTogether(impact_block))

    # =========================================================================
    # PAGE 2: 4. 대안 비교 및 선정 사유 · 5. 파일럿 검증 계획 및 사전 확인
    # =========================================================================
    story.append(PageBreak())

    alts = [a for a in seq(data.get("alternatives")) if isinstance(a, dict)]
    if alts:
        story.extend([_section_bar("4. 대안 비교 및 선정 사유", styles, colors, W), Spacer(1, 4)])
        if len(alts) == 2:
            left_alt, right_alt = alts[0], alts[1]

            def alt_header(alt, code):
                badge_txt = " [선정]" if alt.get("selected") else " [비교]"
                return f"{code}안{badge_txt}  {public_text(alt.get('title'))}"

            def alt_concept(alt):
                if alt.get("description"):
                    return _bullet_markup(alt["description"])
                ch = _clean_lines(alt.get("change"))
                return _bullet_markup(ch[:2]) if ch else "—"

            cmp_rows = [
                [p("비교 항목", "th_inv"), p(alt_header(left_alt, "A"), "th_inv"), p(alt_header(right_alt, "B"), "th_inv")],
                [p("서비스 흐름", "th"), raw(alt_concept(left_alt), "td_small"), raw(alt_concept(right_alt), "td_small")],
                [p("주요 구현 사항", "th"), raw(_bullet_markup(left_alt.get("change")), "td_small"), raw(_bullet_markup(right_alt.get("change")), "td_small")],
                [p("유지 원칙", "th"), raw(_bullet_markup(left_alt.get("preserve")), "td_small"), raw(_bullet_markup(right_alt.get("preserve")), "td_small")],
                [p("한계 · 보완점", "th"), raw(_bullet_markup(left_alt.get("tradeoff") or "별도 확인"), "td_small"), raw(_bullet_markup(right_alt.get("tradeoff") or "별도 확인"), "td_small")],
            ]
            cmp_tbl = Table(cmp_rows, colWidths=[68, 218.5, 218.5], repeatRows=1)
            cmp_style = [
                ("BACKGROUND", (0, 0), (-1, 0), slate),
                ("BACKGROUND", (0, 1), (0, -1), light_bg),
                ("BOX", (0, 0), (-1, -1), 0.6, border),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, border),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
            if left_alt.get("selected"):
                cmp_style.extend([("BACKGROUND", (1, 0), (1, 0), navy), ("BACKGROUND", (1, 1), (1, -1), accent_bg)])
            elif right_alt.get("selected"):
                cmp_style.extend([("BACKGROUND", (2, 0), (2, 0), navy), ("BACKGROUND", (2, 1), (2, -1), accent_bg)])
            cmp_tbl.setStyle(TableStyle(cmp_style))
            story.append(cmp_tbl)
        else:
            for alt in alts:
                tag = "선정안" if alt.get("selected") else "비교안"
                story.append(p(f"▪ [{tag}] {public_text(alt.get('title'))}", "sub"))
                for name, vals in option_details(alt):
                    story.append(raw(f"<font color='#1B365D'><b>[{escape(name)}]</b></font> {_bullet_markup(vals, '')}", "td_small"))

        if data.get("selection_reason"):
            story.append(Spacer(1, 4))
            reason_box = Table([[raw(_bullet_markup(data["selection_reason"]), "td")]], colWidths=[W])
            reason_box.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), light_bg),
                ("LINEBEFORE", (0, 0), (0, -1), 2.5, navy),
                ("BOX", (0, 0), (-1, -1), 0.5, border),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]))
            story.append(reason_box)
        story.append(Spacer(1, 8))

    # --- 5. 파일럿 검증 계획 (KPI) 및 도입 전 사전 확인 ---
    has_exp = any(exp.get(k) for k in ("hypothesis", "method", "kpi", "success_criterion"))
    check_rows = []
    if data.get("feasibility"):
        feas_items = [x.strip() for x in str(data["feasibility"]).split(" / ") if x.strip()]
        check_rows.append([p("개발 · 연동", "th"), raw(_bullet_markup(feas_items), "td_small")])
    if data.get("regulatory_review"):
        check_rows.append([p("준법 · 약관", "th"), p(data["regulatory_review"], "td_small")])
    pre_checks = _clean_lines(data.get("unknowns"))
    if pre_checks:
        check_rows.append([p("선결 과제", "th"), raw(_bullet_markup(pre_checks), "td_small")])

    if has_exp or check_rows:
        story.extend([_section_bar("5. 파일럿 검증 계획 (KPI) 및 도입 전 사전 확인", styles, colors, W), Spacer(1, 4)])

    if has_exp:
        exp_fields = (
            ("hypothesis", "검증 가설"),
            ("method", "검증 방식"),
            ("kpi", "핵심 지표 (KPI)"),
            ("success_criterion", "본 개발 전환 기준"),
        )
        exp_rows = [[p("검증 항목", "th_inv"), p("세부 계획", "th_inv")]]
        exp_rows.extend(
            [p(heading, "th"), raw(_bullet_markup(exp[key]), "td_small")]
            for key, heading in exp_fields
            if exp.get(key)
        )
        exp_tbl = Table(exp_rows, colWidths=[92, W - 92], repeatRows=1)
        exp_tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), navy),
            ("BACKGROUND", (0, 1), (0, -1), light_bg),
            ("BOX", (0, 0), (-1, -1), 0.6, border),
            ("INNERGRID", (0, 0), (-1, -1), 0.4, border),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.extend([exp_tbl, Spacer(1, 6)])

    if check_rows:
        chk_tbl = Table(
            [[p("사전 확인 영역", "th_inv"), p("유관부서 확인 체크리스트", "th_inv")], *check_rows],
            colWidths=[92, W - 92],
            repeatRows=1,
        )
        chk_tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), slate),
            ("BACKGROUND", (0, 1), (0, -1), light_bg),
            ("BOX", (0, 0), (-1, -1), 0.6, border),
            ("INNERGRID", (0, 0), (-1, -1), 0.4, border),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.extend([chk_tbl, Spacer(1, 5)])

    warning = _reconciliation_warning(data.get("unknowns"), cards, refs, nums)
    if warning:
        story.append(p(warning, "note"))

    # =========================================================================
    # PAGE 3 (Appendix): 별첨. 원문 근거 일람 및 독립 검증 요약
    # =========================================================================
    story.append(PageBreak())
    story.extend([
        _section_bar("별첨. 원문 근거 일람 및 독립 검증 요약", styles, colors, W),
        Spacer(1, 4),
    ])

    verification = result.get("verification") or {}
    is_v2 = str(verification.get("version", "")).startswith("2")
    checked_count = verification.get("checked_claim_count", len(facts))
    ver_rows = [[
        p("검증 개요", "th"),
        p(
            f"{'검토 사실 주장' if is_v2 else '원문 대조 주장'} {checked_count}건 · "
            f"최종 원문 대조 사실 {len(facts)}건 · 인용 출처 {len(refs)}건 (조회 {len(cards)}건)",
            "td_small",
        ),
    ]]
    if is_v2:
        counts = audit_status_summary(verification.get("claim_ledger"))
        metrics = [
            f"{title} {verification[key]}회"
            for key, title in (("iterations", "반복"), ("retrieval_count", "재검색"), ("verifier_calls", "검증 호출"))
            if isinstance(verification.get(key), int)
        ]
        if isinstance(verification.get("final_reverified"), bool):
            metrics.append("최종 재검증 " + ("완료" if verification["final_reverified"] else "미확인"))
        ver_rows.append([
            p(f"검증기 v{verification.get('version')}", "th"),
            p(f"판정: {counts or '기록 없음'}" + (f"  |  {' · '.join(metrics)}" if metrics else ""), "td_small"),
        ])

    ver_tbl = Table(ver_rows, colWidths=[82, W - 82])
    ver_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), header_bg),
        ("BACKGROUND", (1, 0), (1, -1), light_bg),
        ("BOX", (0, 0), (-1, -1), 0.6, navy),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, border),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.extend([ver_tbl, Spacer(1, 6)])

    if refs:
        ev_rows = [[
            p("No.", "th_inv"),
            p("기관 · 자료명 / 시점", "th_inv"),
            p("원문 대조 확인 내용", "th_inv"),
            p("범위 한계 · 원문", "th_inv"),
        ]]
        for card_id, claims in refs.items():
            card = cards[card_id]
            period_str = format_period(card.get("observed_at"))
            source_cell = (
                f"<font color='#1B365D'><b>{escape(public_text(card.get('measured_subject')))}</b></font><br/>"
                f"{escape(public_text(card.get('title')))}<br/>"
                f"<font color='#52606D'>시점: {escape(period_str)} · {escape(public_text(card.get('scope')))}</font>"
            )
            claim_lines = []
            seen_claims = set()
            for claim in claims:
                metric = format_metric_name(public_text(claim.get("metric") or claim.get("field")))
                dims = claim.get("dimensions") or {}
                conditions = " / ".join(
                    f"{DIMENSION_LABELS[k]}: {public_text(val)}"
                    for k, val in dims.items()
                    if k in DIMENSION_LABELS
                )
                unit = format_unit(public_text(claim.get("unit")) if claim.get("unit") else "")
                raw_actual = claim.get("value") if claim.get("value") is not None else claim.get("text")
                actual = format_display_value(public_text(raw_actual), max_len=200)
                dedup_key = (metric, actual, unit, conditions)
                if dedup_key in seen_claims:
                    continue
                seen_claims.add(dedup_key)
                line_txt = f"{public_text(claim.get('id'))} · {metric} = {actual}"
                if unit:
                    line_txt += f" {unit}"
                if conditions:
                    line_txt += f" [{conditions}]"
                claim_lines.append("▪ " + escape(line_txt))

            limit_txt = escape(format_display_value(public_text(card.get("limit")), max_len=100))
            uri = link(card.get("source_url"), "공식 원문")
            ref_cell = f"{limit_txt}<br/>{uri}" if uri else f"{limit_txt}<br/>원문 링크 미확인"
            ev_rows.append([
                p(f"{nums[card_id]:02d}", "th"),
                raw(source_cell, "td_small"),
                raw("<br/>".join(claim_lines) or "—", "td_small"),
                raw(ref_cell, "td_small"),
            ])

        ev_tbl = Table(ev_rows, colWidths=[26, 130, 224, 125], repeatRows=1)
        ev_tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), navy),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, light_bg]),
            ("BOX", (0, 0), (-1, -1), 0.6, border),
            ("INNERGRID", (0, 0), (-1, -1), 0.4, border),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(ev_tbl)
    else:
        story.append(p("인용된 원문 근거가 없습니다.", "small"))

    story.extend([
        Spacer(1, 8),
        p(
            "※ 본 제안서는 공개 금융자료 스냅샷 기반의 사전 기획 검토안이며, 실제 출시 승인·투자 권유·법률 판단이나 실측 효과를 보증하지 않습니다.",
            "small",
        ),
    ])

    out = io.BytesIO()
    doc = SimpleDocTemplate(
        out,
        pagesize=A4,
        leftMargin=45,
        rightMargin=45,
        topMargin=46,
        bottomMargin=42,
        title=project,
        author="FinOntoli",
        subject="금융 서비스 기획 제안서",
    )

    def draw_footer(canvas, document):
        width, _ = A4
        canvas.setStrokeColor(border)
        canvas.line(45, 32, width - 45, 32)
        canvas.setFont(font, 8.0)
        canvas.setFillColor(muted)
        canvas.drawString(45, 20, "내부 검토용 기획 제안서 (법률·투자 자문 아님)")
        canvas.drawRightString(width - 45, 20, f"- {document.page} -")

    def later_pages(canvas, document):
        width, height = A4
        canvas.setStrokeColor(border)
        canvas.line(45, height - 34, width - 45, height - 34)
        canvas.setFont(font, 8.0)
        canvas.setFillColor(muted)
        canvas.drawString(45, height - 26, f"금융 서비스 기획 제안서  |  {project[:40]}")
        draw_footer(canvas, document)

    doc.build(story, onFirstPage=draw_footer, onLaterPages=later_pages)
    return out.getvalue()
