"""Frozen, common Korean lexical+dense corpus; actual RDF edges for the graph arm."""
import fcntl
import hashlib
import json
import os
import re
import sqlite3
import time
from collections import defaultdict, OrderedDict
from threading import RLock
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from urllib.parse import quote, unquote
import numpy as np
from . import corpus as co

EMBED = "text-embedding-3-small"
DIM = 256
K = 10
NS="https://finontoli.org/ontology/"
# Semantic view to the base evidence-grain table; edges are exposed only when actually asserted.
TABLES=dict(zip(("product_versions","product_rate_comparison","product_channel","service_notices","service_improvements","customer_feedback","survey_scopes","survey_answer_distribution","survey_choice_distribution","published_indicators","complaint_observations","product_archive_listings","regulatory_designations","regulatory_design_review","legal_provisions","faq","document_passages"),("dim_product_version","fact_rate_option","bridge_product_channel","fact_service_notice","fact_service_improvement","fact_customer_feedback","dim_survey_scope","fact_survey_answer","bridge_survey_choice","fact_published_indicator","fact_complaint_observation","fact_archive_listing","fact_regulatory_designation","rule_design_review","rule_legal_clause","fact_faq","fact_document_passage")))
TABLES.update(service_lifecycle_events="fact_lifecycle_event",regulatory_interpretations="fact_legal_interpretation",postal_product="fact_postal_product",ibk_product_sheet_cell="fact_ibk_product_sheet_cell",law_revision="fact_law_revision",insured_company_observation="fact_insured_company_observation",bank_reporting_coverage="fact_bank_stat_row")
def terms(s):
    words=re.findall(r"[가-힣]{1,}|[a-z0-9]+",s.lower())
    return list(dict.fromkeys(x for w in words for x in ([w]+([w[i:i+2] for i in range(len(w)-1)] if re.search("[가-힣]",w) else []))))
def safe_url(s):
    import urllib.parse
    match=re.search(r"https://[^\s\]<>\)]+",s or "")
    if not match:return ""
    u=urllib.parse.urlsplit(match[0])
    if not u.hostname or u.username or u.password or u.hostname in {"localhost","drive.google.com","docs.google.com","app.notion.com"} or ":" in u.hostname or re.fullmatch(r"[\d.]+",u.hostname):return ""
    qs=urllib.parse.urlencode([(k,v) for k,v in urllib.parse.parse_qsl(u.query) if not re.search(r"token|key|auth|secret|password|signature|session",k,re.I)])
    return urllib.parse.urlunsplit(("https",u.netloc,u.path,qs,""))
def get_client():
    from dotenv import load_dotenv
    from openai import OpenAI
    load_dotenv(co.ROOT/".env",override=False)
    k=os.environ.get("OPENAI_API_KEY","")
    if not k:raise RuntimeError("OpenAI API 키가 설정되지 않았습니다.")
    return OpenAI(api_key=k,base_url="https://api.openai.com/v1",max_retries=2,timeout=100)
def embedding_text(c):
    return co.public_text(" | ".join([c["title"],c["scope"],c["measured_subject"],c["text"]]),310)
def embed_batch(client,texts):
    r=client.embeddings.create(model=EMBED,input=texts,dimensions=DIM)
    v=np.asarray([x.embedding for x in sorted(r.data,key=lambda v:v.index)],dtype=np.float32)
    if v.shape!=(len(texts),DIM) or not np.isfinite(v).all():raise RuntimeError("임베딩 응답 형식이 일치하지 않습니다.")
    v/=np.maximum(np.linalg.norm(v,axis=1,keepdims=True),1e-8)
    return v,int(r.usage.total_tokens)
def filenames():
    return (co.CACHE/"cards.sqlite",co.CACHE/"embeddings.npy",co.CACHE/"index.json")
def prepare():
    """Explicit setup: build once, lock across processes, cache only under ignored data/."""
    directory=co.view_dir()
    missing=[k for k in co.SPECS if not(directory/("sem_"+k+".csv")).is_file()]
    if missing:raise RuntimeError("근거 뷰 준비 중: "+", ".join(missing))
    sha=co.fingerprint(directory)
    co.CACHE.mkdir(parents=True,exist_ok=True)
    dbp,vp,mp=filenames()
    with (co.CACHE/"build.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if dbp.is_file() and vp.is_file() and mp.is_file() and json.loads(mp.read_text()).get("fingerprint")==sha:
            return json.loads(mp.read_text())
        start=time.monotonic()
        cards=sorted(co.build_cards(directory),key=lambda c:c["id"])
        if not cards or len(cards)!=len({c["id"] for c in cards}):raise RuntimeError("근거 식별자가 비어 있거나 중복됐습니다.")
        tmpp=co.CACHE/(sha+".sqlite.tmp")
        with sqlite3.connect(tmpp) as db:
            db.executescript("DROP TABLE IF EXISTS card; DROP TABLE IF EXISTS lex; CREATE TABLE card(idx INTEGER PRIMARY KEY,id TEXT UNIQUE NOT NULL,payload TEXT NOT NULL); CREATE VIRTUAL TABLE lex USING fts5(words);")
            for idx,c in enumerate(cards):
                c["source_url"]=safe_url(c["source_url"]); c.pop("snapshot_url",None)
                db.execute("INSERT INTO card VALUES(?,?,?)",(idx,c["id"],co.dump(c)))
                db.execute("INSERT INTO lex(rowid,words) VALUES(?,?)",(idx+1," ".join(terms(c["title"]+" "+c["measured_subject"]+" "+c["text"]))))
        client=get_client(); old_rows={}; old_vec=None; old_manifest={}
        if dbp.exists() and vp.exists() and mp.exists():
            old_manifest=json.loads(mp.read_text());old_vec=np.load(vp,mmap_mode="r",allow_pickle=False)
            if old_manifest.get("embedding_model")==EMBED and old_vec.shape==(old_manifest.get("card_count"),DIM):
                with sqlite3.connect(f"file:{dbp}?mode=ro",uri=True) as prior:
                    for i,key,value in prior.execute("SELECT idx,id,payload FROM card"):
                        old_rows[key]=(i,embedding_text(json.loads(value)))
        reused=sum(1 for c in cards if c["id"] in old_rows and old_rows[c["id"]][1]==embedding_text(c))
        # Batches are resumable; cached arrays contain derived features, never API keys.
        stage=co.CACHE/("vec-"+sha[:16]);stage.mkdir(exist_ok=True)
        size=96
        def batch(start):
            p=stage/f"{start}.npy";tp=stage/f"{start}.tokens"
            if p.is_file() and tp.is_file():return np.load(p,allow_pickle=False),int(tp.read_text())
            batch_cards=cards[start:start+size];v=np.empty((len(batch_cards),DIM),dtype=np.float32);todo=[]
            for offset,c in enumerate(batch_cards):
                cached=old_rows.get(c["id"]);txt=embedding_text(c)
                if cached and cached[1]==txt:v[offset]=old_vec[cached[0]]
                else:todo.append((offset,txt))
            n=0
            if todo:
                fresh,n=embed_batch(client,[txt for i,txt in todo]);v[[i for i,txt in todo]]=fresh
            np.save(p,v,allow_pickle=False);tp.write_text(str(n))
            return v,n
        with ThreadPoolExecutor(max_workers=3) as pool:results=list(pool.map(batch,range(0,len(cards),size)))
        out=co.CACHE/"embeddings.tmp.npy";np.save(out,np.vstack([v for v,n in results]),allow_pickle=False)
        manifest={"fingerprint":sha,"card_count":len(cards),"views":sorted({c["view"] for c in cards}),"method":"SQLite FTS5 BM25 + OpenAI dense RRF","embedding_model":EMBED,"dimensions":DIM,"index_input_tokens":sum(n for v,n in results)+(old_manifest.get("index_input_tokens",0) if reused else 0),"incremental_input_tokens":sum(n for v,n in results),"reused_vectors":reused,"datasets":len({c["dataset_id"] for c in cards}),"source_files":len({c["source_file_id"] for c in cards}),"build_seconds":round(time.monotonic()-start,3)}
        tmpm=co.CACHE/"index.tmp";tmpm.write_text(co.dump(manifest))
        os.replace(tmpp,dbp);os.replace(out,vp);os.replace(tmpm,mp)
        return manifest
@lru_cache(maxsize=2)
def load_vectors(path,stamp):
    return np.load(path,mmap_mode="r",allow_pickle=False)
_queries=OrderedDict();_query_lock=RLock()
def query_vector(text):
    with _query_lock:
        if text in _queries:
            _queries.move_to_end(text);return _queries[text],0
        v,n=embed_batch(get_client(),[text]);_queries[text]=v
        if len(_queries)>256:_queries.popitem(last=False)
        return v,n
@lru_cache(maxsize=2)
def graph_data(path,mtime):
    from rdflib import Graph,URIRef
    from rdflib.namespace import RDF,RDFS
    g=Graph();g.parse(path,format="turtle")
    idbase=NS+"id/";nodes=defaultdict(list);byclass={};labels={};edges=defaultdict(list)
    topic_theme={}
    for s,_,obj in g.triples((None,RDF.type,None)):
        u=str(s)
        if u.startswith(idbase):
            cls,key=u[len(idbase):].split("/",1)
            if u not in byclass:
                byclass[u]=cls;nodes[unquote(key)].append(u)
                all_labels=list(g.objects(s,RDFS.label));label=next((v for v in all_labels if v.language=="ko"),all_labels[0] if all_labels else None)
                labels[u]=str(label or unquote(key))[:130]
    allowed={"issuedBy","versionOfProduct","hasProductVersion","rateForVersion","hasRateOption","surveyScope","surveyQuestion","questionInScope","provisionOf","reviewsProvision","designationConcernsService","salesClosureOf","partOfDocument","hasDataset","hasSourceFile","topicRoutesDataset","personaHasTopic","routeDataset","routeTopic","datasetBackedByTable"}
    for prop in allowed:
        for s,_,o in g.triples((None,URIRef(NS+prop),None)):
            a,b=str(s),str(o)
            if a in byclass and b in byclass:edges[a].append((prop,b))
            if prop=="topicRoutesDataset":topic_theme.setdefault(b,[]).append(a)
    # Survey aggregate IRIs are opaque generated hashes. Join the exact documented four-part source locator,
    # never a respondent or a fuzzy answer-label match; answer text can itself contain a pipe.
    for s,_,v in g.triples((None,URIRef(NS+"sourceLocator"),None)):
        if byclass.get(str(s))!="SurveyObservation":continue
        parts=str(v).split(" | ",3)
        if len(parts)==4 and parts[0] in {"sem_survey_answer_distribution.csv","sem_survey_choice_distribution.csv"}:
            nodes[parts[0][:-4]+":"+"|".join(parts[1:])]=[str(s)]
    links={}
    for s,cls in byclass.items():
        if cls=="PlanningEvidenceLink":
            e=dict(edges[s]);a,b=e.get("routeTopic"),e.get("routeDataset")
            if a and b:links[a,b]=s
    personas=defaultdict(list)
    for key,typed in byclass.items():
        if typed=="PersonaArchetype":
            for p,t in edges[key]:
                if p=="personaHasTopic":personas[t].append(key)
    return nodes,byclass,labels,edges,topic_theme,links,personas
def paths_for(c,g,query):
    nodes,classes,labels,edges,theme,links,personas=g
    candidates=nodes.get(c["id"]) or nodes.get(c["key"],[])
    dataset=NS+"id/Dataset/"+quote(c["dataset_id"],safe="")
    intended="ServiceImprovementCase" if c["view"]=="sem_service_improvements" else c["rdf_class"]
    roots=[n for n in candidates if classes[n]==intended and ("hasDataset",dataset) in edges.get(n,())]
    # A view row can be outside the ABox. Dataset routing is not direct evidence for it.
    chosen=[]
    for n in roots:
        for p,o in sorted(edges[n],key=lambda a:(a[0] in {"hasDataset","hasSourceFile"},a[0],a[1]))[:5]:
            chosen.append({"subject":labels[n],"predicate":p,"object":labels[o],"subject_iri":n,"object_iri":o,"type":"provenance" if p in {"hasSourceFile","hasDataset"} else "asserted"})
    for t in sorted(theme.get(dataset,[]),key=lambda u:(-len(set(terms(labels[u]))&query),u))[:1]:
        for person in sorted(personas.get(t,[])):
            if len(set(terms(labels[person])) & query)>=2:
                chosen.append({"subject":labels[person],"predicate":"personaHasTopic","object":labels[t],"subject_iri":person,"object_iri":t,"type":"design_route_not_fact"});break
        link=links.get((t,dataset))
        if link:
            chosen.append({"subject":labels[link],"predicate":"routeDataset","object":labels.get(dataset,c["dataset_id"]),"subject_iri":link,"object_iri":dataset,"type":"design_route_not_fact"})
        chosen.append({"subject":labels[t],"predicate":"topicRoutesDataset","object":labels.get(dataset,c["dataset_id"]),"subject_iri":t,"object_iri":dataset,"type":"design_route_not_fact"})
    table=NS+"id/EvidenceTable/"+TABLES.get(c["view"][4:],"")
    if ("datasetBackedByTable",table) in edges.get(dataset,()):
        chosen.append({"subject":labels[dataset],"predicate":"datasetBackedByTable","object":labels[table],"subject_iri":dataset,"object_iri":table,"type":"table_lineage_not_fact"})
    return chosen
def eligible(c,asof):
    # Unknown or later-public information is not usable for an as-of question.
    return bool(c.get("known_by") and c["known_by"]<=asof)
def retrieve(req,graph=False,k=K,*,static_extension=0):
    begin=time.monotonic();dbp,vp,mp=filenames()
    if not all(p.is_file() for p in (dbp,vp,mp)):raise RuntimeError("검색 인덱스가 준비되지 않았습니다. python -m finontoli.index 명령을 먼저 실행하세요.")
    if graph and not co.ONTOLOGY.is_file():raise RuntimeError("최종 온톨로지가 아직 준비되지 않았습니다.")
    query=" ".join(req.get(k,"") for k in ["target_institution","target_product","current_service","change_hypothesis","need","persona"]).strip()[:2600]
    words=terms(query)[:100];lim=100
    vector,qtok=query_vector(query)
    arr=load_vectors(str(vp),vp.stat().st_mtime_ns);scores=arr@vector[0]
    dense=np.argsort(-scores,kind="stable")[:lim].tolist()
    with sqlite3.connect(f"file:{dbp}?mode=ro",uri=True) as db:
        lex=[r[0]-1 for r in db.execute("SELECT rowid FROM lex WHERE lex MATCH ? ORDER BY bm25(lex) LIMIT ?",(" OR ".join('"'+w+'"' for w in words) or '""',lim))]
        rank=defaultdict(float)
        for found in (dense,lex):
            for i,v in enumerate(found):rank[v]+=1/(60+i+1)
        maybe=sorted(rank)
        loaded={i:json.loads(s) for i,s in db.execute(f"SELECT idx,payload FROM card WHERE idx IN ({','.join('?' for _ in maybe)})",maybe)} if maybe else {}
    choices=[i for i in maybe if eligible(loaded[i],req["as_of"])]
    pathmap={};n=len(choices);qt=set(words)
    target=req.get("target_institution","");prod=req.get("target_product","")
    for i in choices:
        c=loaded[i]
        if target and target in c["measured_subject"]:rank[i]+=.024
        if prod and prod==c["product_name"]:rank[i]+=.042
        if c["product_name"] and c["product_name"] in query:rank[i]+=.036
    if graph:
        gd=graph_data(str(co.ONTOLOGY),co.ONTOLOGY.stat().st_mtime_ns)
        for i in choices:
            c=loaded[i];paths=paths_for(c,gd,qt);pathmap[i]=paths
            # Scope alignment and explicit product bindings only. Never equate a survey respondent with a persona.
            for p in paths:
                if p["type"]=="asserted":
                    if p["subject"] in query or p["object"] in query:rank[i]+=.009
                    if p["predicate"]=="surveyScope" and any(x in query for x in ("설문","만족")):rank[i]+=.005
                elif p["type"]=="design_route_not_fact":
                    rank[i]+=min(len(qt&set(terms(p["subject"]))),3)*.001
    chosen=[];counts=defaultdict(int)
    for i in sorted(choices,key=lambda x:(-rank[x],x)):
        c=loaded[i];grp=(c["view"],c["product_id"] or c["dataset_id"])
        if counts[grp]>=max(2,k//3):continue
        chosen.append(i);counts[grp]+=1
        if len(chosen)==k:break
    # A matched-context control uses the NEXT ranked cards of this same retrieval.
    # Keep the original seed selection and diversity cap exactly unchanged.
    extension=[]
    if static_extension:
        for i in sorted(choices,key=lambda x:(-rank[x],x)):
            if i in chosen:continue
            c=loaded[i];grp=(c["view"],c["product_id"] or c["dataset_id"])
            if counts[grp]>=max(2,k//3):continue
            extension.append(loaded[i]);counts[grp]+=1
            if len(extension)==min(3,max(0,int(static_extension))):break
    # Interleave evidence cards so a high-degree product cannot exhaust every trace slot.
    longest=max((len(pathmap.get(i,[])) for i in chosen),default=0)
    pathout=[dict(pathmap[i][j],card_id=loaded[i]["id"]) for j in range(longest) for i in chosen if j<len(pathmap.get(i,[]))][:45]
    return [loaded[i] for i in chosen],pathout,{"candidate_count":len(maybe),"asof_excluded":len(maybe)-n,"retrieval_seconds":round(time.monotonic()-begin,4),"embedding_input_tokens":qtok,"query_embedding_model":EMBED,**({"static_extension_cards":extension} if static_extension else {})}

