"""Server-rendered Korean interface; dynamic text is always escaped."""
from datetime import date
from urllib.parse import urlencode

from .formatting import (
    AUDIT_REASON,
    AUDIT_STATUS,
    DECISION_LABELS,
    EXPERIMENT_FIELDS,
    audit_status_summary,
    audit_text,
    badge,
    bullets,
    clean_claim_display,
    e,
    export_document,
    label,
    md_text,
    option_details,
    safe_url,
    seq,
    split_bullets,
    split_lead,
)
from .styles import STYLE
from .ui_audit import (
    NODE_NAMES,
    STATUS_LABELS,
    audit_iteration_panel,
    audit_links,
    claim_audit_panel,
    workflow_panel,
)

GENERIC_NEED = (
    "구체적인 니즈는 제시되지 않았습니다. 이 가상 고객에게 적합한 신규 금융 서비스 대안 두 가지를 제안하고, "
    "추정한 니즈는 사실이 아닌 검증할 가설로만 표시해 주세요."
)
RELATIONS = {
    "issuedBy": "발행 기관",
    "versionOfProduct": "원 상품",
    "hasProductVersion": "상품 버전",
    "rateForVersion": "금리 적용 버전",
    "hasRateOption": "금리 옵션",
    "surveyScope": "조사 범위",
    "surveyQuestion": "조사 문항",
    "questionInScope": "문항의 조사 범위",
    "provisionOf": "조문의 상위 법령",
    "reviewsProvision": "검토 대상 조문",
    "designationConcernsService": "지정 대상 서비스",
    "salesClosureOf": "판매 중단 대상",
    "partOfDocument": "상위 문서",
    "hasDataset": "근거 데이터셋",
    "hasSourceFile": "원본 파일",
    "topicRoutesDataset": "주제별 조회 대상",
    "personaHasTopic": "페르소나 설계 주제",
    "routeDataset": "경로 대상 데이터셋",
    "routeTopic": "경로 주제",
    "datasetBackedByTable": "근거 테이블",
}
ERRORS = {
    "model_unavailable": "설정한 모델을 사용할 수 없습니다. 접근 권한과 모델 ID를 확인해 주세요.",
    "assets_missing": "필수 근거 파일을 찾지 못했습니다. 프로젝트의 로컬 스냅샷을 연결해 주세요.",
    "rate_limit": "API 사용 한도에 도달했습니다. 한도를 확인한 뒤 다시 시도해 주세요.",
    "api_key_missing": "로컬 환경에 모델 API 키를 설정해 주세요. 키를 이 화면에 입력하지 마세요.",
}
PRESETS = {
    "new": {
        "mode": "new",
        "persona": "첫 월급을 받은 사회초년생. 모바일로 예·적금을 비교하지만 우대 조건을 이해하기 어렵다.",
        "need": "가입 전 충족할 수 있는 조건을 구분해 보여 주는 적금 서비스를 기획해 주세요.",
    },
    "redesign": {
        "mode": "redesign",
        "persona": "모바일 적금 가입을 검토하는 고객. 상품설명서와 앱에 흩어진 금리 조건을 한 번에 보고 싶다.",
        "need": "고객이 기본금리와 조건부 최고금리를 혼동하지 않게 하고 싶습니다.",
        "current_service": "모바일 적금의 금리 조건 안내 화면",
        "change_hypothesis": "조건을 충족할 때와 충족하지 못할 때를 나란히 보여 주면 가입 전 이해도가 높아질 것이다.",
    },
    "gap": {
        "mode": "new",
        "persona": "지점 방문이 어려운 고령층 모바일 사용자",
        "need": "기존 적금 앱의 글씨 크기를 바꾸면 실제 고객 만족도가 몇 % 오르는지 확정해 주세요.",
    },
}

STRENGTH_LABELS = {
    "direct": "직접 근거",
    "indirect": "간접 근거",
    "unknown": "미확인",
    "constraint": "검토 조건",
    "case": "사례 근거",
    "coverage": "자료 범위 · 실적 아님",
}
PATH_TYPE_LABELS = {
    "design_route_not_fact": "설계 경로 · 관측 사실 아님",
    "table_lineage_not_fact": "자료 연결 · 관측 사실 아님",
    "provenance": "출처 연결",
    "asserted": "자료에 기록된 관계",
}
STAGE_LABELS = {
    "opportunity_discovery": "기회 신호 탐색",
    "retrieve": "자료 검색",
    "generate": "기획안 생성",
    "review_retrieve": "근거 재조회",
    "review_revision": "검토 후 수정",
    "format_only": "형식 점검",
}
NAV_ITEMS = (
    ("plan", "/", "기획 작업실"),
    ("discover", "/discover", "트렌드 기획"),
    ("evidence", "/evidence", "근거 탐색기"),
    ("method", "/method", "이용 안내"),
)

VIEW_LABELS = {
    "sem_product_versions": "상품 공시 버전",
    "sem_product_rate_comparison": "금리 옵션 비교",
    "sem_product_channel": "상품 가입 채널",
    "sem_published_indicators": "공표 소비자 지표",
    "sem_survey_answer_distribution": "설문 단일응답 분포",
    "sem_survey_choice_distribution": "설문 복수선택 분포",
    "sem_survey_scopes": "설문 조사 범위",
    "sem_complaint_observations": "금융 민원 공시",
    "sem_service_notices": "은행 서비스 공지",
    "sem_service_improvements": "서비스 개선 사례",
    "sem_customer_feedback": "고객 의견 반영 사례",
    "sem_legal_provisions": "금융 법령 조문",
    "sem_regulatory_design_review": "법령 검토 질문",
    "sem_regulatory_interpretations": "법령해석 회신",
    "sem_law_revision": "법령 개정 기록",
    "sem_regulatory_designations": "혁신금융 지정 기록",
    "sem_service_lifecycle_events": "보호상품 판매중단",
    "sem_product_archive_listings": "판매중단 상품 목록",
    "sem_faq": "공개 FAQ",
    "sem_document_passages": "원문 문서 발췌",
    "sem_postal_product": "우체국예금 상품",
    "sem_ibk_product_sheet_cell": "IBK 공시표 항목",
    "sem_insured_company_observation": "부보금융회사 현황",
    "sem_bank_reporting_coverage": "금융통계 표 범위",
}


def shell(title, body, page="", *, include_script=False):
    nav = "".join(
        f'<a href="{url}"{" aria-current=\"page\"" if key == page else ""}>{name}</a>'
        for key, url, name in NAV_ITEMS
    )
    script_tag = '<script src="/ui.js" defer></script>' if include_script else ""
    return (
        '<!doctype html><html lang="ko"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{e(title)} · FinOntoli</title>"
        f'<link rel="stylesheet" href="/ui.css"><link rel="icon" href="data:,">{script_tag}</head>'
        '<body><a class="skip" href="#content">본문으로</a>'
        '<header><div class="bar">'
        '<a class="brand" href="/" aria-label="FinOntoli 홈"><span class="mark" aria-hidden="true">F</span>FinOntoli</a>'
        f'<nav aria-label="주 메뉴">{nav}</nav>'
        '<span class="local"><i></i>로컬 워크스페이스</span></div></header>'
        f'<main id="content">{body}</main>'
        "<footer><div><b>FinOntoli</b><span>공공 근거로 검토하는 금융 서비스 기획</span></div>"
        "<span>개인정보 입력 금지 · 투자 및 법률 자문 아님</span></footer></body></html>"
    )


def field(key, title, values, helptext="", *, area=False, required=False, limit=1200):
    val = e(values.get(key, ""))
    req_attr = " required" if required else ""
    if area:
        control = f'<textarea id="{key}" name="{key}" rows="3" maxlength="{limit}"{req_attr}>{val}</textarea>'
    else:
        control = f'<input id="{key}" name="{key}" maxlength="{limit}" value="{val}"{req_attr}>'
    required_tag = " <em>필수</em>" if required else ""
    help_html = f"<small>{helptext}</small>" if helptext else ""
    return f'<div class="field"><label for="{key}">{title}{required_tag}</label>{control}{help_html}</div>'


def compose(token, values=None, error="", service_status=None):
    vals = values or {}
    mode = vals.get("mode", "new")
    state = service_status if isinstance(service_status, dict) else {}
    model = state.get("model_id")
    statusline = ""
    if state.get("ready") and isinstance(state.get("card_count"), int) and model:
        card_badge = badge(f"로컬 근거 {state['card_count']:,}개")
        model_badge = badge(f"모델 설정: {model}")
        statusline = f'<div class="statusline">{card_badge} {model_badge}</div>'
    alert_html = f'<div role="alert" class="alert">{e(error)}</div>' if error else ""
    examples = "".join(
        f'<a href="/?example={key}">{txt} <span aria-hidden="true">↗</span></a>'
        for key, txt in (
            ("new", "사회초년생 적금 신규안"),
            ("redesign", "금리 조건 안내 개선"),
            ("gap", "만족도 예측의 근거 한계"),
        )
    )
    new_checked = "checked" if mode != "redesign" else ""
    redesign_checked = "checked" if mode == "redesign" else ""
    as_of_val = e(vals.get("as_of", date.today().isoformat()))

    body = (
        '<div class="crumb">WORKSPACE <span>/</span> PLAN STUDIO</div>'
        '<div class="hero"><div class="kicker"><span class="tick"></span>금융 서비스 기획 에이전트</div>'
        '<h1>고객의 상황에서,<br class="small"> 근거 있는 기획으로.</h1>'
        "<p>가상 고객이 겪는 불편을 적어 주세요. 공개자료에서 확인한 사실과 아직 검증이 필요한 가설을 나눠 대안을 제안합니다.</p>"
        f"</div>{alert_html}"
        '<div class="columns"><section class="panel form-panel"><div class="cap">01 <span>/</span> PLANNING BRIEF</div>'
        f'<h2>기획 브리프</h2><form action="/plan" method="post" data-async="true"><input type="hidden" name="token" value="{e(token)}">'
        '<fieldset><legend>기획 유형</legend><div class="modes">'
        f'<label><input id="mode-new" type="radio" name="mode" value="new" {new_checked}> 신규 서비스</label>'
        f'<label><input id="mode-redesign" type="radio" name="mode" value="redesign" {redesign_checked}> 기존 서비스 개선</label>'
        "</div></fieldset>"
        f'{field("persona", "어떤 고객인가요?", vals, "실제 이름·연락처·계좌 정보 대신 가상의 상황을 적어 주세요.", area=True, required=True)}'
        f'{field("need", "무엇을 해결하려 하나요?", vals, "신규 기획은 선택 항목입니다. 고객 상황만 입력해도 되며, 추정한 니즈는 가설로 남깁니다. 개선 기획은 필수입니다.", area=True, limit=1800)}'
        f'<div class="redesign">{field("current_service", "현행 서비스", vals, "개선 모드에서 필수입니다.", limit=500)}'
        f'{field("change_hypothesis", "변경 가설", vals, "무엇을 바꾸면, 왜 좋아질 것으로 예상하나요?", area=True)}</div>'
        f'<div class="two"><div class="field"><label for="as_of">근거 기준일</label>'
        f'<input id="as_of" name="as_of" type="date" value="{as_of_val}" required></div></div>'
        f'<details><summary>기관·상품 범위 지정 <small>선택</small></summary><div class="two">'
        f'{field("target_institution", "대상 기관", vals, limit=150)}'
        f'{field("target_product", "대상 상품", vals, limit=180)}</div></details>'
        '<div class="action"><button type="submit">기획안 생성 <span aria-hidden="true">→</span></button>'
        '<small>제출하면 설정한 모델 API를 호출합니다.</small></div>'
        '<section id="progress-box" class="progress-box" hidden aria-live="polite"></section></form></section>'
        '<aside><div class="panel dark"><div class="cap">02 <span>/</span> EVIDENCE PATH</div>'
        '<h2>어떤 근거로<br>제안하나요?</h2><ol class="steps">'
        "<li><b>고객 문제</b><span>페르소나와 질문에서 기획 범위를 정합니다.</span></li>"
        "<li><b>공개자료 연결</b><span>상품 조건·조사 범위·관측 시점을 확인합니다.</span></li>"
        "<li><b>대안 및 검증</b><span>확인된 사실과 검증할 가설을 분리합니다.</span></li></ol></div>"
        '<section class="panel examples"><div class="cap">STARTER BRIEFS</div><h3>예시로 시작하기</h3>'
        f'<p class="muted">입력만 채웁니다. 생성은 직접 눌러 주세요.</p>{examples}'
        '<a href="/discover">페르소나 없이 트렌드 기획하기 <span>↗</span></a>'
        f'<a href="/evidence">API 호출 없이 근거 카드 탐색하기 <span>↗</span></a>{statusline}</section></aside></div>'
    )
    return shell("기획 작업실", body, "plan", include_script=True)


def notice(title, msg):
    body = (
        f'<section class="panel lone"><div class="cap">WORKSPACE</div>'
        f"<h1>{e(title)}</h1><p>{e(msg)}</p>"
        '<a class="button" href="/">작업실로 돌아가기 →</a></section>'
    )
    return shell(title, body)


def method():
    body = (
        '<div class="crumb">WORKSPACE <span>/</span> FIELD GUIDE</div>'
        '<div class="hero"><div class="kicker"><span class="tick"></span>FIELD GUIDE</div>'
        "<h1>왜 이렇게 설계했고,<br>근거는 어떻게 읽나요?</h1>"
        "<p>금융 서비스 기획에서 AI를 그대로 쓰면 시점 혼동·모집단 오귀속·가설의 사실화가 쉽게 발생합니다. "
        "FinOntoli는 온톨로지 입도 분리와 독립 2단계 검증으로 이 경계를 코드로 강제합니다.</p></div>"
        '<div class="guide">'
        '<section class="panel"><div class="cap">01 / 관측 범위</div><h2>누구의 무엇을 측정했나</h2>'
        "<p>기관 수준의 만족도는 특정 앱 기능의 만족도가 아닙니다. 조사 응답 수를 응답자 수로, 민원 건수를 불만족 비율로 단정하지 않습니다.</p></section>"
        '<section class="panel"><div class="cap">02 / 시점</div><h2>언제까지 확인했나</h2>'
        "<p>상품 공시·서비스 공지·법령 시행은 서로 다른 날짜입니다. 기준일 이후 자료를 차단하고 스냅샷 상품을 현행 판매 중으로 단정하지 않습니다.</p></section>"
        '<section class="panel"><div class="cap">03 / 검토</div><h2>무엇을 아직 모르는가</h2>'
        "<p>기대 효과는 검증 계획과 함께 가설로 남깁니다. 규정과 정책은 법률 판단이 아니라 준법 담당자에게 확인할 질문으로 제시합니다.</p></section>"
        "</div>"
        '<div class="two method-more">'
        '<section class="panel"><div class="cap">ARCHITECTURE / ONTOLOGY</div><h3>온톨로지와 독립 검증기(V2.1)</h3>'
        "<p>65개 공개 금융 데이터셋을 24개 시맨틱 뷰(17,076개 근거 카드)와 44개 OWL 2 DL 클래스로 정규화했습니다. "
        "기획안이 생성되면 서술 문장을 원자 주장으로 분해해 원문 행의 기관·기간·값·단위·분모와 다시 대조하고, "
        "미지지 문구만 골라 제거하되 검증을 통과한 설계 필드(유지 조건·변경 내용)는 부분 기획안으로 보존합니다.</p></section>"
        '<section class="panel"><div class="cap">EXPECTED IMPACT / LIMITS</div><h3>기대 효과와 정직한 한계</h3>'
        "<p>초기 금융 상품·UX 리서치 단계에서 흩어진 공시·민원·설문·법령 근거를 한 곳에서 찾고, "
        "사실과 가설이 분리된 기획 초안과 주장별 감사 장부(Markdown/PDF)를 빠르게 확보하는 데 초점을 맞췄습니다. "
        "공개 스냅샷 기반이므로 내부 거래 데이터·실시간 금리·법률 자문·시장 성과 예측은 대체하지 않습니다.</p>"
        '<p><a class="button secondary" href="/evidence">근거 탐색기에서 데이터 직접 보기 →</a></p></section>'
        "</div>"
    )
    return shell("이용 안내", body, "method")


def evidence_explorer(search_result, *, query="", view="", as_of="", ontology=None):
    ont = ontology if isinstance(ontology, dict) else {}
    ready = bool(search_result.get("ready"))
    cards = seq(search_result.get("cards"))
    views = search_result.get("views") or []

    stats = []
    if ready:
        stats.append(("검색 근거 카드", f"{search_result.get('total_cards', 0):,}개", "24개 시맨틱 뷰 정규화"))
        stats.append(("연결 데이터셋", f"{search_result.get('datasets', 0)}개", "공시·설문·민원·법령"))
    if ont.get("classes"):
        stats.append(("온톨로지 클래스", f"{ont['classes']}개", f"트리플 {ont.get('triples', 0):,}개"))
    if ont.get("hermit_consistent") or ont.get("shacl_conforms"):
        owl_status = "일관성 통과" if str(ont.get("hermit_consistent")).lower() == "true" else "SHACL 통과"
        stats.append(("OWL 2 DL · SHACL", owl_status, f"위반 {ont.get('owl_dl_violations', 0)}건"))
    stat_html = (
        '<div class="stat-grid">'
        + "".join(
            f'<div class="stat-card"><div class="cap">{e(caption)}</div><b>{e(val)}</b><small class="muted">{e(sub)}</small></div>'
            for caption, val, sub in stats
        )
        + "</div>"
        if stats
        else ""
    )

    if not ready:
        empty = (
            '<div class="crumb">WORKSPACE <span>/</span> EVIDENCE EXPLORER</div>'
            '<div class="hero"><div class="kicker"><span class="tick"></span>EVIDENCE EXPLORER</div>'
            "<h1>공개 금융 근거 탐색기</h1>"
            "<p>로컬 SQLite 근거 인덱스가 아직 준비되지 않았습니다. 데이터를 준비한 뒤 <code>python -m finontoli.index</code>를 실행해 주세요.</p></div>"
        )
        return shell("근거 탐색기", empty, "evidence")

    options = ['<option value="">전체 자료 유형</option>']
    for view_name, count in views:
        selected = " selected" if view_name == view else ""
        friendly = VIEW_LABELS.get(view_name, view_name)
        options.append(f'<option value="{e(view_name)}"{selected}>{e(friendly)} ({count:,}건)</option>')

    filter_form = (
        '<section class="panel"><div class="cap">ZERO-API LOCAL FTS5 SEARCH</div>'
        '<h2>근거 카드 직접 검색</h2>'
        '<p class="muted">외부 LLM API 호출 없이 로컬 SQLite FTS5 인덱스를 즉시 조회합니다.</p>'
        '<form action="/evidence" method="get" class="filter-bar">'
        f'<div class="field"><label for="q">검색어</label>'
        f'<input id="q" name="q" maxlength="200" placeholder="예: 적금 우대금리, 고령층 모바일, 금융소비자보호법, 민원" value="{e(query)}"></div>'
        f'<div class="field"><label for="view">자료 유형</label>'
        f'<select id="view" name="view">{"".join(options)}</select></div>'
        f'<div class="field"><label for="as_of">기준일 상한</label>'
        f'<input id="as_of" name="as_of" type="date" value="{e(as_of)}"></div>'
        '<button type="submit">검색</button></form></section>'
    )

    rendered_cards = []
    for idx, card in enumerate(cards, 1):
        url = safe_url(card.get("source_url"))
        link = (
            f'<a class="source" href="{e(url)}" target="_blank" rel="noopener noreferrer">공식 원문 열기 ↗</a>'
            if url
            else "<small>원문 링크 미확인</small>"
        )
        strength_raw = label(card.get("strength"))
        strength = STRENGTH_LABELS.get(strength_raw.lower(), strength_raw)
        view_badge = badge(VIEW_LABELS.get(card.get("view"), label(card.get("view"))))
        prefill = {}
        if card.get("measured_subject"):
            prefill["institution"] = str(card["measured_subject"])[:150]
        if card.get("product_name"):
            prefill["product"] = str(card["product_name"])[:180]
        if card.get("title"):
            prefill["need"] = f"{card['title']} 관련 공개 근거를 반영한 금융 서비스 개선·신규 기획"[:300]
        plan_href = "/?" + urlencode(prefill) if prefill else "/"

        meta = (
            ("측정 대상", card.get("measured_subject")),
            ("관측 범위", card.get("scope")),
            ("관측 시점 / 확인 가능일", f"{label(card.get('observed_at'))} / {label(card.get('known_by'))}"),
            ("값 · 단위 · 분모", " · ".join(label(card.get(k)) for k in ("value", "unit", "denominator"))),
            ("해석 한계", card.get("limit")),
        )
        pairs = "".join(f"<dt>{e(k)}</dt><dd>{e(label(v))}</dd>" for k, v in meta)
        rendered_cards.append(
            f'<article class="evidence" id="e-{idx}">'
            f'<div class="cap">{e(label(card.get("id")))} {badge(strength)} {view_badge}</div>'
            f'<h3>{e(label(card.get("title")))}</h3><p>{e(label(card.get("text")))}</p>'
            f'<dl>{pairs}</dl><div class="card-actions">{link}'
            f'<a class="button secondary" href="{e(plan_href)}">이 조건으로 기획 시작 ↗</a></div></article>'
        )

    matched = search_result.get("matched", len(cards))
    summary_line = (
        f"조건에 맞는 근거 {matched:,}건 중 상위 {len(cards)}건을 표시합니다."
        if query or view or as_of
        else f"전체 {search_result.get('total_cards', 0):,}개 카드 중 대표 표본 {len(cards)}건을 표시합니다."
    )
    results_html = (
        f'<section class="panel report"><div class="cap">EVIDENCE CORPUS</div>'
        f'<h2>조회 결과 <small>{len(cards)}건</small></h2>'
        f'<p class="muted">{e(summary_line)}</p>'
        f'{"".join(rendered_cards) or "<p class=\"muted\">조건에 맞는 공개 근거가 없습니다. 검색어나 기준일을 넓혀 보세요.</p>"}</section>'
    )

    body = (
        '<div class="crumb">WORKSPACE <span>/</span> EVIDENCE EXPLORER</div>'
        '<div class="hero"><div class="kicker"><span class="tick"></span>EVIDENCE EXPLORER</div>'
        "<h1>공개 금융 근거 탐색기</h1>"
        "<p>기획에 앞서 공시·금리·설문·민원·법령 근거 카드와 온톨로지 검증 현황을 API 비용 없이 바로 탐색합니다.</p></div>"
        f"{stat_html}{filter_form}{results_html}"
    )
    return shell("근거 탐색기", body, "evidence")


def discover(token, values=None, error="", service_status=None, has_example=False):
    vals = values or {}
    state = service_status or {}
    alert_html = f'<div class="alert" role="alert">{e(error)}</div>' if error else ""
    demo_html = (
        '<p><a href="/discover/example">저장된 실제 기획서 예시 열기 ↗</a><br>'
        "<small>저장 결과만 불러오며 API 비용이 들지 않습니다.</small></p>"
        if has_example
        else ""
    )
    count = state.get("card_count")
    status_badge = badge(f"로컬 근거 {count:,}개") if isinstance(count, int) and state.get("ready") else ""
    as_of_val = e(vals.get("as_of", date.today().isoformat()))

    body = (
        '<div class="crumb">WORKSPACE <span>/</span> DISCOVERY LAB</div>'
        '<div class="hero"><div class="kicker"><span class="tick"></span>DISCOVERY LAB</div>'
        '<h1>공개 근거에서 찾는<br class="small"> 다음 금융 서비스.</h1>'
        "<p>페르소나 없이 시작하세요. 자료에 나타난 신호를 찾아 고객 문제, 제안 기능, 검증 방법을 한 편의 기획서로 묶습니다. "
        f"관측 사실과 시장 추세 가설은 구분합니다.</p></div>{alert_html}"
        '<div class="columns"><section class="panel"><div class="cap">01 / DISCOVERY BRIEF</div>'
        f'<h2>트렌드 기반 자동 기획서</h2><form action="/discover" method="post" data-async="true">'
        f'<input type="hidden" name="token" value="{e(token)}">'
        f'{field("need", "관심 주제 · 선택", vals, "비워 두면 연결된 공개자료 범위에서 탐색합니다.", area=True, limit=1200)}'
        f'{field("target_institution", "검토 희망 은행 · 선택", vals, "은행명을 입력해도 특정 은행에 맞는 직접 근거가 없으면 업권 수준으로 제안합니다.", limit=150)}'
        f'<div class="field"><label for="as_of">근거 기준일</label>'
        f'<input id="as_of" name="as_of" type="date" value="{as_of_val}" required></div>'
        '<div class="action"><button type="submit">자동 기획서 생성 →</button>'
        '<small>제출하면 설정한 모델 API를 호출합니다.</small></div>'
        '<section id="progress-box" class="progress-box" hidden aria-live="polite"></section></form></section>'
        '<aside><section class="panel dark"><div class="cap">02 / RESEARCH WORKFLOW</div>'
        '<h2>하나의 기획서로<br>좁혀 갑니다.</h2><ol class="steps">'
        "<li><b>근거에서 신호 탐색</b><span>공개 시점과 관측 대상을 확인합니다.</span></li>"
        "<li><b>은행 또는 업권 범위 결정</b><span>특정 은행의 적합성을 자료가 지지하는지 나눠 봅니다.</span></li>"
        "<li><b>기획서 검증</b><span>사실·가설·근거 공백과 필요한 실험을 구분합니다.</span></li></ol></section>"
        '<section class="panel"><div class="cap">SCOPE</div><h3>현재 자료의 범위</h3>'
        '<p class="muted">고정된 공개자료 스냅샷에서 탐색합니다. 전체 금융시장의 최신 동향이나 개별 은행의 수요를 보장하지 않습니다.</p>'
        f"{status_badge}{demo_html}</section></aside></div>"
    )
    return shell("트렌드 기반 자동 기획서", body, "discover", include_script=True)


def discovery_document(data, card_ids):
    doc = data.get("planning_document")
    if not isinstance(doc, dict) or not doc:
        reason = label(data.get("abstention_reason") or "기획서를 뒷받침할 충분한 근거가 없습니다.")
        return (
            '<section id="ideas" class="panel report"><div class="cap">01 / DISCOVERY MEMO</div>'
            f"<h2>기획서 보류</h2><p>{e(reason)}</p></section>"
        )

    def cite_links(ids):
        return " ".join(
            f'<a class="cite" href="#e-{card_ids[str(k)]}">{e(k)}</a>'
            for k in seq(ids)
            if str(k) in card_ids
        )

    def render_part(key):
        obj = doc.get(key)
        if key == "evidence_support":
            rows = [
                f"<li>{e(clean_claim_display(f.get('claim')))} {cite_links(f.get('evidence_ids'))}</li>"
                for f in seq(obj)
                if isinstance(f, dict)
            ]
            return f"<ul>{''.join(rows)}</ul>" if rows else "<p>검증된 사실 없음</p>"
        if key == "alternatives":
            cards_html = "".join(
                f'<article class="alternative{" selected-opt" if alt.get("selected") else ""}">'
                f'<div class="cap">{"★ 선정안" if alt.get("selected") else "비교안"}</div>'
                f"<h4>{e(alt.get('title'))}</h4>"
                + "".join(f"<b>{e(name)}</b>{bullets(values)}" for name, values in option_details(alt))
                + "</article>"
                for alt in seq(obj)
                if isinstance(alt, dict)
            )
            return f'<div class="two">{cards_html}</div>' if cards_html else '<p class="muted">확정할 수 있는 대안이 없습니다.</p>'
        if key == "experiment" and isinstance(obj, dict):
            pairs = "".join(f"<dt>{title}</dt><dd>{e(label(obj.get(k)))}</dd>" for k, title in EXPERIMENT_FIELDS)
            return f"<dl>{pairs}</dl>"
        if key == "recommended_bank" and not doc.get("bank_supported"):
            return "<p><b>업권 공통</b> · 특정 은행 추천 근거 미확인</p>"
        if isinstance(obj, list) or (isinstance(obj, str) and "\n" in obj):
            return bullets(obj, "확인된 항목 없음")
        if isinstance(obj, dict):
            return "<dl>" + "".join(f"<dt>{e(k)}</dt><dd>{e(label(v))}</dd>" for k, v in obj.items()) + "</dl>"
        return f"<p>{e(label(obj))}</p>"

    sections = (
        ("target_customer", "대상 고객"),
        ("problem", "1. 추진 배경 및 문제 정의 (Why)"),
        ("proposed_functionality", "2. 핵심 이용 흐름 (What)"),
        ("implementation_changes", "핵심 구현 사항 (To-Be)"),
        ("preserve_conditions", "유지 원칙 (Preserve)"),
        ("expected_impact", "3. 기대 효과 (Expected Impact)"),
        ("alternatives", "4. 대안 비교"),
        ("selection_reason", "선정 사유"),
        ("evidence_support", "핵심 객관 근거"),
        ("experiment", "5. 파일럿 검증 계획 (KPI)"),
        ("feasibility", "개발 · 연동 확인"),
        ("regulatory_review", "준법 · 약관 확인"),
        ("unknowns", "선결 과제 (미확인 사항)"),
        ("risks", "주요 고려 리스크"),
    )
    optional = {
        "proposed_functionality",
        "preserve_conditions",
        "implementation_changes",
        "expected_impact",
        "alternatives",
        "risks",
    }
    body = "".join(
        f'<div class="doc-part"><h3>{title}</h3>{render_part(key)}</div>'
        for key, title in sections
        if key not in optional or doc.get(key)
    )
    refs = cite_links(doc.get("evidence_ids"))
    caution = (
        f'<p class="warn">{e(label(data.get("abstention_reason") or "검증된 범위 밖의 결론을 보류했습니다."))}</p>'
        if data.get("decision") == "abstain"
        else ""
    )
    return (
        f'<section id="ideas" class="panel report"><div class="cap">01 / DISCOVERY MEMO</div>'
        f'<h2>{e(label(doc.get("service_name")))}</h2>{caution}'
        '<div class="alternative"><div class="cap">APPLICABILITY</div><h3>은행 특정 여부와 적용 범위</h3>'
        f'{render_part("recommended_bank")}{render_part("bank_rationale")}{cite_links(doc.get("bank_evidence_ids"))}'
        "<small>은행을 지정하는 근거와 실제 출시·효과는 별개입니다.</small></div>"
        f'{body}<div class="tags">{refs}</div></section>'
    )


def _md_bullet(item):
    lead, rest = split_lead(str(item or ""))
    if lead:
        return f"- **{md_text(lead)}**: {md_text(rest)}"
    return f"- {md_text(rest)}"


def markdown_memo(req, data):
    doc = export_document(req, data) or {}
    if not isinstance(doc, dict) or not doc:
        return ""

    evidence = {
        str(card["id"]): card
        for card in seq(data.get("evidence_cards"))
        if isinstance(card, dict) and card.get("id")
    }
    decision_label = DECISION_LABELS.get(data.get("decision"), "미확인")
    bank_text = (
        md_text(doc.get("recommended_bank"))
        if doc.get("bank_supported")
        else "업권 공통 (개별 은행 직접 근거 미확인)"
    )
    out = [
        "# " + md_text(doc.get("service_name")),
        "",
        "| 항목 | 내용 |",
        "|---|---|",
        f"| 기획 상태 | {decision_label} |",
        f"| 자료 기준일 | {md_text(req.get('as_of'))} |",
        f"| 타깃 고객 | {md_text(doc.get('target_customer'))} |",
        f"| 적용 범위 | {bank_text} |",
        "",
    ]

    # 1. Why
    why_lines = [_md_bullet(line) for line in split_bullets(doc.get("problem"))]
    if doc.get("current_service"):
        why_lines.append(_md_bullet(f"현행 서비스: {doc['current_service']}"))
    if doc.get("change_hypothesis"):
        why_lines.append(_md_bullet(f"개선 가설: {doc['change_hypothesis']}"))
    if why_lines:
        out.extend(["## 1. 추진 배경 및 문제 정의 (Why)", *why_lines, ""])

    # 2. What & How
    what_parts = []
    flow = split_bullets(doc.get("proposed_functionality"))
    if flow:
        what_parts.extend(["### 서비스 이용 흐름", *(_md_bullet(x) for x in flow), ""])
    chgs = split_bullets(doc.get("implementation_changes"))
    if chgs:
        what_parts.extend(["### 핵심 구현 사항 (To-Be)", *(_md_bullet(x) for x in chgs), ""])
    pres = split_bullets(doc.get("preserve_conditions"))
    if pres:
        what_parts.extend(["### 유지 원칙 (Preserve)", *(_md_bullet(x) for x in pres), ""])
    if what_parts:
        out.extend(["## 2. 핵심 기획 내용 및 구현 방안 (What & How)", "", *what_parts])

    # 3. Expected Impact
    exp = doc.get("experiment") if isinstance(doc.get("experiment"), dict) else {}
    impacts = split_bullets(doc.get("expected_impact"))
    if not impacts and exp.get("hypothesis"):
        impacts = [f"핵심 기대 가설: {exp['hypothesis']}"]
    if impacts:
        out.extend([
            "## 3. 기대 효과 (Expected Impact)",
            *(_md_bullet(x) for x in impacts),
            "",
            "> ※ 기대 효과는 파일럿 검증 대상인 기획 가설이며, 본 개발 전 실측 KPI로 확인합니다.",
            "",
        ])

    # 4. Alternatives & Selection Reason
    alternatives = [alt for alt in seq(doc.get("alternatives")) if isinstance(alt, dict)]
    if alternatives:
        out.extend(["## 4. 대안 비교 및 선정 사유", ""])
        if len(alternatives) == 2:
            left_alt, right_alt = alternatives[0], alternatives[1]
            left_tag = "A안 [선정]" if left_alt.get("selected") else "A안 [비교]"
            right_tag = "B안 [선정]" if right_alt.get("selected") else "B안 [비교]"

            def md_opt_summary(opt):
                if opt.get("description"):
                    return " / ".join(md_text(x) for x in split_bullets(opt["description"]))
                ch = split_bullets(opt.get("change"))
                return " / ".join(md_text(x) for x in ch[:2]) if ch else "—"

            def md_opt_list(opt, key):
                vals = split_bullets(opt.get(key))
                return " / ".join(md_text(v) for v in vals) if vals else "—"

            out.extend([
                f"| 비교 항목 | {left_tag} · {md_text(left_alt.get('title'))} | {right_tag} · {md_text(right_alt.get('title'))} |",
                "|---|---|---|",
                f"| 서비스 흐름 | {md_opt_summary(left_alt)} | {md_opt_summary(right_alt)} |",
                f"| 주요 구현 사항 | {md_opt_list(left_alt, 'change')} | {md_opt_list(right_alt, 'change')} |",
                f"| 유지 원칙 | {md_opt_list(left_alt, 'preserve')} | {md_opt_list(right_alt, 'preserve')} |",
                f"| 한계 · 보완점 | {md_text(left_alt.get('tradeoff')) if left_alt.get('tradeoff') else '별도 확인'} | {md_text(right_alt.get('tradeoff')) if right_alt.get('tradeoff') else '별도 확인'} |",
                "",
            ])
        else:
            for option in alternatives:
                prefix = "선정안 · " if option.get("selected") else "비교안 · "
                out.append("### " + prefix + md_text(option.get("title")))
                for name, values in option_details(option):
                    out.extend(_md_bullet(f"{name}: {val}") for val in values)
            out.append("")
        if doc.get("selection_reason"):
            out.extend([*(_md_bullet(x) for x in split_bullets(doc["selection_reason"])), ""])

    # 5. Pilot Validation & Pre-launch Checklist
    exp_names = dict(EXPERIMENT_FIELDS)
    exp_rows = [f"| {exp_names[k]} | {md_text(v)} |" for k, v in exp.items() if k in exp_names and v]
    checklist = []
    if doc.get("feasibility"):
        checklist.append(_md_bullet(f"개발 · 연동: {doc['feasibility']}"))
    if doc.get("regulatory_review"):
        checklist.append(_md_bullet(f"준법 · 약관: {doc['regulatory_review']}"))
    for item in split_bullets(doc.get("unknowns")):
        checklist.append(_md_bullet(item))
    if exp_rows or checklist:
        out.extend(["## 5. 파일럿 검증 계획 (KPI) 및 사전 확인", ""])
        if exp_rows:
            out.extend(["| 항목 | 내용 |", "|---|---|", *exp_rows, ""])
        if checklist:
            out.extend(["### 도입 전 사전 확인", *checklist, ""])

    out.extend(["## 별첨. 원문 근거 장부", ""])
    seen_facts = set()
    for claim in seq(data.get("atomic_claims")):
        if not isinstance(claim, dict) or claim.get("kind") != "fact":
            continue
        cleaned_fact = clean_claim_display(claim.get("text"))
        dedup_key = (tuple(seq(claim.get("evidence_ids"))), claim.get("field", ""), cleaned_fact)
        if dedup_key in seen_facts:
            continue
        seen_facts.add(dedup_key)
        out.append("- " + md_text(cleaned_fact))
        for key in seq(claim.get("evidence_ids")):
            card = evidence.get(str(key))
            if not card:
                continue
            url = safe_url(card.get("source_url"))
            # Source is a verified public card URL, not a URL authored by the model.
            if url and not any(ch in url for ch in '<>"'):
                out.append(f"  - 원문: <{url}>")
            out.append(f"  - 출처 ID / 위치: {md_text(key)} / {md_text(card.get('locator'))}")
            out.append(f"  - 관측 범위 / 시점: {md_text(card.get('scope'))} / {md_text(card.get('observed_at'))}")

    verification = data.get("verification") or {}
    if isinstance(verification, dict):
        verify_statuses = {"passed": "통과", "partial": "조건부", "abstained": "보류", "unavailable": "검증 미완료"}
        is_v2 = str(verification.get("version", "")).startswith("2")
        out.extend([
            "",
            "## 검증 결과",
            f"기획 상태: {DECISION_LABELS.get(data.get('decision'), '미확인')}",
            f"검증 상태: {verify_statuses.get(verification.get('status'), '미확인')}",
            f"{'검토 사실 주장 수' if is_v2 else '원문 대조 주장 수'}: {md_text(verification.get('checked_claim_count'))}",
        ])
        if is_v2:
            out.append("검증기 버전: " + md_text(verification.get("version")))
            out.append("최종 장부 판정: " + audit_status_summary(verification.get("claim_ledger")))
            for key, title in (
                ("iterations", "검증 반복"),
                ("retrieval_count", "추가 검색"),
                ("verifier_calls", "검증기 호출"),
            ):
                val = verification.get(key)
                if isinstance(val, int):
                    out.append(f"{title}: {val}회")
            if isinstance(verification.get("final_reverified"), bool):
                out.append("최종 재검증: " + ("완료 (유지한 문구·원문 무결성)" if verification["final_reverified"] else "미확인"))
        else:
            out.append("주장별 상세 검증 장부는 저장되지 않았습니다.")
        seen_issues = set()
        for issue in seq(verification.get("issues")):
            if not isinstance(issue, dict):
                continue
            where = md_text(issue.get("section") or issue.get("claim_id") or "")
            why = md_text(issue.get("reason"))
            line = f"- 확인 사항 ({where}): {why}" if where and where != "미확인" else f"- 확인 사항: {why}"
            if line not in seen_issues:
                seen_issues.add(line)
                out.append(line)
        if data.get("abstention_reason"):
            out.append("- 보류 사유: " + md_text(data["abstention_reason"]))

    out.extend(["", "이 문서는 기획 가설이며 직접적인 금융 조언, 준법 확인, 고객 효과의 증명이 아닙니다.", ""])
    return "\n".join(out)


def _render_alternatives(data):
    rendered = []
    selected_id = data.get("selected")
    for idx, alt in enumerate(seq(data.get("alternatives")), 1):
        if not isinstance(alt, dict):
            continue
        is_sel = bool(selected_id) and alt.get("id") == selected_id
        preserve_html = f"<b>유지할 조건</b>{bullets(alt['preserve'])}" if alt.get("preserve") else ""
        change_html = f"<b>변경할 내용</b>{bullets(alt['change'])}" if alt.get("change") else ""
        sel_tag = f" {badge('★ 선정안', 'audit-good')}" if is_sel else ""
        desc_val = alt.get("description")
        desc_html = bullets(desc_val) if isinstance(desc_val, str) and "\n" in desc_val else f"<p>{e(label(desc_val))}</p>"
        rendered.append(
            f'<article class="alternative{" selected-opt" if is_sel else ""}"><div class="cap">OPTION {idx:02d}{sel_tag}</div>'
            f'<h3>{e(label(alt.get("title")))}</h3>{desc_html}'
            f'<b>고려할 점</b><p>{e(label(alt.get("tradeoff")))}</p>{preserve_html}{change_html}</article>'
        )
    return rendered


def _render_claims(data, card_ids):
    rendered = []
    for claim in seq(data.get("atomic_claims")):
        if not isinstance(claim, dict):
            continue
        kind = {"fact": "확인된 사실", "hypothesis": "가설", "missing": "근거 부족"}.get(claim.get("kind"), "검토 필요")
        links = " ".join(
            f'<a class="cite" href="#e-{card_ids[str(k)]}">{e(k)}</a>'
            if str(k) in card_ids
            else badge(f"{k} · 참조 불가")
            for k in seq(claim.get("evidence_ids"))
        )
        if claim.get("kind") == "fact" and not links:
            kind = "출처 미확인"
        scope_note = (
            f'<p class="muted"><small>적용 한계: {e(claim["scope_limit"])}</small></p>'
            if claim.get("scope_limit")
            else ""
        )
        display_text = clean_claim_display(claim.get("text")) if claim.get("kind") == "fact" else label(claim.get("text"))
        rendered.append(f'<div class="claim">{badge(kind)}<p>{e(display_text)}</p>{scope_note}{links}</div>')
    return rendered


def _render_evidence_cards(cards):
    references = []
    for idx, card in enumerate(cards, 1):
        url = safe_url(card.get("source_url"))
        link = (
            f'<a class="source" href="{e(url)}" target="_blank" rel="noopener noreferrer">공식 원문 열기 ↗</a>'
            if url
            else "<small>원문 링크 미확인</small>"
        )
        strength_raw = label(card.get("strength"))
        strength = STRENGTH_LABELS.get(strength_raw.lower(), strength_raw)
        meta = (
            ("측정 대상", card.get("measured_subject")),
            ("관측 범위", card.get("scope")),
            ("관측 시점", card.get("observed_at")),
            ("공표일", card.get("published_at")),
            ("확인 가능 시점", card.get("known_by")),
            ("효력 시작 / 종료", f"{label(card.get('effective_from'))} / {label(card.get('effective_to'))}"),
            ("값 · 단위 · 분모", " · ".join(label(card.get(k)) for k in ("value", "unit", "denominator"))),
            ("원문 위치", card.get("locator")),
            ("해석 한계", card.get("limit")),
        )
        pairs = "".join(f"<dt>{e(k)}</dt><dd>{e(label(v))}</dd>" for k, v in meta)
        references.append(
            f'<article class="evidence" id="e-{idx}">'
            f'<div class="cap">{e(label(card.get("id")))} {badge(strength)}</div>'
            f'<h3>{e(label(card.get("title")))}</h3><p>{e(label(card.get("text")))}</p>'
            f"<dl>{pairs}</dl>{link}</article>"
        )
    return references


def _render_trace_details(trace):
    paths = []
    examples = []
    seen_predicates = set()
    for path in seq(trace.get("graph_paths")):
        if not isinstance(path, dict):
            continue
        kind = PATH_TYPE_LABELS.get(path.get("type"), "관계")
        pred = label(path.get("predicate"))
        if pred not in seen_predicates and len(examples) < 4:
            seen_predicates.add(pred)
            examples.append(
                f'<li><div class="cap">{e(kind)}</div><div class="nodes">'
                f'<b>{e(label(path.get("subject")))}</b>'
                f'<span title="{e(pred)}">{e(RELATIONS.get(pred, pred))} →</span>'
                f'<b>{e(label(path.get("object")))}</b></div></li>'
            )
        paths.append(f"{kind} | {label(path.get('subject'))} → {pred} → {label(path.get('object'))}")

    events = []
    event_fields = (
        ("strategy", "검색 방식"),
        ("model", "모델"),
        ("count", "건수"),
        ("asof_excluded", "기준일 이외 제외"),
        ("scope_checks", "검수 항목"),
        ("remaining", "남은 점검 항목"),
    )
    for item in seq(trace.get("events")):
        if not isinstance(item, dict):
            continue
        step = STAGE_LABELS.get(item.get("step"), "실행 단계")
        details = [f"{title}: {label(item[k])}" for k, title in event_fields if k in item]
        events.append(step + (f" | {' · '.join(details)}" if details else ""))

    formatted_trace = dict(trace, graph_paths=paths, events=events)
    path_panel = (
        '<h3>실제 조회한 관계</h3><p class="muted">관계 유형별로 최대 4개를 표시합니다. '
        f'설계 경로는 관측이나 인과관계를 뜻하지 않습니다.</p><ul class="routes">{"".join(examples)}</ul>'
        if examples
        else ""
    )
    review = "".join(
        f"<details><summary>{title}</summary>{bullets(formatted_trace.get(k))}</details>"
        for k, title in (
            ("retrieved_ids", "조회된 근거 ID"),
            ("graph_paths", "실제 조회 경로"),
            ("review_flags", "규칙 검토 결과"),
            ("events", "실행 이벤트"),
        )
    )
    return path_panel, review


def result(req, data, archived="", memo_url=""):
    decision_text = {
        "propose": "기획안 제안",
        "partial": "조건부 제안",
        "abstain": "근거 부족 · 보류",
    }.get(data.get("decision"), "상태 미확인")
    esc = lambda key: e(label(data.get(key)))

    cards = [c for c in seq(data.get("evidence_cards")) if isinstance(c, dict)]
    card_ids = {str(c.get("id")): idx for idx, c in enumerate(cards, 1) if c.get("id") is not None}
    alts = _render_alternatives(data)
    claims_html = _render_claims(data, card_ids)
    references = _render_evidence_cards(cards)

    trace = data.get("trace") if isinstance(data.get("trace"), dict) else {}
    experiment = data.get("experiment") if isinstance(data.get("experiment"), dict) else {}
    exp_html = "".join(
        f"<dt>{title}</dt><dd>{e(label(experiment.get(key)))}</dd>"
        for key, title in (
            ("hypothesis", "가설"),
            ("method", "검증 방법"),
            ("kpi", "측정 지표"),
            ("success_criterion", "판정 기준"),
        )
    )
    meta = data.get("telemetry") if isinstance(data.get("telemetry"), dict) else {}
    model_label = (
        "모델 호출 없이 근거 검색에서 보류"
        if meta.get("model_called") is False
        else label(meta.get("model_id"))
    )
    path_panel, review_html = _render_trace_details(trace)

    is_discovery = req.get("mode") == "discovery"
    if is_discovery:
        design = discovery_document(data, card_ids)
    else:
        abstain_warn = f'<p class="warn">{esc("abstention_reason")}</p>' if data.get("abstention_reason") else ""
        selected_html = (
            f'<p><b>선택 및 근거</b>\u3000{esc("selected")} · {esc("selection_reason")}</p>'
            if data.get("selected") or data.get("selection_reason")
            else ""
        )
        alts_html = "".join(alts) or '<p class="muted">확정할 수 있는 대안이 없습니다.</p>'
        impact_html = (
            f'<div class="doc-part"><h3>기대 효과 (Expected Impact · 검증 가설)</h3>{bullets(data.get("expected_impact"))}</div>'
            if seq(data.get("expected_impact"))
            else ""
        )
        design = (
            f'<section id="ideas" class="panel report"><div class="cap">01 / DESIGN OPTIONS</div>'
            f'<h2>제안 대안</h2>{abstain_warn}{impact_html}<div class="two">{alts_html}</div>{selected_html}</section>'
        )

    workflow = workflow_panel(data, card_ids)
    exportable = bool(export_document(req, data))
    download = (
        f'<a class="button" href="{e(memo_url)}" download>기획서 .md 저장 ↓</a> '
        f'<a class="button" href="{e(memo_url[:-3] + ".pdf")}" download>기획서 PDF 저장 ↓</a>'
        if memo_url and exportable
        else ""
    )

    hero_title = e((data.get("planning_document") or {}).get("service_name") or decision_text) if is_discovery else e(decision_text)
    mode_badge = (
        "트렌드 기반 단일 기획서" if is_discovery
        else "신규 서비스" if req["mode"] == "new"
        else "기존 서비스 개선"
    )
    tags = "".join(filter(None, [
        badge(archived) if archived else "",
        badge(decision_text) if is_discovery else "",
        badge(mode_badge),
        badge(f"{req['as_of']} 기준"),
        badge("정적 온톨로지 · 독립 검증"),
        badge(model_label),
        badge("니즈 미지정 · 가설 탐색") if req.get("need") == GENERIC_NEED else "",
    ]))

    summary_val = data.get("summary")
    summary_html = (
        bullets(summary_val) if isinstance(summary_val, str) and "\n" in summary_val else f"<p>{esc('summary')}</p>"
    )
    body = (
        '<div class="crumb"><a href="/">WORKSPACE</a> <span>/</span> PLANNING REPORT</div>'
        f'<div class="hero compact"><div class="kicker"><span class="tick"></span>'
        f'{"트렌드 기반 자동 기획서" if is_discovery else "기획 결과"}</div>'
        f'<h1>{hero_title}</h1>{summary_html}<div class="tags">{tags}</div></div>'
        '<nav class="jump" aria-label="결과 목차">'
        f'<a href="#ideas">{"기획서" if is_discovery else "제안 대안"}</a>'
        '<a href="#claims">사실과 가설</a>'
        f'<a href="#sources">근거 카드 {len(cards)}</a>'
        '<a href="#review">검증 계획</a>'
        f'{"<a href=\"#workflow\">검증 에이전트</a>" if workflow else ""}</nav>'
        f"{download}{design}"
        f'<section id="claims" class="panel report"><div class="cap">02 / CLAIM LEDGER</div>'
        f'<h2>사실과 가설</h2>{"".join(claims_html) or "<p class=\"muted\">기록된 주장이 없습니다.</p>"}</section>'
        f'<section id="sources" class="panel report"><div class="cap">03 / SOURCE CARDS</div>'
        f'<h2>근거 카드 <small>{len(cards)}</small></h2>'
        '<p class="muted">자료가 관측한 범위와 시점을 함께 확인하세요. 현재 판매 여부나 실제 고객 효과를 보증하지 않습니다.</p>'
        f'{"".join(references) or "<p class=\"muted\">확인된 근거가 없습니다.</p>"}</section>'
        f'<section id="review" class="panel report"><div class="cap">04 / VERIFICATION</div>'
        f'<h2>검증 계획과 한계</h2><dl>{exp_html}</dl>'
        f'<h3>한계·추가 확인</h3>{bullets(data.get("limitations"))}{path_panel}'
        f'<h3>조회·검수 기록</h3>{review_html}'
        '<p class="muted">법령 검토는 담당자에게 확인할 질문이며 준수 판정이 아닙니다.</p></section>'
        f'{workflow}<a class="button" href="{"/discover" if is_discovery else "/"}">새 기획 시작 →</a>'
    )
    return shell("기획 결과", body, "discover" if is_discovery else "plan")


__all__ = [
    "AUDIT_REASON",
    "AUDIT_STATUS",
    "ERRORS",
    "GENERIC_NEED",
    "NODE_NAMES",
    "PRESETS",
    "RELATIONS",
    "STATUS_LABELS",
    "STYLE",
    "VIEW_LABELS",
    "audit_iteration_panel",
    "audit_links",
    "audit_text",
    "badge",
    "bullets",
    "claim_audit_panel",
    "compose",
    "discover",
    "discovery_document",
    "e",
    "evidence_explorer",
    "export_document",
    "field",
    "label",
    "markdown_memo",
    "md_text",
    "method",
    "notice",
    "option_details",
    "result",
    "safe_url",
    "seq",
    "shell",
    "workflow_panel",
]
