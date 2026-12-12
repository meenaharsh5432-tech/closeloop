"""SQLite persistence for requests, audit entries and expiring sessions."""

import hashlib
import json
import secrets
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


class ConflictError(ValueError):
    pass


def timestamp(seconds=None):
    return datetime.fromtimestamp(time.time() if seconds is None else seconds, timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS cases (
                    id TEXT PRIMARY KEY, version INTEGER NOT NULL, owner TEXT NOT NULL,
                    updated TEXT NOT NULL, data TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS events (
                    sequence INTEGER PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id),
                    time TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS events_by_case ON events(case_id, sequence);
                CREATE TABLE IF NOT EXISTS sessions (digest TEXT PRIMARY KEY, user TEXT NOT NULL, expires INTEGER NOT NULL);
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def get(self, case_id):
        with self.connect() as db:
            row = db.execute("SELECT data FROM cases WHERE id=?", (case_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def list(self, owner=None):
        sql = "SELECT data FROM cases"
        filters = ()
        if owner:
            sql += " WHERE owner=?"
            filters = (owner,)
        with self.connect() as db:
            return [json.loads(row[0]) for row in db.execute(sql + " ORDER BY updated DESC, rowid DESC", filters)]

    def history(self, case_id):
        with self.connect() as db:
            rows = db.execute("SELECT time, actor, action, detail FROM events WHERE case_id=? ORDER BY sequence", (case_id,))
            return [dict(time=stamp, actor=actor, action=action, detail=json.loads(detail))
                    for stamp, actor, action, detail in rows]

    def save(self, case, events):
        version = case["version"]
        updated = timestamp()
        new_case = {**case, "version": version + 1, "updated": updated}
        payload = json.dumps(new_case, ensure_ascii=False)
        with self.connect() as db:
            if version == 0:
                db.execute("INSERT INTO cases VALUES (?,1,?,?,?)", (case["id"], case["owner"], updated, payload))
            else:
                result = db.execute("UPDATE cases SET version=?, updated=?, data=? WHERE id=? AND version=?",
                                    (version + 1, updated, payload, case["id"], version))
                if result.rowcount != 1:
                    raise ConflictError("This request changed in another session. Refresh before retrying.")
            db.executemany("INSERT INTO events(case_id,time,actor,action,detail) VALUES (?,?,?,?,?)",
                           ((case["id"], updated, actor, action, json.dumps(detail)) for actor, action, detail in events))
        return new_case

    @staticmethod
    def digest(token):
        return hashlib.sha256(token.encode()).hexdigest()

    def login(self, user):
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        with self.connect() as db:
            db.execute("DELETE FROM sessions WHERE expires <= ?", (now,))
            db.execute("INSERT INTO sessions VALUES (?,?,?)", (self.digest(token), user, now + 12 * 3600))
        return token

    def session(self, token):
        if not token:
            return None
        with self.connect() as db:
            row = db.execute("SELECT user FROM sessions WHERE digest=? AND expires > ?", (self.digest(token), time.time())).fetchone()
        return row[0] if row else None

    def logout(self, token):
        with self.connect() as db:
            db.execute("DELETE FROM sessions WHERE digest=?", (self.digest(token),))
