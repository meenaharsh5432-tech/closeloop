"""Case ownership, artifact revisions, authorization and recovery."""

import re
import subprocess
import time
import uuid

from .agent import investigate
from .reasoning import (FIELDS, KINDS, PRODUCT, analyze, challenge, duplicate, match_scenario, model_request,
                        similarity)
from .store import ConflictError, timestamp
from .tools import POLICY, draft_review, inspect_call_policy


SCENARIOS = {
    "collection": ("The collection dashboard is showing incorrect numbers.", "Reconcile a dashboard total against the ledger."),
    "product": ("We need AI to improve agent productivity.", "Turn an open-ended request into a reviewed pilot."),
    "policy": ("The system is not allowing agents to call customers after 7 PM. Please fix this.", "Investigate an apparent regression against policy."),
    "conflict": ("We need an option to download reports.", "Capture conflicting stakeholder requirements."),
    "refund": ("The collection dashboard is showing incorrect net totals after partial refunds.", "Revise a hypothesis after tests fail, then escalate."),
    "whatsapp": ("Customers are not receiving WhatsApp messages.", "Trace provider errors to a phone formatting bug."),
    "dialer": ("The dialer is very slow.", "Measure a slow queue and remove the extra queries."),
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
    "clarification": "What should change in the proposal?",
    "impact": "What does this problem cost today, in time, money or missed customers?",
    "constraint": "What must the solution never do?",
}

# A bug that a sample service can reproduce needs only these facts before investigation.
NEEDS = {"collection": ["period", "expected"], "refund": ["period", "expected"],
         "whatsapp": ["period", "actual"], "dialer": ["period", "actual"], None: ["metric", "actual", "expected", "scope"]}

# Follow-up wording that depends on what is being investigated or defined.
CONTEXT_QUESTIONS = {
    ("collection", "expected"): "Which total does Finance expect for that date, and which ledger or export confirms it?",
    ("refund", "expected"): "Which net total does Finance expect after refunds, and which ledger confirms it?",
    ("whatsapp", "period"): "On which date did customers miss the WhatsApp messages?",
    ("whatsapp", "actual"): "What happens to a missed message: an error, stuck on sent, or nothing at all?",
    ("dialer", "period"): "On which date was the dialer slow?",
    ("dialer", "actual"): "Which dialer action is slow, and roughly how many seconds does it take?",
    ("Report export", "audience"): "Who needs this report outside the screen, and what do they do with it afterwards?",
    ("Report export", "outcome"): "What would a good export save, for example minutes of preparation per report?",
    ("productivity", "problem"): "Which specific agent task takes the most time today?",
    ("productivity", "outcome"): "Which number should improve, and to what target?",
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
        case = {"id": "CL-" + uuid.uuid4().hex[:8].upper(), "version": 0, "title": content.splitlines()[0][:140],
                "created": timestamp(), "owner": actor["id"], "scenario": scenario, "status": "Needs details",
                "facts": {}, "conflicts": [], "messages": [], "questions": [], "asked": {}, "classification": None,
                "decisions": [], "references": [], "prds": [], "tickets": [], "investigations": [],
                "review": None, "approval": None, "duplicate": None, "escalation": None, "validation": [],
                "followups": [], "feedback": [], "telemetry": [], "challenges": [], "corrected": None}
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
        self.message(case, content, {"id": "closeloop", "name": "Closeloop", "role": "agent"})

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
    def classification(case, kind, reason, events, actor="closeloop"):
        new = {"kind": kind, "reason": reason}
        previous = case["classification"]
        if previous != new:
            case["classification"] = new
            entry = {**new, "previous": previous["kind"] if previous else None, "time": timestamp()}
            case["decisions"].append(entry)
            events.append((actor, "classification.changed", entry))

    def record_claims(self, case, claims, actor, message, events, inferred=frozenset()):
        for field, value in claims.items():
            old = case["facts"].get(field)
            item = {"value": value, "actor": actor["id"], "message": message}
            if field in inferred:
                item["inferred"] = True
            if not old:
                case["facts"][field] = item
                events.append((actor["id"], "fact.recorded", {"field": field, **item}))
                continue
            if canonical(old["value"]) == canonical(value):
                continue
            # A model's guess is not an agreement. What a person states replaces it, unless a PRD already relies on it.
            if old.get("inferred") and field not in inferred and not any(field in prd["agreed"] for prd in case["prds"]):
                case["facts"][field] = item
                events.append((actor["id"], "fact.refined", {"field": field, "previous": old["value"], **item}))
                continue
            if field in inferred:
                continue
            pending = next((c for c in case["conflicts"] if c["field"] == field and not c.get("resolution")), None)
            if pending is None:
                pending = {"id": uuid.uuid4().hex[:8], "field": field, "options": [old], "resolution": None}
                case["conflicts"].append(pending)
            if all(canonical(option["value"]) != canonical(value) for option in pending["options"]):
                pending["options"].append(item)
                events.append((actor["id"], "conflict.recorded", {"field": field, "options": pending["options"]}))

    def questions(self, case, fields, proposed):
        open_fields = [field for field in fields if field not in case["facts"]]
        suggestions = {q["field"]: q["text"] for q in proposed if q["field"] in open_fields}
        selected = list(suggestions) + [field for field in open_fields if field not in suggestions]
        topic = self.topic(case)
        asked = case.setdefault("asked", {})
        questions, newly_asked = [], []
        for field in selected[:2]:
            existing = asked.get(field)
            text = existing or suggestions.get(field) or CONTEXT_QUESTIONS.get((topic, field)) or QUESTIONS[field]
            questions.append({"field": field, "text": text})
            if not existing:
                asked[field] = text
                newly_asked.append(text)
        case["questions"] = questions
        if newly_asked:
            self.bot(case, "\n".join(newly_asked))
        case["status"] = "Needs details"
        return bool(questions)

    @staticmethod
    def scenario_for(case):
        return case["scenario"] if case["scenario"] and case["scenario"] in NEEDS else match_scenario(case["title"])

    def topic(self, case):
        if case["classification"] and case["classification"]["kind"] in PRODUCT:
            if "productivity" in case["title"].lower():
                return "productivity"
            return case["facts"].get("interface", {}).get("value")
        return self.scenario_for(case)

    @staticmethod
    def implicit_answer(case, content, claims):
        """Treat a plain reply as the answer to the open question, so it is not asked again."""
        if set(claims) - {"interface", "metric"} or not case["questions"] or content.endswith("?"):
            return
        field = case["questions"][0]["field"]
        if re.fullmatch(r"(?:i (?:do not|don'?t) know|not sure|no idea)\W*", content, re.I):
            claims[field] = "Unknown (requester could not say)"
        elif len(content.split()) >= 3 or (field == "expected" and any(char.isdigit() for char in content)):
            claims[field] = content[:350].rstrip(".")

    def history_context(self, case, visible):
        """Lessons reviewed by a lead apply to everyone. Past requests appear only when the actor may see them."""
        reviewed = [entry for item in self.store.list() for entry in item["feedback"] if entry["status"] == "reviewed"]
        for item in visible:
            if item["id"] != case["id"] and item["status"] == "Closed" and similarity(item["title"], case["title"]) >= 0.35:
                note = item["validation"][-1]["text"] if item["validation"] else "Closed."
                reviewed.append({"id": item["id"], "title": item["title"], "version": "1", "status": "resolved",
                                 "summary": f"Previously resolved request. Verified outcome: {note}"})
        return reviewed

    def process(self, case, actor, content, events):
        message = self.message(case, content, actor)
        events.append((actor["id"], "message.received", {"message": message}))
        previous = self.list(actor)
        reviewed = self.history_context(case, previous)
        proposal, telemetry, sources = analyze(case, content, actor, reviewed, self.provider)
        case["telemetry"].append(telemetry)
        events.append(("closeloop", "planner.completed", telemetry))
        case["references"] = list({item["id"]: item for item in case["references"] + sources}.values())
        lesson = next((entry for entry in reversed(reviewed) if entry.get("correction")
                       and similarity(entry["title"], case["title"]) >= 0.6), None)
        if case["version"] == 0 and lesson and proposal["tool"] != "policy":
            proposal.update(kind=lesson["correction"], reason=f"Learned from a reviewed correction ({lesson['id']}): {lesson['summary']}")
            case["corrected"] = lesson["correction"]
        elif case["corrected"] and case["classification"]:
            proposal.update(kind=case["corrected"], reason=case["classification"]["reason"])
        if case["version"] == 0:
            found = [{"id": f"model-{i}", "text": text} for i, text in enumerate(proposal["challenges"])]
            case["challenges"] = found or challenge(content, proposal["kind"])
            if case["challenges"]:
                events.append(("closeloop", "assumptions.challenged", {"items": [c["text"] for c in case["challenges"]]}))
                self.bot(case, "Before going further, I want to test what this assumes.\n"
                         + "\n".join("• " + item["text"] for item in case["challenges"]))
        else:
            self.implicit_answer(case, content, proposal["claims"])
        self.record_claims(case, proposal["claims"], actor, message, events, proposal["inferred"])
        if case["version"] == 0 and not case["scenario"]:
            match = duplicate(case["title"], [c for c in previous if c["duplicate"] is None and c["status"] != "Closed"])
            if match:
                case["duplicate"] = match
                self.classification(case, "Duplicate", "A near-identical active request already owns this investigation.", events)
                case["status"] = "Linked duplicate"
                self.bot(case, f"This request is linked to {match['id']}. Follow that request for its decision and progress.")
                events.append(("closeloop", "duplicate.linked", match))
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
                           and case["prds"][-1]["agreed"] != self.agreed(case)):
            return
        kind = current_kind
        if proposal["tool"] == "policy":
            self.policy(case, events)
        elif kind in PRODUCT:
            self.product(case, proposal["questions"], events)
        elif kind == "Bug":
            self.bug(case, proposal["questions"], events)
        elif kind == "Operational issue":
            # A label that rests on the model alone is checked with the requester before anyone is pulled in.
            if proposal["source"] == "model" and self.questions(case, ["actual", "expected"], proposal["questions"]):
                return
            self.escalate(case, "An operations owner needs to verify the setting or policy. No matching sandbox integration is available.", events)
        else:
            self.questions(case, ["problem", "actual", "expected"], proposal["questions"])

    def policy(self, case, events):
        evidence = inspect_call_policy()
        case["references"] = list({item["id"]: item for item in [*case["references"], POLICY]}.values())
        if case.get("policy") != evidence:
            case["policy"] = evidence
            events.append(("closeloop", "tool.policy_verified", evidence))
        case["questions"] = []
        case["status"] = "Awaiting validation"
        before, at = (row["time"] for row in evidence["probe"])
        self.bot(case, f"{POLICY['id']} v{POLICY['version']} sets a {at} local cutoff. The sandbox allows calls at {before} and blocks them at {at}. The policy owner can review a requested exception. Please confirm whether this explains the behavior you observed.")

    def bug(self, case, questions, events):
        scenario = self.scenario_for(case)
        if self.questions(case, NEEDS[scenario], questions):
            return
        if scenario is None:
            self.escalate(case, "No authorized integration matches this workflow. Use the reported behavior and scope to reproduce it with an engineer.", events)
            return
        facts = {field: item["value"] for field, item in case["facts"].items()}
        amount = {"collection": 700, "refund": 550}.get(scenario)
        if ("2026-06-15" not in facts["period"]
                or (amount and not re.search(rf"(?<![\d,]){amount}(?![\d,])", facts["expected"]))):
            wanted = f", expected total {amount}" if amount else ""
            self.escalate(case, f"The report falls outside what the sample service can reproduce (date 2026-06-15{wanted}). The reported values are kept so an engineer can reproduce against the right data.", events)
            return
        if case["investigations"]:
            case["status"] = "Fix ready for review" if case["review"] else "Escalated"
            return
        report = " ".join([case["title"], *(f"{FIELDS[key]}: {value}." for key, value in facts.items())])
        try:
            result = self.sandbox_runner(scenario, report, self.provider)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            self.escalate(case, f"The sandbox investigation could not finish ({type(error).__name__}). Retry after checking the runner.", events)
            return
        case["investigations"].append(result)
        for step in result["trace"]:
            events.append(("closeloop", "tool." + step["tool"], {"summary": step["summary"], "why": step["thought"]}))
        attempts = result["attempts"]
        last = attempts[-1] if attempts else None
        if last and last["checks"] and all(check["passed"] for check in last["checks"]):
            try:
                refs = draft_review(self.store.path.parent / "reviews", case["id"], last)
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                self.escalate(case, f"The candidate passed tests, but the local Git review could not be created ({type(error).__name__}). The tested diff and digest are in Evidence.", events)
                return
            case["review"] = {"status": "Draft", "sha256": last["sha256"], "diff": last["diff"],
                              "title": last["hypothesis"], "checks": last["checks"], **refs}
            case["status"] = "Fix ready for review"
            events.append(("closeloop", "review.drafted", {"sha256": last["sha256"], **refs}))
            failed = sum(not check["passed"] for check in result["baseline"])
            self.bot(case, f"I reproduced the problem: {failed} of {len(result['baseline'])} checks fail on the current code. "
                     f"After {len(attempts)} attempt(s), \"{last['hypothesis']}\" passes all of them. "
                     "A local pull request is ready for an engineer. Nothing has been deployed.")
            return
        failed = next((check for check in last["checks"] if not check["passed"]), None) if last else None
        if failed:
            reason = (f"I tried {len(attempts)} change(s) and none passed. The last still returns {failed['actual']} against "
                      f"{failed['expected']} on \"{failed['name']}\", so my assumption about the cause is incomplete.")
            if scenario == "refund":
                reason += " Inspect payment-state handling for partial refunds with Finance."
        else:
            reason = "No candidate could be verified. Read the attempt errors in Evidence before retrying."
        self.escalate(case, reason, events)

    @staticmethod
    def agreed(case):
        """Facts that a PRD records. The detected metric label is context, not a requirement."""
        return {field: item["value"] for field, item in case["facts"].items() if field != "metric"}

    def product(self, case, questions, events):
        if self.questions(case, ["problem", "audience", "outcome"], questions):
            return
        values = self.agreed(case)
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
                                                        ("impact", "Business impact is not yet quantified."),
                                                        ("constraint", "Confirm data handling and rollout constraints.")]
                                if field not in values],
                   "impact": values.get("impact", "Not stated. No impact is assumed."),
                   "out_of_scope": ["Changes without human review", "Users outside the stated audience"],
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
            events.append(("closeloop", "prd.revised", {"version": prd["version"], "fields": sorted(values)}))
            self.bot(case, f"PRD v{prd['version']} is ready for review. It records the agreed outcomes, alternatives, acceptance criteria and open questions.")
        case["status"] = "Awaiting approval"

    def escalate(self, case, reason, events):
        case["questions"] = []
        case["status"] = "Escalated"
        case["escalation"] = {"owner": "Engineering", "reason": reason, "time": timestamp()}
        if not any(ticket["kind"] == "investigation" and ticket["status"] != "Done" for ticket in case["tickets"]):
            self.ticket(case, "investigation", "Continue investigation", reason, "Engineering")
        events.append(("closeloop", "case.escalated", case["escalation"]))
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
        elif action == "correct":
            self.require(role in {"lead", "engineer"}, "A lead or engineer must correct a classification.")
            self.correct(case, actor, data, events)
        elif action == "revise":
            self.require(role == "lead", "A product lead must request PRD changes.")
            if case["status"] != "Awaiting approval":
                raise ConflictError("There is no PRD waiting for review.")
            note = self.text(data.get("text"), 500)
            case["facts"].pop("clarification", None)
            case["asked"].pop("clarification", None)
            case["status"] = "Needs details"
            case["questions"] = [{"field": "clarification", "text": note}]
            events.append((actor["id"], "prd.changes_requested", {"version": case["prds"][-1]["version"], "note": note}))
            self.bot(case, f"The lead asked for changes before approval: {note}")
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

    def correct(self, case, actor, data, events):
        """A human overrules the AI. The case is rerouted and the lesson is kept for similar requests."""
        kind = data.get("kind")
        if kind not in KINDS - {"Duplicate"} or case["status"] in {"Closed", "Linked duplicate"}:
            raise ValueError("Choose a valid classification for an open request.")
        if any(not conflict["resolution"] for conflict in case["conflicts"]):
            raise ValueError("Resolve the open stakeholder conflict before changing the classification.")
        note = self.text(data.get("text"), 500)
        previous = case["classification"]["kind"]
        self.classification(case, kind, f"Corrected by {actor['name']}: {note}", events, actor["id"])
        case["corrected"] = kind
        entry = {"id": "FB-" + uuid.uuid4().hex[:8], "title": case["title"], "summary": note, "version": "1",
                 "status": "reviewed" if actor["role"] == "lead" else "pending", "correction": kind, "was": previous}
        case["feedback"].append(entry)
        events.append((actor["id"], "decision.corrected", entry))
        for ticket in case["tickets"]:
            if ticket["status"] != "Done":
                ticket["status"] = "Superseded"
        case["approval"], case["questions"], case["escalation"] = None, [], None
        self.bot(case, f"Understood. I had this as {previous}; it is now {kind}. Earlier work stays in the history.")
        if kind in PRODUCT:
            self.product(case, [], events)
        elif kind == "Bug":
            self.bug(case, [], events)
        else:
            self.escalate(case, "An operations owner needs to verify the setting or policy. No code change is proposed.", events)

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
                self.commit(case, [("closeloop", "followup.sent", reminder)])
            except ConflictError:
                continue
