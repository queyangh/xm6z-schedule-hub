"""Background auto-sync engine: periodic polling, token keepalive, smart semester archival,
dedup ledger, Server-Sent Events (SSE) push to UI, and optional mobile Webhook alerts."""

from __future__ import annotations

import asyncio
import datetime
import json
import re
import shutil
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from backend.parsers.bell_schedule_parser import parse_bell_schedule_file
from backend.parsers.invigilation_parser import parse_invigilation_file
from backend.parsers.timetable_parser import parse_timetable_file
from backend.parsers.workbook import infer_campus_from_text
from backend.services.store import (
    BELLS_DIR,
    DATA_DIR,
    TIMETABLES_DIR,
    auto_classify_excel,
    store,
)
from backend.services.topeti_client import KEY_PUBLISHERS, portal_session

CONFIG_FILE = DATA_DIR / ".auto_sync_config.json"
STATE_FILE = DATA_DIR / ".auto_sync_state.json"
ARCHIVE_DIR = DATA_DIR / "archive"

DEFAULT_CONFIG: dict[str, Any] = {
    "enabled": True,
    "interval_seconds": 300,  # Default: check every 5 minutes
    "auto_import_invigilation": True,
    "auto_import_primary_timetable": True,
    "only_key_publishers_for_timetable": True,  # 吴晨强 / 刘舜 / 刘艳
    "focus_teacher": "",  # Optional teacher name to highlight in alerts
    "webhook_url": "",  # Optional Bark / WeCom / DingTalk / Feishu / custom webhook
}


def extract_semester_key(text: str) -> str:
    """Extract normalized semester identifier like '2026-2027-1' or '2026-2027-2'."""
    y1, y2 = None, None
    m4 = re.search(r"(20\d{2})\s*[-—–]+\s*(20\d{2})", text)
    if m4:
        y1, y2 = int(m4.group(1)), int(m4.group(2))
    else:
        m2 = re.search(r"(\d{2})\s*[-—–]+\s*(\d{2})", text)
        if m2:
            a, b = 2000 + int(m2.group(1)), 2000 + int(m2.group(2))
            if 2020 <= a <= 2040 and b == a + 1:
                y1, y2 = a, b
    if y1 is None:
        return ""

    term = ""
    if any(k in text for k in ("第一学期", "上学期", "上初中", "高一上", "高二上", "高三上")):
        term = "1"
    elif any(k in text for k in ("第二学期", "下学期", "下初中", "高一下", "高二下", "高三下")):
        term = "2"
    return f"{y1}-{y2}-{term}" if term else f"{y1}-{y2}"


def _is_primary_timetable_notice(title: str, filename: str, author: str, only_key_pub: bool) -> bool:
    """Return True only for a semester's primary timetable / bell schedule (not temp adjustments)."""
    combined = title + " " + filename
    # Reject temporary adjustments, single-day schedules, summer schedules, midterm bell schedules
    if any(
        k in combined
        for k in ("调整", "临时", "调课", "暑假", "补课", "期中", "月考", "阶段考", "阶段检测", "监考")
    ):
        return False
    if re.search(r"\d{1,2}月\d{1,2}日.*课(?:程)?表", title):
        return False
    if not any(k in combined for k in ("课程表", "课表", "作息表", "作息时间表", "课程、作息")):
        return False
    if only_key_pub and author and author not in KEY_PUBLISHERS:
        # Still allow if title explicitly names a campus + 学年 + 学期
        if not ("学年" in title and "学期" in title):
            return False
    return True


def _send_webhook(webhook_url: str, title: str, body: str) -> str:
    """Send push notification via Bark, WeCom, DingTalk, Feishu, or generic JSON webhook."""
    url = webhook_url.strip()
    if not url:
        return ""
    try:
        # Bark (https://api.day.app/<key>/...)
        if "day.app" in url or "/bark/" in url.lower():
            base = url.rstrip("/")
            push_url = f"{base}/{urllib.parse.quote(title)}/{urllib.parse.quote(body)}"
            req = urllib.request.Request(push_url, method="GET")
            with urllib.request.urlopen(req, timeout=10) as r:
                return f"Bark({r.status})"

        # WeCom (企业微信机器人)
        if "qyapi.weixin.qq.com" in url:
            payload = {"msgtype": "markdown", "markdown": {"content": f"### {title}\n{body}"}}
        # DingTalk (钉钉机器人)
        elif "oapi.dingtalk.com" in url:
            payload = {"msgtype": "markdown", "markdown": {"title": title, "text": f"### {title}\n{body}"}}
        # Feishu / Lark (飞书机器人)
        elif "open.feishu.cn" in url or "open.larksuite.com" in url:
            payload = {"msgtype": "text", "content": {"text": f"{title}\n{body}"}}
        else:
            payload = {"title": title, "message": body, "source": "xm6z-schedule-hub"}

        req = urllib.request.Request(
            url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            method="POST",
            headers={"Content-Type": "application/json; charset=utf-8"},
        )
        with urllib.request.urlopen(req, timeout=10) as r:
            return f"HTTP({r.status})"
    except Exception as e:
        return f"推送失败: {e}"


class AutoSyncEngine:
    def __init__(self) -> None:
        self.config: dict[str, Any] = dict(DEFAULT_CONFIG)
        self.state: dict[str, Any] = {
            "imported_paths": [],
            "imported_filenames": [],
            "campus_timetable_terms": {},
            "campus_bell_terms": {},
            "logs": [],
            "recent_events": [],
            "next_event_id": 1,
            "last_check_at": "",
            "last_import_at": "",
            "last_error": "",
        }
        self._task: asyncio.Task[Any] | None = None
        self._running_check = False
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()
        self._load_config()
        self._load_state()
        self._seed_existing_files()

    def _load_config(self) -> None:
        if CONFIG_FILE.exists():
            try:
                saved = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
                self.config.update({k: v for k, v in saved.items() if k in DEFAULT_CONFIG})
            except Exception:
                pass
        if not self.config.get("focus_teacher") and portal_session.realname:
            self.config["focus_teacher"] = portal_session.realname

    def _save_config(self) -> None:
        CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        CONFIG_FILE.write_text(json.dumps(self.config, ensure_ascii=False, indent=2), encoding="utf-8")

    def _load_state(self) -> None:
        if STATE_FILE.exists():
            try:
                saved = json.loads(STATE_FILE.read_text(encoding="utf-8"))
                self.state.update(saved)
            except Exception:
                pass

    def _save_state(self) -> None:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        # Keep bounded log & event history
        self.state["logs"] = self.state.get("logs", [])[:40]
        self.state["recent_events"] = self.state.get("recent_events", [])[:25]
        STATE_FILE.write_text(json.dumps(self.state, ensure_ascii=False, indent=2), encoding="utf-8")

    def _seed_existing_files(self) -> None:
        """Register already-present files in data/ so initial auto-sync doesn't duplicate them."""
        known_names = set(self.state.get("imported_filenames") or [])
        tt_terms = dict(self.state.get("campus_timetable_terms") or {})
        bell_terms = dict(self.state.get("campus_bell_terms") or {})

        for grp_name, items in store.sources.items():
            for item in items:
                fn = item.get("filename", "")
                if not fn:
                    continue
                known_names.add(fn)
                campus = item.get("campus") or infer_campus_from_text(fn)
                term = extract_semester_key(fn)
                if grp_name == "timetables" and campus != "未知校区" and term:
                    tt_terms.setdefault(campus, term)
                elif grp_name == "bell_schedules" and campus != "未知校区" and term:
                    bell_terms.setdefault(campus, term)

        # Infer 初中部 2026年9月1日作息时间表 term if needed
        if "初中部" in tt_terms and "初中部" not in bell_terms:
            bell_terms["初中部"] = tt_terms["初中部"]

        self.state["imported_filenames"] = sorted(known_names)
        self.state["campus_timetable_terms"] = tt_terms
        self.state["campus_bell_terms"] = bell_terms
        self._save_state()

    def update_config(self, patch: dict[str, Any]) -> dict[str, Any]:
        for k, v in patch.items():
            if k not in DEFAULT_CONFIG:
                continue
            if k == "interval_seconds":
                v = max(60, min(7200, int(v)))
            self.config[k] = v
        self._save_config()
        return self.status_dict()

    def status_dict(self) -> dict[str, Any]:
        return {
            "config": dict(self.config),
            "worker_active": self._task is not None and not self._task.done(),
            "checking_now": self._running_check,
            "session_logged_in": portal_session.is_logged_in(),
            "last_check_at": self.state.get("last_check_at", ""),
            "last_import_at": self.state.get("last_import_at", ""),
            "last_error": self.state.get("last_error", ""),
            "campus_timetable_terms": self.state.get("campus_timetable_terms", {}),
            "logs": self.state.get("logs", [])[:20],
            "recent_events": self.state.get("recent_events", [])[:10],
        }

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=20)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        self._subscribers.discard(q)

    def _emit_event(self, event_type: str, summary: str, details: dict[str, Any]) -> None:
        eid = int(self.state.get("next_event_id") or 1)
        self.state["next_event_id"] = eid + 1
        ev = {
            "id": eid,
            "type": event_type,
            "summary": summary,
            "details": details,
            "at": datetime.datetime.now().isoformat(timespec="seconds"),
        }
        self.state.setdefault("recent_events", []).insert(0, ev)
        for q in list(self._subscribers):
            try:
                q.put_nowait(ev)
            except asyncio.QueueFull:
                pass

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _loop(self) -> None:
        # Short initial delay so server finishes startup cleanly
        await asyncio.sleep(3)
        while True:
            try:
                if self.config.get("enabled") and portal_session.is_logged_in():
                    await self.run_check_once(trigger="auto")
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.state["last_error"] = str(e)
                self._save_state()

            # Sleep in 5-second slices so interval changes take effect quickly
            waited = 0
            while waited < max(60, int(self.config.get("interval_seconds", 300))):
                await asyncio.sleep(5)
                waited += 5
                if waited >= max(60, int(self.config.get("interval_seconds", 300))):
                    break

    async def run_check_once(self, trigger: str = "manual") -> dict[str, Any]:
        """Run one sync cycle in a worker thread to avoid blocking FastAPI's event loop."""
        if self._running_check:
            return {"ok": False, "message": "正在巡检中，请稍候..."}
        if not portal_session.is_logged_in():
            return {"ok": False, "message": "尚未登录学校平台，跳过巡检"}

        self._running_check = True
        try:
            result = await asyncio.to_thread(self._sync_once_blocking, trigger)
            return result
        finally:
            self._running_check = False

    def _maybe_refresh_token(self) -> None:
        """Refresh accesstoken periodically so the session stays alive 24/7."""
        now_ms = int(datetime.datetime.now().timestamp() * 1000)
        exp = portal_session.token_expired_at or 0
        need_refresh = False
        if exp and (exp - now_ms) < 20 * 60 * 1000:
            need_refresh = True
        elif portal_session.last_refreshed_at:
            try:
                last_dt = datetime.datetime.fromisoformat(portal_session.last_refreshed_at)
                if (datetime.datetime.now() - last_dt).total_seconds() >= 15 * 60:
                    need_refresh = True
            except ValueError:
                need_refresh = True
        else:
            need_refresh = True

        if need_refresh:
            portal_session.refresh_token()

    def _archive_campus_files(self, folder: Path, campus: str, old_term: str) -> list[str]:
        archived: list[str] = []
        dest = ARCHIVE_DIR / (old_term or "previous")
        dest.mkdir(parents=True, exist_ok=True)
        for p in list(folder.iterdir()):
            if not p.is_file() or p.name.startswith("."):
                continue
            if infer_campus_from_text(p.name) == campus:
                shutil.move(str(p), str(dest / p.name))
                archived.append(p.name)
        return archived

    def _sync_once_blocking(self, trigger: str) -> dict[str, Any]:
        now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.state["last_check_at"] = now_str
        self.state["last_error"] = ""

        # Step 1: Proactive token keepalive
        try:
            self._maybe_refresh_token()
        except Exception:
            pass

        if not portal_session.is_logged_in():
            msg = "学校平台登录会话已过期（code=10001），请重新登录一次以恢复自动监听。"
            self.state["last_error"] = msg
            self._append_log(now_str, trigger, 0, [], [], msg)
            self._emit_event("session_expired", msg, {})
            self._save_state()
            return {"ok": False, "message": msg}

        # Step 2: Query latest page of 最新通知 (newest 30 items covers recent notices rapidly)
        try:
            res = portal_session.query_notices(pagesize=30, filter_mode="all")
        except Exception as e:
            msg = str(e)
            self.state["last_error"] = msg
            self._append_log(now_str, trigger, 0, [], [], msg)
            if "10001" in msg:
                self._emit_event("session_expired", msg, {})
            self._save_state()
            return {"ok": False, "message": msg}

        notices = res.get("notices") or []
        known_paths = set(self.state.get("imported_paths") or [])
        known_names = set(self.state.get("imported_filenames") or [])
        # Also include currently loaded filenames in store
        for grp in store.sources.values():
            for item in grp:
                known_names.add(item["filename"])

        tt_terms = dict(self.state.get("campus_timetable_terms") or {})
        bell_terms = dict(self.state.get("campus_bell_terms") or {})

        imported_items: list[dict[str, Any]] = []
        skipped_items: list[str] = []

        for n in notices:
            title = n.get("title", "")
            author = n.get("author", "")
            cat = n.get("category", "other")
            excel_atts = [a for a in (n.get("attachments") or []) if a.get("is_excel")]
            if not excel_atts:
                continue

            if cat == "temp_adjustment":
                skipped_items.append(f"忽略临时调课：{title}")
                continue

            for att in excel_atts:
                fname = att["name"]
                fpath = att["path"]
                if fpath in known_paths or fname in known_names:
                    continue

                # Case A: Invigilation table
                if cat == "invigilation" and self.config.get("auto_import_invigilation", True):
                    if any(k in fname for k in ("模板", "报名", "培训", "回执", "统计")):
                        skipped_items.append(f"跳过非监考表附件：{fname}")
                        known_paths.add(fpath)
                        continue
                    try:
                        raw = portal_session.download_attachment(fpath)
                        # Content-level validation: only save if it actually parses >= 1 real invigilation record!
                        with tempfile.NamedTemporaryFile(suffix=Path(fname).suffix or ".xlsx") as tf:
                            tf.write(raw)
                            tf.flush()
                            probe = parse_invigilation_file(tf.name, filename=fname)
                        if not probe.get("records"):
                            skipped_items.append(f"跳过无监考记录的表格：{fname}")
                            known_paths.add(fpath)
                            continue
                        saved = store.save_uploaded_file(raw, fname, category="invigilation")
                        known_paths.add(fpath)
                        known_names.add(saved["filename"])
                        imported_items.append(
                            {
                                "filename": saved["filename"],
                                "category": "invigilation",
                                "notice_title": title,
                                "author": author,
                                "ctime": n.get("ctime", ""),
                            }
                        )
                    except Exception as e:
                        skipped_items.append(f"导入失败 {fname}: {e}")
                    continue

                # Case B: New semester primary timetable / bell schedule
                if cat == "timetable_or_bell" and self.config.get("auto_import_primary_timetable", True):
                    if not _is_primary_timetable_notice(
                        title,
                        fname,
                        author,
                        bool(self.config.get("only_key_publishers_for_timetable", True)),
                    ):
                        skipped_items.append(f"跳过非主版本课表：{title} ({fname})")
                        continue

                    campus = infer_campus_from_text(title + " " + fname + " " + n.get("author_campus", ""))
                    term = extract_semester_key(title + " " + fname)
                    is_bell = "作息" in fname and "课" not in fname
                    term_map = bell_terms if is_bell else tt_terms

                    # Only accept FIRST schedule per (campus, semester)!
                    if campus != "未知校区" and term and term_map.get(campus) == term:
                        skipped_items.append(f"本学期已存在主表（只认第一份）：{fname}")
                        known_paths.add(fpath)
                        continue

                    try:
                        raw = portal_session.download_attachment(fpath)
                        detected_cat = auto_classify_excel(raw, fname)
                        # Content-level validation before archiving/saving!
                        with tempfile.NamedTemporaryFile(suffix=Path(fname).suffix or ".xlsx") as tf:
                            tf.write(raw)
                            tf.flush()
                            if detected_cat == "timetable":
                                probe_tt = parse_timetable_file(tf.name, filename=fname)
                                if not probe_tt.get("slots"):
                                    skipped_items.append(f"跳过无有效排课的表格：{fname}")
                                    known_paths.add(fpath)
                                    continue
                            elif detected_cat == "bell_schedule":
                                probe_b = parse_bell_schedule_file(tf.name, filename=fname)
                                if not probe_b.get("tables"):
                                    skipped_items.append(f"跳过无有效作息的表格：{fname}")
                                    known_paths.add(fpath)
                                    continue
                        # If a genuinely NEW semester arrived, archive previous semester files for this campus
                        archived = []
                        if campus != "未知校区" and term and campus in term_map and term_map[campus] != term:
                            old_term = term_map[campus]
                            folder = BELLS_DIR if detected_cat == "bell_schedule" else TIMETABLES_DIR
                            archived = self._archive_campus_files(folder, campus, old_term)

                        saved = store.save_uploaded_file(raw, fname, category=detected_cat)
                        known_paths.add(fpath)
                        known_names.add(saved["filename"])
                        if campus != "未知校区" and term:
                            if detected_cat == "bell_schedule":
                                bell_terms[campus] = term
                            elif detected_cat == "timetable":
                                tt_terms[campus] = term

                        imported_items.append(
                            {
                                "filename": saved["filename"],
                                "category": detected_cat,
                                "notice_title": title,
                                "author": author,
                                "ctime": n.get("ctime", ""),
                                "archived": archived,
                            }
                        )
                    except Exception as e:
                        skipped_items.append(f"导入失败 {fname}: {e}")

        self.state["imported_paths"] = sorted(known_paths)
        self.state["imported_filenames"] = sorted(known_names)
        self.state["campus_timetable_terms"] = tt_terms
        self.state["campus_bell_terms"] = bell_terms

        if imported_items:
            self.state["last_import_at"] = now_str
            names_str = "、".join(x["filename"] for x in imported_items)
            summary = f"自动同步到 {len(imported_items)} 份新表格：{names_str}"

            # Check if focus_teacher has new invigilation duties!
            focus_name = (self.config.get("focus_teacher") or "").strip()
            focus_hits: list[str] = []
            if focus_name:
                t_data = store.get_teacher(focus_name)
                if t_data:
                    new_fnames = {x["filename"] for x in imported_items}
                    for inv in t_data.get("invigilations", []):
                        if inv.get("source_file") in new_fnames:
                            c_warn = (
                                " ⚠️有跨年段撞课"
                                if any(not c.get("same_grade_exam") for c in inv.get("conflicts", []))
                                else ""
                            )
                            focus_hits.append(
                                f"{inv['date_display']}({inv['weekday_label']}) {inv['time_label']} "
                                f"[{inv['role']}] {inv['subject']} @ {inv['location']}{c_warn}"
                            )

            webhook_status = ""
            if self.config.get("webhook_url"):
                body_lines = [f"- {x['notice_title']}（{x['author']}）→ `{x['filename']}`" for x in imported_items]
                if focus_hits:
                    body_lines.append(f"\n🎯 **{focus_name} 新监考安排**：")
                    body_lines.extend(f"- {h}" for h in focus_hits)
                webhook_status = _send_webhook(
                    self.config["webhook_url"],
                    f"厦门六中教务更新（新增 {len(imported_items)} 份）",
                    "\n".join(body_lines),
                )

            self._emit_event(
                "new_imports",
                summary,
                {
                    "items": imported_items,
                    "focus_teacher": focus_name,
                    "focus_hits": focus_hits,
                    "webhook_status": webhook_status,
                },
            )

        self._append_log(now_str, trigger, len(notices), imported_items, skipped_items, "")
        self._save_state()

        return {
            "ok": True,
            "checked_notices": len(notices),
            "imported_count": len(imported_items),
            "imported": imported_items,
            "skipped": skipped_items,
            "checked_at": now_str,
        }

    def _append_log(
        self,
        at: str,
        trigger: str,
        checked: int,
        imported: list[dict[str, Any]],
        skipped: list[str],
        error: str,
    ) -> None:
        self.state.setdefault("logs", []).insert(
            0,
            {
                "at": at,
                "trigger": trigger,
                "checked": checked,
                "imported": [x["filename"] for x in imported],
                "skipped_count": len(skipped),
                "error": error,
            },
        )


auto_sync_engine = AutoSyncEngine()
