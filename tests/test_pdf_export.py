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
            "verification":{"checked_claim_count":1,"status":"partial"}}

def test_pdf_preserves_claim_and_protects_private_text():
    raw=build_pdf({"mode":"discovery","as_of":"2026-12-31"},sample())
    pdf=PdfReader(BytesIO(raw))
    text="\n".join(p.extract_text() for p in pdf.pages)
    assert len(pdf.pages)>=3
    assert "합성 기획서" in text and "조건부 제안" in text and "측정값 = 10 건" in text
    assert not any(s in text for s in ("drive.google.com/private","/Users/private/test","sk-synthetic123456789"))
    urls=[a.get_object()["/A"]["/URI"] for p in pdf.pages for a in p.get("/Annots",[]) if a.get_object().get("/A") and a.get_object()["/A"].get("/URI")]
    assert urls==["https://www.fsc.go.kr/"]

def test_pdf_actual_http_export_without_provider():
    with TemporaryDirectory() as t, patch.object(app,"ROOT",Path(t)):
        p=Path(t)/"data/runtime/discovery_live.json"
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
            key=app.remember(({"mode":"discovery","as_of":"2026-12-31"},"O-R1",sample()))
            assert hit("/result/"+key+"/memo.pdf")[0]==200
            assert hit("/result/not-a-real-token/memo.pdf")[0]==404
        finally:
            server.shutdown();server.server_close();worker.join(2)
