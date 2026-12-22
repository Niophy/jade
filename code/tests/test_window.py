"""v2.2 tests: case sets, interview templates, interview practice and the window service.

No model, no network beyond loopback. Run from the project root:
    python -m unittest discover -s tests -v
"""

import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from jai import history, practice  # noqa: E402
from jai.eval import runner  # noqa: E402
from jai.eval.templates import FAIRNESS_RULE, TEMPLATES  # noqa: E402

INTERVIEW = ("interview_project_technical", "interview_incident_resolution",
             "interview_commercialization", "interview_delivery_management")


def interview_cases():
    return runner.load_cases("interview")["cases"]


class ScriptedJudge:
    """Returns the verdicts it was given, in order, and keeps every prompt it saw."""
    model = "scripted"
    think = None

    def __init__(self, *verdicts):
        self.verdicts = list(verdicts)
        self.prompts = []

    def generate_structured(self, prompt, schema):
        self.prompts.append(prompt)
        return json.dumps(self.verdicts.pop(0) if len(self.verdicts) > 1 else self.verdicts[0])


class CaseSetsAndTemplates(unittest.TestCase):

    def test_default_set_is_untouched_and_other_sets_load_by_name_or_file(self):
        self.assertEqual([c["id"] for c in runner.load_cases()["cases"]],
                         ["REQ_001", "REQ_002", "LOG_001", "PROT_001", "SEC_001"])
        self.assertEqual(len(interview_cases()), 3)
        self.assertEqual(runner.load_cases(str(runner.CASE_SETS["interview"]))["version"], "v1_interview_eval")
        os.environ["JAI_CASES"] = "interview"
        try:
            self.assertEqual(len(runner.load_cases()["cases"]), 3)
        finally:
            os.environ.pop("JAI_CASES")

    def test_interview_templates_follow_the_engine_rules(self):
        for name in INTERVIEW:
            v1, v2 = TEMPLATES[f"{name}_v1"], TEMPLATES[f"{name}_v2"]
            self.assertIn("Return ONLY valid JSON", v1)           # the marking scheme is injected before it
            self.assertIn('"missing_points"', v1)                 # the only list the pass line reads
            self.assertEqual(v2.replace(FAIRNESS_RULE, ""), v1)   # v2 is v1 plus the fairness rule
            asked = set(__import__("re").findall(r'"(\w+)":', v1.split("Return ONLY valid JSON")[1]))
            self.assertLessEqual(asked, set(runner.VERDICT_SCHEMA["properties"]), name)  # the judge may return every list

    def test_shipped_interview_cases_are_complete(self):
        for case in interview_cases():
            expected = case["expected"]
            self.assertIn(case["prompt_template"], TEMPLATES)
            self.assertLessEqual(expected["min_points"], len(expected["must_include"]))
            self.assertEqual(set(case["follow_ups"]), set(expected["must_include"]))
            prompt = runner.build_prompt(case["prompt_template"], case, "an answer long enough to grade")
            self.assertLess(prompt.index("Marking scheme"), prompt.index("Return ONLY valid JSON"))
            self.assertEqual(practice.clean_case(case)["expected"]["must_include"], expected["must_include"])

    def test_own_question_works_with_any_template(self):
        case = runner.adhoc_case("interview_delivery_management_v2", "How do you cut scope?")
        self.assertIn("How do you cut scope?", runner.build_prompt(case["prompt_template"], case, "x" * 30))
        with self.assertRaises(ValueError):
            runner.build_prompt("logical_design_v2", {"id": "X", "input": {"question": "wrong key"}}, "x" * 30)


class PracticeLoop(unittest.TestCase):

    def setUp(self):
        self.case = interview_cases()[0]
        self.points = self.case["expected"]["must_include"]

    def test_follow_up_comes_from_what_is_missing_and_detail_stays_hidden(self):
        judge = ScriptedJudge({"score": 5, "verdict": "fail", "missing_points": [self.points[3], self.points[4]],
                               "evasions": ["never decides (we would discuss it)"]})
        out = practice.practise(self.case, judge, "A first answer that is long enough to be graded.")
        self.assertFalse(out["final"])
        self.assertEqual(out["follow_up"]["question"], self.case["follow_ups"][self.points[3]])
        self.assertNotIn("missing_points", out["result"])
        self.assertNotIn("evasions", out["result"])
        self.assertEqual(out["result"]["score"], 6)                      # 3 of 5 points, computed in code
        self.assertEqual(out["held"]["result"]["missing_points"], [self.points[3], self.points[4]])

    def test_replies_are_graded_with_the_answer_and_the_loop_ends_after_two(self):
        missing = {"score": 5, "verdict": "fail", "missing_points": [self.points[0], self.points[1], self.points[2]]}
        judge = ScriptedJudge(missing)
        first = practice.practise(self.case, judge, "A first answer that is long enough to be graded.")
        replies = [{"question": first["follow_up"]["question"], "answer": "my first reply"}]
        second = practice.practise(self.case, judge, "A first answer that is long enough to be graded.", replies)
        self.assertIn("my first reply", judge.prompts[-1])
        self.assertNotEqual(second["follow_up"]["question"], first["follow_up"]["question"])   # never asked twice
        replies.append({"question": second["follow_up"]["question"], "answer": "my second reply"})
        last = practice.practise(self.case, judge, "A first answer that is long enough to be graded.", replies)
        self.assertTrue(last["final"])
        self.assertEqual(len(last["result"]["missing_points"]), 3)

    def test_reworded_missing_point_still_finds_its_follow_up(self):
        reworded = "No decision record so later changes can be traced to a reason"
        self.assertEqual(practice.match_point(reworded, self.points), self.points[4])
        self.assertIsNone(practice.match_point("something about the weather today", self.points))

    def test_no_follow_up_when_nothing_is_missing_or_the_case_has_none(self):
        done = ScriptedJudge({"score": 9, "verdict": "pass", "missing_points": []})
        self.assertTrue(practice.practise(self.case, done, "A complete answer, long enough to grade.")["final"])
        plain = dict(self.case, follow_ups={})
        judge = ScriptedJudge({"score": 5, "verdict": "fail", "missing_points": [self.points[0]]})
        self.assertTrue(practice.practise(plain, judge, "A first answer that is long enough to be graded.")["final"])

    def test_a_loaded_case_is_checked_before_it_reaches_the_judge(self):
        good = {"prompt_template": "interview_delivery_management_v2", "input": {"question": "Q?"},
                "expected": {"must_include": ["a point"], "min_points": 1}, "secret": "dropped"}
        self.assertNotIn("secret", practice.clean_case(good))
        for bad in ({}, dict(good, prompt_template="nope"), dict(good, input={}),
                    dict(good, expected={"must_include": []}), dict(good, expected={"must_include": ["a"], "min_points": 3}),
                    dict(good, input={"question": "x" * 5000}), dict(good, follow_ups=["not", "a", "map"])):
            with self.assertRaises(ValueError):
                practice.clean_case(bad)


class FakeStudent:
    """Submits once, then hands in. Enough to drive the agent through the service."""
    model = "fake-student"
    think = None

    def __init__(self):
        self.calls = 0

    def chat(self, messages, tools=None, options=None):
        self.calls += 1
        if self.calls == 1:
            return {"content": "", "tool_calls": [{"function": {"name": "submit_answer", "arguments": {
                "answer": "A complete answer about VLANs, routing and redundancy."}}}]}
        return {"content": "final answer", "tool_calls": []}


class WindowService(unittest.TestCase):

    def setUp(self):
        from jai.api.server import make_server
        self.dir = tempfile.mkdtemp()
        os.environ["JAI_HISTORY_DB"] = os.path.join(self.dir, "history.db")
        self.runs = os.path.join(self.dir, "runs")
        self.old_runs = runner.RUNS_DIR
        runner.RUNS_DIR = type(self.old_runs)(self.runs)
        self.case = interview_cases()[0]
        points = self.case["expected"]["must_include"]
        self.judge = ScriptedJudge({"score": 5, "verdict": "fail", "missing_points": [points[0]]})
        self.server = make_server(self.judge, "127.0.0.1", 0, student=FakeStudent())
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        runner.RUNS_DIR = self.old_runs
        os.environ.pop("JAI_HISTORY_DB", None)
        shutil.rmtree(self.dir, ignore_errors=True)

    def call(self, path, body=None, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, headers=dict({"Content-Type": "application/json"}, **(headers or {})))
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if "json" in r.headers.get("Content-Type", "") else raw.decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def nothing_on_disk(self):
        return not os.path.exists(self.runs) and history.recent() == []

    def test_the_page_is_served_and_needs_nothing_from_outside(self):
        status, page = self.call("/")
        self.assertEqual(status, 200)
        self.assertIn("<title>JADE</title>", page)
        for outside in ("http://", "https://", "//cdn", "@import"):
            self.assertNotIn(outside, page)

    def test_practice_sets_hide_the_marking_scheme(self):
        status, sets = self.call("/practice/sets")
        self.assertEqual(status, 200)
        self.assertEqual({s["name"] for s in sets["sets"]}, {"network", "interview"})
        text = json.dumps(sets)
        self.assertNotIn("must_include", text)
        self.assertNotIn(self.case["expected"]["must_include"][0], text)
        self.assertNotIn(list(self.case["follow_ups"].values())[0], text)

    def test_practice_is_never_saved(self):
        answer = "My private practice answer, long enough to be graded."
        s, out = self.call("/practice", {"set": "interview", "case_id": self.case["id"], "answer": answer})
        self.assertEqual((s, out["saved"], out["final"]), (200, False, False))
        self.assertNotIn("missing_points", out["result"])
        s, full = self.call("/practice", {"reveal": out["token"]})
        self.assertEqual(len(full["result"]["missing_points"]), 1)
        self.assertEqual(self.call("/practice", {"reveal": out["token"]})[0], 404)   # shown once, then gone
        s, own = self.call("/practice", {"case": self.case, "answer": answer, "finish": True})
        self.assertEqual((s, own["final"]), (200, True))
        self.assertTrue(self.nothing_on_disk())
        self.assertNotIn(answer, json.dumps([out, full, own]))

    def test_practice_refuses_bad_input(self):
        self.assertEqual(self.call("/practice", {"set": "interview", "case_id": "NOPE", "answer": "x" * 30})[0], 404)
        self.assertEqual(self.call("/practice", {"case": {"prompt_template": "nope"}, "answer": "x" * 30})[0], 400)
        self.assertEqual(self.call("/practice", {"set": "interview", "case_id": self.case["id"]})[0], 400)
        s, short = self.call("/practice", {"set": "interview", "case_id": self.case["id"], "answer": "idk"})
        self.assertEqual((s, short["status"], short["final"]), (200, "guard_rejected", True))

    def test_evaluate_can_skip_saving_and_can_grade_your_own_question(self):
        s, out = self.call("/evaluate", {"case_id": "LOG_001", "answer": "A properly long answer about VLANs.", "save": False})
        self.assertEqual((s, out["saved"]), (200, False))
        self.assertNotIn("run_id", out)
        self.assertTrue(self.nothing_on_disk())
        s, own = self.call("/evaluate", {"template": "interview_delivery_management_v2", "question": "How do you cut scope?",
                                         "answer": "I decide what one job the first version must finish.", "save": False})
        self.assertEqual((s, own["case_id"], own["status"]), (200, "ADHOC", "graded"))
        self.assertEqual(self.call("/evaluate", {"template": "nope", "question": "q", "answer": "x" * 30})[0], 404)
        s, t = self.call("/templates")
        self.assertIn("interview_delivery_management_v2", [x["name"] for x in t["templates"]])

    def test_a_page_on_another_site_cannot_post_here(self):
        body = {"case_id": "LOG_001", "answer": "A properly long answer about VLANs.", "save": False}
        self.assertEqual(self.call("/evaluate", body, {"Origin": "https://example.com"})[0], 403)
        self.assertEqual(self.call("/evaluate", body, {"Origin": self.base})[0], 200)

    def test_student_agent_runs_as_a_job(self):
        self.judge.verdicts = [{"score": 9, "verdict": "pass", "missing_points": []}]
        s, started = self.call("/agent", {"case_id": "LOG_001", "max_submissions": 2})
        self.assertEqual(s, 200)
        for _ in range(100):
            s, job = self.call("/agent?job=" + started["job"])
            if job["state"] in ("done", "error"):
                break
            time.sleep(0.05)
        self.assertEqual((job["state"], job["passed"], len(job["attempts"])), ("done", True, 1))
        self.assertNotIn("answer", job["attempts"][0])
        self.assertEqual(self.call("/agent", {"case_id": "NOPE"})[0], 404)
        self.assertEqual(self.call("/agent", {"case_id": "LOG_001", "max_submissions": 9})[0], 400)
        self.assertEqual(self.call("/agent?job=missing")[0], 404)


class Launcher(unittest.TestCase):

    def test_app_window_command_and_fallback(self):
        from jai import window
        calls = []
        old = (window.find_app_browser, window.subprocess.Popen, window.webbrowser.open)
        window.subprocess.Popen = lambda cmd, **kw: calls.append(cmd)
        window.webbrowser.open = lambda url: calls.append(["tab", url])
        try:
            window.find_app_browser = lambda: "edge"
            self.assertEqual(window.launch_window("http://127.0.0.1:1"), "app window")
            self.assertEqual(calls[-1][:2], ["edge", "--app=http://127.0.0.1:1"])
            window.find_app_browser = lambda: None
            self.assertEqual(window.launch_window("http://127.0.0.1:1"), "browser tab")
            self.assertEqual(calls[-1], ["tab", "http://127.0.0.1:1"])
        finally:
            window.find_app_browser, window.subprocess.Popen, window.webbrowser.open = old


if __name__ == "__main__":
    unittest.main()
