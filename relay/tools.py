"""Read-only fixtures and two pre-authorized candidate edits for the local sandbox."""

import difflib
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from . import sandbox


POLICY = {
    "id": "OPS-12", "title": "Outbound calling hours", "version": "2.1", "status": "current",
    "cutoff_local": "19:00",
    "summary": "The demo organisation blocks outbound collections calls at 19:00 local time. Only the policy owner can review an exception. The sandbox has no override.",
}

KNOWLEDGE = [
    POLICY,
    {"id": "OPS-12-v1", "title": "Outbound calling hours", "version": "1.0", "status": "superseded",
     "summary": "An earlier pilot used a 20:00 cutoff. Superseded by OPS-12 v2.1."},
    {"id": "PROD-21", "title": "Agent workspace capabilities", "version": "1.2", "status": "current",
     "summary": "Agents already have canned templates and a manual wrap-up form. Aggregate edit time is measured in the sample analytics stream."},
    {"id": "PRD-06", "title": "Agent workflow history", "version": "1.0", "status": "current",
     "summary": "The approved notes workflow requires an agent to review outbound-facing text and preserves the agent's edits."},
    {"id": "INC-42", "title": "Daily collection reconciliation", "version": "1.0", "status": "resolved",
     "summary": "An earlier discrepancy came from using payment creation date instead of settlement date. Verify the ledger and check refunds before reusing the fix."},
]


def inspect_call_policy():
    hour, minute = map(int, POLICY["cutoff_local"].split(":"))
    cutoff = 60 * hour + minute
    probe = [{"time": f"{value // 60:02}:{value % 60:02}", "allowed": value < cutoff}
             for value in (cutoff - 1, cutoff)]
    return {"policy": POLICY, "probe": probe}


def investigate(name):
    if name not in {"collection", "refund"}:
        raise ValueError("Unknown sandbox fixture.")
    evidence = sandbox.inspect(name)
    baseline = sandbox.check(name)
    source = Path(sandbox.__file__).read_text(encoding="utf-8")
    anchor = 'date_column = "created_on"'
    if source.count(anchor) != 1:
        raise ValueError("The sandbox source changed. Candidate edits require a new review.")
    attempts = []
    for column in ("settled_on", "COALESCE(settled_on, created_on)"):
        candidate = source.replace(anchor, f'date_column = "{column}"', 1)
        diff = "".join(difflib.unified_diff(source.splitlines(True), candidate.splitlines(True),
                                          fromfile="a/relay/sandbox.py", tofile="b/relay/sandbox.py"))
        attempt = {"hypothesis": f"Use {column} for the daily date boundary", "diff": diff,
                   "sha256": hashlib.sha256(candidate.encode()).hexdigest(), "checks": []}
        with tempfile.TemporaryDirectory(prefix="relay-candidate-") as directory:
            path = Path(directory) / "sandbox.py"
            path.write_bytes(candidate.encode())
            try:
                result = subprocess.run([sys.executable, "-I", str(path), "test", name], cwd=directory,
                                        capture_output=True, text=True, check=True, timeout=5)
                attempt["checks"] = json.loads(result.stdout)
            except (subprocess.SubprocessError, OSError, ValueError) as error:
                attempt["error"] = f"Sandbox runner failed ({type(error).__name__})."
        attempts.append(attempt)
        if attempt["checks"] and all(check["passed"] for check in attempt["checks"]):
            break
    return {"fixture": name, "evidence": evidence, "baseline": baseline, "attempts": attempts}


def draft_review(directory, case_id, candidate):
    """Create a real Git branch and commit in an isolated, persistent local repository."""
    directory = Path(directory) / case_id / candidate["sha256"][:12]
    directory.parent.mkdir(parents=True, exist_ok=True)
    branch = f"relay/{case_id.lower()}"
    environment = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
    environment.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                   "GIT_TERMINAL_PROMPT": "0", "GIT_AUTHOR_NAME": "Relay Agent", "GIT_COMMITTER_NAME": "Relay Agent",
                   "GIT_AUTHOR_EMAIL": "relay@localhost", "GIT_COMMITTER_EMAIL": "relay@localhost"})

    def git(cwd, *args, patch=None):
        command = ["git", "-c", "core.autocrlf=false", "-c", "core.hooksPath=/dev/null", *args]
        return subprocess.run(command, cwd=cwd, env=environment, input=patch,
                              capture_output=True, check=True, timeout=6).stdout

    if not directory.exists():
        with tempfile.TemporaryDirectory(prefix="prepare-", dir=directory.parent) as scratch:
            stage = Path(scratch) / "review"
            stage.mkdir()
            path = stage / "relay" / "sandbox.py"
            path.parent.mkdir()
            path.write_bytes(Path(sandbox.__file__).read_text(encoding="utf-8").encode())
            git(stage, "init", "--initial-branch=main", "--template=")
            git(stage, "add", "--", "relay/sandbox.py")
            git(stage, "commit", "-m", "Capture the simulated collections service")
            git(stage, "switch", "-c", branch)
            git(stage, "apply", "-", patch=candidate["diff"].encode())
            git(stage, "add", "--", "relay/sandbox.py")
            git(stage, "commit", "-m", "Use settlement date for daily collection totals")
            try:
                stage.rename(directory)
            except OSError:
                if not directory.exists():
                    raise
    commit = git(directory, "rev-parse", "--verify", f"refs/heads/{branch}").decode().strip()
    if hashlib.sha256(git(directory, "show", f"{commit}:relay/sandbox.py")).hexdigest() != candidate["sha256"]:
        raise ValueError("Local Git candidate differs from the tested source.")
    return {"branch": branch, "base": "main", "commit": commit}
