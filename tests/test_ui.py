"""UI and HTTP contract tests. All examples here are deliberately synthetic."""
import json
import os
import re
import sys
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlencode

import app
from finontoli import ui


class RenderingTests(unittest.TestCase):
    def test_no_html_or_private_source_callbacks(self):
        bad = '<script>alert(1)</script>'
        html = ui.result({"mode":"new","as_of":"2026-01-01"},"O-R1",{
            "decision":"partial","summary":bad,
            "atomic_claims":[{"kind":"fact","text":bad,"evidence_ids":["card"]}],
            "evidence_cards":[{"id":"card","title":bad,"source_url":"https://drive.google.com/file/d/private"}]})
        self.assertNotIn(bad, html)
        self.assertNotIn("drive.google.com",html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn('href="#e-1"',html)
    def test_source_schemes_locations(self):
        self.assertEqual(ui.safe_url("https://www.fss.or.kr/"), "https://www.fss.or.kr/")
        for x in ["javascript:alert(1)","file:///etc/hosts","http://127.0.0.1:8501","http://127.1:9000","https://app.notion.com/p/123","https://user:pass@a.kr","http://localhost/a","https://[::1]/","https://drive.google.com/x","//x.com","https://inv\nid.example/"]:
            self.assertFalse(ui.safe_url(x),x)
    def test_metrics_empty_zero_and_human_labels(self):
        self.assertEqual(ui.metric(None,"rate"),"미측정")
        self.assertEqual(ui.metric(0,"rate"),"0.0%")
        self.assertIn("아직 평가가 실행되지", ui.evaluation(None))
        html=ui.evaluation({"schema_version":1,"arms":{"O-R1":{"n_valid":0,"metrics":{"source_support":0}}}})
        self.assertIn("사람 평가: 미측정",html)
        self.assertIn("0.0%",html)
    def test_saved_pair_compares_frozen_prompt_without_planner(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(app,"ROOT",Path(tmp)):
            folder=Path(tmp)/"outputs/evaluation/heldout"
            folder.mkdir(parents=True)
            case={"id":"N01","split":"heldout","input":{"persona":"가상 고객","need":"<script>질문</script>","as_of":"2026-01-01"}}
            (folder.parent/"cases.json").write_text(json.dumps([case]),encoding="utf-8")
            sample={"case_id":"N01","arm":"B1-R1","answer":{"decision":"partial","summary":"테스트 요약"}}
            (folder/"N01__B1-R1.answer.json").write_text(json.dumps(sample),encoding="utf-8")
            html=app.eval_case_comparison({"case":["N01"]})
            self.assertIn("테스트 요약",html)
            self.assertIn("이 조건의 완료된 결과가 없습니다.",html)
            self.assertIn("&lt;script&gt;질문&lt;/script&gt;",html)
            self.assertNotIn("테스트 요약",app.eval_case_comparison({"case":["../../tmp/N01"]}))

    def test_locked_metrics_and_posthoc_unit_sensitivity_not_substituted(self):
        base={"schema_version":1,"arms":{"O-R1":{"n_valid":1,"metrics":{"source_support":0.25}}},"primary_contrast":{"n_paired":1,"estimate":0.1,"ci95":[0,0.2]}}
        audited={**base,"is_prespecified_primary":False,"changed_reference_bindings":1,"affected_case_arm_outputs":1,"arms":{"O-R1":{"n_valid":1,"metrics":{"source_support":0.75}}}}
        both=ui.evaluation(base,original=base,alternate=audited)
        self.assertIn("사전 고정 원평가",both)
        self.assertIn("사후 단위 처리",both)
        self.assertIn("25.0%",both)
        self.assertIn("75.0%",both)
        self.assertIn("독립 실험이나 추가 모델 호출이 아닙니다",both)
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{"FINONTOLI_EVAL_SUMMARY":str(Path(tmp)/"summary.json")}):
            path=Path(tmp)/"summary_unit_audit.json";path.write_text(json.dumps(base))
            self.assertIs(app.read_scores(True),False)
            path.write_text(json.dumps(audited));self.assertEqual(app.read_scores(True)["changed_reference_bindings"],1)

    def test_scope_validation(self):
        base=dict(ui.PRESETS["redesign"],as_of="2026-01-01")
        with self.assertRaises(ValueError):app.check_form(dict(base,current_service=""))
        with self.assertRaises(ValueError):app.check_form(dict(base,as_of="yesterday"))
        with self.assertRaises(ValueError):app.check_form(dict(base,persona="A"*1201))
        self.assertEqual(app.check_form(dict(base,mode="new"))["current_service"],"")
    def test_absent_score_file_and_bad_schema(self):
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/"benchmark.json"
            with patch.dict(os.environ,{"FINONTOLI_EVAL_SUMMARY":str(path)}):
                self.assertIsNone(app.read_scores())
                path.write_text("{}",encoding="utf-8")
                self.assertIs(app.read_scores(),False)
                path.write_text(json.dumps({"schema_version":1,"arms":{}}),encoding="utf-8")
                self.assertEqual(app.read_scores()["schema_version"],1)


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=app.ThreadingHTTPServer(("127.0.0.1",0),app.Handler)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.thread.start()
        cls.port=cls.server.server_port
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.thread.join(2)
    def hit(self,method,path,form=None,headers=None):
        conn=HTTPConnection("127.0.0.1",self.port,timeout=5)
        fields={"Content-Type":"application/x-www-form-urlencoded",**(headers or {})}
        conn.request(method,path,body=urlencode(form) if form else None,headers=fields)
        response=conn.getresponse(); text=response.read().decode()
        result=response.status,dict(response.getheaders()),text
        conn.close();return result
    def test_health_and_pages(self):
        self.assertEqual(self.hit("GET","/")[1]["Referrer-Policy"],"same-origin")
        self.assertEqual(self.hit("GET","/health")[2],'{"status":"ok"}')
        for path in ["/","/?example=redesign","/evaluation","/method","/ui.css"]:
            with self.subTest(path=path):
                self.assertEqual(self.hit("GET",path)[0],200)
        self.assertIn("모바일 적금의 금리 조건 안내 화면",self.hit("GET","/?example=redesign")[2])
    def test_csrf_and_host(self):
        self.assertEqual(self.hit("GET","/",headers={"Host":"foreign.test"})[0],403)
        self.assertEqual(self.hit("POST","/plan",{"token":"한글"})[0],403)
        self.assertEqual(self.hit("POST","/plan",{"token":app.TOKEN},{"Origin":"null"})[0],403)
        self.assertEqual(self.hit("POST","/plan",{"token":app.TOKEN},{"Origin":"https://foreign.test"})[0],403)
    def test_planning_routes_expose_one_strategy(self):
        for page, endpoint in (("/", "/plan"), ("/discover", "/discover")):
            status, _, html = self.hit("GET", page)
            self.assertEqual(status, 200)
            for selector in ("arm", "working_graph"):
                self.assertNotIn(f'name="{selector}"', html)
                form = dict(ui.PRESETS["new"], token=app.TOKEN, as_of="2026-12-31")
                form[selector] = "dynamic" if selector == "working_graph" else "B1-R1"
                with patch.object(app, "run_interactive", side_effect=AssertionError("must not generate")):
                    self.assertEqual(self.hit("POST", endpoint, form)[0], 422)

    def test_submission_and_refresh(self):
        form=dict(ui.PRESETS["new"],as_of="2026-12-31",token=app.TOKEN)
        runs=[]
        def stub(req):
            runs.append(req["mode"])
            return {"decision":"abstain","summary":"테스트 합성 결과","abstention_reason":"테스트 근거 없음"}
        with patch.object(app,"run_interactive",stub):
            status,headers,_=self.hit("POST","/plan",form)
            self.assertEqual(status,303); path=headers["Location"]
            for _ in range(2):
                reply=self.hit("GET",path)
                self.assertEqual(reply[0],200); self.assertIn("테스트 합성 결과",reply[2])
            self.assertEqual(runs,["new"])
    def test_persona_only_new_design_generates_hypotheses(self):
        from finontoli.service import normalize
        form={"mode":"new","persona":"가상 고객","token":app.TOKEN,"as_of":"2026-12-31"}
        seen=[]
        def capture(req):
            seen.append(normalize(req))  # Actual backend contract check, no external call.
            return {"decision":"partial","summary":"테스트 가설"}
        with patch.object(app,"run_interactive",capture):
            status,headers,_=self.hit("POST","/plan",form)
            self.assertEqual(status,303)
            self.assertEqual(seen[0]["need"],ui.GENERIC_NEED)
            self.assertIn("니즈 미지정 · 가설 탐색",self.hit("GET",headers["Location"])[2])
        self.assertNotIn('name="need" rows="3" maxlength="1800" required',self.hit("GET","/")[2])

    def test_discovery_without_persona_single_memo_and_verified_trace(self):
        status,_,page=self.hit("GET","/discover")
        self.assertEqual(status,200);self.assertNotIn('name="persona"',page)
        fields={"as_of":"2026-12-31","token":app.TOKEN}
        def workflow(req):
            self.assertEqual(req,{"mode":"discovery","need":"","target_institution":"","as_of":"2026-12-31"})
            return {"decision":"propose","summary":"합성 검증","planning_document":{"service_name":"하나의 가상 기획서","recommended_bank":None,"bank_rationale":"기관별 근거 부족 · 업권 범위","risks":["<script>"],"evidence_ids":["fake"]},"workflow_trace":[{"node":"verify","status":"passed","detail":"범위와 시점 점검"}],"verification":{"status":"passed","checked_claim_count":1,"removed_claims":[]},"evidence_cards":[{"id":"fake","title":"합성 카드"}]}
        with patch.object(app,"run_interactive",workflow):
            status,h,_=self.hit("POST","/discover",fields)
            self.assertEqual(status,303);_,_,doc=self.hit("GET",h["Location"])
        self.assertIn("하나의 가상 기획서",doc);self.assertIn("기관별 근거 부족",doc)
        self.assertIn("에이전트 검증 기록",doc);self.assertIn("범위와 시점 점검",doc)
        self.assertNotIn("OPTION 01",doc);self.assertIn("&lt;script&gt;",doc)
        status,hdrs,md=self.hit("GET",h["Location"]+"/memo.md")
        self.assertEqual(status,200);self.assertIn("attachment",hdrs["Content-Disposition"])
        self.assertIn("## 검증 결과",md);self.assertIn("기획 상태: 제안",md)
        self.assertNotIn("<script>",md)
        self.assertEqual(self.hit("POST","/discover",dict(fields,need="a"*1201))[0],422)
        self.assertEqual(self.hit("POST","/discover",fields,{"Origin":"https://foreign.test"})[0],403)

    def test_failure_no_provider_detail_exposed(self):
        form=dict(ui.PRESETS["new"],as_of="2026-12-31",token=app.TOKEN)
        def fail(*_,**__):raise RuntimeError("sensitive-provider-text")
        with patch.object(app,"run_interactive",fail):
            status,_,doc=self.hit("POST","/plan",form)
            self.assertEqual(status,503)
            self.assertNotIn("sensitive-provider-text",doc)
            self.assertIn("기획안을 만들지 못했습니다",doc)


if __name__=="__main__":
    unittest.main()
