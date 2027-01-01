"""Presentation tests use synthetic verification records only, with no API calls."""
from pathlib import Path
from unittest.mock import patch
import json
from io import BytesIO
from pypdf import PdfReader
import app
from finontoli import ui
from finontoli.pdf_export import build_pdf


def envelope():
    proof="SYNTHETIC-CARD"
    return {"mode":"discovery","as_of":"2026-12-31","arm":"O-R1","decision":"partial",
        "planning_document":{"service_name":"합성 기획서","bank_supported":False},
        "atomic_claims":[],
        "evidence_cards":[{"id":proof,"title":"가상 자료","source_url":"https://www.fsc.go.kr/"}],
        "workflow_trace":[{"node":"decompose_claims","status":"ok","detail":"주장 분해 완료","raw_prompt":"SHOULD NEVER APPEAR"},
                          {"node":"semantic_adjudicate","status":"partial","detail":"검증 결과"},
                          {"node":"finalize","status":"ok","detail":"최종 확인"}],
        "verification":{"version":"2.0","status":"partial","checked_claim_count":3,
            "removed_claims":["claim-2"],"iterations":1,"retrieval_count":2,"verifier_calls":3,"final_reverified":True,
            "issues":[{"claim_id":"claim-2","reason":"대상 불일치","reason_codes":["wrong_subject"],"debug":"SHOULD NEVER APPEAR"}],
            "claim_ledger":[{"claim_id":"claim-1","statement":"합성 <script>","status":"supported","kind":"fact","scope":"가상 범위","period":"2026","retained":True,"field":"metric","value":10,"unit":"건","reason_codes":["verified_exact"],"evidence_ids":[proof],"original":{"secret":"SHOULD NEVER APPEAR"}},
                            {"claim_id":"claim-2","statement":"부적절한 대상","status":"contradicted","kind":"fact","retained":False,"reason_codes":["wrong_scope"],"evidence_ids":["fake"]},
                            {"claim_id":"claim-3","statement":"검증할 가설","status":"hypothesis","kind":"hypothesis"}],
            "retrieval_events":[{"claim_id":"claim-2","candidates":4,"source_ids":[proof]}],
            "history":[{"iteration":0,"claims":[{"claim_id":"claim-1","status":"insufficient"}]},{"iteration":1,"claims":[{"claim_id":"claim-1","status":"supported"}]}],
            "semantic_review":"completed",
            "review_limits":{"max_iterations":1,"max_focused_queries":4,"max_verifier_calls":3}}
    }


def test_v2_visible_only_real_claim_verdicts_and_safe_links():
    out=ui.result({"mode":"discovery","as_of":"2026-12-31"},envelope())
    for expected in ("검증기 v2.0","근거 지지","근거와 상충","검증할 가설","범위·시점 오류","관측 범위 불일치","최종안에서 제외","최종 재검증 완료","href=\"#e-1\"","원문 필드","재검색 · 수정 · 재검증 기록","추가 검색 수 2회","판정 변경 (1건)","최종안 유지","독립 의미 검증 완료","실행 상한"):
        assert expected in out
    assert "SHOULD NEVER APPEAR" not in out and "<script>" not in out
    assert "&lt;script&gt;" in out
    assert "문제 주장 대상 재검색" not in out  # No fabricated node if it didn't execute.
    assert "조회된 근거 ID" in out


def test_unversioned_record_has_no_fake_verification_ledger():
    d=envelope();d["verification"]={"status":"partial","checked_claim_count":1}
    out=ui.result({"mode":"discovery","as_of":"2026-12-31"},d)
    assert "검증 상세 기록 없음" in out
    assert 'id="claim-audit"' not in out
    assert "최종 재검증 완료" not in out


def test_saved_example_must_use_current_static_verifier(tmp_path):
    folder=tmp_path/"data/runtime"
    folder.mkdir(parents=True)
    valid=envelope()
    valid["arm"]="O-R1"
    previous={**valid,"verification":{"status":"passed"}}
    (folder/"discovery_live.json").write_text(json.dumps(previous))
    with patch.object(app,"ROOT",tmp_path):
        assert app.discovery_example() is None
        path=folder/"discovery_v2_live.json"
        path.write_text(json.dumps(valid))
        assert app.discovery_example()["verification"]["version"]=="2.0"
        path.write_text(json.dumps({**valid,"arm":"B1-R1"}))
        assert app.discovery_example() is None
        path.write_text(json.dumps(previous))
        assert app.discovery_example() is None

def test_v2_exports_expose_actual_version_and_summary_not_raw_trace():
    d=envelope();r={"mode":"discovery","as_of":"2026-12-31"}
    md=ui.markdown_memo(r,d)
    assert "검증기 버전: 2.0" in md and "최종 재검증: 완료" in md
    raw=build_pdf(r,d)
    pdf=PdfReader(BytesIO(raw))
    txt="\n".join(p.extract_text() for p in pdf.pages)
    assert "검증기 v2.0" in txt and "근거 지지 1건" in txt
    assert "SHOULD NEVER APPEAR" not in txt
