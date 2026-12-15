"""Universal timetable parser for XM6Z 东渡校区, 同安校区, and 初中部 Excel workbooks."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .workbook import (
    SheetGrid,
    infer_campus_from_text,
    load_workbook_sheets,
    parse_teacher_entries,
)

# 1-char / short subject aliases used inside high school slash tokens and junior high grids
SHORT_SUBJECT_MAP = {
    "语": "语文",
    "数": "数学",
    "英": "英语",
    "物": "物理",
    "化": "化学",
    "生": "生物",
    "政": "政治",
    "地": "地理",
    "历": "历史",
    "体": "体育",
    "音": "音乐",
    "美": "美术",
    "信": "信息",
    "通": "通用",
    "心": "心理",
    "道法": "道法",
    "自": "自习",
}

HIGH_SCHOOL_SHORT_MAP = {
    **SHORT_SUBJECT_MAP,
    "音": "音鉴",
    "美选": "美术",
}

JUNIOR_SHORT_MAP = {
    **SHORT_SUBJECT_MAP,
    "信": "信息技术",
    "综实智能": "综合实践 人工智能",
}

DAY_CHAR_TO_NUM = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "日": 7}


def _infer_grade_from_text(text: str) -> str:
    for g in ["高一", "高二", "高三", "初一", "初二", "初三"]:
        if g in text:
            return g
    if "博雅书院" in text:
        return "初二博雅书院"
    return "未知年级"


def _extract_class_num(val_text: str) -> int | None:
    m = re.match(r"^(\d{1,2})\s*班?$", val_text.strip())
    return int(m.group(1)) if m else None


def parse_timetable_file(path: str | Path, filename: str | None = None) -> dict[str, Any]:
    """Auto-detect campus/layout and parse all grades from a timetable workbook."""
    p = Path(path)
    fname = filename or p.name
    sheets = load_workbook_sheets(p)
    file_campus = infer_campus_from_text(fname)

    # Detect Junior High workbook: has sheets ending in '课表' paired with '教师'
    sheet_names = [s.name for s in sheets]
    is_junior = any("教师" in n for n in sheet_names) or file_campus == "初中部"
    is_dual_high = any("任课表" in n for n in sheet_names)

    all_slots: list[dict[str, Any]] = []
    all_assignments: list[dict[str, Any]] = []
    all_homerooms: list[dict[str, Any]] = []
    all_leaders: list[dict[str, Any]] = []
    all_class_grids: list[dict[str, Any]] = []
    meta_grades: list[str] = []

    if is_junior:
        campus = "初中部"
        res = _parse_junior_workbook(sheets, fname)
        all_slots.extend(res["slots"])
        all_assignments.extend(res["assignments"])
        all_homerooms.extend(res["homerooms"])
        all_leaders.extend(res["leaders"])
        all_class_grids.extend(res["class_grids"])
        meta_grades.extend(res["grades"])
    elif is_dual_high:
        campus = file_campus if file_campus != "未知校区" else "同安校区"
        res = _parse_dual_high_workbook(sheets, campus, fname)
        all_slots.extend(res["slots"])
        all_assignments.extend(res["assignments"])
        all_homerooms.extend(res["homerooms"])
        all_leaders.extend(res["leaders"])
        all_class_grids.extend(res["class_grids"])
        meta_grades.extend(res["grades"])
    else:
        campus = file_campus if file_campus != "未知校区" else "东渡校区"
        res = _parse_single_sheet_high_workbook(sheets, campus, fname)
        all_slots.extend(res["slots"])
        all_assignments.extend(res["assignments"])
        all_homerooms.extend(res["homerooms"])
        all_leaders.extend(res["leaders"])
        all_class_grids.extend(res["class_grids"])
        meta_grades.extend(res["grades"])

    return {
        "filename": fname,
        "campus": campus,
        "grades": meta_grades,
        "slots": all_slots,
        "assignments": all_assignments,
        "homerooms": all_homerooms,
        "leaders": all_leaders,
        "class_grids": all_class_grids,
    }


# ---------------------------------------------------------------------------
# High School Helpers (Shared by 东渡 single-sheet and 同安 dual-sheet)
# ---------------------------------------------------------------------------


def _find_teacher_table_header_row(sheet: SheetGrid, start_row: int = 0) -> tuple[int, int] | None:
    """Find (row, col) of the '班级' header for a high-school 任课表."""
    for r in range(start_row, sheet.nrows):
        for c in range(sheet.ncols):
            if re.sub(r"\s+", "", sheet.text(r, c)) == "班级":
                # Verify this row also contains '语文' or '数学' or '班主任'
                row_vals = [re.sub(r"\s+", "", sheet.text(r, cc)) for cc in range(c + 1, sheet.ncols)]
                if any(k in row_vals for k in ("班主任", "语文", "数学")):
                    return (r, c)
    return None


def _parse_high_teacher_table(
    sheet: SheetGrid, campus: str, grade: str, header_row: int, class_col: int
) -> dict[str, Any]:
    """Parse high school 任课表 -> per-class subject->teachers map, homerooms, leaders."""
    # Map column index -> subject name
    subj_cols: dict[int, str] = {}
    homeroom_col: int | None = None
    for c in range(class_col + 1, sheet.ncols):
        h = re.sub(r"\s+", "", sheet.text(header_row, c))
        if not h:
            continue
        if h == "班主任":
            homeroom_col = c
        elif h in {
            "语文", "数学", "英语", "物理", "历史", "化学", "生物",
            "政治", "地理", "体育", "美术", "信息", "音鉴", "通用", "心理", "音乐",
        }:
            subj_cols[c] = h

    class_rows: list[tuple[int, int, str]] = []  # (row_idx, class_num, track)
    leaders: list[dict[str, Any]] = []
    leader_start_row: int | None = None

    for r in range(header_row + 1, sheet.nrows):
        c_txt = re.sub(r"\s+", "", sheet.text(r, class_col))
        if not c_txt:
            # Check if this is continuation row of 备课组长
            if leader_start_row is not None and r == leader_start_row + 1:
                _extract_leaders_from_row(sheet, r, campus, grade, subj_cols, homeroom_col, leaders)
            continue
        if "备课组长" in c_txt or "段长" in c_txt:
            leader_start_row = r
            _extract_leaders_from_row(sheet, r, campus, grade, subj_cols, homeroom_col, leaders)
            continue
        if "周课时" in c_txt:
            leader_start_row = None
            continue
        cls_num = _extract_class_num(c_txt)
        if cls_num is not None:
            # Look for track label between class_col+1 and homeroom_col-1
            track = ""
            end_track_c = homeroom_col if homeroom_col else class_col + 6
            for tc in range(class_col + 1, min(end_track_c, sheet.ncols)):
                t = sheet.text(r, tc)
                if t:
                    track = t
                    break
            class_rows.append((r, cls_num, track))

    # Build raw teacher matrix per (class_num, subject)
    class_teachers: dict[int, dict[str, list[dict[str, Any]]]] = {}
    class_tracks: dict[int, str] = {}
    homerooms: list[dict[str, Any]] = []
    homeroom_by_class: dict[int, list[str]] = {}
    assignments: list[dict[str, Any]] = []

    # Detect pool cells (e.g. 体育 or 音鉴 with >= 4 teachers covering blank classes below)
    pool_fill: dict[int, dict[int, list[tuple[str, str]]]] = {}  # col -> {row_idx: entries}
    for col, subj in subj_cols.items():
        active_pool: list[tuple[str, str]] | None = None
        for idx, (r, cls_num, _) in enumerate(class_rows):
            entries = parse_teacher_entries(sheet.val(r, col))
            if entries:
                if len(entries) >= 4 and subj in {"体育", "音鉴", "美术", "音乐"}:
                    active_pool = entries
                    pool_fill.setdefault(col, {})[r] = entries
                else:
                    active_pool = None
            elif active_pool is not None:
                pool_fill.setdefault(col, {})[r] = active_pool

    for r, cls_num, track in class_rows:
        class_tracks[cls_num] = track
        class_label = f"{grade}{cls_num}班"
        class_teachers[cls_num] = {}

        if homeroom_col is not None:
            hr_entries = parse_teacher_entries(sheet.val(r, homeroom_col))
            homeroom_by_class[cls_num] = [n for n, _ in hr_entries]
            for name, note in hr_entries:
                homerooms.append(
                    {
                        "teacher": name,
                        "campus": campus,
                        "grade": grade,
                        "class_num": cls_num,
                        "class_label": class_label,
                        "track": track,
                    }
                )

        for col, subj in subj_cols.items():
            is_pool = col in pool_fill and r in pool_fill[col]
            entries = pool_fill[col][r] if is_pool else parse_teacher_entries(sheet.val(r, col))
            if not entries:
                continue
            class_teachers[cls_num][subj] = [
                {"teacher": name, "note": note, "is_pool": is_pool} for name, note in entries
            ]
            for name, note in entries:
                assignments.append(
                    {
                        "teacher": name,
                        "campus": campus,
                        "grade": grade,
                        "class_num": cls_num,
                        "class_label": class_label,
                        "subject": subj,
                        "track": track,
                        "note": ("走班/年级统排" if is_pool else note),
                        "is_pool": is_pool,
                    }
                )

    return {
        "class_teachers": class_teachers,
        "class_tracks": class_tracks,
        "homerooms": homerooms,
        "homeroom_by_class": homeroom_by_class,
        "leaders": leaders,
        "assignments": assignments,
    }


def _extract_leaders_from_row(
    sheet: SheetGrid,
    r: int,
    campus: str,
    grade: str,
    subj_cols: dict[int, str],
    homeroom_col: int | None,
    leaders: list[dict[str, Any]],
) -> None:
    # Check 段长 columns (between class_col and first subject col)
    first_subj_col = min(subj_cols.keys()) if subj_cols else sheet.ncols
    start_c = (homeroom_col - 6) if homeroom_col else 14
    for c in range(max(0, start_c), first_subj_col):
        if c in subj_cols:
            continue
        for name, _ in parse_teacher_entries(sheet.val(r, c)):
            leaders.append({"teacher": name, "campus": campus, "grade": grade, "role": f"{grade}段长"})
    for c, subj in subj_cols.items():
        for name, _ in parse_teacher_entries(sheet.val(r, c)):
            leaders.append(
                {"teacher": name, "campus": campus, "grade": grade, "role": f"{grade}{subj}备课组长"}
            )


def _resolve_high_subject_token(
    raw_token: str, class_subj_map: dict[str, list[dict[str, Any]]]
) -> list[tuple[str, str, str]]:
    """Resolve a timetable cell text into [(subject, week_type, note), ...].

    week_type in {'all', 'odd', 'even'}.
    """
    tok = re.sub(r"\s+", "", raw_token)
    if not tok or tok in {"自习", "空", "-", "/"}:
        return []

    # Slash alternating subjects: 单周上前面, 双周上后面 (e.g., 通/心, 英/语, 政/地, 音/物, 自/政)
    if "/" in tok:
        parts = tok.split("/")
        if len(parts) == 2:
            out: list[tuple[str, str, str]] = []
            for idx, p in enumerate(parts):
                wtype = "odd" if idx == 0 else "even"
                subj = HIGH_SCHOOL_SHORT_MAP.get(p, p)
                if subj and subj != "自习":
                    out.append((subj, wtype, ""))
            return out

    # Direct match or alias
    if tok in HIGH_SCHOOL_SHORT_MAP:
        subj = HIGH_SCHOOL_SHORT_MAP[tok]
        return [(subj, "all", "")] if subj != "自习" else []

    if tok in class_subj_map:
        return [(tok, "all", "")]

    # Special Grade 12 tutoring slots
    if tok.endswith("辅导"):
        prefix = tok[:-2]
        if prefix in {"语文", "数学", "英语"}:
            return [(prefix, "all", "辅导")]
        if prefix == "物史":
            out = []
            for s in ("物理", "历史"):
                if s in class_subj_map:
                    out.append((s, "all", "物史辅导"))
            return out
        if prefix in {"选科", "选课"}:
            out = []
            for s in ("化学", "生物", "政治", "地理"):
                if s in class_subj_map:
                    out.append((s, "all", "选科辅导"))
            return out

    return [(tok, "all", "")]


def _parse_high_schedule_grid(
    sheet: SheetGrid,
    campus: str,
    grade: str,
    teacher_info: dict[str, Any],
    filename: str,
    max_row_limit: int | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Parse Mon-Fri high school timetable grid and join with teacher_info."""
    scan_rows = min(max_row_limit or sheet.nrows, sheet.nrows)

    # 1. Locate day header row (contains '星期一')
    day_row = None
    day_starts: list[tuple[int, int]] = []  # (day_num, start_col)
    for r in range(min(6, scan_rows)):
        found: list[tuple[int, int]] = []
        for c in range(sheet.ncols):
            t = re.sub(r"\s+", "", sheet.text(r, c))
            m = re.match(r"^星期([一二三四五六日])$", t)
            if m:
                found.append((DAY_CHAR_TO_NUM[m.group(1)], c))
        if len(found) >= 5:
            day_row = r
            day_starts = found
            break

    if day_row is None:
        return [], {}

    # 2. Locate '班级' row directly below day_row
    class_row = day_row + 1
    col_to_day_class: dict[int, tuple[int, int]] = {}
    for idx, (day_num, sc) in enumerate(day_starts):
        ec = day_starts[idx + 1][1] if idx + 1 < len(day_starts) else sheet.ncols
        for c in range(sc, ec):
            cls_num = _extract_class_num(sheet.text(class_row, c))
            if cls_num is not None:
                col_to_day_class[c] = (day_num, cls_num)

    # 3. Parse period rows ('第1节' .. '第9节') and morning/closing rows
    slots: list[dict[str, Any]] = []
    class_grids: dict[int, dict[str, Any]] = {}
    class_teachers = teacher_info["class_teachers"]
    class_tracks = teacher_info["class_tracks"]

    for r in range(class_row + 1, scan_rows):
        p_label = re.sub(r"\s+", "", sheet.text(r, 0))
        if p_label == "班级":
            break
        m_p = re.match(r"^第(\d+)节$", p_label)
        if not m_p:
            continue
        period = int(m_p.group(1))

        for c, (day_num, cls_num) in col_to_day_class.items():
            raw_tok = sheet.merged_text(r, c)
            if not raw_tok:
                continue
            cls_label = f"{grade}{cls_num}班"
            subj_map = class_teachers.get(cls_num, {})
            resolved = _resolve_high_subject_token(raw_tok, subj_map)

            # Record for class-view grid
            cg = class_grids.setdefault(
                cls_num,
                {
                    "campus": campus,
                    "grade": grade,
                    "class_num": cls_num,
                    "class_label": cls_label,
                    "track": class_tracks.get(cls_num, ""),
                    "homeroom": teacher_info["homeroom_by_class"].get(cls_num, []),
                    "cells": [],
                },
            )
            teacher_names_for_cell: list[str] = []

            for subj, wtype, note in resolved:
                t_list = subj_map.get(subj, [])
                for t_rec in t_list:
                    teacher_names_for_cell.append(t_rec["teacher"])
                    combined_note = "·".join(x for x in [note, t_rec.get("note", "")] if x)
                    slots.append(
                        {
                            "teacher": t_rec["teacher"],
                            "campus": campus,
                            "grade": grade,
                            "class_num": cls_num,
                            "class_label": cls_label,
                            "track": class_tracks.get(cls_num, ""),
                            "day": day_num,
                            "period": period,
                            "subject": subj,
                            "raw_token": raw_tok,
                            "week_type": wtype,
                            "note": combined_note,
                            "is_pool": t_rec.get("is_pool", False),
                            "source_file": filename,
                        }
                    )

            cg["cells"].append(
                {
                    "day": day_num,
                    "period": period,
                    "raw_token": raw_tok,
                    "teachers": list(dict.fromkeys(teacher_names_for_cell))[:4],
                }
            )

    return slots, class_grids


def _parse_high_saturday_sheet(
    sheet: SheetGrid, campus: str, grade: str, teacher_info: dict[str, Any], filename: str
) -> list[dict[str, Any]]:
    """Parse 东渡高三周六 (周六A表 / 周六B表 / 周六C表) sheet."""
    group_row = None
    groups: list[tuple[str, int, str]] = []  # (group_name, start_col, dates_text)
    for r in range(min(5, sheet.nrows)):
        found: list[tuple[str, int]] = []
        for c in range(sheet.ncols):
            t = re.sub(r"\s+", "", sheet.text(r, c))
            m = re.match(r"^周六([A-Z])表$", t)
            if m:
                found.append((m.group(1), c))
        if found:
            group_row = r
            for gname, sc in found:
                dates = sheet.text(r + 1, sc)
                groups.append((gname, sc, dates))
            break

    if group_row is None:
        return []

    # Find 班级 row
    class_row = None
    for r in range(group_row + 1, min(group_row + 4, sheet.nrows)):
        if re.sub(r"\s+", "", sheet.text(r, 0)) == "班级":
            class_row = r
            break
    if class_row is None:
        return []

    col_to_group_class: dict[int, tuple[str, str, int]] = {}
    for idx, (gname, sc, dates) in enumerate(groups):
        ec = groups[idx + 1][1] if idx + 1 < len(groups) else sheet.ncols
        for c in range(sc, ec):
            cls_num = _extract_class_num(sheet.text(class_row, c))
            if cls_num is not None:
                col_to_group_class[c] = (gname, dates, cls_num)

    slots: list[dict[str, Any]] = []
    class_teachers = teacher_info["class_teachers"]
    class_tracks = teacher_info["class_tracks"]

    for r in range(class_row + 1, sheet.nrows):
        p_label = re.sub(r"\s+", "", sheet.text(r, 0))
        m_p = re.match(r"^第(\d+)节$", p_label)
        if not m_p:
            continue
        period = int(m_p.group(1))
        for c, (gname, dates, cls_num) in col_to_group_class.items():
            raw_tok = sheet.text(r, c)
            if not raw_tok or "由下午第二节" in raw_tok:
                continue
            subj_map = class_teachers.get(cls_num, {})
            resolved = _resolve_high_subject_token(raw_tok, subj_map)
            for subj, wtype, note in resolved:
                for t_rec in subj_map.get(subj, []):
                    slots.append(
                        {
                            "teacher": t_rec["teacher"],
                            "campus": campus,
                            "grade": grade,
                            "class_num": cls_num,
                            "class_label": f"{grade}{cls_num}班",
                            "track": class_tracks.get(cls_num, ""),
                            "day": 6,
                            "period": period,
                            "subject": subj,
                            "raw_token": raw_tok,
                            "week_type": wtype,
                            "note": f"周六{gname}表",
                            "saturday_group": gname,
                            "saturday_dates": dates,
                            "is_pool": t_rec.get("is_pool", False),
                            "source_file": filename,
                        }
                    )
    return slots


def _parse_single_sheet_high_workbook(
    sheets: list[SheetGrid], campus: str, filename: str
) -> dict[str, Any]:
    """Parse 东渡校区 style workbook where each grade sheet holds both grid and 任课表."""
    slots: list[dict[str, Any]] = []
    assignments: list[dict[str, Any]] = []
    homerooms: list[dict[str, Any]] = []
    leaders: list[dict[str, Any]] = []
    class_grids: list[dict[str, Any]] = []
    grades: list[str] = []
    grade_teacher_cache: dict[str, dict[str, Any]] = {}
    sat_sheets: list[SheetGrid] = []

    for sheet in sheets:
        if sheet.nrows < 5:
            continue
        title = sheet.text(0, 0) + " " + sheet.name
        if "周六" in sheet.name or "周六" in title:
            sat_sheets.append(sheet)
            continue
        grade = _infer_grade_from_text(title)
        hdr = _find_teacher_table_header_row(sheet, start_row=10)
        if hdr is None:
            continue
        hdr_row, cls_col = hdr
        t_info = _parse_high_teacher_table(sheet, campus, grade, hdr_row, cls_col)
        grade_teacher_cache[grade] = t_info
        g_slots, g_grids = _parse_high_schedule_grid(
            sheet, campus, grade, t_info, filename, max_row_limit=hdr_row
        )
        slots.extend(g_slots)
        assignments.extend(t_info["assignments"])
        homerooms.extend(t_info["homerooms"])
        leaders.extend(t_info["leaders"])
        class_grids.extend(g_grids.values())
        if grade not in grades:
            grades.append(grade)

    for ssheet in sat_sheets:
        title = ssheet.text(0, 0) + " " + ssheet.name
        grade = _infer_grade_from_text(title)
        t_info = grade_teacher_cache.get(grade)
        if t_info:
            slots.extend(_parse_high_saturday_sheet(ssheet, campus, grade, t_info, filename))

    return {
        "slots": slots,
        "assignments": assignments,
        "homerooms": homerooms,
        "leaders": leaders,
        "class_grids": class_grids,
        "grades": grades,
    }


def _parse_dual_high_workbook(
    sheets: list[SheetGrid], campus: str, filename: str
) -> dict[str, Any]:
    """Parse 同安校区 style workbook with paired <年级>任课表 + <年级>课程表 sheets."""
    by_name = {s.name: s for s in sheets}
    slots: list[dict[str, Any]] = []
    assignments: list[dict[str, Any]] = []
    homerooms: list[dict[str, Any]] = []
    leaders: list[dict[str, Any]] = []
    class_grids: list[dict[str, Any]] = []
    grades: list[str] = []

    for grade in ["高一", "高二", "高三"]:
        t_sheet = next((s for s in sheets if grade in s.name and "任课" in s.name), None)
        c_sheet = next((s for s in sheets if grade in s.name and "课" in s.name and "任课" not in s.name), None)
        if not t_sheet or not c_sheet:
            continue
        hdr = _find_teacher_table_header_row(t_sheet, start_row=0)
        if not hdr:
            continue
        t_info = _parse_high_teacher_table(t_sheet, campus, grade, hdr[0], hdr[1])
        g_slots, g_grids = _parse_high_schedule_grid(c_sheet, campus, grade, t_info, filename)
        slots.extend(g_slots)
        assignments.extend(t_info["assignments"])
        homerooms.extend(t_info["homerooms"])
        leaders.extend(t_info["leaders"])
        class_grids.extend(g_grids.values())
        grades.append(grade)

    # Suppress unused variable warning
    _ = by_name
    return {
        "slots": slots,
        "assignments": assignments,
        "homerooms": homerooms,
        "leaders": leaders,
        "class_grids": class_grids,
        "grades": grades,
    }


# ---------------------------------------------------------------------------
# Junior High Parser (初中部)
# ---------------------------------------------------------------------------


def _normalize_junior_header(raw: str) -> str:
    s = re.sub(r"\s+", "", raw)
    if s.startswith("校本课程2"):
        return "校本课程2"
    if s.startswith("校本课程3"):
        if "心理" in s or "劳动" in s or "电工" in s:
            return "校本3_心理劳动电工"
        return "校本课程3"
    if s.startswith("校本课程4"):
        if "心理" in s or "劳动" in s:
            return "校本4_心理劳动"
        if "选修" in s:
            return "校本4_选修"
        return "校本课程4"
    if s.startswith("校本课程5"):
        return "校本课程5"
    if "综合实践" in s or "人工智能" in s:
        return "综合实践 人工智能"
    return s


def _parse_junior_teacher_sheet(
    sheet: SheetGrid, group_label: str
) -> dict[str, Any]:
    campus = "初中部"
    # Find header row with '班级'
    hdr_row = None
    for r in range(min(8, sheet.nrows)):
        if re.sub(r"\s+", "", sheet.text(r, 0)) == "班级":
            hdr_row = r
            break
    if hdr_row is None:
        return {}

    col_subj: dict[int, str] = {}
    homeroom_col: int | None = None
    pe_col: int | None = None
    elective_start_col: int | None = None

    for c in range(1, sheet.ncols):
        raw_h = sheet.text(hdr_row, c)
        if not raw_h:
            continue
        nh = _normalize_junior_header(raw_h)
        if nh == "班主任":
            homeroom_col = c
        else:
            col_subj[c] = nh
            if nh == "体育":
                pe_col = c
            if nh == "校本4_选修":
                elective_start_col = c

    # Collect class rows
    class_rows: list[tuple[int, int]] = []
    leaders: list[dict[str, Any]] = []
    for r in range(hdr_row + 1, sheet.nrows):
        c0 = re.sub(r"\s+", "", sheet.text(r, 0))
        if not c0:
            continue
        if "段长" in c0:
            for c in range(1, sheet.ncols):
                for name, note in parse_teacher_entries(sheet.val(r, c)):
                    role = f"{group_label}{note}" if note else f"{group_label}段长"
                    leaders.append({"teacher": name, "campus": campus, "grade": group_label, "role": role})
            continue
        cls_num = _extract_class_num(c0)
        if cls_num is not None:
            class_rows.append((r, cls_num))

    # Special 1: Handle paired 女/男 PE teachers spanning blank rows below
    pe_by_class: dict[int, list[tuple[str, str]]] = {}
    if pe_col is not None:
        i = 0
        while i < len(class_rows):
            r, cls_num = class_rows[i]
            entries = parse_teacher_entries(sheet.val(r, pe_col))
            if entries and any("女" in note for _, note in entries):
                # Check if next row has 男 teacher
                group_entries = list(entries)
                j = i + 1
                if j < len(class_rows):
                    next_entries = parse_teacher_entries(sheet.val(class_rows[j][0], pe_col))
                    if next_entries and any("男" in note for _, note in next_entries):
                        group_entries.extend(next_entries)
                        j += 1
                # Extend through all following blank PE rows
                while j < len(class_rows) and not parse_teacher_entries(sheet.val(class_rows[j][0], pe_col)):
                    j += 1
                for k in range(i, j):
                    pe_by_class[class_rows[k][1]] = group_entries
                i = j
            else:
                if entries:
                    pe_by_class[cls_num] = entries
                i += 1

    # Special 2: Grade-wide stacked sub-subject columns (e.g. 心理/劳动/电工 or 心理/劳动)
    grade_sub_teachers: dict[str, list[tuple[str, str]]] = {}
    for c, nh in col_subj.items():
        if nh == "校本3_心理劳动电工":
            sub_names = ["心理", "劳动", "电工"]
            stacked: list[list[tuple[str, str]]] = []
            for r, _ in class_rows:
                e = parse_teacher_entries(sheet.val(r, c))
                if e:
                    stacked.append(e)
            for idx, sname in enumerate(sub_names):
                if idx < len(stacked):
                    grade_sub_teachers[sname] = stacked[idx]
        elif nh == "校本4_心理劳动":
            sub_names = ["心理", "劳动"]
            stacked = []
            for r, _ in class_rows:
                e = parse_teacher_entries(sheet.val(r, c))
                if e:
                    stacked.append(e)
            for idx, sname in enumerate(sub_names):
                if idx < len(stacked):
                    grade_sub_teachers[sname] = stacked[idx]

    # Special 3: 校本4_选修 columns (row hdr_row+1 has sub-names like 阿卡贝拉, 朗诵, 舞蹈, 书法)
    elective_pool: list[tuple[str, str]] = []  # (teacher, course_name)
    if elective_start_col is not None and class_rows:
        first_cls_r = class_rows[0][0]
        for c in range(elective_start_col, sheet.ncols):
            sub_course = re.sub(r"\s+", "", sheet.text(hdr_row + 1, c))
            t_entries = parse_teacher_entries(sheet.val(first_cls_r, c))
            for name, _ in t_entries:
                elective_pool.append((name, sub_course or "选修"))

    # Build per-class teacher mapping
    class_teachers: dict[int, dict[str, list[dict[str, Any]]]] = {}
    homerooms: list[dict[str, Any]] = []
    homeroom_by_class: dict[int, list[str]] = {}
    assignments: list[dict[str, Any]] = []

    for r, cls_num in class_rows:
        cls_label = f"{group_label}{cls_num}班"
        class_teachers[cls_num] = {}

        if homeroom_col is not None:
            hrs = parse_teacher_entries(sheet.val(r, homeroom_col))
            homeroom_by_class[cls_num] = [n for n, _ in hrs]
            for name, _ in hrs:
                homerooms.append(
                    {
                        "teacher": name,
                        "campus": campus,
                        "grade": group_label,
                        "class_num": cls_num,
                        "class_label": cls_label,
                        "track": "",
                    }
                )

        for c, nh in col_subj.items():
            if nh in {"校本3_心理劳动电工", "校本4_心理劳动", "校本4_选修"}:
                continue
            if nh == "体育":
                entries = pe_by_class.get(cls_num, [])
                is_pool = len(entries) >= 2
            else:
                entries = parse_teacher_entries(sheet.val(r, c))
                is_pool = False
            if not entries:
                continue
            class_teachers[cls_num][nh] = [
                {"teacher": name, "note": note, "is_pool": is_pool} for name, note in entries
            ]
            for name, note in entries:
                assignments.append(
                    {
                        "teacher": name,
                        "campus": campus,
                        "grade": group_label,
                        "class_num": cls_num,
                        "class_label": cls_label,
                        "subject": nh,
                        "track": "",
                        "note": note,
                        "is_pool": is_pool,
                    }
                )

        # Attach grade-wide 心理/劳动/电工 to each class
        for sname, entries in grade_sub_teachers.items():
            class_teachers[cls_num][sname] = [
                {"teacher": name, "note": f"校本({sname})", "is_pool": False} for name, _ in entries
            ]

    return {
        "class_teachers": class_teachers,
        "homerooms": homerooms,
        "homeroom_by_class": homeroom_by_class,
        "leaders": leaders,
        "assignments": assignments,
        "elective_pool": elective_pool,
    }


def _resolve_junior_subject_token(
    raw_token: str,
    class_subj_map: dict[str, list[dict[str, Any]]],
    homeroom_teachers: list[str],
    elective_pool: list[tuple[str, str]],
) -> list[tuple[str, str, str, list[dict[str, Any]]]]:
    """Resolve junior high timetable token -> [(subject, week_type, note, teacher_recs)]."""
    tok = re.sub(r"\s+", "", raw_token)
    if not tok or tok in {"课后服务", "体锻、课后服务", "体锻", "社团活动、特色课程"}:
        return []

    # Homeroom / 班会
    if "班会" in tok:
        if homeroom_teachers:
            return [
                (
                    "班会",
                    "all",
                    "班主任",
                    [{"teacher": n, "note": "班主任", "is_pool": False} for n in homeroom_teachers],
                )
            ]
        return []

    # 校本4选修 / 校本5选修 -> elective pool
    if "选修" in tok and elective_pool:
        return [
            (
                "校本选修",
                "all",
                "",
                [{"teacher": n, "note": c_name, "is_pool": True} for n, c_name in elective_pool],
            )
        ]

    # Alternating 2-char 校本 pairs: 校本3心劳, 校本3劳心, 校本3心电, 校本3电心, 校本4心劳, 校本4劳心
    m_xb = re.match(r"^校本[34]([心劳电])([心劳电])$", tok)
    if m_xb:
        char_map = {"心": "心理", "劳": "劳动", "电": "电工"}
        s1, s2 = char_map[m_xb.group(1)], char_map[m_xb.group(2)]
        out = []
        if s1 in class_subj_map:
            out.append((s1, "odd", "校本", class_subj_map[s1]))
        if s2 in class_subj_map:
            out.append((s2, "even", "校本", class_subj_map[s2]))
        return out

    # Named 校本 courses
    if tok.startswith("校本2"):
        return [(tok, "all", "", class_subj_map.get("校本课程2", []))]
    if tok.startswith("校本3"):
        return [(tok, "all", "", class_subj_map.get("校本课程3", []))]
    if tok.startswith("校本4"):
        return [(tok, "all", "", class_subj_map.get("校本课程4", []))]
    if tok.startswith("校本5"):
        return [(tok, "all", "", class_subj_map.get("校本课程5", []))]

    # 博雅书院 '艺' -> 音乐/美术 alternating
    if tok == "艺":
        out = []
        if "音乐" in class_subj_map:
            out.append(("音乐", "odd", "艺术", class_subj_map["音乐"]))
        if "美术" in class_subj_map:
            out.append(("美术", "even", "艺术", class_subj_map["美术"]))
        return out

    # Junior 3 combined 2-char odd/even tokens: 化音, 音化, 历美, 美历
    if tok in {"化音", "音化", "历美", "美历"}:
        s1 = JUNIOR_SHORT_MAP[tok[0]]
        s2 = JUNIOR_SHORT_MAP[tok[1]]
        out = []
        if s1 in class_subj_map:
            out.append((s1, "odd", "", class_subj_map[s1]))
        if s2 in class_subj_map:
            out.append((s2, "even", "", class_subj_map[s2]))
        return out

    # Direct abbreviation lookup
    subj = JUNIOR_SHORT_MAP.get(tok, tok)
    if subj in class_subj_map:
        return [(subj, "all", "", class_subj_map[subj])]

    return []


def _parse_junior_workbook(sheets: list[SheetGrid], filename: str) -> dict[str, Any]:
    campus = "初中部"
    slots: list[dict[str, Any]] = []
    assignments: list[dict[str, Any]] = []
    homerooms: list[dict[str, Any]] = []
    leaders: list[dict[str, Any]] = []
    class_grids: list[dict[str, Any]] = []
    grades: list[str] = []

    pairs = [
        ("初一课表", "初一教师", "初一"),
        ("初二平行班课表", "初二平行班教师", "初二"),
        ("博雅书院课表", "博雅书院教师", "初二博雅书院"),
        ("初三课表", "初三教师", "初三"),
    ]
    sheet_map = {s.name: s for s in sheets}

    # Fallback dynamic pairing if sheet names vary in future semesters
    discovered_pairs: list[tuple[SheetGrid, SheetGrid, str]] = []
    used_names: set[str] = set()
    for c_name, t_name, label in pairs:
        if c_name in sheet_map and t_name in sheet_map:
            discovered_pairs.append((sheet_map[c_name], sheet_map[t_name], label))
            used_names.add(c_name)
            used_names.add(t_name)

    for s in sheets:
        if s.name in used_names or "课表" not in s.name:
            continue
        prefix = s.name.replace("课表", "")
        t_sheet = sheet_map.get(prefix + "教师") or sheet_map.get(prefix + "任课表")
        if t_sheet:
            discovered_pairs.append((s, t_sheet, prefix or _infer_grade_from_text(s.text(0, 0))))

    for c_sheet, t_sheet, group_label in discovered_pairs:
        t_info = _parse_junior_teacher_sheet(t_sheet, group_label)
        if not t_info:
            continue
        grades.append(group_label)
        assignments.extend(t_info["assignments"])
        homerooms.extend(t_info["homerooms"])
        leaders.extend(t_info["leaders"])

        # Find day/section/period header rows in c_sheet
        day_row = None
        for r in range(min(8, c_sheet.nrows)):
            c0 = re.sub(r"\s+", "", c_sheet.text(r, 0))
            if c0 in {"班", "班级"}:
                day_row = r
                break
        if day_row is None:
            continue

        sec_row = day_row + 1
        per_row = day_row + 2

        col_to_day_period: dict[int, tuple[int, int]] = {}
        cur_day: int | None = None
        cur_sec = "上午"
        for c in range(2, c_sheet.ncols):
            d_txt = re.sub(r"\s+", "", c_sheet.text(day_row, c))
            if d_txt in DAY_CHAR_TO_NUM:
                cur_day = DAY_CHAR_TO_NUM[d_txt]
            s_txt = re.sub(r"\s+", "", c_sheet.text(sec_row, c))
            if s_txt in {"上午", "下午"}:
                cur_sec = s_txt
            p_txt = re.sub(r"\s+", "", c_sheet.text(per_row, c))
            if cur_day is not None and p_txt.isdigit():
                p_num = int(p_txt)
                overall_p = p_num if cur_sec == "上午" else (4 + p_num)
                col_to_day_period[c] = (cur_day, overall_p)

        # Parse class rows below per_row
        class_teachers = t_info["class_teachers"]
        hr_by_class = t_info["homeroom_by_class"]
        elective_pool = t_info["elective_pool"]

        for r in range(per_row + 1, c_sheet.nrows):
            cls_num = _extract_class_num(c_sheet.text(r, 0))
            if cls_num is None:
                continue
            cls_label = f"{group_label}{cls_num}班"
            subj_map = class_teachers.get(cls_num, {})
            hr_list = hr_by_class.get(cls_num, [])

            cg = {
                "campus": campus,
                "grade": group_label,
                "class_num": cls_num,
                "class_label": cls_label,
                "track": "",
                "homeroom": hr_list,
                "cells": [],
            }

            for c, (day_num, period) in col_to_day_period.items():
                # Use merged_text because 班会/课后服务 often merge vertically across classes!
                raw_tok = c_sheet.merged_text(r, c)
                if not raw_tok:
                    continue
                resolved = _resolve_junior_subject_token(raw_tok, subj_map, hr_list, elective_pool)
                cell_teachers: list[str] = []
                for subj, wtype, note, t_recs in resolved:
                    for t_rec in t_recs:
                        cell_teachers.append(t_rec["teacher"])
                        combined_note = "·".join(
                            x for x in [note, t_rec.get("note", "")] if x and x != note
                        )
                        slots.append(
                            {
                                "teacher": t_rec["teacher"],
                                "campus": campus,
                                "grade": group_label,
                                "class_num": cls_num,
                                "class_label": cls_label,
                                "track": "",
                                "day": day_num,
                                "period": period,
                                "subject": subj,
                                "raw_token": re.sub(r"\s+", "", raw_tok),
                                "week_type": wtype,
                                "note": combined_note,
                                "is_pool": t_rec.get("is_pool", False),
                                "source_file": filename,
                            }
                        )
                cg["cells"].append(
                    {
                        "day": day_num,
                        "period": period,
                        "raw_token": re.sub(r"\s+", "", raw_tok),
                        "teachers": list(dict.fromkeys(cell_teachers))[:4],
                    }
                )
            class_grids.append(cg)

    return {
        "slots": slots,
        "assignments": assignments,
        "homerooms": homerooms,
        "leaders": leaders,
        "class_grids": class_grids,
        "grades": grades,
    }
