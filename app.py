"""FinOntoli: a localhost-only Python UI. Usage: python app.py --port 8501."""
from __future__ import annotations

import argparse
from collections import OrderedDict
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import secrets
import threading
import time
from urllib.parse import parse_qs, urlsplit

from finontoli import ui

ROOT = Path(__file__).resolve().parent
RESULTS = OrderedDict()
LOCK = threading.Lock()
SUBMIT_SLOT = threading.BoundedSemaphore(1)
TOKEN = secrets.token_urlsafe(32)
RESULT_TTL_SECONDS = 1800
MAX_STORED_RESULTS = 24
TEXT_LIMITS = {
    "persona": 1200,
    "need": 1800,
    "current_service": 500,
    "change_hypothesis": 1200,
    "target_institution": 150,
    "target_product": 180,
}
ALLOWED_FORM_FIELDS = frozenset({"token", "mode", "as_of", *TEXT_LIMITS})
EXAMPLE_ROUTE_RE = re.compile(r"/discover/example(?:/memo\.(md|pdf))?")
TOKEN_RE = re.compile(r"[A-Za-z0-9_-]+")


def remember(result):
    now = time.monotonic()
    key = secrets.token_urlsafe(18)
    with LOCK:
        while RESULTS and (
            len(RESULTS) >= MAX_STORED_RESULTS
            or now - next(iter(RESULTS.values()))[0] > RESULT_TTL_SECONDS
        ):
            RESULTS.popitem(last=False)
        RESULTS[key] = (now, result)
    return key


def recalled(key):
    with LOCK:
        value = RESULTS.get(key)
        if value and time.monotonic() - value[0] <= RESULT_TTL_SECONDS:
            return value[1]
        RESULTS.pop(key, None)
    return None


def _parse_as_of(form, error_msg):
    try:
        return date.fromisoformat(form.get("as_of", "")).isoformat()
    except ValueError:
        raise ValueError(error_msg) from None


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

    req["as_of"] = _parse_as_of(form, "기준일은 연월일 형식으로 입력해 주세요.")
    if not req["persona"]:
        raise ValueError("가상 고객의 상황을 입력해 주세요.")
    if not req["need"]:
        if mode == "redesign":
            raise ValueError("개선 기획에서는 해결하려는 문제를 입력해 주세요.")
        req["need"] = ui.GENERIC_NEED
    if mode == "redesign" and not (req["current_service"] and req["change_hypothesis"]):
        raise ValueError("개선안에는 현행 서비스와 변경 가설이 모두 필요합니다.")
    if mode == "new":
        req["current_service"] = req["change_hypothesis"] = ""
    return req


def discovery_form(form):
    as_of = _parse_as_of(form, "기준일을 연월일로 입력해 주세요.")
    focus = form.get("need", "").strip()
    bank = form.get("target_institution", "").strip()
    if len(focus) > 1200 or len(bank) > 150:
        raise ValueError("관심 주제 또는 기관명을 짧게 적어 주세요.")
    return {"mode": "discovery", "as_of": as_of, "need": focus, "target_institution": bank}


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
    path = ROOT / "data/runtime/discovery_v2_live.json"
    try:
        if not path.is_file() or path.is_symlink() or path.stat().st_size > 6_000_000:
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(obj, dict):
            return None
        out = obj.get("result", obj)
        if not isinstance(out, dict) or out.get("mode") != "discovery" or not isinstance(out.get("workflow_trace"), list):
            return None
        if out.get("decision") not in {"propose", "partial", "abstain"} or out.get("arm") != "O-R1":
            return None
        date.fromisoformat(str(out.get("as_of", "")))
        verification = out.get("verification") or {}
        if not (isinstance(verification, dict) and str(verification.get("version", "")).startswith("2")):
            return None
        return out
    except (OSError, ValueError, TypeError):
        return None


class Handler(BaseHTTPRequestHandler):
    server_version = "FinOntoli"

    def log_message(self, *_):
        pass  # Do not log personas, result tokens or evidence.

    def local_host(self):
        port = self.server.server_port
        return self.headers.get("Host", "") in {f"127.0.0.1:{port}", f"localhost:{port}"}

    def reply(self, payload, status=200, mime="text/html; charset=utf-8", download=False):
        raw = payload if isinstance(payload, bytes) else payload.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", mime)
        if download:
            ext = "pdf" if mime == "application/pdf" else "md"
            self.send_header("Content-Disposition", f'attachment; filename="FinOntoli-service-plan.{ext}"')
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'self'; img-src 'self' data:; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
        )
        self.end_headers()
        try:
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def pdf_reply(self, req, data):
        if req.get("mode") != "discovery" or not data.get("planning_document"):
            return self.reply("저장할 기획서가 없습니다.", 404)
        try:
            from finontoli.pdf_export import build_pdf

            raw = build_pdf(req, data)
        except Exception:
            return self.reply("PDF를 만들지 못했습니다. 로컬 PDF 의존성과 한국어 폰트를 확인해 주세요.", 503)
        return self.reply(raw, mime="application/pdf", download=True)

    def _serve_result(self, req, data, *, is_pdf, is_memo, archived="", memo_url=""):
        if is_pdf:
            return self.pdf_reply(req, data)
        if is_memo:
            memo = ui.markdown_memo(req, data) if req.get("mode") == "discovery" else ""
            if not memo:
                return self.reply("저장할 기획서가 없습니다.", 404)
            return self.reply(memo, mime="text/markdown; charset=utf-8", download=True)
        return self.reply(ui.result(req, data, archived=archived, memo_url=memo_url))

    def do_GET(self):
        if not self.local_host():
            return self.reply("로컬 주소로 열어 주세요.", 403)

        parsed = urlsplit(self.path)
        query = parse_qs(parsed.query)
        route = parsed.path

        if route == "/health":
            return self.reply('{"status":"ok"}', mime="application/json")
        if route == "/ui.css":
            return self.reply(ui.STYLE, mime="text/css; charset=utf-8")
        if route == "/":
            preset = ui.PRESETS.get(query.get("example", [""])[0], {})
            return self.reply(ui.compose(TOKEN, preset, service_status=service_status()))
        if route == "/discover":
            return self.reply(
                ui.discover(TOKEN, service_status=service_status(), has_example=bool(discovery_example()))
            )
        if route == "/method":
            return self.reply(ui.method())

        if EXAMPLE_ROUTE_RE.fullmatch(route):
            answer = discovery_example()
            if not answer:
                return self.reply(
                    ui.notice("실행 예시가 없습니다", "이 로컬 설치에 완료된 트렌드 기획 예시가 없습니다."),
                    404,
                )
            req = {"mode": "discovery", "as_of": answer["as_of"]}
            return self._serve_result(
                req,
                answer,
                is_pdf=route.endswith("/memo.pdf"),
                is_memo=route.endswith("/memo.md"),
                archived="이전에 실제 생성한 예시 · 재호출 없음",
                memo_url="/discover/example/memo.md",
            )

        if route.startswith("/result/"):
            tail = route[8:]
            is_memo = tail.endswith("/memo.md")
            is_pdf = tail.endswith("/memo.pdf")
            token = tail[:-9] if is_pdf else tail[:-8] if is_memo else tail
            stored = recalled(token) if TOKEN_RE.fullmatch(token) else None
            if stored:
                req, data = stored
                return self._serve_result(
                    req,
                    data,
                    is_pdf=is_pdf,
                    is_memo=is_memo,
                    memo_url=f"/result/{token}/memo.md",
                )
            return self.reply(
                ui.notice(
                    "결과 보관 시간이 끝났습니다",
                    "생성한 기획안은 이 로컬 서버의 메모리에 30분 동안만 보관됩니다. 다시 작성해 주세요.",
                ),
                404,
            )

        return self.reply(ui.notice("페이지를 찾지 못했습니다", "기획 작업실에서 다시 시작해 주세요."), 404)

    def do_POST(self):
        route = urlsplit(self.path).path
        if route not in ("/plan", "/discover"):
            return self.reply("Not found", 404)

        expected_origin = "http://" + self.headers.get("Host", "")
        if not self.local_host() or self.headers.get("Origin", expected_origin) != expected_origin:
            return self.reply("다른 사이트에서 보낸 요청은 실행할 수 없습니다.", 403)
        if self.headers.get_content_type() != "application/x-www-form-urlencoded":
            return self.reply("지원하지 않는 형식입니다.", 415)

        try:
            content_len = int(self.headers.get("Content-Length", "0"))
            if not 1 <= content_len <= 100_000:
                return self.reply("입력 크기를 확인해 주세요.", 413)
            raw_body = self.rfile.read(content_len).decode("utf-8")
            values = parse_qs(raw_body, keep_blank_values=True, max_num_fields=20)
            form = {k: v[0] for k, v in values.items()}
        except (ValueError, UnicodeError):
            return self.reply("입력 형식을 확인해 주세요.", 400)

        if not secrets.compare_digest(form.get("token", "").encode("utf-8"), TOKEN.encode("ascii")):
            return self.reply(
                ui.notice("다시 열어 주세요", "서버가 재시작되었거나 유효한 작업실 요청이 아닙니다."),
                403,
            )

        render_page = ui.discover if route == "/discover" else ui.compose
        try:
            if set(form) - ALLOWED_FORM_FIELDS:
                raise ValueError("지원하지 않는 기획 입력 항목입니다.")
            req = (discovery_form if route == "/discover" else check_form)(form)
        except ValueError as exc:
            return self.reply(render_page(TOKEN, form, str(exc)), 422)

        if not SUBMIT_SLOT.acquire(blocking=False):
            return self.reply(
                render_page(TOKEN, form, "이미 기획안을 생성하고 있습니다. 잠시 후 다시 시도해 주세요."),
                429,
            )

        try:
            proposal = run_interactive(req)
            if not isinstance(proposal, dict) or proposal.get("decision") not in {"propose", "partial", "abstain"}:
                raise RuntimeError("unexpected output")
            key = remember((req, proposal))
        except Exception as exc:
            # Provider messages may contain raw request data or keys; never echo them.
            reason = getattr(exc, "code", "")
            reason = reason if isinstance(reason, str) and reason in ui.ERRORS else ""
            msg = ui.ERRORS.get(
                reason,
                "기획안을 만들지 못했습니다. 모델 접근 권한·API 연결·로컬 근거 파일을 확인한 뒤 다시 시도해 주세요. 임의의 결과로 대체하지 않았습니다.",
            )
            return self.reply(render_page(TOKEN, form, msg), 503)
        finally:
            SUBMIT_SLOT.release()

        self.send_response(303)
        self.send_header("Location", f"/result/{key}")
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
