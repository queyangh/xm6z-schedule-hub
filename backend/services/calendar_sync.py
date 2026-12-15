"""Multi-backend calendar integration (Google Calendar CLI, macOS Apple Calendar, RFC5545 .ics)."""

from __future__ import annotations

import datetime
import json
import re
import shutil
import subprocess
import sys
import urllib.parse
import uuid
from pathlib import Path
from typing import Any

from backend.services.store import DATA_DIR, store

EXPORTS_DIR = DATA_DIR / "exports"
TZ_OFFSET = "+08:00"
TZ_NAME = "Asia/Shanghai"


def _parse_dt_flex(raw: str) -> datetime.datetime:
    s = raw.strip().replace("/", "-")
    # Handle ISO with Z or +08:00
    s_no_tz = re.sub(r"(Z|[+-]\d{2}:\d{2})$", "", s)
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
        try:
            dt = datetime.datetime.strptime(s_no_tz, fmt)
            if fmt == "%Y-%m-%d":
                dt = dt.replace(hour=9, minute=0)
            return dt
        except ValueError:
            continue
    raise ValueError(f"无法解析时间格式：{raw}（请使用 YYYY-MM-DD HH:MM）")


def _to_rfc3339(dt: datetime.datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%S") + TZ_OFFSET


def _gcal_quick_url(title: str, start_dt: datetime.datetime, end_dt: datetime.datetime, location: str, desc: str) -> str:
    dates = f"{start_dt.strftime('%Y%m%dT%H%M%S')}/{end_dt.strftime('%Y%m%dT%H%M%S')}"
    params = urllib.parse.urlencode(
        {
            "action": "TEMPLATE",
            "text": title,
            "dates": dates,
            "ctz": TZ_NAME,
            "location": location or "",
            "details": desc or "",
        }
    )
    return f"https://calendar.google.com/calendar/render?{params}"


def _ics_escape(text: str) -> str:
    return (
        (text or "")
        .replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def _write_ics_file(normalized_events: list[dict[str, Any]], filename_prefix: str = "xm6z_events") -> Path:
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = EXPORTS_DIR / f"{filename_prefix}_{ts}.ics"
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//XM6Z Schedule Hub//MCP Calendar Sync//CN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
    ]
    now_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    for ev in normalized_events:
        s_dt: datetime.datetime = ev["start_dt"]
        e_dt: datetime.datetime = ev["end_dt"]
        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:{uuid.uuid4()}@xm6z-schedule-hub",
                f"DTSTAMP:{now_utc}",
                f"DTSTART;TZID={TZ_NAME}:{s_dt.strftime('%Y%m%dT%H%M%S')}",
                f"DTEND;TZID={TZ_NAME}:{e_dt.strftime('%Y%m%dT%H%M%S')}",
                f"SUMMARY:{_ics_escape(ev['title'])}",
                f"LOCATION:{_ics_escape(ev['location'])}",
                f"DESCRIPTION:{_ics_escape(ev['description'])}",
                "BEGIN:VALARM",
                "ACTION:DISPLAY",
                "DESCRIPTION:Reminder",
                "TRIGGER:-PT30M",
                "END:VALARM",
                "END:VEVENT",
            ]
        )
    lines.append("END:VCALENDAR")
    out_path.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")
    return out_path


def detect_calendar_backends() -> dict[str, Any]:
    """Detect available calendar backends (Google Calendar CLI, macOS Apple Calendar, ICS)."""
    backends: dict[str, Any] = {
        "google": {"available": False, "calendars": [], "reason": ""},
        "apple": {"available": False, "reason": ""},
        "ics": {"available": True, "exports_dir": str(EXPORTS_DIR)},
    }

    gcal_bin = shutil.which("gcalendar")
    if gcal_bin:
        try:
            proc = subprocess.run(
                [gcal_bin, "readonly", "calendars", "--json"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if proc.returncode == 0 and proc.stdout.strip().startswith("["):
                cals = json.loads(proc.stdout)
                backends["google"] = {
                    "available": True,
                    "cli": gcal_bin,
                    "calendars": [
                        {
                            "id": c.get("id", ""),
                            "summary": c.get("summary", ""),
                            "primary": bool(c.get("primary")),
                            "timeZone": c.get("timeZone", ""),
                        }
                        for c in cals
                        if isinstance(c, dict)
                    ],
                }
            else:
                backends["google"]["reason"] = (proc.stderr or proc.stdout or "未登录或无权限").strip()[:200]
        except Exception as e:
            backends["google"]["reason"] = str(e)
    else:
        backends["google"]["reason"] = "未检测到 gcalendar CLI"

    if sys.platform == "darwin" and shutil.which("osascript"):
        backends["apple"] = {"available": True, "platform": "macOS Calendar.app"}
    else:
        backends["apple"]["reason"] = "仅 macOS 支持 Apple Calendar"

    recommended = (
        "google" if backends["google"]["available"]
        else "apple" if backends["apple"]["available"]
        else "ics"
    )
    return {"recommended": recommended, "backends": backends}


def _create_google_events(
    normalized: list[dict[str, Any]],
    calendar_id: str = "primary",
) -> dict[str, Any]:
    gcal_bin = shutil.which("gcalendar")
    if not gcal_bin:
        return {"ok": False, "error": "未找到 gcalendar CLI"}

    existing_by_date: dict[str, set[str]] = {}
    created: list[dict[str, Any]] = []
    skipped_dup: list[str] = []
    errors: list[str] = []

    for ev in normalized:
        d_str = ev["start_dt"].strftime("%Y-%m-%d")
        if d_str not in existing_by_date:
            titles: set[str] = set()
            try:
                chk = subprocess.run(
                    [gcal_bin, "readonly", "events", "--calendar", calendar_id, "--date", d_str, "--max", "50", "--json"],
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                if chk.returncode == 0 and chk.stdout.strip().startswith("["):
                    for row in json.loads(chk.stdout):
                        if isinstance(row, dict) and row.get("summary"):
                            titles.add(str(row["summary"]).strip())
            except Exception:
                pass
            existing_by_date[d_str] = titles

        if ev["title"] in existing_by_date[d_str]:
            skipped_dup.append(f"{d_str} {ev['title']}")
            continue

        cmd = [
            gcal_bin,
            "mutate",
            "create",
            "--calendar",
            calendar_id,
            "--title",
            ev["title"],
            "--start",
            _to_rfc3339(ev["start_dt"]),
            "--end",
            _to_rfc3339(ev["end_dt"]),
        ]
        if ev["location"]:
            cmd.extend(["--location", ev["location"]])
        if ev["description"]:
            cmd.extend(["--description", ev["description"]])

        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        if proc.returncode == 0:
            existing_by_date[d_str].add(ev["title"])
            out_txt = (proc.stdout or "").strip()
            link_m = re.search(r"https://\S+", out_txt)
            created.append(
                {
                    "title": ev["title"],
                    "start": _to_rfc3339(ev["start_dt"]),
                    "link": link_m.group(0) if link_m else "",
                }
            )
        else:
            err_msg = (proc.stderr or proc.stdout or "创建失败").strip()
            errors.append(f"{ev['title']}: {err_msg}")
            if "security policy" in err_msg or "authentication" in err_msg.lower():
                break

    return {
        "ok": len(errors) == 0,
        "backend": "google",
        "calendar_id": calendar_id,
        "created_count": len(created),
        "created": created,
        "skipped_duplicates": skipped_dup,
        "errors": errors,
    }


def _as_str(s: str) -> str:
    """Escape a string safely for AppleScript double-quoted literal."""
    return (s or "").replace("\\", "\\\\").replace('"', '\\"').replace("\r", " ").replace("\n", "\\n")


def _create_apple_events(
    normalized: list[dict[str, Any]],
    calendar_name: str = "学校日程",
) -> dict[str, Any]:
    if sys.platform != "darwin" or not shutil.which("osascript"):
        return {"ok": False, "error": "Apple Calendar 仅支持 macOS"}

    cal_escaped = _as_str(calendar_name or "学校日程")
    created: list[dict[str, Any]] = []
    skipped_dup: list[str] = []
    errors: list[str] = []

    for ev in normalized:
        s_dt: datetime.datetime = ev["start_dt"]
        e_dt: datetime.datetime = ev["end_dt"]
        script = f'''
tell application "Calendar"
    if not (exists calendar "{cal_escaped}") then
        make new calendar with properties {{name:"{cal_escaped}"}}
    end if
    tell calendar "{cal_escaped}"
        set sDate to current date
        set year of sDate to {s_dt.year}
        set month of sDate to {s_dt.month}
        set day of sDate to {s_dt.day}
        set hours of sDate to {s_dt.hour}
        set minutes of sDate to {s_dt.minute}
        set seconds of sDate to 0

        set eDate to current date
        set year of eDate to {e_dt.year}
        set month of eDate to {e_dt.month}
        set day of eDate to {e_dt.day}
        set hours of eDate to {e_dt.hour}
        set minutes of eDate to {e_dt.minute}
        set seconds of eDate to 0

        set existingEvents to (every event whose summary is "{_as_str(ev['title'])}" and start date is sDate)
        if (count of existingEvents) > 0 then
            return "DUPLICATE"
        end if
        set newEv to make new event at end with properties {{summary:"{_as_str(ev['title'])}", start date:sDate, end date:eDate, location:"{_as_str(ev['location'])}", description:"{_as_str(ev['description'])}"}}
        tell newEv
            make new display alarm at end with properties {{trigger interval:-30}}
        end tell
        return "CREATED"
    end tell
end tell
'''
        try:
            proc = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=15)
            out = (proc.stdout or "").strip()
            if proc.returncode == 0:
                if out == "DUPLICATE":
                    skipped_dup.append(f"{s_dt.strftime('%Y-%m-%d %H:%M')} {ev['title']}")
                else:
                    created.append({"title": ev["title"], "start": _to_rfc3339(s_dt)})
            else:
                errors.append(f"{ev['title']}: {(proc.stderr or 'AppleScript 错误').strip()}")
        except Exception as e:
            errors.append(f"{ev['title']}: {e}")

    return {
        "ok": len(errors) == 0,
        "backend": "apple",
        "calendar_name": calendar_name or "学校日程",
        "created_count": len(created),
        "created": created,
        "skipped_duplicates": skipped_dup,
        "errors": errors,
    }


def add_events_to_calendar(
    events: list[dict[str, Any]],
    target: str = "auto",
    calendar_name: str = "学校日程",
    google_calendar_id: str = "primary",
    ics_prefix: str = "xm6z_events",
) -> dict[str, Any]:
    """Write normalized events to Google Calendar / Apple Calendar / .ics with dedup & fallback."""
    if not events:
        return {"ok": True, "created_count": 0, "message": "没有需要写入日历的日程。"}

    normalized: list[dict[str, Any]] = []
    for ev in events:
        s_dt = _parse_dt_flex(str(ev["start"]))
        e_raw = str(ev.get("end") or "").strip()
        e_dt = _parse_dt_flex(e_raw) if e_raw else (s_dt + datetime.timedelta(minutes=60))
        if e_dt <= s_dt:
            e_dt = s_dt + datetime.timedelta(minutes=60)
        title = str(ev.get("title") or "学校日程").strip()
        loc = str(ev.get("location") or "").strip()
        desc = str(ev.get("description") or "").strip()
        normalized.append(
            {
                "title": title,
                "start_dt": s_dt,
                "end_dt": e_dt,
                "location": loc,
                "description": desc,
                "google_quick_add_url": _gcal_quick_url(title, s_dt, e_dt, loc, desc),
            }
        )

    ics_path = _write_ics_file(normalized, filename_prefix=ics_prefix)

    chosen = (target or "auto").lower()
    if chosen == "auto":
        det = detect_calendar_backends()
        chosen = det["recommended"]

    result: dict[str, Any] = {"ok": True, "backend": chosen}
    if chosen == "google":
        result = _create_google_events(normalized, calendar_id=google_calendar_id or "primary")
        if not result.get("ok") and target == "auto" and sys.platform == "darwin":
            # Graceful fallback to Apple Calendar if gcalendar mutate is blocked by policy
            apple_res = _create_apple_events(normalized, calendar_name=calendar_name)
            result["fallback_apple"] = apple_res
            if apple_res.get("ok"):
                result["ok"] = True
    elif chosen == "apple":
        result = _create_apple_events(normalized, calendar_name=calendar_name)
    elif chosen == "ics":
        result = {"ok": True, "backend": "ics", "created_count": len(normalized)}

    return {
        **result,
        "ics_file": str(ics_path),
        "google_quick_add_links": [
            {"title": ev["title"], "url": ev["google_quick_add_url"]} for ev in normalized[:10]
        ],
    }


def collect_upcoming_events_for_teacher(
    teacher_name: str,
    days_ahead: int = 14,
    include_invigilations: bool = True,
    include_weekly_plan: bool = True,
) -> list[dict[str, Any]]:
    """Collect upcoming invigilations and relevant weekly work-plan items as calendar events."""
    events: list[dict[str, Any]] = []
    today = datetime.date.today()
    max_date = today + datetime.timedelta(days=max(1, int(days_ahead)))

    if include_invigilations:
        t = store.get_teacher(teacher_name)
        if t:
            for r in t["invigilations"]:
                d_str = r.get("date") or ""
                if not d_str:
                    continue
                try:
                    d_obj = datetime.date.fromisoformat(d_str)
                except ValueError:
                    continue
                if not (today <= d_obj <= max_date):
                    continue
                st = r.get("start_time") or "09:00"
                et = r.get("end_time") or "11:00"
                cf_lines = [
                    f"撞课：{c['class_label']}{c['subject']}(第{c['period']}节)"
                    for c in (r.get("conflicts") or [])
                ]
                desc_parts = [
                    f"考试：{r.get('exam_title', '')}",
                    f"角色：{r.get('role', '监考')}｜科目：{r.get('subject', '')}",
                    r.get("note", ""),
                    "；".join(cf_lines),
                ]
                events.append(
                    {
                        "title": f"[{r.get('role', '监考')}] {r.get('subject', '')} · {r.get('exam_title', '')}".strip(),
                        "start": f"{d_str} {st}",
                        "end": f"{d_str} {et}",
                        "location": f"{r.get('campus', '')} {r.get('location', '')}".strip(),
                        "description": "\n".join(p for p in desc_parts if p),
                    }
                )

    if include_weekly_plan:
        from backend.services.notice_monitor import notice_monitor

        wp = notice_monitor.get_weekly_work_plan(teacher_name=teacher_name, week_offset=0, include_teaching_research_doc=False)
        if wp.get("ok"):
            # Infer year from notice ctime or today
            year = today.year
            for it in (wp.get("work_plan") or {}).get("relevant_items") or []:
                m_md = re.search(r"(\d{1,2})\.(\d{1,2})", it.get("day", ""))
                if not m_md:
                    continue
                m_num, d_num = int(m_md.group(1)), int(m_md.group(2))
                try:
                    ev_date = datetime.date(year, m_num, d_num)
                except ValueError:
                    continue
                if not (today <= ev_date <= max_date):
                    continue
                t_raw = it.get("time") or ""
                m_rng = re.search(r"(\d{1,2}[:：]\d{2})\s*[-–—~]\s*(\d{1,2}[:：]\d{2})", t_raw)
                m_one = re.search(r"(\d{1,2}[:：]\d{2})", t_raw)
                if m_rng:
                    st = m_rng.group(1).replace("：", ":")
                    et = m_rng.group(2).replace("：", ":")
                elif m_one:
                    st = m_one.group(1).replace("：", ":")
                    et = ""
                elif "下午" in t_raw:
                    st, et = "14:30", "16:30"
                else:
                    st, et = "09:00", "11:00"
                events.append(
                    {
                        "title": f"[学校安排] {it.get('content', '')[:60]}",
                        "start": f"{ev_date.isoformat()} {st}",
                        "end": f"{ev_date.isoformat()} {et}" if et else "",
                        "location": it.get("location", ""),
                        "description": f"参加对象：{it.get('attendees', '')}\n负责：{it.get('organizer', '')}\n来源：{wp.get('notice_title', '')}",
                    }
                )

    return events
