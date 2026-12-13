"""Behavioral evaluations against the same workflow and fixtures used by the app."""

import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from closeloop.store import ConflictError, Store
from closeloop.workflow import Forbidden, NotFound, Workflow


ALEX = {"id": "alex", "name": "Alex Rao", "role": "requester"}
MIRA = {"id": "mira", "name": "Mira Chen", "role": "stakeholder"}
SAM = {"id": "sam", "name": "Sam Torres", "role": "lead"}
DEV = {"id": "dev", "name": "Dev Patel", "role": "engineer"}
PRODUCT_REPLY = ("Problem: agents spend too long writing wrap-up notes; Users: collections agents; "
                 "Baseline: 90 seconds median; Target: reduce median wrap-up time to 60 seconds; "
                 "Constraint: agents must review all suggestions before saving")


def offline_provider(prompt):
    return None


class WorkflowEvaluation(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "closeloop.db"
        self.store = Store(self.path)
        self.workflow = Workflow(self.store, provider=offline_provider, reminder_seconds=60)

    def action(self, case, action, actor=ALEX, **data):
        return self.workflow.act(case["id"], actor, action, {"version": case["version"], **data})

    def reply(self, case, text, actor=ALEX):
        return self.action(case, "message", actor, text=text)

    def product(self):
        case = self.workflow.create(ALEX, "", "product")
        self.assertEqual(case["status"], "Needs details")
        self.assertEqual(case["prds"], [])
        return self.reply(case, PRODUCT_REPLY)

    def test_ambiguous_bug_reproduced_tested_and_reviewed(self):
        case = self.workflow.create(ALEX, "", "collection")
        self.assertEqual(case["classification"]["kind"], "Bug")
        self.assertEqual({q["field"] for q in case["questions"]}, {"expected", "period"})
        case = self.reply(case, "The report is for 2026-06-15.")
        self.assertEqual([q["field"] for q in case["questions"]], ["expected"])
        case = self.reply(case, "Expected: Finance ledger shows 700")
        self.assertEqual(case["status"], "Fix ready for review")
        evidence = case["investigations"][0]
        self.assertEqual(evidence["evidence"][1]["data"]["response"]["amount"], 800)
        self.assertTrue(all(check["passed"] for check in case["review"]["checks"]))
        self.assertEqual(case["tickets"], [])
        review = case["review"]
        repo = self.path.parent / "reviews" / case["id"] / review["sha256"][:12]
        git_ref = subprocess.check_output(["git", "rev-parse", review["branch"]], cwd=repo, text=True).strip()
        self.assertEqual(git_ref, review["commit"])
        with self.assertRaises(Forbidden):
            self.action(case, "review", accept=True, sha256=review["sha256"], text="Approve")
        case = self.action(case, "review", DEV, accept=True, sha256=review["sha256"], text="Reproduced and verified the candidate.")
        case = self.action(case, "validate", accept=True, text="Reconciled the candidate to 700.")
        self.assertEqual(case["status"], "Closed")

    def test_ambiguous_product_request_approval_delivery_and_reopen(self):
        case = self.product()
        self.assertEqual(case["status"], "Awaiting approval")
        prd = case["prds"][0]
        self.assertEqual(prd["agreed"]["baseline"], "90 seconds median")
        self.assertEqual(prd["agreed"]["outcome"], "reduce median wrap-up time to 60 seconds")
        self.assertGreaterEqual(len(prd["alternatives"]), 2)
        self.assertTrue(prd["dependencies"])
        with self.assertRaises(Forbidden):
            self.action(case, "approve", prd=1)
        case = self.action(case, "approve", SAM, prd=1)
        self.assertEqual({ticket["prd"] for ticket in case["tickets"]}, {1})
        ticket = case["tickets"][0]["id"]
        case = self.action(case, "ticket", DEV, ticket=ticket, status="Blocked", text="Awaiting pilot feature flag.")
        self.assertIn("feature flag", case["tickets"][0]["blocker"])
        for task in case["tickets"]:
            case = self.action(case, "ticket", DEV, ticket=task["id"], status="Done")
        self.assertEqual(case["status"], "Awaiting validation")
        case = self.action(case, "validate", accept=False, text="Median stayed at 88 seconds.")
        self.assertEqual(case["status"], "Reopened")
        self.assertEqual(case["tickets"][-1]["kind"], "investigation")

    def test_policy_evidence_revises_initial_bug_classification(self):
        case = self.workflow.create(ALEX, "", "policy")
        self.assertEqual([entry["kind"] for entry in case["decisions"]], ["Bug", "Operational issue"])
        self.assertEqual(case["policy"]["policy"]["id"], "OPS-12")
        self.assertEqual([row["allowed"] for row in case["policy"]["probe"]], [True, False])
        self.assertEqual(case["review"], None)
        self.assertFalse(any(ref["status"] == "superseded" for ref in case["references"]))

    def test_conflict_preserves_revision_and_requires_lead_decision(self):
        case = self.workflow.create(ALEX, "", "conflict")
        case = self.reply(case, "Problem: reconciliation is manual; Users: finance analysts; Target: cut prep time to 10 minutes; Visibility: all agents")
        case = self.action(case, "approve", SAM, prd=1)
        case = self.reply(case, "Visibility: managers only", MIRA)
        self.assertEqual(case["status"], "Needs decision")
        self.assertIsNone(case["approval"])
        self.assertEqual(case["prds"][0]["agreed"]["visibility"], "all agents")
        conflict = case["conflicts"][0]
        self.assertEqual({option["actor"] for option in conflict["options"]}, {"alex", "mira"})
        with self.assertRaises(Forbidden):
            self.action(case, "resolve", MIRA, conflict=conflict["id"], option=1, text="Restrict access.")
        case = self.action(case, "resolve", SAM, conflict=conflict["id"], option=1, text="Restrict aggregate report access for the pilot.")
        self.assertEqual([doc["version"] for doc in case["prds"]], [1, 2])
        self.assertEqual(case["prds"][-1]["agreed"]["visibility"], "managers only")
        with self.assertRaises(ConflictError):
            self.action(case, "approve", SAM, prd=1)
        case = self.action(case, "approve", SAM, prd=2)
        self.assertTrue(all(ticket["status"] == "Superseded" for ticket in case["tickets"] if ticket["prd"] == 1))

    def test_failed_tests_retry_and_escalate_with_no_patch_review(self):
        case = self.workflow.create(ALEX, "", "refund")
        case = self.reply(case, "Date: 2026-06-15; expected: Finance net ledger shows 550")
        self.assertEqual(case["status"], "Escalated")
        self.assertIsNone(case["review"])
        attempts = case["investigations"][0]["attempts"]
        self.assertEqual(len(attempts), 2)
        self.assertNotEqual(attempts[0]["sha256"], attempts[1]["sha256"])
        self.assertEqual([attempt["checks"][0]["actual"] for attempt in attempts], [700, 700])
        self.assertIn("partial refunds", case["escalation"]["reason"])

    def test_unseen_complete_bug_uses_generic_handoff(self):
        case = self.workflow.create(ALEX, "Email confirmations are not receiving delivery acknowledgments.\nMetric: Delivery receipts\nActual: Missing receipt after one hour\nExpected: Delivered receipt within five minutes\nScope: Staging")
        self.assertEqual(case["status"], "Escalated")
        self.assertEqual(case["investigations"], [])

    def test_persistence_permissions_and_optimistic_concurrency(self):
        case = self.workflow.create(ALEX, "", "product")
        restarted = Workflow(Store(self.path), provider=offline_provider)
        self.assertEqual(restarted.get(case["id"], ALEX)["questions"], case["questions"])
        with self.assertRaises(NotFound):
            restarted.get(case["id"], {**ALEX, "id": "another-requester"})
        self.reply(case, "Users: collections agents")
        with self.assertRaises(ConflictError):
            self.reply(case, "Users: team leads")

    def test_followup_and_duplicate_link_persist(self):
        title = "The collection dashboard is showing incorrect numbers."
        original = self.workflow.create(ALEX, title)
        linked = self.workflow.create(ALEX, title)
        self.assertEqual(linked["duplicate"]["id"], original["id"])
        self.workflow.tick(time.time() + 70)
        self.workflow.tick(time.time() + 71)
        record = self.workflow.get(original["id"], ALEX)
        self.assertEqual(len(record["followups"]), 1)
        self.assertEqual(record["followups"][0]["to"], ALEX["id"])
        self.assertTrue(any(event["action"] == "followup.sent" for event in self.store.history(original["id"])))

    def test_invalid_model_output_falls_back_and_audits(self):
        self.workflow.provider = lambda _: ({"kind": "Close directly", "tool": "deploy"}, {})
        case = self.workflow.create(ALEX, "The collection dashboard is showing incorrect numbers.")
        self.assertEqual(case["status"], "Needs details")
        self.assertEqual(case["telemetry"][0]["mode"], "fallback")
        self.assertEqual(case["telemetry"][0]["error"], "ValueError")

    def test_plausible_model_error_cannot_bypass_policy_or_invent_claims(self):
        self.workflow.provider = lambda _: ({"kind": "Bug", "reason": "This looks like a regression.", "tool": "investigate",
                                             "claims": {"expected": "Calls permitted until 22:00"}, "questions": []}, {"total_tokens": 283})
        case = self.workflow.create(ALEX, "", "policy")
        self.assertEqual(case["classification"]["kind"], "Operational issue")
        self.assertNotIn("expected", case["facts"])
        self.assertEqual(case["telemetry"][0]["tokens"], 283)

    def test_report_outside_fixture_does_not_get_a_patch(self):
        case = self.workflow.create(ALEX, "", "collection")
        case = self.reply(case, "Date: 2026-06-16; Expected: ledger shows 900")
        self.assertEqual(case["status"], "Escalated")
        self.assertIsNone(case["review"])
        self.assertEqual(case["investigations"], [])

    def test_human_feedback_is_retrievable_after_review(self):
        case = self.workflow.create(ALEX, "Dashboard reconciliation numbers look wrong.")
        case = self.action(case, "feedback", text="Dashboard reconciliation requires a settlement ledger.")
        pending = self.workflow.create(ALEX, "Dashboard reconciliation discrepancy for coastal region.")
        self.assertFalse(any(ref["id"].startswith("FB-") for ref in pending["references"]))
        fixed = self.action(case, "review_feedback", SAM, feedback=case["feedback"][0]["id"])
        self.assertEqual(fixed["feedback"][0]["status"], "reviewed")
        next_case = self.workflow.create(ALEX, "Dashboard reconciliation discrepancy for overseas region.")
        self.assertTrue(any(ref["id"].startswith("FB-") for ref in next_case["references"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
