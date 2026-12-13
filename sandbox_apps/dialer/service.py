"""Dialer call queue (fictional)."""


def load_queue(connection, agent):
    rows = connection.execute(
        "SELECT id, name FROM customers WHERE agent = ? ORDER BY priority, id", (agent,)
    ).fetchall()
    queue = []
    for customer_id, name in rows:
        note = connection.execute(
            "SELECT body FROM notes WHERE customer_id = ? ORDER BY id DESC LIMIT 1", (customer_id,)
        ).fetchone()
        queue.append({"id": customer_id, "name": name, "note": note[0] if note else ""})
    return queue
