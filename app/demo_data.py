"""Original fictional records for a newly created demo instance."""

from datetime import date, datetime, timedelta, timezone
from sqlite3 import Connection


def seed_demo(connection: Connection) -> None:
    """Populate a fresh demo inside the caller's initialization transaction."""
    today = date.today()
    timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    location = connection.execute(
        "INSERT INTO cellar_locations(name, created_at) VALUES (?, ?)", ("纸月酒架", timestamp)
    ).lastrowid
    bottle = connection.execute(
        """INSERT INTO bottles(name, producer, qty, match_key, location_id, created_at, updated_at)
           VALUES (?, ?, 2, ?, ?, ?, ?)""",
        ("雾芽红酿", "纸月小坊", "纸月小坊|雾芽红酿|||", location, timestamp, timestamp),
    ).lastrowid
    connection.execute(
        "INSERT INTO stock_log(bottle_id, bottle_name, delta, reason, at) VALUES (?, ?, 2, 'add', ?)",
        (bottle, "雾芽红酿", timestamp),
    )
    connection.execute(
        "INSERT INTO restaurants(name, status, created_at, updated_at) VALUES (?, 'wish', ?, ?)",
        ("折云小馆", timestamp, timestamp),
    )
    connection.execute(
        "INSERT INTO countries(iso2, name_zh, name_en, continent) VALUES ('XZ', ?, ?, '')",
        ("纸月群岛", "Papermoon Isles"),
    )
    city = connection.execute(
        "INSERT INTO cities(name_zh, name_en, country_iso2) VALUES (?, ?, 'XZ')",
        ("折云港", "Paperfold Harbour"),
    ).lastrowid
    start = today + timedelta(days=4)
    trip = connection.execute(
        "INSERT INTO trips(title, start_date, end_date, created_at) VALUES (?, ?, ?, ?)",
        ("折云港周末散步", start.isoformat(), (start + timedelta(days=2)).isoformat(), timestamp),
    ).lastrowid
    connection.execute(
        "INSERT INTO trip_stops(trip_id, city_id, arrive, sort) VALUES (?, ?, ?, 1)",
        (trip, city, start.isoformat()),
    )
    connection.execute(
        "INSERT INTO remind_items(title, kind, every_days, start_date, created_at) "
        "VALUES (?, 'repeat', 1, ?, ?)", ("给纸月旅行本画一片叶子", today.isoformat(), timestamp),
    )
    connection.execute(
        "INSERT INTO cards(name, due_day, created_at, updated_at) VALUES (?, ?, ?, ?)",
        ("云帆练习卡", today.day, timestamp, timestamp),
    )
    for day, exposure in [(today - timedelta(days=1), 0), (today, 1)]:
        connection.execute(
            "INSERT INTO signal_days(date, exposure, seen_at) VALUES (?, ?, ?)",
            (day.isoformat(), exposure, timestamp),
        )
    for identifier, title, summary in [
        ("paper-boats", "折云港举办纸船展", "居民把手工折成的纸船摆进旧车站的展厅。"),
        ("garden-ledger", "纸月花园开放观察日", "花园邀请来访者在纸本图册上记下想象中的新叶。"),
    ]:
        connection.execute(
            """INSERT INTO news_items(id, source_id, source, title, published_at, first_seen_at,
                updated_at, summary, analysis, themes, securities, flags, raw_evidence)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, '', '[]', '[]', '[]', '{}')""",
            (identifier, identifier, "纸月虚构通讯", title, timestamp, timestamp, timestamp, summary),
        )
