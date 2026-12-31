"""Independent HTTP/UI regression tests; synthetic inputs only, no external APIs."""
import http.client
import subprocess
import threading
from http.server import ThreadingHTTPServer
from urllib.parse import urlencode

import pytest

import app
from finontoli import ui


@pytest.fixture()
def server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        yield srv.server_port
    finally:
        srv.shutdown()
        srv.server_close()
        t.join(timeout=2)


def request(port, method, route, body=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        c.request(method, route, body=body, headers=headers or {})
        r = c.getresponse()
        return r.status, dict(r.getheaders()), r.read().decode("utf-8")
    finally:
        c.close()


def post(port, *, fields=None, origin=None, route="/plan"):
    body = urlencode(fields or {})
    return request(port, "POST", route, body, {
        "Content-Type": "application/x-www-form-urlencoded",
        "Origin": origin or f"http://127.0.0.1:{port}",
    })


def valid():
    return {
        "token": app.TOKEN, "mode": "new", "arm": "O-R1",
        "persona": "가상의 예금 고객", "need": "가상의 요구사항",
        "as_of": "2026-12-31",
    }


def synthetic_provider(monkeypatch, func):
    monkeypatch.setattr(app, "run_interactive", func)


def test_health_headers_and_host(server):
    status, headers, body = request(server, "GET", "/health")
    assert status == 200 and '"status":"ok"' in body
    assert headers["Cache-Control"] == "no-store"
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    assert "Access-Control-Allow-Origin" not in headers
    assert request(server, "GET", "/health", headers={"Host": "malicious.example"})[0] == 403


@pytest.mark.parametrize("route", ["/.env", "/.git/config", "/data/secret.csv", "/outputs/secret.log", "/../.env"])
def test_no_file_serving(server, route):
    assert request(server, "GET", route)[0] == 404


def test_rejects_cross_origin_csrf_and_invalid_input(server, monkeypatch):
    def never(*a, **kw):
        pytest.fail("Provider must not be called for invalid requests")
    synthetic_provider(monkeypatch, never)
    assert post(server, fields=valid(), origin="https://malicious.example")[0] == 403
    wrong = valid() | {"token": "가짜"}
    assert post(server, fields=wrong)[0] == 403
    invalid = valid() | {"persona": ""}
    assert post(server, fields=invalid)[0] == 422
    invalid = valid() | {"mode": "redesign"}
    assert post(server, fields=invalid)[0] == 422
    assert request(server, "POST", "/plan", "{}", {"Content-Type": "application/json"})[0] == 415


def test_form_and_result_html_escape(server, monkeypatch):
    marker = '<script>alert("synthetic")</script>'
    source = "https://www.fsc.go.kr/"
    def fake_plan(req, arm):
        return {"decision":"propose", "summary": marker,
                "atomic_claims":[{"kind":"fact","text": marker,"evidence_ids":["fake"]}],
                "evidence_cards":[{"id":"fake","title":marker,"text":marker,"source_url":source}],
                "telemetry":{"model_id":"synthetic"}}
    synthetic_provider(monkeypatch, fake_plan)
    status, headers, _ = post(server, fields=valid() | {"persona": marker})
    assert status == 303 and headers["Location"].startswith("/result/")
    status, _, body = request(server, "GET", headers["Location"])
    assert status == 200 and "<script>" not in body
    assert "&lt;script&gt;" in body and source in body
    assert 'rel="noopener noreferrer"' in body


@pytest.mark.parametrize("url", ["javascript:alert(1)", "file:///private/secret",
                               "https://user:pass@www.fsc.go.kr", "data:text/html,<script>x</script>",
                               "https://drive.google.com/private", "http://localhost:8501/secret",
                               "https://app.notion.com/private"])
def test_source_url_forbids_unsafe_destinations(url):
    assert not ui.safe_url(url)


def test_public_source_url():
    assert ui.safe_url("https://www.fsc.go.kr/no010101/1234") == "https://www.fsc.go.kr/no010101/1234"


def test_provider_error_does_not_leak(server, monkeypatch):
    def failing(*a, **k):
        raise RuntimeError("SYNTHETIC_PROVIDER_SECRET")
    synthetic_provider(monkeypatch, failing)
    status, _, body = post(server, fields=valid())
    assert status == 503 and "SYNTHETIC_PROVIDER_SECRET" not in body


def test_private_artifacts_ignored_by_git():
    for name in [".env", "data/secret.csv", ".venv/bin/python",
                 "outputs/evaluation/results/summary.json", "outputs/report/FinOntoli_최종결과보고서.pdf"]:
        assert subprocess.run(["git", "check-ignore", "-q", name]).returncode == 0
    tracked = subprocess.check_output(["git", "ls-files"], text=True).splitlines()
    assert not [p for p in tracked if p == ".env" or p.startswith(("data/", "outputs/", ".venv/"))]


def test_persona_only_new_plan_and_discovery_boundary(server, monkeypatch):
    requests = []
    def fake(req, arm):
        requests.append((req, arm))
        return {"decision": "abstain", "summary": "synthetic"}
    synthetic_provider(monkeypatch, fake)
    assert post(server, fields=valid() | {"need": ""})[0] == 303
    assert requests[-1][0]["need"] and requests[-1][0]["mode"] == "new"
    st, _, body = request(server, "GET", "/discover")
    assert st == 200 and 'action="/discover"' in body
    fields = {"as_of":"2026-12-31","token":app.TOKEN,"need":"가상 주제","target_institution":""}
    assert post(server, fields=fields, origin="https://malicious.example", route="/discover")[0] == 403
    assert post(server, fields=fields | {"token":"wrong"}, route="/discover")[0] == 403
    assert post(server, fields=fields | {"as_of":"wrong"}, route="/discover")[0] == 422
    assert post(server, fields=fields, route="/discover")[0] == 303
    req, arm = requests[-1]
    assert req["mode"] == "discovery" and req["need"] == "가상 주제" and arm == "O-R1"
    assert len(requests) == 2
