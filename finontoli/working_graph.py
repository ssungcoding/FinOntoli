"""Transient, source-scoped RDF memory. Only canonical local cards ever reach the planner.

Slot coverage is a retrieval heuristic, not verification of the user's claim. The
read-only ontology and original V2.1 verification path remain the authorities.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
from datetime import date

from rdflib import Dataset, Literal, Namespace, RDF, URIRef

from . import corpus as co, retrieval as rt, verifier as verify

W = Namespace("urn:finontoli:work:")
MAX_SEARCHES = 3
MAX_HITS = 48
# Each slot declares semantic views, not inferred equivalences between populations.
SLOTS = {
    "survey": ("만족도 설문 조사 응답 불편 사용성", "published_indicators survey_answer_distribution survey_choice_distribution"),
    "complaint": ("민원 불만 분쟁", "complaint_observations"),
    "lifecycle": ("중단 종료 중지 판매중단 재개 만기 폐지 일시중지", "service_notices service_lifecycle_events product_archive_listings"),
    "rate": ("금리 이율 우대 수익률", "product_rate_comparison ibk_product_sheet_cell"),
    "product": ("상품 적금 예금 가입 채널 조건 우대", "product_versions product_channel postal_product ibk_product_sheet_cell"),
    "rule": ("법령 규제 조문 준법 시행 개정 약관 소비자보호", "legal_provisions regulatory_interpretations law_revision"),
    "service": ("서비스 개선 절차 안내 불편 가입 인증 이용", "faq customer_feedback service_improvements service_notices"),
}
VIEWS = {slot: {"sem_"+s for s in views.split()} for slot, (_,views) in SLOTS.items()}
NUMERIC_DIMS = {
    "sem_published_indicators": ("indicator_name","population","sample_n","denominator_scope"),
    "sem_complaint_observations": ("category_path","measure_label_raw","value_period","period_role","reporting_period"),
    "sem_product_rate_comparison": ("product_name","deposit_term_months","rate_type_name","accumulation_name"),
    "sem_survey_answer_distribution": ("question_text","answer_raw","nonblank_answer_record_count"),
    "sem_survey_choice_distribution": ("question_text","choice_text","denominator_answer_count"),
}

def iri(kind, value):
    return URIRef(str(W)+kind+":"+hashlib.sha256(value.encode()).hexdigest())

def required_slots(req):
    text=" ".join(req.get(k,"") for k in ("need","current_service","change_hypothesis","target_product"))
    matched=[s for s,(words,_) in SLOTS.items() if any(w in text for w in words.split())]
    return matched or ["service","survey"]

def valid_iso(s):
    try:return isinstance(s,str) and date.fromisoformat(s).isoformat()==s
    except ValueError:return False

def source_ok(c,req):
    if not c or verify.source_codes(c,req) or not valid_iso(c.get("known_by")):return False
    view=c.get("view","")
    spec=co.SPECS.get(view.removeprefix("sem_"))
    return bool(view.startswith("sem_") and spec and c.get("rdf_class")==spec[1]
                and c.get("scope")==spec[2] and c.get("key") and c.get("id")==view+":"+c["key"]
                and c.get("dataset_id") and re.fullmatch(r"[a-fA-F0-9]{64}",str(c.get("snapshot_id","")))
                and c.get("values") and c.get("measured_subject"))

def cohorts(text):
    """Explicit cohort labels only. An audience hypothesis is not a measured subgroup."""
    text=re.sub(r"\s+","",str(text))
    return set(re.findall(r"(?<!\d)(?:[1-9]0대|\d{1,3}세(?:이상|이하|미만|초과)|\d{1,3}[~∼–-]\d{1,3}세)|청년|청소년|고령|시니어|사회초년생|장애인|비장애인",text))

def requested_cohorts(req):
    return cohorts(req["need"]+" "+req.get("persona",""))

def relevant(c,req,slot):
    if c["view"] not in VIEWS[slot]:return False
    # Other banks' observations may be useful context, never coverage for a named bank.
    if slot!="rule":
        bank=req.get("target_institution","")
        if bank and verify.canonical(c["measured_subject"])!=verify.canonical(bank):return False
    product=req.get("target_product","")
    if product and slot!="rule":
        vals=c["values"]
        names=[c.get("product_name"),*(vals.get(k) for k in ("product_name","named_product","source_product_name","subject_as_reported","display_product_name"))]
        if not any(verify.canonical(n)==verify.canonical(product) for n in names if n):return False
    # A system-wide/other-app observation cannot resolve a narrower app survey need.
    if slot=="survey":
        expected=requested_cohorts(req)
        # Titles/questions can mention a group without measuring its members.
        # Accept cohort coverage only when the source's respondent/population field
        # identifies that group, not when a general survey merely includes it.
        if expected:
            population=str(c["values"].get("population") or "")
            if not population or cohorts(population)!=expected or re.search(r"포함|전체|전연령|모든연령",population.replace(" ","")):return False
        topic=req["need"]+" "+req.get("current_service","")
        measured=" ".join(str(c.get(k,"")) for k in ("title","measured_subject","scope","metric"))
        measured+=" "+" ".join(c["values"].get(k,"") for k in ("question_text","indicator_name","population","instrument"))
        if any(w in topic for w in ("앱","모바일뱅킹")) and not any(w in measured for w in ("앱","모바일뱅킹","모바일 뱅킹")):return False
    # Unknown or multi-period requests do not silently become a single measured year.
    years=set(re.findall(r"(?:19|20)\d{2}(?=\s*년)",req["need"]))
    if years and (len(years)!=1 or not str(c.get("observed_at","")).startswith(next(iter(years)))):return False
    # Merely mentioning an amendment or a future rate cannot prove it applies today.
    if slot in {"rate","product","rule"}:
        lo,hi=c.get("effective_from") or "",c.get("effective_to") or ""
        if lo and (not valid_iso(lo) or lo>req["as_of"]):return False
        if hi and (not valid_iso(hi) or hi<req["as_of"]):return False
    cues=[w for w in SLOTS[slot][0].split() if w in req["need"]]
    hay=" ".join([c.get("title",""),c.get("text",""),c.get("scope","")])
    # Structured rate/product/complaint series define the metric by their semantic view.
    if cues and slot in {"survey","rule","service","lifecycle"} and not any(w in hay for w in cues):return False
    return True

def search(slot,query):
    terms=rt.terms(query)[:60]
    views=sorted(VIEWS[slot])
    if not terms:return []
    sql=("SELECT c.payload FROM lex JOIN card c ON c.idx=lex.rowid-1 WHERE lex MATCH ? "
         "AND json_extract(c.payload,'$.view') IN ("+",".join("?"*len(views))+") ORDER BY bm25(lex),c.idx LIMIT ?")
    with sqlite3.connect(f"file:{rt.filenames()[0]}?mode=ro",uri=True) as db:
        return [json.loads(p) for p, in db.execute(sql,(" OR ".join('"'+t+'"' for t in terms),*views,MAX_HITS))]

class WorkingGraph:
    """Each invocation owns both named graphs. Nothing is shared or written to disk."""
    def __init__(self,req,base):
        self.req=req;self.base=base
        self.question=iri("question",co.dump(req));ds=Dataset()
        self.records=ds.graph(URIRef(str(self.question)+":observed"))
        self.leads=ds.graph(URIRef(str(self.question)+":leads"))
        self.slots=required_slots(req)
        self.cards={};self.conflicted=set();self.groups={};self.events=[]
        for s in self.slots:self.leads.add((self.question,W.needs,W[s]))
        if req.get("change_hypothesis"):
            self.leads.add((self.question,W.proposedChange,Literal(req["change_hypothesis"])))

    def append(self,action,**data):
        self.events.append({"seq":len(self.events)+1,"action":action,**data})

    def accept(self,c):
        if not source_ok(c,self.req) or self.base is None:return False
        key=c["id"]
        if key in self.cards:return False
        paths=rt.paths_for(c,self.base,set(rt.terms(self.req["need"])))
        _,classes,_,edges,*_=self.base
        # Fail closed on unsupported view/ontology bindings. Routes to a dataset alone
        # cannot establish the type, content, identity or relevance of an observation.
        verified=[p for p in paths if p["subject_iri"] in classes and p["object_iri"] in classes
                  and (p["predicate"],p["object_iri"]) in edges.get(p["subject_iri"],())]
        if not any((p["type"]=="provenance" and p["predicate"]=="hasDataset") or
                   p["type"]=="table_lineage_not_fact" and p["predicate"]=="datasetBackedByTable" for p in verified):
            return False
        r=iri("card",key);self.cards[key]=c
        self.records.add((r,RDF.type,W.SourceRecord))
        for name in ("id","view","locator","snapshot_id","known_by","scope","metric","unit","denominator",
                     "observed_at","effective_from","effective_to","dataset_id","measured_subject","product_id"):
            if c.get(name):self.records.add((r,W[name],Literal(c[name])))
        for p in verified:
            a,b=URIRef(p["subject_iri"]),URIRef(p["object_iri"])
            if p["type"] in {"asserted","provenance"}:
                self.records.add((a,URIRef(rt.NS+p["predicate"]),b)); self.records.add((r,W.boundRow,a))
            else:self.leads.add((a,URIRef(rt.NS+p["predicate"]),b))
        self.append("source_read",card_id=key)
        # Conflicts require a common numeric observation grain. Keep both sources and
        # withhold coverage instead of resolving discrepancies by recency or averaging.
        vals=c["values"];dims=NUMERIC_DIMS.get(c["view"],())
        if dims and c.get("observed_at") and c.get("unit") and c.get("metric") and all(vals.get(d) for d in dims) and re.fullmatch(r"[+-]?[\d,.]+",str(c.get("value",""))):
            grain=(c["view"],c["measured_subject"],c["scope"],c["observed_at"],c["metric"],c["unit"],c.get("denominator"),tuple(vals[d] for d in dims))
            group=self.groups.setdefault(grain,[]);group.append(key)
            if any(not verify.equivalent_num(c["value"],self.cards[k]["value"]) for k in group):
                self.conflicted.update(group)
                for k in group:self.leads.add((iri("card",k),W.conflicted,Literal(True)))
                self.append("conflict",card_ids=list(group))
        for slot in self.slots:
            if relevant(c,self.req,slot):self.leads.add((W[slot],W.candidateRecord,r))
        return True

    def frontier(self,selected_ids=None):
        allowed=None if selected_ids is None else {iri("card",k) for k in selected_ids}
        def covered(s):
            return any((allowed is None or r in allowed) and (r,W.conflicted,Literal(True)) not in self.leads for r in self.leads.objects(W[s],W.candidateRecord))
        return [s for s in self.slots if not covered(s)]

    def query(self,slot):
        # Graph-derived labels of actual neighboring entities, not invented causality.
        words=self.req["need"];tokens=set(rt.terms(words))
        anchors=[]
        for row in sorted(set(self.records.objects(None,W.boundRow)),key=str):
            for _,neighbor in self.records.predicate_objects(row):
                label=self.base[2].get(str(neighbor),"")
                if label and len(label)<=50 and tokens.intersection(rt.terms(label)):
                    anchors.append(label)
        return " ".join([self.req.get("target_institution",""),self.req.get("target_product",""),
                         *sorted(requested_cohorts(self.req)),*dict.fromkeys(anchors[:3]),SLOTS[slot][0],words])[:600]

def prepare(req,seed,*,mode,base,read_cards,lookup=search):
    """Inject a bounded, rehydrated evidence selection, never graph-generated facts."""
    start=time.monotonic();seeds,seed_paths,meta=seed
    g=WorkingGraph(req,base);seed_ids=[c["id"] for c in seeds]
    canonical=read_cards(seed_ids)
    for key in seed_ids:
        if key in canonical and canonical[key].get("id")==key:g.accept(canonical[key])
    before=g.frontier();tried=[];extra=[]
    while mode=="dynamic" and len(tried)<MAX_SEARCHES:
        slot=next((s for s in g.frontier() if s not in tried),None)
        if slot is None:break
        tried.append(slot);query=g.query(slot);hits=lookup(slot,query)[:MAX_HITS]
        # Fetch by ID independently. Search results and graph metadata are not proof.
        hit_ids=list(dict.fromkeys(c["id"] for c in hits if c.get("id") not in g.cards and c.get("id")))
        verified=read_cards(hit_ids);added=[]
        for key in hit_ids:
            c=verified.get(key)
            if c and c.get("id")==key and source_ok(c,req) and relevant(c,req,slot) and g.accept(c):
                added.append(key);extra.append(key)
                if len(added)==2:break
        g.append("frontier_search",slot=slot,candidates=len(hits),added=added)
    if mode=="record_only":
        selected,paths=seeds,seed_paths
    else:
        eligible=[k for k in seed_ids if k in g.cards and k not in g.conflicted]
        additions=[k for k in extra if k not in g.conflicted]
        selected=[g.cards[k] for k in (eligible[:2]+additions+eligible[2:])[:rt.K]]
        words=set(rt.terms(req["need"]))
        paths_by_card=[(c["id"],rt.paths_for(c,base,words)) for c in selected]
        paths=[dict(ps[i],card_id=key) for i in range(8) for key,ps in paths_by_card if i<len(ps)][:45]
    selected_ids=[c["id"] for c in selected]
    g.append("planner_selection",card_ids=selected_ids)
    duration=round(time.monotonic()-start,4)
    trace={"mode":mode,"seed_ids":seed_ids,"selected_ids":selected_ids,"target_slots":g.slots,
           "initial_frontier":before,"unresolved_slots":g.frontier(selected_ids),"explored_unresolved_slots":g.frontier(),
           "seen_ids":list(g.cards),"conflict_ids":sorted(g.conflicted),
           "events":g.events,"limit":MAX_SEARCHES,"coverage_semantics":"typed retrieval candidates, not verified claims"}
    metrics={"mode":mode,"seed_count":len(seeds),"source_reads":len(g.cards),"focused_queries":len(tried),
             "new_selected":len(set(selected_ids)-set(seed_ids)),"unresolved":len(g.frontier(selected_ids)),"conflicts":len(g.conflicted),
             "graph_triples":len(g.records)+len(g.leads),"elapsed_s":duration}
    return (selected,paths,dict(meta,retrieval_seconds=meta["retrieval_seconds"]+duration)),trace,metrics

def review_gate(req,pool,base,read_cards,trace,stage="review"):
    """Reconcile earlier observations with newly seen ones across ALL retrieval stages."""
    g=WorkingGraph(req,base);ids=[c["id"] for c in pool]
    seen=list(dict.fromkeys([*trace.get("seen_ids",[]),*ids]));canonical=read_cards(seen)
    for key in seen:
        if key in canonical and canonical[key].get("id")==key:g.accept(canonical[key])
    prior=set(trace.get("conflict_ids",[]));excluded=g.conflicted|prior
    trace["seen_ids"]=list(g.cards);trace["conflict_ids"]=sorted(excluded)
    events=trace.setdefault("events",[])
    events.append({"seq":len(events)+1,"action":"reconcile","stage":stage,
                   "new_conflict_ids":sorted(excluded-prior),"rejected_conflict_ids":sorted(excluded.intersection(ids))})
    return [g.cards[k] for k in ids if k in g.cards and k not in excluded]
