"""Parser for XM6Z bell schedule workbooks (东渡/同安/初中部 作息表)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .workbook import SheetGrid, infer_campus_from_text, load_workbook_sheets

_PERIOD_NAME_TO_NUM = {
    "第一节": 1,
    "第二节": 2,
    "第三节": 3,
    "第四节": 4,
    "第五节": 5,
    "第六节": 6,
    "第七节": 7,
    "第八节": 8,
}

_TIME_RANGE_RE = re.compile(r"(\d{1,2})\s*[:：]\s*(\d{2})\s*[-—–－~～]+\s*(\d{1,2})\s*[:：]\s*(\d{2})")


def _normalize_range(raw: str, section: str) -> dict[str, str] | None:
    m = _TIME_RANGE_RE.search(raw)
    if not m:
        return None
    sh, sm, eh, em = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))
    if "下午" in section:
        if 1 <= sh <= 7:
            sh += 12
        if 1 <= eh <= 7:
            eh += 12
    elif "晚" in section:
        if 1 <= sh <= 11:
            sh += 12
        if 1 <= eh <= 11:
            eh += 12
    start = f"{sh:02d}:{sm:02d}"
    end = f"{eh:02d}:{em:02d}"
    return {"start": start, "end": end, "label": f"{start}–{end}"}


def parse_bell_schedule_file(path: str | Path, filename: str | None = None) -> dict[str, Any]:
    """Parse one 作息表 Excel file into structured period times by campus/grade/day."""
    p = Path(path)
    fname = filename or p.name
    sheets = load_workbook_sheets(p)
    file_campus = infer_campus_from_text(fname)

    # Result structure:
    # schedules[campus][grade_group][day_str][period_str] = {start, end, label}
    schedules: dict[str, dict[str, dict[str, dict[str, dict[str, str]]]]] = {}
    raw_tables: list[dict[str, Any]] = []

    for sheet in sheets:
        if sheet.nrows < 5 or sheet.ncols < 3:
            continue
        title = sheet.text(0, 0) or sheet.name
        campus = infer_campus_from_text(title + " " + sheet.name + " " + fname)
        if campus == "未知校区":
            campus = file_campus

        if campus == "初中部" or "初中" in title:
            parsed = _parse_junior_bell_sheet(sheet)
            if parsed:
                schedules.setdefault("初中部", {}).update(parsed)
                raw_tables.append({"campus": "初中部", "title": title, "sheet": sheet.name})
        else:
            grade_group = "高三" if "高三" in (title + sheet.name) else "高一高二"
            parsed = _parse_high_bell_sheet(sheet, grade_group)
            if parsed:
                schedules.setdefault(campus, {})[grade_group] = parsed
                raw_tables.append(
                    {"campus": campus, "grade_group": grade_group, "title": title, "sheet": sheet.name}
                )

    return {"filename": fname, "schedules": schedules, "tables": raw_tables}


def _parse_junior_bell_sheet(sheet: SheetGrid) -> dict[str, dict[str, dict[str, dict[str, str]]]]:
    # Junior high has 2 slight variants: 初一初二 vs 初三 (2nd period differs)
    res: dict[str, dict[str, dict[str, dict[str, str]]]] = {
        "初一初二": {str(d): {} for d in range(1, 6)},
        "初三": {str(d): {} for d in range(1, 6)},
    }
    section = "上午"
    for r in range(3, sheet.nrows):
        c0 = re.sub(r"\s+", "", sheet.text(r, 0))
        c1 = re.sub(r"\s+", "", sheet.text(r, 1))
        c2 = sheet.text(r, 2)
        if "下" in c0 or ("第一节" in c1 and c2.startswith("2:")):
            section = "下午"
        elif "晚" in c0:
            section = "晚自习"
        elif "上" in c0:
            section = "上午"

        tr = _normalize_range(c2, section)
        if not tr:
            continue

        # Identify period number
        pnum = None
        for k, v in _PERIOD_NAME_TO_NUM.items():
            if k in c1:
                pnum = v
                break
        if pnum is None:
            if "活动时间" in c1 and section == "下午":
                pnum = 4  # afternoon slot 4 -> overall period 8
            else:
                continue

        overall_period = pnum if section == "上午" else (4 + pnum)
        targets = []
        if "初三" in c1:
            targets = ["初三"]
        elif "初一" in c1 or "初二" in c1:
            targets = ["初一初二"]
        else:
            targets = ["初一初二", "初三"]

        for grp in targets:
            for d in range(1, 6):
                res[grp][str(d)][str(overall_period)] = tr

    return res


def _parse_high_bell_sheet(
    sheet: SheetGrid, grade_group: str
) -> dict[str, dict[str, dict[str, str]]]:
    # Find day header row (contains 周一)
    day_row = None
    for r in range(min(8, sheet.nrows)):
        row_txt = " ".join(sheet.text(r, c) for c in range(sheet.ncols))
        if "周一" in row_txt:
            day_row = r
            break
    if day_row is None:
        return {}

    # Map column index -> list of day numbers (1..6)
    col_days: dict[int, list[int]] = {}
    sat_label_col: int | None = None
    sat_time_col: int | None = None
    for c in range(2, sheet.ncols):
        hdr = re.sub(r"\s+", "", sheet.text(day_row, c))
        if not hdr:
            continue
        if "周二到周五" in hdr or "周二至周五" in hdr:
            col_days[c] = [2, 3, 4, 5]
        elif "周一" in hdr:
            col_days[c] = [1]
        elif "周二" in hdr:
            col_days[c] = [2]
        elif "周三" in hdr:
            col_days[c] = [3]
        elif "周四" in hdr:
            col_days[c] = [4]
        elif "周五" in hdr:
            col_days[c] = [5]
        elif "周六" in hdr:
            # In 东渡高三作息表, 周六 spans 2 columns (label col + time col); in 同安高三作息, it's 1 time col
            if c + 1 < sheet.ncols and not sheet.text(day_row, c + 1):
                # Check if col c contains text like '第一节' below
                sample = " ".join(sheet.text(rr, c) for rr in range(day_row + 1, min(day_row + 6, sheet.nrows)))
                if "第一节" in sample:
                    sat_label_col = c
                    sat_time_col = c + 1
                else:
                    col_days[c] = [6]
            else:
                col_days[c] = [6]

    has_only_mon_and_rest = set(col_days.keys()) == {2, 3}
    res: dict[str, dict[str, dict[str, str]]] = {str(d): {} for d in range(1, 7)}
    am_max = 5 if grade_group == "高三" else 4
    section = "上午"

    for r in range(day_row + 1, sheet.nrows):
        c0 = re.sub(r"\s+", "", sheet.merged_text(r, 0))
        if "晚" in c0:
            section = "晚自习"
        elif "下" in c0:
            section = "下午"
        elif "上" in c0:
            section = "上午"

        if section == "晚自习":
            continue

        c1 = re.sub(r"\s+", "", sheet.text(r, 1))
        pnum = None
        for k, v in _PERIOD_NAME_TO_NUM.items():
            if k in c1:
                pnum = v
                break
        if pnum is not None:
            overall_p = pnum if section == "上午" else (am_max + pnum)
            # Determine times per day column (fallback to merged or col 2 when merged across days)
            mon_raw = sheet.merged_text(r, 2)
            for c, days in col_days.items():
                raw = sheet.merged_text(r, c)
                if not raw and has_only_mon_and_rest:
                    raw = mon_raw
                if not raw and c > 2:
                    # Sometimes cells across Mon-Fri are left blank without formal merge -> inherit Monday
                    # EXCEPT when explicitly '-' (like 高三 Thursday period 5)
                    raw_self = sheet.text(r, c)
                    if raw_self == "-":
                        raw = ""
                    else:
                        raw = mon_raw
                tr = _normalize_range(raw, section)
                if tr:
                    for d in days:
                        res[str(d)][str(overall_p)] = tr

        # Handle separate Saturday sub-table in 东渡高三作息表
        if sat_label_col is not None and sat_time_col is not None:
            slbl = re.sub(r"\s+", "", sheet.text(r, sat_label_col))
            stime = sheet.text(r, sat_time_col)
            # Determine AM vs PM for Saturday based on row index or hour
            sat_p = None
            for k, v in _PERIOD_NAME_TO_NUM.items():
                if k in slbl:
                    sat_p = v
                    break
            if sat_p is not None and stime:
                tr = _normalize_range(stime, "上午")
                if tr:
                    sh = int(tr["start"].split(":")[0])
                    overall_sat_p = sat_p if sh < 13 else (4 + sat_p)
                    res["6"][str(overall_sat_p)] = tr

    # Drop empty day 6 if unused
    if not res["6"]:
        del res["6"]

    return res


def merge_bell_schedules(parsed_files: list[dict[str, Any]]) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for pf in parsed_files:
        for campus, grades in pf.get("schedules", {}).items():
            merged.setdefault(campus, {}).update(grades)
    return merged


def lookup_period_time(
    bell_schedules: dict[str, Any], campus: str, grade: str, day: int, period: int
) -> dict[str, str] | None:
    campus_map = bell_schedules.get(campus)
    if not campus_map:
        return None
    if campus == "初中部":
        grp = "初三" if "初三" in grade else "初一初二"
    else:
        grp = "高三" if "高三" in grade else "高一高二"
    day_map = campus_map.get(grp, {}).get(str(day))
    if not day_map:
        day_map = campus_map.get(grp, {}).get("2")
    if not day_map:
        return None
    return day_map.get(str(period))
