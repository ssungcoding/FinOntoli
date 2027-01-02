"""Source-qualified evidence projections. Raw respondent records are deliberately excluded."""
import calendar
import csv
import datetime
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
VIEWS = DATA / "semantic_model_EN"
ONTOLOGY = DATA / "ontology" / "finontoli_final.ttl"
CACHE = DATA / "runtime"
SCHEMA_VERSION = "cards-v5"

LONG_TEXT_FIELDS = frozenset({
    "provision_text",
    "passage_text",
    "text",
    "passage_content",
    "source_text",
    "body",
    "answer",
    "special_conditions",
})
CONSTRAINT_VIEWS = frozenset({
    "legal_provisions",
    "regulatory_design_review",
    "regulatory_interpretations",
    "law_revision",
})
CASE_VIEWS = frozenset({
    "customer_feedback",
    "service_improvements",
    "regulatory_designations",
})

PII_PATTERN = re.compile(
    r"\b[A-Za-z0-9._%+-]+@[\w.-]+\.[A-Za-z]{2,}\b"
    r"|(?<!\d)01[016789][- ]?\d{3,4}[- ]?\d{4}(?!\d)"
    r"|(?<!\d)\d{6}[- ][1-8]\d{6}(?!\d)"
)
DATE_PATTERN = re.compile(
    r"(20\d\d|19\d\d)(?:[-./]?(0[1-9]|1[0-2])(?:[-./]?([0-3]\d))?)?"
)

# Stable source key, ontology primary class, scope, and fields exposed to the planner.
SPECS = {
    "service_lifecycle_events": (
        "event_id",
        "LifecycleEvent",
        "보호상품의 공시 판매중단일 (기존 계약 종료 아님)",
        "provider_as_reported subject_as_reported event_type event_date date_role interpretation",
    ),
    "regulatory_interpretations": (
        "interpretation_id",
        "LegalInterpretation",
        "특정 사안에 대한 법령해석 회신",
        "question_title reply_title reply_text registration_date reply_date cited_laws_raw cited_articles_raw authority_scope",
    ),
    "postal_product": (
        "postal_observation_id",
        "PostalProduct",
        "우체국예금 상품 공시",
        "source_product_name product_category customer_eligibility online_join_code one_account_code min_term_raw max_term_raw interest_method tax_class",
    ),
    "ibk_product_sheet_cell": (
        "sheet_cell_id",
        "",
        "IBK 고정 공시표의 상품·행·열",
        "display_product_name disclosure_as_of sheet_name section_label term_label value_raw unit_note",
    ),
    "law_revision": (
        "revision_id",
        "LawRevision",
        "공포와 시행이 구분된 법령 개정 기록",
        "law_name instrument_type authority change_type promulgation_date effective_date temporal_scope",
    ),
    "insured_company_observation": (
        "company_observation_id",
        "",
        "금융회사 부보 상태 (개별 상품 보장과 별개)",
        "display_name_as_first_observed basis_date insured_code business_area_name revision_date",
    ),
    "bank_reporting_coverage": (
        "dataset_id|period_month|stat_table",
        "",
        "금융통계 표의 관측 범위 (실적 수치 아님)",
        "period_month stat_table source_record_count",
    ),
    "product_versions": (
        "version_id",
        "ProductVersion",
        "상품 공시 버전",
        "institution_name product_name product_kind disclosure_month join_way join_member special_conditions maturity_interest max_limit_raw disclosure_start_date disclosure_end_date other_notes",
    ),
    "product_rate_comparison": (
        "rate_option_id",
        "RateOption",
        "상품 버전별 금리 옵션",
        "institution_name product_name disclosure_month deposit_term_months rate_type_name accumulation_name base_rate_pct max_rate_pct join_way special_conditions disclosure_start_date disclosure_end_date",
    ),
    "product_channel": (
        "version_channel_id",
        "",
        "상품 버전의 가입채널",
        "institution_name product_name disclosure_month channel_published join_way join_member",
    ),
    "service_notices": (
        "observation_id",
        "ServiceNotice",
        "은행이 공지한 사건",
        "title posted_date event_type event_date named_product interpretation body",
    ),
    "service_improvements": (
        "observation_id",
        "ServiceImprovement",
        "은행 공개 개선사례",
        "headline year_month description interpretation",
    ),
    "customer_feedback": (
        "observation_id",
        "CustomerFeedback",
        "은행 공개 의견반영 사례",
        "cohort_year_raw service_name_as_published opinion_as_published interpretation",
    ),
    "survey_scopes": (
        "scope_id",
        "SurveyScope",
        "조사 전체",
        "provider_name instrument unit_of_analysis excluded_inference",
    ),
    "survey_answer_distribution": (
        "scope_id|question_id|answer_raw",
        "SurveyObservation",
        "조사 응답자·문항",
        "question_text answer_raw answer_record_count nonblank_answer_record_count answer_record_share_pct",
    ),
    "survey_choice_distribution": (
        "scope_id|question_id|choice_text",
        "SurveyObservation",
        "조사 응답자·복수 문항",
        "question_text choice_text choice_answer_count denominator_answer_count choice_share_pct",
    ),
    "published_indicators": (
        "indicator_id",
        "PublishedIndicator",
        "공표 조사 모집단·문항",
        "indicator_name measured_value unit reference_period population sample_n denominator_scope evidence_text interpretation_limit",
    ),
    "complaint_observations": (
        "observation_id",
        "ComplaintObservation",
        "공시 기관·집계범주·분기",
        "dataset_title table_caption reporting_period value_period period_role category_path measure_label_raw value_raw unit_as_published",
    ),
    "product_archive_listings": (
        "archive_listing_id",
        "ArchiveListing",
        "판매 중단 상품 목록",
        "source_product_name category_reported description listed_channels status_evidence sales_end_date",
    ),
    "regulatory_designations": (
        "designation_id",
        "DesignationEvent",
        "공개 지정 기록",
        "provider_as_published service_name designation_date event_type interpretation",
    ),
    "regulatory_design_review": (
        "review_id",
        "DesignReviewPrompt",
        "법령 검토 질문",
        "topic review_question decision_scope law_name article_number article_title article_effective_date rule_scope provision_text",
    ),
    "legal_provisions": (
        "clause_id",
        "LegalProvision",
        "특정 법령 버전 조문",
        "law_name article_number article_title article_effective_date rule_scope provision_text",
    ),
    "faq": (
        "observation_id",
        "FAQ",
        "공개 FAQ",
        "question answer dataset_title",
    ),
    "document_passages": (
        "passage_id",
        "EvidencePassage",
        "원문 특정 구간",
        "document_title title source_text passage_text text passage_content evidence_scope limitation",
    ),
}

LABELS = {
    "disclosure_month": "공시월",
    "institution_name": "기관",
    "product_name": "상품",
    "join_way": "가입 경로",
    "join_member": "가입 대상",
    "special_conditions": "우대 조건",
    "maturity_interest": "만기 후 이율",
    "deposit_term_months": "기간(개월)",
    "base_rate_pct": "기본금리(%)",
    "max_rate_pct": "최고우대금리(%)",
    "rate_type_name": "이자 방식",
    "answer_record_count": "응답 건수",
    "nonblank_answer_record_count": "유효 응답 분모",
    "answer_record_share_pct": "응답 비율(%)",
    "choice_answer_count": "선택 건수",
    "denominator_answer_count": "유효 응답 분모",
    "choice_share_pct": "선택률(%)",
    "reported_at": "공표 시점",
    "reporting_period": "공시 분기",
    "value_period": "값의 분기",
    "period_role": "해당·비교 분기",
    "observation_grain": "관측단위",
    "unit_as_published": "공시 단위",
    "population": "관측 모집단",
    "sample_n": "표본수",
    "reference_period": "조사 시점",
    "denominator_scope": "분모 범위",
    "interpretation_limit": "해석 제한",
    "question_text": "질문",
    "answer_raw": "응답",
    "choice_text": "선택지",
    "observed_at": "관측 시점",
    "interpretation": "해석 범위",
    "source_product_name": "상품명",
    "effective_date": "시행일",
    "designation_date": "지정일",
    "measured_value": "측정값",
    "category_path": "공시 항목",
    "value_raw": "공시값",
}

TITLE_KEYS = (
    "product_name", "indicator_name", "question_text", "headline", "title",
    "service_name_as_published", "source_product_name", "service_name",
    "subject_as_reported", "question_title", "display_product_name",
    "law_name", "display_name_as_first_observed", "stat_table", "question",
    "article_title", "document_title", "instrument", "dataset_title",
)
LOCATOR_KEYS = (
    "source_locator", "source_row_id", "locator", "anchor",
    "page_anchor", "source_page", "source_member_id",
)
OBSERVED_AT_KEYS = (
    "value_period", "reference_period", "disclosure_month", "year_month",
    "cohort_year_raw", "period_month", "basis_date", "disclosure_as_of",
    "event_date", "reply_date", "designation_date", "posted_date",
)


def rows(path):
    if not path.is_file():
        return
    csv.field_size_limit(30_000_000)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def view_dir(base=None):
    root = Path(base or VIEWS)
    for folder in (root / "01_semantic_views", root):
        if (folder / "sem_product_versions.csv").is_file():
            return folder
    raise RuntimeError("표준화된 금융 자료가 없습니다. data/semantic_model_EN 경로를 확인하세요.")


def public_text(value, limit=1000):
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    text = PII_PATTERN.sub("[비식별]", text)
    return text[:limit]


def first(mapping, *keys):
    return next((str(mapping[k]).strip() for k in keys if mapping.get(k)), "")


def date_value(value):
    """Conservatively use the end of a coarse period; never label this its publication date."""
    match = DATE_PATTERN.search(str(value or ""))
    if not match:
        return ""
    year = int(match[1])
    month = int(match[2] or 12)
    day = int(match[3] or calendar.monthrange(year, month)[1])
    try:
        return datetime.date(year, month, day).isoformat()
    except ValueError:
        return ""


def closure_keys():
    if not ONTOLOGY.is_file():
        raise RuntimeError("검증된 판매중단 표본을 위한 최종 온톨로지가 필요합니다.")
    prefix = "<https://finontoli.org/ontology/id/LifecycleEvent/"
    with ONTOLOGY.open(encoding="utf-8") as stream:
        keys = {
            unquote(line[len(prefix):line.index(">")])
            for line in stream
            if line.startswith(prefix) and "> a " in line
        }
    if len(keys) != 100:
        raise RuntimeError("검증된 온톨로지 생애주기 표본(100행)이 일치하지 않습니다.")
    return keys


def _card_strength(suffix):
    if suffix in CONSTRAINT_VIEWS:
        return "CONSTRAINT"
    if suffix == "bank_reporting_coverage":
        return "COVERAGE"
    if suffix in CASE_VIEWS:
        return "CASE"
    return "DIRECT"


def _build_card_from_row(suffix, spec, row, *, closure_sample, sources, files, by_dataset, scopes):
    keys_expr, rdf_class, scope_level, cols = spec
    view = "sem_" + suffix

    if suffix == "service_lifecycle_events" and row.get("event_id") not in closure_sample:
        return None
    if suffix == "survey_answer_distribution" and (
        int(row.get("answer_record_count") or 0) < 5 or len(row.get("answer_raw", "")) > 60
    ):
        return None
    if suffix == "legal_provisions" and row.get("rule_scope") == "section_heading":
        return None

    parts = [row.get(k, "") for k in keys_expr.split("|")]
    if not all(parts):
        return None

    key = "|".join(parts)
    scope = scopes.get(row.get("scope_id"), {})
    dataset_id = row.get("dataset_id") or scope.get("dataset_id", "")
    registry = sources.get(dataset_id, {})
    source_file = files.get(row.get("source_file_id"), {})
    if not source_file and len(by_dataset.get(dataset_id, [])) == 1:
        source_file = by_dataset[dataset_id][0]
    if not dataset_id or not registry:
        return None

    values = {
        col: public_text(row[col], 900 if col in LONG_TEXT_FIELDS else 400)
        for col in cols.split()
        if row.get(col)
    }
    if suffix == "document_passages" and not any(
        k in values for k in ("source_text", "passage_text", "text", "passage_content")
    ):
        for col, val in row.items():
            if ("text" in col or "excerpt" in col) and val:
                values[col] = public_text(val)

    detail = "; ".join(f"{LABELS.get(col, col)}: {val}" for col, val in values.items())
    if not detail:
        return None

    locator = first(row, *LOCATOR_KEYS) or f"{view}:{key}"
    title = first(row, *TITLE_KEYS) or registry.get("dataset_title", "")
    observed_at = first(row, *OBSERVED_AT_KEYS) or (
        "2025" if scope.get("scope_id") == "KINFA_APP_2025" else ""
    )
    published_at = first(row, "posted_date", "published_at", "promulgation_date", "reply_date")
    # Known-by gates must not backdate a present-day snapshot merely because it describes a past event.
    known_by = date_value(published_at) or date_value(source_file.get("archive_created_at")) or None
    subject = (
        first(
            row,
            "institution_name",
            "provider_name",
            "population",
            "provider_as_reported",
            "display_name_as_first_observed",
        )
        or scope.get("provider_name")
        or registry.get("provider_name", "")
    )
    metric = (
        "기본금리·최고우대금리"
        if suffix == "product_rate_comparison"
        else first(row, "indicator_name", "question_text", "measure_label_raw")
    )
    actual = first(
        row,
        "measured_value",
        "value_raw",
        "answer_record_count",
        "choice_answer_count",
        "base_rate_pct",
    )
    unit = first(row, "unit", "unit_as_published", "unit_note") or (
        "건" if suffix.startswith("survey_") and actual
        else "%" if suffix == "product_rate_comparison"
        else ""
    )
    limit_text = (
        scope.get("excluded_inference")
        or first(
            row,
            "interpretation_limit",
            "interpretation",
            "decision_scope",
            "authority_scope",
            "temporal_scope",
            "limitation",
        )
        or registry.get("observation_grain", "")
    )

    return {
        "id": f"{view}:{key}",
        "view": view,
        "key": key,
        "rdf_class": rdf_class,
        "title": public_text(title, 200),
        "text": public_text(detail, 2300),
        "source_url": registry.get("source_url", ""),
        "snapshot_url": source_file.get("drive_url", row.get("drive_url", "")),
        "locator": locator,
        "snapshot_id": source_file.get("sha256", row.get("sha256", "")),
        "source_file_id": source_file.get("source_file_id", row.get("source_file_id", "")),
        "dataset_id": dataset_id,
        "scope": scope_level,
        "measured_subject": subject,
        "subject_id": first(row, "institution_id", "scope_id"),
        "product_id": row.get("product_id", ""),
        "product_name": row.get("product_name", ""),
        "observed_at": observed_at,
        "published_at": published_at,
        "known_by": known_by,
        "effective_from": first(row, "article_effective_date", "disclosure_start_date", "effective_date"),
        "effective_to": first(row, "disclosure_end_date"),
        "metric": metric,
        "value": actual,
        "unit": unit,
        "denominator": first(row, "sample_n", "nonblank_answer_record_count", "denominator_answer_count"),
        "strength": _card_strength(suffix),
        "limit": limit_text,
        "values": values,
    }


def build_cards(folder):
    closure_sample = closure_keys()
    sources = {r["dataset_id"]: r for r in rows(folder / "sem_dataset_coverage.csv")}
    files = {r["source_file_id"]: r for r in rows(folder / "sem_source_files.csv")}
    by_dataset = {}
    for file_row in files.values():
        by_dataset.setdefault(file_row["dataset_id"], []).append(file_row)
    scopes = {r["scope_id"]: r for r in rows(folder / "sem_survey_scopes.csv")}

    for suffix, spec in SPECS.items():
        for row in rows(folder / f"sem_{suffix}.csv"):
            card = _build_card_from_row(
                suffix,
                spec,
                row,
                closure_sample=closure_sample,
                sources=sources,
                files=files,
                by_dataset=by_dataset,
                scopes=scopes,
            )
            if card is not None:
                yield card


def fingerprint(folder):
    digest = hashlib.sha256(SCHEMA_VERSION.encode())
    digest.update("|".join(sorted(closure_keys())).encode())
    target_views = [*SPECS, "dataset_coverage", "source_files"]
    for path in sorted(folder / f"sem_{name}.csv" for name in target_views):
        if path.is_file():
            digest.update(path.name.encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
