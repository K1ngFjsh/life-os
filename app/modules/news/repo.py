"""Browse and search the selected space's local news cache."""
from __future__ import annotations

import json
from contextlib import closing
from datetime import datetime, timezone

from app import db


def _decode(row):
    item = dict(row)
    for key in ('themes', 'securities', 'flags'):
        item[key] = json.loads(item[key])
    item['paper'] = bool(item['paper'])
    item['official'] = item['source_id'].startswith(('fed:', 'ecb:'))
    return item


def list_items(q='', kind='all', limit=100):
    conditions, args = [], []
    if q:
        # Search stored text and any translations already present in this space.
        pattern = '%' + q + '%'
        parts = ['(title LIKE ? OR summary LIKE ? OR themes LIKE ? OR securities LIKE ?)']
        args.extend([pattern] * 4)
        parts.append(
            "EXISTS (SELECT 1 FROM news_translations nt "
            "WHERE nt.original IN (news_items.title, news_items.summary, "
            "json_extract(news_items.raw_evidence, '$.title_zh')) AND nt.translated LIKE ?)"
        )
        args.append(pattern)
        conditions.append('(' + ' OR '.join(parts) + ')')
    if kind == 'papers':
        conditions.append('paper = 1')
    elif kind in ('news', 'signals'):
        conditions.append('paper = 0')
    sql = 'SELECT * FROM news_items'
    if conditions:
        sql += ' WHERE ' + ' AND '.join(conditions)
    sql += ' ORDER BY published_at DESC, id DESC LIMIT ?'
    args.append(max(1, min(int(limit), 10000)))
    conn = db.get_connection()
    try:
        return [_decode(r) for r in conn.execute(sql, args)]
    finally:
        conn.close()


def get_item(id):
    conn = db.get_connection()
    try:
        row = conn.execute('SELECT * FROM news_items WHERE id=?', (str(id),)).fetchone()
        return _decode(row) if row else None
    finally:
        conn.close()


def create_local_item(title: str, summary: str) -> str:
    """Create an original entry without accessing a feed or a remote publisher."""
    from uuid import uuid4

    item_id = uuid4().hex
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with closing(db.get_connection()) as connection, connection:
        connection.execute(
            "INSERT INTO news_items "
            "(id, source_id, title, source, published_at, first_seen_at, updated_at, "
            "summary, analysis, themes, securities, flags, raw_evidence) "
            "VALUES (?, ?, ?, '本地撰写', ?, ?, ?, ?, '', '[]', '[]', '[]', '{}')",
            (item_id, "local:" + item_id, title, now, now, now, summary),
        )
    return item_id


def edit_local_item(item_id: str, changes: dict) -> bool:
    """Edit an entry written here. A collected article stays as it was published."""
    with closing(db.get_connection()) as connection, connection:
        row = connection.execute("SELECT title, summary FROM news_items WHERE id = ? AND source_id LIKE 'local:%'",
                                 (item_id,)).fetchone()
        if row is None:
            return False
        new = {**dict(row), **changes}
        connection.execute("UPDATE news_items SET title = ?, summary = ?, updated_at = ? WHERE id = ?",
                           (new["title"], new["summary"], datetime.now(timezone.utc).isoformat(timespec="seconds"), item_id))
        return True


def delete_item(item_id: str) -> None:
    with closing(db.get_connection()) as connection, connection:
        connection.execute("DELETE FROM news_item_keys WHERE item_id = ?", (item_id,))
        connection.execute("DELETE FROM news_items WHERE id = ?", (item_id,))
