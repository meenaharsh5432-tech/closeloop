"""Case ownership, artifact revisions, authorization and recovery."""

import re
import subprocess
import time
import uuid

from .reasoning import FIELDS, PRODUCT, analyze, duplicate, model_request
from .store import ConflictError, timestamp
from .tools import POLICY, draft_review, inspect_call_policy, investigate


SCENARIOS = {
    "collection": ("The collection dashboard is showing incorrect numbers.", "Reconcile a dashboard total against the ledger."),
    "product": ("We need AI to improve agent productivity.", "Turn an open-ended request into a reviewed pilot."),
    "policy": ("The system is not allowing agents to call customers after 7 PM. Please fix this.", "Investigate an apparent regression against policy."),
    "conflict": ("We need an option to download reports.", "Capture conflicting stakeholder requirements."),
    "refund": ("The collection dashboard is showing incorrect net totals after partial refunds.", "Revise a hypothesis after tests fail, then escalate."),
}

QUESTIONS = {
    "problem": "What recurring task or business problem should this change address?",
    "audience": "Which users experience this problem, and where in their workflow?",
    "outcome": "What measurable improvement would make the first release successful?",
    "baseline": "What is the current baseline for that measure?",
    "metric": "Which screen, metric, or workflow is affected?",
    "period": "What date or time window should we investigate?",
    "expected": "What result should appear, and what source confirms it?",
    "actual": "What appears now? Include an example or a reproducible sequence if you have one.",
    "scope": "Which environment, users, or records are affected?",
}

WAITING = {
    "Needs details": ("requester", "Provide the missing case details."),
    "Needs decision": ("lead", "Resolve the stakeholder conflict and record the rationale."),
    "Awaiting approval": ("lead", "Review the current PRD revision."),
    "Fix ready for review": ("engineer", "Review the tested sandbox patch."),
    "In delivery": ("engineer", "Update task progress or report a dependency."),
    "Escalated": ("engineer", "Review the evidence and take ownership."),
    "Awaiting validation": ("requester", "Verify the outcome against the original request."),
    "Reopened": ("engineer", "Investigate the failed validation using the retained evidence."),
}


class Forbidden(ValueError):
    pass


class NotFound(ValueError):
    pass


def canonical(value):
    value = re.sub(r"[^a-z0-9 ]", "", value.lower()).strip()
    return {"only managers": "managers only", "only team leads": "team leads only",
            "on demand download": "manual download", "ondemand download": "manual download"}.get(value, value)


class Workflow:
    def __init__(self, store, provider=model_request, sandbox_runner=investigate, reminder_seconds=86400):
        self.store = store
        self.provider = provider
        self.sandbox_runner = sandbox_runner
        self.reminder_seconds = reminder_seconds

    def get(self, case_id, actor):
        case = self.store.get(case_id)
        if not case or (actor["role"] == "requester" and case["owner"] != actor["id"]):
            raise NotFound("Request not found.")
        return case

    def list(self, actor):
        return self.store.list(actor["id"] if actor["role"] == "requester" else None)

    def create(self, actor, content, scenario=None):
        if scenario:
            if scenario not in SCENARIOS:
                raise ValueError("Unknown demonstration scenario.")
            content = SCENARIOS[scenario][0]
        content = self.text(content)
        case = {"id": "RL-" + uuid.uuid4().hex[:8].upper(), "version": 0, "title": content.splitlines()[0][:140],
                "created": timestamp(), "owner": actor["id"], "scenario": scenario, "status": "Needs details",
                "facts": {}, "conflicts": [], "messages": [], "questions": [], "asked": {}, "classification": None,
                "decisions": [], "references": [], "prds": [], "tickets": [], "investigations": [],
                "review": None, "approval": None, "duplicate": None, "escalation": None, "validation": [],
                "followups": [], "feedback": [], "telemetry": []}
        events = [(actor["id"], "request.created", {"title": case["title"], "scenario": scenario})]
        self.process(case, actor, content, events)
        return self.commit(case, events)

    @staticmethod
    def text(content, limit=3500):
        if not isinstance(content, str) or not content.strip() or len(content) > limit:
            raise ValueError(f"Enter a message between 1 and {limit} characters.")
        return content.strip()

    @staticmethod
    def message(case, content, actor):
        case["messages"].append({"id": uuid.uuid4().hex[:10], "name": actor["name"], "role": actor["role"],
                                 "actor": actor["id"], "text": content, "time": timestamp()})
        return case["messages"][-1]["id"]

    def bot(self, case, content):
        self.message(case, content, {"id": "relay", "name": "Relay", "role": "agent"})

    def commit(self, case, events):
        current = case.get("followup")
        waiting = WAITING.get(case["status"])
        if not waiting:
            case["followup"] = None
        elif not current or current["stage"] != case["status"]:
            role, note = waiting
            case["followup"] = {"stage": case["status"], "role": role, "note": note,
                                "due": timestamp(time.time() + self.reminder_seconds), "count": 0}
        return self.store.save(case, events)

    @staticmethod
    def classification(case, kind, reason, events, actor="relay"):
        new = {"kind": kind, "reason": reason}
        previous = case["classification"]
        if previous != new:
            case["classification"] = new
            entry = {**new, "previous": previous["kind"] if previous else None, "time": timestamp()}
            case["decisions"].append(entry)
            events.append((actor, "classification.changed", entry))

    def record_claims(self, case, claims, actor, message, events):
        for field, value in claims.items():
            old = case["facts"].get(field)
            item = {"value": value, "actor": actor["id"], "message": message}
            if not old:
                case["facts"][field] = item
                events.append((actor["id"], "fact.recorded", {"field": field, **item}))
                continue
            if canonical(old["value"]) == canonical(value):
                continue
            pending = next((c for c in case["conflicts"] if c["field"] == field and not c.get("resolution")), None)
            if pending is None:
                pending = {"id": uuid.uuid4().hex[:8], "field": field, "options": [old], "resolution": None}
                case["conflicts"].append(pending)
            if all(canonical(option["value"]) != canonical(value) for option in pending["options"]):
                pending["options"].append(item)
                events.append((actor["id"], "conflict.recorded", {"field": field, "options": pending["options"]}))

    def questions(self, case, fields, proposed):
        open_fields = set(fields) - case["facts"].keys()
        suggestions = {q["field"]: q["text"] for q in proposed if q["field"] in open_fields}
        selected = list(suggestions)
        selected.extend(field for field in fields if field in open_fields and field not in selected)
        selected = selected[:2]
        questions = []
        asked = case.setdefault("asked", {})
        newly_asked = []
        for field in selected:
            existing = asked.get(field)
            text = existing or suggestions.get(field) or QUESTIONS[field]
            if field == "expected" and case["facts"].get("metric", {}).get("value") == "Daily collection total":
                text = existing or "Which total does Finance expect for that date, and which ledger or export confirms it?"
            questions.append({"field": field, "text": text})
            if not existing:
                asked[field] = text
                newly_asked.append(text)
        case["questions"] = questions
        if newly_asked:
            self.bot(case, "\n".join(newly_asked))
        case["status"] = "Needs details"
        return bool(questions)

    def process(self, case, actor, content, events):
        message = self.message(case, content, actor)
        events.append((actor["id"], "message.received", {"message": message}))
        previous = self.list(actor)
        reviewed = [entry for item in previous for entry in item["feedback"] if entry["status"] == "reviewed"]
        proposal, telemetry, sources = analyze(case, content, actor, reviewed, self.provider)
        case["telemetry"].append(telemetry)
        events.append(("relay", "planner.completed", telemetry))
        case["references"] = list({item["id"]: item for item in case["references"] + sources}.values())
        self.record_claims(case, proposal["claims"], actor, message, events)
        if case["version"] == 0 and not case["scenario"]:
            match = duplicate(case["title"], [c for c in previous if c["duplicate"] is None and c["status"] != "Closed"])
            if match:
                case["duplicate"] = match
                self.classification(case, "Duplicate", "A near-identical active request already owns this investigation.", events)
                case["status"] = "Linked duplicate"
                self.bot(case, f"This request is linked to {match['id']}. Follow that request for its decision and progress.")
                events.append(("relay", "duplicate.linked", match))
                return
        if proposal["tool"] == "policy" and not case["classification"]:
            self.classification(case, "Bug", "The reported failure initially suggests a regression. Policy evidence is pending.", events)
        frozen = case["status"] in {"Closed", "Linked duplicate", "Awaiting validation", "In delivery", "Fix ready for review", "Escalated", "Reopened"}
        if not frozen:
            self.classification(case, proposal["kind"], proposal["reason"], events)
        if any(not conflict["resolution"] for conflict in case["conflicts"]) and case["status"] not in {"Closed", "Linked duplicate"}:
            case["status"] = "Needs decision"
            case["questions"] = []
            case["approval"] = None
            self.bot(case, "I found conflicting requirements. The agreed values are still recorded. A product lead needs to choose a value and document the rationale.")
            return
        current_kind = case["classification"]["kind"]
        if frozen and not (current_kind in PRODUCT and case["status"] in {"In delivery", "Awaiting validation"}
                           and case["prds"][-1]["agreed"] != {field: item["value"] for field, item in case["facts"].items()}):
            return
        kind = current_kind
        if proposal["tool"] == "policy":
            self.policy(case, events)
        elif kind in PRODUCT:
            self.product(case, proposal["questions"], events)
        elif kind == "Bug":
            self.bug(case, proposal["tool"], proposal["questions"], events)
        elif kind == "Operational issue":
            self.escalate(case, "An operations owner needs to verify the setting or policy. No matching sandbox integration is available.", events)
        else:
            self.questions(case, ["problem", "actual", "expected"], proposal["questions"])

    def policy(self, case, events):
        evidence = inspect_call_policy()
        case["references"] = list({item["id"]: item for item in [*case["references"], POLICY]}.values())
        if case.get("policy") != evidence:
            case["policy"] = evidence
            events.append(("relay", "tool.policy_verified", evidence))
        case["questions"] = []
        case["status"] = "Awaiting validation"
        before, at = (row["time"] for row in evidence["probe"])
        self.bot(case, f"{POLICY['id']} v{POLICY['version']} sets a {at} local cutoff. The sandbox allows calls at {before} and blocks them at {at}. The policy owner can review a requested exception. Please confirm whether this explains the behavior you observed.")

    def bug(self, case, tool, questions, events):
        fields = ["period", "expected"] if tool == "collections" else ["metric", "actual", "expected", "scope"]
        if self.questions(case, fields, questions):
            return
        if tool != "collections":
            self.escalate(case, "No authorized integration matches this workflow. Use the reported behavior and scope to reproduce it with an engineer.", events)
            return
        fixture = "refund" if case["scenario"] == "refund" or re.search(r"refund", case["title"], re.I) else "collection"
        expected = case["facts"]["expected"]["value"]
        amount = 550 if fixture == "refund" else 700
        if ("2026-06-15" not in case["facts"]["period"]["value"] or
                not re.search(rf"(?<![\d,]){amount}(?![\d,])", expected)):
            self.escalate(case, f"The reported date or total falls outside the matching sandbox case (2026-06-15, {amount}). Preserve the requester’s values and reproduce against the correct ledger.", events)
            return
        if case["investigations"]:
            case["status"] = "Fix ready for review" if case["review"] else "Escalated"
            return
        try:
            result = self.sandbox_runner(fixture)
        except (OSError, ValueError, RuntimeError) as error:
            self.escalate(case, f"The sandbox investigation could not finish ({type(error).__name__}). Retry after checking the runner.", events)
            return
        case["investigations"].append(result)
        for item in result["evidence"]:
            events.append(("relay", "tool.read", {"tool": item["tool"], "summary": item["summary"]}))
        for attempt in result["attempts"]:
            events.append(("relay", "candidate.tested", {"sha256": attempt["sha256"], "checks": attempt["checks"],
                                                         "error": attempt.get("error")}))
        last = result["attempts"][-1]
        if last["checks"] and all(check["passed"] for check in last["checks"]):
            try:
                refs = draft_review(self.store.path.parent / "reviews", case["id"], last)
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                self.escalate(case, f"The candidate passed tests, but the local Git review could not be created ({type(error).__name__}). The tested diff and digest are in Evidence.", events)
                return
            case["review"] = {"status": "Draft", "sha256": last["sha256"], "diff": last["diff"],
                              "title": "Use settlement date for daily collection totals", "checks": last["checks"], **refs}
            case["status"] = "Fix ready for review"
            events.append(("relay", "review.drafted", {"sha256": last["sha256"], **refs}))
            self.bot(case, "The sandbox reproduced the discrepancy. The query used the creation date. I tested a settlement-date patch and opened a local change review with the diff and passing checks.")
        else:
            baseline = result["evidence"][1]["data"]["response"]["amount"]
            failed = next((check for check in last["checks"] if not check["passed"]), None)
            if failed:
                reason = (f"The sandbox returned {baseline}. The revised date hypothesis still returns {failed['actual']} "
                          f"against {failed['expected']} on {failed['name']}. Inspect payment-state handling for partial refunds with Finance.")
            else:
                reason = "The sandbox runner could not verify either candidate. Inspect the runner errors before retrying."
            self.escalate(case, reason, events)

    def product(self, case, questions, events):
        if self.questions(case, ["problem", "audience", "outcome"], questions):
            return
        values = {field: item["value"] for field, item in case["facts"].items()}
        current = case["prds"][-1] if case["prds"] else None
        if current and current["agreed"] == values and case["approval"]:
            case["status"] = "In delivery"
            return
        if not current or current["agreed"] != values:
            workflow = values.get("interface", "the reported workflow")
            productivity = "productivity" in case["title"].lower() or "wrap-up" in values["problem"].lower()
            prd = {"version": len(case["prds"]) + 1, "created": timestamp(), "title": case["title"], "agreed": values,
                   "proposal": values.get("proposal") or ("Pilot agent-reviewed wrap-up suggestions behind a feature flag." if productivity
                                  else f"Pilot a small change to {workflow} with the affected users."),
                   "alternatives": (["Improve the existing templates and measure the effect.", "Test draft suggestions with agent review."]
                                    if productivity else ["Improve the existing workflow with presets or templates.",
                                                          "Pilot a dedicated capability for this use case."]),
                   "dependencies": [item["id"] + " - " + item["summary"] for item in case["references"]
                                    if item["id"] in {"PROD-21", "PRD-06"}],
                   "edges": ["Empty or incomplete input", "A user without access", "An unavailable dependency and manual recovery"],
                   "unknowns": [note for field, note in [("baseline", "Measure baseline before the pilot."),
                                                        ("constraint", "Confirm data handling and rollout constraints.")]
                                if field not in values],
                   "acceptance": [f"A user in {values['audience']} can complete a representative task addressing the stated problem.",
                                  "An unauthorized user cannot use the capability, and normal work can continue when it is unavailable.",
                                  "Compare the measured pilot outcome with the recorded target and baseline."],
                   "decisions": [conflict["resolution"] for conflict in case["conflicts"] if conflict["resolution"]]}
            if values.get("visibility"):
                prd["acceptance"].append(f"Verify report visibility matches the agreed audience ({values['visibility']}).")
            if values.get("constraint"):
                prd["acceptance"].append(f"Verify the pilot meets this constraint ({values['constraint']}).")
            case["prds"].append(prd)
            case["approval"] = None
            events.append(("relay", "prd.revised", {"version": prd["version"], "fields": sorted(values)}))
            self.bot(case, f"PRD v{prd['version']} is ready for review. It records the agreed outcomes, alternatives, acceptance criteria and open questions.")
        case["status"] = "Awaiting approval"

    def escalate(self, case, reason, events):
        case["questions"] = []
        case["status"] = "Escalated"
        case["escalation"] = {"owner": "Engineering", "reason": reason, "time": timestamp()}
        if not any(ticket["kind"] == "investigation" and ticket["status"] != "Done" for ticket in case["tickets"]):
            self.ticket(case, "investigation", "Continue investigation", reason, "Engineering")
        events.append(("relay", "case.escalated", case["escalation"]))
        self.bot(case, reason)

    @staticmethod
    def ticket(case, kind, title, detail, owner, version=None):
        case["tickets"].append({"id": f"{case['id']}-T{len(case['tickets']) + 1}", "kind": kind, "title": title,
                                "detail": detail, "owner": owner, "status": "Ready", "blocker": "", "prd": version})

    @staticmethod
    def require(condition, message):
        if not condition:
            raise Forbidden(message)

    def act(self, case_id, actor, action, data):
        case = self.get(case_id, actor)
        if data.get("version") != case["version"]:
            raise ConflictError("This request changed in another session. Refresh before retrying.")
        role = actor["role"]
        events = []
        if action == "message":
            self.process(case, actor, self.text(data.get("text")), events)
        elif action == "resolve":
            self.require(role == "lead", "A product lead must resolve the conflict.")
            conflict = next((c for c in case["conflicts"] if c["id"] == data.get("conflict") and not c["resolution"]), None)
            choice = data.get("option")
            if not conflict or type(choice) is not int or not 0 <= choice < len(conflict["options"]):
                raise ValueError("Choose an open conflict and a valid option.")
            selected = conflict["options"][choice]
            conflict["resolution"] = {"field": conflict["field"], "chosen": selected["value"], "by": actor["id"],
                                      "reason": self.text(data.get("text"), 500)}
            case["facts"][conflict["field"]] = selected
            events.append((actor["id"], "conflict.resolved", conflict["resolution"]))
            if all(c["resolution"] for c in case["conflicts"]):
                if case["classification"]["kind"] in PRODUCT:
                    self.product(case, [], events)
                else:
                    self.escalate(case, "The conflict is resolved. Reproduce the issue with the agreed scope before changing the system.", events)
        elif action == "approve":
            self.require(role == "lead", "A product lead must approve the PRD.")
            if case["status"] != "Awaiting approval" or case["prds"][-1]["version"] != data.get("prd"):
                raise ConflictError("The current PRD is not available for approval.")
            prd = case["prds"][-1]
            case["approval"] = {"version": prd["version"], "by": actor["id"], "time": timestamp()}
            for ticket in case["tickets"]:
                if ticket["kind"] == "delivery":
                    ticket["status"] = "Superseded"
            self.ticket(case, "delivery", "Build the approved pilot", prd["proposal"] + " " + " ".join(prd["acceptance"]), "Engineering", prd["version"])
            self.ticket(case, "delivery", "Measure and verify pilot outcomes", prd["agreed"]["outcome"] + ". " + " ".join(prd["unknowns"]), "Engineering", prd["version"])
            case["status"] = "In delivery"
            events.append((actor["id"], "prd.approved", case["approval"]))
            self.bot(case, f"PRD v{prd['version']} was approved. Two delivery tasks are ready for Engineering.")
        elif action == "review":
            self.require(role == "engineer", "An engineer must review the patch.")
            review = case["review"]
            if case["status"] != "Fix ready for review" or not review or data.get("sha256") != review["sha256"]:
                raise ConflictError("The current patch is not available for review.")
            note = self.text(data.get("text"), 500)
            review.update(status="Accepted" if data.get("accept") is True else "Changes requested", reviewer=actor["id"], note=note)
            events.append((actor["id"], "patch.reviewed", {"sha256": review["sha256"], "status": review["status"], "note": note}))
            if data.get("accept") is True:
                case["status"] = "Awaiting validation"
                self.bot(case, "Engineering accepted the verified sandbox candidate. Compare the candidate result with the Finance total and confirm the outcome.")
            else:
                self.escalate(case, "Engineering requested changes to the patch. " + note, events)
        elif action == "ticket":
            self.require(role == "engineer", "An engineer must update delivery tasks.")
            ticket = next((item for item in case["tickets"] if item["id"] == data.get("ticket")), None)
            allowed = {"Ready", "In progress", "Blocked", "Done"}
            if not ticket or ticket["status"] == "Superseded" or data.get("status") not in allowed or case["status"] not in {"In delivery", "Escalated", "Reopened"}:
                raise ValueError("Choose an active task and a valid status.")
            blocker = self.text(data.get("text"), 500) if data["status"] == "Blocked" else ""
            ticket.update(status=data["status"], blocker=blocker)
            events.append((actor["id"], "ticket.updated", {"id": ticket["id"], "status": ticket["status"], "blocker": blocker}))
            task_set = [t for t in case["tickets"] if t["status"] != "Superseded"]
            if all(t["status"] == "Done" for t in task_set):
                case["status"] = "Awaiting validation"
                self.bot(case, "Engineering has completed the current tasks. Please check the delivered outcome against the original request.")
            elif blocker:
                self.bot(case, f"{ticket['title']} is blocked. {blocker}")
        elif action == "validate":
            self.require(actor["id"] == case["owner"], "The original requester must verify the outcome.")
            if case["status"] != "Awaiting validation" or type(data.get("accept")) is not bool:
                raise ValueError("This request is not ready for validation.")
            validation = {"accept": data["accept"], "text": self.text(data.get("text"), 500), "by": actor["id"], "time": timestamp()}
            case["validation"].append(validation)
            case["status"] = "Closed" if validation["accept"] else "Reopened"
            events.append((actor["id"], "outcome.validated", validation))
            if not validation["accept"]:
                self.ticket(case, "investigation", "Investigate failed outcome validation", validation["text"], "Engineering")
                self.bot(case, "I reopened the request and attached the validation evidence to a new investigation task.")
        elif action == "feedback":
            note = self.text(data.get("text"), 500)
            entry = {"id": "FB-" + uuid.uuid4().hex[:8], "title": case["title"], "summary": note,
                     "version": "1", "status": "reviewed" if role == "lead" else "pending"}
            case["feedback"].append(entry)
            events.append((actor["id"], "feedback.recorded", entry))
        elif action == "review_feedback":
            self.require(role == "lead", "A product lead must review feedback before it enters retrieval.")
            entry = next((item for item in case["feedback"] if item["id"] == data.get("feedback") and item["status"] == "pending"), None)
            if not entry:
                raise ValueError("Choose pending feedback.")
            entry["status"] = "reviewed"
            events.append((actor["id"], "feedback.published", entry))
        else:
            raise NotFound("Unknown action.")
        return self.commit(case, events)

    def tick(self, now=None):
        now = time.time() if now is None else now
        for case in self.store.list():
            pending = case.get("followup")
            if not pending or pending["count"] >= 3 or pending["due"] > timestamp(now):
                continue
            note = pending["note"]
            blockers = [item["blocker"] for item in case["tickets"] if item["status"] == "Blocked"]
            if blockers:
                note += " Reported blockers: " + "; ".join(blockers)
            reminder = {"to": case["owner"] if pending["role"] == "requester" else pending["role"],
                        "note": note, "time": timestamp(now)}
            pending.update(due=timestamp(now + self.reminder_seconds), count=pending["count"] + 1)
            case["followups"].append(reminder)
            self.bot(case, f"Follow-up for {reminder['to']}. {note}")
            try:
                self.commit(case, [("relay", "followup.sent", reminder)])
            except ConflictError:
                continue
