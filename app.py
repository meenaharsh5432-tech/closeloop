"""Run the Closeloop workspace with Python's standard library."""

import argparse
import hmac
import json
import logging
import os
import secrets
import sqlite3
import threading
import time
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from closeloop import llm, metrics
from closeloop.store import ConflictError, Store
from closeloop.tools import KNOWLEDGE
from closeloop.workflow import Forbidden, NotFound, SCENARIOS, Workflow


ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
ACCOUNTS = [
    ("alex", "Alex Rao", "requester"), ("mira", "Mira Chen", "stakeholder"),
    ("dev", "Dev Patel", "engineer"), ("sam", "Sam Torres", "lead"),
]
ASSETS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/styles.css": ("styles.css", "text/css")}
LOG = logging.getLogger("closeloop")


def load_env(path=ROOT / ".env"):
    """Read KEY=VALUE lines from a local, git-ignored .env file. Real environment variables win."""
    if path.is_file():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            name, separator, value = line.strip().partition("=")
            if separator and not name.startswith("#"):
                os.environ.setdefault(name.strip(), value.strip().strip("'\""))


class CloseloopServer(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows, address reuse lets a second process share a port that is already taken.
    allow_reuse_address = os.name != "nt"

    def __init__(self, address, store, demo=False):
        self.store = store
        self.demo = demo
        self.workflow = Workflow(store, reminder_seconds=int(os.getenv("CLOSELOOP_REMINDER_SECONDS", "86400")))
        self.users = {user: {"id": user, "name": name, "role": role} for user, name, role in ACCOUNTS}
        self.passwords = {user: "closeloop-demo" if demo else os.getenv(f"CLOSELOOP_PASSWORD_{user.upper()}", "")
                          for user in self.users}
        if not demo and (any(len(value) < 12 for value in self.passwords.values()) or len(set(self.passwords.values())) != len(self.users)):
            raise ValueError("Configure a unique password of at least 12 characters for each of ALEX, MIRA, DEV and SAM. "
                             "To try the demo instead, run: python app.py --demo")
        self.secure_cookie = os.getenv("CLOSELOOP_SECURE_COOKIE") == "1"
        self.ending = threading.Event()
        super().__init__(address, Handler)

    def reminders(self):
        while not self.ending.wait(20):
            try:
                self.workflow.tick()
            except (OSError, sqlite3.Error):
                LOG.exception("Reminder scan failed; it will retry on the next scan")


class Handler(BaseHTTPRequestHandler):
    server_version = "Closeloop"

    def log_message(self, message, *args):
        LOG.info(message, *args)

    def send(self, code, raw, media, headers=None):
        self.send_response(code)
        self.send_header("Content-Type", media + "; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
        for header, value in (headers or {}).items():
            self.send_header(header, value)
        self.end_headers()
        self.wfile.write(raw)

    def send_json(self, code, value, headers=None):
        self.send(code, json.dumps(value, ensure_ascii=False).encode(), "application/json", headers)

    def payload(self):
        if self.headers.get_content_type() != "application/json":
            raise ValueError("Send a JSON object.")
        size = int(self.headers.get("Content-Length", "0"))
        if not 0 < size <= 24000:
            raise ValueError("The request body is missing or too large.")
        self.connection.settimeout(12)
        data = json.loads(self.rfile.read(size))
        if not isinstance(data, dict):
            raise ValueError("Send a JSON object.")
        return data

    def token(self):
        try:
            cookie = SimpleCookie(self.headers.get("Cookie", "")).get("closeloop_session")
            return cookie.value if cookie else ""
        except CookieError:
            return ""

    def cookie(self, token, age):
        secure = "; Secure" if self.server.secure_cookie else ""
        return {"Set-Cookie": f"closeloop_session={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={age}{secure}"}

    def detail(self, case):
        linked = self.server.store.get(case["duplicate"]["id"]) if case["duplicate"] else None
        return {"case": case, "audit": self.server.store.history(case["id"]),
                "linked_status": linked["status"] if linked else None}

    def do_GET(self):
        self.dispatch(False)

    def do_POST(self):
        self.dispatch(True)

    def dispatch(self, write):
        request_id = secrets.token_hex(4)
        start = time.perf_counter()
        path = urlsplit(self.path).path
        try:
            self.route(path, write)
        except Forbidden as error:
            self.send_json(403, {"error": str(error)})
        except NotFound as error:
            self.send_json(404, {"error": str(error)})
        except ConflictError as error:
            self.send_json(409, {"error": str(error)})
        except (ValueError, TypeError, UnicodeError) as error:
            self.send_json(400, {"error": str(error)})
        except (BrokenPipeError, ConnectionResetError):
            LOG.info("Client disconnected request=%s", request_id)
        except (OSError, sqlite3.Error):
            LOG.exception("Operation failed request=%s", request_id)
            self.send_json(500, {"error": f"The operation failed. Reference {request_id}."})
        finally:
            LOG.debug("request=%s method=%s latency_ms=%d", request_id, self.command, (time.perf_counter() - start) * 1000)

    def route(self, path, write):
        server = self.server
        if write:
            origin = urlsplit(self.headers.get("Origin", ""))
            if origin.netloc and origin.netloc != self.headers.get("Host"):
                raise Forbidden("Cross-origin writes are unavailable.")
        if not write and path in ASSETS:
            filename, media = ASSETS[path]
            self.send(200, (WEB / filename).read_bytes(), media)
            return
        if not write and path == "/health":
            with server.store.connect() as db:
                db.execute("SELECT 1").fetchone()
            self.send_json(200, {"status": "ok"})
            return
        token = self.token()
        actor = server.users.get(server.store.session(token))
        if path == "/api/session":
            if write:
                data = self.payload()
                user = data.get("user")
                password = data.get("password")
                expected = server.passwords.get(user) if isinstance(user, str) else None
                if not expected or not isinstance(password, str) or not hmac.compare_digest(password.encode(), expected.encode()):
                    self.send_json(401, {"error": "Sign-in failed."})
                    return
                server.store.logout(token)
                self.send_json(200, {"actor": server.users[user]}, self.cookie(server.store.login(user), 12 * 3600))
            else:
                config = llm.settings()
                self.send_json(200, {"actor": actor, "demo": server.demo,
                                     "model": f"{config['provider']} · {config['model']}" if config else "",
                                     "users": list(server.users.values()) if server.demo else []})
            return
        if not actor:
            self.send_json(401, {"error": "Sign in to access your workspace."})
            return
        if write and path == "/api/logout":
            server.store.logout(token)
            self.send_json(200, {"ok": True}, self.cookie("", 0))
            return
        workflow = server.workflow
        if path == "/api/scenarios" and not write:
            self.send_json(200, {"scenarios": [{"id": key, "title": title, "description": note}
                                                for key, (title, note) in SCENARIOS.items()] if server.demo else []})
        elif path == "/api/metrics" and not write:
            if actor["role"] == "requester":
                raise Forbidden("Insights are available to the delivery team.")
            cases = server.store.list()
            self.send_json(200, metrics.summarize(cases, {case["id"]: server.store.history(case["id"]) for case in cases}))
        elif path == "/api/knowledge" and not write:
            lessons = [entry for case in server.store.list() for entry in case["feedback"] if entry["status"] == "reviewed"]
            self.send_json(200, {"items": KNOWLEDGE + lessons})
        elif path == "/api/tick" and write:
            if not server.demo:
                raise Forbidden("Manual reminder runs are only for demonstrations.")
            workflow.tick(time.time() + workflow.reminder_seconds + 1)
            self.send_json(200, {"ok": True})
        elif path == "/api/cases":
            if write:
                data = self.payload()
                if data.get("scenario") and not server.demo:
                    raise Forbidden("Demonstration fixtures are disabled.")
                self.send_json(201, self.detail(workflow.create(actor, data.get("text"), data.get("scenario"))))
            else:
                fields = ("id", "title", "status", "classification", "owner", "updated", "followup")
                self.send_json(200, {"cases": [{key: case.get(key) for key in fields} for case in workflow.list(actor)]})
        elif path.startswith("/api/cases/"):
            parts = path.split("/")
            if write and len(parts) == 5:
                self.send_json(200, self.detail(workflow.act(parts[3], actor, parts[4], self.payload())))
            elif not write and len(parts) == 4:
                self.send_json(200, self.detail(workflow.get(parts[3], actor)))
            else:
                raise NotFound("Endpoint not found.")
        else:
            raise NotFound("Endpoint not found.")


def main():
    load_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--db", default=os.getenv("CLOSELOOP_DB", "data/closeloop.db"))
    parser.add_argument("--demo", action="store_true", help="Enable loopback-only fictional scenarios and demo identities")
    args = parser.parse_args()
    if args.demo and args.host != "127.0.0.1":
        parser.error("Demo credentials are restricted to 127.0.0.1.")
    logging.basicConfig(level=os.getenv("CLOSELOOP_LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(message)s")
    server = CloseloopServer((args.host, args.port), Store(args.db), args.demo)
    thread = threading.Thread(target=server.reminders, daemon=True)
    thread.start()
    print(f"Closeloop is listening at http://{args.host}:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.ending.set()
        server.server_close()


if __name__ == "__main__":
    main()
