"""Agent loop, sandbox guardrails, human correction, the HTTP API and the model adapter."""

import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from app import CloseloopServer
from closeloop import llm, metrics, tools
from closeloop.agent import investigate
from closeloop.store import Store
from closeloop.workflow import Forbidden, Workflow


ALEX = {"id": "alex", "name": "Alex Rao", "role": "requester"}
SAM = {"id": "sam", "name": "Sam Torres", "role": "lead"}
DEV = {"id": "dev", "name": "Dev Patel", "role": "engineer"}


class Fresh(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / "closeloop.db")
        self.workflow = Workflow(self.store, provider=lambda prompt: None)

    def action(self, case, action, actor=ALEX, **data):
        return self.workflow.act(case["id"], actor, action, {"version": case["version"], **data})


class SandboxEvaluation(unittest.TestCase):
    def test_every_service_starts_broken(self):
        for scenario in ("collection", "refund", "whatsapp", "dialer"):
            run = investigate(scenario)
            self.assertTrue(any(not check["passed"] for check in run["baseline"]), scenario)

    def test_failed_first_fix_is_revised_until_checks_pass(self):
        run = investigate("whatsapp")
        results = [all(check["passed"] for check in attempt["checks"]) for attempt in run["attempts"]]
        self.assertEqual(results, [False, True])

    def test_dialer_fix_removes_extra_queries(self):
        run = investigate("dialer")
        self.assertFalse(run["baseline"][1]["passed"])
        self.assertTrue(all(check["passed"] for check in run["attempts"][-1]["checks"]))

    def test_fix_guardrails_reject_dangerous_code(self):
        source = tools.service_source("whatsapp")
        head = "def normalize_phone(raw):\n    "
        for code in (head + "import os\n    return os.name", head + "return open('x').read()",
                     head + "return raw.__class__", head + "return eval(raw)", head + "while True:\n        pass",
                     "def normalize_phone(raw, extra=1):\n    return raw", head + "return raw\nimport os"):
            with self.assertRaises((ValueError, SyntaxError), msg=code):
                tools.validate_patch(source, "normalize_phone", code)

    def test_model_chooses_tools_and_writes_the_fix(self):
        code = tools.PLAYBOOKS["dialer"][0][1]
        steps = iter([{"tool": "read_logs", "args": {"contains": "WARN"}, "thought": "Check timings."},
                      {"tool": "read_source", "args": {}, "thought": "Find the queries."},
                      {"tool": "test_fix", "args": {"hypothesis": "Join the notes", "code": code}}])
        run = investigate("dialer", "The dialer is slow", lambda prompt: (next(steps), {"total_tokens": 5}))
        self.assertEqual(run["driver"], "model")
        self.assertEqual([step["tool"] for step in run["trace"]], ["read_logs", "read_source", "test_fix"])
        self.assertEqual(run["tokens"], 15)

    def test_malformed_tool_arguments_are_tolerated(self):
        steps = iter([{"tool": "read_logs", "args": "dialer_slow"}, {"tool": "give_up", "args": None}])
        run = investigate("dialer", "", lambda prompt: (next(steps), {}))
        self.assertEqual([step["tool"] for step in run["trace"]][:2], ["read_logs", "give_up"])

    def test_playbook_takes_over_when_the_model_cannot_fix(self):
        wrong = "def normalize_phone(raw):\n    return raw\n"
        steps = iter([{"tool": "test_fix", "args": {"hypothesis": "Leave it", "code": wrong}}, {"tool": "give_up"}])
        run = investigate("whatsapp", "", lambda prompt: (next(steps), {}))
        self.assertEqual(run["driver"], "model, then playbook")
        self.assertTrue(all(check["passed"] for check in run["attempts"][-1]["checks"]))

    def test_model_failure_hands_over_to_the_playbook(self):
        def broken(prompt):
            raise OSError("rate limited")
        run = investigate("collection", "", broken)
        self.assertEqual(run["driver"], "model, then playbook")
        self.assertTrue(all(check["passed"] for check in run["attempts"][-1]["checks"]))


class HumanInTheLoop(Fresh):
    def test_plain_reply_answers_the_open_question_and_is_not_asked_again(self):
        case = self.workflow.create(ALEX, "", "product")
        self.assertEqual(case["questions"][0]["field"], "problem")
        case = self.action(case, "message", text="Writing call notes after every conversation takes too long")
        self.assertIn("problem", case["facts"])
        self.assertNotIn("problem", [question["field"] for question in case["questions"]])

    def test_assumptions_are_challenged(self):
        case = self.workflow.create(ALEX, "", "product")
        self.assertEqual({item["id"] for item in case["challenges"]}, {"solution-first", "vague-productivity"})

    def test_correction_reroutes_and_is_learned(self):
        title = "Supervisors cannot see the coaching notes panel"
        case = self.workflow.create(ALEX, title)
        with self.assertRaises(Forbidden):
            self.action(case, "correct", kind="Operational issue", text="It is a permission setting.")
        case = self.action(case, "correct", SAM, kind="Operational issue", text="This is a permission setting.")
        self.assertEqual(case["classification"]["kind"], "Operational issue")
        self.assertEqual(case["status"], "Escalated")
        again = self.workflow.create(ALEX, "Supervisors cannot see the coaching notes panel on Fridays")
        self.assertEqual(again["classification"]["kind"], "Operational issue")
        self.assertIn("Learned from a reviewed correction", again["classification"]["reason"])

    def test_lead_can_send_a_prd_back_without_losing_the_first_revision(self):
        case = self.workflow.create(ALEX, "", "product")
        case = self.action(case, "message", text="Problem: notes are slow; Users: collections agents; Target: 60 seconds")
        case = self.action(case, "revise", SAM, text="Say how suggestions are reviewed.")
        self.assertEqual(case["status"], "Needs details")
        case = self.action(case, "message", text="Agents edit and confirm every suggestion before saving")
        self.assertEqual([prd["version"] for prd in case["prds"]], [1, 2])
        self.assertEqual(case["status"], "Awaiting approval")

    def test_correction_cannot_bypass_an_open_conflict(self):
        case = self.workflow.create(ALEX, "", "conflict")
        case = self.action(case, "message", text="Visibility: all agents")
        case = self.action(case, "message", text="Visibility: managers only")
        with self.assertRaises(ValueError):
            self.action(case, "correct", SAM, kind="Enhancement", text="This already exists.")

    def test_insights_count_outcomes(self):
        case = self.workflow.create(ALEX, "", "collection")
        case = self.action(case, "message", text="Date: 2026-06-15; Expected: ledger shows 700")
        data = metrics.summarize([case], {case["id"]: self.store.history(case["id"])})
        self.assertEqual(data["tiles"]["fixes_drafted"], 1)
        self.assertEqual(data["quality"]["fix_attempts_passing"], 1)


def planner(**answer):
    base = {"kind": "Operational issue", "reason": "Model view.", "tool": "none", "claims": {}, "questions": []}
    return lambda prompt: ({**base, **answer}, {}) if "intake planner" in prompt[0] else None


class ModelAuthority(Fresh):
    def test_model_cannot_overrule_a_matching_rule(self):
        self.workflow.provider = planner()
        case = self.workflow.create(ALEX, "The collection dashboard is showing incorrect numbers.")
        self.assertEqual(case["classification"]["kind"], "Bug")
        self.assertIn("Operational issue", case["telemetry"][0]["disagreement"])

    def test_model_fills_the_gap_but_does_not_escalate_on_its_own(self):
        self.workflow.provider = planner()
        case = self.workflow.create(ALEX, "Since Monday the login page keeps spinning.")
        self.assertEqual(case["classification"]["kind"], "Operational issue")
        self.assertEqual(case["status"], "Needs details")

    def test_a_stated_fact_replaces_a_model_guess_without_a_conflict(self):
        self.workflow.provider = planner(claims={"actual": "not receiving WhatsApp messages"})
        case = self.workflow.create(ALEX, "Customers are not receiving WhatsApp messages.")
        self.workflow.provider = lambda prompt: None
        case = self.action(case, "message", text="Date: 2026-06-15; Actual: nothing arrives on the phone")
        self.assertEqual(case["conflicts"], [])
        self.assertEqual(case["facts"]["actual"]["value"], "nothing arrives on the phone")


class HttpApi(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.server = CloseloopServer(("127.0.0.1", 0), Store(Path(self.temp.name) / "closeloop.db"), demo=True)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def call(self, path, body=None, cookie="", headers=None):
        request = urllib.request.Request(self.base + path, None if body is None else json.dumps(body).encode(),
                                         {"Content-Type": "application/json", "Cookie": cookie, **(headers or {})})
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return response.status, json.loads(response.read()), response.headers.get("Set-Cookie", "").split(";")[0]
        except urllib.error.HTTPError as error:
            with error:
                return error.code, json.loads(error.read()), ""

    def login(self, user):
        return self.call("/api/session", {"user": user, "password": "closeloop-demo"})[2]

    def test_access_control_over_http(self):
        self.assertEqual(self.call("/api/cases")[0], 401)
        self.assertEqual(self.call("/api/session", {"user": "sam", "password": "wrong"})[0], 401)
        alex, sam = self.login("alex"), self.login("sam")
        status, detail, _ = self.call("/api/cases", {"text": "We need an option to download reports."}, alex)
        self.assertEqual(status, 201)
        self.assertEqual(self.call("/api/metrics", cookie=alex)[0], 403)
        self.assertEqual(self.call("/api/metrics", cookie=sam)[0], 200)
        self.assertEqual(self.call("/api/knowledge", cookie=alex)[0], 200)
        case = detail["case"]
        path = f"/api/cases/{case['id']}/approve"
        self.assertEqual(self.call(path, {"version": case["version"], "prd": 1}, alex)[0], 403)
        self.assertEqual(self.call(path, {"version": 99, "prd": 1}, sam)[0], 409)
        self.assertEqual(self.call("/api/cases", {"text": "x"}, alex, {"Origin": "http://evil.example"})[0], 403)


class FreeProviders(unittest.TestCase):
    def test_no_configuration_means_offline(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(llm.model_request(("", {})))

    def test_hosted_free_tiers_need_a_key_and_local_does_not(self):
        with mock.patch.dict(os.environ, {"CLOSELOOP_PROVIDER": "groq"}, clear=True):
            self.assertIsNone(llm.settings())
        with mock.patch.dict(os.environ, {"CLOSELOOP_PROVIDER": "ollama"}, clear=True):
            self.assertIn("127.0.0.1", llm.settings()["url"])

    def test_chat_completions_round_trip_with_fenced_json(self):
        reply = {"choices": [{"message": {"content": "Sure.\n```json\n{\"ok\": true}\n```"}}], "usage": {"total_tokens": 7}}

        class Fake(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                raw = json.dumps(reply).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with mock.patch.dict(os.environ, {"CLOSELOOP_MODEL_URL": f"http://127.0.0.1:{server.server_port}/v1"}, clear=True):
            answer, usage = llm.model_request(("instruction", {}))
        self.assertEqual((answer, usage["total_tokens"]), ({"ok": True}, 7))

    def test_short_rate_limit_is_waited_out_and_a_long_one_is_not(self):
        waits = ["1", "600"]

        class Fake(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                raw = json.dumps({"choices": [{"message": {"content": "{\"ok\": true}"}}]}).encode()
                if waits and (waits[0] == "1" or self.path == "/long"):
                    self.send_response(429)
                    self.send_header("Retry-After", waits.pop(0))
                    raw = b"{}"
                else:
                    self.send_response(200)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_port}"
        with mock.patch.object(llm.time, "sleep") as sleep:
            with mock.patch.dict(os.environ, {"CLOSELOOP_MODEL_URL": base + "/short"}, clear=True):
                self.assertEqual(llm.model_request(("instruction", {}))[0], {"ok": True})
            with mock.patch.dict(os.environ, {"CLOSELOOP_MODEL_URL": base + "/long"}, clear=True):
                with self.assertRaises(urllib.error.HTTPError):
                    llm.model_request(("instruction", {}))
        sleep.assert_called_once_with(1.5)

    def test_rejected_json_mode_is_retried_without_it(self):
        seen = []

        class Fake(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                seen.append("response_format" in body)
                if "response_format" in body:
                    status, reply = 400, {"error": {"code": "json_validate_failed"}}
                else:
                    status, reply = 200, {"choices": [{"message": {"content": "{\"ok\": true}"}}]}
                raw = json.dumps(reply).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with mock.patch.dict(os.environ, {"CLOSELOOP_MODEL_URL": f"http://127.0.0.1:{server.server_port}/v1"}, clear=True):
            answer, _ = llm.model_request(("instruction", {}))
        self.assertEqual((answer, seen), ({"ok": True}, [True, False]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
