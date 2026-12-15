"""Model Context Protocol (MCP) server for 厦门六中教师课表与监考时间查询系统.

Designed for AI agents such as Hermes Agent, Claude Desktop, Cursor, Windsurf, and Antigravity.
Supports both `stdio` (default) and `streamable-http` / `sse` transports.

Usage:
    # stdio (for Hermes Agent / Claude Desktop / Cursor)
    uv run python -m backend.mcp_server

    # Streamable HTTP (for remote / Docker / multi-agent HTTP MCP)
    uv run python -m backend.mcp_server --transport streamable-http --host 127.0.0.1 --port 8061
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
from pathlib import Path
from typing import Any

try:
    from mcp.server.mcpserver import MCPServer
except ImportError:  # Compatibility fallback for mcp 1.x
    from mcp.server.fastmcp import FastMCP as MCPServer  # type: ignore[assignment]

from backend.services.auto_sync import auto_sync_engine
from backend.services.calendar_sync import (
    add_events_to_calendar,
    collect_upcoming_events_for_teacher,
    detect_calendar_backends as _detect_calendar_backends,
)
from backend.services.notice_archive import notice_archive
from backend.services.notice_monitor import notice_monitor
from backend.services.store import BELLS_DIR, DATA_DIR, INVIGILATIONS_DIR, TIMETABLES_DIR, store
from backend.services.substitute_planner import suggest_substitute_plan as _plan_swap
from backend.services.teacher_profile import (
    get_enriched_profile,
    load_teacher_profile,
    save_teacher_profile,
)
from backend.services.topeti_client import SESSION_FILE, portal_session

WEEKDAY_CN = {1: "星期一", 2: "星期二", 3: "星期三", 4: "星期四", 5: "星期五", 6: "星期六", 7: "星期日"}

mcp = MCPServer(
    name="xm6z-schedule-hub",
    instructions=(
        "厦门六中（东渡校区、同安校区、初中部）全能教务日程与校园通知监控 MCP 工具。"
        "支持：\n"
        "1) 查课表与监考：教师周课表（单双周+高三周六表）、今日/指定日期日程、跨年段监考与撞课提醒、班级课表反查、找空堂代课老师；\n"
        "2) 全站个人通知扫描（scan_personal_notices）：跨「最新通知 / 一周安排 / 公开课公告 / 德育公告 / 党务公开 / 校务公开」扫描标题、正文及 Word/Excel/PDF 附件，只要出现本人名字、培训、会议或关注词立即提取原文片段；\n"
        "3) 每周下周工作安排整理（get_weekly_work_plan）：解析每周五/周六发布的《第X周工作安排.xlsx》与《第X周教研活动通知.doc》，列出与本人相关的会议与教研；\n"
        "4) 定时巡检一站式提醒（check_all_school_alerts）：合并检查新监考表、临近监考、新点名/培训通知与新一期下周工作安排（支持只报未读防打扰）。\n"
        "若用户未指定教师姓名且问“我的课表/监考/会议/通知”，传空字符串即可自动使用默认教师（XM6Z_DEFAULT_TEACHER）。"
    ),
)

_last_data_sig: tuple[tuple[str, float], ...] = ()
_last_session_mtime: float = 0.0
_last_keepalive_ts: float = 0.0
_last_keepalive_warning: str = ""


def _keepalive_portal_session() -> str:
    """Silently refresh portal accesstoken if logged in and >10 min since last refresh."""
    global _last_keepalive_ts, _last_keepalive_warning
    import time

    if not portal_session.is_logged_in():
        _last_keepalive_warning = "学校平台尚未登录或登录态已失效，请打开 Web 页面（http://127.0.0.1:8060）重新登录一次。"
        return _last_keepalive_warning

    now_ts = time.time()
    # Check both in-memory throttle and persisted last_refreshed_at
    should_refresh = (now_ts - _last_keepalive_ts) >= 600
    if should_refresh and portal_session.last_refreshed_at:
        try:
            dt = datetime.datetime.fromisoformat(portal_session.last_refreshed_at)
            if (datetime.datetime.now() - dt).total_seconds() < 600:
                should_refresh = False
        except Exception:
            pass

    if should_refresh:
        _last_keepalive_ts = now_ts
        try:
            ok = portal_session.refresh_token()
            if ok:
                _last_keepalive_warning = ""
            else:
                _last_keepalive_warning = "学校平台会话已失效（code=10001），请打开 Web 页面（http://127.0.0.1:8060）重新登录一次。"
        except Exception:
            pass
    else:
        _last_keepalive_warning = ""
    return _last_keepalive_warning


def _ensure_fresh_state(keepalive: bool = True) -> None:
    """Reload store / portal session / auto_sync state if files on disk changed (e.g. via Web UI)."""
    global _last_data_sig, _last_session_mtime

    sig_items: list[tuple[str, float]] = []
    for folder in (TIMETABLES_DIR, BELLS_DIR, INVIGILATIONS_DIR):
        if folder.exists():
            for p in sorted(folder.iterdir()):
                if p.is_file() and not p.name.startswith("."):
                    sig_items.append((str(p), p.stat().st_mtime))
    sig = tuple(sig_items)
    if sig != _last_data_sig:
        store.reload()
        _last_data_sig = sig

    if SESSION_FILE.exists():
        mt = SESSION_FILE.stat().st_mtime
        if mt != _last_session_mtime:
            portal_session._load_persisted_session()
            _last_session_mtime = mt

    auto_sync_engine._load_config()
    auto_sync_engine._load_state()
    if keepalive:
        _keepalive_portal_session()


def _resolve_teacher_name(teacher_name: str) -> str:
    name = (teacher_name or "").strip()
    if name:
        return name
    saved_name = (load_teacher_profile().get("teacher_name") or "").strip()
    if saved_name:
        return saved_name
    env_default = os.environ.get("XM6Z_DEFAULT_TEACHER", "").strip()
    if env_default:
        return env_default
    cfg_focus = (auto_sync_engine.config.get("focus_teacher") or "").strip()
    if cfg_focus:
        return cfg_focus
    if portal_session.realname:
        return portal_session.realname
    return ""


def _resolve_extra_keywords(extra_keywords: str) -> str:
    env_kws = os.environ.get("XM6Z_WATCH_KEYWORDS", "").strip()
    parts = [x for x in (extra_keywords.strip(), env_kws) if x]
    return ",".join(parts)


def _parse_date_arg(date_str: str) -> datetime.date:
    s = (date_str or "").strip().lower()
    today = datetime.date.today()
    if not s or s in ("today", "今天", "今日"):
        return today
    if s in ("tomorrow", "明天", "明日"):
        return today + datetime.timedelta(days=1)
    if s in ("day_after_tomorrow", "后天"):
        return today + datetime.timedelta(days=2)
    if s in ("yesterday", "昨天"):
        return today - datetime.timedelta(days=1)
    return datetime.date.fromisoformat(s)


def _format_conflict_text(c: dict[str, Any]) -> str:
    wt = "单周" if c.get("week_type") == "odd" else "双周" if c.get("week_type") == "even" else ""
    wt_tag = f"({wt})" if wt else ""
    lead = "含提前领卷" if c.get("severity") == "lead_time" else "时间重叠"
    if not c.get("same_grade_exam"):
        return f"⚠️跨年段撞课需调课：第{c['period']}节 {c['class_label']}{c['subject']}{wt_tag} {c['time_label']}（{lead}）"
    return f"同年段原课(考试停课)：第{c['period']}节 {c['class_label']}{c['subject']}"


def _format_invig_dict(r: dict[str, Any], today: datetime.date) -> dict[str, Any]:
    days_left = None
    if r.get("date"):
        try:
            d = datetime.date.fromisoformat(r["date"])
            days_left = (d - today).days
        except ValueError:
            pass
    conflicts = [_format_conflict_text(c) for c in (r.get("conflicts") or [])]
    has_cross_conflict = any(not c.get("same_grade_exam") for c in (r.get("conflicts") or []))
    return {
        "date": r.get("date", ""),
        "date_display": f"{r.get('date_display', '')} ({r.get('weekday_label', '')})",
        "days_left": days_left,
        "time": r.get("time_label", ""),
        "role": r.get("role", ""),
        "subject": r.get("subject", ""),
        "location": (
            f"第{r['room_no']}考场 · {r['location']}"
            if r.get("role") == "监考" and r.get("room_no")
            else r.get("location", "")
        ),
        "campus": r.get("campus", ""),
        "grade": r.get("grade", ""),
        "exam_title": r.get("exam_title", ""),
        "note": r.get("note", ""),
        "has_cross_grade_conflict": has_cross_conflict,
        "conflicts": conflicts,
        "source_file": r.get("source_file", ""),
    }


# ==================== MCP RESOURCES ====================


@mcp.resource("xm6z://overview")
def resource_overview() -> str:
    """厦门六中课表与监考系统的当前数据概览（教师数、班级数、考试场次与数据源）。"""
    _ensure_fresh_state()
    today_iso = datetime.date.today().isoformat()
    upcoming = [ex for ex in store.exams if any(d >= today_iso for d in ex.get("dates", []))]
    payload = {
        "today": today_iso,
        "default_teacher": _resolve_teacher_name(""),
        "teacher_count": len(store.teachers),
        "class_count": len(store.classes),
        "exam_count": len(store.exams),
        "upcoming_exams": upcoming,
        "portal_logged_in": portal_session.is_logged_in(),
        "sources": {
            "timetables": [x["filename"] for x in store.sources["timetables"]],
            "bell_schedules": [x["filename"] for x in store.sources["bell_schedules"]],
            "invigilations": [x["filename"] for x in store.sources["invigilations"]],
        },
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


@mcp.resource("xm6z://exams")
def resource_exams() -> str:
    """已加载的全部期中/月考监考表清单。"""
    _ensure_fresh_state()
    return json.dumps(store.exams, ensure_ascii=False, indent=2)


@mcp.resource("xm6z://weekly-work-plan")
def resource_weekly_work_plan() -> str:
    """最新一期学校《第X周工作安排表》与同步教研活动整理（按默认教师筛选相关性）。"""
    _ensure_fresh_state()
    name = _resolve_teacher_name("")
    kws = _resolve_extra_keywords("")
    data = notice_monitor.get_weekly_work_plan(teacher_name=name, extra_keywords=kws)
    return json.dumps(data, ensure_ascii=False, indent=2)


# ==================== MCP TOOLS ====================


@mcp.tool()
def search_teachers(query: str = "", campus: str = "全部", limit: int = 20) -> dict[str, Any]:
    """按姓名、学科或班级模糊搜索厦门六中教师列表。

    Args:
        query: 搜索关键词（教师姓名片段、学科如“化学”、班级如“高二1班”），留空则优先返回近期有监考的教师。
        campus: 校区筛选，可选 "全部"、"东渡校区"、"同安校区"、"初中部"。
        limit: 最大返回条数（1-100，默认 20）。
    """
    _ensure_fresh_state()
    lim = max(1, min(100, int(limit)))
    items = store.search_teachers(query=query, campus=campus, limit=lim)
    return {"total": len(items), "query": query, "campus": campus, "teachers": items}


@mcp.tool()
def get_teacher_schedule(
    teacher_name: str = "",
    weekday: int | None = None,
    week_type: str = "all",
) -> dict[str, Any]:
    """查询指定教师的每周课表（含精确作息时间、单双周标识、班主任与高三周六轮值表）。

    Args:
        teacher_name: 教师姓名；若留空则自动使用默认教师（XM6Z_DEFAULT_TEACHER 或平台已登录教师）。
        weekday: 可选，只看星期几（1=周一 .. 5=周五，6=高三周六），不传则返回完整周课表。
        week_type: 单双周筛选，可选 "all"（全部，默认）、"odd"（仅单周）、"even"（仅双周）。
    """
    _ensure_fresh_state()
    name = _resolve_teacher_name(teacher_name)
    if not name:
        return {"error": "请提供 teacher_name，或在环境变量 XM6Z_DEFAULT_TEACHER 中配置默认教师姓名。"}

    t = store.get_teacher(name)
    if not t:
        matches = store.search_teachers(query=name, limit=5)
        return {
            "error": f"未找到教师「{name}」",
            "suggestions": [m["name"] for m in matches],
        }

    def _keep_week(sl: dict[str, Any]) -> bool:
        if week_type == "odd" and sl["week_type"] == "even":
            return False
        if week_type == "even" and sl["week_type"] == "odd":
            return False
        return True

    weekday_slots = [
        sl
        for sl in t["slots"]
        if _keep_week(sl) and (weekday is None or sl["day"] == weekday)
    ]
    sat_slots = (
        [sl for sl in t["saturday_slots"] if _keep_week(sl)]
        if (weekday is None or weekday == 6)
        else []
    )

    by_day: dict[str, list[dict[str, Any]]] = {}
    for sl in weekday_slots:
        d_lbl = WEEKDAY_CN.get(sl["day"], f"周{sl['day']}")
        by_day.setdefault(d_lbl, []).append(
            {
                "period": sl["period"],
                "time": sl.get("time_label", ""),
                "class": sl["class_label"],
                "subject": sl["subject"],
                "week_type": {"all": "每周", "odd": "仅单周", "even": "仅双周"}.get(sl["week_type"], sl["week_type"]),
                "note": sl.get("note", ""),
                "campus": sl["campus"],
            }
        )

    sat_summary: dict[str, dict[str, Any]] = {}
    for sl in sat_slots:
        g = sl.get("saturday_group") or "A"
        entry = sat_summary.setdefault(g, {"dates": sl.get("saturday_dates", ""), "lessons": []})
        entry["lessons"].append(
            {
                "period": sl["period"],
                "time": sl.get("time_label", ""),
                "class": sl["class_label"],
                "subject": sl["subject"],
            }
        )

    return {
        "teacher": t["name"],
        "campuses": t["campuses"],
        "grades": t["grades"],
        "subjects": t["subjects"],
        "classes": t["classes"],
        "homerooms": [h["class_label"] for h in t["homerooms"]],
        "leaders": t["leaders"],
        "weekly_periods": t["weekly_periods"],
        "week_type_filter": week_type,
        "schedule_by_day": by_day,
        "saturday_schedule": sat_summary if sat_summary else None,
    }


@mcp.tool()
def get_today_agenda(
    teacher_name: str = "",
    date: str = "today",
    week_type: str = "all",
) -> dict[str, Any]:
    """查询某位教师在今天、明天或指定日期的完整日程（当天课表 + 当天监考安排 + 撞课提醒）。

    Args:
        teacher_name: 教师姓名；留空自动使用默认教师。
        date: 日期，支持 "today"/"今天"、"tomorrow"/"明天"、"后天" 或 "YYYY-MM-DD"（如 "2026-12-18"）。
        week_type: 单双周筛选："all" | "odd" | "even"。
    """
    _ensure_fresh_state()
    name = _resolve_teacher_name(teacher_name)
    if not name:
        return {"error": "请提供 teacher_name，或设置环境变量 XM6Z_DEFAULT_TEACHER。"}

    t = store.get_teacher(name)
    if not t:
        return {"error": f"未找到教师「{name}」"}

    try:
        target_date = _parse_date_arg(date)
    except ValueError:
        return {"error": f"无法解析日期「{date}」，请使用 today/tomorrow 或 YYYY-MM-DD 格式。"}

    wd = target_date.weekday() + 1  # 1..7
    iso = target_date.isoformat()

    lessons = []
    if 1 <= wd <= 5:
        for sl in t["slots"]:
            if sl["day"] != wd:
                continue
            if week_type == "odd" and sl["week_type"] == "even":
                continue
            if week_type == "even" and sl["week_type"] == "odd":
                continue
            lessons.append(
                {
                    "period": sl["period"],
                    "time": sl.get("time_label", ""),
                    "class": sl["class_label"],
                    "subject": sl["subject"],
                    "week_type": {"all": "每周", "odd": "单周", "even": "双周"}.get(sl["week_type"], ""),
                    "note": sl.get("note", ""),
                }
            )
    elif wd == 6 and t["saturday_slots"]:
        # Match Grade 12 Saturday A/B/C dates like "12月12日"
        md_tag = f"{target_date.month}月{target_date.day}日"
        for sl in t["saturday_slots"]:
            if md_tag in (sl.get("saturday_dates") or ""):
                lessons.append(
                    {
                        "period": sl["period"],
                        "time": sl.get("time_label", ""),
                        "class": sl["class_label"],
                        "subject": sl["subject"],
                        "week_type": f"周六{sl.get('saturday_group', '')}表",
                        "note": sl.get("note", ""),
                    }
                )

    today = datetime.date.today()
    invigs = [
        _format_invig_dict(r, today)
        for r in t["invigilations"]
        if r.get("date") == iso
    ]

    return {
        "teacher": t["name"],
        "date": iso,
        "weekday": WEEKDAY_CN.get(wd, ""),
        "lesson_count": len(lessons),
        "lessons": lessons,
        "invigilation_count": len(invigs),
        "invigilations": invigs,
    }


@mcp.tool()
def get_teacher_invigilations(
    teacher_name: str = "",
    only_upcoming: bool = True,
    days_ahead: int | None = None,
) -> dict[str, Any]:
    """查询指定教师的监考与考务安排（含考场地点、领卷提示、倒计时与跨年段撞课提醒）。

    Args:
        teacher_name: 教师姓名；留空自动使用默认教师。
        only_upcoming: True=仅返回今日及之后的待执行监考（默认）；False=返回本学期全部监考记录。
        days_ahead: 可选，只看未来 N 天内的监考（例如 days_ahead=7 查看未来一周）。
    """
    _ensure_fresh_state()
    name = _resolve_teacher_name(teacher_name)
    if not name:
        return {"error": "请提供 teacher_name，或设置环境变量 XM6Z_DEFAULT_TEACHER。"}

    t = store.get_teacher(name)
    if not t:
        matches = store.search_teachers(query=name, limit=5)
        return {"error": f"未找到教师「{name}」", "suggestions": [m["name"] for m in matches]}

    today = datetime.date.today()
    today_iso = today.isoformat()
    max_iso = (today + datetime.timedelta(days=int(days_ahead))).isoformat() if days_ahead is not None else None

    items = []
    for r in t["invigilations"]:
        d_iso = r.get("date") or ""
        if only_upcoming and d_iso and d_iso < today_iso:
            continue
        if max_iso and d_iso and d_iso > max_iso:
            continue
        items.append(_format_invig_dict(r, today))

    return {
        "teacher": t["name"],
        "today": today_iso,
        "only_upcoming": only_upcoming,
        "total_in_semester": t["invigilation_count"],
        "matched_count": len(items),
        "invigilations": items,
    }


@mcp.tool()
def get_class_schedule(
    campus: str,
    class_label: str,
    weekday: int | None = None,
) -> dict[str, Any]:
    """反查某个班级的完整课表及每节课任课教师（适合调课/代课协调）。

    Args:
        campus: 校区名称，如 "东渡校区"、"同安校区"、"初中部"（也支持简写 "东渡"/"同安"/"初中"）。
        class_label: 班级名称，如 "高一14班"、"高二1班"、"初一2班"。
        weekday: 可选，只看星期几（1..5）。
    """
    _ensure_fresh_state()
    c_norm = (
        "东渡校区" if "东渡" in campus else
        "同安校区" if "同安" in campus else
        "初中部" if "初中" in campus else
        campus
    )
    key = f"{c_norm}::{class_label.strip()}"
    cg = store.classes.get(key)
    if not cg:
        # Fuzzy lookup fallback
        candidates = [
            c["class_label"]
            for c in store.classes.values()
            if c["campus"] == c_norm and class_label.strip() in c["class_label"]
        ]
        return {"error": f"未找到班级 {c_norm} {class_label}", "candidates": candidates[:10]}

    by_day: dict[str, list[dict[str, Any]]] = {}
    for cell in sorted(cg["cells"], key=lambda x: (x["day"], x["period"])):
        if weekday is not None and cell["day"] != weekday:
            continue
        d_lbl = WEEKDAY_CN.get(cell["day"], f"周{cell['day']}")
        by_day.setdefault(d_lbl, []).append(
            {
                "period": cell["period"],
                "time": cell["time"]["label"] if cell.get("time") else "",
                "subject": cell["raw_token"],
                "teachers": cell.get("teachers", []),
            }
        )

    return {
        "campus": cg["campus"],
        "class_label": cg["class_label"],
        "track": cg["track"],
        "homeroom": cg["homeroom"],
        "schedule_by_day": by_day,
    }


@mcp.tool()
def find_free_teachers(
    campus: str,
    grade: str,
    weekday: int,
    period: int,
    subject: str = "",
    week_type: str = "all",
) -> dict[str, Any]:
    """查找某校区、某年级在指定星期与节次“没课（空堂）”的老师，方便找同事代课或调课。

    Args:
        campus: 校区名称（"东渡校区"、"同安校区"、"初中部"）。
        grade: 年级名称（"高一"、"高二"、"高三"、"初一"、"初二"、"初三"）。
        weekday: 星期几（1=周一 .. 5=周五）。
        period: 第几节（1..8）。
        subject: 可选，按学科筛选（如 "数学"、"英语"、"通用"），留空则返回该年级所有空堂老师。
        week_type: 可选单双周（"all" | "odd" | "even"），例如只看单周空堂传 "odd"。
    """
    _ensure_fresh_state()
    c_norm = (
        "东渡校区" if "东渡" in campus else
        "同安校区" if "同安" in campus else
        "初中部" if "初中" in campus else
        campus
    )
    free_list = []
    busy_count = 0

    for t in store.teachers.values():
        if c_norm not in t["campuses"] or not t["has_timetable"]:
            continue
        if grade and grade not in t["grades"]:
            continue
        if subject and not any(subject in s for s in t["subjects"]):
            continue

        is_busy = False
        for sl in t["slots"]:
            if sl["day"] != weekday or sl["period"] != period:
                continue
            if sl["subject"] == "班会":
                continue
            if week_type == "odd" and sl["week_type"] == "even":
                continue
            if week_type == "even" and sl["week_type"] == "odd":
                continue
            is_busy = True
            break

        if is_busy:
            busy_count += 1
        else:
            free_list.append(
                {
                    "teacher": t["name"],
                    "subjects": t["subjects"],
                    "classes": t["classes"],
                    "weekly_periods": t["weekly_periods"],
                }
            )

    return {
        "campus": c_norm,
        "grade": grade,
        "slot": f"{WEEKDAY_CN.get(weekday, '')} 第{period}节",
        "subject_filter": subject or "全部学科",
        "free_count": len(free_list),
        "busy_count": busy_count,
        "free_teachers": free_list[:50],
    }


@mcp.tool()
def list_exams(campus: str = "全部", only_upcoming: bool = False) -> dict[str, Any]:
    """列出已导入的全校监考表（按最新日期倒序）。

    Args:
        campus: 校区筛选（"全部"、"东渡校区"、"同安校区"、"初中部"）。
        only_upcoming: 是否仅列出尚未结束的近期考试。
    """
    _ensure_fresh_state()
    today_iso = datetime.date.today().isoformat()
    out = []
    for ex in store.exams:
        if campus not in ("", "全部") and ex["campus"] != campus:
            continue
        is_up = any(d >= today_iso for d in ex.get("dates", []))
        if only_upcoming and not is_up:
            continue
        out.append({**ex, "is_upcoming": is_up})
    return {"total": len(out), "exams": out}


@mcp.tool()
def sync_school_notices(teacher_name: str = "") -> dict[str, Any]:
    """立即联网巡检学校平台（eduxm.topeti.com）最新通知，自动续期登录态并导入新的监考表或新学期首份主课表。

    非常适合由 Hermes Agent 等智能体在定时任务中调用：若发现新监考表，会直接标出是否涉及指定教师并返回提醒文案。

    Args:
        teacher_name: 重点关注的教师姓名（留空则使用默认教师 XM6Z_DEFAULT_TEACHER 或登录教师）。
    """
    _ensure_fresh_state()
    focus = _resolve_teacher_name(teacher_name)
    if not portal_session.is_logged_in():
        return {
            "ok": False,
            "has_new_reminder": False,
            "error": "尚未登录学校平台或会话已过期（code=10001），请先打开本地 Web 页面（http://127.0.0.1:8060 → 平台同步与导入）重新登录一次学校账号。",
        }

    # Run synchronous live sync & token keepalive
    res = auto_sync_engine._sync_once_blocking(trigger="mcp")
    if not res.get("ok"):
        return {
            "ok": False,
            "has_new_reminder": False,
            "error": res.get("message", "同步失败"),
        }

    imported = res.get("imported") or []
    new_fnames = {x["filename"] for x in imported}
    today = datetime.date.today()

    teacher_new_duties = []
    if focus and new_fnames:
        t = store.get_teacher(focus)
        if t:
            for r in t["invigilations"]:
                if r.get("source_file") in new_fnames:
                    teacher_new_duties.append(_format_invig_dict(r, today))

    reminder_lines = []
    if imported:
        reminder_lines.append(f"📢 学校平台发布了 {len(imported)} 份新教务表格并已自动导入：")
        for it in imported:
            reminder_lines.append(f"- {it['notice_title']}（{it['author']}，{it['ctime']}）→ {it['filename']}")
    if teacher_new_duties:
        reminder_lines.append(f"\n🎯 与【{focus}】相关的新增监考任务（{len(teacher_new_duties)} 场）：")
        for d in teacher_new_duties:
            conflict_note = f" | {'；'.join(d['conflicts'])}" if d["conflicts"] else ""
            reminder_lines.append(
                f"- {d['date_display']} {d['time']} [{d['role']}] {d['subject']} @ {d['location']}{conflict_note}"
            )
            if d["note"]:
                reminder_lines.append(f"  📌 {d['note']}")

    return {
        "ok": True,
        "checked_at": res.get("checked_at", ""),
        "checked_notices": res.get("checked_notices", 0),
        "imported_count": len(imported),
        "imported_files": imported,
        "focus_teacher": focus,
        "new_invigilations_for_teacher": teacher_new_duties,
        "has_new_reminder": len(imported) > 0,
        "reminder_text": "\n".join(reminder_lines) if reminder_lines else "本次巡检无新增监考表或新学期主课表。",
    }


@mcp.tool()
def check_invigilation_reminders(
    teacher_name: str = "",
    within_hours: int = 48,
    auto_sync_first: bool = True,
) -> dict[str, Any]:
    """一站式监考提醒检查工具（推荐配置为 Hermes Agent 定时任务 / Cron 心跳调用）。

    会自动执行两项检查：
    1. （若 auto_sync_first=True）联网检查学校平台是否有**刚发布的新监考表**并自动导入；
    2. 检查该教师在未来 `within_hours` 小时内是否有**即将开始的监考**（含领卷提示与撞课提醒）。

    返回 `should_notify=True` 时，智能体可直接将 `reminder_text` 推送给用户；为 False 时安静跳过。

    Args:
        teacher_name: 教师姓名；留空自动使用默认教师。
        within_hours: 临近监考提醒窗口（小时，默认 48 小时；晨间/晚间提醒可设为 24 或 36）。
        auto_sync_first: 检查前是否先联网拉取一次学校平台最新通知（默认 True）。
    """
    _ensure_fresh_state()
    focus = _resolve_teacher_name(teacher_name)
    sync_info: dict[str, Any] = {"skipped": True}
    newly_imported: list[dict[str, Any]] = []
    new_duties_for_teacher: list[dict[str, Any]] = []
    session_warning = ""

    if auto_sync_first:
        if portal_session.is_logged_in():
            sync_info = sync_school_notices(teacher_name=focus)
            if sync_info.get("ok"):
                newly_imported = sync_info.get("imported_files") or []
                new_duties_for_teacher = sync_info.get("new_invigilations_for_teacher") or []
            else:
                session_warning = sync_info.get("error", "")
        else:
            session_warning = "学校平台未登录或会话已过期，仅基于本地已导入监考表检查临近提醒。"

    now = datetime.datetime.now()
    cutoff = now + datetime.timedelta(hours=max(1, int(within_hours)))
    today = now.date()

    imminent_duties: list[dict[str, Any]] = []
    if focus:
        t = store.get_teacher(focus)
        if t:
            for r in t["invigilations"]:
                d_iso = r.get("date")
                st = r.get("start_time") or "08:00"
                if not d_iso:
                    continue
                try:
                    start_dt = datetime.datetime.strptime(f"{d_iso} {st}", "%Y-%m-%d %H:%M")
                except ValueError:
                    continue
                if now <= start_dt <= cutoff:
                    hours_left = round((start_dt - now).total_seconds() / 3600.0, 1)
                    item = _format_invig_dict(r, today)
                    item["hours_until_start"] = hours_left
                    imminent_duties.append(item)

    should_notify = bool(newly_imported or imminent_duties)
    lines: list[str] = []
    if newly_imported:
        lines.append(f"🆕 检测到学校发布 {len(newly_imported)} 份新表格：")
        for it in newly_imported:
            lines.append(f"- {it['notice_title']}（{it['author']}）→ {it['filename']}")
    if new_duties_for_teacher:
        lines.append(f"\n📌 【{focus}】新增监考安排（{len(new_duties_for_teacher)} 场）：")
        for d in new_duties_for_teacher:
            c_txt = f" | {'；'.join(d['conflicts'])}" if d["conflicts"] else ""
            lines.append(f"- {d['date_display']} {d['time']} [{d['role']}] {d['subject']} @ {d['location']}{c_txt}")
    if imminent_duties:
        lines.append(f"\n⏰ 【{focus}】未来 {within_hours} 小时内即将监考（{len(imminent_duties)} 场）：")
        for d in imminent_duties:
            c_txt = f" | {'；'.join(d['conflicts'])}" if d["conflicts"] else ""
            lines.append(
                f"- {d['date_display']} {d['time']}（约 {d['hours_until_start']} 小时后）"
                f"[{d['role']}] {d['subject']} @ {d['location']}{c_txt}"
            )
            if d["note"]:
                lines.append(f"  领卷提醒：{d['note']}")

    return {
        "teacher": focus,
        "checked_at": now.isoformat(timespec="seconds"),
        "should_notify": should_notify,
        "newly_imported_count": len(newly_imported),
        "new_duties_for_teacher_count": len(new_duties_for_teacher),
        "imminent_count": len(imminent_duties),
        "newly_imported": newly_imported,
        "new_duties_for_teacher": new_duties_for_teacher,
        "imminent_duties": imminent_duties,
        "session_warning": session_warning,
        "reminder_text": "\n".join(lines) if lines else "暂无新增监考通知，未来窗口内也无临近监考。",
    }


@mcp.tool()
def scan_personal_notices(
    teacher_name: str = "",
    extra_keywords: str = "",
    days: int = 14,
    include_attachments: bool = True,
    widgets: str = "最新通知,一周安排,公开课公告,德育公告,党务公开,校务公开",
) -> dict[str, Any]:
    """扩大范围扫描学校平台多栏目通知（标题、正文及 Word/Excel/PDF 附件），找出提到本人名字或相关的培训、会议、教研、值班等通知。

    Args:
        teacher_name: 教师姓名（留空自动使用默认教师 XM6Z_DEFAULT_TEACHER 或登录教师）。
        extra_keywords: 额外关注关键词（逗号分隔，如 "培训,党员,通用技术,课题,教研"，会自动叠加环境变量 XM6Z_WATCH_KEYWORDS）。
        days: 回溯最近多少天内的通知（默认 14 天）。
        include_attachments: 是否深度解析 .xlsx/.xls/.docx/.doc/.pdf 附件全文搜姓名与关键词（默认 True，带本地缓存不会重复下载）。
        widgets: 要扫描的学校平台栏目名（逗号分隔，默认覆盖 6 大常用栏目）。
    """
    _ensure_fresh_state()
    name = _resolve_teacher_name(teacher_name)
    kws = _resolve_extra_keywords(extra_keywords)
    w_list = [x.strip() for x in widgets.replace("，", ",").split(",") if x.strip()]
    return notice_monitor.scan_personal_notices(
        teacher_name=name,
        extra_keywords=kws,
        days=days,
        include_attachments=include_attachments,
        widget_names=w_list or None,
    )


@mcp.tool()
def get_weekly_work_plan(
    teacher_name: str = "",
    extra_keywords: str = "",
    week_offset: int = 0,
    include_teaching_research_doc: bool = True,
) -> dict[str, Any]:
    """获取并整理每周五/周六发布的《第X周工作安排表》（含学校工作安排、教科室教研活动）及同期《第X周教研活动通知.doc》，自动筛选出与本人相关的会议、教研和全校事项，防止遗漏会议。

    Args:
        teacher_name: 教师姓名（留空自动使用默认教师；系统会自动结合其校区、年级、学科、班主任/段长/备课组长身份做相关性匹配）。
        extra_keywords: 额外关注关键词（如 "党员,工会,总务处,教务处"）。
        week_offset: 0=最新一期（默认，如周五刚发的下周工作安排）；1=上一期；2=上上期。
        include_teaching_research_doc: 是否一并解析同期发布的《第X周教研活动通知.doc》筛选市/区教研和培训（默认 True）。
    """
    _ensure_fresh_state()
    name = _resolve_teacher_name(teacher_name)
    kws = _resolve_extra_keywords(extra_keywords)
    return notice_monitor.get_weekly_work_plan(
        teacher_name=name,
        extra_keywords=kws,
        week_offset=week_offset,
        include_teaching_research_doc=include_teaching_research_doc,
    )


@mcp.tool()
def check_all_school_alerts(
    teacher_name: str = "",
    extra_keywords: str = "",
    within_hours: int = 48,
    days: int = 7,
    only_unread: bool = True,
    mark_as_read: bool = True,
) -> dict[str, Any]:
    """【Hermes Agent 定时任务首选】一站式全能提醒检查工具，单次调用完成 3 类主动提醒：
    1. 监考提醒：联网同步新监考表 + 检查未来 `within_hours` 小时内临近监考（含跨年段撞课与领卷地点）；
    2. 全站个人点名/培训/会议提醒：扫描 6 大栏目的正文及 Word/Excel/PDF 附件，出现本人姓名或关注词立即带原文片段告警；
    3. 每周工作安排提醒：每周五/周六一旦发布新一期《第X周工作安排》或《教研活动通知》，自动整理出与本人相关的全部会议与教研。

    默认 `only_unread=True` 且自动标记已读，高频轮询不会重复刷屏；当 `should_notify=True` 时直接把 `alert_summary` 推送给用户即可。

    Args:
        teacher_name: 教师姓名；留空自动使用默认教师。
        extra_keywords: 额外关注关键词（逗号分隔，自动叠加 XM6Z_WATCH_KEYWORDS）。
        within_hours: 临近监考提醒窗口（小时，默认 48）。
        days: 个人通知扫描窗口（天，默认 7）。
        only_unread: True=仅报告尚未提醒过的新通知/新周安排（默认，防止定时任务重复提醒）；False=全量返回。
        mark_as_read: 报告后是否记录已读（默认 True）。
    """
    _ensure_fresh_state()
    focus = _resolve_teacher_name(teacher_name)
    kws = _resolve_extra_keywords(extra_keywords)

    # 1. Invigilation live sync + imminent duties
    inv_res = check_invigilation_reminders(
        teacher_name=focus,
        within_hours=within_hours,
        auto_sync_first=True,
    )

    # 2. Broad personal mentions / trainings / meetings + Weekly work plan
    broad_res = (
        notice_monitor.check_unread_broad_alerts(
            teacher_name=focus,
            extra_keywords=kws,
            days=days,
            only_unread=only_unread,
            mark_as_read=mark_as_read,
        )
        if portal_session.is_logged_in()
        else {"ok": False, "mention_alert_count": 0, "mention_alerts": [], "has_new_weekly_plan": False, "weekly_plan_alert": None}
    )

    mention_alerts = broad_res.get("mention_alerts") or []
    weekly_alert = broad_res.get("weekly_plan_alert")
    has_weekly = bool(broad_res.get("has_new_weekly_plan") and weekly_alert)

    should_notify = bool(inv_res.get("should_notify") or mention_alerts or has_weekly)

    sections: list[str] = []
    if inv_res.get("should_notify"):
        sections.append("【监考提醒】\n" + inv_res.get("reminder_text", ""))

    if mention_alerts:
        m_lines = [f"【校园通知点名 / 相关培训与会议（新增 {len(mention_alerts)} 条）】"]
        for m in mention_alerts[:8]:
            lvl = "🔴点名" if m["match_level"] == "direct_mention" else "🟠相关" if m["match_level"] in ("keyword_match", "role_match") else "🔵全员"
            m_lines.append(
                f"- {lvl} [{m['widget']}] 《{m['title']}》（{m['author']} · {m['ctime']}）"
            )
            m_lines.append(f"  命中原因：{'；'.join(m['match_reasons'][:3])}")
            for sn in (m.get("body_snippets") or [])[:2]:
                m_lines.append(f"  正文摘录：{sn}")
            for ma in (m.get("matched_attachments") or [])[:2]:
                m_lines.append(f"  附件《{ma['filename']}》摘录：{ma['snippets'][0]}")
        sections.append("\n".join(m_lines))

    if has_weekly and weekly_alert:
        sections.append("【下周工作安排与教研整理】\n" + weekly_alert.get("digest_text", ""))

    session_warn = inv_res.get("session_warning") or _last_keepalive_warning
    if session_warn and not sections:
        sections.append(f"⚠️ {session_warn}")
    elif session_warn and sections:
        sections.insert(0, f"⚠️ {session_warn}")

    return {
        "teacher": focus,
        "checked_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "should_notify": should_notify,
        "invigilation_should_notify": bool(inv_res.get("should_notify")),
        "mention_alert_count": len(mention_alerts),
        "has_new_weekly_plan": has_weekly,
        "session_warning": session_warn,
        "alert_summary": "\n\n".join(sections) if sections else "本次巡检无新增监考、点名/培训通知或新一周工作安排。",
        "invigilation_alerts": inv_res,
        "mention_alerts": mention_alerts,
        "weekly_plan_alert": weekly_alert,
    }


@mcp.resource("xm6z://archive-stats")
def archive_stats_resource() -> str:
    """本地 SQLite FTS5 历史通知全文库的统计信息（已索引条数、各栏目分布、时间范围）。"""
    return json.dumps(notice_archive.stats(), ensure_ascii=False, indent=2)


@mcp.tool()
def get_my_profile() -> dict[str, Any]:
    """查看已持久化的个人身份档案（默认教师、所属部门、职务、额外关注关键词、偏好日历，以及从课表自动推断的校区/年段/学科）。"""
    _ensure_fresh_state(keepalive=False)
    return get_enriched_profile()


@mcp.tool()
def set_my_profile(
    teacher_name: str = "",
    departments: str = "",
    roles: str = "",
    watch_keywords: str = "",
    preferred_calendar: str = "",
    apple_calendar_name: str = "",
    google_calendar_id: str = "",
    append: bool = True,
) -> dict[str, Any]:
    """设置并持久化个人身份档案（保存在 data/.teacher_profile.json），用于自动匹配部门会议、培训与默认日历写入。

    Args:
        teacher_name: 本人姓名（设置后所有工具无需重复传 teacher_name）。
        departments: 所属行政/教研部门，逗号分隔（如 "教务处,教科室,通用技术教研组"）。
        roles: 职务/政治面貌/特殊身份，逗号分隔（如 "党员,工会,班主任,段长"）。
        watch_keywords: 额外关注的通知关键词，逗号分隔（如 "培训,科技节,课题,职称"）。
        preferred_calendar: 默认日历写入方式："auto"（优先 Google 日历，其次 Apple 日历/ICS）| "google" | "apple" | "ics"。
        apple_calendar_name: macOS Apple 日历名称（默认 "学校日程"）。
        google_calendar_id: Google 日历 ID（默认 "primary"）。
        append: True=在原有部门/职务/关键词基础上追加去重（默认）；False=覆盖替换传入的列表项。
    """
    _ensure_fresh_state(keepalive=False)
    return save_teacher_profile(
        teacher_name=teacher_name or None,
        departments=departments if departments != "" else None,
        roles=roles if roles != "" else None,
        watch_keywords=watch_keywords if watch_keywords != "" else None,
        preferred_calendar=preferred_calendar or None,
        apple_calendar_name=apple_calendar_name or None,
        google_calendar_id=google_calendar_id or None,
        append=append,
    )


@mcp.tool()
def suggest_substitute_plan(
    teacher_name: str = "",
    class_label: str = "",
    weekday: int = 0,
    period: int = 0,
    date: str = "",
    campus: str = "",
) -> dict[str, Any]:
    """智能生成「互换调课」与「空堂代课」方案（例如想调某个班哪节课，自动算出找哪位老师、换到周几第几节双方都空堂，并生成可直接发送的沟通话术）。

    Args:
        teacher_name: 教师姓名（留空自动使用默认教师）。
        class_label: 班级名称（如 "高一16班"、"高二1班"；若指定了 weekday/period 或 date 撞课记录，可留空自动识别）。
        weekday: 星期几（1..5，如 4 代表星期四；若传了 date 可留空）。
        period: 第几节课（1..12，如 5 代表第 5 节）。
        date: 可选，具体日期 "YYYY-MM-DD"（如 "2026-12-17"）；传入后会自动校对当天监考冲突，若未填 class_label/period 也会自动从当天撞课记录提取。
        campus: 可选，校区名称（如 "东渡校区"、"同安校区"、"初中部"）。
    """
    _ensure_fresh_state(keepalive=False)
    name = _resolve_teacher_name(teacher_name)
    if not name:
        return {"ok": False, "error": "请提供 teacher_name，或先通过 set_my_profile 设置默认教师。"}
    return _plan_swap(
        teacher_name=name,
        class_label=class_label,
        weekday=weekday,
        period=period,
        target_date=date,
        campus=campus,
    )


@mcp.tool()
def search_notice_archive(
    query: str = "",
    widget: str = "",
    author: str = "",
    days: int = 0,
    limit: int = 20,
) -> dict[str, Any]:
    """在本地 SQLite FTS5 全文索引库中毫秒级检索历史校园通知及 Word/Excel/PDF 附件全文（跨月/跨学期检索，速度 <50ms）。

    Args:
        query: 搜索关键词（如姓名、活动名 "科技节"、文件关键词 "职称"、"课题"、"通用技术"；支持空格分隔多词）。
        widget: 可选，限定栏目名（如 "最新通知"、"一周安排"、"德育公告"）。
        author: 可选，限定发布人（如 "吴晨强"、"陈俣"）。
        days: 可选，仅检索最近 N 天（0=不限时间，检索全部历史归档）。
        limit: 最多返回条数（默认 20）。
    """
    _ensure_fresh_state(keepalive=False)
    res = notice_archive.search(query=query, widget=widget, author=author, days=days, limit=limit)
    if res.get("ok") and res.get("total_indexed", 0) == 0:
        res["hint"] = "本地历史索引库尚未建立，可先调用 sync_notice_archive(pages_per_widget=3) 建立全文索引。"
    return res


@mcp.tool()
def sync_notice_archive(
    pages_per_widget: int = 3,
    include_attachments: bool = True,
) -> dict[str, Any]:
    """从学校平台批量拉取历史通知与附件并增量写入本地 SQLite FTS5 全文索引库，供后续毫秒级检索。

    Args:
        pages_per_widget: 每个栏目拉取的页数（每页 25 条，默认 3 页即每个栏目约 75 条，6 大栏目合计约 450 条；最大 10 页）。
        include_attachments: 是否同时解析并索引 .xlsx/.xls/.docx/.doc/.pdf 附件全文（默认 True）。
    """
    _ensure_fresh_state(keepalive=True)
    res = notice_monitor.sync_archive(
        pages_per_widget=pages_per_widget,
        include_attachments=include_attachments,
    )
    if _last_keepalive_warning:
        res["session_warning"] = _last_keepalive_warning
    return res


@mcp.tool()
def detect_calendar_backends() -> dict[str, Any]:
    """检测当前环境可用的日历写入接口（Google Calendar CLI / 原生 OAuth REST 后端、macOS Apple 日历、通用 .ics 导出）。"""
    return _detect_calendar_backends()


@mcp.tool()
def add_event_to_calendar(
    title: str,
    start_time: str,
    end_time: str = "",
    location: str = "",
    description: str = "",
    target: str = "",
    calendar_name: str = "",
) -> dict[str, Any]:
    """将单条培训、会议或监考日程直接写入日历（支持 Google 日历、macOS Apple 日历，以及通用 .ics + Google 一键添加链接）。

    Args:
        title: 日程标题（如 "[监考] 数学期中考试" 或 "[教研] 高中英语教研活动"）。
        start_time: 开始时间（格式 "YYYY-MM-DD HH:MM"，如 "2026-12-18 09:00"）。
        end_time: 结束时间（格式 "YYYY-MM-DD HH:MM"；留空默认开始后 60 分钟）。
        location: 地点（如 "东渡校区高一17班"）。
        description: 备注说明。
        target: 写入目标："auto"（优先 Google 日历，其次 Apple 日历，兜底 .ics）| "google" | "apple" | "ics"；留空读取个人档案偏好。
        calendar_name: 日历名称（Google 日历支持 calendar_map.json 中文名映射，Apple 日历默认为 "学校日程"）。
    """
    prof = load_teacher_profile()
    chosen_target = target or prof.get("preferred_calendar") or "auto"
    cal_name = calendar_name.strip() if calendar_name else (prof.get("apple_calendar_name") or "" if chosen_target == "apple" else "")
    gcal_id = prof.get("google_calendar_id") or ""
    return add_events_to_calendar(
        events=[
            {
                "title": title,
                "start": start_time,
                "end": end_time,
                "location": location,
                "description": description,
            }
        ],
        target=chosen_target,
        calendar_name=cal_name,
        google_calendar_id=gcal_id,
    )


@mcp.tool()
def sync_upcoming_to_calendar(
    teacher_name: str = "",
    days_ahead: int = 14,
    include_invigilations: bool = True,
    include_weekly_plan: bool = True,
    target: str = "",
) -> dict[str, Any]:
    """自动收集某位老师未来 N 天内的监考安排与最新《周工作安排》相关会议/教研，批量去重写入日历。

    Args:
        teacher_name: 教师姓名（留空自动使用默认教师）。
        days_ahead: 同步未来多少天内的日程（默认 14 天）。
        include_invigilations: 是否包含即将到来的监考（默认 True）。
        include_weekly_plan: 是否包含本周/下周工作安排中与本人相关的会议（默认 True）。
        target: "auto" | "google" | "apple" | "ics"（留空读取个人档案偏好）。
    """
    _ensure_fresh_state(keepalive=True)
    name = _resolve_teacher_name(teacher_name)
    if not name:
        return {"ok": False, "error": "请提供 teacher_name，或先通过 set_my_profile 设置默认教师。"}

    events = collect_upcoming_events_for_teacher(
        teacher_name=name,
        days_ahead=days_ahead,
        include_invigilations=include_invigilations,
        include_weekly_plan=include_weekly_plan,
    )
    if not events:
        return {
            "ok": True,
            "teacher": name,
            "collected_count": 0,
            "message": f"未来 {days_ahead} 天内暂无新的监考或工作安排会议需要写入日历。",
        }

    prof = load_teacher_profile()
    chosen_target = target or prof.get("preferred_calendar") or "auto"
    res = add_events_to_calendar(
        events=events,
        target=chosen_target,
        calendar_name=prof.get("apple_calendar_name") or "" if chosen_target == "apple" else "",
        google_calendar_id=prof.get("google_calendar_id") or "",
        ics_prefix=f"xm6z_{name}",
    )
    return {
        "teacher": name,
        "collected_count": len(events),
        "events_preview": [{"title": e["title"], "start": e["start"], "location": e["location"]} for e in events],
        **res,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="XM6Z Teacher Schedule & Invigilation MCP Server")
    parser.add_argument(
        "--transport",
        choices=["stdio", "streamable-http", "sse"],
        default="stdio",
        help="MCP transport protocol (default: stdio)",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind host for HTTP/SSE transport")
    parser.add_argument("--port", type=int, default=8061, help="Bind port for HTTP/SSE transport")
    args = parser.parse_args()

    # Keep stdout clean for stdio JSON-RPC; log startup info only to stderr
    if args.transport == "stdio":
        mcp.run(transport="stdio")
    elif args.transport == "streamable-http":
        print(
            f"🚀 XM6Z MCP Server (Streamable HTTP) listening on http://{args.host}:{args.port}/mcp",
            file=sys.stderr,
        )
        mcp.run(transport="streamable-http", host=args.host, port=args.port)
    else:
        print(
            f"🚀 XM6Z MCP Server (SSE) listening on http://{args.host}:{args.port}/sse",
            file=sys.stderr,
        )
        mcp.run(transport="sse", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
