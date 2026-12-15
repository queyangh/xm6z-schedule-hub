"""In-memory indexed store for timetables, bell schedules, and invigilation records."""

from __future__ import annotations

import datetime
import re
from pathlib import Path
from typing import Any

from backend.parsers.bell_schedule_parser import (
    lookup_period_time,
    merge_bell_schedules,
    parse_bell_schedule_file,
)
from backend.parsers.invigilation_parser import parse_invigilation_file
from backend.parsers.timetable_parser import parse_timetable_file
from backend.parsers.workbook import load_workbook_sheets

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DATA_DIR = BASE_DIR / "data"
TIMETABLES_DIR = DATA_DIR / "timetables"
BELLS_DIR = DATA_DIR / "bell_schedules"
INVIGILATIONS_DIR = DATA_DIR / "invigilations"

EXCEL_SUFFIXES = {".xls", ".xlsx"}


def _time_to_minutes(t: str) -> int | None:
    if not t or ":" not in t:
        return None
    parts = t.split(":")
    try:
        return int(parts[0]) * 60 + int(parts[1])
    except ValueError:
        return None


def _ranges_overlap(s1: str, e1: str, s2: str, e2: str, lead_minutes: int = 0) -> bool:
    m1s, m1e = _time_to_minutes(s1), _time_to_minutes(e1)
    m2s, m2e = _time_to_minutes(s2), _time_to_minutes(e2)
    if None in (m1s, m1e, m2s, m2e):
        return False
    # Expand invigilation start earlier by lead_minutes (e.g. 15 min for paper pickup)
    return (m1s - lead_minutes) < m2e and m2s < m1e


def _dedupe_preserve(items: list[str]) -> list[str]:
    return list(dict.fromkeys(x for x in items if x))


def _natural_class_key(item: dict[str, Any]) -> tuple[int, int, int]:
    campus_order = {"东渡校区": 0, "同安校区": 1, "初中部": 2}.get(item.get("campus", ""), 9)
    grade_order = {
        "高一": 1,
        "高二": 2,
        "高三": 3,
        "初一": 4,
        "初二": 5,
        "初二博雅书院": 6,
        "初三": 7,
    }.get(item.get("grade", ""), 99)
    return (campus_order, grade_order, int(item.get("class_num", 0)))


def auto_classify_excel(raw_bytes: bytes, filename: str) -> str:
    """Classify an uploaded/synced Excel file into timetable | bell_schedule | invigilation."""
    fname = filename or ""
    if "监考" in fname:
        return "invigilation"
    if "作息" in fname and "课程" not in fname and "课表" not in fname:
        return "bell_schedule"
    if "课程表" in fname or "课表" in fname:
        return "timetable"

    # Fallback: inspect first sheet title & headers
    try:
        sheets = load_workbook_sheets(raw_bytes)
        joined_names = " ".join(s.name for s in sheets)
        first_rows = " ".join(
            s.text(r, c)
            for s in sheets[:2]
            for r in range(min(5, s.nrows))
            for c in range(min(10, s.ncols))
        )
        probe = joined_names + " " + first_rows
        if "监考" in probe or "考场" in probe:
            return "invigilation"
        if "作息" in probe or "大课间" in probe or "眼保健操" in probe:
            return "bell_schedule"
    except Exception:
        pass
    return "timetable"


class ScheduleStore:
    def __init__(self) -> None:
        self.bell_schedules: dict[str, Any] = {}
        self.teachers: dict[str, dict[str, Any]] = {}
        self.classes: dict[str, dict[str, Any]] = {}
        self.exams: list[dict[str, Any]] = []
        self.invigilation_records: list[dict[str, Any]] = []
        self.sources: dict[str, list[dict[str, Any]]] = {
            "timetables": [],
            "bell_schedules": [],
            "invigilations": [],
        }
        self.last_reloaded_at: str = ""
        self.reload()

    def reload(self) -> None:
        for d in (TIMETABLES_DIR, BELLS_DIR, INVIGILATIONS_DIR):
            d.mkdir(parents=True, exist_ok=True)

        # 1. Parse bell schedules
        parsed_bells = []
        bell_sources = []
        for p in sorted(BELLS_DIR.iterdir()):
            if not p.is_file() or p.name.startswith("."):
                continue
            try:
                res = parse_bell_schedule_file(p)
                parsed_bells.append(res)
                bell_sources.append(
                    {
                        "filename": p.name,
                        "size": p.stat().st_size,
                        "tables": res["tables"],
                    }
                )
            except Exception as e:
                bell_sources.append({"filename": p.name, "size": p.stat().st_size, "error": str(e)})
        self.bell_schedules = merge_bell_schedules(parsed_bells)

        # 2. Parse timetables
        all_slots: list[dict[str, Any]] = []
        all_assignments: list[dict[str, Any]] = []
        all_homerooms: list[dict[str, Any]] = []
        all_leaders: list[dict[str, Any]] = []
        all_class_grids: list[dict[str, Any]] = []
        tt_sources = []

        for p in sorted(TIMETABLES_DIR.iterdir()):
            if not p.is_file() or p.name.startswith("."):
                continue
            try:
                res = parse_timetable_file(p)
                all_slots.extend(res["slots"])
                all_assignments.extend(res["assignments"])
                all_homerooms.extend(res["homerooms"])
                all_leaders.extend(res["leaders"])
                all_class_grids.extend(res["class_grids"])
                tt_sources.append(
                    {
                        "filename": p.name,
                        "size": p.stat().st_size,
                        "campus": res["campus"],
                        "grades": res["grades"],
                        "slot_count": len(res["slots"]),
                        "teacher_count": len({s["teacher"] for s in res["slots"]}),
                        "class_count": len(res["class_grids"]),
                    }
                )
            except Exception as e:
                tt_sources.append({"filename": p.name, "size": p.stat().st_size, "error": str(e)})

        # 3. Parse invigilations
        all_inv: list[dict[str, Any]] = []
        all_exams: list[dict[str, Any]] = []
        inv_sources = []
        for p in sorted(INVIGILATIONS_DIR.iterdir()):
            if not p.is_file() or p.name.startswith("."):
                continue
            try:
                res = parse_invigilation_file(p)
                all_inv.extend(res["records"])
                all_exams.extend(res["exams"])
                inv_sources.append(
                    {
                        "filename": p.name,
                        "size": p.stat().st_size,
                        "campus": res["campus"],
                        "exams": res["exams"],
                        "record_count": len(res["records"]),
                    }
                )
            except Exception as e:
                inv_sources.append({"filename": p.name, "size": p.stat().st_size, "error": str(e)})

        # Sort exams newest first by latest exam date
        all_exams.sort(key=lambda x: (max(x["dates"]) if x["dates"] else "", x["title"]), reverse=True)
        self.exams = all_exams
        self.invigilation_records = all_inv
        self.sources = {
            "timetables": tt_sources,
            "bell_schedules": bell_sources,
            "invigilations": inv_sources,
        }

        # 4. Build class grids index
        self.classes = {}
        for cg in sorted(all_class_grids, key=_natural_class_key):
            key = f"{cg['campus']}::{cg['class_label']}"
            # Attach bell times to class cells
            enriched_cells = []
            for cell in cg["cells"]:
                bt = lookup_period_time(
                    self.bell_schedules, cg["campus"], cg["grade"], cell["day"], cell["period"]
                )
                enriched_cells.append({**cell, "time": bt})
            self.classes[key] = {**cg, "id": key, "cells": enriched_cells}

        # 5. Build teacher index
        teacher_names: set[str] = set()
        for s in all_slots:
            teacher_names.add(s["teacher"])
        for a in all_assignments:
            teacher_names.add(a["teacher"])
        for h in all_homerooms:
            teacher_names.add(h["teacher"])
        for l in all_leaders:
            teacher_names.add(l["teacher"])
        for r in all_inv:
            teacher_names.add(r["teacher"])

        # Group records by teacher
        slots_by_t: dict[str, list[dict[str, Any]]] = {}
        for s in all_slots:
            bt = lookup_period_time(self.bell_schedules, s["campus"], s["grade"], s["day"], s["period"])
            enriched = {
                **s,
                "start_time": bt["start"] if bt else "",
                "end_time": bt["end"] if bt else "",
                "time_label": bt["label"] if bt else "",
            }
            slots_by_t.setdefault(s["teacher"], []).append(enriched)

        assigns_by_t: dict[str, list[dict[str, Any]]] = {}
        for a in all_assignments:
            assigns_by_t.setdefault(a["teacher"], []).append(a)

        hr_by_t: dict[str, list[dict[str, Any]]] = {}
        for h in all_homerooms:
            hr_by_t.setdefault(h["teacher"], []).append(h)

        leaders_by_t: dict[str, list[dict[str, Any]]] = {}
        for l in all_leaders:
            leaders_by_t.setdefault(l["teacher"], []).append(l)

        inv_by_t: dict[str, list[dict[str, Any]]] = {}
        for r in all_inv:
            inv_by_t.setdefault(r["teacher"], []).append(r)

        teachers_map: dict[str, dict[str, Any]] = {}
        for name in sorted(teacher_names):
            raw_slots = slots_by_t.get(name, [])
            weekday_slots = self._aggregate_slots([s for s in raw_slots if s["day"] <= 5])
            sat_slots = self._aggregate_slots([s for s in raw_slots if s["day"] == 6])
            t_assigns = assigns_by_t.get(name, [])
            t_hrs = hr_by_t.get(name, [])
            t_leaders = leaders_by_t.get(name, [])
            t_invs = inv_by_t.get(name, [])

            # Compute weekly period load (odd/even counts as 0.5, deduplicated per day/period/week_type for pool/tutoring)
            weekly_load = self._compute_weekly_load(weekday_slots)

            # Enrich invigilations with class-schedule conflict detection!
            enriched_invs = self._attach_conflicts(t_invs, weekday_slots)
            enriched_invs.sort(key=lambda r: (r.get("date") or "9999-99-99", r.get("start_time") or ""))

            campuses = _dedupe_preserve(
                [s["campus"] for s in raw_slots]
                + [a["campus"] for a in t_assigns]
                + [h["campus"] for h in t_hrs]
                + [r["campus"] for r in enriched_invs]
            )
            grades = _dedupe_preserve(
                [s["grade"] for s in raw_slots]
                + [a["grade"] for a in t_assigns]
                + [h["grade"] for h in t_hrs]
            )
            subjects = _dedupe_preserve(
                [a["subject"] for a in t_assigns if a["subject"] != "班会"]
                + [s["subject"] for s in raw_slots if s["subject"] != "班会"]
            )
            class_labels = _dedupe_preserve(
                [a["class_label"] for a in sorted(t_assigns, key=_natural_class_key)]
                + [s["class_label"] for s in sorted(raw_slots, key=_natural_class_key)]
            )

            teachers_map[name] = {
                "name": name,
                "campuses": campuses,
                "grades": grades,
                "subjects": subjects,
                "classes": class_labels,
                "homerooms": t_hrs,
                "leaders": _dedupe_preserve([f"{x['campus']}·{x['role']}" for x in t_leaders]),
                "weekly_periods": weekly_load,
                "slots": weekday_slots,
                "saturday_slots": sat_slots,
                "invigilations": enriched_invs,
                "invigilation_count": len(enriched_invs),
                "has_timetable": len(weekday_slots) > 0,
            }

        self.teachers = teachers_map
        self.last_reloaded_at = datetime.datetime.now().isoformat(timespec="seconds")

    def _aggregate_slots(self, slots: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Group simultaneous classes in the same (campus, grade, day, period, subject, week_type, saturday_group)
        (such as PE pools, 校本选修 pools, or Grade 12 merged 辅导 sessions) into clean cards."""
        grouped: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
        for s in slots:
            key = (
                s["campus"],
                s["grade"],
                s["day"],
                s["period"],
                s["subject"],
                s["week_type"],
                s.get("saturday_group", ""),
                s.get("note", ""),
            )
            grouped.setdefault(key, []).append(s)

        out: list[dict[str, Any]] = []
        for _, grp in grouped.items():
            grp.sort(key=lambda x: x["class_num"])
            if len(grp) == 1:
                out.append(grp[0])
            else:
                first = dict(grp[0])
                nums = [str(x["class_num"]) for x in grp]
                if len(nums) <= 4:
                    first["class_label"] = f"{first['grade']}{','.join(nums)}班"
                else:
                    first["class_label"] = f"{first['grade']}{nums[0]}–{nums[-1]}班({len(nums)}班)"
                first["merged_classes"] = [x["class_label"] for x in grp]
                if first.get("is_pool") and not first.get("note"):
                    first["note"] = "走班/统排"
                out.append(first)

        out.sort(key=lambda x: (x["day"], x["period"], x.get("saturday_group", ""), x["class_num"]))
        return out

    def _compute_weekly_load(self, weekday_slots: list[dict[str, Any]]) -> float:
        seen_keys: dict[tuple[int, int, str], float] = {}
        for s in weekday_slots:
            if s["subject"] == "班会":
                continue
            w = 0.5 if s["week_type"] in ("odd", "even") else 1.0
            k = (s["day"], s["period"], s["week_type"])
            seen_keys[k] = max(seen_keys.get(k, 0.0), w)
        return round(sum(seen_keys.values()), 1)

    def _attach_conflicts(
        self, invs: list[dict[str, Any]], weekday_slots: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for inv in invs:
            wd = inv.get("weekday") or 0
            st = inv.get("start_time") or ""
            et = inv.get("end_time") or ""
            conflicts: list[dict[str, Any]] = []
            if 1 <= wd <= 5 and st and et:
                for sl in weekday_slots:
                    if sl["day"] != wd:
                        continue
                    if sl["subject"] == "班会":
                        continue
                    s_st, s_et = sl.get("start_time", ""), sl.get("end_time", "")
                    if not s_st or not s_et:
                        continue
                    if _ranges_overlap(st, et, s_st, s_et, lead_minutes=15):
                        exact = _ranges_overlap(st, et, s_st, s_et, lead_minutes=0)
                        conflicts.append(
                            {
                                "period": sl["period"],
                                "class_label": sl["class_label"],
                                "subject": sl["subject"],
                                "time_label": sl["time_label"],
                                "week_type": sl["week_type"],
                                "severity": "direct" if exact else "lead_time",
                                "same_grade_exam": (
                                    sl["campus"] == inv.get("campus")
                                    and sl["grade"] == inv.get("grade")
                                ),
                            }
                        )
            out.append({**inv, "conflicts": conflicts})
        return out

    def search_teachers(
        self, query: str = "", campus: str = "", limit: int = 40
    ) -> list[dict[str, Any]]:
        q = re.sub(r"\s+", "", query).lower()
        today_iso = datetime.date.today().isoformat()
        results: list[tuple[int, dict[str, Any]]] = []

        for t in self.teachers.values():
            if campus and campus != "全部" and campus not in t["campuses"]:
                continue
            score = 0
            if q:
                name_l = t["name"].lower()
                if name_l == q:
                    score = 100
                elif name_l.startswith(q):
                    score = 80
                elif q in name_l:
                    score = 60
                else:
                    haystack = " ".join(
                        t["campuses"] + t["grades"] + t["subjects"] + t["classes"] + t["leaders"]
                    ).lower()
                    if q in haystack:
                        score = 30
                    else:
                        continue
            else:
                # Default ranking: teachers with upcoming invigilations first, then by timetable count
                upcoming = sum(1 for r in t["invigilations"] if (r.get("date") or "") >= today_iso)
                score = upcoming * 10 + (5 if t["has_timetable"] else 0)

            upcoming_count = sum(1 for r in t["invigilations"] if (r.get("date") or "") >= today_iso)
            summary = {
                "name": t["name"],
                "campuses": t["campuses"],
                "grades": t["grades"],
                "subjects": t["subjects"][:4],
                "class_count": len(t["classes"]),
                "homerooms": [h["class_label"] for h in t["homerooms"]],
                "weekly_periods": t["weekly_periods"],
                "invigilation_count": t["invigilation_count"],
                "upcoming_invigilation_count": upcoming_count,
                "has_timetable": t["has_timetable"],
            }
            results.append((score, summary))

        results.sort(key=lambda x: (-x[0], -x[1]["upcoming_invigilation_count"], x[1]["name"]))
        return [r[1] for r in results[:limit]]

    def get_teacher(self, name: str) -> dict[str, Any] | None:
        clean = re.sub(r"\s+", "", name)
        t = self.teachers.get(clean)
        if not t:
            return None
        # Attach relevant bell schedule reference for the teacher's primary campus & grade
        bell_ref = {}
        for campus in t["campuses"]:
            if campus in self.bell_schedules:
                bell_ref[campus] = self.bell_schedules[campus]
        return {**t, "bell_schedules": bell_ref}

    def save_uploaded_file(
        self, raw_bytes: bytes, filename: str, category: str = "auto"
    ) -> dict[str, Any]:
        safe_name = Path(filename).name.replace("/", "_").replace("\\", "_")
        if not any(safe_name.lower().endswith(ext) for ext in EXCEL_SUFFIXES):
            ext = ".xls" if raw_bytes[:4] == b"\xd0\xcf\x11\xe0" else ".xlsx"
            safe_name = safe_name + ext

        cat = category if category in {"timetable", "bell_schedule", "invigilation"} else auto_classify_excel(
            raw_bytes, safe_name
        )
        target_dir = {
            "timetable": TIMETABLES_DIR,
            "bell_schedule": BELLS_DIR,
            "invigilation": INVIGILATIONS_DIR,
        }[cat]
        target_path = target_dir / safe_name
        target_path.write_bytes(raw_bytes)
        self.reload()
        return {"category": cat, "filename": safe_name, "size": len(raw_bytes)}

    def delete_source_file(self, category: str, filename: str) -> bool:
        dir_map = {
            "timetables": TIMETABLES_DIR,
            "bell_schedules": BELLS_DIR,
            "invigilations": INVIGILATIONS_DIR,
        }
        d = dir_map.get(category)
        if not d:
            return False
        target = d / Path(filename).name
        if target.exists() and target.is_file():
            target.unlink()
            self.reload()
            return True
        return False


store = ScheduleStore()
