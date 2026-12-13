"""Authorized tools: knowledge, policy, sandbox access, patch validation and local Git reviews."""

import ast
import difflib
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from . import sandbox


ROOT = Path(__file__).resolve().parent.parent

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
    {"id": "PROD-30", "title": "Report export capabilities", "version": "1.0", "status": "current",
     "summary": "Finance analysts can already copy the on-screen report table. There is no scheduled or file download export."},
    {"id": "INC-42", "title": "Daily collection reconciliation", "version": "1.0", "status": "resolved",
     "summary": "An earlier discrepancy came from using payment creation date instead of settlement date. Verify the ledger and check refunds before reusing the fix."},
    {"id": "INC-57", "title": "WhatsApp delivery failures", "version": "1.0", "status": "resolved",
     "summary": "Provider error 131026 usually means the recipient number was sent without a valid country code."},
    {"id": "OPS-31", "title": "Dialer performance budget", "version": "1.0", "status": "current",
     "summary": "The dialer queue must load within 500 ms and use no more than two database queries."},
]

# Pre-authorized candidate fixes used when no model is configured. Each list is tried in order.
PLAYBOOKS = {
    "collections": [
        ("Total by settlement date", '''def daily_total(connection, date):
    date_column = "settled_on"
    row = connection.execute(
        f"SELECT COALESCE(SUM(amount), 0) FROM payments WHERE {date_column} = ? AND state = 'settled'",
        (date,),
    ).fetchone()
    return row[0]
'''),
        ("Fall back to the creation date when settlement is missing", '''def daily_total(connection, date):
    date_column = "COALESCE(settled_on, created_on)"
    row = connection.execute(
        f"SELECT COALESCE(SUM(amount), 0) FROM payments WHERE {date_column} = ? AND state = 'settled'",
        (date,),
    ).fetchone()
    return row[0]
'''),
    ],
    "whatsapp": [
        ("Add the country code to ten digit numbers", '''def normalize_phone(raw):
    digits = "".join(char for char in raw if char.isdigit())
    if len(digits) == 10:
        digits = "91" + digits
    return "+" + digits
'''),
        ("Strip trunk zeros, add the country code and reject invalid lengths", '''def normalize_phone(raw):
    digits = "".join(char for char in raw if char.isdigit()).lstrip("0")
    if len(digits) == 10:
        digits = "91" + digits
    if len(digits) != 12 or not digits.startswith("91"):
        return None
    return "+" + digits
'''),
    ],
    "dialer": [
        ("Fetch customers and their latest notes in one query", '''def load_queue(connection, agent):
    rows = connection.execute(
        "SELECT c.id, c.name, COALESCE((SELECT body FROM notes n WHERE n.customer_id = c.id "
        "ORDER BY n.id DESC LIMIT 1), '') FROM customers c WHERE c.agent = ? ORDER BY c.priority, c.id",
        (agent,),
    ).fetchall()
    return [{"id": customer_id, "name": name, "note": note} for customer_id, name, note in rows]
'''),
    ],
}

SAFE_ATTRIBUTES = {"execute", "fetchone", "fetchall", "join", "isdigit", "lstrip", "rstrip", "strip", "replace",
                   "startswith", "endswith", "append", "get", "items", "keys", "values", "setdefault"}
BANNED_NODES = (ast.Import, ast.ImportFrom, ast.ClassDef, ast.Global, ast.Nonlocal, ast.While, ast.With,
                ast.AsyncFunctionDef, ast.Await, ast.Yield, ast.YieldFrom, ast.Lambda)


def inspect_call_policy():
    hour, minute = map(int, POLICY["cutoff_local"].split(":"))
    cutoff = 60 * hour + minute
    probe = [{"time": f"{value // 60:02}:{value % 60:02}", "allowed": value < cutoff}
             for value in (cutoff - 1, cutoff)]
    return {"policy": POLICY, "probe": probe}


def service_path(service, name="service.py"):
    return ROOT / "sandbox_apps" / service / name


def service_source(service):
    return service_path(service).read_text(encoding="utf-8")


def validate_patch(source, function, code):
    """Return the patched module, or raise ValueError when the replacement is outside the allowed shape."""
    if not isinstance(code, str) or not 0 < len(code) <= 4000:
        raise ValueError("A fix must be a short function.")
    tree = ast.parse(code.strip() + "\n")
    original = next(node for node in ast.parse(source).body
                    if isinstance(node, ast.FunctionDef) and node.name == function)
    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef) or tree.body[0].name != function:
        raise ValueError(f"A fix may only redefine {function}.")
    new = tree.body[0]
    if new.decorator_list or ast.dump(new.args) != ast.dump(original.args):
        raise ValueError("A fix must keep the same signature without decorators.")
    local = {node.id for node in ast.walk(new) if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)}
    local |= {argument.arg for argument in new.args.args}
    for node in ast.walk(new):
        if isinstance(node, BANNED_NODES) or (node is not new and isinstance(node, ast.FunctionDef)):
            raise ValueError(f"{type(node).__name__} is not allowed in a fix.")
        if isinstance(node, ast.Name) and (node.id.startswith("__")
                                           or (node.id not in local and node.id not in sandbox.SAFE_BUILTINS)):
            raise ValueError(f"The name {node.id} is not allowed in a fix.")
        if isinstance(node, ast.Attribute) and node.attr not in SAFE_ATTRIBUTES:
            raise ValueError(f"The attribute {node.attr} is not allowed in a fix.")
    lines = source.splitlines(True)
    return "".join(lines[:original.lineno - 1]) + code.strip() + "\n" + "".join(lines[original.end_lineno:])


def run_sandbox(mode, scenario, source):
    """Run the harness against one copy of a service in an isolated, time-limited process."""
    with tempfile.TemporaryDirectory(prefix="closeloop-candidate-") as directory:
        path = Path(directory) / "service.py"
        path.write_bytes(source.encode())
        result = subprocess.run([sys.executable, "-I", sandbox.__file__, mode, scenario, str(path)], cwd=directory,
                                capture_output=True, text=True, check=True, timeout=8)
    return json.loads(result.stdout)


def make_diff(service, before, after):
    name = f"sandbox_apps/{service}/service.py"
    return "".join(difflib.unified_diff(before.splitlines(True), after.splitlines(True),
                                        fromfile=f"a/{name}", tofile=f"b/{name}"))


def draft_review(directory, case_id, candidate):
    """Create a real Git branch and commit in an isolated, persistent local repository."""
    service = candidate["service"]
    relative = f"sandbox_apps/{service}/service.py"
    directory = Path(directory) / case_id / candidate["sha256"][:12]
    directory.parent.mkdir(parents=True, exist_ok=True)
    branch = f"closeloop/{case_id.lower()}"
    environment = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
    environment.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                        "GIT_TERMINAL_PROMPT": "0", "GIT_AUTHOR_NAME": "Closeloop Agent", "GIT_COMMITTER_NAME": "Closeloop Agent",
                        "GIT_AUTHOR_EMAIL": "closeloop@localhost", "GIT_COMMITTER_EMAIL": "closeloop@localhost"})

    def git(cwd, *args, patch=None):
        command = ["git", "-c", "core.autocrlf=false", "-c", "core.hooksPath=/dev/null", *args]
        return subprocess.run(command, cwd=cwd, env=environment, input=patch,
                              capture_output=True, check=True, timeout=10).stdout

    if not directory.exists():
        with tempfile.TemporaryDirectory(prefix="prepare-", dir=directory.parent) as scratch:
            stage = Path(scratch) / "review"
            path = stage / relative
            path.parent.mkdir(parents=True)
            path.write_bytes(service_source(service).encode())
            git(stage, "init", "--initial-branch=main", "--template=")
            git(stage, "add", "--", relative)
            git(stage, "commit", "-m", f"Capture the {service} service")
            git(stage, "switch", "-c", branch)
            git(stage, "apply", "-", patch=candidate["diff"].encode())
            git(stage, "add", "--", relative)
            git(stage, "commit", "-m", candidate["hypothesis"][:72])
            try:
                stage.rename(directory)
            except OSError:
                if not directory.exists():
                    raise
    commit = git(directory, "rev-parse", "--verify", f"refs/heads/{branch}").decode().strip()
    if hashlib.sha256(git(directory, "show", f"{commit}:{relative}")).hexdigest() != candidate["sha256"]:
        raise ValueError("Local Git candidate differs from the tested source.")
    return {"branch": branch, "base": "main", "commit": commit}
