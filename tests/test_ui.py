"""UI and HTTP contract tests. All examples here are deliberately synthetic."""
import threading
import unittest
from http.client import HTTPConnection
from unittest.mock import patch
from urllib.parse import urlencode

import app
from finontoli import ui


class RenderingTests(unittest.TestCase):
    def test_no_html_or_private_source_callbacks(self):
        bad = '<script>alert(1)</script>'
        html = ui.result({"mode":"new","as_of":"2026-01-01"},{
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


    def test_scope_validation(self):
        base=dict(ui.PRESETS["redesign"],as_of="2026-01-01")
        with self.assertRaises(ValueError):app.check_form(dict(base,current_service=""))
        with self.assertRaises(ValueError):app.check_form(dict(base,as_of="yesterday"))
        with self.assertRaises(ValueError):app.check_form(dict(base,persona="A"*1201))
        self.assertEqual(app.check_form(dict(base,mode="new"))["current_service"],"")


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
        for path in ["/","/?example=redesign","/method","/ui.css"]:
            with self.subTest(path=path):
                self.assertEqual(self.hit("GET",path)[0],200)
        self.assertIn("모바일 적금의 금리 조건 안내 화면",self.hit("GET","/?example=redesign")[2])
    def test_csrf_and_host(self):
        self.assertEqual(self.hit("GET","/",headers={"Host":"foreign.test"})[0],403)
        self.assertEqual(self.hit("POST","/plan",{"token":"한글"})[0],403)
        self.assertEqual(self.hit("POST","/plan",{"token":app.TOKEN},{"Origin":"null"})[0],403)
        self.assertEqual(self.hit("POST","/plan",{"token":app.TOKEN},{"Origin":"https://foreign.test"})[0],403)
    def test_historical_routes_not_exposed(self):
        for path in ("/evaluation", "/evaluation/report", "/discover/example/v1"):
            self.assertEqual(self.hit("GET", path)[0], 404)
        for path in ("/", "/discover"):
            self.assertNotIn('href="/evaluation"', self.hit("GET", path)[2])
            self.assertNotIn('href="/discover/example/v1"', self.hit("GET", path)[2])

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
