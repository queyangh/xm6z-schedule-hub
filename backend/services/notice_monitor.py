"""Broad school notice monitor & weekly work plan analyzer for AI agents (Hermes/MCP).

Capabilities:
1. Scans multi-module portal notices (最新通知, 一周安排, 公开课公告, 德育公告, 党务公开, 校务公开)
   across titles, rich-text bodies, and attachments (.xlsx/.xls/.docx/.doc/.pdf).
2. Auto-infers a teacher's profile (name, campus, stage, grade, subjects, homeroom, leader roles)
   from `store` to detect direct personal mentions AND role/subject/campus-relevant meetings & trainings.
3. Parses the weekly Friday/Saturday `第X周工作安排.xlsx` (学校工作安排 + 教科室教研活动 + ...) and
   companion `第X周教研活动通知.doc`, summarizing all items relevant to the teacher so no meeting is missed.
4. Maintains a local text cache & unread alert ledger so frequent agent polling is fast and never spams.
"""

from __future__ import annotations

import datetime
import json
import re
from pathlib import Path
from typing import Any

from backend.parsers.doc_extractor import extract_attachment_text, is_readable_attachment
from backend.parsers.workbook import load_workbook_sheets
from backend.services.notice_archive import notice_archive
from backend.services.store import DATA_DIR, store
from backend.services.teacher_profile import load_teacher_profile
from backend.services.topeti_client import portal_session

TEXT_CACHE_FILE = DATA_DIR / ".notice_text_cache.json"
MONITOR_STATE_FILE = DATA_DIR / ".notice_monitor_state.json"

DEFAULT_WATCH_WIDGETS = ["最新通知", "一周安排", "公开课公告", "德育公告", "党务公开", "校务公开"]

# Subject alias expansion so e.g. 通用 matches 通用技术/技术组, 道法 matches 政治/思政
SUBJECT_ALIASES: dict[str, list[str]] = {
    "通用": ["通用", "通用技术", "技术教研组", "技术组"],
    "信息": ["信息", "信息技术", "信息教研组", "技术教研组"],
    "信息技术": ["信息", "信息技术", "信息教研组"],
    "道法": ["道法", "道德与法治", "思政", "政治"],
    "政治": ["政治", "思政", "道法"],
    "音鉴": ["音乐", "音鉴", "艺术"],
    "英语": ["英语", "外语"],
    "物理": ["物理"],
    "化学": ["化学"],
    "生物": ["生物"],
    "历史": ["历史"],
    "地理": ["地理"],
    "语文": ["语文"],
    "数学": ["数学"],
    "体育": ["体育"],
    "美术": ["美术", "艺术"],
    "心理": ["心理", "心理健康"],
}


def build_teacher_profile_tags(teacher_name: str, extra_keywords: str = "") -> dict[str, Any]:
    """Derive matching profile (stage, campuses, grades, subject aliases, roles, custom keywords)."""
    t = store.get_teacher(teacher_name) if teacher_name else None
    campuses = list(t["campuses"]) if t else []
    grades = list(t["grades"]) if t else []
    subjects = list(t["subjects"]) if t else []
    homerooms = [h["class_label"] for h in t["homerooms"]] if t else []
    leaders = list(t["leaders"]) if t else []

    stages: list[str] = []
    if any(g.startswith("高") for g in grades) or any(c in ("东渡校区", "同安校区") for c in campuses):
        stages.append("高中")
    if any(g.startswith("初") for g in grades) or "初中部" in campuses:
        stages.append("初中")

    campus_short: list[str] = []
    for c in campuses:
        if "东渡" in c:
            campus_short.extend(["东渡校区", "东渡"])
        elif "同安" in c:
            campus_short.extend(["同安校区", "同安"])
        elif "初中" in c:
            campus_short.extend(["初中部", "厦禾校区", "厦禾"])

    subj_keywords: list[str] = []
    for s in subjects:
        subj_keywords.append(s)
        for alias in SUBJECT_ALIASES.get(s, []):
            if alias not in subj_keywords:
                subj_keywords.append(alias)

    saved_prof = load_teacher_profile()
    saved_kws: list[str] = []
    if not teacher_name or teacher_name.strip() == saved_prof.get("teacher_name", ""):
        saved_kws = (
            (saved_prof.get("departments") or [])
            + (saved_prof.get("roles") or [])
            + (saved_prof.get("watch_keywords") or [])
        )

    custom_kws = list(
        dict.fromkeys(
            saved_kws
            + [
                k.strip()
                for k in re.split(r"[,，、;\s]+", extra_keywords or "")
                if k.strip() and len(k.strip()) >= 2
            ]
        )
    )

    return {
        "name": teacher_name.strip(),
        "campuses": campuses,
        "campus_short": list(dict.fromkeys(campus_short)),
        "stages": stages,
        "grades": grades,
        "subjects": subjects,
        "subject_keywords": list(dict.fromkeys(subj_keywords)),
        "is_homeroom": len(homerooms) > 0,
        "homerooms": homerooms,
        "is_grade_leader": any("段长" in l for l in leaders),
        "is_subject_leader": any("备课组长" in l for l in leaders),
        "leaders": leaders,
        "custom_keywords": custom_kws,
    }


_CN_ID_RE = re.compile(
    r"(?<!\d)([1-9]\d{5})(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}([\dXx])(?!\d)"
)


def _mask_sensitive_ids(text: str) -> str:
    """Mask 18-digit Chinese national ID numbers in snippets before returning to LLMs/chat bots."""
    return _CN_ID_RE.sub(lambda m: f"{m.group(1)}***********{m.group(2)}", text)


def _int_to_cn_week(n: int) -> str:
    """Convert week integer (1..30) to Chinese numeral string (e.g. 16 -> '十六')."""
    digits = "零一二三四五六七八九"
    if n <= 0 or n >= 100:
        return str(n)
    if n < 10:
        return digits[n]
    tens, ones = divmod(n, 10)
    if tens == 1:
        return "十" + (digits[ones] if ones else "")
    return digits[tens] + "十" + (digits[ones] if ones else "")


def _extract_snippets(text: str, needle: str, max_hits: int = 4, radius: int = 80) -> list[str]:
    """Return clean, privacy-masked line/context snippets around occurrences of `needle`."""
    if not text or not needle:
        return []
    hits: list[str] = []
    # Prefer line-level match so table rows stay intact
    for line in text.splitlines():
        if needle in line:
            ln = _mask_sensitive_ids(re.sub(r"\s+", " ", line).strip())
            if len(ln) > 220:
                idx = ln.find(needle)
                s = max(0, idx - radius)
                e = min(len(ln), idx + len(needle) + radius)
                ln = ("..." if s > 0 else "") + ln[s:e] + ("..." if e < len(ln) else "")
            if ln not in hits:
                hits.append(ln)
            if len(hits) >= max_hits:
                break
    return hits


def _evaluate_item_relevance(text: str, attendees: str, profile: dict[str, Any]) -> tuple[str, list[str]]:
    """Classify an event/work-plan item's relevance to a teacher profile.

    Returns (level, reasons) where level in {'direct_mention', 'role_match', 'all_staff', 'other'}.
    """
    name = profile["name"]
    combined = f"{text}\n{attendees}"
    reasons: list[str] = []

    # 1. Direct name mention (highest priority!)
    if name and name in combined:
        reasons.append(f"直接点名：{name}")
        return "direct_mention", reasons

    # 2. Custom user watch keywords (e.g. 党员, 教务处, 培训)
    for kw in profile["custom_keywords"]:
        if kw in combined:
            reasons.append(f"命中关注词：{kw}")

    # 3. Check if explicitly restricted to OTHER stages or OTHER campuses
    att_text = attendees or combined
    only_junior = ("初中" in att_text and "高中" not in att_text and "初高中" not in att_text)
    only_senior = ("高中" in att_text and "初中" not in att_text and "初高中" not in att_text)
    stage_conflict = (only_junior and "初中" not in profile["stages"] and bool(profile["stages"])) or (
        only_senior and "高中" not in profile["stages"] and bool(profile["stages"])
    )

    other_campuses = {"东渡", "同安", "厦禾"} - {
        c.replace("校区", "").replace("部", "") for c in profile["campus_short"]
    }
    has_my_campus = any(c in att_text for c in profile["campus_short"])
    only_other_campus = (
        bool(profile["campus_short"])
        and not has_my_campus
        and any(oc in att_text for oc in other_campuses)
        and "两校区" not in att_text
        and "三校区" not in att_text
        and "全校" not in att_text
    )

    # 4. Subject / teaching-research match (e.g. 高中全体化学教师, 初高中全体信息教师)
    if not stage_conflict and not only_other_campus:
        for sk in profile["subject_keywords"]:
            if sk in att_text or (f"{sk}教研" in combined) or (f"{sk}教师" in combined) or (f"{sk}备课" in combined):
                reasons.append(f"匹配任教学科：{sk}")
                break

    # 5. Homeroom / Grade leader / Subject leader roles
    if not stage_conflict and not only_other_campus:
        if profile["is_homeroom"] and "班主任" in att_text:
            # Check if grade matches when grade is explicitly named
            mentioned_grades = re.findall(r"[高初][一二三]", att_text)
            if not mentioned_grades or any(g in profile["grades"] for g in mentioned_grades):
                reasons.append("匹配身份：班主任")
        if profile["is_grade_leader"] and "段长" in att_text:
            reasons.append("匹配身份：段长")
        if profile["is_subject_leader"] and "备课组长" in att_text:
            reasons.append("匹配身份：备课组长")

    # 6. Grade-wide teacher meeting (e.g. 高一年段全体教师, 高一教师会)
    if not only_other_campus:
        for g in profile["grades"]:
            if re.search(rf"{re.escape(g)}(年段|年级)?(全体)?(任课)?教师", att_text):
                reasons.append(f"匹配年段会议：{g}")
                break

    if reasons:
        return "role_match", reasons

    # 7. All-staff / campus-wide teacher meeting
    if not only_other_campus and not stage_conflict:
        if any(k in att_text for k in ("全体教职工", "全体教师", "全校教职工", "全校教师", "全体教工")):
            reasons.append("全校/本校区全体教师事项")
            return "all_staff", reasons

    return "other", []


def parse_weekly_work_plan_xlsx(raw_bytes: bytes, filename: str, profile: dict[str, Any]) -> dict[str, Any]:
    """Parse `2026-2027学年上学期第X周工作安排.xlsx` (学校工作安排 + 教科室教研活动 + ...)."""
    sheets = load_workbook_sheets(raw_bytes)
    plan_title = ""
    all_items: list[dict[str, Any]] = []

    for sheet in sheets:
        if sheet.nrows < 3 or sheet.ncols < 3:
            continue

        # Find header row containing '内容' or '参加对象'
        hdr_row = None
        col_map: dict[str, int] = {}
        for r in range(min(6, sheet.nrows)):
            row_clean = {c: re.sub(r"\s+", "", sheet.text(r, c)) for c in range(min(12, sheet.ncols))}
            if any("内容" in v for v in row_clean.values()):
                hdr_row = r
                for c, v in row_clean.items():
                    if "时间" in v:
                        col_map["time"] = c
                    elif "内容" in v:
                        col_map["content"] = c
                    elif "参加" in v or "对象" in v:
                        col_map["attendees"] = c
                    elif "地点" in v:
                        col_map["location"] = c
                    elif "负责" in v or "主办" in v or "部门" in v:
                        col_map["organizer"] = c
                break

        if hdr_row is None:
            continue

        # Grab title strictly from rows above header row
        sheet_title_bits = [
            re.sub(r"\s+", " ", sheet.text(r, 0)).strip()
            for r in range(hdr_row)
            if sheet.text(r, 0).strip()
        ]
        if not plan_title and sheet_title_bits:
            plan_title = " ".join(sheet_title_bits)

        c_day = col_map.get("time", 0)
        c_subtime = c_day + 1 if col_map.get("content", 2) >= c_day + 2 else -1
        c_content = col_map.get("content", 2)
        c_att = col_map.get("attendees", 3)
        c_loc = col_map.get("location", 4)
        c_org = col_map.get("organizer", 5)

        current_day = ""
        for r in range(hdr_row + 1, sheet.nrows):
            day_txt = sheet.merged_text(r, c_day) or sheet.text(r, c_day)
            if day_txt and any(k in day_txt for k in ("周一", "周二", "周三", "周四", "周五", "周六", "周日", "星期")):
                current_day = re.sub(r"\s+", "", day_txt)

            sub_time = (
                (sheet.merged_text(r, c_subtime) or sheet.text(r, c_subtime)) if c_subtime >= 0 else ""
            )
            content = re.sub(r"\s+", " ", sheet.text(r, c_content)).strip()
            attendees = re.sub(r"\s+", " ", sheet.text(r, c_att)).strip()
            location = re.sub(r"\s+", " ", sheet.text(r, c_loc)).strip()
            organizer = re.sub(r"\s+", " ", sheet.text(r, c_org)).strip()

            if not content:
                continue
            # Skip cross-sheet pointer note
            if "见表2" in content and not attendees:
                continue

            level, reasons = _evaluate_item_relevance(
                f"{content} {location} {organizer}", attendees, profile
            )
            all_items.append(
                {
                    "sheet": sheet.name,
                    "day": current_day,
                    "time": sub_time,
                    "content": content,
                    "attendees": attendees,
                    "location": location,
                    "organizer": organizer,
                    "relevance": level,
                    "match_reasons": reasons,
                }
            )

    relevant = [it for it in all_items if it["relevance"] != "other"]
    prio = {"direct_mention": 0, "role_match": 1, "all_staff": 2}
    relevant.sort(key=lambda x: prio.get(x["relevance"], 9))

    return {
        "title": plan_title or filename,
        "filename": filename,
        "total_items": len(all_items),
        "relevant_count": len(relevant),
        "relevant_items": relevant,
        "all_items": all_items,
    }


def parse_teaching_research_doc(text: str, filename: str, profile: dict[str, Any]) -> dict[str, Any]:
    """Parse `第X周教研活动通知.doc` into individual subject/training entries and match teacher."""
    if not text:
        return {"filename": filename, "total_sections": 0, "relevant_sections": []}

    # Split sections separated by ~~~~ or 8+ underscores/dashes or date-prefixed titles
    raw_blocks = re.split(r"(?:[~～_=—-]{6,}|\n(?=\d{8}[^\n]{4,}))", text)
    sections: list[dict[str, Any]] = []
    relevant: list[dict[str, Any]] = []

    for blk in raw_blocks:
        b = blk.strip()
        if len(b) < 25:
            continue
        lines = [ln.strip() for ln in b.splitlines() if ln.strip()]
        if not lines:
            continue
        # Find header/title line
        heading = next((ln for ln in lines[:4] if len(ln) >= 4 and "教研通知" not in ln), lines[0])
        m_subj = re.search(r"学\s*科\s*[:：]\s*([^\n]+)", b)
        m_time = re.search(r"时\s*间\s*[:：]\s*([^\n]+)", b)
        m_loc = re.search(r"地\s*点\s*[:：]\s*([^\n]+)", b)
        m_att = re.search(r"参加对象\s*[:：]\s*([^\n]+(?:\n(?![主特联备])[^\n]+){0,2})", b)

        subj_str = re.sub(r"\s+", "", m_subj.group(1)) if m_subj else ""
        att_str = re.sub(r"\s+", " ", m_att.group(1)).strip() if m_att else ""
        item = {
            "heading": heading[:100],
            "subject": subj_str,
            "time": m_time.group(1).strip() if m_time else "",
            "location": m_loc.group(1).strip() if m_loc else "",
            "attendees": att_str,
            "preview": _mask_sensitive_ids(re.sub(r"\s+", " ", b)[:260]),
        }
        level, reasons = _evaluate_item_relevance(f"{heading} 学科:{subj_str} {b[:500]}", f"{subj_str} {att_str}", profile)
        item["relevance"] = level
        item["match_reasons"] = reasons
        sections.append(item)
        if level != "other":
            relevant.append(item)

    return {
        "filename": filename,
        "total_sections": len(sections),
        "relevant_count": len(relevant),
        "relevant_sections": relevant,
    }


class NoticeMonitor:
    """Cached multi-widget school notice scanner + unread alert tracker."""

    def __init__(self) -> None:
        self._text_cache: dict[str, str] = {}
        self._state: dict[str, Any] = {
            "teachers": {},
            "last_full_scan_at": "",
        }
        self._load_cache()
        self._load_state()

    def _teacher_bucket(self, teacher_name: str) -> dict[str, list[str]]:
        key = teacher_name.strip() or "__default__"
        teachers = self._state.setdefault("teachers", {})
        bucket = teachers.setdefault(
            key,
            {
                "notified_mention_ids": [],
                "notified_weekly_ids": [],
                "notified_research_ids": [],
            },
        )
        return bucket

    def _load_cache(self) -> None:
        if TEXT_CACHE_FILE.exists():
            try:
                self._text_cache = json.loads(TEXT_CACHE_FILE.read_text(encoding="utf-8"))
            except Exception:
                self._text_cache = {}

    def _save_cache(self) -> None:
        TEXT_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        # Keep most recent 250 cached attachment texts to bound disk usage
        if len(self._text_cache) > 250:
            keys = list(self._text_cache.keys())[-250:]
            self._text_cache = {k: self._text_cache[k] for k in keys}
        TEXT_CACHE_FILE.write_text(
            json.dumps(self._text_cache, ensure_ascii=False), encoding="utf-8"
        )

    def _load_state(self) -> None:
        if MONITOR_STATE_FILE.exists():
            try:
                data = json.loads(MONITOR_STATE_FILE.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    self._state.update(data)
                    self._state.setdefault("teachers", {})
            except Exception:
                pass

    def _save_state(self) -> None:
        MONITOR_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        for bucket in self._state.get("teachers", {}).values():
            if isinstance(bucket, dict):
                for k in ("notified_mention_ids", "notified_weekly_ids", "notified_research_ids"):
                    bucket[k] = bucket.get(k, [])[-300:]
        MONITOR_STATE_FILE.write_text(
            json.dumps(self._state, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def get_attachment_text(self, file_path: str, filename: str) -> str:
        if not is_readable_attachment(filename):
            return ""
        if file_path in self._text_cache:
            return self._text_cache[file_path]
        try:
            raw = portal_session.download_attachment(file_path)
            txt = extract_attachment_text(raw, filename)
            self._text_cache[file_path] = txt
            return txt
        except Exception:
            return ""

    def _resolve_widgets(self, widget_names: list[str] | None = None) -> list[dict[str, Any]]:
        widgets = portal_session.cached_widgets or portal_session.discover_widgets()
        portal_session.cached_widgets = widgets
        if not widget_names:
            return [w for w in widgets if any(t in w["name"] for t in DEFAULT_WATCH_WIDGETS)]
        return [w for w in widgets if any(t in w["name"] for t in widget_names)]

    def get_weekly_work_plan(
        self,
        teacher_name: str,
        extra_keywords: str = "",
        week_offset: int = 0,
        include_teaching_research_doc: bool = True,
    ) -> dict[str, Any]:
        """Fetch and digest the latest (or offset) Friday/Saturday 周工作安排 + 教研活动通知."""
        if not portal_session.is_logged_in():
            return {"ok": False, "error": "尚未登录学校平台，请先在网页端（http://127.0.0.1:8060）登录学校账号。"}

        profile = build_teacher_profile_tags(teacher_name, extra_keywords)
        widgets = portal_session.cached_widgets or portal_session.discover_widgets()
        portal_session.cached_widgets = widgets

        w_week = next((w for w in widgets if "一周安排" in w["name"]), None)
        if not w_week:
            return {"ok": False, "error": "未在门户配置中找到『一周安排』模块。"}

        idx = max(0, int(week_offset))
        res = portal_session.query_notices(
            pagesize=max(5, idx + 2),
            filter_mode="all",
            appid=w_week["appid"],
            inquire=w_week.get("inquire", 4),
        )
        notices = res.get("notices") or []
        if idx >= len(notices):
            return {"ok": False, "error": f"没有找到第 {idx + 1} 条周工作安排记录。"}

        notice = notices[idx]
        excel_att = next((a for a in notice.get("attachments", []) if a.get("is_excel")), None)
        plan_data: dict[str, Any] = {}
        if excel_att:
            raw = portal_session.download_attachment(excel_att["path"])
            plan_data = parse_weekly_work_plan_xlsx(raw, excel_att["name"], profile)

        # Optionally fetch the matching week's 教研活动通知.doc from 最新通知
        research_data: dict[str, Any] | None = None
        if include_teaching_research_doc:
            w_latest = next((w for w in widgets if "最新通知" in w["name"]), None)
            if w_latest:
                # Extract week number like "16" from "第16周工作安排" and match both "第16周" and "第十六周"
                m_wk = re.search(r"第(\d+)周", notice["title"])
                res_r = portal_session.query_notices(
                    keyword="教研活动通知",
                    pagesize=8,
                    filter_mode="all",
                    appid=w_latest["appid"],
                    inquire=w_latest.get("inquire", 4),
                )
                r_notices = res_r.get("notices") or []
                chosen_r = None
                if r_notices:
                    if m_wk:
                        wk_num = int(m_wk.group(1))
                        wk_cn = _int_to_cn_week(wk_num)
                        targets = (f"第{wk_num}周", f"第{wk_cn}周")
                        chosen_r = next(
                            (rn for rn in r_notices if any(t in (rn.get("title") or "") for t in targets)),
                            None,
                        )
                    else:
                        chosen_r = r_notices[0]
                if chosen_r:
                    doc_att = next(
                        (a for a in chosen_r.get("attachments", []) if is_readable_attachment(a["name"])),
                        None,
                    )
                    if doc_att:
                        doc_txt = self.get_attachment_text(doc_att["path"], doc_att["name"])
                        self._save_cache()
                        parsed_doc = parse_teaching_research_doc(doc_txt, doc_att["name"], profile)
                        research_data = {
                            "approvingId": chosen_r["approvingId"],
                            "title": chosen_r["title"],
                            "author": chosen_r["author"],
                            "ctime": chosen_r["ctime"],
                            **parsed_doc,
                        }

        # Build concise markdown digest
        md_lines = [
            f"📅 **{notice['title']}**（{notice['author']} · {notice['ctime']}）",
        ]
        rel_items = plan_data.get("relevant_items") or []
        if rel_items:
            md_lines.append(f"\n🎯 **与【{profile['name'] or '本人'}】直接相关的本周安排（{len(rel_items)} 项）**：")
            for it in rel_items:
                tag = "🔴" if it["relevance"] == "direct_mention" else "🟠" if it["relevance"] == "role_match" else "🔵"
                md_lines.append(
                    f"- {tag} {it['day']} {it['time']}｜**{it['content']}**｜对象：{it['attendees'] or '见正文'}｜地点：{it['location'] or '待定'}（{'、'.join(it['match_reasons'])}）"
                )
        else:
            md_lines.append(f"\nℹ️ 本周工作安排表（共 {plan_data.get('total_items', 0)} 项）中暂无直接点名或命中【{profile['name'] or '本人'}】学科/身份的会议。")

        if research_data and research_data.get("relevant_sections"):
            md_lines.append(
                f"\n📚 **同期教研通知匹配（{research_data['title']}，命中 {research_data['relevant_count']} 项）**："
            )
            for sec in research_data["relevant_sections"]:
                md_lines.append(
                    f"- 🟠 **{sec['heading']}**｜时间：{sec['time']}｜地点：{sec['location']}（{'、'.join(sec['match_reasons'])}）"
                )

        return {
            "ok": True,
            "approvingId": notice["approvingId"],
            "notice_title": notice["title"],
            "author": notice["author"],
            "ctime": notice["ctime"],
            "teacher_profile": {
                "name": profile["name"],
                "campuses": profile["campuses"],
                "grades": profile["grades"],
                "subjects": profile["subjects"],
                "homerooms": profile["homerooms"],
                "leaders": profile["leaders"],
            },
            "work_plan": plan_data,
            "teaching_research_doc": research_data,
            "digest_text": "\n".join(md_lines),
        }

    def scan_personal_notices(
        self,
        teacher_name: str,
        extra_keywords: str = "",
        days: int = 14,
        include_attachments: bool = True,
        widget_names: list[str] | None = None,
        pagesize_per_widget: int = 20,
    ) -> dict[str, Any]:
        """Scan recent notices across school widgets (title + body + all readable attachments)
        for direct personal name mentions, trainings, meetings, and custom keywords."""
        if not portal_session.is_logged_in():
            return {"ok": False, "error": "尚未登录学校平台，请先在网页端（http://127.0.0.1:8060）登录学校账号。"}

        profile = build_teacher_profile_tags(teacher_name, extra_keywords)
        name = profile["name"]
        if not name and not profile["custom_keywords"]:
            return {"ok": False, "error": "请提供 teacher_name 或 extra_keywords。"}

        cutoff_dt = datetime.datetime.now() - datetime.timedelta(days=max(1, int(days)))
        cutoff_ms = int(cutoff_dt.timestamp() * 1000)

        target_widgets = self._resolve_widgets(widget_names)
        scanned_count = 0
        attachments_scanned = 0
        seen_ids: set[str] = set()
        matches: list[dict[str, Any]] = []
        archive_batch: list[dict[str, Any]] = []

        for w in target_widgets:
            try:
                res = portal_session.query_notices(
                    pagesize=pagesize_per_widget,
                    filter_mode="all",
                    appid=w["appid"],
                    inquire=w.get("inquire", 4),
                )
            except Exception:
                continue

            for n in res.get("notices") or []:
                aid = str(n.get("approvingId") or "")
                if aid and aid in seen_ids:
                    continue
                if aid:
                    seen_ids.add(aid)

                ctime_ms = int(n.get("ctime_ms") or 0)
                if ctime_ms and ctime_ms < cutoff_ms:
                    continue
                scanned_count += 1

                title = n.get("title") or ""
                body = n.get("body_text") or ""
                matched_reasons: list[str] = []
                snippets: list[str] = []
                match_level = "other"

                # 1. Check title & body for direct name mention
                if name and (name in title or name in body):
                    match_level = "direct_mention"
                    matched_reasons.append(f"通知标题/正文直接点名：{name}")
                    snippets.extend(_extract_snippets(title + "\n" + body, name, max_hits=3))

                # 2. Check custom keywords in title/body
                for kw in profile["custom_keywords"]:
                    if kw in title or kw in body:
                        if match_level == "other":
                            match_level = "keyword_match"
                        matched_reasons.append(f"正文命中关注词：{kw}")
                        snippets.extend(_extract_snippets(title + "\n" + body, kw, max_hits=2))

                # 3. Training / meeting / conference title check for teacher's subject/grade/all-staff
                if match_level == "other" and any(
                    k in title for k in ("培训", "会议", "教研", "公开课", "讲座", "通知", "安排", "值班", "考核", "评优")
                ):
                    lvl, rs = _evaluate_item_relevance(title, f"{title}\n{body[:600]}", profile)
                    if lvl in ("direct_mention", "role_match", "all_staff"):
                        match_level = lvl
                        matched_reasons.extend(rs)
                        if body:
                            snippets.append(_mask_sensitive_ids(re.sub(r"\s+", " ", body)[:180]))

                # 4. Scan readable attachments (.xlsx/.xls/.docx/.doc/.pdf)
                matched_attachments: list[dict[str, Any]] = []
                all_att_texts: list[str] = []
                if include_attachments:
                    for att in n.get("attachments") or []:
                        if not is_readable_attachment(att["name"]):
                            continue
                        attachments_scanned += 1
                        att_txt = self.get_attachment_text(att["path"], att["name"])
                        if not att_txt:
                            continue
                        all_att_texts.append(f"【附件:{att['name']}】\n{att_txt}")

                        att_hits: list[str] = []
                        if name and name in att_txt:
                            match_level = "direct_mention"
                            matched_reasons.append(f"附件《{att['name']}》中出现本人姓名：{name}")
                            att_hits.extend(_extract_snippets(att_txt, name, max_hits=4))
                        for kw in profile["custom_keywords"]:
                            if kw in att_txt:
                                if match_level == "other":
                                    match_level = "keyword_match"
                                matched_reasons.append(f"附件《{att['name']}》命中关注词：{kw}")
                                att_hits.extend(_extract_snippets(att_txt, kw, max_hits=2))

                        if att_hits:
                            matched_attachments.append({"filename": att["name"], "snippets": att_hits})

                archive_batch.append(
                    {
                        **n,
                        "widget": w["name"],
                        "attachments_text": "\n\n".join(all_att_texts),
                    }
                )

                if match_level != "other":
                    matches.append(
                        {
                            "approvingId": n.get("approvingId"),
                            "widget": w["name"],
                            "title": title,
                            "author": n.get("author", ""),
                            "orgname": n.get("orgname", ""),
                            "ctime": n.get("ctime", ""),
                            "category": n.get("category", "other"),
                            "match_level": match_level,
                            "match_reasons": list(dict.fromkeys(matched_reasons)),
                            "body_snippets": snippets[:4],
                            "matched_attachments": matched_attachments,
                            "all_attachments": [a["name"] for a in (n.get("attachments") or [])],
                        }
                    )

        self._save_cache()
        if archive_batch:
            try:
                notice_archive.upsert_many(archive_batch)
            except Exception:
                pass

        prio = {"direct_mention": 0, "keyword_match": 1, "role_match": 2, "all_staff": 3}
        matches.sort(key=lambda m: (prio.get(m["match_level"], 9), -(int(m.get("approvingId") or 0))))

        return {
            "ok": True,
            "teacher": name,
            "days": days,
            "widgets_scanned": [w["name"] for w in target_widgets],
            "notices_scanned": scanned_count,
            "attachments_scanned": attachments_scanned,
            "matched_count": len(matches),
            "matches": matches,
        }

    def check_unread_broad_alerts(
        self,
        teacher_name: str,
        extra_keywords: str = "",
        days: int = 7,
        only_unread: bool = True,
        mark_as_read: bool = True,
    ) -> dict[str, Any]:
        """Check for unread personal mentions/trainings AND newly published weekly work plan."""
        self._load_state()
        now_str = datetime.datetime.now().isoformat(timespec="seconds")
        self._state["last_full_scan_at"] = now_str

        # 1. Broad personal mention / training / meeting scan
        scan = self.scan_personal_notices(
            teacher_name=teacher_name,
            extra_keywords=extra_keywords,
            days=days,
            include_attachments=True,
        )
        if not scan.get("ok"):
            return scan

        bucket = self._teacher_bucket(teacher_name)
        seen_mentions = set(bucket.get("notified_mention_ids") or [])
        imported_invig_files = {
            f["filename"] for f in store.sources.get("invigilations", []) if isinstance(f, dict) and f.get("filename")
        }
        mention_alerts = []
        for m in scan["matches"]:
            # Only skip standard Excel invigilation sheets already imported into `store.invigilation_files`;
            # keep rich-text body rosters (e.g. 研究生考试监考名单) and non-standard/training docs!
            if m.get("category") == "invigilation" and any(
                att_name in imported_invig_files for att_name in (m.get("all_attachments") or [])
            ):
                continue
            aid = str(m.get("approvingId") or "")
            if only_unread and aid and aid in seen_mentions:
                continue
            mention_alerts.append(m)
            if mark_as_read and aid:
                seen_mentions.add(aid)

        # 2. Weekly work plan check (published Fri/Sat in 一周安排 + companion 教研活动通知.doc)
        seen_weekly = set(bucket.get("notified_weekly_ids") or [])
        seen_research = set(bucket.get("notified_research_ids") or [])
        weekly_alert = None
        wp = self.get_weekly_work_plan(
            teacher_name=teacher_name,
            extra_keywords=extra_keywords,
            week_offset=0,
            include_teaching_research_doc=True,
        )
        if wp.get("ok"):
            wid = str(wp.get("approvingId") or "")
            rid = str((wp.get("teaching_research_doc") or {}).get("approvingId") or "")
            is_new_wp = bool(wid and wid not in seen_weekly)
            is_new_rd = bool(rid and rid not in seen_research)
            if not only_unread or is_new_wp or is_new_rd:
                weekly_alert = wp
                if mark_as_read:
                    if wid:
                        seen_weekly.add(wid)
                    if rid:
                        seen_research.add(rid)

        if mark_as_read:
            bucket["notified_mention_ids"] = sorted(seen_mentions)
            bucket["notified_weekly_ids"] = sorted(seen_weekly)
            bucket["notified_research_ids"] = sorted(seen_research)
            self._save_state()

        return {
            "ok": True,
            "checked_at": now_str,
            "only_unread": only_unread,
            "mention_alert_count": len(mention_alerts),
            "mention_alerts": mention_alerts,
            "has_new_weekly_plan": weekly_alert is not None,
            "weekly_plan_alert": weekly_alert,
        }

    def sync_archive(
        self,
        pages_per_widget: int = 3,
        include_attachments: bool = True,
        widget_names: list[str] | None = None,
    ) -> dict[str, Any]:
        """Backfill historical notices & attachments across widgets into SQLite FTS5."""
        if not portal_session.is_logged_in():
            return {"ok": False, "error": "尚未登录学校平台，请先在网页端（http://127.0.0.1:8060）登录学校账号。"}

        target_widgets = self._resolve_widgets(widget_names)
        batch: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        pages = max(1, min(int(pages_per_widget), 10))
        att_count = 0

        for w in target_widgets:
            for p in range(1, pages + 1):
                try:
                    res = portal_session.query_notices(
                        curpage=p,
                        pagesize=25,
                        filter_mode="all",
                        appid=w["appid"],
                        inquire=w.get("inquire", 4),
                    )
                except Exception:
                    break
                items = res.get("notices") or []
                if not items:
                    break
                for n in items:
                    aid = str(n.get("approvingId") or "")
                    if aid and aid in seen_ids:
                        continue
                    if aid:
                        seen_ids.add(aid)
                    att_texts: list[str] = []
                    if include_attachments:
                        for att in n.get("attachments") or []:
                            if not is_readable_attachment(att["name"]):
                                continue
                            att_count += 1
                            txt = self.get_attachment_text(att["path"], att["name"])
                            if txt:
                                att_texts.append(f"【附件:{att['name']}】\n{txt}")
                    batch.append(
                        {
                            **n,
                            "widget": w["name"],
                            "attachments_text": "\n\n".join(att_texts),
                        }
                    )

        self._save_cache()
        indexed = notice_archive.upsert_many(batch)
        return {
            "ok": True,
            "synced_notices": indexed,
            "attachments_processed": att_count,
            "archive_stats": notice_archive.stats(),
        }


notice_monitor = NoticeMonitor()
