"""Simulated collections service. All records and policy are fictional."""

import json
import sqlite3
import sys


def total(connection, date):
    date_column = "created_on"
    return connection.execute(
        f"SELECT COALESCE(SUM(amount), 0) FROM payments "
        f"WHERE {date_column} = ? AND state = 'settled'",
        (date,),
    ).fetchone()[0]


def fixture(name):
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


def payment_api(database, date):
    return {"metric": "daily_collections", "date": date, "amount": total(database, date)}


def check(name):
    database = fixture(name)
    cases = [
        ("Finance reconciliation", database, "2026-06-15", 550 if name == "refund" else 700),
        ("Payment settled next day", database, "2026-06-16", 300),
        ("Empty day and pending exclusion", database, "2026-06-14", 0),
    ]
    return [{"name": label, "expected": expected, "actual": result, "passed": expected == result}
            for label, db, date, expected in cases if (result := payment_api(db, date)["amount"]) is not None]


def inspect(name):
    database = fixture(name)
    expected = 550 if name == "refund" else 700
    rows = [dict(zip(("id", "created_on", "settled_on", "amount", "state"), row))
            for row in database.execute("SELECT * FROM payments ORDER BY id")]
    response = payment_api(database, "2026-06-15")
    return [
        {"tool": "sandbox.logs", "summary": "A captured dashboard request returned a different daily total from Finance.",
         "data": {"request_id": "demo-451", "method": "GET", "path": "/api/collections?date=2026-06-15", "status": 200}},
        {"tool": "sandbox.api", "summary": f"Dashboard returns {response['amount']}. Finance fixture expects {expected}.",
         "data": {"response": response, "finance_expected": expected}},
        {"tool": "sandbox.db", "summary": "Payment creation and settlement dates differ for two records.", "data": rows},
        {"tool": "sandbox.source", "summary": "Daily collections filters on created_on and the settled state.",
         "data": {"file": "relay/sandbox.py", "expression": "date_column = 'created_on'"}},
    ]


if __name__ == "__main__":
    result = check(sys.argv[2]) if sys.argv[1] == "test" else inspect(sys.argv[2])
    print(json.dumps(result))
