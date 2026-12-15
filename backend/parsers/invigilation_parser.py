"""Universal invigilation parser for XM6Z 高中部 (单块/双块选科) and 初中部 监考表."""

from __future__ import annotations

import datetime
import re
from pathlib import Path
from typing import Any

from .workbook import (
    SheetGrid,
    infer_campus_from_text,
    load_workbook_sheets,
    parse_teacher_entries,
)

_WEEKDAY_CN = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
_DATE_MD_RE = re.compile(r"(\d{1,2})\s*月\s*(\d{1,2})\s*日")
_TIME_PAIR_RE = re.compile(r"(\d{1,2})\s*[:：]\s*(\d{2})\s*[-—–－~～]+\s*(\d{1,2})\s*[:：]\s*(\d{2})")
_SINGLE_TIME_RE = re.compile(r"(\d{1,2})\s*[:：]\s*(\d{2})")


def _infer_academic_years(text: str) -> tuple[int, int]:
    """Infer (fall_year, spring_year) from title/filename like '26-27上学期' or '2026-2027'."""
    m = re.search(r"(20\d{2})\s*[-—–]+\s*(20\d{2})", text)
    if m:
        return int(m.group(1)), int(m.group(2))
    m2 = re.search(r"(\d{2})\s*[-—–]+\s*(\d{2})", text)
    if m2:
        y1 = 2000 + int(m2.group(1))
        y2 = 2000 + int(m2.group(2))
        if 2020 <= y1 <= 2040 and y2 == y1 + 1:
            return y1, y2
    now = datetime.date.today()
    return (now.year, now.year + 1) if now.month >= 8 else (now.year - 1, now.year)


def _normalize_date(raw: str, fall_year: int, spring_year: int) -> dict[str, Any] | None:
    m = _DATE_MD_RE.search(raw)
    if not m:
        return None
    month, day = int(m.group(1)), int(m.group(2))
    year = fall_year if month >= 8 else spring_year
    try:
        dt = datetime.date(year, month, day)
        wd = dt.weekday() + 1  # 1=Mon .. 7=Sun
        wd_label = _WEEKDAY_CN[wd - 1]
        iso = dt.isoformat()
    except ValueError:
        wd = 0
        wd_label = ""
        iso = f"{year}-{month:02d}-{day:02d}"
    return {
        "iso": iso,
        "display": f"{month}月{day}日",
        "weekday": wd,
        "weekday_label": wd_label,
    }


def _parse_time_range(raw: str, track: str = "", pm_hint: bool = False) -> dict[str, str]:
    """Extract normalized 24h start/end time from header text (handling 化政 variants)."""
    lines = [ln.strip() for ln in re.split(r"[\r\n]+", raw) if ln.strip()]
    chosen = raw
    if len(lines) > 1:
        is_huazheng = ("化政" in track) or ("化学政治" in track)
        hz_lines = [ln for ln in lines if "化政" in ln]
        normal_lines = [ln for ln in lines if "化政" not in ln]
        if is_huazheng and hz_lines:
            chosen = hz_lines[0]
        elif normal_lines:
            chosen = normal_lines[0]

    m = _TIME_PAIR_RE.search(chosen)
    if not m:
        return {"start": "", "end": "", "label": re.sub(r"\s+", " ", raw).strip()}

    sh, sm, eh, em = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))
    if pm_hint:
        if 1 <= sh <= 7:
            sh += 12
        if 1 <= eh <= 7:
            eh += 12
    start = f"{sh:02d}:{sm:02d}"
    end = f"{eh:02d}:{em:02d}"
    return {"start": start, "end": end, "label": f"{start}–{end}"}


def _infer_grade_from_exam(title: str, sheet_name: str) -> str:
    combined = title + " " + sheet_name
    for g in ["高一", "高二", "高三", "初一", "初二", "初三"]:
        if g in combined:
            return g
    return ""


def parse_invigilation_file(path: str | Path, filename: str | None = None) -> dict[str, Any]:
    """Auto-detect 高中部 or 初中部 layout and parse all invigilation records."""
    p = Path(path)
    fname = filename or p.name
    sheets = load_workbook_sheets(p)
    file_campus = infer_campus_from_text(fname)

    records: list[dict[str, Any]] = []
    exams_meta: list[dict[str, Any]] = []

    for sheet in sheets:
        if sheet.nrows < 5 or sheet.ncols < 4:
            continue
        title = sheet.text(0, 0) or sheet.merged_text(0, 0) or fname
        campus = infer_campus_from_text(title + " " + sheet.name + " " + fname)
        if campus == "未知校区":
            campus = file_campus
        grade = _infer_grade_from_exam(title, sheet.name)
        fall_y, spring_y = _infer_academic_years(title + " " + fname)

        # Detect 初中部 layout vs 高中部 layout
        is_junior_layout = _detect_junior_invigilation_layout(sheet)
        if is_junior_layout:
            sheet_recs, notes = _parse_junior_invigilation_sheet(
                sheet, title, campus, grade, fall_y, spring_y, fname
            )
        else:
            sheet_recs, notes = _parse_high_invigilation_sheet(
                sheet, title, campus, grade, fall_y, spring_y, fname
            )

        if sheet_recs:
            records.extend(sheet_recs)
            dates = sorted({r["date"] for r in sheet_recs if r.get("date")})
            exams_meta.append(
                {
                    "title": title,
                    "sheet": sheet.name,
                    "campus": campus,
                    "grade": grade,
                    "dates": dates,
                    "record_count": len(sheet_recs),
                    "notes": notes,
                    "source_file": fname,
                }
            )

    return {
        "filename": fname,
        "campus": file_campus,
        "exams": exams_meta,
        "records": records,
    }


def _detect_junior_invigilation_layout(sheet: SheetGrid) -> bool:
    has_time = False
    has_subj = False
    for r in range(min(10, sheet.nrows)):
        c0 = re.sub(r"\s+", "", sheet.text(r, 0))
        if c0 == "时间":
            has_time = True
        if c0 == "科目":
            has_subj = True
    return has_time and has_subj


def _parse_junior_invigilation_sheet(
    sheet: SheetGrid,
    title: str,
    campus: str,
    grade: str,
    fall_y: int,
    spring_y: int,
    filename: str,
) -> tuple[list[dict[str, Any]], list[str]]:
    # Find key header rows
    date_row = None
    ampm_row = None
    subj_row = None
    for r in range(min(12, sheet.nrows)):
        c0 = re.sub(r"\s+", "", sheet.text(r, 0))
        if c0 == "时间":
            date_row = r
        elif c0 == "科目":
            subj_row = r
        else:
            row_txt = "".join(re.sub(r"\s+", "", sheet.text(r, c)) for c in range(2, sheet.ncols))
            if ("上午" in row_txt or "下午" in row_txt) and ampm_row is None:
                ampm_row = r

    if date_row is None or subj_row is None:
        return [], []

    # Build column metadata for cols >= 2
    col_meta: dict[int, dict[str, Any]] = {}
    last_date: dict[str, Any] | None = None
    last_ampm = "上午"

    for c in range(2, sheet.ncols):
        subj = re.sub(r"\s+", "", sheet.text(subj_row, c))
        if not subj:
            continue
        d_raw = sheet.merged_text(date_row, c) or sheet.text(date_row, c)
        d_info = _normalize_date(d_raw, fall_y, spring_y) if d_raw else None
        if d_info:
            last_date = d_info
        else:
            d_info = last_date

        if ampm_row is not None:
            ap = re.sub(r"\s+", "", sheet.merged_text(ampm_row, c))
            if "下午" in ap:
                last_ampm = "下午"
            elif "上午" in ap:
                last_ampm = "上午"
        pm_hint = last_ampm == "下午"

        # Combine time rows between ampm_row+1 and subj_row-1
        t_start_row = (ampm_row + 1) if ampm_row is not None else (date_row + 1)
        time_bits = [sheet.text(rr, c) for rr in range(t_start_row, subj_row)]
        joined_time = " ".join(b for b in time_bits if b)
        times = _SINGLE_TIME_RE.findall(joined_time)
        if len(times) >= 2:
            sh, sm = int(times[0][0]), int(times[0][1])
            eh, em = int(times[1][0]), int(times[1][1])
            if pm_hint:
                if 1 <= sh <= 7:
                    sh += 12
                if 1 <= eh <= 7:
                    eh += 12
            t_info = {
                "start": f"{sh:02d}:{sm:02d}",
                "end": f"{eh:02d}:{em:02d}",
                "label": f"{sh:02d}:{sm:02d}–{eh:02d}:{em:02d}",
            }
        else:
            t_info = _parse_time_range(joined_time, pm_hint=pm_hint)

        col_meta[c] = {
            "date_info": d_info or {"iso": "", "display": "", "weekday": 0, "weekday_label": ""},
            "subject": subj,
            "time_info": t_info,
        }

    # Collect bottom notes (考场要求)
    notes: list[str] = []
    notes_start = sheet.nrows
    for r in range(subj_row + 1, sheet.nrows):
        txt = sheet.text(r, 0)
        if "考场要求" in txt or "重要提示" in txt or "领卷" in txt or "主考室" in txt:
            if notes_start == sheet.nrows:
                notes_start = r
            if txt:
                notes.append(re.sub(r"\s+", " ", txt).strip())

    # Summarize concise reminder from junior high notes
    brief_notes: list[str] = []
    for n in notes:
        if any(k in n for k in ("监考老师职责", "机动监考", "重要提示", "主考室")):
            brief_notes.append(n)
    note_summary = "；".join(brief_notes[:2]) if brief_notes else "；".join(notes[:2])

    records: list[dict[str, Any]] = []
    for r in range(subj_row + 1, notes_start):
        c0 = re.sub(r"\s+", "", sheet.text(r, 0))
        c1 = re.sub(r"\s+", "", sheet.text(r, 1))

        # Check role rows (主考, 机动监考①, 机动监考②)
        role_label = None
        for rk in ("主考", "副主考", "巡考", "机动监考①", "机动监考②", "机动监考", "备课组长"):
            if rk in c0:
                role_label = rk
                break

        if role_label:
            for c, meta in col_meta.items():
                if not sheet.is_merge_origin(r, c):
                    continue
                entries = parse_teacher_entries(sheet.val(r, c))
                for name, _ in entries:
                    records.append(
                        {
                            "teacher": name,
                            "exam_title": title,
                            "campus": campus,
                            "grade": grade,
                            "date": meta["date_info"]["iso"],
                            "date_display": meta["date_info"]["display"],
                            "weekday": meta["date_info"]["weekday"],
                            "weekday_label": meta["date_info"]["weekday_label"],
                            "start_time": meta["time_info"]["start"],
                            "end_time": meta["time_info"]["end"],
                            "time_label": meta["time_info"]["label"],
                            "subject": meta["subject"],
                            "role": role_label,
                            "room_no": "",
                            "location": role_label,
                            "track": "",
                            "note": note_summary,
                            "source_file": filename,
                        }
                    )
            continue

        # Exam room row (c0 is room number, c1 is location like 初一1)
        if c0.isdigit() or c1:
            room_no = c0 if c0.isdigit() else ""
            location = c1 or (f"第{room_no}考场" if room_no else "")
            for c, meta in col_meta.items():
                entries = parse_teacher_entries(sheet.val(r, c))
                for name, _ in entries:
                    records.append(
                        {
                            "teacher": name,
                            "exam_title": title,
                            "campus": campus,
                            "grade": grade,
                            "date": meta["date_info"]["iso"],
                            "date_display": meta["date_info"]["display"],
                            "weekday": meta["date_info"]["weekday"],
                            "weekday_label": meta["date_info"]["weekday_label"],
                            "start_time": meta["time_info"]["start"],
                            "end_time": meta["time_info"]["end"],
                            "time_label": meta["time_info"]["label"],
                            "subject": meta["subject"],
                            "role": "监考",
                            "room_no": room_no,
                            "location": location,
                            "track": "",
                            "note": note_summary,
                            "source_file": filename,
                        }
                    )

    return records, notes


def _parse_high_invigilation_sheet(
    sheet: SheetGrid,
    title: str,
    campus: str,
    grade: str,
    fall_y: int,
    spring_y: int,
    filename: str,
) -> tuple[list[dict[str, Any]], list[str]]:
    # Locate the sub-header row containing '考场' (usually row index 3 -> R04)
    hdr_row = None
    block_starts: list[int] = []
    for r in range(min(8, sheet.nrows)):
        starts = [c for c in range(sheet.ncols) if re.sub(r"\s+", "", sheet.text(r, c)) == "考场"]
        if starts:
            hdr_row = r
            block_starts = starts
            break

    if hdr_row is None:
        return [], []

    subj_row = hdr_row - 1
    date_row = hdr_row - 2

    # Build block descriptors
    blocks: list[dict[str, Any]] = []
    for idx, sc in enumerate(block_starts):
        ec = block_starts[idx + 1] if idx + 1 < len(block_starts) else sheet.ncols
        meta_cols: dict[str, int] = {}
        exam_cols: list[dict[str, Any]] = []
        last_date: dict[str, Any] | None = None

        for c in range(sc, ec):
            h_txt = re.sub(r"\s+", "", sheet.text(hdr_row, c))
            if h_txt in {"考场", "地点", "科类", "人数"}:
                meta_cols[h_txt] = c
                continue
            subj = re.sub(r"\s+", "", sheet.text(subj_row, c))
            time_raw = sheet.text(hdr_row, c)
            if not subj and not time_raw:
                continue
            d_raw = sheet.merged_text(date_row, c) or sheet.text(date_row, c)
            d_info = _normalize_date(d_raw, fall_y, spring_y) if d_raw else None
            if d_info:
                last_date = d_info
            else:
                # Fallback: inherit date from previous block if 选科 block omits date (like 同安高二12月月考)
                if last_date is None and blocks and blocks[-1]["exam_cols"]:
                    last_date = blocks[-1]["exam_cols"][-1]["date_info"]
                d_info = last_date

            exam_cols.append(
                {
                    "col": c,
                    "subject": subj or "选科",
                    "time_raw": time_raw,
                    "date_info": d_info or {"iso": "", "display": "", "weekday": 0, "weekday_label": ""},
                }
            )

        blocks.append(
            {
                "start_col": sc,
                "end_col": ec,
                "meta_cols": meta_cols,
                "exam_cols": exam_cols,
                "exam_col_map": {e["col"]: e for e in exam_cols},
            }
        )

    # First scan footer notes (备注)
    notes: list[str] = []
    note_start_row = sheet.nrows
    for r in range(hdr_row + 1, sheet.nrows):
        c0 = re.sub(r"\s+", "", sheet.text(r, 0))
        if "备注" in c0:
            note_start_row = r
            for rr in range(r, sheet.nrows):
                line_parts = [
                    sheet.text(rr, cc)
                    for cc in range(sheet.ncols)
                    if sheet.text(rr, cc) and "备注" not in re.sub(r"\s+", "", sheet.text(rr, cc))
                ]
                line = " ".join(line_parts).strip()
                if line:
                    notes.append(line)
            break
    note_summary = " · ".join(notes[:2])

    # Parse rows inside each block independently
    records: list[dict[str, Any]] = []
    role_keywords = ["机动监考", "备课组长", "副主考", "主考", "巡考"]

    for blk in blocks:
        sc = blk["start_col"]
        meta_cols = blk["meta_cols"]
        exam_cols = blk["exam_cols"]
        exam_col_map = blk["exam_col_map"]
        active_role: str | None = None

        for r in range(hdr_row + 1, note_start_row):
            first_txt = re.sub(r"\s+", "", sheet.text(r, sc))
            loc_txt = sheet.text(r, meta_cols["地点"]) if "地点" in meta_cols else ""
            track_txt = sheet.text(r, meta_cols["科类"]) if "科类" in meta_cols else ""

            # Check if this row starts a role row (备课组长 / 机动监考 / 主考 / 副主考 / 巡考)
            matched_role = None
            for rk in role_keywords:
                if rk in first_txt:
                    matched_role = rk
                    break

            if matched_role:
                active_role = matched_role
                _parse_high_role_row(
                    sheet, r, blk, active_role, title, campus, grade, note_summary, filename, records
                )
                continue

            # Continuation row of 备课组长 (first_txt is empty and no room/location)
            if active_role == "备课组长" and not first_txt and not loc_txt:
                _parse_high_role_row(
                    sheet, r, blk, active_role, title, campus, grade, note_summary, filename, records
                )
                continue

            # Reset active_role once we aren't in a role row
            if first_txt or loc_txt:
                active_role = None

            # Regular exam room row: needs a room number or classroom location
            room_no = first_txt if first_txt.isdigit() else ""
            if not room_no and not loc_txt:
                continue

            for ec_meta in exam_cols:
                c = ec_meta["col"]
                # Avoid duplicating teachers if cell is non-origin of a horizontal merge
                r1, r2, c1, c2 = sheet.merge_span(r, c)
                if c != c1 or r != r1:
                    continue

                entries = parse_teacher_entries(sheet.val(r, c))
                if not entries:
                    continue

                # If merged horizontally across multiple exam columns (e.g., 选科一 + 选科二!), combine them!
                spanned_cols = [exam_col_map[cc] for cc in range(c1, c2 + 1) if cc in exam_col_map]
                if len(spanned_cols) > 1:
                    subjs = "+".join(x["subject"] for x in spanned_cols)
                    t_first = _parse_time_range(spanned_cols[0]["time_raw"], track_txt)
                    t_last = _parse_time_range(spanned_cols[-1]["time_raw"], track_txt)
                    start_t = t_first["start"]
                    end_t = t_last["end"] or t_first["end"]
                    time_label = (
                        f"{t_first['label']} & {t_last['label']}"
                        if t_first["label"] and t_last["label"] and t_first["label"] != t_last["label"]
                        else f"{start_t}–{end_t}"
                    )
                    subj_display = f"{subjs}（{track_txt}）" if track_txt else subjs
                else:
                    t_info = _parse_time_range(ec_meta["time_raw"], track_txt)
                    start_t = t_info["start"]
                    end_t = t_info["end"]
                    time_label = t_info["label"]
                    subj_display = (
                        f"{ec_meta['subject']}（{track_txt}）"
                        if ec_meta["subject"].startswith("选科") and track_txt
                        else ec_meta["subject"]
                    )

                d_info = ec_meta["date_info"]
                for name, _ in entries:
                    records.append(
                        {
                            "teacher": name,
                            "exam_title": title,
                            "campus": campus,
                            "grade": grade,
                            "date": d_info["iso"],
                            "date_display": d_info["display"],
                            "weekday": d_info["weekday"],
                            "weekday_label": d_info["weekday_label"],
                            "start_time": start_t,
                            "end_time": end_t,
                            "time_label": time_label,
                            "subject": subj_display,
                            "role": "监考",
                            "room_no": room_no,
                            "location": loc_txt or (f"第{room_no}考场" if room_no else ""),
                            "track": track_txt,
                            "note": note_summary,
                            "source_file": filename,
                        }
                    )

    return records, notes


def _parse_high_role_row(
    sheet: SheetGrid,
    r: int,
    blk: dict[str, Any],
    role: str,
    title: str,
    campus: str,
    grade: str,
    note_summary: str,
    filename: str,
    records: list[dict[str, Any]],
) -> None:
    exam_cols = blk["exam_cols"]
    exam_col_map = blk["exam_col_map"]
    visited_origins: set[tuple[int, int]] = set()

    for ec_meta in exam_cols:
        c = ec_meta["col"]
        r1, r2, c1, c2 = sheet.merge_span(r, c)
        origin = (r1, c1)
        if origin in visited_origins:
            continue
        if r != r1:
            continue
        visited_origins.add(origin)

        entries = parse_teacher_entries(sheet.val(r1, c1))
        if not entries:
            continue

        spanned = [exam_col_map[cc] for cc in range(c1, c2 + 1) if cc in exam_col_map]
        if not spanned:
            spanned = [ec_meta]

        # Group spanned columns by date so multi-day merged cells (e.g. 全场机动监考) stay clear
        by_date: dict[str, list[dict[str, Any]]] = {}
        for sp in spanned:
            dk = sp["date_info"]["iso"] or "unknown"
            by_date.setdefault(dk, []).append(sp)

        for _, day_cols in by_date.items():
            d_info = day_cols[0]["date_info"]
            t_first = _parse_time_range(day_cols[0]["time_raw"])
            t_last = _parse_time_range(day_cols[-1]["time_raw"])
            start_t = t_first["start"]
            end_t = t_last["end"] or t_first["end"]
            time_label = (
                t_first["label"]
                if len(day_cols) == 1
                else f"{start_t}–{end_t}" if (start_t and end_t) else t_first["label"]
            )
            subjs = " / ".join(dict.fromkeys(x["subject"] for x in day_cols))

            for name, _ in entries:
                records.append(
                    {
                        "teacher": name,
                        "exam_title": title,
                        "campus": campus,
                        "grade": grade,
                        "date": d_info["iso"],
                        "date_display": d_info["display"],
                        "weekday": d_info["weekday"],
                        "weekday_label": d_info["weekday_label"],
                        "start_time": start_t,
                        "end_time": end_t,
                        "time_label": time_label,
                        "subject": subjs,
                        "role": role,
                        "room_no": "",
                        "location": role,
                        "track": "",
                        "note": note_summary,
                        "source_file": filename,
                    }
                )
