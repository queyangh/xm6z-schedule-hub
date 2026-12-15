"""SQLite FTS5 (trigram) full-text archive for historical school notices & attachments."""

from __future__ import annotations

import datetime
import json
import re
import sqlite3
import time
from pathlib import Path
from typing import Any

from backend.services.store import DATA_DIR

ARCHIVE_DB_PATH = DATA_DIR / ".notice_archive.db"

_CN_ID_RE = re.compile(
    r"(?<!\d)([1-9]\d{5})(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}([\dXx])(?!\d)"
)


def _mask_ids(text: str) -> str:
    return _CN_ID_RE.sub(lambda m: f"{m.group(1)}***********{m.group(2)}", text)


def _snippet_around(text: str, needle: str, max_hits: int = 3, radius: int = 75) -> list[str]:
    if not text or not needle:
        return []
    hits: list[str] = []
    for line in text.splitlines():
        if needle in line:
            ln = _mask_ids(re.sub(r"\s+", " ", line).strip())
            if len(ln) > 200:
                idx = ln.find(needle)
                s = max(0, idx - radius)
                e = min(len(ln), idx + len(needle) + radius)
                ln = ("..." if s > 0 else "") + ln[s:e] + ("..." if e < len(ln) else "")
            if ln not in hits:
                hits.append(ln)
            if len(hits) >= max_hits:
                break
    return hits


class NoticeArchive:
    """Persistent SQLite FTS5 archive for millisecond search across semesters."""

    def __init__(self, db_path: Path = ARCHIVE_DB_PATH) -> None:
        self.db_path = db_path
        self._initialized = False

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=15)
        conn.row_factory = sqlite3.Row
        if not self._initialized:
            self._init_schema(conn)
            self._initialized = True
        return conn

    def _init_schema(self, conn: sqlite3.Connection) -> None:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS notices (
                approving_id TEXT PRIMARY KEY,
                widget TEXT NOT NULL,
                title TEXT NOT NULL,
                author TEXT NOT NULL DEFAULT '',
                orgname TEXT NOT NULL DEFAULT '',
                ctime TEXT NOT NULL DEFAULT '',
                ctime_ms INTEGER NOT NULL DEFAULT 0,
                category TEXT NOT NULL DEFAULT 'other',
                body_text TEXT NOT NULL DEFAULT '',
                attachments_names TEXT NOT NULL DEFAULT '',
                attachments_json TEXT NOT NULL DEFAULT '[]',
                attachments_text TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_notices_ctime ON notices(ctime_ms DESC)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_notices_widget ON notices(widget)")
        conn.execute(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS notices_fts USING fts5(
                approving_id UNINDEXED,
                widget,
                title,
                author,
                orgname,
                body_text,
                attachments_names,
                attachments_text,
                tokenize='trigram'
            )
            """
        )
        conn.commit()

    def upsert_many(self, items: list[dict[str, Any]]) -> int:
        """Insert or update notices + extracted attachment texts in SQLite FTS5. Returns count."""
        if not items:
            return 0
        now_iso = datetime.datetime.now().isoformat(timespec="seconds")
        conn = self._connect()
        count = 0
        try:
            with conn:
                for it in items:
                    aid = str(it.get("approvingId") or it.get("approving_id") or "").strip()
                    if not aid:
                        continue
                    widget = str(it.get("widget") or "")
                    title = str(it.get("title") or "")
                    author = str(it.get("author") or "")
                    orgname = str(it.get("orgname") or "")
                    ctime = str(it.get("ctime") or "")
                    ctime_ms = int(it.get("ctime_ms") or 0)
                    category = str(it.get("category") or "other")
                    body_text = str(it.get("body_text") or "")
                    atts = it.get("attachments") or []
                    att_names = " | ".join(a.get("name", "") for a in atts if isinstance(a, dict))
                    att_json = json.dumps(atts, ensure_ascii=False)
                    att_text = str(it.get("attachments_text") or "")

                    # Preserve existing attachments_text if caller didn't re-extract it
                    if not att_text:
                        row = conn.execute(
                            "SELECT attachments_text FROM notices WHERE approving_id = ?", (aid,)
                        ).fetchone()
                        if row and row["attachments_text"]:
                            att_text = row["attachments_text"]

                    conn.execute(
                        """
                        INSERT INTO notices (
                            approving_id, widget, title, author, orgname, ctime, ctime_ms,
                            category, body_text, attachments_names, attachments_json, attachments_text, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(approving_id) DO UPDATE SET
                            widget=excluded.widget,
                            title=excluded.title,
                            author=excluded.author,
                            orgname=excluded.orgname,
                            ctime=excluded.ctime,
                            ctime_ms=excluded.ctime_ms,
                            category=excluded.category,
                            body_text=excluded.body_text,
                            attachments_names=excluded.attachments_names,
                            attachments_json=excluded.attachments_json,
                            attachments_text=CASE
                                WHEN length(excluded.attachments_text) > 0 THEN excluded.attachments_text
                                ELSE notices.attachments_text
                            END,
                            updated_at=excluded.updated_at
                        """,
                        (
                            aid, widget, title, author, orgname, ctime, ctime_ms,
                            category, body_text, att_names, att_json, att_text, now_iso,
                        ),
                    )
                    conn.execute("DELETE FROM notices_fts WHERE approving_id = ?", (aid,))
                    conn.execute(
                        """
                        INSERT INTO notices_fts (
                            approving_id, widget, title, author, orgname, body_text, attachments_names, attachments_text
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (aid, widget, title, author, orgname, body_text, att_names, att_text),
                    )
                    count += 1
        finally:
            conn.close()
        return count

    def stats(self) -> dict[str, Any]:
        conn = self._connect()
        try:
            total = conn.execute("SELECT COUNT(*) AS c FROM notices").fetchone()["c"]
            by_widget = {
                r["widget"]: r["c"]
                for r in conn.execute("SELECT widget, COUNT(*) AS c FROM notices GROUP BY widget").fetchall()
            }
            latest = conn.execute(
                "SELECT ctime FROM notices ORDER BY ctime_ms DESC LIMIT 1"
            ).fetchone()
            oldest = conn.execute(
                "SELECT ctime FROM notices WHERE ctime_ms > 0 ORDER BY ctime_ms ASC LIMIT 1"
            ).fetchone()
            return {
                "total_indexed": total,
                "by_widget": by_widget,
                "newest_ctime": latest["ctime"] if latest else "",
                "oldest_ctime": oldest["ctime"] if oldest else "",
                "db_path": str(self.db_path),
            }
        finally:
            conn.close()

    def search(
        self,
        query: str,
        widget: str = "",
        author: str = "",
        days: int = 0,
        limit: int = 20,
    ) -> dict[str, Any]:
        """Search archived notices & attachments in milliseconds using SQLite FTS5 trigram."""
        t0 = time.perf_counter()
        q = (query or "").strip()
        if not q and not widget and not author:
            return {"ok": False, "error": "请提供搜索关键词 query（或 widget/author）。"}

        conn = self._connect()
        try:
            total_indexed = conn.execute("SELECT COUNT(*) AS c FROM notices").fetchone()["c"]
            where_clauses: list[str] = []
            params: list[Any] = []

            if widget:
                where_clauses.append("n.widget LIKE ?")
                params.append(f"%{widget.strip()}%")
            if author:
                where_clauses.append("n.author LIKE ?")
                params.append(f"%{author.strip()}%")
            if days and days > 0:
                cutoff_ms = int((datetime.datetime.now() - datetime.timedelta(days=int(days))).timestamp() * 1000)
                where_clauses.append("n.ctime_ms >= ?")
                params.append(cutoff_ms)

            q_no_space = re.sub(r"\s+", "", q)
            if q and len(q_no_space) >= 3:
                # FTS5 trigram phrase match (supports multiple space-separated terms)
                terms = [t.strip() for t in q.split() if t.strip()]
                fts_expr = " AND ".join('"' + t.replace('"', '""') + '"' for t in terms)
                sql = """
                    SELECT n.*
                    FROM notices_fts f
                    JOIN notices n ON n.approving_id = f.approving_id
                    WHERE notices_fts MATCH ?
                """
                q_params: list[Any] = [fts_expr]
                if where_clauses:
                    sql += " AND " + " AND ".join(where_clauses)
                sql += " ORDER BY n.ctime_ms DESC LIMIT ?"
                q_params.extend(params + [max(1, min(limit, 50))])
                rows = conn.execute(sql, q_params).fetchall()
            else:
                if q:
                    like_p = f"%{q}%"
                    where_clauses.append(
                        "(n.title LIKE ? OR n.author LIKE ? OR n.body_text LIKE ? OR n.attachments_names LIKE ? OR n.attachments_text LIKE ?)"
                    )
                    params.extend([like_p, like_p, like_p, like_p, like_p])
                sql = "SELECT n.* FROM notices n"
                if where_clauses:
                    sql += " WHERE " + " AND ".join(where_clauses)
                sql += " ORDER BY n.ctime_ms DESC LIMIT ?"
                params.append(max(1, min(limit, 50)))
                rows = conn.execute(sql, params).fetchall()

            results: list[dict[str, Any]] = []
            needle = q.split()[0] if q else ""
            for r in rows:
                atts = []
                try:
                    atts = [a.get("name", "") for a in json.loads(r["attachments_json"] or "[]")]
                except Exception:
                    pass
                body_snips = _snippet_around(r["body_text"], needle, max_hits=2) if needle else []
                att_snips = _snippet_around(r["attachments_text"], needle, max_hits=3) if needle else []
                results.append(
                    {
                        "approvingId": r["approving_id"],
                        "widget": r["widget"],
                        "title": r["title"],
                        "author": r["author"],
                        "orgname": r["orgname"],
                        "ctime": r["ctime"],
                        "category": r["category"],
                        "attachments": atts,
                        "body_snippets": body_snips,
                        "attachment_snippets": att_snips,
                    }
                )

            elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
            return {
                "ok": True,
                "query": q,
                "elapsed_ms": elapsed_ms,
                "total_indexed": total_indexed,
                "matched_count": len(results),
                "results": results,
            }
        finally:
            conn.close()


notice_archive = NoticeArchive()
