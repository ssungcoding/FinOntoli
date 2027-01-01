"""Local, faithful PDF rendering for a completed FinOntoli planning document."""
from __future__ import annotations

import io
import os
import re
from collections import OrderedDict
from pathlib import Path
from urllib.parse import urlsplit
from xml.sax.saxutils import escape, quoteattr

from .ui import AUDIT_STATUS, label, option_details, safe_url, seq

# Explicit local font overrides support other OSes without bundling a proprietary font.
FONT = "FinOntoliKorean"


def register_font():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    if FONT in pdfmetrics.getRegisteredFontNames():
        return FONT
    paths = [os.environ.get("FINONTOLI_PDF_FONT"), "/System/Library/Fonts/Supplemental/AppleGothic.ttf",
             "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
             "C:/Windows/Fonts/malgun.ttf"]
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
    text = label(obj)
    text = re.sub(r"(?i)https?://\S+|file:/+\S+|/(?:Users|home|private|tmp)/\S+|[A-Za-z]:\\\S+", "[링크·경로 생략]", text)
    text = re.sub(r"(?i)\b(?:sk-|lsv2_|lsv2-)[\w-]{8,}|\b(?:api[_-]?key|secret|authorization)[=:]\s*\S+", "[비공개]", text)
    return " ".join(text.replace("**", "").split())


def build_pdf(req, result):
    """Render one already generated result in memory; this path never invokes an agent."""
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, KeepTogether, PageBreak, Table, TableStyle
    data = result.get("planning_document")
    if not isinstance(data, dict) or not data:
        raise ValueError("저장할 기획 문서가 없습니다.")
    font = register_font()
    ink, green, muted, line = map(colors.HexColor, ("#142E2B","#167268","#60746F","#D6E2DE"))
    pale, gold = colors.HexColor("#F1F7F2"), colors.HexColor("#8A5927")
    styles = {
        "eyebrow": ParagraphStyle("eyebrow",fontName=font,fontSize=9.5,leading=14,textColor=green,spaceAfter=8),
        "title": ParagraphStyle("title",fontName=font,fontSize=27,leading=35,textColor=ink,wordWrap="CJK",spaceAfter=14),
        "heading": ParagraphStyle("heading",fontName=font,fontSize=13.5,leading=18,textColor=green,spaceBefore=7,spaceAfter=4,keepWithNext=True,wordWrap="CJK"),
        "sub": ParagraphStyle("sub",fontName=font,fontSize=10.7,leading=15,textColor=ink,spaceBefore=1,spaceAfter=3,keepWithNext=True,wordWrap="CJK"),
        "body": ParagraphStyle("body",fontName=font,fontSize=10.2,leading=14.6,textColor=ink,spaceAfter=4,wordWrap="CJK"),
        "small": ParagraphStyle("small",fontName=font,fontSize=9.1,leading=13.3,textColor=muted,spaceAfter=4,wordWrap="CJK"),
        "ref": ParagraphStyle("ref",fontName=font,fontSize=9.4,leading=13.6,textColor=ink,spaceAfter=4,wordWrap="CJK"),
        "note": ParagraphStyle("note",fontName=font,fontSize=9.6,leading=14,textColor=gold,spaceAfter=4,wordWrap="CJK"),
    }
    def p(obj, style="body"):
        return Paragraph(escape(public_text(obj)), styles[style])
    def raw(markup, style="body"):
        return Paragraph(markup, styles[style])
    def link(url):
        u=safe_url(url)
        if not u or any(x in u for x in '<>"'):
            return ""
        return "<link href="+quoteattr(u)+" color='#167268'>원문 열기 · "+escape(urlsplit(u).hostname or "")+"</link>"
    def section(items, name, field):
        value=data.get(field)
        if value is None or value=="" or value==[]:return
        items.append(p(name,"heading"))
        if isinstance(value,list):
            items.extend(p("• "+public_text(x)) for x in value)
        else:items.append(p(value))

    facts=[c for c in seq(result.get("atomic_claims")) if isinstance(c,dict) and c.get("kind")=="fact"]
    cards={str(c.get("id")):c for c in seq(result.get("evidence_cards")) if isinstance(c,dict) and c.get("id")}
    refs=OrderedDict()
    for c in facts:
        for id in seq(c.get("evidence_ids")):
            if str(id) in cards:refs.setdefault(str(id),[]).append(c)
    nums={id:i for i,id in enumerate(refs,1)}
    decision={"propose":"제안","partial":"조건부 제안","abstain":"근거 부족으로 보류"}.get(result.get("decision"),"상태 미확인")
    asof=req.get("as_of") or data.get("as_of") or result.get("as_of")
    project=public_text(data.get("service_name"))
    bank=public_text(data.get("recommended_bank")) if data.get("bank_supported") else "업권 공통 (특정 은행 추천 근거 미확인)"
    story=[p("FINANCIAL SERVICE PROPOSAL  /  01","eyebrow"),p(project,"title")]
    banner=Table([[p("기획 상태  |  "+decision,"sub"),p("자료 기준일  |  "+str(asof),"sub")],
                  [p("대상  |  "+public_text(data.get("target_customer")),"small"),p("적용 범위  |  "+bank,"small")]],
                 colWidths=[235,254])
    banner.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,-1),pale),("BOX",(0,0),(-1,-1),.7,line),
                                 ("VALIGN",(0,0),(-1,-1),"TOP"),("LEFTPADDING",(0,0),(-1,-1),12),
                                 ("RIGHTPADDING",(0,0),(-1,-1),12),("TOPPADDING",(0,0),(-1,-1),5)]))
    story += [banner,Spacer(1,10)]
    if result.get("abstention_reason"):story.append(p("보류 사유: "+public_text(result["abstention_reason"]),"note"))
    section(story,"01  |  기획 배경","problem")
    section(story,"02  |  제안 기능","proposed_functionality")
    section(story,"유지할 조건","preserve_conditions")
    section(story,"변경할 내용","implementation_changes")
    section(story,"03  |  서비스 선정 이유","selection_reason")
    rationale=public_text(data.get("selection_reason"))
    selected_refs=[f"[{nums[i]:02d}]" for i in refs if cards[i].get("measured_subject") and cards[i]["measured_subject"] in rationale]
    if selected_refs:story.append(p("관련 근거 장부: "+" ".join(selected_refs),"small"))
    section(story,"적용 범위 판단","bank_rationale")
    alts=seq(data.get("alternatives"))
    if alts:
        story.append(p("검토한 대안","heading"))
        for a in alts:
            if not isinstance(a,dict):continue
            title=("선정안" if a.get("selected") else "비교안")+"  |  "+public_text(a.get("title"))
            story.append(p(title,"sub"))
            for name,values in option_details(a):
                story.extend(p(name+" · "+public_text(value),"small") for value in values)
    section(story,"관측자료의 범위와 한계","trend_limit")

    story += [PageBreak(),p("FINANCIAL SERVICE PROPOSAL  /  02","eyebrow"),p("실행 및 성과 검증 계획","title")]
    section(story,"실행 가능성","feasibility")
    exp=data.get("experiment")
    if isinstance(exp,dict):
        story.append(p("04  |  실험 설계와 KPI","heading"))
        for k,title in (("hypothesis","가설"),("method","실험 방법"),("kpi","측정할 지표"),("success_criterion","후속 검증 기준 (실측 효과 아님)")):
            if exp.get(k):story.extend((p(title,"sub"),p(exp[k])))
    section(story,"05  |  준법 담당자 확인 사항","regulatory_review")
    section(story,"주요 위험","risks")
    section(story,"아직 확인할 수 없는 점","unknowns")
    # A missing-value assertion may coexist with recovered factual rows in the saved output.
    # Show a neutral reconciliation warning rather than remove either actual generated statement.
    for unknown in seq(data.get("unknowns")):
        if not isinstance(unknown,str) or "값" not in unknown or "없" not in unknown:continue
        mentioned=[cards[i].get("title") for i in refs if cards[i].get("title") and cards[i]["title"].replace("이용 중 ","") in unknown.replace("이용 중 ","")]
        if mentioned:
            mismatch=[f"[{nums[i]:02d}] "+public_text(c.get("value")) for i in refs if cards[i].get("title") in mentioned for c in refs[i] if c.get("metric")=="측정값"]
            story.append(p("검수 메모: 값이 없다는 위 문구와 근거 장부의 측정값 "+", ".join(mismatch)+"이 함께 남아 있습니다. 원문과 해당 문구의 불일치는 도입 전 확인 대상입니다.","note"))
            break

    story += [PageBreak(),p("FINANCIAL SERVICE PROPOSAL / SUPPORT","eyebrow"),p("근거 장부","title")]
    v=result.get("verification") or {}
    v2=str(v.get("version","")).startswith("2")
    story.append(p(f"{'검토 사실 주장' if v2 else '원문 대조 주장'} {v.get('checked_claim_count',len(facts))}개 · 최종 사실 {len(facts)}개 · 인용 근거 {len(refs)}개 (조회 근거 {len(cards)}개)","sub"))
    if v2:
        ledger=[c for c in seq(v.get("claim_ledger")) if isinstance(c,dict)]
        counts=" / ".join(title+" "+str(sum(c.get("status")==k for c in ledger))+"건" for k,(title,_) in AUDIT_STATUS.items() if any(c.get("status")==k for c in ledger))
        story.append(p("검증기 v"+str(v.get("version"))+" · 검토 장부 판정: "+(counts or "기록 없음"),"small"))
        metrics=[title+" "+str(v[key])+"회" for key,title in (("iterations","검증 반복"),("retrieval_count","재검색"),("verifier_calls","검증기 호출")) if isinstance(v.get(key),int)]
        if isinstance(v.get("final_reverified"),bool):metrics.append("최종 재검증 "+("완료(유지 문구·원문 무결성)" if v["final_reverified"] else "미확인"))
        if metrics:story.append(p(" · ".join(metrics),"small"))
    story.append(p("아래는 실제 생성한 기획서의 확인된 사실입니다. 특정 상품 만족도, 고객 효과 또는 서비스 실제 운영을 증명하지는 않습니다. 각 번호가 해당 근거의 관측 범위와 원문을 연결합니다.","small"))
    for id, claims in refs.items():
        card=cards[id]
        title=f"[{nums[id]:02d}] "+public_text(card.get("title"))
        group=[p(title,"sub")]
        meta="관측 대상: "+public_text(card.get("measured_subject"))+"  |  시점: "+public_text(card.get("observed_at"))+"  |  "+public_text(card.get("scope"))
        group.append(p(meta,"small"))
        for c in claims:
            # Use stored field values/conditions, not a new interpretive summary.
            metric=public_text(c.get("metric") or c.get("field"))
            aliases={"source_text":"원문 내용","description":"공개 사례 설명"}
            dims=c.get("dimensions") or {}
            dim_names={"answer_raw":"응답","choice_text":"선택지","nonblank_answer_record_count":"유효 응답 분모","denominator_answer_count":"유효 응답 분모","population":"관측 모집단","sample_n":"표본수","denominator_scope":"분모 범위","event_type":"공개 이벤트 유형"}
            conditions=" / ".join(dim_names.get(k,k)+": "+public_text(val) for k,val in dims.items() if k in dim_names)
            unit=public_text(c.get("unit")) if c.get("unit") else ""
            if unit=="percent":unit="%"
            actual=public_text(c.get("value")) if c.get("value") is not None else public_text(c.get("text"))
            fact=public_text(c.get("id"))+" · "+aliases.get(metric,metric)+" = "+actual+(" "+unit if unit else "")+("  ["+conditions+"]" if conditions else "")
            group.append(p(fact,"ref"))
        group.append(p("해석 한계: "+public_text(card.get("limit")),"small"))
        uri=link(card.get("source_url"))
        group.append(raw(uri+" &nbsp; "+escape("근거 ID: "+public_text(id)),"small") if uri else p("근거 ID: "+public_text(id)+" / 원문 링크 미확인","small"))
        group.append(Spacer(1,8))
        story.append(KeepTogether(group))

    # The footer on every page identifies the artifact as a service-design proposal, not system/evaluation metrics.
    out=io.BytesIO()
    doc=SimpleDocTemplate(out,pagesize=A4,leftMargin=53,rightMargin=53,topMargin=54,bottomMargin=47,
                          title=project,author="FinOntoli",subject="공공자료 근거 기반 금융 서비스 기획서")
    def header_footer(c,d):
        w,h=A4;c.setStrokeColor(line);c.line(53,h-39,w-53,h-39);c.line(53,37,w-53,37)
        c.setFont(font,9);c.setFillColor(muted);c.drawString(53,h-30,"FinOntoli  |  금융 서비스 기획서")
        c.drawString(53,23,"기획 가설 · 직접적인 금융 조언 및 준법 판정 아님")
        c.drawRightString(w-53,23,f"{d.page:02d}")
    doc.build(story,onFirstPage=header_footer,onLaterPages=header_footer)
    return out.getvalue()
