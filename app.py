"""FinOntoli: a localhost-only Python UI. Usage: python app.py --port 8501."""
from __future__ import annotations

import argparse
import json
import os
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
    mode, arm = form.get("mode", ""), form.get("arm", "")
    if mode not in {"new", "redesign"} or arm not in ui.ARMS:
        raise ValueError("기획 유형과 검색 방식을 다시 선택해 주세요.")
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
    return req, arm


def discovery_form(form):
    try:
        asof=date.fromisoformat(form.get("as_of","")).isoformat()
    except ValueError:
        raise ValueError("기준일을 연월일로 입력해 주세요.") from None
    focus=form.get("need","").strip()
    bank=form.get("target_institution","").strip()
    if len(focus)>1200 or len(bank)>150:
        raise ValueError("관심 주제 또는 기관명을 짧게 적어 주세요.")
    return {"mode":"discovery","as_of":asof,"need":focus,"target_institution":bank},"O-R1"


def run_interactive(request, arm):
    # Pass only the application-controlled retrieval strategy, not arbitrary workflow config.
    from finontoli.workflow import run_workflow
    req=dict(request);strategy=req.pop("working_graph","static")
    return run_workflow(req, arm=arm, config={"working_graph":strategy})


def service_status():
    try:
        from finontoli.service import status
        return status()
    except Exception:
        return {}


def read_scores(unit_audit=False):
    path = Path(os.getenv("FINONTOLI_EVAL_SUMMARY") or ROOT / "outputs/evaluation/results/summary.json")
    if unit_audit:
        path=path.with_name("summary_unit_audit.json")
    if not path.exists():
        return None
    try:
        if path.stat().st_size > 8_000_000:
            return False
        data = json.loads(path.read_text(encoding="utf-8"))
        valid=isinstance(data,dict) and data.get("schema_version")==1 and isinstance(data.get("arms"),dict)
        if unit_audit:valid=valid and data.get("is_prespecified_primary") is False
        return data if valid else False
    except (OSError, ValueError):
        return False


def eval_case_comparison(q, full=False):
    """Read only completed local held-out answers; never execute the planner here."""
    split = "pilot" if full and q.get("split",["heldout"])[0]=="pilot" else "heldout"
    folder = ROOT / "outputs/evaluation" / split
    pattern = re.compile(r"^([PNRU][0-9]{2})__(B1-R0|B1-R1|O-R0|O-R1)\.answer\.json$")
    available = {}
    try:
        for path in folder.glob("*.answer.json"):
            match = pattern.fullmatch(path.name)
            if match and path.is_file() and not path.is_symlink():
                available.setdefault(match[1], {})[match[2]] = path
    except OSError:
        return ""
    if not available:
        return ""
    case=q.get("case", [""])[0]
    left=q.get("left", ["B1-R1"])[0]
    right=q.get("right", ["O-R1"])[0]
    if left not in ui.ARMS: left="B1-R1"
    if right not in ui.ARMS: right="O-R1"
    reports=[]
    if case in available:
        for arm in (left,right):
            file=available[case].get(arm)
            try:
                item=json.loads(file.read_text(encoding="utf-8")) if file and file.stat().st_size < 2000000 else None
            except (OSError,ValueError):
                item=None
            answer=item.get("answer") if isinstance(item,dict) and item.get("case_id")==case and item.get("arm")==arm else None
            reports.append((arm,answer if isinstance(answer,dict) else None))
    question={}
    casefile=folder.parent/"cases.json"
    if case in available and casefile.is_file() and not casefile.is_symlink():
        try:
            items=json.loads(casefile.read_text(encoding="utf-8")) if casefile.stat().st_size<2000000 else []
            for item in items:
                if isinstance(item,dict) and item.get("id")==case and item.get("split")==split and isinstance(item.get("input"),dict):
                    question={k:v[:1800] for k,v in item["input"].items() if k in ("mode","persona","need","as_of","current_service","change_hypothesis") and isinstance(v,str)}
                    break
        except (OSError,ValueError):
            pass
    if full:
        if not reports or not question.get("mode") or not question.get("as_of"):
            return ""
        arm,answer=reports[0]
        return ui.result(question, arm, answer, archived=("파일럿" if split=="pilot" else "본평가")+" 저장 결과 · "+case) if answer else ""
    return ui.compare_cases(sorted(available), case, left, right, reports, question)


def discovery_example(version=None):
    """Optional, explicitly named local artifact produced by a completed live workflow."""
    if version is None:
        return discovery_example("v2") or discovery_example("v1")
    if version not in ("v1","v2"):return None
    path=ROOT/"data/runtime"/("discovery_v2_live.json" if version=="v2" else "discovery_live.json")
    try:
        if not path.is_file() or path.is_symlink() or path.stat().st_size>6000000:return None
        obj=json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(obj,dict):return None
        out=obj.get("result",obj)
        if not isinstance(out,dict) or out.get("mode")!="discovery" or not isinstance(out.get("workflow_trace"),list):return None
        if out.get("decision") not in {"propose","partial","abstain"} or out.get("arm","O-R1") not in ui.ARMS:return None
        date.fromisoformat(str(out.get("as_of","")))
        verification=out.get("verification") or {}
        is_v2=isinstance(verification,dict) and str(verification.get("version","")).startswith("2")
        if (version=="v2")!=is_v2:return None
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
            return self.reply(ui.discover(TOKEN,service_status=service_status(),has_example=bool(discovery_example()),has_v2=bool(discovery_example("v2")),has_v1=bool(discovery_example("v1"))))
        example_route=re.fullmatch(r"/discover/example(?:/(v1|v2))?(?:/memo\.(md|pdf))?",path.path)
        if example_route:
            requested_version=example_route.group(1)
            answer=discovery_example(requested_version)
            if not answer:return self.reply(ui.notice("실행 예시가 없습니다","이 로컬 설치에 완료된 트렌드 기획 예시가 없습니다."),404)
            req={"mode":"discovery","as_of":answer["as_of"]}
            if path.path.endswith("/memo.pdf"):
                return self.pdf_reply(req,answer)
            if path.path.endswith("/memo.md"):
                md=ui.markdown_memo(req,answer)
                return self.reply(md,mime="text/markdown; charset=utf-8",download=True) if md else self.reply("저장할 문서가 없습니다.",404)
            prefix="/discover/example"+("/"+requested_version if requested_version else "")
            return self.reply(ui.result(req,answer.get("arm","O-R1"),answer,archived="이전에 실제 생성한 예시 · 재호출 없음",memo_url=prefix+"/memo.md"))
        if path.path == "/evaluation/report":
            rendered=eval_case_comparison(q,full=True)
            return self.reply(rendered or ui.notice("평가 결과가 없습니다", "완료된 로컬 평가 결과에서 과제와 조건을 골라 주세요."), 200 if rendered else 404)
        if path.path == "/evaluation":
            original=read_scores()
            alternate=read_scores(unit_audit=True)
            use_audit=(q.get("scoring",["original"])[0]=="unit_audit" and isinstance(alternate,dict))
            return self.reply(ui.evaluation(alternate if use_audit else original,eval_case_comparison(q),original=original,alternate=alternate,unit_audit=use_audit))
        if path.path == "/method":
            return self.reply(ui.method())
        if path.path.startswith("/result/"):
            tail=path.path[8:]
            is_memo=tail.endswith("/memo.md")
            is_pdf=tail.endswith("/memo.pdf")
            token=tail[:-9] if is_pdf else tail[:-8] if is_memo else tail
            value=recalled(token) if re.fullmatch(r"[A-Za-z0-9_-]+",token) else None
            if value:
                req,arm,data=value
                if is_pdf:
                    return self.pdf_reply(req,data)
                if is_memo:
                    memo=ui.markdown_memo(req,data) if req.get("mode")=="discovery" else ""
                    return self.reply(memo,mime="text/markdown; charset=utf-8",download=True) if memo else self.reply("저장할 기획서가 없습니다.",404)
                return self.reply(ui.result(req,arm,data,memo_url="/result/"+token+"/memo.md"))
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
            req, arm = (discovery_form if route=="/discover" else check_form)(form)
            strategy=form.get("working_graph","static")
            if strategy not in {"static","dynamic"} or strategy=="dynamic" and not arm.startswith("O-"):
                raise ValueError("질문별 탐색은 온톨로지 검색 방식에서 선택해 주세요.")
            if strategy=="dynamic":req["working_graph"]=strategy
        except ValueError as exc:
            return self.reply((ui.discover if route=="/discover" else ui.compose)(TOKEN, form, str(exc)), 422)
        if not SUBMIT_SLOT.acquire(blocking=False):
            return self.reply((ui.discover if route=="/discover" else ui.compose)(TOKEN, form, "이미 기획안을 생성하고 있습니다. 잠시 후 다시 시도해 주세요."), 429)
        try:
            proposal = run_interactive(req, arm=arm)
            if not isinstance(proposal, dict) or proposal.get("decision") not in {"propose","partial","abstain"}:
                raise RuntimeError("unexpected output")
            key = remember((req, arm, proposal))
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
