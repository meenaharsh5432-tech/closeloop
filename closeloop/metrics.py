"""Operational and AI-quality measures, computed from stored cases and their audit events."""

import os
from collections import Counter


def percentile(values, share):
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(share * (len(ordered) - 1)))] if ordered else 0


def summarize(cases, histories):
    """cases is a list of case documents; histories maps case id to its audit events."""
    events = [event for items in histories.values() for event in items]
    actions = Counter(event["action"] for event in events)
    planner = [call for case in cases for call in case["telemetry"]]
    runs = [run for case in cases for run in case["investigations"]]
    attempts = [attempt for run in runs for attempt in run["attempts"]]
    validations = [entry for case in cases for entry in case["validation"]]
    latency = [call.get("latency_ms", 0) for call in planner]
    tokens = sum(call.get("tokens", 0) for call in planner) + sum(run.get("tokens", 0) for run in runs)
    classified = [case for case in cases if case["classification"]]
    corrected = sum(1 for case in cases if any("correction" in entry for entry in case["feedback"]))
    return {
        "tiles": {
            "requests": len(cases),
            "closed": sum(case["status"] == "Closed" for case in cases),
            "fixes_drafted": sum(bool(case["review"]) for case in cases),
            "escalated": actions["case.escalated"],
            "outcomes_accepted": sum(entry["accept"] for entry in validations),
            "outcomes_rejected": sum(not entry["accept"] for entry in validations),
        },
        "status": Counter(case["status"] for case in cases),
        "classification": Counter(case["classification"]["kind"] for case in classified),
        "planner_modes": Counter(call.get("mode", "offline") for call in planner),
        "quality": {
            "classification_corrections": corrected,
            "correction_rate": round(corrected / len(classified), 3) if classified else 0,
            "fix_attempts": len(attempts),
            "fix_attempts_passing": sum(bool(a["checks"]) and all(c["passed"] for c in a["checks"]) for a in attempts),
            "model_fallbacks": sum(call.get("mode") == "fallback" for call in planner),
            "conflicts": actions["conflict.recorded"],
            "followups": actions["followup.sent"],
        },
        "cost": {
            "planner_calls": len(planner),
            "p50_ms": percentile(latency, 0.5),
            "p95_ms": percentile(latency, 0.95),
            "tokens": tokens,
            "estimated_cost": round(tokens / 1000 * float(os.getenv("CLOSELOOP_COST_PER_1K", "0")), 4),
        },
    }
