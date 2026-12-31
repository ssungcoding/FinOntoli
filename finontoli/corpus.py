"""Source-qualified evidence projections. Raw respondent records are deliberately excluded."""
import csv
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
VIEWS = DATA / "semantic_model_EN"
ONTOLOGY = DATA / "ontology" / "finontoli_final.ttl"
CACHE = DATA / "runtime"
SCHEMA_VERSION = "cards-v5"
# Stable source key, ontology primary class, scope, and fields exposed to the planner.
SPECS = {
    "service_lifecycle_events": ("event_id","LifecycleEvent","보호상품의 공시 판매중단일 (기존 계약 종료 아님)","provider_as_reported subject_as_reported event_type event_date date_role interpretation"),
    "regulatory_interpretations": ("interpretation_id","LegalInterpretation","특정 사안에 대한 법령해석 회신","question_title reply_title reply_text registration_date reply_date cited_laws_raw cited_articles_raw authority_scope"),
    "postal_product": ("postal_observation_id","PostalProduct","우체국예금 상품 공시","source_product_name product_category customer_eligibility online_join_code one_account_code min_term_raw max_term_raw interest_method tax_class"),
    "ibk_product_sheet_cell": ("sheet_cell_id","","IBK 고정 공시표의 상품·행·열","display_product_name disclosure_as_of sheet_name section_label term_label value_raw unit_note"),
    "law_revision": ("revision_id","LawRevision","공포와 시행이 구분된 법령 개정 기록","law_name instrument_type authority change_type promulgation_date effective_date temporal_scope"),
    "insured_company_observation": ("company_observation_id","","금융회사 부보 상태 (개별 상품 보장과 별개)","display_name_as_first_observed basis_date insured_code business_area_name revision_date"),
    "bank_reporting_coverage": ("dataset_id|period_month|stat_table","","금융통계 표의 관측 범위 (실적 수치 아님)","period_month stat_table source_record_count"),
    "product_versions": ("version_id","ProductVersion","상품 공시 버전","institution_name product_name product_kind disclosure_month join_way join_member special_conditions maturity_interest max_limit_raw disclosure_start_date disclosure_end_date other_notes"),
    "product_rate_comparison": ("rate_option_id","RateOption","상품 버전별 금리 옵션","institution_name product_name disclosure_month deposit_term_months rate_type_name accumulation_name base_rate_pct max_rate_pct join_way special_conditions disclosure_start_date disclosure_end_date"),
    "product_channel": ("version_channel_id","","상품 버전의 가입채널","institution_name product_name disclosure_month channel_published join_way join_member"),
    "service_notices": ("observation_id","ServiceNotice","은행이 공지한 사건","title posted_date event_type event_date named_product interpretation body"),
    "service_improvements": ("observation_id","ServiceImprovement","은행 공개 개선사례","headline year_month description interpretation"),
    "customer_feedback": ("observation_id","CustomerFeedback","은행 공개 의견반영 사례","cohort_year_raw service_name_as_published opinion_as_published interpretation"),
    "survey_scopes": ("scope_id","SurveyScope","조사 전체","provider_name instrument unit_of_analysis excluded_inference"),
    "survey_answer_distribution": ("scope_id|question_id|answer_raw","SurveyObservation","조사 응답자·문항","question_text answer_raw answer_record_count nonblank_answer_record_count answer_record_share_pct"),
    "survey_choice_distribution": ("scope_id|question_id|choice_text","SurveyObservation","조사 응답자·복수 문항","question_text choice_text choice_answer_count denominator_answer_count choice_share_pct"),
    "published_indicators": ("indicator_id","PublishedIndicator","공표 조사 모집단·문항","indicator_name measured_value unit reference_period population sample_n denominator_scope evidence_text interpretation_limit"),
    "complaint_observations": ("observation_id","ComplaintObservation","공시 기관·집계범주·분기","dataset_title table_caption reporting_period value_period period_role category_path measure_label_raw value_raw unit_as_published"),
    "product_archive_listings": ("archive_listing_id","ArchiveListing","판매 중단 상품 목록","source_product_name category_reported description listed_channels status_evidence sales_end_date"),
    "regulatory_designations": ("designation_id","DesignationEvent","공개 지정 기록","provider_as_published service_name designation_date event_type interpretation"),
    "regulatory_design_review": ("review_id","DesignReviewPrompt","법령 검토 질문","topic review_question decision_scope law_name article_number article_title article_effective_date rule_scope provision_text"),
    "legal_provisions": ("clause_id","LegalProvision","특정 법령 버전 조문","law_name article_number article_title article_effective_date rule_scope provision_text"),
    "faq": ("observation_id","FAQ","공개 FAQ","question answer dataset_title"),
    "document_passages": ("passage_id","EvidencePassage","원문 특정 구간","document_title title source_text passage_text text passage_content evidence_scope limitation"),
}
LABELS = dict(s.split(":",1) for s in (
"disclosure_month:공시월","institution_name:기관","product_name:상품","join_way:가입 경로","join_member:가입 대상","special_conditions:우대 조건","maturity_interest:만기 후 이율","deposit_term_months:기간(개월)","base_rate_pct:기본금리(%)","max_rate_pct:최고우대금리(%)","rate_type_name:이자 방식","answer_record_count:응답 건수","nonblank_answer_record_count:유효 응답 분모","answer_record_share_pct:응답 비율(%)","choice_answer_count:선택 건수","denominator_answer_count:유효 응답 분모","choice_share_pct:선택률(%)","reported_at:공표 시점","reporting_period:공시 분기","value_period:값의 분기","period_role:해당·비교 분기","observation_grain:관측단위","unit_as_published:공시 단위","population:관측 모집단","sample_n:표본수","reference_period:조사 시점","denominator_scope:분모 범위","interpretation_limit:해석 제한","question_text:질문","answer_raw:응답","choice_text:선택지","observed_at:관측 시점","interpretation:해석 범위","source_product_name:상품명","effective_date:시행일","designation_date:지정일","measured_value:측정값","category_path:공시 항목","value_raw:공시값"))
def rows(path):
    if not path.is_file():
        return
    csv.field_size_limit(30_000_000)
    with path.open(encoding="utf-8-sig",newline="") as f:
        yield from csv.DictReader(f)

def view_dir(base=None):
    p = Path(base or VIEWS)
    for folder in (p/"01_semantic_views", p):
        if (folder/"sem_product_versions.csv").is_file():
            return folder
    raise RuntimeError("표준화된 금융 자료가 없습니다. data/semantic_model_EN 경로를 확인하세요.")

def public_text(value,limit=1000):
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    text = re.sub(r"\b[A-Za-z0-9._%+-]+@[\w.-]+\.[A-Za-z]{2,}\b|(?<!\d)01[016789][- ]?\d{3,4}[- ]?\d{4}(?!\d)|(?<!\d)\d{6}[- ][1-8]\d{6}(?!\d)", "[비식별]", text)
    return text[:limit]
def first(d,*keys):
    return next((str(d[k]).strip() for k in keys if d.get(k)), "")
def date_value(value):
    """Conservatively use the end of a coarse period; never label this its publication date."""
    s=str(value or "")
    m=re.search(r"(20\d\d|19\d\d)(?:[-./]?(0[1-9]|1[0-2])(?:[-./]?([0-3]\d))?)?",s)
    if not m:return ""
    import calendar,datetime
    y=int(m[1]);mo=int(m[2] or 12);day=int(m[3] or calendar.monthrange(y,mo)[1])
    try:return datetime.date(y,mo,day).isoformat()
    except ValueError:return ""
def closure_keys():
    from urllib.parse import unquote
    if not ONTOLOGY.is_file():raise RuntimeError("검증된 판매중단 표본을 위한 최종 온톨로지가 필요합니다.")
    prefix="<https://finontoli.org/ontology/id/LifecycleEvent/"
    with ONTOLOGY.open(encoding="utf8") as stream:
        keys={unquote(line[len(prefix):line.index(">")]) for line in stream if line.startswith(prefix) and "> a " in line}
    if len(keys)!=100:raise RuntimeError("검증된 온톨로지 생애주기 표본(100행)이 일치하지 않습니다.")
    return keys
def build_cards(folder):
    closure_sample=closure_keys()
    sources={r["dataset_id"]:r for r in rows(folder/"sem_dataset_coverage.csv")}
    files={r["source_file_id"]:r for r in rows(folder/"sem_source_files.csv")}
    by_ds={}
    for f in files.values():by_ds.setdefault(f["dataset_id"],[]).append(f)
    scopes={r["scope_id"]:r for r in rows(folder/"sem_survey_scopes.csv")}
    for suffix,(keys,cls,level,cols) in SPECS.items():
        view="sem_"+suffix
        for r in rows(folder/(view+".csv")):
            if suffix=="service_lifecycle_events" and r.get("event_id") not in closure_sample:continue
            if suffix=="survey_answer_distribution" and (int(r.get("answer_record_count") or 0)<5 or len(r.get("answer_raw",""))>60):continue
            if suffix=="legal_provisions" and r.get("rule_scope")=="section_heading":continue
            parts=[r.get(k,"") for k in keys.split("|")]
            if not all(parts):continue
            key="|".join(parts);scope=scopes.get(r.get("scope_id"),{});ds=r.get("dataset_id") or scope.get("dataset_id","")
            reg=sources.get(ds,{});f=files.get(r.get("source_file_id"),{})
            if not f and len(by_ds.get(ds,[]))==1:f=by_ds[ds][0]
            if not ds or not reg:continue
            loc=first(r,"source_locator","source_row_id","locator","anchor","page_anchor","source_page","source_member_id")
            if not loc:loc=view+":"+key
            title=first(r,"product_name","indicator_name","question_text","headline","title","service_name_as_published","source_product_name","service_name","subject_as_reported","question_title","display_product_name","law_name","display_name_as_first_observed","stat_table","question","article_title","document_title","instrument","dataset_title") or reg.get("dataset_title","")
            values={k:public_text(r[k],900 if k in {"provision_text","passage_text","text","passage_content","source_text","body","answer","special_conditions"} else 400) for k in cols.split() if r.get(k)}
            if suffix=="document_passages" and not any(k in values for k in ("source_text","passage_text","text","passage_content")):
                for k,v in r.items():
                    if ("text" in k or "excerpt" in k) and v:values[k]=public_text(v)
            detail="; ".join(f"{LABELS.get(k,k)}: {v}" for k,v in values.items())
            if not detail:continue
            obs=first(r,"value_period","reference_period","disclosure_month","year_month","cohort_year_raw","period_month","basis_date","disclosure_as_of","event_date","reply_date","designation_date","posted_date") or ("2025" if scope.get("scope_id")=="KINFA_APP_2025" else "")
            pub=first(r,"posted_date","published_at","promulgation_date","reply_date")
            # Known-by gates must not backdate a present-day snapshot merely because it describes a past event.
            known=date_value(pub) or date_value(f.get("archive_created_at")) or None
            subject=first(r,"institution_name","provider_name","population","provider_as_reported","display_name_as_first_observed") or scope.get("provider_name") or reg.get("provider_name","")
            metric=first(r,"indicator_name","question_text","measure_label_raw")
            if suffix=="product_rate_comparison":metric="기본금리·최고우대금리"
            actual=first(r,"measured_value","value_raw","answer_record_count","choice_answer_count","base_rate_pct")
            unit=first(r,"unit","unit_as_published","unit_note") or ("건" if suffix.startswith("survey_") and actual else "%" if suffix=="product_rate_comparison" else "")
            obj={"id":view+":"+key,"view":view,"key":key,"rdf_class":cls,"title":public_text(title,200),"text":public_text(detail,2300),"source_url":reg.get("source_url",""),"snapshot_url":f.get("drive_url",r.get("drive_url","")),"locator":loc,"snapshot_id":f.get("sha256",r.get("sha256","")),"source_file_id":f.get("source_file_id",r.get("source_file_id","")),"dataset_id":ds,"scope":level,"measured_subject":subject,"subject_id":first(r,"institution_id","scope_id"),"product_id":r.get("product_id",""),"product_name":r.get("product_name",""),"observed_at":obs,"published_at":pub,"known_by":known,"effective_from":first(r,"article_effective_date","disclosure_start_date","effective_date"),"effective_to":first(r,"disclosure_end_date"),"metric":metric,"value":actual,"unit":unit,"denominator":first(r,"sample_n","nonblank_answer_record_count","denominator_answer_count"),"strength":("CONSTRAINT" if suffix in {"legal_provisions","regulatory_design_review","regulatory_interpretations","law_revision"} else "COVERAGE" if suffix=="bank_reporting_coverage" else "CASE" if suffix in {"customer_feedback","service_improvements","regulatory_designations"} else "DIRECT"),"limit":scope.get("excluded_inference") or first(r,"interpretation_limit","interpretation","decision_scope","authority_scope","temporal_scope","limitation") or reg.get("observation_grain",""),"values":values}
            yield obj
def fingerprint(folder):
    h=hashlib.sha256(SCHEMA_VERSION.encode());h.update("|".join(sorted(closure_keys())).encode())
    for p in sorted([folder/("sem_"+k+".csv") for k in [*SPECS,"dataset_coverage","source_files"]]):
        if p.is_file():h.update(p.name.encode());h.update(p.read_bytes())
    return h.hexdigest()
def dump(obj):return json.dumps(obj,ensure_ascii=False,separators=(",",":"))
