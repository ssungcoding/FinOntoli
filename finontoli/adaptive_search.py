"""Question-scoped, typed evidence retrieval. New evidence never displaces a valid seed.

The graph records verified source identities and unresolved retrieval requirements,
not new financial facts. Structured restrictions precede the lexical LIMIT.
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
from collections import Counter
from dataclasses import dataclass, replace


from . import retrieval as rt, working_graph as old

MAX_EXTRA = 3
MAX_CARDS = rt.K + MAX_EXTRA
MAX_SEARCHES = 3
MAX_HITS = 48

# Each route is tied to the grain of an existing semantic view.
ROUTES = {
    "conditions": (r"가입\s*(?:조건|자격|채널|대상|경로|가능)|(?:우대|자동이체|급여이체|납입|만기)\s*(?:조건|요건|실적|한도|제한)|한도|자격|우대조건",
                   "product_versions product_channel postal_product ibk_product_sheet_cell", "가입 조건 자격 우대 요건 한도"),
    "rate": (r"기본\s*(?:금리|이율)|최고\s*(?:금리|이율)|단리|복리|적용이율|(?:금리|이율)\s*(?:수치|비교|몇|확인)",
             "product_rate_comparison ibk_product_sheet_cell", "기본 최고 금리 이율 기간"),
    "faq": (r"faq|도움말|공식\s*(?:질문|문답)|자주\s*묻는|긴급\s*출금|중도\s*인출|가입\s*단계",
            "faq", "FAQ 안내 질문 답변"),
    "notice": (r"공지|판매\s*종료|판매\s*중단|일시\s*중단|판매종료|기존\s*계약",
               "service_notices service_lifecycle_events product_archive_listings", "공지 종료 중단 운영"),
    "case": (r"사례|변경\s*이력|개편\s*자료|이전\s*기준",
             "service_improvements customer_feedback service_notices", "개선 사례 변경 의견"),
    "complaint": (r"민원|분쟁", "complaint_observations", "민원 건수 범주 분기"),
    "survey": (r"만족도|설문|조사\s*(?:수치|결과|평균|대상)|응답|금융\s*이해력|공표\s*지표",
               "published_indicators survey_answer_distribution survey_choice_distribution survey_scopes", "조사 모집단 지표 응답"),
    "rule": (r"법령|규제|조문|준법|광고\s*검토|검토\s*질문|소비자\s*보호",
             "regulatory_design_review legal_provisions regulatory_interpretations law_revision", "법령 검토 조문 적용 범위"),
}
VIEWS = {key: {"sem_"+s for s in route[1].split()} for key, route in ROUTES.items()}
FACETS = {
    "conditions": {"join_member", "join_way", "channel_published", "special_conditions", "customer_eligibility", "min_term_raw", "max_term_raw","max_limit_raw"},
    "rate": {"base_rate_pct", "max_rate_pct", "value_raw"},
    "faq": {"answer"}, "notice": {"body", "interpretation", "posted_date","event_date", "sales_end_date", "status_evidence"},
    "case": {"description", "headline", "opinion_as_published","year_month"}, "complaint": {"value_raw"},
    "survey": {"measured_value", "answer_record_count", "answer_record_share_pct", "choice_answer_count", "choice_share_pct", "unit_of_analysis","reference_period","population","unit","denominator_answer_count","nonblank_answer_record_count","denominator_scope"},
    "rule": {"review_question", "provision_text", "reply_text", "article_number"},
}
REQUESTED_FIELDS = {
    "conditions": [
        (r"가입\s*(?:자격|대상|가능)", {"join_member", "customer_eligibility"}, "가입 자격"),
        (r"가입\s*(?:채널|경로)", {"join_way", "channel_published"}, "가입 채널"),
        (r"우대\s*(?:조건|요건)|(?:자동이체|급여이체)\s*(?:조건|요건|실적)", {"special_conditions"}, "우대 조건"),
    ],
    "rate": [
        (r"기본\s*(?:금리|이율)", {"base_rate_pct"}, "기본금리"),
        (r"최고\s*(?:금리|이율)", {"max_rate_pct"}, "최고금리"),
    ],
    "notice": [
        (r"게시일|게시\s*날짜", {"posted_date"}, "게시일"),
        (r"종료일|중단일|예정\s*(?:일시|시간)", {"event_date", "sales_end_date", "body", "interpretation"}, "종료 일시"),
        (r"기존\s*계약", {"interpretation", "body", "status_evidence"}, "기존 계약"),
    ],
    "survey": [
        (r"수치|평균|비율", {"measured_value", "answer_record_share_pct", "choice_share_pct",
                         "answer_record_count", "choice_answer_count"}, "관측 수치"),
        (r"단위", {"unit", "unit_of_analysis"}, "측정 단위"),
        (r"조사\s*대상|모집단|적용\s*대상", {"population", "unit_of_analysis"}, "조사 대상"),
        (r"분모", {"denominator_answer_count", "nonblank_answer_record_count", "denominator_scope"}, "분모"),
    ],
}
PRODUCT_FIELDS = ("product_name", "named_product", "source_product_name", "display_product_name", "subject_as_reported")
# Strip legal entity markers, not meaningful substrings. These aliases identify banks only.
BANK_ALIASES = {"ibk기업은행": "기업은행", "중소기업은행":"기업은행", "ibk":"기업은행", "kb국민은행":"국민은행",
                "nh농협은행":"농협은행", "sh수협은행":"수협은행"}

def compact(text):
    return re.sub(r"[^0-9a-z가-힣]", "", str(text or "").lower())

def bank_key(text):
    n=compact(text).replace("주식회사","")
    return BANK_ALIASES.get(n,n)

def product_key(text, bank):
    n=compact(text)
    for prefix in ({bank_key(bank), "ibk"} if bank_key(bank)=="기업은행" else {bank_key(bank)}):
        if prefix and len(n)>len(prefix)+2 and n.startswith(prefix):n=n[len(prefix):]
    return n

def product_match(c, req):
    target=req.get("target_product","")
    desired=product_key(target,req.get("target_institution",""))
    if not desired:return True
    bank=req.get("target_institution","")
    names=[c.get("product_name"), *(c.get("values",{}).get(k) for k in PRODUCT_FIELDS)]
    names=[product_key(n,bank) for n in names if n]
    if names:return desired in names  # a contradictory structured name wins over a title
    # For FAQ/notice/case passages the product can exist only in a title or
    # question. Require real boundaries; do not confuse a "플러스" variant or
    # a longer compound name with its prefix. Korean grammatical particles
    # are allowed only immediately before a word boundary.
    if len(desired)>=5 and c.get("view") in VIEWS["faq"]|VIEWS["notice"]|VIEWS["case"]:
        particle=r"(?:에서|에게|부터|까지|으로|은|는|이|가|을|를|의|에|로|와|과|도)?"
        for name in {compact(target),desired}:
            pattern=r"(?<![0-9a-z가-힣])"+"[^0-9a-z가-힣]*".join(re.escape(ch) for ch in name)+particle+r"(?![0-9a-z가-힣])"
            if any(re.search(pattern,str(v).lower()) for v in (c.get("title",""),c.get("values",{}).get("question",""))):return True
    return False

def query_terms(text):
    words=re.findall(r"[가-힣]{2,}|[a-zA-Z]+\d*|\d{2,}",text.lower())
    ignored={"기획해","서비스","개선안","작성해","알려줘","확인해","밝혀줘","활용해","바탕으로","기획","어떤","고쳐","대안","제안해"}
    return list(dict.fromkeys(w for w in words if w not in ignored))[:24]

@dataclass(frozen=True)
class Need:
    route: str
    term: str = ""
    year: str = ""
    month: str = ""
    cohort: str = ""
    fields: frozenset[str] = frozenset()

    def label(self):
        return ":".join(x for x in (self.route,self.term,self.year,self.month,self.cohort) if x)

def needs(req):
    text=req["need"]+" "+req.get("current_service","")
    out=[]
    explicit=req["need"]
    years=sorted(set(re.findall(r"(?<!\d)((?:19|20)\d{2})(?=\s*년)",explicit)))
    months=sorted(set(str(int(m)) for m in re.findall(r"(?<!\d)(0?[1-9]|1[0-2])\s*월",explicit)),key=int)
    pairs=list(dict.fromkeys((y,str(int(m))) for y,m in re.findall(r"(?<!\d)((?:19|20)\d{2})\s*년\s*(0?[1-9]|1[0-2])\s*월",explicit)))
    # A requested comparison needs separate period-specific evidence. If the
    # phrasing is ambiguous, keep all combinations open rather than dropping dates.
    if pairs and set(y for y,_ in pairs)==set(years) and set(m for _,m in pairs)==set(months):periods=pairs
    elif years or months:periods=[(y,m) for y in years or [""] for m in months or [""]]
    else:periods=[("","")]
    term=sorted(set(re.findall(r"(?<!\d)(\d{1,3})\s*(?:개\s*)?개월",explicit)),key=int)
    for route,(regex,_,_) in ROUTES.items():
        if not re.search(regex,text,re.I):continue
        for t in term if route=="rate" and term else [""]:
            for y,m in periods:
                groups=sorted(old.cohorts(explicit)) if route=="survey" else []
                for cohort in groups if len(groups)>1 else [""]:out.append(Need(route,t,y,m,cohort))
    return out[:12] if len(out)<=12 else []  # too many dimensions: do not assert coverage

def period_matches(c,need):
    period=str(c.get("observed_at") or c.get("values",{}).get("reporting_period") or "").strip()
    if not (need.year or need.month):return True
    years=set(re.findall(r"(?<!\d)(?:19|20)\d{2}(?!\d)",period))
    if need.year and years!={need.year}:return False
    if need.month:
        # Require one complete period, not incidental day components, quarter or
        # endpoints of a range. Preserve a year/month pair for date comparisons.
        compact_period=re.sub(r"\s+","",period)
        m=re.fullmatch(r"((?:19|20)\d{2})[-./](0?[1-9]|1[0-2])(?:[-./](0?[1-9]|[12]\d|3[01]))?",compact_period)
        if not m:m=re.fullmatch(r"((?:19|20)\d{2})년(0?[1-9]|1[0-2])월(?:(0?[1-9]|[12]\d|3[01])일)?",compact_period)
        if not m or (need.year and m.group(1)!=need.year) or int(m.group(2))!=int(need.month):return False
        if m.group(3) and not old.valid_iso(f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"):return False
    return True

def field_fit(c,need):
    values=c.get("values",{})
    if not any(values.get(f) for f in need.fields or FACETS[need.route]):return False
    if need.term:
        term=values.get("deposit_term_months", "")
        if str(term).strip()!=need.term:return False
    return True

def field_requirements(req, route):
    return [(fields, terms) for pattern, fields, terms in REQUESTED_FIELDS.get(route, ())
            if re.search(pattern, req["need"])] or [(FACETS[route], "")]

def scope_grade(c,req,need):
    """0 irrelevant; 1 contextual observation; 2 requested source/target candidate.

    Grade 2 is not a factual entailment judgment; independent V2 checks still apply.
    A survey's other population is context only, never coverage for a named cohort.
    """
    if c["view"] not in VIEWS[need.route] or not field_fit(c,need):return 0
    bank=req.get("target_institution","")
    direct=bank_key(c["measured_subject"])==bank_key(bank) if bank else True
    if need.route=="rule":direct=True  # legal source is the issuing authority, not target bank
    elif need.route in {"rate","conditions","faq","notice","case","complaint"}:
        if req.get("target_product"):
            direct=direct and product_match(c,req)
        # Scope-specific complaint aggregates are never product facts.
        if need.route=="complaint" and req.get("target_product"):
            direct=False
    elif need.route=="survey":
        # When user names a bank, product or population, require the actual measured
        # object to match. Broader survey evidence is useful only as bounded context.
        vals=c.get("values",{})
        measured=" ".join(str(c.get(k,"")) for k in ("title","metric","measured_subject"))+" "+" ".join(vals.get(k,"") for k in ("population","question_text","indicator_name","instrument"))
        requested={need.cohort} if need.cohort else old.requested_cohorts(req)
        if requested:
            pop=vals.get("population","")
            direct=direct and len(requested)==1 and bool(pop) and old.cohorts(pop)==requested and not re.search(r"포함|전체|전연령|모든연령",str(pop).replace(" ",""))
        if any(w in req["need"] for w in ("앱","모바일뱅킹")) and not any(w in measured for w in ("앱","모바일뱅킹","모바일 뱅킹")):direct=False
        if req.get("target_product"):direct=direct and product_match(c,req)
    # The requested metric/topic needs to be present in an observation field,
    # not just in an unrelated dataset title or a planning keyword.
    if need.route=="survey":
        measured=compact(str(c.get("metric") or "")+" "+" ".join(vals.get(k,"") for k in ("indicator_name","question_text")))
        instrument=measured+compact(str(c.get("title") or "")+" "+str(c.get("measured_subject") or "")+" "+" ".join(vals.get(k,"") for k in ("instrument","population")))
        for cue in ("금융이해력","만족도","구매의향","이용경험"):
            if cue in compact(req["need"]) and cue not in measured:direct=False
        for cue in ("금융상품비교공시","계좌통합관리"):
            if cue in compact(req["need"]) and cue not in instrument:direct=False
    if need.route=="faq":
        question=compact(c.get("values",{}).get("question","")+" "+c.get("values",{}).get("answer",""))
        for cue in ("긴급출금","중도인출","자동이체","알림","가입","납입","해지"):
            if cue in compact(req["need"]) and cue not in question:direct=False
    if need.route in {"conditions","rate","rule"} and not re.search(r"과거|이전|역사|변경\s*전",req["need"]):
        lo,hi=c.get("effective_from",""),c.get("effective_to","")
        if lo and (not old.valid_iso(lo) or lo>req["as_of"]):direct=False
        if hi and (not old.valid_iso(hi) or hi<req["as_of"]):direct=False
    return 2 if direct and period_matches(c,need) else 1

def relevance(c,req,need):
    terms=query_terms(req["need"]+" "+req.get("target_product",""))
    hay=compact(" ".join([c.get("title",""),c.get("measured_subject",""),c.get("text","")]))
    # Whole lexical words rather than indiscriminate Korean bigram overlap.
    matches=sum(1 for t in terms if len(t)>=2 and compact(t) in hay)
    return matches

def search(req,need,query):
    """A view/time/source qualified lexical search plus exact target lookup.

    Reserve a qualified result pool before applying limits. Retain a second pool
    for contextual sources that can inform a proposal without filling the gap.
    """
    tokens=query_terms(query)
    views=sorted(VIEWS[need.route])
    where="json_extract(c.payload,'$.view') IN ("+ ",".join("?"*len(views))+") AND json_extract(c.payload,'$.known_by')<=?"
    params=[*views,req["as_of"]]
    # For factual product/source routes, the explicit bank is a hard search
    # restriction before BM25. Broader contexts remain available through seeds.
    bank=req.get("target_institution","")
    if bank and need.route in {"conditions","rate","faq","notice","case","complaint"}:
        where+=" AND bank_key(json_extract(c.payload,'$.measured_subject'))=?";params.append(bank_key(bank))
    if need.term:
        where+=" AND CAST(json_extract(c.payload,'$.values.deposit_term_months') AS TEXT)=?";params.append(need.term)
    if need.month:
        where+=" AND month_match(json_extract(c.payload,'$.observed_at'))=1"
    if need.year and need.route not in {"rule"}:
        where+=" AND instr(COALESCE(json_extract(c.payload,'$.observed_at'),''),?)>0";params.append(need.year)
    with sqlite3.connect(f"file:{rt.filenames()[0]}?mode=ro",uri=True) as db:
        db.create_function("bank_key",1,bank_key,deterministic=True)
        db.create_function("month_match",1,lambda period:int(period_matches({"observed_at":period},need)),deterministic=True)
        db.create_function("exact_target",1,lambda payload:int(product_match(json.loads(payload),req)),deterministic=True)
        def direct_grade(payload):
            c=json.loads(payload)
            return int(old.source_ok(c,req) and scope_grade(c,req,need)==2)
        db.create_function("direct_grade",1,direct_grade,deterministic=True)
        exact=[]
        if req.get("target_product") and need.route in {"conditions","rate","faq","notice","case"}:
            exact=[json.loads(p) for p, in db.execute("SELECT c.payload FROM card c WHERE "+where+" AND exact_target(c.payload)=1 ORDER BY c.idx LIMIT ?",(*params,MAX_HITS))]
        direct=[];lex=[]
        if tokens:
            phrase=" OR ".join('"'+t+'"' for t in tokens)
            sql="SELECT c.payload FROM lex JOIN card c ON c.idx=lex.rowid-1 WHERE lex MATCH ? AND "+where
            direct=[json.loads(p) for p, in db.execute(sql+" AND direct_grade(c.payload)=1 ORDER BY bm25(lex),c.idx LIMIT ?",(phrase,*params,MAX_HITS))]
            lex=[json.loads(p) for p, in db.execute(sql+" ORDER BY bm25(lex),c.idx LIMIT ?",(phrase,*params,MAX_HITS))]
    unique={c["id"]:c for c in [*direct,*exact,*lex]}
    return sorted(unique.values(),key=lambda c:(-scope_grade(c,req,need),-relevance(c,req,need),c["id"]))[:MAX_HITS]

class Graph(old.WorkingGraph):
    def __init__(self,req,base):
        super().__init__(req,base)
        self.needs=needs(req)
        self.slots=[n.label() for n in self.needs]
        self.slot_iris={n:old.iri("need",n.label()) for n in self.needs}
        for node in self.slot_iris.values():self.leads.add((self.question,old.W.needs,node))

    def accept(self,c):
        # Reuse the original ontology/source gate but not its coarse slot classifier.
        slots=self.slots;self.slots=[]
        try:accepted=super().accept(c)
        finally:self.slots=slots
        if accepted:
            for need,node in self.slot_iris.items():
                grade=scope_grade(c,self.req,need)
                if grade:self.leads.add((node,old.W.directRecord if grade==2 else old.W.contextRecord,old.iri("card",c["id"])))
        return accepted

    def direct_ids(self,need,selected=None):
        iris={old.iri("card",k):k for k in (selected if selected is not None else self.cards)}
        return {iris[r] for r in self.leads.objects(self.slot_iris[need],old.W.directRecord) if r in iris and iris[r] not in self.conflicted}

    def gaps(self,selected=None):
        return [n for n in self.needs if self.missing_fields(n, selected)]

    def missing_fields(self, need, selected):
        available = {field for key in self.direct_ids(need, selected)
                     for field, value in self.cards[key]["values"].items() if value}
        return [(fields, terms) for fields, terms in field_requirements(self.req, need.route)
                if available.isdisjoint(fields)]

    def query_need(self,need,field_terms=()):
        # Follow an actually bound product/entity neighbor only (not a hypothesized
        # causal relation or a topic-to-dataset route). The fixed RDF stays unchanged.
        labels=[]
        terms=set(query_terms(self.req["need"]+" "+self.req.get("target_product","")))
        for c in self.cards.values():
            if c["id"] in self.conflicted:continue
            for row in self.records.objects(old.iri("card",c["id"]),old.W.boundRow):
                for _,neighbor in self.records.predicate_objects(row):
                    label=self.base[2].get(str(neighbor),"")
                    if label and len(label)<70 and any(t in label.lower() for t in terms):
                        labels.append(label)
        anchors=list(dict.fromkeys(labels))[:3]
        return " ".join([self.req.get("target_institution",""),self.req.get("target_product",""),need.term,need.year,need.month,*field_terms,*anchors,*([need.cohort] if need.cohort else sorted(old.requested_cohorts(self.req))),ROUTES[need.route][2],self.req["need"]])[:600]


def prepare(req,seed,*,base,read_cards,lookup=search,mode="dynamic"):
    start=time.monotonic();cards,paths,meta=seed;g=Graph(req,base)
    seed_ids=[c["id"] for c in cards];canonical=read_cards(seed_ids)
    def ingest(k):
        c=canonical.get(k)
        if c and c.get("id")==k and old.source_ok(c,req):
            # Valid static seed context can be retained even if it lacks an RDF
            # binding. It cannot satisfy a graph need or activate exploration.
            g.accept(c)
            return c
    safe_seed={k:c for k in seed_ids if (c:=ingest(k)) is not None}
    before=g.gaps(seed_ids);tried=[];extras=[];context={}
    if mode=="dynamic_v2_no_search":
        # Same ranked pool and original embedding request, no graph-directed query.
        static_ids=[c["id"] for c in meta.get("static_extension_cards",[])[:MAX_EXTRA] if c["id"] not in seed_ids]
        ext=read_cards(static_ids)
        for k in static_ids:
            c=ext.get(k)
            if c and c.get("id")==k and g.accept(c):extras.append(k)
        g.append("static_context_extension",added=list(extras))
    while mode=="dynamic" and len(tried)<MAX_SEARCHES and len(extras)<MAX_EXTRA:
        selected = [*seed_ids, *extras]
        remaining=[n for n in g.gaps(selected) if n not in tried]
        if not remaining:break
        need=remaining[0];tried.append(need)
        missing = g.missing_fields(need, selected)
        focused = replace(need, fields=frozenset().union(*(fields for fields, _ in missing)))
        preferred=bool(g.direct_ids(need,selected)) or len(missing)>1
        field_terms=[terms for _,terms in missing if terms] if preferred else []
        hits=lookup(req,focused,g.query_need(need,field_terms))[:MAX_HITS]
        ids=list(dict.fromkeys(c["id"] for c in hits if c.get("id") and c["id"] not in seed_ids and c["id"] not in extras))
        canon=read_cards(ids);added=[]
        for k in ids:
            c=canon.get(k)
            if not c or c.get("id")!=k or not old.source_ok(c,req):continue
            grade=scope_grade(c,req,need)
            match=relevance(c,req,need)
            same_bank=bank_key(c["measured_subject"])==bank_key(req.get("target_institution"))
            if grade==1 and match>=2 and (not req.get("target_institution") or same_bank or need.route in {"survey","rule"}):
                context.setdefault(k,c)
            if grade!=2 or not any(
                any(c["values"].get(field) for field in fields) for fields, _ in missing
            ):continue
            if not match and need.route in {"faq","case","notice","rule","survey"}:continue
            if not g.accept(c):continue
            if k in g.conflicted:continue
            extras.append(k);added.append(k)
            selected.append(k)
            missing=g.missing_fields(need,selected)
            if len(extras)>=MAX_EXTRA or not missing:break
        g.append("frontier_search",slot=need.label(),candidates=len(hits),added=added)
    context_ids=[]
    used_datasets={c["dataset_id"] for c in [*safe_seed.values(),*g.cards.values()]}
    for k,c in context.items():
        if len(extras)>=MAX_EXTRA:break
        dataset=c["dataset_id"]
        if dataset in used_datasets or not g.accept(c) or k in g.conflicted:continue
        extras.append(k);context_ids.append(k);used_datasets.add(dataset)
    if context_ids:
        g.append("context_extension",added=context_ids)
    chosen=[safe_seed[k] for k in seed_ids if k in safe_seed and k not in g.conflicted]
    chosen.extend(g.cards[k] for k in extras if k in g.cards and k not in g.conflicted)
    chosen=chosen[:MAX_CARDS];selected_ids=[c["id"] for c in chosen]
    allow=set(selected_ids)
    extra_paths=[dict(p,card_id=k) for k in extras if k in allow for p in rt.paths_for(g.cards[k],base,set(rt.terms(req["need"])))]
    pathout=[p for p in paths if p["card_id"] in allow]+extra_paths
    gaps=g.gaps(selected_ids)
    direct_by_need={n.label():sorted(g.direct_ids(n,selected_ids)) for n in g.needs}
    g.append("planner_selection",card_ids=selected_ids)
    elapsed=round(time.monotonic()-start,4)
    trace={"mode":mode,"policy_version":2,"seed_ids":seed_ids,"selected_ids":selected_ids,
           "extension_strategy":"static_ranked" if mode=="dynamic_v2_no_search" else "graph_frontier","target_slots":g.slots,"initial_frontier":[n.label() for n in before],
           "unresolved_slots":[n.label() for n in gaps],"explored_unresolved_slots":[n.label() for n in g.gaps()],
           "direct_by_need":direct_by_need,"seen_ids":list(g.cards),"seed_context_ids":list(safe_seed),
           "context_extension_ids":[k for k in context_ids if k in allow],
           "conflict_ids":sorted(g.conflicted),"events":g.events,"limit":MAX_SEARCHES,
           "coverage_semantics":"scope-qualified retrieval candidates, not verified claims"}
    metrics={"mode":mode,"policy_version":2,"seed_count":len(cards),"source_reads":len(g.cards),
             "focused_queries":len(tried),"new_selected":len(set(selected_ids)-set(seed_ids)),
             "unresolved":len(gaps),"conflicts":len(g.conflicted),"graph_triples":len(g.records)+len(g.leads),"elapsed_s":elapsed}
    # Do not expose the temporary extension candidate payload to the caller.
    result_meta={k:v for k,v in meta.items() if k!="static_extension_cards"}
    return (chosen,pathout[:45],dict(result_meta,retrieval_seconds=meta["retrieval_seconds"]+elapsed)),trace,metrics

def focus(trace,cards):
    ids={c["id"]:f"E{i}" for i,c in enumerate(cards,1)}
    direct={name:[ids[k] for k in keys if k in ids] for name,keys in trace.get("direct_by_need",{}).items()}
    gaps = trace.get("review_unresolved_slots", trace.get("unresolved_slots", []))
    return {"scope_candidates":direct,"remaining_source_gaps":[k for k,v in direct.items() if not v or k in gaps],
            "context_extension":[ids[k] for k in trace.get("context_extension_ids",[]) if k in ids]}

def planning_goal(req):
    return bool(re.search(r"기획|설계|개선안|고쳐|개선해|체크리스트|제안|화면을\s*바꿔",req["need"]))

def determination(req):
    return bool(re.search(r"확정|보장|예측|계산해|산출해|반드시\s*승인",req["need"]))

def uncovered_requirements(req,trace,facts):
    direct=trace.get("direct_by_need",{})
    # Multiple explicitly requested dimensions must each be present in the
    # independently certified original facts; a relevant card alone is not enough.
    return [name for name,ids in direct.items() if not all(
        any(f.get("kind")=="fact" and f.get("field") in fields and set(f.get("evidence_ids",[])).intersection(ids)
            for f in facts)
        for fields, _ in field_requirements(req, name.split(":")[0]))]

def conservative_plan_allowed(req,trace,facts):
    """A safe partial requires source coverage, not merely a nonempty fact list."""
    return (planning_goal(req) and not determination(req) and bool(trace.get("direct_by_need"))
            and not trace.get("conflict_ids") and not uncovered_requirements(req,trace,facts))

def budget_review(g, allowed, pinned, cap):
    """Only exchange redundant, uncited context for new direct field coverage.

    Start with the old ranked prefix for comparability. Every swap must cover
    a previously missing (need, field group), preserve every unique witness
    in the prefix, and stay under the same card and model-call budgets.
    """
    kept = list(allowed[:cap])
    if len(allowed) <= cap or not g.needs:
        return kept, []
    facets = {k: set() for k in allowed}
    for need in g.needs:
        requirements = field_requirements(g.req, need.route)
        for key in g.direct_ids(need, allowed):
            values = g.cards[key]["values"]
            for i, (fields, _) in enumerate(requirements):
                if any(values.get(f) for f in fields):
                    facets[key].add((need, i))
    counts = Counter(facet for k in kept for facet in facets[k])
    swaps = []
    # Ties respect the review retriever's order. A candidate only enters when
    # its observed fields fill a request-specific gap, never for rank alone.
    remaining = list(allowed[cap:])
    while remaining:
        best = max(remaining, key=lambda k: sum(counts[f] == 0 for f in facets[k]))
        if all(counts[f] for f in facets[best]):
            break
        eligible = [k for k in reversed(kept)
                    if k not in pinned and all(counts[f] > 1 for f in facets[k])]
        if not eligible:
            break
        victim = min(eligible, key=lambda k: len(facets[k]))
        counts.subtract(facets[victim])
        counts.update(facets[best])
        kept.remove(victim)
        kept.append(best)
        remaining.remove(best)
        swaps.append({"removed": victim, "added": best})
    return kept, swaps


def review_gate(req,pool,base,read_cards,trace,stage="review",*,cited=(),cap=MAX_CARDS):
    # Keep the same canonical initial context available, even when it has only
    # source/table provenance. Newly found cards must pass the ontology gate.
    seed_context=set(trace.get("seed_context_ids",[]))
    g=Graph(req,base);ids=[c["id"] for c in pool]
    seen=list(dict.fromkeys([*trace.get("seen_ids",[]),*ids]));canonical=read_cards(seen)
    for key in seen:
        if key in canonical and canonical[key].get("id")==key:g.accept(canonical[key])
    prior=set(trace.get("conflict_ids",[]));excluded=g.conflicted|prior
    trace["seen_ids"]=list(g.cards);trace["conflict_ids"]=sorted(excluded)
    allowed=[k for k in ids if k not in excluded and (k in g.cards or k in seed_context and canonical.get(k,{}).get("id")==k and old.source_ok(canonical[k],req))]
    verified_pool, swaps = (budget_review(g,allowed,set(trace.get("seed_ids",[])) | set(cited),cap)
                            if stage=="review" else (allowed,[]))
    trace["direct_by_need"]={n.label():sorted(g.direct_ids(n,verified_pool)) for n in g.needs}
    trace["review_unresolved_slots"]=[n.label() for n in g.gaps(verified_pool)]
    events=trace.setdefault("events",[])
    events.append({"seq":len(events)+1,"action":"reconcile","stage":stage,
                   "new_conflict_ids":sorted(excluded-prior),"rejected_conflict_ids":sorted(excluded.intersection(ids))})
    if swaps:
        events.append({"seq":len(events)+1,"action":"review_field_swaps","swaps":swaps})
    return [canonical[k] for k in verified_pool]

def missing_summary(req):
    text=req["need"]
    if re.search(r"해지|계약\s*종료",text):
        return "개별 계약의 종료 여부와 시점","해당 상품의 계약별 적용 약관과 해지·만기 통지 또는 종료 기록"
    if re.search(r"내일|내년|예측|확률|승인|보장|미리\s*확정",text):
        return "미래 결과나 특정 개인의 결과","요청 대상의 실제 후속 결과, 시작 조건 및 관측 기간을 함께 기록한 종단 자료"
    if re.search(r"상승폭|효과|증가폭|감소폭",text):
        return "요청한 변화 폭 또는 인과 효과","같은 기능과 고객군의 변경 전후 지표, 측정 분모 및 변경하지 않은 비교군 자료"
    if re.search(r"만족도|설문|응답\s*(?:평균|비율|건수)|조사\s*점수",text):
        return "요청한 고객군·서비스 단계의 조사 지표","기관·고객군·채널·서비스 단계가 함께 구분된 해당 기간의 문항별 교차 집계표, 점수 척도 및 응답 분모"
    if re.search(r"실패한\s*인원|유지율|이탈률|구매의향|계산",text):
        return "요청한 성과·효과 또는 환산 지표","같은 모집단·기간의 대상 건수와 전체 분모, 지표 집계 기준이 포함된 공식 통계"
    return "요청한 대상·조건·관측 시점의 직접 근거","해당 기관·상품·모집단과 요청 지표·기간이 일치하는 원자료"

