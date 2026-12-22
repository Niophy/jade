"""JADE HTTP API (v2): the examiner as a local web service, standard library only.

Endpoints (JSON in, JSON out):
    GET  /                            the JADE window (v2.2): one local page, no outside resources
    GET  /health                      liveness, name, version, judge model
    GET  /cases                       case ids, types and questions (never the marking scheme)
    GET  /templates                   template names, for grading your own question
    POST /evaluate                    {"case_id": "...", "answer": "...", "student": "..."?, "save": true?}
                                      or {"template": "...", "question": "...", "answer": "..."} -> graded result
    GET  /history?limit=20&student=x  recent gradings from the evaluation history (no answer text)
    GET  /kpis?student=x              KPIs computed from the history
    GET  /practice/sets               built-in practice sets (questions only)
    POST /practice                    {"set": "...", "case_id": "..."} or {"case": {...}}, plus "answer",
                                      "replies"?, "finish"? -> result and the next follow up. Never saved.
                                      {"reveal": token} shows a result whose follow ups were skipped.
    POST /agent                       {"case_id": "...", "max_submissions": 5?} -> {"job": id}
    GET  /agent?job=id                the student agent's progress

Run:  python -m jai.api.server            (listens on 127.0.0.1:8765)
      JAI_API_PORT=9000 python -m jai.api.server
      python cli.py window                (the same service, opened in its own window)

Security: binds to the loopback address by default, so only this machine can reach it.
JAI_API_HOST can widen that; put an authenticating proxy in front before doing so.
A POST that a web page on another site tries to send here is refused (Origin check).
Gradings run one at a time (one GPU). /evaluate saves a run file and a history row
unless "save" is false; /practice never saves anything.
"""

import json
import os
import secrets
import sys
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from dotenv import load_dotenv

import jai
from jai import history, practice
from jai.eval.runner import CASE_SETS, adhoc_case, load_cases, provider_label, run_single_case, save_run
from jai.eval.templates import TEMPLATES

MAX_BODY = 64 * 1024
PUBLIC_CASE_KEYS = ("id", "type", "tags")
UI_FILE = Path(__file__).resolve().parents[1] / "ui" / "index.html"
LOCAL_HOSTS = ("127.0.0.1", "localhost", "[::1]", "::1")
MAX_JOBS = 20


def _public_case(case):
    out = {k: case[k] for k in PUBLIC_CASE_KEYS if k in case}
    out["question"] = case["input"].get("scenario") or case["input"].get("question")
    return out


class BadRequest(Exception):
    def __init__(self, message, status=HTTPStatus.BAD_REQUEST):
        super().__init__(message)
        self.status = status


def make_handler(judge, student=None):
    """`student` is the model behind the student agent: a provider, or a function
    that returns one (so it is only created when the agent is first used)."""
    lock = threading.Lock()
    cases = {c["id"]: c for c in load_cases().get("cases", [])}
    judge_name = provider_label(judge)
    sets = {}
    for name, path in CASE_SETS.items():
        try:
            data = load_cases(name)
        except (OSError, ValueError):
            continue
        sets[name] = {"title": data.get("course") or name, "cases": {c["id"]: c for c in data.get("cases", [])}}
    jobs = {}
    jobs_lock = threading.Lock()
    held = {}  # open practice results, in memory only, removed as soon as they are shown

    def get_student():
        nonlocal student
        if student is None:
            from src.core.provider_factory import get_provider
            student = get_provider(role="student")
        elif callable(student) and not hasattr(student, "chat"):
            student = student()
        return student

    def run_agent_job(job, case, max_submissions):
        from jai.agent import student as agent
        try:
            with lock:  # the agent holds the GPU for its whole run
                job["state"] = "running"
                record = agent.run_student(
                    case, get_student(), judge, max_submissions=max_submissions,
                    log=lambda _line: None,
                    on_attempt=lambda a: job["attempts"].append(
                        {k: a[k] for k in ("n", "score", "verdict", "judge_verdict", "status", "latency_seconds")}
                        | {"note": (a.get("verdict_shown") or {}).get("note"), "words": len(a["answer"].split())}),
                )
                job.update({k: record[k] for k in ("passed", "stop_reason", "submissions", "max_submissions",
                                                   "nudges", "steps", "elapsed_seconds", "student")})
                job["run_id"] = agent.save_record(record).stem
            job["state"] = "done"
        except Exception as exc:  # shown in the window, never raised into the server
            job["state"] = "error"
            job["error"] = str(exc)

    class Handler(BaseHTTPRequestHandler):
        server_version = f"JADE/{jai.__version__}"

        def log_message(self, fmt, *args):  # quiet by default; JAI_API_LOG=1 to see requests
            if os.getenv("JAI_API_LOG") == "1":
                sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

        def _send(self, status, payload):
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _error(self, status, message):
            self._send(status, {"error": message})

        def _page(self):
            try:
                body = UI_FILE.read_bytes()
            except OSError:
                return self._error(HTTPStatus.NOT_FOUND, "the window page is missing (jai/ui/index.html)")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            # The page is self-contained: it may talk to this service and nothing else.
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
                             "connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            url = urlparse(self.path)
            qs = {k: v[-1] for k, v in parse_qs(url.query).items()}
            if url.path in ("/", "/index.html"):
                return self._page()
            if url.path == "/health":
                return self._send(HTTPStatus.OK, {"status": "ok", "name": "JADE", "version": jai.__version__, "judge": judge_name})
            if url.path == "/cases":
                return self._send(HTTPStatus.OK, {"cases": [_public_case(c) for c in cases.values()]})
            if url.path == "/templates":
                return self._send(HTTPStatus.OK, {"templates": [
                    {"name": n, "input": "question" if "{question}" in t else "scenario"} for n, t in TEMPLATES.items()]})
            if url.path == "/history":
                try:
                    limit = max(1, min(500, int(qs.get("limit", 20))))
                except ValueError:
                    return self._error(HTTPStatus.BAD_REQUEST, "limit must be a number")
                rows = history.recent(limit=limit, student=qs.get("student"))
                for r in rows:
                    r.pop("answer", None)  # personal data stays out of the API
                return self._send(HTTPStatus.OK, {"gradings": rows})
            if url.path == "/kpis":
                return self._send(HTTPStatus.OK, history.kpis(student=qs.get("student")))
            if url.path == "/practice/sets":
                return self._send(HTTPStatus.OK, {"sets": [
                    {"name": name, "title": s["title"], "cases": [practice.public_case(c) for c in s["cases"].values()]}
                    for name, s in sets.items()]})
            if url.path == "/agent":
                with jobs_lock:
                    job = jobs.get(qs.get("job", ""))
                if job is None:
                    return self._error(HTTPStatus.NOT_FOUND, "no such agent job")
                return self._send(HTTPStatus.OK, job)
            return self._error(HTTPStatus.NOT_FOUND, f"no such endpoint: {url.path}")

        def _body(self):
            # A page on another site must not be able to post gradings to this machine.
            origin = self.headers.get("Origin")
            if origin and urlparse(origin).hostname not in ("127.0.0.1", "localhost", "::1") \
                    and urlparse(origin).netloc != self.headers.get("Host"):
                raise BadRequest("requests from other sites are refused", HTTPStatus.FORBIDDEN)
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                raise BadRequest("bad Content-Length")
            if length <= 0:
                raise BadRequest("empty body")
            if length > MAX_BODY:
                raise BadRequest(f"body over {MAX_BODY} bytes", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            try:
                data = json.loads(self.rfile.read(length).decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                raise BadRequest("body must be JSON")
            if not isinstance(data, dict):
                raise BadRequest("body must be a JSON object")
            return data

        def do_POST(self):
            path = urlparse(self.path).path
            route = {"/evaluate": self._evaluate, "/practice": self._practice, "/agent": self._agent}.get(path)
            if route is None:
                return self._error(HTTPStatus.NOT_FOUND, "POST only on /evaluate, /practice and /agent")
            try:
                return route(self._body())
            except BadRequest as exc:
                return self._error(exc.status, str(exc))

        def _answer(self, data):
            answer = data.get("answer")
            if not isinstance(answer, str):
                raise BadRequest("answer must be a string")
            return answer

        def _evaluate(self, data):
            if "template" in data:  # the user's own question: no stored case, no marking scheme
                template = data.get("template")
                if template not in TEMPLATES:
                    raise BadRequest(f"unknown template: {template!r}", HTTPStatus.NOT_FOUND)
                question = data.get("question")
                if not isinstance(question, str) or not question.strip():
                    raise BadRequest("question must be text")
                case = adhoc_case(template, question.strip())
            else:
                case = cases.get(str(data.get("case_id", "")))
                if case is None:
                    raise BadRequest(f"unknown case_id: {data.get('case_id')!r}", HTTPStatus.NOT_FOUND)
            answer = self._answer(data)
            student_name = data.get("student") if isinstance(data.get("student"), str) else None
            save = data.get("save", True) is not False
            with lock:  # one grading at a time: one GPU
                outcome = run_single_case(case, judge, answer)
                if save:
                    run_file = save_run([outcome], course="api", version=jai.__version__,
                                        provider=judge_name, student=student_name, source="api")
                    outcome["run_id"] = run_file.stem
            outcome["saved"] = save
            return self._send(HTTPStatus.OK, outcome)

        def _practice(self, data):
            if "reveal" in data:  # skip the remaining follow ups: show the result already graded
                with jobs_lock:
                    out = held.pop(str(data["reveal"]), None)
                if out is None:
                    raise BadRequest("that practice result is no longer held", HTTPStatus.NOT_FOUND)
                return self._send(HTTPStatus.OK, out)
            if "case" in data:  # the person's own set: checked, used once, never stored
                try:
                    case = practice.clean_case(data["case"])
                except ValueError as exc:
                    raise BadRequest(str(exc))
            else:
                chosen = sets.get(str(data.get("set", "")))
                case = chosen["cases"].get(str(data.get("case_id", ""))) if chosen else None
                if case is None:
                    raise BadRequest("unknown practice set or case_id", HTTPStatus.NOT_FOUND)
            answer = self._answer(data)
            try:
                replies = practice.clean_replies(data.get("replies"))
            except ValueError as exc:
                raise BadRequest(str(exc))
            with lock:
                out = practice.practise(case, judge, answer, replies, finish=data.get("finish") is True)
            full = out.pop("held", None)
            if full is not None:
                out["token"] = secrets.token_hex(8)
                with jobs_lock:
                    held[out["token"]] = full
                    for old in list(held)[:-8]:
                        del held[old]
            return self._send(HTTPStatus.OK, out)

        def _agent(self, data):
            case = cases.get(str(data.get("case_id", "")))
            if case is None:
                raise BadRequest(f"unknown case_id: {data.get('case_id')!r}", HTTPStatus.NOT_FOUND)
            max_submissions = data.get("max_submissions", 5)
            if isinstance(max_submissions, bool) or not isinstance(max_submissions, int) or not 1 <= max_submissions <= 5:
                raise BadRequest("max_submissions must be a number from 1 to 5")
            with jobs_lock:
                if any(j["state"] in ("queued", "running") for j in jobs.values()):
                    raise BadRequest("the student agent is already running", HTTPStatus.CONFLICT)
                job_id = f"job_{time.time_ns()}"
                job = {"job": job_id, "state": "queued", "case_id": case["id"], "attempts": [],
                       "max_submissions": max_submissions, "judge": judge_name}
                jobs[job_id] = job
                for old in list(jobs)[:-MAX_JOBS]:
                    del jobs[old]
            threading.Thread(target=run_agent_job, args=(job, case, max_submissions), daemon=True).start()
            return self._send(HTTPStatus.OK, {"job": job_id})

    return Handler


def make_server(judge, host="127.0.0.1", port=8765, student=None):
    return ThreadingHTTPServer((host, port), make_handler(judge, student))


def main():
    load_dotenv()
    from src.core.provider_factory import get_provider
    host = os.getenv("JAI_API_HOST", "127.0.0.1")
    port = int(os.getenv("JAI_API_PORT", "8765"))
    if host not in LOCAL_HOSTS:
        print(f"WARNING: listening on {host}; anyone who can reach it can submit gradings.", file=sys.stderr)
    server = make_server(get_provider(role="judge"), host, port)
    print(f"JADE API {jai.__version__} on http://{host}:{port}  (Ctrl-C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
