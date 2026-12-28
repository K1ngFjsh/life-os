"""Original fictional records for a newly created demo instance."""

from datetime import date, datetime, timedelta, timezone
from sqlite3 import Connection

from app.modules.approvals.repo import GENESIS, canonical, digest
from app.modules.cellar.repo import match_key


def _cellar(connection, timestamp):
    locations = [
        connection.execute(
            "INSERT INTO cellar_locations(name, sort, created_at) VALUES (?, ?, ?)",
            (name, order, timestamp),
        ).lastrowid
        for order, name in enumerate(("纸月酒架", "灯塔储藏室"))
    ]
    wines = [
        ("雾芽红酿", "纸月小坊", "红葡萄酒", "雾丘", "赤霞珠", "2022", 2, 128, 0),
        ("潮汐红", "贝灯酒庄", "红葡萄酒", "砂湾", "黑皮诺", "2023", 4, 165, 1),
        ("山窗晚收", "山窗酒园", "红葡萄酒", "雾丘", "梅洛", "2021", 3, 148, 0),
        ("白帆晨露", "贝灯酒庄", "白葡萄酒", "砂湾", "雷司令", "2024", 5, 96, 0),
        ("苇岸白", "山窗酒园", "白葡萄酒", "芦湾", "霞多丽", "2023", 2, 112, 1),
        ("星砂气泡", "纸月小坊", "起泡酒", "芦湾", "白诗南", "2024", 3, 118, 1),
    ]
    for name, producer, kind, region, grape, vintage, qty, price, rack in wines:
        bottle = connection.execute(
            """INSERT INTO bottles(name, producer, type, region, country, grape, vintage,
                   volume_ml, qty, price_hkd, match_key, location_id, created_at, updated_at)
               VALUES (?, ?, ?, ?, '纸月群岛', ?, ?, 750, ?, ?, ?, ?, ?, ?)""",
            (name, producer, kind, region, grape, vintage, qty, price,
             match_key(producer, name, vintage, None, 750), locations[rack], timestamp, timestamp),
        ).lastrowid
        connection.execute(
            "INSERT INTO stock_log(bottle_id, bottle_name, delta, reason, at) VALUES (?, ?, ?, 'add', ?)",
            (bottle, name, qty, timestamp),
        )


def _travel_and_dining(connection, today, timestamp):
    connection.execute(
        "INSERT INTO countries(iso2, name_zh, name_en, continent) VALUES ('XZ', ?, ?, '')",
        ("纸月群岛", "Papermoon Isles"),
    )
    cities = [
        connection.execute(
            "INSERT INTO cities(name_zh, name_en, country_iso2) VALUES (?, ?, 'XZ')",
            names,
        ).lastrowid
        for names in (("折云港", "Paperfold Harbour"), ("灯贝镇", "Shellwick"), ("苇岸村", "Reedbank"))
    ]
    for title, first_day, stops in [
        ("折云港周末散步", 4, (0, 1)), ("苇岸采风手记", -14, (2, 0)),
    ]:
        start = today + timedelta(days=first_day)
        trip = connection.execute(
            "INSERT INTO trips(title, start_date, end_date, created_at) VALUES (?, ?, ?, ?)",
            (title, start.isoformat(), (start + timedelta(days=2)).isoformat(), timestamp),
        ).lastrowid
        for order, stop in enumerate(stops):
            arrive = (start + timedelta(days=order)).isoformat()
            connection.execute(
                "INSERT INTO trip_stops(trip_id, city_id, arrive, sort) VALUES (?, ?, ?, ?)",
                (trip, cities[stop], arrive, order + 1),
            )
            if first_day < 0:
                connection.execute(
                    "INSERT INTO visited_cities(city_id, first_visit, source, created_at) VALUES (?, ?, 'trip', ?)",
                    (cities[stop], arrive, timestamp),
                )
        if first_day < 0:
            connection.execute(
                "INSERT INTO visited_countries(iso2, first_visit, source, created_at) VALUES ('XZ', ?, 'trip', ?)",
                (start.isoformat(), timestamp),
            )

    for name, city, cuisine, description, visit in [
        ("折云小馆", 0, "港口小菜", "窗边摆着一排手写菜单，午间供应时蔬和炖豆。", None),
        ("灯贝面房", 1, "手工面食", "烤南瓜拌宽面，配一小碟酸豆。", (3, 4.5)),
        ("苇岸长桌", 2, "季节菜", "圆桌旁能看到芦苇，春季菜单写在黑板上。", (12, 4.0)),
        ("雾丘烤炉", 0, "烘焙", "想尝尝清晨出炉的麦香小圆包。", None),
    ]:
        restaurant = connection.execute(
            """INSERT INTO restaurants(name, city_id, cuisine, description, status, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (name, cities[city], cuisine, description, "visited" if visit else "wish", timestamp, timestamp),
        ).lastrowid
        if visit:
            days_ago, rating = visit
            connection.execute(
                "INSERT INTO visits(restaurant_id, date, meal, rating, created_at) VALUES (?, ?, '午餐', ?, ?)",
                (restaurant, (today - timedelta(days=days_ago)).isoformat(), rating, timestamp),
            )


def _watch(connection, now, timestamp):
    prev = GENESIS
    for number, (minutes, agent, effect, decision, by, held) in enumerate([
        (300, "纸月差旅助手", {"verb": "book", "target": "折云港渡船票", "amount": 48, "currency": "XZD"}, "approved", "user", 2100),
        (190, "苇岸编程助手", {"verb": "run_command", "target": "rm -rf 纸船展/草稿"}, "rejected", "user", 120),
        (75, "苇岸编程助手", {"verb": "run_test", "target": "手帐排版模块"}, "approved", "user", 90),
        (20, "纸月差旅助手", {"verb": "send", "target": "给灯贝面房的订位邮件"}, "expired", "timer", 0),
    ], 1):
        body = {"id": f"demo-{number}", "agent": agent, "effect": effect, "digest": digest(effect), "decision": decision,
                "by": by, "at": int((now - timedelta(minutes=minutes)).timestamp() * 1000), "heldMs": held}
        link = digest({**body, "prev": prev})
        connection.execute("INSERT INTO approval_records(record_id, body, prev, hash, recorded_at) VALUES (?, ?, ?, ?, ?)",
                           (body["id"], canonical(body), prev, link, timestamp))
        prev = link
    for number, (name, producer, vintage, position, unsure) in enumerate([
        ("潮汐红", "贝灯酒庄", "2023", "上层左起第 2 瓶", "[]"),
        ("灯塔晚霞", None, "2020", "下层左起第 1 瓶", '["vintage"]'),
    ], 1):
        connection.execute(
            """INSERT INTO pending_items(kind, source, external_id, name, producer, vintage, position, unsure,
                   created_at, updated_at) VALUES ('wine', '虚构扫描', ?, ?, ?, ?, ?, ?, ?, ?)""",
            (f"demo-{number}", name, producer, vintage, position, unsure, timestamp, timestamp),
        )
    connection.execute(
        """INSERT INTO training_sessions(source, exercise, day, reps, unclear_reps, note, created_at)
           VALUES ('manual', '深蹲', ?, 24, 2, '虚构练习', ?)""", (now.astimezone().date().isoformat(), timestamp),
    )
    today = now.astimezone().date()
    connection.execute("INSERT INTO fitness_plans(name, days, active, created_at, updated_at) VALUES ('纸月全身计划', ?, 1, ?, ?)", (
        "# 全身 A | mon fri\nsquat 3x8-12 rest 90\nbench_press 3x8-12 rest 90\nplank 3x30-45s rest 60\n"
        "# 全身 B | wed\nromanian_deadlift 3x8-12 rest 90\nlat_pulldown 3x8-12 rest 90", timestamp, timestamp))
    connection.execute("INSERT INTO fitness_workouts(day, name, plan_id, sets, minutes, feeling, note, created_at, updated_at) VALUES (?, '全身 A', 1, ?, 48, 'right', '虚构练习', ?, ?)", (
        (today - timedelta(days=2)).isoformat(), "squat: w20x10 40x10@3 40x10@2 40x9@1\nbench_press: 30x10@2 30x9@1 30x8@1\nplank: 40s 35s 30s", timestamp, timestamp))


def _closet_and_links(connection, today, timestamp):
    for garment in [
        ("云纹白衬衫", "top", "白", 2, "smart", 0, 3, "ready", "左边衣柜"), ("灯贝条纹针织衫", "top", "蓝白", 3, "casual", 0, 1, "ready", "抽屉二"),
        ("纸月灰长裤", "bottom", "灰", 3, "smart", 0, 2, "ready", "左边衣柜"), ("苇岸帆布裤", "bottom", "卡其", 3, "casual", 0, 1, "laundry", None),
        ("折云薄外套", "outer", "藏青", 3, "smart", 0, 1, "ready", "门口"), ("雾丘长大衣", "outer", "炭灰", 5, "smart", 0, 1, "lent", None),
        ("步道皮鞋", "shoes", "棕", 3, "smart", 0, 1, "ready", "鞋柜"), ("纸船折叠伞", "accessory", "黄", None, None, 1, 1, "ready", "门口"),
    ]:
        connection.execute(
            """INSERT INTO garments(name, category, color, warmth, formality, for_rain, qty, status, place, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (*garment, timestamp, timestamp))
    for name, kind, days, every_trip in [("纸月旅行证", "document", 60, 1), ("手机充电器", "device", None, 1), ("群岛转换插头", "device", None, 0)]:
        connection.execute(
            "INSERT INTO belongings(name, kind, expires_on, every_trip, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (name, kind, days and (today + timedelta(days=days)).isoformat(), every_trip, timestamp, timestamp))

    # Records above already have their things and links. These are the ones an owner adds by hand.
    person = connection.execute("INSERT INTO things(kind, module, label, note) VALUES ('person', 'people', '林小舟', '虚构人物。喜欢纸船。')").lastrowid
    note = connection.execute("INSERT INTO things(kind, module, label, note) VALUES ('note', 'notes', '折云港散步路线', '先去旧车站，再沿河走到灯塔。')").lastrowid
    thing = "(SELECT id FROM things WHERE kind = ? AND label = ?)"
    connection.execute("UPDATE trips SET companions = '林小舟、周远' WHERE title = '折云港周末散步'")
    for first, rel, second in [
        (("trip", "折云港周末散步"), "with", person), (note, "about", ("city", "折云港")), (("news", "折云港举办纸船展"), "about", ("city", "折云港")),
        (("reminder", "整理纸船展的速写"), "for", ("trip", "折云港周末散步")), (("trip", "苇岸采风手记"), "forgot", ("belonging", "群岛转换插头")),
    ]:
        ends, args = [], []
        for end in (first, second):
            ends.append("?" if isinstance(end, int) else thing)
            args.extend([end] if isinstance(end, int) else end)
        connection.execute(f"INSERT INTO links(from_id, rel, to_id, state, origin) VALUES ({ends[0]}, ?, {ends[1]}, 'confirmed', 'owner')",
                           (*args[:1 if isinstance(first, int) else 2], rel, *args[1 if isinstance(first, int) else 2:]))


def _history(connection, today, timestamp):
    """Enough past records for every prediction to have something to go by."""
    def at(days_ago: int) -> str:
        return datetime.combine(today - timedelta(days=days_ago), datetime.min.time().replace(hour=12)).astimezone().isoformat(timespec="seconds")

    ids = {row[1]: row[0] for row in connection.execute("SELECT id, name FROM bottles")}
    # Neither wine has a pace of its own yet. Their shared region does.
    for days_ago, name in ((37, "苇岸白"), (30, "星砂气泡"), (24, "星砂气泡"), (18, "苇岸白"), (11, "星砂气泡"), (6, "苇岸白")):
        connection.execute("INSERT INTO stock_log(bottle_id, bottle_name, delta, reason, at) VALUES (?, ?, -1, 'consume', ?)", (ids[name], name, at(days_ago)))

    first = today - timedelta(days=37)
    chore = connection.execute("INSERT INTO remind_items(title, kind, weekdays, start_date, created_at) VALUES ('给窗台的薄荷换水', 'repeat', ?, ?, ?)",
                               (str(first.weekday()), first.isoformat(), timestamp)).lastrowid
    for week, delay in enumerate((2, 3, 2, 0, 2)):
        planned = first + timedelta(days=7 * week)
        connection.execute("INSERT INTO remind_events(item_id, occ_date, status, done_on, at) VALUES (?, ?, 'done', ?, ?)",
                           (chore, planned.isoformat(), planned.isoformat(), at((today - planned).days - delay)))

    harbour = connection.execute("SELECT id FROM cities WHERE name_zh = '折云港'").fetchone()[0]
    thing = {row[1]: row[0] for row in connection.execute("SELECT id, label FROM things WHERE kind IN ('garment', 'belonging')")}
    for days_ago, title, said in [
        (300, "折云港看灯", {"群岛转换插头": "forgot", "折云薄外套": "used", "纸船折叠伞": "unused"}),
        (220, "折云港访友", {"群岛转换插头": "used", "折云薄外套": "used", "纸船折叠伞": "unused"}),
        (130, "折云港听潮", {"群岛转换插头": "used", "折云薄外套": "used", "纸船折叠伞": "unused", "云纹白衬衫": "used"}),
        (60, "折云港收纸船", {"群岛转换插头": "used", "折云薄外套": "used", "纸船折叠伞": "unused", "云纹白衬衫": "used"}),
    ]:
        start = today - timedelta(days=days_ago)
        trip = connection.execute("INSERT INTO trips(title, start_date, end_date, created_at) VALUES (?, ?, ?, ?)",
                                  (title, start.isoformat(), (start + timedelta(days=1)).isoformat(), timestamp)).lastrowid
        connection.execute("INSERT INTO trip_stops(trip_id, city_id, arrive, sort) VALUES (?, ?, ?, 1)", (trip, harbour, start.isoformat()))
        for name, word in said.items():
            connection.execute("INSERT INTO links(from_id, rel, to_id, state, origin) SELECT id, ?, ?, 'confirmed', 'owner' FROM things "
                               "WHERE kind = 'trip' AND row_id = CAST(? AS TEXT)", (word, thing[name], trip))
    garment = {row[1]: row[0] for row in connection.execute("SELECT id, name FROM garments")}
    for days_ago, names in ((9, ("云纹白衬衫", "纸月灰长裤", "步道皮鞋")), (6, ("云纹白衬衫", "纸月灰长裤", "折云薄外套")), (2, ("灯贝条纹针织衫", "苇岸帆布裤"))):
        for name in names:
            connection.execute("INSERT INTO worn(day, garment_id) VALUES (?, ?)", ((today - timedelta(days=days_ago)).isoformat(), garment[name]))


def seed_demo(connection: Connection) -> None:
    """Populate a fresh demo inside the caller's initialization transaction."""
    today = date.today()
    now = datetime.now(timezone.utc)
    timestamp = now.isoformat(timespec="seconds")
    _cellar(connection, timestamp)
    _travel_and_dining(connection, today, timestamp)
    _watch(connection, now, timestamp)

    connection.execute(
        """INSERT INTO remind_items(title, kind, every_days, start_date, time, created_at)
           VALUES (?, 'repeat', 1, ?, '18:30', ?)""",
        ("给纸月旅行本画一片叶子", today.isoformat(), timestamp),
    )
    for title, ahead, time in [("整理纸船展的速写", 1, "10:00"), ("为苇岸手帐装订封面", 3, "16:00")]:
        connection.execute(
            "INSERT INTO remind_items(title, kind, due_date, due_time, created_at) VALUES (?, 'once', ?, ?, ?)",
            (title, (today + timedelta(days=ahead)).isoformat(), time, timestamp),
        )
    for name, ahead, settled in [("云帆练习卡", 0, False), ("纸鸢练习卡", 7, False), ("苇岸练习卡", 0, True)]:
        due = today + timedelta(days=ahead)
        card = connection.execute(
            "INSERT INTO cards(name, due_day, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (name, due.day, timestamp, timestamp),
        ).lastrowid
        if settled:
            connection.execute(
                "INSERT INTO card_payments(card_id, due_date, paid_at) VALUES (?, ?, ?)",
                (card, due.isoformat(), timestamp),
            )
    for days_ago, exposure, close, average in [
        (4, 0, 97.2, 99.1), (3, 0, 98.5, 99.2), (2, 0, 99.0, 99.3),
        (1, 1, 100.6, 99.5), (0, 1, 101.8, 99.6),
    ]:
        connection.execute(
            """INSERT INTO signal_days(date, exposure, close, sma200, seen_at)
               VALUES (?, ?, ?, ?, ?)""",
            ((today - timedelta(days=days_ago)).isoformat(), exposure, close, average, timestamp),
        )
    for hours_ago, (identifier, title, summary) in enumerate([
        ("paper-boats", "折云港举办纸船展", "居民把手工折成的纸船摆进旧车站的展厅。周末可以带一张彩纸来，跟着展台旁的图解试折一艘。"),
        ("garden-ledger", "纸月花园开放观察日", "花园邀请来访者在纸本图册上记下新叶的颜色。观察桌旁备好了铅笔和放大镜。"),
        ("shellwick-press", "灯贝镇开设小型印刷工坊", "图书室用木制字模印制新的借阅卡。首场体验将演示排版、上墨和压印。"),
        ("reedbank-walk", "苇岸村完成步道手绘地图", "新地图标出木桥、渡口和三处休息点。来访者可以在村口领取折页。"),
    ]):
        published = (now - timedelta(hours=hours_ago)).isoformat(timespec="seconds")
        connection.execute(
            """INSERT INTO news_items(id, source_id, source, title, published_at, first_seen_at,
                   updated_at, summary, analysis, themes, securities, flags, raw_evidence)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, '', '[]', '[]', '[]', '{}')""",
            (identifier, identifier, "纸月虚构通讯", title, published, timestamp, timestamp, summary),
        )
    _closet_and_links(connection, today, timestamp)
    _history(connection, today, timestamp)
