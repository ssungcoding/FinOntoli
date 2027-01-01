"""FinOntoli: a localhost-only Python UI. Usage: python app.py --port 8501."""
from __future__ import annotations

import argparse
import json
import re
import secrets
import threading
import time
from collections import OrderedDict
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent
from finontoli import ui

RESULTS = OrderedDict()
LOCK = threading.Lock()
SUBMIT_SLOT = threading.BoundedSemaphore(1)
TOKEN = secrets.token_urlsafe(32)
TEXT_LIMITS = {"persona": 1200, "need": 1800, "current_service": 500, "change_hypothesis": 1200,
               "target_institution": 150, "target_product": 180}


def remember(result):
    now, key = time.monotonic(), secrets.token_urlsafe(18)
    with LOCK:
        while RESULTS and (len(RESULTS) >= 24 or now - next(iter(RESULTS.values()))[0] > 1800):
            RESULTS.popitem(last=False)
        RESULTS[key] = (now, result)
    return key


def recalled(key):
    with LOCK:
        value = RESULTS.get(key)
        if value and time.monotonic() - value[0] <= 1800:
            return value[1]
        RESULTS.pop(key, None)


def check_form(form):
    mode = form.get("mode", "")
    if mode not in {"new", "redesign"}:
        raise ValueError("기획 유형을 다시 선택해 주세요.")
    req = {"mode": mode}
    for name, limit in TEXT_LIMITS.items():
        value = form.get(name, "").strip()
        if len(value) > limit:
            raise ValueError("입력 내용이 너무 깁니다. 핵심 상황과 니즈만 남겨 주세요.")
        req[name] = value
    try:
        req["as_of"] = date.fromisoformat(form.get("as_of", "")).isoformat()
    except ValueError:
        raise ValueError("기준일은 연월일 형식으로 입력해 주세요.") from None
    if not req["persona"]:
        raise ValueError("가상 고객의 상황을 입력해 주세요.")
    if not req["need"]:
        if mode=="redesign":
            raise ValueError("개선 기획에서는 해결하려는 문제를 입력해 주세요.")
        req["need"]=ui.GENERIC_NEED
    if mode == "redesign" and not (req["current_service"] and req["change_hypothesis"]):
        raise ValueError("개선안에는 현행 서비스와 변경 가설이 모두 필요합니다.")
    if mode == "new":
        req["current_service"] = req["change_hypothesis"] = ""
    return req


def discovery_form(form):
    try:
        asof=date.fromisoformat(form.get("as_of","")).isoformat()
    except ValueError:
        raise ValueError("기준일을 연월일로 입력해 주세요.") from None
    focus=form.get("need","").strip()
    bank=form.get("target_institution","").strip()
    if len(focus)>1200 or len(bank)>150:
        raise ValueError("관심 주제 또는 기관명을 짧게 적어 주세요.")
    return {"mode":"discovery","as_of":asof,"need":focus,"target_institution":bank}


def run_interactive(request):
    # Evaluation runs its prespecified service directly; only interactive requests use the later graph.
    from finontoli.workflow import run_workflow
    return run_workflow(request)


def service_status():
    try:
        from finontoli.service import status
        return status()
    except Exception:
        return {}


def discovery_example():
    """Optional, explicitly named local artifact produced by a completed live workflow."""
    path=ROOT/"data/runtime/discovery_v2_live.json"
    try:
        if not path.is_file() or path.is_symlink() or path.stat().st_size>6000000:return None
        obj=json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(obj,dict):return None
        out=obj.get("result",obj)
        if not isinstance(out,dict) or out.get("mode")!="discovery" or not isinstance(out.get("workflow_trace"),list):return None
        if out.get("decision") not in {"propose","partial","abstain"} or out.get("arm")!="O-R1":return None
        date.fromisoformat(str(out.get("as_of","")))
        verification=out.get("verification") or {}
        is_v2=isinstance(verification,dict) and str(verification.get("version","")).startswith("2")
        if not is_v2:return None
        return out
    except (OSError,ValueError,TypeError):
        return None


class Handler(BaseHTTPRequestHandler):
    server_version = "FinOntoli"
    def log_message(self, *_):
        pass  # Do not log personas, result tokens or evidence.
    def local_host(self):
        return self.headers.get("Host", "") in {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
    def reply(self, payload, status=200, mime="text/html; charset=utf-8", download=False):
        raw = payload if isinstance(payload,bytes) else payload.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", mime)
        if download:self.send_header("Content-Disposition",'attachment; filename="FinOntoli-service-plan.'+("pdf" if mime=="application/pdf" else "md")+'"')
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'self'; img-src 'self' data:; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        try:
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            pass
    def pdf_reply(self,req,data):
        if req.get("mode")!="discovery" or not data.get("planning_document"):
            return self.reply("저장할 기획서가 없습니다.",404)
        try:
            from finontoli.pdf_export import build_pdf
            raw=build_pdf(req,data)
        except Exception:
            return self.reply("PDF를 만들지 못했습니다. 로컬 PDF 의존성과 한국어 폰트를 확인해 주세요.",503)
        return self.reply(raw,mime="application/pdf",download=True)
    def do_GET(self):
        if not self.local_host():
            return self.reply("로컬 주소로 열어 주세요.", 403)
        path = urlsplit(self.path)
        q = parse_qs(path.query)
        if path.path == "/health":
            return self.reply('{"status":"ok"}', mime="application/json")
        if path.path == "/ui.css":
            return self.reply(ui.STYLE, mime="text/css; charset=utf-8")
        if path.path == "/":
            return self.reply(ui.compose(TOKEN, ui.PRESETS.get(q.get("example", [""])[0], {}), service_status=service_status()))
        if path.path == "/discover":
            return self.reply(ui.discover(TOKEN,service_status=service_status(),has_example=bool(discovery_example())))
        example_route=re.fullmatch(r"/discover/example(?:/memo\.(md|pdf))?",path.path)
        if example_route:
            answer=discovery_example()
            if not answer:return self.reply(ui.notice("실행 예시가 없습니다","이 로컬 설치에 완료된 트렌드 기획 예시가 없습니다."),404)
            req={"mode":"discovery","as_of":answer["as_of"]}
            if path.path.endswith("/memo.pdf"):
                return self.pdf_reply(req,answer)
            if path.path.endswith("/memo.md"):
                md=ui.markdown_memo(req,answer)
                return self.reply(md,mime="text/markdown; charset=utf-8",download=True) if md else self.reply("저장할 문서가 없습니다.",404)
            return self.reply(ui.result(req,answer,archived="이전에 실제 생성한 예시 · 재호출 없음",memo_url="/discover/example/memo.md"))
        if path.path == "/method":
            return self.reply(ui.method())
        if path.path.startswith("/result/"):
            tail=path.path[8:]
            is_memo=tail.endswith("/memo.md")
            is_pdf=tail.endswith("/memo.pdf")
            token=tail[:-9] if is_pdf else tail[:-8] if is_memo else tail
            value=recalled(token) if re.fullmatch(r"[A-Za-z0-9_-]+",token) else None
            if value:
                req,data=value
                if is_pdf:
                    return self.pdf_reply(req,data)
                if is_memo:
                    memo=ui.markdown_memo(req,data) if req.get("mode")=="discovery" else ""
                    return self.reply(memo,mime="text/markdown; charset=utf-8",download=True) if memo else self.reply("저장할 기획서가 없습니다.",404)
                return self.reply(ui.result(req,data,memo_url="/result/"+token+"/memo.md"))
            return self.reply(ui.notice("결과 보관 시간이 끝났습니다", "생성한 기획안은 이 로컬 서버의 메모리에 30분 동안만 보관됩니다. 다시 작성해 주세요."), 404)
        return self.reply(ui.notice("페이지를 찾지 못했습니다", "기획 작업실에서 다시 시작해 주세요."), 404)
    def do_POST(self):
        route=urlsplit(self.path).path
        if route not in ("/plan","/discover"):
            return self.reply("Not found", 404)
        if not self.local_host() or self.headers.get("Origin", "http://"+self.headers.get("Host", "")) != "http://"+self.headers.get("Host",""):
            return self.reply("다른 사이트에서 보낸 요청은 실행할 수 없습니다.", 403)
        if self.headers.get_content_type() != "application/x-www-form-urlencoded":
            return self.reply("지원하지 않는 형식입니다.", 415)
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if not 1 <= n <= 100000:
                return self.reply("입력 크기를 확인해 주세요.", 413)
            values = parse_qs(self.rfile.read(n).decode("utf-8"), keep_blank_values=True, max_num_fields=20)
            form = {k: v[0] for k, v in values.items()}
        except (ValueError, UnicodeError):
            return self.reply("입력 형식을 확인해 주세요.", 400)
        if not secrets.compare_digest(form.get("token", "").encode("utf-8"), TOKEN.encode("ascii")):
            return self.reply(ui.notice("다시 열어 주세요", "서버가 재시작되었거나 유효한 작업실 요청이 아닙니다."), 403)
        try:
            if set(form) - {"token","mode","as_of", *TEXT_LIMITS}:
                raise ValueError("지원하지 않는 기획 입력 항목입니다.")
            req = (discovery_form if route=="/discover" else check_form)(form)
        except ValueError as exc:
            return self.reply((ui.discover if route=="/discover" else ui.compose)(TOKEN, form, str(exc)), 422)
        if not SUBMIT_SLOT.acquire(blocking=False):
            return self.reply((ui.discover if route=="/discover" else ui.compose)(TOKEN, form, "이미 기획안을 생성하고 있습니다. 잠시 후 다시 시도해 주세요."), 429)
        try:
            proposal = run_interactive(req)
            if not isinstance(proposal, dict) or proposal.get("decision") not in {"propose","partial","abstain"}:
                raise RuntimeError("unexpected output")
            key = remember((req, proposal))
        except Exception as exc:
            # Provider messages may contain raw request data or keys; never echo them.
            reason = getattr(exc, "code", "")
            reason = reason if isinstance(reason, str) and reason in ui.ERRORS else ""
            msg = ui.ERRORS.get(reason, "기획안을 만들지 못했습니다. 모델 접근 권한·API 연결·로컬 근거 파일을 확인한 뒤 다시 시도해 주세요. 임의의 결과로 대체하지 않았습니다.")
            return self.reply((ui.discover if route=="/discover" else ui.compose)(TOKEN, form, msg), 503)
        finally:
            SUBMIT_SLOT.release()
        self.send_response(303)
        self.send_header("Location", "/result/"+key)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8501)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"FinOntoli: http://127.0.0.1:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
