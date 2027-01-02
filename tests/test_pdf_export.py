"""PDF export uses the completed result only; fixtures here are synthetic."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import threading
from http.client import HTTPConnection

from pypdf import PdfReader

import app
from finontoli.pdf_export import build_pdf
from finontoli.ui import discovery_document, markdown_memo
from finontoli.workflow import make_document

def sample():
    id="fixture-CARD"
    return {"mode":"discovery","as_of":"2026-12-31","arm":"O-R1","decision":"partial",
            "planning_document":{"service_name":"합성 기획서","recommended_bank":"업권 공통","bank_supported":False,
                                 "target_customer":"가상 고객","proposed_functionality":"가상 기능",
                                 "problem":"장부 참조 예시 https://drive.google.com/private /Users/private/test sk-synthetic123456789",
                                 "experiment":{"kpi":"가상 지표","success_criterion":"실험 기준"}},
            "evidence_cards":[{"id":id,"title":"합성 근거","source_url":"https://www.fsc.go.kr/","observed_at":"2026","scope":"가상 관측","limit":"가상 범위"}],
            "atomic_claims":[{"id":"T1","kind":"fact","metric":"측정값","value":"10","unit":"건","evidence_ids":[id]}],
            "workflow_trace":[{"node":"verify_evidence","status":"partial"}],
            "verification":{"version":"2.1","checked_claim_count":1,"status":"partial"}}

def test_pdf_preserves_claim_and_protects_private_text():
    raw=build_pdf({"mode":"discovery","as_of":"2026-12-31"},sample())
    pdf=PdfReader(BytesIO(raw))
    text="\n".join(p.extract_text() for p in pdf.pages)
    assert len(pdf.pages)>=3
    assert "합성 기획서" in text and "조건부 제안" in text and "측정값 = 10 건" in text
    assert not any(s in text for s in ("drive.google.com/private","/Users/private/test","sk-synthetic123456789"))
    urls=[a.get_object()["/A"]["/URI"] for p in pdf.pages for a in p.get("/Annots",[]) if a.get_object().get("/A") and a.get_object()["/A"].get("/URI")]
    assert urls==["https://www.fsc.go.kr/"]

def test_discovery_exports_retained_changes_without_a_description():
    req={"mode":"discovery","as_of":"2026-12-31"}
    result={"alternatives":[
                {"id":"A","title":"가입조건 안내","description":"","tradeoff":"",
                 "preserve":["공시 용어 유지"],"change":["조건별 화면 추가"]},
                {"id":"B","title":"원문 링크","description":"참고 문서 연결","change":["표시 순서 개선"]}],
            "selected":"A","evidence_cards":[],"atomic_claims":[],"decision":"partial",
            "summary":"조건부 비교","experiment":{},"as_of":req["as_of"]}
    op={"hypothetical_persona":"신규 고객","topic":"가입 조건","trend_limit":"합성 자료",
        "method":"합성","source_count":0,"considered_topics":[]}
    verification={"bank":{"bank":"업권 공통","supported":False,"ids":[],"rationale":"합성 자료"}}
    result["planning_document"]=make_document(result,op,verification)
    pdf=PdfReader(BytesIO(build_pdf(req,result)))
    for rendered in (discovery_document(result,{}),markdown_memo(req,result),
                     "\n".join(p.extract_text() for p in pdf.pages)):
        assert "공시 용어 유지" in rendered
        assert "조건별 화면 추가" in rendered
        assert "표시 순서 개선" in rendered

def test_pdf_actual_http_export_without_provider():
    with TemporaryDirectory() as t, patch.object(app,"ROOT",Path(t)):
        p=Path(t)/"data/runtime/discovery_v2_live.json"
        p.parent.mkdir(parents=True)
        p.write_text(json.dumps(sample(),ensure_ascii=False),encoding="utf-8")
        server=app.ThreadingHTTPServer(("127.0.0.1",0),app.Handler)
        worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
        try:
            def hit(url):
                c=HTTPConnection("127.0.0.1",server.server_port,timeout=5)
                c.request("GET",url)
                r=c.getresponse(); result=r.status,dict(r.getheaders()),r.read();c.close()
                return result
            assert b"/discover/example/memo.pdf" in hit("/discover/example")[2]
            status,headers,raw=hit("/discover/example/memo.pdf")
            assert status==200 and raw.startswith(b"%PDF")
            assert headers["Content-Type"]=="application/pdf"
            assert headers["Content-Disposition"].endswith('FinOntoli-service-plan.pdf"')
            key=app.remember(({"mode":"discovery","as_of":"2026-12-31"},sample()))
            assert hit("/result/"+key+"/memo.pdf")[0]==200
            assert hit("/result/not-a-real-token/memo.pdf")[0]==404
        finally:
            server.shutdown();server.server_close();worker.join(2)


def test_new_and_redesign_modes_export_markdown_and_pdf():
    req = {
        "mode": "redesign",
        "as_of": "2026-12-31",
        "persona": "모바일 적금 검토 고객",
        "need": "우대금리 조건 이해 개선",
        "current_service": "기존 적금 안내 화면",
        "change_hypothesis": "조건 충족 전후 금리를 나란히 제시",
        "target_institution": "가상은행",
    }
    plan_result = {
        "mode": "redesign",
        "as_of": "2026-12-31",
        "decision": "partial",
        "summary": "우대 조건 비교 화면 개선안",
        "selected": "A",
        "selection_reason": "검증 가능한 비교안 우선 검토",
        "alternatives": [
            {
                "id": "A",
                "title": "금리 조건 시뮬레이터",
                "description": "조건별 예상 이율을 구분 표시",
                "tradeoff": "입력 단계 1회 추가",
                "preserve": ["공시 기본금리 표기 유지"],
                "change": ["우대 조건 체크박스 추가"],
            }
        ],
        "atomic_claims": [
            {"id": "C1", "kind": "fact", "text": "기본금리 3.5%", "metric": "기본금리(%)", "value": "3.5", "unit": "%", "evidence_ids": ["card-1"]}
        ],
        "evidence_cards": [
            {"id": "card-1", "title": "가상 적금", "source_url": "https://www.fsc.go.kr/", "observed_at": "2026-12", "scope": "금리 옵션", "limit": "공시 스냅샷"}
        ],
        "experiment": {"hypothesis": "이해도 개선", "method": "모의 실험", "kpi": "정답률", "success_criterion": "기준 충족"},
        "limitations": ["실측 고객 만족도 미확인"],
        "verification": {"version": "2.1", "status": "partial", "checked_claim_count": 1, "final_reverified": True, "claim_ledger": [{"status": "supported"}]},
    }
    md = markdown_memo(req, plan_result)
    assert "금리 조건 시뮬레이터" in md and "기존 적금 안내 화면" in md and "우대 조건 체크박스 추가" in md
    raw = build_pdf(req, plan_result)
    pdf = PdfReader(BytesIO(raw))
    text = "\n".join(p.extract_text() for p in pdf.pages)
    assert "금리 조건 시뮬레이터" in text and "기존 적금 안내 화면" in text and "3.5 %" in text


def test_pdf_and_markdown_clean_raw_floats_and_scraped_metadata():
    req = {"mode": "discovery", "as_of": "2026-12-31"}
    res = sample()
    res["atomic_claims"].append({
        "id": "T2",
        "kind": "fact",
        "text": "서민금융진흥원 · 문항 (2025): 선택률(%) = 28.00528402",
        "metric": "source_text",
        "value": "**표 H-SF013 | 원문 표** 등록일 Thu Dec 17 00:00:00 KST 2026 · 조회수 8756 핵심 공지 본문 첨부파일",
        "unit": "percent",
        "evidence_ids": ["fixture-CARD"],
    })
    res["atomic_claims"].append({
        "id": "T3",
        "kind": "fact",
        "text": "선택률 28.00528402",
        "metric": "선택률(%)",
        "value": "28.00528402",
        "unit": "percent",
        "evidence_ids": ["fixture-CARD"],
    })
    md = markdown_memo(req, res)
    assert "28.01" in md and "28.00528402" not in md
    pdf = PdfReader(BytesIO(build_pdf(req, res)))
    txt = "\n".join(p.extract_text() for p in pdf.pages)
    assert "28.01 %" in txt and "28.00528402" not in txt
    assert "원문 내용 = 핵심 공지 본문" in txt
    assert "H-SF013" not in txt and "Thu Dec 17" not in txt


def test_corporate_proposal_renders_expected_impact_and_step_flow():
    req = {"mode": "new", "as_of": "2026-12-31", "persona": "사회초년생", "need": "적금 우대조건 비교"}
    plan_result = {
        "mode": "new",
        "as_of": "2026-12-31",
        "decision": "propose",
        "summary": "추진 배경: 우대조건 파악이 어려움\n제안 핵심: 사전 진단 후 조건별 예상 금리 비교 제공",
        "expected_impact": [
            "고객 경험: 가입 전 충족 가능 조건을 즉시 파악해 탐색 피로 완화 기대",
            "운영 효율: 우대금리 오인에 따른 단순 문의 감소 기대",
        ],
        "selected": "A",
        "selection_reason": "선정 사유: 초기 구현 부담이 낮고 고객 이해도 개선 효과가 명확함",
        "alternatives": [
            {
                "id": "A",
                "title": "우대조건 사전 진단기",
                "description": "1단계(진입): 적금 탐색 화면에서 진단 시작\n2단계(비교): 충족 가능 조건과 예상 금리 대조\n3단계(가입): 기본·최고금리 요약 확인 후 가입 이동",
                "tradeoff": "한계: 입력 1단계 추가 / 보완: 기본값 자동 채움",
                "preserve": ["공시 준수: 기본·최고금리 원문 표기 유지"],
                "change": ["조건 태깅: 즉시 충족·사전 준비·추가 확인 3단 구분"],
            },
            {
                "id": "B",
                "title": "조건별 요약 카드",
                "description": "1단계(열람): 상품 상세 상단 요약 확인\n2단계(비교): 핵심 조건 3줄 확인",
                "tradeoff": "한계: 개인별 충족 판별 불가 / 보완: 체크리스트 링크",
                "preserve": ["공시 준수: 원문 약관 링크 유지"],
                "change": ["상단 요약: 우대항목 3줄 배지 표시"],
            },
        ],
        "atomic_claims": [
            {"id": "C1", "kind": "fact", "text": "기본금리 3.5%", "metric": "기본금리(%)", "value": "3.5", "unit": "%", "evidence_ids": ["card-1"]}
        ],
        "evidence_cards": [
            {"id": "card-1", "measured_subject": "가상은행", "title": "가상 적금", "source_url": "https://www.fsc.go.kr/", "observed_at": "202612", "scope": "금리 옵션", "limit": "공시 스냅샷"}
        ],
        "experiment": {"hypothesis": "이해도 향상", "method": "모의 화면 A/B 테스트", "kpi": "조건 정답률", "success_criterion": "제안 기준: 정답률 80% 이상"},
        "limitations": ["공시 연동: 최신 약관 및 금리 API 확인"],
        "verification": {"version": "2.1", "status": "passed", "checked_claim_count": 1, "final_reverified": True, "claim_ledger": [{"status": "supported"}]},
    }
    md = markdown_memo(req, plan_result)
    assert "## 3. 기대 효과 (Expected Impact)" in md
    assert "**고객 경험**" in md
    pdf = PdfReader(BytesIO(build_pdf(req, plan_result)))
    txt = "\n".join(p.extract_text() for p in pdf.pages)
    assert len(pdf.pages) == 3
    assert "기대 효과 (Expected Impact)" in txt
    assert "[고객 경험]" in txt and "[추진 배경]" in txt
    assert "1단계(진입)" in txt and "3단계(가입)" in txt and "2026.12" in txt
