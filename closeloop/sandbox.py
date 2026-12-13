"""Test harness for the sample services. All records are fictional.

It runs as a separate `python -I` process against one candidate copy of a service, so it imports only the
standard library. The expected results live here, outside the file a fix is allowed to change.
"""

import json
import sqlite3
import sys


# scenario -> (service, the one function a fix may change)
SCENARIOS = {
    "collection": ("collections", "daily_total"),
    "refund": ("collections", "daily_total"),
    "whatsapp": ("whatsapp", "normalize_phone"),
    "dialer": ("dialer", "load_queue"),
}

SAFE_BUILTINS = {item.__name__: item for item in (abs, all, any, bool, dict, enumerate, float, int, isinstance, len,
                                                  list, max, min, range, round, set, sorted, str, sum, tuple, zip)}

PHONES = [("Ten digit mobile", "9876543210", "+919876543210"),
          ("Leading zero", "09123456780", "+919123456780"),
          ("Already international", "+919812345678", "+919812345678"),
          ("Spaces and dashes", "98765-00011 ", "+919876500011"),
          ("Too short is rejected", "12345", None)]


def payments(name):
    database = sqlite3.connect(":memory:")
    database.execute("CREATE TABLE payments (id TEXT, created_on TEXT, settled_on TEXT, amount INT, state TEXT)")
    database.executemany("INSERT INTO payments VALUES (?, ?, ?, ?, ?)", [
        ("p-101", "2026-06-15", "2026-06-15", 500, "settled"),
        ("p-102", "2026-06-15", "2026-06-16", 300, "settled"),
        ("p-103", "2026-06-14", "2026-06-15", 200, "settled"),
        ("p-104", "2026-06-15", "2026-06-15", 900, "pending"),
    ])
    if name == "refund":
        database.execute("INSERT INTO payments VALUES ('r-101','2026-06-15','2026-06-15',-150,'partial_refund')")
    return database


def customers():
    database = sqlite3.connect(":memory:")
    database.execute("CREATE TABLE customers (id INT PRIMARY KEY, name TEXT, agent TEXT, priority INT)")
    database.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, customer_id INT, body TEXT)")
    database.executemany("INSERT INTO customers VALUES (?,?,?,?)",
                         [(i, f"Customer {i}", "agent-7", i % 5) for i in range(1, 201)] + [(900, "Other", "agent-9", 0)])
    database.executemany("INSERT INTO notes(customer_id, body) VALUES (?,?)",
                         [(i, f"note {i} v{v}") for i in range(1, 201, 2) for v in (1, 2)])
    return database


def read_only(database):
    """Candidate code may only read. This also blocks ATTACH, which could otherwise create files."""
    allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
    database.set_authorizer(lambda action, *_: sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY)
    return database


def load(source, function):
    namespace = {"__builtins__": SAFE_BUILTINS}
    exec(compile(source, "candidate", "exec"), namespace)
    return namespace[function]


def result(label, expected, produce):
    try:
        actual = produce()
    except Exception as error:  # a broken candidate must show up as a failed check
        actual = f"error: {type(error).__name__}"
    return {"name": label, "expected": expected, "actual": actual, "passed": actual == expected}


def queue_reference(database, agent):
    rows = database.execute(
        "SELECT c.id, c.name, COALESCE((SELECT body FROM notes n WHERE n.customer_id = c.id "
        "ORDER BY n.id DESC LIMIT 1), '') FROM customers c WHERE c.agent = ? ORDER BY c.priority, c.id",
        (agent,)).fetchall()
    return [{"id": i, "name": n, "note": note} for i, n, note in rows]


def check(name, function):
    service = SCENARIOS[name][0]
    if service == "collections":
        database = read_only(payments(name))
        cases = [("Finance reconciliation", "2026-06-15", 550 if name == "refund" else 700),
                 ("Payment settled next day", "2026-06-16", 300),
                 ("Empty day and pending exclusion", "2026-06-14", 0)]
        return [result(label, expected, lambda date=date: function(database, date)) for label, date, expected in cases]
    if service == "whatsapp":
        return [result(label, expected, lambda raw=raw: function(raw)) for label, raw, expected in PHONES]
    database = customers()
    wanted = queue_reference(database, "agent-7")
    read_only(database)
    queries = []
    database.set_trace_callback(queries.append)
    outcomes = [result("Same customers, order and latest note", True, lambda: function(database, "agent-7") == wanted)]
    outcomes.append(result("Database queries within budget of 2", True, lambda: 0 < len(queries) <= 2))
    outcomes.append(result("Unknown agent gets an empty queue", True, lambda: function(database, "nobody") == []))
    return outcomes


def observe(name, function):
    """What the running service reports right now, plus the records behind it."""
    service = SCENARIOS[name][0]
    if service == "collections":
        database = payments(name)
        rows = [dict(zip(("id", "created_on", "settled_on", "amount", "state"), row))
                for row in database.execute("SELECT * FROM payments ORDER BY id")]
        return {"request": "GET /api/collections?date=2026-06-15",
                "response": {"amount": function(database, "2026-06-15")},
                "expected": {"finance_net_amount": 550 if name == "refund" else 700}, "records": rows}
    if service == "whatsapp":
        sent = [{"input": raw, "sent_as": function(raw), "should_be": wanted} for _, raw, wanted in PHONES]
        valid = [row for row in sent if row["should_be"]]
        return {"request": "POST /api/reminders (campaign rem-88)",
                "response": {"delivered": sum(row["sent_as"] == row["should_be"] for row in valid), "attempted": len(valid)},
                "expected": {"rule": "E.164 with country code 91"}, "records": sent}
    database = customers()
    queries = []
    database.set_trace_callback(queries.append)
    queue = function(database, "agent-7")
    return {"request": "GET /api/queue?agent=agent-7",
            "response": {"customers": len(queue), "database_queries": len(queries)},
            "expected": {"database_queries_at_most": 2}, "records": queue[:5]}


def main():
    mode, name, path = sys.argv[1:4]
    with open(path, encoding="utf-8") as handle:
        function = load(handle.read(), SCENARIOS[name][1])
    print(json.dumps(check(name, function) if mode == "test" else observe(name, function)))


if __name__ == "__main__":
    main()
