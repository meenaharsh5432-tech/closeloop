"""Collections dashboard service (fictional)."""


def daily_total(connection, date):
    date_column = "created_on"
    row = connection.execute(
        f"SELECT COALESCE(SUM(amount), 0) FROM payments WHERE {date_column} = ? AND state = 'settled'",
        (date,),
    ).fetchone()
    return row[0]
