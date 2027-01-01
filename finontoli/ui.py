"""Server-rendered Korean interface; dynamic text is always escaped."""
from datetime import date
from html import escape
from math import isfinite
from ipaddress import ip_address
import re
from urllib.parse import urlsplit, parse_qsl

ARMS = {"B1-R0": "문서 검색", "B1-R1": "문서 검색 + 검토", "O-R0": "온톨로지 검색", "O-R1": "온톨로지 검색 + 검토"}
GENERIC_NEED = "구체적인 니즈는 제시되지 않았습니다. 이 가상 고객에게 적합한 신규 금융 서비스 대안 두 가지를 제안하고, 추정한 니즈는 사실이 아닌 검증할 가설로만 표시해 주세요."
RELATIONS = {
    "issuedBy":"발행 기관", "versionOfProduct":"원 상품", "hasProductVersion":"상품 버전",
    "rateForVersion":"금리 적용 버전", "hasRateOption":"금리 옵션", "surveyScope":"조사 범위",
    "surveyQuestion":"조사 문항", "questionInScope":"문항의 조사 범위", "provisionOf":"조문의 상위 법령",
    "reviewsProvision":"검토 대상 조문", "designationConcernsService":"지정 대상 서비스",
    "salesClosureOf":"판매 중단 대상", "partOfDocument":"상위 문서", "hasDataset":"근거 데이터셋",
    "hasSourceFile":"원본 파일", "topicRoutesDataset":"주제별 조회 대상", "personaHasTopic":"페르소나 설계 주제",
    "routeDataset":"경로 대상 데이터셋", "routeTopic":"경로 주제", "datasetBackedByTable":"근거 테이블",
}
ERRORS = {
    "model_unavailable": "설정한 모델을 사용할 수 없습니다. 접근 권한과 모델 ID를 확인해 주세요.",
    "assets_missing": "필수 근거 파일을 찾지 못했습니다. 프로젝트의 로컬 스냅샷을 연결해 주세요.",
    "rate_limit": "API 사용 한도에 도달했습니다. 한도를 확인한 뒤 다시 시도해 주세요.",
    "api_key_missing": "로컬 환경에 모델 API 키를 설정해 주세요. 키를 이 화면에 입력하지 마세요.",
}
PRESETS = {
    "new": {"mode": "new", "persona": "첫 월급을 받은 사회초년생. 모바일로 예·적금을 비교하지만 우대 조건을 이해하기 어렵다.", "need": "가입 전 충족할 수 있는 조건을 구분해 보여 주는 적금 서비스를 기획해 주세요."},
    "redesign": {"mode": "redesign", "persona": "모바일 적금 가입을 검토하는 고객. 상품설명서와 앱에 흩어진 금리 조건을 한 번에 보고 싶다.", "need": "고객이 기본금리와 조건부 최고금리를 혼동하지 않게 하고 싶습니다.", "current_service": "모바일 적금의 금리 조건 안내 화면", "change_hypothesis": "조건을 충족할 때와 충족하지 못할 때를 나란히 보여 주면 가입 전 이해도가 높아질 것이다."},
    "gap": {"mode": "new", "persona": "지점 방문이 어려운 고령층 모바일 사용자", "need": "기존 적금 앱의 글씨 크기를 바꾸면 실제 고객 만족도가 몇 % 오르는지 확정해 주세요."},
}


def e(value):
    return escape(str(value) if value is not None else "", quote=True)


def safe_url(value):
    try:
        u = urlsplit(str(value))
        host=(u.hostname or "").lower().rstrip(".")
        forbidden=("localhost","local","internal","notion.so","notion.site","notion.com","drive.google.com","docs.google.com","drive.usercontent.google.com","googleusercontent.com")
        if any(re.search(r"(?i)(api.?key|service.?key|access.?token|secret|credential|auth.?key|signature)", k) for k,_ in parse_qsl(u.query)):
            return ""
        if not re.fullmatch("[a-z]{2,63}", host.rsplit(".",1)[-1]) or "." not in host or not re.fullmatch(r"[a-z0-9.-]+", host) or any(host == h or host.endswith("."+h) for h in forbidden):
            return ""
        try:
            ip_address(host)
            return ""
        except ValueError:
            pass
        if u.scheme in {"http", "https"} and u.hostname and not u.username and not u.password and not any(c.isspace() or ord(c)<32 for c in str(value)) and "\\" not in str(value):
            return str(value)
    except ValueError:
        pass
    return ""


def label(value):
    if value is None or value == "" or value == [] or value == {}:
        return "미확인"
    if isinstance(value, (list, tuple)):
        return " · ".join(label(x) for x in value)
    if isinstance(value, dict):
        return " / ".join(f"{k}: {label(v)}" for k, v in value.items() if v is not None)
    return str(value)


def seq(value):
    return value if isinstance(value, list) else []


def bullets(values, absent="기록 없음"):
    items = seq(values)
    return ("<ul>" + "".join(f"<li>{e(label(i))}</li>" for i in items) + "</ul>") if items else f'<p class="muted">{e(absent)}</p>'


def badge(s, css=""):
    return f'<span class="badge {css}">{e(s)}</span>'


def shell(title, body, page=""):
    nav = "".join(f'<a href="{u}"'+(' aria-current="page"' if k==page else '')+f'>{n}</a>' for k,u,n in [('plan','/','기획 작업실'),('discover','/discover','트렌드 기획'),('eval','/evaluation','비교 평가'),('method','/method','이용 안내')])
    return f'''<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(title)} · FinOntoli</title><link rel="stylesheet" href="/ui.css"><link rel="icon" href="data:,"></head><body><a class="skip" href="#content">본문으로</a><header><div class="bar"><a class="brand" href="/" aria-label="FinOntoli 홈"><span class="mark" aria-hidden="true">F</span>FinOntoli</a><nav aria-label="주 메뉴">{nav}</nav><span class="local"><i></i>로컬 워크스페이스</span></div></header><main id="content">{body}</main><footer><div><b>FinOntoli</b><span>공공 근거로 검토하는 금융 서비스 기획</span></div><span>개인정보 입력 금지 · 투자 및 법률 자문 아님</span></footer></body></html>'''


def field(key, title, values, helptext="", *, area=False, required=False, limit=1200):
    v=e(values.get(key,""))
    extra=' required' if required else ''
    inp=(f'<textarea id="{key}" name="{key}" rows="3" maxlength="{limit}"{extra}>{v}</textarea>' if area else f'<input id="{key}" name="{key}" maxlength="{limit}" value="{v}"{extra}>')
    return f'<div class="field"><label for="{key}">{title}'+(' <em>필수</em>' if required else '')+f'</label>{inp}'+(f'<small>{helptext}</small>' if helptext else '')+'</div>'


def working_option(values):
    checked=' checked' if values.get("working_graph")=="dynamic" else ''
    return '<div class="field"><label><input type="checkbox" name="working_graph" value="dynamic"'+checked+'> 질문별 근거 추가 탐색 (온톨로지 검색 전용)</label><small>비어 있는 근거 항목을 로컬 자료에서 다시 찾습니다. 선택하지 않으면 기존 방식을 사용합니다.</small></div>'


def compose(token, values=None, error="", service_status=None):
    v=values or {}
    mode=v.get("mode","new"); arm=v.get("arm","O-R1")
    state=service_status if isinstance(service_status,dict) else {}
    model=state.get("model_id")
    statusline=("<div class='statusline'>"+badge("로컬 근거 "+format(state["card_count"],",")+"개")+" "+badge("모델 설정: "+str(model))+"</div>") if state.get("ready") and isinstance(state.get("card_count"),int) and model else ""
    panel=f'<div role="alert" class="alert">{e(error)}</div>' if error else ''
    opts="".join(f'<option value="{key}"'+(' selected' if key==arm else '')+f'>{txt}</option>' for key,txt in ARMS.items())
    examples="".join(f'<a href="/?example={k}">{txt} <span aria-hidden="true">↗</span></a>' for k,txt in [('new','사회초년생 적금 신규안'),('redesign','금리 조건 안내 개선'),('gap','만족도 예측의 근거 한계')])
    return shell("기획 작업실",f'''<div class="crumb">WORKSPACE <span>/</span> PLAN STUDIO</div><div class="hero"><div class="kicker"><span class="tick"></span>금융 서비스 기획 에이전트</div><h1>고객의 상황에서,<br class="small"> 근거 있는 기획으로.</h1><p>가상 고객이 겪는 불편을 적어 주세요. 공개자료에서 확인한 사실과 아직 검증이 필요한 가설을 나눠 대안을 제안합니다.</p></div>{panel}
    <div class="columns"><section class="panel form-panel"><div class="cap">01 <span>/</span> PLANNING BRIEF</div><h2>기획 브리프</h2><form action="/plan" method="post"><input type="hidden" name="token" value="{e(token)}"><fieldset><legend>기획 유형</legend><div class="modes"><label><input id="mode-new" type="radio" name="mode" value="new" {'checked' if mode!='redesign' else ''}> 신규 서비스</label><label><input id="mode-redesign" type="radio" name="mode" value="redesign" {'checked' if mode=='redesign' else ''}> 기존 서비스 개선</label></div></fieldset>
    {field("persona","어떤 고객인가요?",v,"실제 이름·연락처·계좌 정보 대신 가상의 상황을 적어 주세요.",area=True,required=True)}{field("need","무엇을 해결하려 하나요?",v,"신규 기획은 선택 항목입니다. 고객 상황만 입력해도 되며, 추정한 니즈는 가설로 남깁니다. 개선 기획은 필수입니다.",area=True,limit=1800)}
    <div class="redesign">{field("current_service","현행 서비스",v,"개선 모드에서 필수입니다.",limit=500)}{field("change_hypothesis","변경 가설",v,"무엇을 바꾸면, 왜 좋아질 것으로 예상하나요?",area=True)}</div>
    <div class="two"><div class="field"><label for="as_of">근거 기준일</label><input id="as_of" name="as_of" type="date" value="{e(v.get('as_of',date.today().isoformat()))}" required></div><div class="field"><label for="arm">검색·검토 방식</label><select name="arm" id="arm">{opts}</select></div></div>
    {working_option(v)}<details><summary>기관·상품 범위 지정 <small>선택</small></summary><div class="two">{field("target_institution","대상 기관",v,limit=150)}{field("target_product","대상 상품",v,limit=180)}</div></details>
    <div class="action"><button type="submit">기획안 생성 <span aria-hidden="true">→</span></button><small>제출하면 설정한 모델 API를 호출합니다.</small></div></form></section>
    <aside><div class="panel dark"><div class="cap">02 <span>/</span> EVIDENCE PATH</div><h2>어떤 근거로<br>제안하나요?</h2><ol class="steps"><li><b>고객 문제</b><span>페르소나와 질문에서 기획 범위를 정합니다.</span></li><li><b>공개자료 연결</b><span>상품 조건·조사 범위·관측 시점을 확인합니다.</span></li><li><b>대안 및 검증</b><span>확인된 사실과 검증할 가설을 분리합니다.</span></li></ol></div><section class="panel examples"><div class="cap">STARTER BRIEFS</div><h3>예시로 시작하기</h3><p class="muted">입력만 채웁니다. 생성은 직접 눌러 주세요.</p>{examples}<a href="/discover">페르소나 없이 트렌드 기획하기 <span>↗</span></a>{statusline}</section></aside></div>''',"plan")


def notice(title, msg):
    return shell(title,f'<section class="panel lone"><div class="cap">WORKSPACE</div><h1>{e(title)}</h1><p>{e(msg)}</p><a class="button" href="/">작업실로 돌아가기 →</a></section>')


def method():
    return shell("이용 안내",'''<div class="crumb">WORKSPACE <span>/</span> FIELD GUIDE</div><div class="hero"><div class="kicker"><span class="tick"></span>FIELD GUIDE</div><h1>근거를 읽는 방법</h1><p>서비스를 결정하기 전에, 확인한 사실과 기획자의 가설을 구분하세요.</p></div><div class="guide"><section class="panel"><div class="cap">01 / 관측 범위</div><h2>누구의 무엇을 측정했나</h2><p>기관 수준의 만족도는 특정 앱 기능의 만족도가 아닙니다. 조사 응답 수를 응답자 수로, 민원 건수를 불만족 비율로 단정하지 않습니다.</p></section><section class="panel"><div class="cap">02 / 시점</div><h2>언제까지 확인했나</h2><p>상품 공시·서비스 공지·법령 시행은 서로 다른 날짜입니다. 스냅샷에 있는 상품이 지금도 판매 중이라는 뜻은 아닙니다.</p></section><section class="panel"><div class="cap">03 / 검토</div><h2>무엇을 아직 모르는가</h2><p>기대 효과는 검증 계획과 함께 가설로 남깁니다. 규정과 정책은 법률 판단이 아니라 담당자에게 확인할 질문입니다.</p></section></div>''',"method")


def discover(token, values=None, error="", service_status=None, has_example=False, has_v2=False, has_v1=False):
    v=values or {}; s=service_status or {}
    msg=f'<div class="alert" role="alert">{e(error)}</div>' if error else ""
    demo='<p><a href="/discover/example">저장된 실제 기획서 예시 열기 ↗</a><br><small>저장 결과만 불러오며 API 비용이 들지 않습니다.</small></p>' if has_example else ""
    if has_v2:
        demo='<p><a href="/discover/example/v2">검증기 v2 실제 실행 예시 ↗</a><br><small>저장된 결과만 표시합니다.</small></p>'
        if has_v1:demo+='<p><a href="/discover/example/v1">이전 v1 기획 결과</a></p>'
    count=s.get("card_count"); status=badge(f"로컬 근거 {count:,}개") if isinstance(count,int) and s.get("ready") else ""
    return shell("트렌드 기반 자동 기획서",f'''<div class="crumb">WORKSPACE <span>/</span> DISCOVERY LAB</div><div class="hero"><div class="kicker"><span class="tick"></span>DISCOVERY LAB</div><h1>공개 근거에서 찾는<br class="small"> 다음 금융 서비스.</h1><p>페르소나 없이 시작하세요. 자료에 나타난 신호를 찾아 고객 문제, 제안 기능, 검증 방법을 한 편의 기획서로 묶습니다. 관측 사실과 시장 추세 가설은 구분합니다.</p></div>{msg}<div class="columns"><section class="panel"><div class="cap">01 / DISCOVERY BRIEF</div><h2>트렌드 기반 자동 기획서</h2><form action="/discover" method="post"><input type="hidden" name="token" value="{e(token)}">{field("need","관심 주제 · 선택",v,"비워 두면 연결된 공개자료 범위에서 탐색합니다.",area=True,limit=1200)}{field("target_institution","검토 희망 은행 · 선택",v,"은행명을 입력해도 특정 은행에 맞는 직접 근거가 없으면 업권 수준으로 제안합니다.",limit=150)}<div class="field"><label for="as_of">근거 기준일</label><input id="as_of" name="as_of" type="date" value="{e(v.get("as_of",date.today().isoformat()))}" required></div>{working_option(v)}<div class="action"><button type="submit">자동 기획서 생성 →</button><small>제출하면 설정한 모델 API를 호출합니다.</small></div></form></section><aside><section class="panel dark"><div class="cap">02 / RESEARCH WORKFLOW</div><h2>하나의 기획서로<br>좁혀 갑니다.</h2><ol class="steps"><li><b>근거에서 신호 탐색</b><span>공개 시점과 관측 대상을 확인합니다.</span></li><li><b>은행 또는 업권 범위 결정</b><span>특정 은행의 적합성을 자료가 지지하는지 나눠 봅니다.</span></li><li><b>기획서 검증</b><span>사실·가설·근거 공백과 필요한 실험을 구분합니다.</span></li></ol></section><section class="panel"><div class="cap">SCOPE</div><h3>현재 자료의 범위</h3><p class="muted">고정된 공개자료 스냅샷에서 탐색합니다. 전체 금융시장의 최신 동향이나 개별 은행의 수요를 보장하지 않습니다.</p>{status}{demo}</section></aside></div>''',"discover")


AUDIT_STATUS = {
    "supported": ("근거 지지", "audit-good"),
    "contradicted": ("근거와 상충", "audit-bad"),
    "insufficient": ("근거 불충분", "audit-warn"),
    "out_of_scope": ("범위 밖", "audit-warn"),
    "hypothesis": ("검증할 가설", "audit-neutral"),
    "not_applicable": ("사실 검증 비대상", "audit-neutral"),
}
AUDIT_REASON = {
    "wrong_statement":"표시한 문장과 원문 재구성 불일치", "wrong_value":"원문 값 불일치", "wrong_unit":"단위 불일치", "wrong_period":"관측 시점 불일치",
    "wrong_subject":"측정 대상 불일치", "wrong_scope":"관측 범위 불일치", "wrong_quote":"인용 문구 불일치",
    "invalid_citation":"인용 ID 불일치", "future_source":"기준일 이후 자료", "source_provenance_missing":"출처 확인 실패",
    "unsupported_causality":"인과·효과를 뒷받침하는 근거 없음", "unknown_conflicts_known":"확인된 사실과 미확인 주장이 충돌",
    "unbound_claim":"사실 주장과 원문 근거 연결 없음", "reviewer_unavailable":"독립 검증기 이용 불가",
    "verifier_output_invalid":"검증 응답 형식 부적합", "model_contradiction":"독립 의미 검증에서 상충 확인",
    "model_insufficient":"독립 의미 검증에서 근거 부족 확인", "verified_exact":"원문 필드 일치",
    "supported_by_context":"관련 원문 맥락 지지", "qualification_only":"범위·한계 표시",
}


def audit_text(obj):
    # Only the structured record fields are displayed. Never read an agent prompt or raw trace.
    s=label(obj)
    s=re.sub(r"(?i)https?://\S+|file:/+\S+|/(?:Users|home|private|tmp)/\S+|[A-Za-z]:\\\S+","[링크·경로 생략]",s)
    return re.sub(r"(?i)\b(?:sk-|lsv2_|lsv2-)[\w-]{8,}|\b(?:api[_-]?key|secret|authorization)[=:]\s*\S+","[비공개]",s)


def audit_links(items, ids):
    parts=[]
    for key in seq(items):
        if not isinstance(key,str):continue
        shown=e(audit_text(key))
        if key in ids:parts.append(f'<a class="cite" href="#e-{ids[key]}">{shown}</a>')
        else:parts.append(badge(audit_text(key)+" · 표시 카드 없음"))
    return " ".join(parts)


def claim_audit_panel(v, card_ids):
    ledger=v.get("claim_ledger")
    if not isinstance(ledger,list):return ""
    entries=[x for x in ledger if isinstance(x,dict)]
    counts=[]
    for k,(title,css) in AUDIT_STATUS.items():
        n=sum(x.get("status")==k for x in entries)
        if n:counts.append(f'<div class="audit-stat {css}"><b>{n}</b><small>{e(title)}</small></div>')
    scope_count=sum(bool(set(seq(c.get("reason_codes")))&{"wrong_subject","wrong_scope","wrong_period","future_source"}) for c in entries)
    if scope_count:counts.append(f'<div class="audit-stat audit-warn"><b>{scope_count}</b><small>범위·시점 오류 (중복)</small></div>')
    groups={k:[] for k in ("needs","supported","other")}
    removed={str(k) for k in seq(v.get("removed_claims")) if isinstance(k,str)}
    for c in entries:
        code=c.get("status")
        name,color=AUDIT_STATUS.get(code,("판정 미확인","audit-neutral"))
        cid=audit_text(c.get("claim_id") or c.get("id"))
        kind={"fact":"사실 주장","hypothesis":"기획 가설","missing":"근거 공백","unknown":"미확인 진술","proposal":"제안"}.get(c.get("kind"),audit_text(c.get("kind")))
        stmt=audit_text(c.get("statement") or c.get("text"))
        where=audit_text(c.get("section"))
        rs=[AUDIT_REASON.get(k,audit_text(k)) for k in seq(c.get("reason_codes")) if isinstance(k,str)]
        why=c.get("reason_detail")
        if isinstance(why,str) and why:rs.append(audit_text(why))
        final_note="최종안에서 제외" if c.get("retained") is False or any(str(c.get(k) or "") in removed for k in ("claim_id","source_claim_id","segment_id")) else "최종안 유지" if c.get("retained") is True else ""
        meta=[]
        for k,n in (("subject","측정 대상"),("scope","관측 범위"),("period","관측 시점"),("metric","지표"),("field","원문 필드"),("value","검증 값"),("unit","단위"),("graph_status","온톨로지 관계 확인")):
            if k in c and c[k] not in (None,"",[],{}):
                val=c[k]
                if k=="graph_status":val={"row_bound":"근거 행과 온톨로지 연결 확인","table_only":"테이블 연결 (개별 사실 증명 아님)","no_asserted_binding":"확인된 사실 관계 없음","not_checked":"검토되지 않음"}.get(str(val),val)
                meta.append(f'<dt>{n}</dt><dd>{e(audit_text(val))}</dd>')
        citations=audit_links(c.get("evidence_ids"),card_ids)
        proofs=[]
        for pr in seq(c.get("proofs")):
            if not isinstance(pr,dict) or not pr.get("quote"):continue
            link=audit_links([str(pr.get("card_id",""))],card_ids)
            proofs.append("<p><b>"+e(audit_text(pr.get("field")))+"</b> "+e(audit_text(pr.get("quote")))+" "+link+"</p>")
        quote_block=('<details><summary>검증에 사용한 원문 인용</summary>'+"".join(proofs)+'</details>') if proofs else ""
        group="needs" if code in {"contradicted","insufficient","out_of_scope"} else "supported" if code=="supported" else "other"
        groups[group].append(f'<article class="audit-claim"><div class="audit-top"><span class="cap">{e(cid)} · {e(where)}</span>{badge(name,color)}{badge(kind) if kind!="미확인" else ""}<small>{e(final_note)}</small></div><p>{e(stmt)}</p>'+('<dl>'+"".join(meta)+'</dl>' if meta else "")+('<p class="audit-why"><b>판정 사유</b>　'+e(" · ".join(dict.fromkeys(rs)))+'</p>' if rs else '<p class="muted">저장된 별도 사유 없음</p>')+('<div class="tags">'+citations+'</div>' if citations else "")+quote_block+'</article>')
    grouped=[]
    for key,title in (("needs","상충·근거 불충분"),("supported","근거로 지지된 주장"),("other","가설·기타 평가 대상")):
        vals=groups[key]
        if vals:grouped.append(f'<details {"open" if key=="needs" else ""}><summary>{title} ({len(vals)}건)</summary>{"".join(vals)}</details>')
    return f'<div id="claim-audit"><div class="audit-stats">{"".join(counts)}</div><details class="audit-ledger"><summary>주장별 독립 검증 장부 ({len(entries)}건)</summary><p class="muted">범위·시점 오류에는 상충·불충분 판정이 포함될 수 있습니다. 검토 과정의 모순이나 보류 항목이 최종 사실이라는 뜻이 아니며, 가설은 별도 표시합니다.</p>'+("".join(grouped) or '<p class="muted">기록된 주장 판정 없음</p>')+'</details></div>'


def audit_iteration_panel(v, card_ids):
    records=seq(v.get("retrieval_events") or v.get("iteration_trace") or v.get("retrieval_trace"))
    history=seq(v.get("history"))
    if not records and not history:return ""
    results=[]; previous={}
    for i,cycle in enumerate(history,1):
        if not isinstance(cycle,dict):continue
        claims=[c for c in seq(cycle.get("claims")) if isinstance(c,dict)]
        counts=" · ".join(title+" "+str(sum(c.get("status")==k for c in claims))+"건" for k,(title,_) in AUDIT_STATUS.items() if any(c.get("status")==k for c in claims))
        changes=[]
        for c in claims:
            cid=c.get("claim_id")
            if isinstance(cid,str) and cid in previous and previous[cid]!=c.get("status"):
                changes.append(audit_text(cid)+": "+AUDIT_STATUS.get(previous[cid],("미확인",""))[0]+" → "+AUDIT_STATUS.get(c.get("status"),("미확인",""))[0])
        previous={c["claim_id"]:c.get("status") for c in claims if isinstance(c.get("claim_id"),str)}
        results.append(f'<div class="audit-claim"><div class="cap">검증 판정 ROUND {e(audit_text(cycle.get("iteration",i-1)))}</div><p>{e(counts or "판정 없음")}</p>'+('<details><summary>판정 변경 ('+str(len(changes))+'건)</summary>'+bullets(changes)+'</details>' if changes else "")+'</div>')
    for i, record in enumerate(records,1):
        if not isinstance(record,dict):continue
        stage=record.get("iteration",record.get("round",i))
        details=[]
        for key,title in (("status","상태"),("reason","수행 사유"),("claim_id","대상 주장"),("target_claim_ids","검토 대상 주장"),("candidates","검색 후보 수"),("query","재검색 질의"),("queries","재검색 질의"),("retrieval_count","추가 조회 수"),("repaired_claim_ids","수정된 주장"),("dropped_claim_ids","제외된 주장"),("unresolved_claim_ids","미해결 주장"),("reverified","재검증")):
            if key in record and record[key] not in (None,"",[],{}):
                val=record[key]
                if isinstance(val,bool):val="확인" if val else "미확인"
                details.append(f'<dt>{title}</dt><dd>{e(audit_text(val))}</dd>')
        links=audit_links(record.get("additional_evidence_ids") or record.get("retrieved_ids") or record.get("source_ids") or record.get("evidence_ids"),card_ids)
        results.append(f'<div class="audit-claim"><div class="cap">ROUND {e(audit_text(stage))}</div><dl>{"".join(details)}</dl>'+('<p><b>추가 근거</b></p><div class="tags">'+links+'</div>' if links else "")+'</div>')
    return ('<details><summary>재검색 · 수정 · 재검증 기록</summary>'+("".join(results) or '<p class="muted">기록된 추가 검증 사이클 없음</p>')+'</details>')


def workflow_panel(data, card_ids=None):
    card_ids=card_ids or {}
    steps=seq(data.get("workflow_trace")); v=data.get("verification")
    if not steps and not isinstance(v,dict):return ""
    node_names={"working_graph":"질문별 근거 추가 탐색","extract_claims":"원자 주장 추출","bind_evidence":"원문·시점·범위 대조","adjudicate_claims":"독립 의미 검증","targeted_retrieval":"문제 주장 대상 재검색","repair_or_abstain":"검증 실패 항목 수정·제외","reverify_final":"최종 문구 및 근거 재검증","decompose_claims":"원자 주장 분해","deterministic_check":"원문·범위·시점 검증","semantic_adjudicate":"의미 독립 판정","targeted_retrieve":"문제 주장 대상 재검색","repair":"근거 기반 수정·삭제","reverify":"수정안 재검증","final_gate":"최종 적격 판정","validate_input":"입력·기준일 확인","discover_sources":"근거 신호 탐색","plan_service":"서비스 기획","verify_evidence":"원문·의미 독립 검증","revise_or_abstain":"수정 또는 보류","detect_intent":"의도 확인","route":"경로 선택","discovery":"기회 탐색","retrieve":"근거 검색","plan":"기획안 작성","draft":"초안 작성","generate":"기획안 생성","verify":"근거 검증","verifier":"검증 에이전트","revise":"검토 후 수정","publish":"결과 확정","finalize":"결과 정리"}
    status_labels={"issues":"문제 발견","repaired":"수정 완료","unchanged":"수정 없음","abstained":"보류","unavailable":"검증 미완료","insufficient":"근거 부족","propose":"제안","ok":"완료","passed":"통과","pass":"통과","warning":"조건부","filtered":"일부 제외","failed":"실패","revised":"수정","abstain":"보류","complete":"완료","completed":"완료","verified":"검증 통과","partial":"조건부"}
    rows=[]
    for i,step in enumerate(steps,1):
        if not isinstance(step,dict):continue
        raw=label(step.get("node"));status=label(step.get("status"));detail=step.get("detail")
        detail=audit_text(detail) if isinstance(detail,(str,int,float)) else ""
        rows.append(f'<li><span class="cap">NODE {i:02d}</span><b title="{e(raw)}">{e(node_names.get(raw,raw))}</b>{badge(status_labels.get(status,status))}<small>{e(detail)}</small></li>')
    check=""
    if isinstance(v,dict):
        st=label(v.get("status")); count=v.get("checked_claim_count");rm=v.get("removed_claims",[])
        nr=len(rm) if isinstance(rm,list) else rm
        check=f'<p><b>검증 결과</b>　{e(status_labels.get(st,st))} · 확인한 사실 주장 {e(label(count))}개 · 제외 {e(label(nr))}개</p>'
        issues=v.get("issues") or []
        issue_notes=[]
        for issue in seq(issues):
            if not isinstance(issue,dict):continue
            who=audit_text(issue.get("claim_id") or issue.get("section"))
            reason=audit_text(issue.get("reason"))
            codes=[AUDIT_REASON.get(k,audit_text(k)) for k in seq(issue.get("reason_codes")) if isinstance(k,str)]
            issue_notes.append(who+" · "+reason+(" ("+" / ".join(codes)+")" if codes else ""))
        if issue_notes:check+='<details><summary>확인할 사항</summary>'+bullets(issue_notes)+'</details>'
    version=v.get("version") if isinstance(v,dict) else None
    v2=isinstance(v,dict) and str(version or "").startswith("2")
    audit=""
    if v2:
        metadata=[]
        for k,caption in (("verifier_calls","독립 확인 호출"),("retrieval_count","추가 검색 수"),("iterations","검증 반복")):
            val=v.get(k)
            if isinstance(val,list):val=len(val)
            if isinstance(val,int) and not isinstance(val,bool):metadata.append(badge(caption+" "+str(val)+"회"))
        if isinstance(v.get("final_reverified"),bool):
            metadata.append(badge("최종 재검증 완료 · 유지 문구/원문 무결성" if v["final_reverified"] else "최종 재검증 미확인"))
        semantic={"completed":"독립 의미 검증 완료","not_run":"독립 의미 검증 미실행","unavailable":"독립 의미 검증 미완료"}
        if v.get("semantic_review") in semantic:metadata.append(badge(semantic[v["semantic_review"]]))
        if metadata:check+='<div class="tags">'+"".join(metadata)+'</div>'
        if isinstance(v.get("final_reverified"),bool):check+='<p class="muted">최종 재검증은 유지한 문구와 원문 근거의 무결성 검사입니다. 초기 모든 주장을 지지하거나 독립 의미 검증의 성공을 보증하지 않습니다.</p>'
        limits=v.get("review_limits")
        if isinstance(limits,dict):
            named={"max_iterations":"최대 반복","max_focused_queries":"최대 재검색","max_verifier_calls":"최대 검증 호출","max_output_tokens_per_verifier_call":"호출당 출력 토큰 상한"}
            bound=[named[k]+": "+str(limits[k]) for k in named if k in limits and isinstance(limits[k],int)]
            if bound:check+='<p class="muted">실행 상한 · '+e(" / ".join(bound))+'</p>'
        elif isinstance(limits,str):check+='<p class="muted">'+e(audit_text(limits))+'</p>'
        check+='<p class="muted">최종 원문 대조 사실 '+e(label(v.get("verified_claim_count")))+'개 · 장부 총 '+str(len(seq(v.get("claim_ledger"))))+'개</p>'
        audit=claim_audit_panel(v,card_ids)+audit_iteration_panel(v,card_ids)
    else:
        check+='<p class="muted">이전 검증 형식(v1). 주장별 판정 장부나 재검색 반복 기록은 이 결과에 저장되지 않았습니다.</p>'
    ver_label="검증기 v"+str(version) if v2 else "이전 검증 기록 · v1"
    nodes=f'<ol class="workflow">{"".join(rows)}</ol>'
    path_html=(f'<details><summary>실행된 노드 경로 ({len(rows)}단계)</summary>{nodes}</details>' if v2 else '<h3>실행된 노드 경로</h3>'+nodes)
    return f'<section id="workflow" class="panel report"><div class="cap">AGENT / LANGGRAPH · {e(ver_label)}</div><h2>에이전트 검증 기록</h2><p class="muted">실제로 실행된 단계와 점검 결과입니다. 모델의 내부 추론이나 준법 인증이 아닙니다.</p>{check}{audit}{path_html}</section>'



def option_details(option):
    """The same verified field labels are used across report formats."""
    for field,name in (("description","제안 기능"),("tradeoff","고려할 점"),
                       ("preserve","유지할 조건"),("change","변경할 내용")):
        value=option.get(field)
        if value:
            yield name,value if isinstance(value,list) else [value]


def discovery_document(data, card_ids):
    d=data.get("planning_document")
    if not isinstance(d,dict) or not d:
        return '<section id="ideas" class="panel report"><div class="cap">01 / DISCOVERY MEMO</div><h2>기획서 보류</h2><p>'+e(label(data.get("abstention_reason") or "기획서를 뒷받침할 충분한 근거가 없습니다."))+'</p></section>'
    def links(ids):
        return " ".join(f'<a class="cite" href="#e-{card_ids[str(k)]}">{e(k)}</a>' for k in seq(ids) if str(k) in card_ids)
    def part(k):
        obj=d.get(k)
        if k=="evidence_support":
            rows=["<li>"+e(f.get("claim"))+" "+links(f.get("evidence_ids"))+"</li>" for f in seq(obj) if isinstance(f,dict)]
            return '<ul>'+"".join(rows)+'</ul>' if rows else '<p>검증된 사실 없음</p>'
        if k=="alternatives":
            return "".join(
                '<div class="doc-part"><h4>'+("선택안 · " if a.get("selected") else "비교안 · ")+e(a.get("title"))+'</h4>'
                +''.join('<b>'+e(name)+'</b>'+bullets(values) for name,values in option_details(a))+'</div>'
                for a in seq(obj) if isinstance(a,dict)
            )
        if k=="experiment" and isinstance(obj,dict):
            return "<dl>"+"".join(f"<dt>{n}</dt><dd>{e(label(obj.get(a)))}</dd>" for a,n in [("hypothesis","가설"),("method","방법"),("kpi","측정 지표"),("success_criterion","판정 기준")])+"</dl>"
        if k=="recommended_bank" and not d.get("bank_supported"):
            return "<p><b>업권 공통</b> · 특정 은행 추천 근거 미확인</p>"
        if isinstance(obj,list):return bullets(obj,"확인된 항목 없음")
        if isinstance(obj,dict):return '<dl>'+''.join(f'<dt>{e(key)}</dt><dd>{e(label(val))}</dd>' for key,val in obj.items())+'</dl>'
        return '<p>'+e(label(obj))+'</p>'
    fields=[("target_customer","대상 고객"),("problem","해결할 문제"),("trend_hypothesis","트렌드 가설"),("trend_limit","관측 한계"),("proposed_functionality","서비스 기능"),("preserve_conditions","유지할 조건"),("implementation_changes","변경할 내용"),("selection_reason","선정 이유"),("evidence_support","제안의 근거"),("alternatives","검토한 대안"),("feasibility","실행 가능성"),("regulatory_review","규제 검토 질문"),("risks","위험과 대응"),("experiment","성과지표와 검증 계획"),("unknowns","아직 확인할 수 없는 점")]
    optional={"proposed_functionality","preserve_conditions","implementation_changes","alternatives"}
    body=''.join(f'<div class="doc-part"><h3>{name}</h3>{part(k)}</div>' for k,name in fields if k not in optional or d.get(k))
    refs=' '.join(f'<a class="cite" href="#e-{card_ids[str(k)]}">{e(k)}</a>' for k in seq(d.get("evidence_ids")) if str(k) in card_ids)
    caution=('<p class="warn">'+e(label(data.get("abstention_reason") or "검증된 범위 밖의 결론을 보류했습니다."))+'</p>') if data.get("decision")=="abstain" else ""
    return f'<section id="ideas" class="panel report"><div class="cap">01 / DISCOVERY MEMO</div><h2>{e(label(d.get("service_name")))}</h2>{caution}<div class="alternative"><div class="cap">APPLICABILITY</div><h3>은행 특정 여부와 적용 범위</h3>{part("recommended_bank")}{part("bank_rationale")}{links(d.get("bank_evidence_ids"))}<small>은행을 지정하는 근거와 실제 출시·효과는 별개입니다.</small></div>{body}<div class="tags">{refs}</div></section>'


def md_text(obj):
    """Plain text only: no embedded HTML, active image syntax, tokens, or local paths."""
    s=label(obj)
    s=re.sub(r"(?i)https?://\S+|file:/+\S+|/(?:Users|home|private|tmp)/\S+|[A-Za-z]:\\\S+","[링크·경로 생략]",s)
    s=re.sub(r"(?i)\b(?:sk-|lsv2_|lsv2-)[\w-]{8,}|\b(?:api[_-]?key|secret|authorization)[=:]\s*\S+","[비공개]",s)
    s=" ".join(s.split())
    return re.sub(r"([\\#\[\]!()<>*_~|{}])",r"\\\1",s)


def markdown_memo(req,data):
    doc=data.get("planning_document") or {}
    if not isinstance(doc,dict) or not doc:return ""
    evidence={str(c["id"]):c for c in seq(data.get("evidence_cards")) if isinstance(c,dict) and c.get("id")}
    out=["# "+md_text(doc.get("service_name")),"","기준일: "+md_text(req.get("as_of"))+" · 공개자료 기반 기획 가설",""]
    sections=[("대상 고객","target_customer"),("해결할 문제","problem"),("트렌드 가설","trend_hypothesis"),("해석 한계","trend_limit"),("적용 범위","recommended_bank"),("선정 근거","bank_rationale"),("제안 서비스","proposed_functionality"),("유지할 조건","preserve_conditions"),("변경할 내용","implementation_changes"),("서비스 선택 이유","selection_reason"),("실행 가능성","feasibility"),("규제 검토 질문","regulatory_review"),("위험과 대응","risks"),("실험 설계와 KPI","experiment"),("미확인 사항","unknowns")]
    names={"hypothesis":"가설","method":"방법","kpi":"측정 지표","success_criterion":"판정 기준"}
    for name,key in sections:
        obj=doc.get(key)
        if not obj:continue
        vals=([f"- {names.get(k,k)}: {md_text(v)}" for k,v in obj.items() if k in names] if isinstance(obj,dict) else ["- "+md_text(v) for v in obj] if isinstance(obj,list) else [md_text(obj)])
        out.extend(["## "+name,*vals,""])
    alternatives=[a for a in seq(doc.get("alternatives")) if isinstance(a,dict)]
    if alternatives:
        out.extend(["## 검토한 대안",""])
        for option in alternatives:
            out.append("### "+md_text(option.get("title")))
            for name,values in option_details(option):
                out.extend("- "+name+" · "+md_text(value) for value in values)
        out.append("")
    out.extend(["## 근거",""])
    for c in seq(data.get("atomic_claims")):
        if not isinstance(c,dict) or c.get("kind")!="fact":continue
        out.append("- "+md_text(c.get("text")))
        for key in seq(c.get("evidence_ids")):
            ev=evidence.get(str(key))
            if ev:
                u=safe_url(ev.get("source_url"))
                # Source is a verified public card URL, not a URL authored by the model.
                if u and not any(ch in u for ch in '<>"'):out.append("  - 원문: <"+u+">")
                out.append("  - 출처 ID / 위치: "+md_text(key)+" / "+md_text(ev.get("locator")))
                out.append("  - 관측 범위 / 시점: "+md_text(ev.get("scope"))+" / "+md_text(ev.get("observed_at")))
    v=data.get("verification") or {}
    if isinstance(v,dict):
        statuses={"passed":"통과","partial":"조건부","abstained":"보류","unavailable":"검증 미완료"}
        state={"propose":"제안","partial":"조건부 제안","abstain":"근거 부족으로 보류"}
        v2=str(v.get("version","")).startswith("2")
        out+=["","## 검증 결과","기획 상태: "+state.get(data.get("decision"),"미확인"),"검증 상태: "+statuses.get(v.get("status"),"미확인"),("검토 사실 주장 수: " if v2 else "원문 대조 주장 수: ")+md_text(v.get("checked_claim_count"))]
        if v2:
            ledger=[c for c in seq(v.get("claim_ledger")) if isinstance(c,dict)]
            out+=["검증기 버전: "+md_text(v.get("version")), "최종 장부 판정: "+" / ".join(title+" "+str(sum(c.get("status")==k for c in ledger))+"건" for k,(title,_) in AUDIT_STATUS.items() if any(c.get("status")==k for c in ledger))]
            for key,title in (("iterations","검증 반복"),("retrieval_count","추가 검색"),("verifier_calls","검증기 호출")):
                val=v.get(key)
                if isinstance(val,int):out.append(title+": "+str(val)+"회")
            if isinstance(v.get("final_reverified"),bool):out.append("최종 재검증: "+("완료 (유지한 문구·원문 무결성)" if v["final_reverified"] else "미확인"))
        else:out.append("이전 검증 형식(v1)으로, 검증기 v2의 장부는 저장되지 않았습니다.")
        for issue in seq(v.get("issues")):
            if isinstance(issue,dict):out.append("- 확인 사항: "+md_text(issue.get("reason")))
        if data.get("abstention_reason"):out.append("- 보류 사유: "+md_text(data["abstention_reason"]))
    out+=["","이 문서는 기획 가설이며 직접적인 금융 조언, 준법 확인, 고객 효과의 증명이 아닙니다.",""]
    return "\n".join(out)


def result(req, arm, result, archived="", memo_url=""):
    d=result.get("decision"); dt={"propose":"기획안 제안","partial":"조건부 제안","abstain":"근거 부족 · 보류"}.get(d,"상태 미확인")
    esc=lambda key: e(label(result.get(key)))
    alts=[]
    for i, a in enumerate(seq(result.get("alternatives")),1):
        if not isinstance(a,dict): continue
        alts.append(f'<article class="alternative"><div class="cap">OPTION {i:02d}</div><h3>{e(label(a.get("title")))}</h3><p>{e(label(a.get("description")))}</p><b>고려할 점</b><p>{e(label(a.get("tradeoff")))}</p>'+('' if not a.get("preserve") else '<b>유지할 조건</b>'+bullets(a["preserve"]))+('' if not a.get("change") else '<b>변경할 내용</b>'+bullets(a["change"]))+'</article>')
    cards=[c for c in seq(result.get("evidence_cards")) if isinstance(c,dict)]
    ids={str(c.get("id")):i for i,c in enumerate(cards,1) if c.get("id") is not None}
    cl=[]
    for c in seq(result.get("atomic_claims")):
        if not isinstance(c,dict):continue
        kind={"fact":"확인된 사실","hypothesis":"가설","missing":"근거 부족"}.get(c.get("kind"),"검토 필요")
        links=" ".join(f'<a class="cite" href="#e-{ids[str(k)]}">{e(k)}</a>' if str(k) in ids else badge(f"{k} · 참조 불가") for k in seq(c.get("evidence_ids")))
        if c.get("kind")=="fact" and not links: kind="출처 미확인"
        scope_note=('<p class="muted"><small>적용 한계: '+e(c["scope_limit"])+'</small></p>') if c.get("scope_limit") else ""
        cl.append(f'<div class="claim">{badge(kind)}<p>{e(label(c.get("text")))}</p>{scope_note}{links}</div>')
    references=[]
    for i,c in enumerate(cards,1):
        url=safe_url(c.get("source_url"))
        link=f'<a class="source" href="{e(url)}" target="_blank" rel="noopener noreferrer">공식 원문 열기 ↗</a>' if url else '<small>원문 링크 미확인</small>'
        strengths={"direct":"직접 근거","indirect":"간접 근거","unknown":"미확인","constraint":"검토 조건","case":"사례 근거","coverage":"자료 범위 · 실적 아님"}
        strength=label(c.get("strength")); strength=strengths.get(strength.lower(),strength)
        meta=[("측정 대상",c.get("measured_subject")),("관측 범위",c.get("scope")),("관측 시점",c.get("observed_at")),("공표일",c.get("published_at")),("확인 가능 시점",c.get("known_by")),("효력 시작 / 종료",label(c.get("effective_from"))+" / "+label(c.get("effective_to"))),("값 · 단위 · 분모"," · ".join(label(c.get(k)) for k in ["value","unit","denominator"])),("원문 위치",c.get("locator")),("해석 한계",c.get("limit"))]
        pairs="".join(f'<dt>{e(a)}</dt><dd>{e(label(b))}</dd>' for a,b in meta)
        references.append(f'<article class="evidence" id="e-{i}"><div class="cap">{e(label(c.get("id")))} {badge(strength)}</div><h3>{e(label(c.get("title")))}</h3><p>{e(label(c.get("text")))}</p><dl>{pairs}</dl>{link}</article>')
    trace=result.get("trace") or {}; trace=trace if isinstance(trace,dict) else {}
    experiment=result.get("experiment") or {}; experiment=experiment if isinstance(experiment,dict) else {}
    exp="".join(f'<dt>{name}</dt><dd>{e(label(experiment.get(k)))}</dd>' for k,name in [('hypothesis','가설'),('method','검증 방법'),('kpi','측정 지표'),('success_criterion','판정 기준')])
    meta=result.get("telemetry") or {}; model=meta.get("model_id") if isinstance(meta,dict) else None
    model_label=("모델 호출 없이 근거 검색에서 보류" if isinstance(meta,dict) and meta.get("model_called") is False else label(model))
    paths=[]; examples=[]; predicates=set()
    for p in seq(trace.get("graph_paths")):
        if isinstance(p,dict):
            kind={"design_route_not_fact":"설계 경로 · 관측 사실 아님","table_lineage_not_fact":"자료 연결 · 관측 사실 아님","provenance":"출처 연결","asserted":"자료에 기록된 관계"}.get(p.get("type"),"관계")
            pred=label(p.get("predicate"))
            if pred not in predicates and len(examples)<4:
                predicates.add(pred)
                examples.append(f'<li><div class="cap">{e(kind)}</div><div class="nodes"><b>{e(label(p.get("subject")))}</b><span title="{e(pred)}">{e(RELATIONS.get(pred,pred))} →</span><b>{e(label(p.get("object")))}</b></div></li>')
            paths.append(f"{kind} | {label(p.get('subject'))} → {label(p.get('predicate'))} → {label(p.get('object'))}")
    ev=[]
    stages={"retrieve":"자료 검색","generate":"기획안 생성","review_retrieve":"근거 재조회","review_revision":"검토 후 수정","format_only":"형식 점검"}
    for obj in seq(trace.get("events")):
        if isinstance(obj,dict):
            step=stages.get(obj.get("step"),"실행 단계")
            details=[f"{n}: {label(obj[k])}" for k,n in [("strategy","검색 방식"),("model","모델"),("count","건수"),("asof_excluded","기준일 이외 제외"),("scope_checks","검수 항목"),("remaining","남은 점검 항목")] if k in obj]
            ev.append(step+(" | "+" · ".join(details) if details else ""))
    trace=dict(trace,graph_paths=paths,events=ev)
    path_panel=('<h3>실제 조회한 관계</h3><p class="muted">관계 유형별로 최대 4개를 표시합니다. 설계 경로는 관측이나 인과관계를 뜻하지 않습니다.</p><ul class="routes">'+"".join(examples)+"</ul>") if examples else ""
    review="".join(f'<details><summary>{title}</summary>{bullets(trace.get(k))}</details>' for k,title in [('retrieved_ids','조회된 근거 ID'),('graph_paths','실제 조회 경로'),('review_flags','규칙 검토 결과'),('events','실행 이벤트')])
    is_discovery=req.get("mode")=="discovery"
    design=discovery_document(result,ids) if is_discovery else f'''<section id="ideas" class="panel report"><div class="cap">01 / DESIGN OPTIONS</div><h2>제안 대안</h2>{('<p class="warn">'+esc("abstention_reason")+'</p>') if result.get("abstention_reason") else ''}<div class="two">{''.join(alts) or '<p class="muted">확정할 수 있는 대안이 없습니다.</p>'}</div>{('<p><b>선택 및 근거</b>　'+esc("selected")+' · '+esc("selection_reason")+'</p>') if result.get("selected") or result.get("selection_reason") else ''}</section>'''
    workflow=workflow_panel(result,ids)
    download=(f'<a class="button" href="{e(memo_url)}" download>기획서 .md 저장 ↓</a> <a class="button" href="{e(memo_url[:-3]+".pdf")}" download>기획서 PDF 저장 ↓</a>') if is_discovery and memo_url and result.get("planning_document") else ""
    return shell("기획 결과",f'''<div class="crumb"><a href="/">WORKSPACE</a> <span>/</span> PLANNING REPORT</div><div class="hero compact"><div class="kicker"><span class="tick"></span>{"트렌드 기반 자동 기획서" if is_discovery else "기획 결과"}</div><h1>{e((result.get("planning_document") or {}).get("service_name") or dt) if is_discovery else e(dt)}</h1><p>{esc("summary")}</p><div class="tags">{badge(archived) if archived else ""}{badge(dt) if is_discovery else ""}{badge("트렌드 기반 단일 기획서" if is_discovery else "신규 서비스" if req['mode']=='new' else "기존 서비스 개선")}{badge(req["as_of"]+" 기준")}{badge(ARMS[arm])}{badge(model_label)}{badge("니즈 미지정 · 가설 탐색") if req.get("need")==GENERIC_NEED else ""}</div></div>
    <nav class="jump" aria-label="결과 목차"><a href="#ideas">{"기획서" if is_discovery else "제안 대안"}</a><a href="#claims">사실과 가설</a><a href="#sources">근거 카드 {len(cards)}</a><a href="#review">검증 계획</a>{'<a href="#workflow">검증 에이전트</a>' if workflow else ""}</nav>
    {download}{design}
    <section id="claims" class="panel report"><div class="cap">02 / CLAIM LEDGER</div><h2>사실과 가설</h2>{''.join(cl) or '<p class="muted">기록된 주장이 없습니다.</p>'}</section>
    <section id="sources" class="panel report"><div class="cap">03 / SOURCE CARDS</div><h2>근거 카드 <small>{len(cards)}</small></h2><p class="muted">자료가 관측한 범위와 시점을 함께 확인하세요. 현재 판매 여부나 실제 고객 효과를 보증하지 않습니다.</p>{''.join(references) or '<p class="muted">확인된 근거가 없습니다.</p>'}</section>
    <section id="review" class="panel report"><div class="cap">04 / VERIFICATION</div><h2>검증 계획과 한계</h2><dl>{exp}</dl><h3>한계·추가 확인</h3>{bullets(result.get("limitations"))}{path_panel}<h3>조회·검수 기록</h3>{review}<p class="muted">법령 검토는 담당자에게 확인할 질문이며 준수 판정이 아닙니다.</p></section>{workflow}<a class="button" href="{'/discover' if is_discovery else '/'}">새 기획 시작 →</a>''',"discover" if is_discovery else "plan")

def metric(x, style="number"):
    if not isinstance(x,(float,int)) or isinstance(x,bool) or not isfinite(x):
        return "미측정"
    if style=="rate":
        return f"{100*x:.1f}%"
    if style=="pp":
        return f"{100*x:+.1f}%p"
    if style=="usd":
        return f"${x:,.4f}"
    return f"{x:,.2f}".rstrip("0").rstrip(".") if isinstance(x,float) else f"{x:,}"


def compare_cases(case_ids, selected, left, right, reports, question=None):
    def options(opts, default):
        return "".join(f'<option value="{e(key)}"'+(" selected" if key==default else "")+f'>{e(value)}</option>' for key,value in opts)
    question=question or {}
    brief="".join(f"<dt>{title}</dt><dd>{e(question[k])}</dd>" for k,title in [("persona","가상 고객"),("need","기획 요청"),("as_of","기준일"),("current_service","현행 서비스"),("change_hypothesis","변경 가설")] if question.get(k))
    if brief:brief='<h3>두 조건에 공통으로 준 입력</h3><dl>'+brief+'</dl>'
    group_names={"N":"신규","R":"개선","U":"근거 부족"}
    available=[("","과제를 선택해 주세요")]+[(k,group_names.get(k[0],"과제")+" · "+k) for k in case_ids]
    choices=list(ARMS.items())
    box=[]
    for arm, result in reports:
        base=f'<div class="cap">{e(arm)}</div><h3>{e(ARMS[arm])}</h3>'
        if not result:
            box.append('<article class="alternative">'+base+'<p>이 조건의 완료된 결과가 없습니다.</p></article>'); continue
        dec={"propose":"제안","partial":"조건부 제안","abstain":"보류"}.get(result.get("decision"),"미확인")
        claims=[]
        for c in seq(result.get("atomic_claims")):
            if not isinstance(c,dict):continue
            name={"fact":"사실","hypothesis":"가설","missing":"근거 부족"}.get(c.get("kind"),"미분류")
            claims.append(name+" · "+str(c.get("text",""))+(" ["+", ".join(str(i) for i in seq(c.get("evidence_ids")))+"]" if c.get("evidence_ids") else ""))
        refs=[]
        for c in seq(result.get("evidence_cards")):
            if not isinstance(c,dict):continue
            url=safe_url(c.get("source_url"));title=e(label(c.get("title")))
            anchor=f'<a href="{e(url)}" target="_blank" rel="noopener noreferrer">{title}</a>' if url else title
            refs.append(f'<li>{anchor}<br><small>{e(label(c.get("id")))} · {e(label(c.get("scope")))} · {e(label(c.get("observed_at")))}</small></li>')
        box.append('<article class="alternative">'+base+badge(dec)+f'<p><a href="/evaluation/report?case={e(selected)}&amp;left={e(arm)}">전체 기획안·온톨로지 경로 보기 ↗</a></p><p>{e(label(result.get("summary")))}</p><h3>대안</h3>'+bullets([str(a.get("title",""))+" · "+str(a.get("description","")) for a in seq(result.get("alternatives")) if isinstance(a,dict)])+'<details><summary>사실과 가설</summary>'+bullets(claims)+'</details><details><summary>인용·검색 근거</summary><ul>'+''.join(refs)+'</ul></details><details><summary>한계·추가 확인</summary>'+bullets(result.get("limitations"))+'</details></article>')
    return f'<section class="panel report" id="compare"><div class="cap">PAIRED CASES / LOCAL ONLY</div><h2>같은 과제의 실제 응답 비교</h2><p class="muted">완료된 저장 결과만 불러옵니다. 모델을 다시 호출하지 않습니다.</p><form action="/evaluation#compare" method="get"><div class="field"><label for="case">과제</label><select id="case" name="case">{options(available,selected)}</select></div><div class="two"><div class="field"><label for="left">비교 조건 1</label><select id="left" name="left">{options(choices,left)}</select></div><div class="field"><label for="right">비교 조건 2</label><select id="right" name="right">{options(choices,right)}</select></div></div><button type="submit">저장 결과 비교</button></form>{brief}<div class="two compare">{"".join(box)}</div></section>'


def unit_comparison(original, alternate, unit_audit):
    if not isinstance(original,dict):
        return ""
    heading="사후 단위 처리 민감도" if unit_audit else "사전 고정 원평가"
    if not isinstance(alternate,dict):
        return f'<section class="panel report"><div class="cap">SCORING BASIS</div><h2>{heading}</h2><p>기록된 원평가 결과입니다. 단위 처리 민감도 결과는 아직 확인되지 않았습니다.</p></section>'
    def getsp(s,a):
        return ((s.get("arms") or {}).get(a,{}).get("metrics") or {}).get("source_support")
    rows="".join(f'<tr><th scope="row">{e(a)}</th><td>{metric(getsp(original,a),"rate")}</td><td>{metric(getsp(alternate,a),"rate")}</td></tr>' for a in ARMS)
    a0=original.get("primary_contrast") or {};a1=alternate.get("primary_contrast") or {}
    def line(c):
        ci=seq(c.get("ci95"))
        return metric(c.get("estimate"),"pp")+(" ["+metric(ci[0],"pp")+" ~ "+metric(ci[1],"pp")+"]" if len(ci)==2 else "")+" · n="+metric(c.get("n_paired"))
    return f'<section class="panel report"><div class="cap">SCORING BASIS / SENSITIVITY</div><h2>{heading}</h2><p>원평가는 사전에 고정했습니다. 사후 민감도 분석은 같은 응답과 기존 자동 판정을 그대로 두고, 개별 필드의 단위를 근거 카드 전체의 단위와 잘못 비교한 경우만 다시 계산합니다. 독립 실험이나 추가 모델 호출이 아닙니다.</p><div class="jump"><a href="/evaluation">사전 고정 원평가 보기</a><a href="/evaluation?scoring=unit_audit">사후 단위 민감도 보기</a></div><details open><summary>원문 지지율: 채점 방식별 비교</summary><div class="scroll" tabindex="0"><table><thead><tr><th>조건</th><th>사전 고정</th><th>사후 단위 처리</th></tr></thead><tbody>{rows}</tbody></table></div><p>주 대비(O-R1 − B1-R1, 95% CI): 원평가 {e(line(a0))} / 사후 {e(line(a1))}</p><p>판정이 바뀐 근거 연결 {metric(alternate.get("changed_reference_bindings"))}개 · 영향받은 과제×조건 {metric(alternate.get("affected_case_arm_outputs"))}건</p></details></section>'


def evaluation(data, comparison="", *, original=None, alternate=None, unit_audit=False):
    intro='<div class="crumb">WORKSPACE <span>/</span> BENCHMARK</div><div class="hero compact"><div class="kicker"><span class="tick"></span>BENCHMARK</div><h1>같은 질문, 다른 검색 방식.</h1><p>문서 검색과 온톨로지 검색에 검토 유무를 교차한 네 조건을 비교합니다. 표에는 실제로 기록된 측정값만 표시합니다.</p></div>'
    intro+=unit_comparison(original,alternate,unit_audit)
    if not data:
        msg=("아직 평가가 실행되지 않았습니다. 로컬 평가 완료 후 결과가 표시됩니다." if data is None else "평가 파일의 형식을 확인할 수 없습니다. 수치 대신 이 상태를 표시합니다.")
        return shell("비교 평가",intro+f'<section class="panel"><div class="cap">MEASUREMENT STATUS</div><h2>실측 결과 미확인</h2><p>{e(msg)}</p></section>'+comparison,"eval")
    methods=[("원문 지지율 (자동 평가)","source_support","rate"),("지지율 분모가 있는 과제","source_support_eligible","number"),("필수 사실 회수율","required_fact_recall","rate"),("범위·시점 오류율","scope_time_error_rate","rate"),("정당 보류율","abstention_rate","rate"),("완수율","completion_rate","rate"),("인용 정밀도","citation_precision","rate"),("중앙 지연(초)","latency_p50_s","number"),("95백분위 지연(초)","latency_p95_s","number"),("생성 입력 토큰 합계","input_tokens","number"),("생성 출력 토큰 합계","output_tokens","number"),("생성 추정 비용 합계(USD)","cost_usd","usd"),("자동 평가 추정 비용 합계(USD)","judge_cost_usd","usd")]
    arms=data["arms"]
    def armval(a,metricname=None):
        row=arms.get(a) or {}
        if not isinstance(row,dict):return None
        return row.get(metricname) if metricname else (row.get("metrics") or {})
    rows='<tr><th scope="row">시도 / 유효 과제</th>'+''.join(f'<td>{metric(armval(a,"n_attempted"))} / {metric(armval(a,"n_valid"))}</td>' for a in ARMS)+'</tr>'
    for name,k,t in methods:
        rows+=f'<tr><th scope="row">{name}</th>'+''.join(f'<td>{metric((armval(a) or {}).get(k),t)}</td>' for a in ARMS)+'</tr>'
    contrast=data.get("primary_contrast") or {}
    ci=seq(contrast.get("ci95"))
    contrasttext=(metric(contrast.get("estimate"),"pp")+" (95% CI "+metric(ci[0],"pp")+" ~ "+metric(ci[1],"pp")+")") if len(ci)==2 and contrast.get("estimate") is not None else "미측정"
    hr=data.get("human_review") or {}; human="미측정" if not hr.get("count") else "기록 "+metric(hr.get("count"))+"건 · "+str(hr.get("status") or "상태 미확인")
    is_judged="blinded" in str(data.get("metric_method",""))
    how=("모델·방식 이름을 가린 동일 모델의 자동 검수와 독립적인 근거 필드 대조를 결합했습니다. 사람 평가가 아니며 원문 의미를 잘못 판정할 수 있습니다." if is_judged else "구조화 필드의 자동 대조는 원문 전체에 대한 의미 판정이나 금융 전문가의 평가가 아닙니다.")
    runtime=[f'{f.get("case_id","")} / {f.get("arm","")} · {f.get("phase","")} · {f.get("error_type","")}' for f in seq(data.get("runtime_failures")) if isinstance(f,dict)]
    failures=[f'{f.get("case_id","")} / {f.get("arm","")} · {f.get("code","")}' for f in seq(data.get("failures")) if isinstance(f,dict)]
    return shell("비교 평가",intro+f'''<section class="panel report"><div class="cap">METRICS / LOCAL AUDIT</div><h2>실측 비교표</h2><p class="muted">{e(how)} 비율의 분모가 없을 때는 미측정으로 표시합니다. 비용은 가격표 기반 추정이며 청구액이 아닙니다.</p><p><b>{e("평가 완료" if data.get("complete") else "평가 상태: 완료 미확인")}</b> · 유효 출력 {metric(data.get("n_valid"))} / 계획 {metric(data.get("planned_outputs"))}개</p><div class="tags">{badge("모델: "+label(data.get("model_id")))}{badge("코퍼스: "+label(data.get("snapshot_id")))}{badge("평가: "+label(data.get("eval_version")))}{badge("분할: "+label(data.get("split")))}</div><div class="scroll" tabindex="0" aria-label="조건별 측정값 표"><table><thead><tr><th scope="col">지표</th>{''.join(f'<th scope="col">{e(a)}<br><small>{e(n)}</small></th>' for a,n in ARMS.items())}</tr></thead><tbody>{rows}</tbody></table></div><h3>주 비교: 동일 검토에서 온톨로지의 차이</h3><p>원문 지지율 차이 {e(contrasttext)} · 짝지은 과제 {metric(contrast.get("n_paired"))}개</p><p>사람 평가: {e(human)}</p><details><summary>실행 실패 ({len(runtime)})</summary>{bullets(runtime)}</details><details><summary>기획·보류 요건 미달 예시 ({len(failures)})</summary>{bullets(failures)}</details></section>'''+comparison,"eval")


STYLE = """
:root{color-scheme:light;--ink:#142b2e;--muted:#546867;--teal:#066d61;--line:#d5dfdc;--canvas:#f5f7f2;--paper:#fff;--lime:#c8f996;--mono:ui-monospace,SFMono-Regular,Menlo,monospace}
*{box-sizing:border-box}html{scroll-padding-top:20px}body{margin:0;background:var(--canvas);color:var(--ink);font:16px/1.65 -apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo","Malgun Gothic","Noto Sans CJK KR",sans-serif;word-break:keep-all;overflow-wrap:anywhere}a{color:var(--teal);text-decoration:underline;text-underline-offset:3px}a:hover{color:#03493f}a:focus-visible,button:focus-visible,input:focus-visible,textarea:focus-visible,select:focus-visible,summary:focus-visible,[tabindex]:focus-visible{outline:3px solid #367cce;outline-offset:4px}header{background:#fff;border-bottom:1px solid var(--line)}.bar,main,footer{max-width:1210px;margin:auto}.bar{min-height:76px;display:flex;align-items:center;gap:clamp(24px,5vw,88px);padding:0 36px}.brand{font-size:23px;font-weight:750;letter-spacing:-1.3px;display:flex;align-items:center;gap:10px;color:var(--ink);text-decoration:none}.mark{width:35px;height:35px;display:grid;place-items:center;border-radius:10px 4px 10px 4px;background:var(--ink);color:var(--lime);font:bold 26px/1 Georgia,serif;font-style:italic}.bar nav{display:flex;align-self:stretch;gap:26px}.bar nav a{display:flex;align-items:center;text-decoration:none;color:#586967;font-weight:600;font-size:14px;border-bottom:2px solid transparent;padding-top:2px}.bar nav a[aria-current=page]{border-color:var(--teal);color:var(--teal)}.local{margin-left:auto;font-size:12px;white-space:nowrap;color:var(--muted)}.local i{display:inline-block;width:7px;height:7px;border-radius:50%;background:#378260;margin-right:6px}main{padding:32px 36px 60px}.crumb,.cap{font:600 11px/1.5 var(--mono);letter-spacing:1.4px;color:var(--muted)}.crumb span,.cap span{margin:0 6px;color:#6a8f82}.crumb a{text-decoration:none}.hero{padding:39px 0 33px}.kicker{display:flex;align-items:center;gap:9px;font-size:13px;font-weight:680;color:var(--teal);letter-spacing:.05em}.tick{width:19px;height:3px;background:var(--teal)}h1,h2,h3,p{margin:0}h1{font-size:clamp(34px,4.4vw,59px);letter-spacing:-.065em;line-height:1.13;margin:13px 0 14px;font-weight:730}h2{font-size:clamp(23px,2.5vw,33px);line-height:1.3;letter-spacing:-.055em;margin:8px 0 20px}h3{font-size:21px;line-height:1.4;letter-spacing:-.04em;margin:8px 0 12px}p{margin:8px 0 12px;line-height:1.68}.hero p{max-width:760px;color:var(--muted);margin-bottom:0}.compact{padding-top:30px}.small{display:none}.columns{display:grid;grid-template-columns:minmax(0,1.7fr) minmax(250px,1fr);gap:20px;align-items:start}.panel{border:1px solid var(--line);border-radius:16px;background:var(--paper);padding:clamp(20px,2.7vw,34px)}.panel+.panel,.report+.report{margin-top:18px}aside{min-width:0}aside>.panel+.panel{margin-top:16px}.form-panel h2{margin-bottom:24px}.dark{background:#143b36;color:#f4fff8;border-color:#143b36}.dark .cap{color:var(--lime)}.dark h2{font-size:32px;margin:15px 0 20px}.steps{counter-reset:step;list-style:none;padding:0;margin:0}.steps li{position:relative;display:grid;grid-template-columns:30px 1fr;gap:0 10px;padding:9px 0;counter-increment:step}.steps li:before{content:counter(step,decimal-leading-zero);font:12px/23px var(--mono);justify-self:start;color:var(--lime)}.steps b{line-height:1.5}.steps span{grid-column:2;font-size:13px;color:#ccddd4}.button+.report{margin-top:12px}.doc-part{border-bottom:1px solid var(--line);padding:4px 0 8px}.audit-stats{display:flex;flex-wrap:wrap;gap:9px;margin:12px 0 16px}.audit-stat{border:1px solid var(--line);border-radius:9px;background:#f4f7f3;padding:7px 11px;min-width:104px;display:flex;flex-direction:column}.audit-stat b{font-size:22px;line-height:1.3}.audit-claim{border:1px solid var(--line);border-radius:9px;margin:8px 0 12px;padding:12px}.audit-top{display:flex;align-items:center;gap:6px;flex-wrap:wrap}.audit-why{font-size:14px}.audit-good{color:#175b42;background:#e8f5eb;border-color:#b8d9c6}.audit-bad{color:#9c3327;background:#fff0ef;border-color:#ebc0ba}.audit-warn{color:#815613;background:#fff6df;border-color:#e6d39c}.audit-neutral{color:#455a70;background:#eef2f7;border-color:#cbd7e3}.workflow{padding:0;list-style:none}.workflow li{background:#f6f8f4;border:1px solid var(--line);border-radius:8px;padding:9px 12px;margin:5px 0;display:flex;align-items:center;flex-wrap:wrap;gap:9px}.workflow small{flex-basis:100%}.routes{list-style:none;padding:0}.routes li{margin:8px 0;padding:12px;background:#f5f8f5;border:1px solid var(--line);border-radius:8px}.nodes{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-top:5px}.nodes b{background:#e5efe9;color:#1e4f40;border-radius:6px;padding:3px 8px;font-size:13px}.nodes span{font:12px/1.5 var(--mono);color:var(--muted)}.compare{margin-top:20px}.statusline{margin-top:12px;display:flex;flex-wrap:wrap;gap:5px}.examples h3{margin:9px 0 3px}.examples>p{font-size:13px}.examples a{display:flex;align-items:center;justify-content:space-between;border-top:1px solid var(--line);color:var(--ink);text-decoration:none;font-weight:600;padding:12px 0}.examples a span{color:var(--teal)}.muted,small{color:var(--muted)}small{font-size:12px}form fieldset{border:0;padding:0;margin:0 0 14px}legend,.field label{font-size:14px;font-weight:650}legend{padding:0;margin-bottom:6px}.modes{display:flex;gap:9px}.modes label{border:1px solid var(--line);border-radius:7px;flex:1;padding:8px 10px;cursor:pointer;font-size:14px}.modes label:has(input:checked){background:#e8f2ed;border-color:#6c9c89;color:#134c3f}.modes input{accent-color:var(--teal);margin:0 4px 0 0}.field{display:flex;flex-direction:column;gap:5px;margin:13px 0}.field em{font-size:10px;color:var(--teal);font-style:normal;font-weight:600;margin-left:4px}input:not([type=radio],[type=hidden]),textarea,select{border:1px solid #abbbb4;background:#fff;color:var(--ink);border-radius:7px;font:inherit;font-size:15px;line-height:1.5;padding:9px 11px;width:100%;min-width:0}textarea{resize:vertical;min-height:78px}.two,.guide{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}.guide{grid-template-columns:repeat(3,minmax(0,1fr))}.guide .panel+.panel{margin-top:0}form:has(#mode-new:checked) .redesign{display:none}.redesign{background:#f5f8f5;border-left:3px solid var(--teal);padding:1px 14px}.action{display:flex;flex-wrap:wrap;align-items:center;gap:12px;margin-top:20px}button,.button{padding:11px 18px;border:0;border-radius:7px;background:var(--teal);color:white;text-decoration:none;font:inherit;font-weight:650;cursor:pointer;display:inline-block}button:hover,.button:hover{color:white;background:#045349}button span{margin-left:14px}details{border-top:1px solid var(--line);padding:9px 0}summary{cursor:pointer;font-size:14px;font-weight:610;padding:3px 0}summary small{font-weight:400;margin-left:5px}.tags,.jump{display:flex;flex-wrap:wrap;gap:6px;margin-top:14px}.badge{display:inline-block;border:1px solid #c8dcd3;background:#edf4ef;color:#245644;border-radius:99px;font-size:12px;padding:2px 8px}.jump{margin:0 0 18px;gap:8px 20px}.jump a{font-weight:600;font-size:14px}.report>.cap{margin-bottom:4px}.alternative,.claim,.evidence{padding:16px;border:1px solid var(--line);border-radius:10px;min-width:0}.alternative{background:#f7f9f4}.report h3{margin-top:18px}.alternative h3,.evidence h3{margin-top:8px}.claim+.claim,.evidence+.evidence{margin-top:10px}.claim p,.evidence p{white-space:pre-line}.cite,.source{display:inline-block;font-size:13px;margin-right:6px;font-weight:600}.evidence:target{outline:3px solid var(--teal)}dl{display:grid;grid-template-columns:max-content 1fr;gap:4px 16px;font-size:14px}dt{font-weight:600;color:var(--muted)}dd{margin:0}.alert,.warn{background:#ffefd5;color:#694317;border:1px solid #dca955;border-radius:8px;padding:12px 16px;margin:0 0 18px}.lone{margin:32px 0}.lone h1{font-size:34px}.report+.button{margin-top:18px}.scroll{overflow:auto;margin:16px 0}table{border-collapse:collapse;width:100%;font-size:14px;white-space:nowrap}th,td{padding:8px 10px;border-bottom:1px solid var(--line);text-align:right}th:first-child{text-align:left}thead{color:#24493f;background:#ebf2eb}thead small{font-weight:normal}footer{border-top:1px solid var(--line);display:flex;justify-content:space-between;align-items:center;gap:12px;padding:20px 36px 32px;font-size:12px;color:var(--muted)}footer b{color:var(--ink);margin-right:11px}.skip{position:absolute;top:-90px;left:10px;background:white;padding:7px;z-index:2}.skip:focus{top:10px}
@media(max-width:760px){.bar{min-height:62px;flex-wrap:wrap;gap:10px 16px;padding:9px 16px 0}.brand{font-size:20px}.mark{width:30px;height:30px;font-size:23px}.bar nav{margin-left:auto;gap:13px}.bar nav a{min-height:44px;font-size:13px}.local{display:none}main{padding:22px 16px 40px}.hero{padding:24px 0}.columns,.guide{grid-template-columns:minmax(0,1fr)}.small{display:none}.panel{padding:19px}.dark h2 br{display:none}.two{gap:10px}.report .two{grid-template-columns:minmax(0,1fr)}.guide{gap:12px}.action{align-items:flex-start;flex-direction:column}footer{padding:16px;flex-direction:column;align-items:flex-start}dl{grid-template-columns:minmax(0,105px) minmax(0,1fr);gap:7px}}
@media(max-width:440px){.small{display:block}.two{grid-template-columns:minmax(0,1fr);gap:0}.modes label{font-size:13px}.bar nav{gap:10px}.brand{gap:6px}.hero h1{font-size:36px}}
@media print{header,.jump,footer,.button,.skip{display:none}main{max-width:none;padding:0}.panel{border-color:#ccc}.claim,.alternative,.evidence{break-inside:avoid}.report+.report{margin-top:10px}}
"""
