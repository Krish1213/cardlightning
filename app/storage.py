"""卡片库（SQLite）。所有操作纯本地，不经过 AI。"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from typing import Any, Iterable

from . import models, paths, renderer

_LOCK = threading.RLock()
_INITED = False


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(paths.db_path()), timeout=15, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init() -> None:
    global _INITED
    with _LOCK:
        if _INITED:
            return
        conn = _conn()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS cards (
                    id                INTEGER PRIMARY KEY AUTOINCREMENT,
                    type              TEXT NOT NULL,
                    headword          TEXT NOT NULL,
                    summary           TEXT NOT NULL DEFAULT '',
                    payload           TEXT NOT NULL,
                    created_at        TEXT NOT NULL,
                    last_exported_at  TEXT
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_cards_type ON cards(type)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_cards_created ON cards(created_at)")
            conn.commit()
            _INITED = True
        finally:
            conn.close()


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    try:
        payload = json.loads(row["payload"])
    except Exception:
        payload = {}
    return {
        "id": row["id"],
        "type": row["type"],
        "type_label": models.TYPE_LABEL.get(row["type"], row["type"]),
        "name": row["headword"],
        "summary": row["summary"],
        "payload": payload,
        "created_at": row["created_at"],
        "last_exported_at": row["last_exported_at"] or "",
        "exported": bool(row["last_exported_at"]),
    }


def insert(type_: str, data: dict[str, Any]) -> dict[str, Any]:
    init()
    clean = models.finalize(type_, data)
    ok, msg = models.validate(type_, clean)
    if not ok:
        raise ValueError(msg)
    with _LOCK:
        conn = _conn()
        try:
            cur = conn.execute(
                "INSERT INTO cards(type, headword, summary, payload, created_at, last_exported_at)"
                " VALUES(?,?,?,?,?,NULL)",
                (type_, models.card_name(clean), models.summary(clean),
                 json.dumps(clean, ensure_ascii=False), now_str()),
            )
            conn.commit()
            card_id = cur.lastrowid
            row = conn.execute("SELECT * FROM cards WHERE id=?", (card_id,)).fetchone()
            return _row_to_dict(row)
        finally:
            conn.close()


def update(card_id: int, type_: str, data: dict[str, Any]) -> dict[str, Any]:
    """就地改写一张已有卡片（卡片编辑页用）。

    created_at 与 last_exported_at 都保留原值：改内容不等于「没导出过」，
    统计口径不因编辑而变。若这张卡以前导出过，界面会提醒重新导出。
    """
    init()
    clean = models.finalize(type_, data)
    ok, msg = models.validate(type_, clean)
    if not ok:
        raise ValueError(msg)
    with _LOCK:
        conn = _conn()
        try:
            cur = conn.execute(
                "UPDATE cards SET type=?, headword=?, summary=?, payload=? WHERE id=?",
                (type_, models.card_name(clean), models.summary(clean),
                 json.dumps(clean, ensure_ascii=False), int(card_id)),
            )
            conn.commit()
            if cur.rowcount == 0:
                raise ValueError("卡片不存在，可能已被删除")
            row = conn.execute("SELECT * FROM cards WHERE id=?", (int(card_id),)).fetchone()
            return _row_to_dict(row)
        finally:
            conn.close()


def list_all() -> list[dict[str, Any]]:
    init()
    conn = _conn()
    try:
        rows = conn.execute("SELECT * FROM cards ORDER BY id DESC").fetchall()
        return [_row_to_dict(r) for r in rows]
    finally:
        conn.close()


def get_many(ids: Iterable[int]) -> list[dict[str, Any]]:
    init()
    id_list = [int(i) for i in ids]
    if not id_list:
        return []
    conn = _conn()
    try:
        q = ",".join("?" * len(id_list))
        rows = conn.execute(f"SELECT * FROM cards WHERE id IN ({q}) ORDER BY id", id_list).fetchall()
        return [_row_to_dict(r) for r in rows]
    finally:
        conn.close()


def delete(ids: Iterable[int]) -> int:
    init()
    id_list = [int(i) for i in ids]
    if not id_list:
        return 0
    with _LOCK:
        conn = _conn()
        try:
            q = ",".join("?" * len(id_list))
            cur = conn.execute(f"DELETE FROM cards WHERE id IN ({q})", id_list)
            conn.commit()
            return cur.rowcount
        finally:
            conn.close()


def mark_exported(ids: Iterable[int], stamp: str | None = None) -> int:
    init()
    id_list = [int(i) for i in ids]
    if not id_list:
        return 0
    stamp = stamp or now_str()
    with _LOCK:
        conn = _conn()
        try:
            q = ",".join("?" * len(id_list))
            cur = conn.execute(f"UPDATE cards SET last_exported_at=? WHERE id IN ({q})",
                               [stamp, *id_list])
            conn.commit()
            return cur.rowcount
        finally:
            conn.close()


def clear_export(ids: Iterable[int]) -> int:
    init()
    id_list = [int(i) for i in ids]
    if not id_list:
        return 0
    with _LOCK:
        conn = _conn()
        try:
            q = ",".join("?" * len(id_list))
            cur = conn.execute(f"UPDATE cards SET last_exported_at=NULL WHERE id IN ({q})", id_list)
            conn.commit()
            return cur.rowcount
        finally:
            conn.close()


def stats() -> dict[str, Any]:
    init()
    conn = _conn()
    try:
        total = conn.execute("SELECT COUNT(*) c FROM cards").fetchone()["c"]
        unexported = conn.execute(
            "SELECT COUNT(*) c FROM cards WHERE last_exported_at IS NULL").fetchone()["c"]
        by_type = {t: 0 for t in models.CARD_TYPES}
        for row in conn.execute("SELECT type, COUNT(*) c FROM cards GROUP BY type"):
            by_type[row["type"]] = row["c"]
        return {"total": total, "unexported": unexported, "by_type": by_type}
    finally:
        conn.close()


def build_csv(ids: Iterable[int]) -> tuple[str, int]:
    """生成 Anki 可导入的 CSV 文本（Front / Back 两列，内联样式 HTML）。

    与预览共用 renderer.render_pair，保证显示一致。
    """
    cards = get_many(ids)
    if not cards:
        raise ValueError("没有选中任何卡片")
    rows = []
    for c in cards:
        pair = renderer.render_pair(c["payload"])
        rows.append((pair["front"], pair["back"]))
    return _to_csv(rows), len(rows)


def _to_csv(rows: list[tuple[str, str]]) -> str:
    import csv
    import io

    buf = io.StringIO()
    writer = csv.writer(buf, quoting=csv.QUOTE_ALL, lineterminator="\n")
    for front, back in rows:
        writer.writerow([_one_line(front), _one_line(back)])
    return buf.getvalue()


def _one_line(fragment: str) -> str:
    return " ".join(str(fragment).split())
