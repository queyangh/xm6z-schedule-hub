"""Teaching-research & scheduling workbench APIs (group leader, observer, open-class heatmap, visual swap)."""

from __future__ import annotations

from typing import Any

from backend.services.store import store

WEEKDAY_CN = {1: "星期一", 2: "星期二", 3: "星期三", 4: "星期四", 5: "星期五"}

# 市教研时间表：key=星期(1=周一..5=周五)，am=第1-4节，pm=第5-7节
JIAOYAN_TIME: dict[int, dict[str, list[str]]] = {
    2: {"am": ["化学", "生物", "体育"], "pm": ["英语"]},
    3: {"am": ["政治", "地理", "音乐", "音鉴"], "pm": []},
    4: {"am": ["心理", "历史", "物理"], "pm": ["数学"]},
    5: {"am": ["美术", "信息", "通用"], "pm": ["语文"]},
}

SUBJECT_NORM_MAP = {
    "政": "政治",
    "地": "地理",
    "心": "心理",
    "通": "通用",
    "音": "音鉴",
    "物": "物理",
    "信": "信息",
    "历": "历史",
    "化": "化学",
    "生": "生物",
    "体": "体育",
    "美": "美术",
    "语": "语文",
    "数": "数学",
    "英": "英语",
    "道法": "政治",
}


def _norm_subj(s: str) -> str:
    t = (s or "").strip()
    return SUBJECT_NORM_MAP.get(t, t)


def _same_subj(a: str, b: str) -> bool:
    na, nb = _norm_subj(a), _norm_subj(b)
    if not na or not nb:
        return False
    return na == nb or (len(na) >= 2 and len(nb) >= 2 and (na in nb or nb in na))


def _week_matches(slot_wt: str, filter_wt: str) -> bool:
    if filter_wt in ("", "all"):
        return True
    if slot_wt in ("", "all"):
        return True
    return slot_wt == filter_wt


def jiaoyan_at(day: int, period: int) -> list[str]:
    if period < 1 or period > 7:
        return []
    m = JIAOYAN_TIME.get(day)
    if not m:
        return []
    return m["am"] if period <= 4 else m["pm"]


def _bell_periods_for(campus: str, grade: str = "") -> list[dict[str, Any]]:
    bell = store.bell_schedules.get(campus) or {}
    # Find max periods in that campus/grade
    max_p = 8
    for cg in store.classes.values():
        if cg["campus"] == campus and (not grade or cg["grade"] == grade):
            for cell in cg["cells"]:
                if cell["period"] > max_p:
                    max_p = cell["period"]
    max_p = min(max_p, 10)
    from backend.parsers.bell_schedule_parser import lookup_period_time

    rows = []
    for p in range(1, max_p + 1):
        bt = lookup_period_time(store.bell_schedules, campus, grade or "高一", 2, p)
        rows.append(
            {
                "period": p,
                "label": f"第{p}节",
                "start": bt["start"] if bt else "",
                "end": bt["end"] if bt else "",
                "time_label": bt["label"] if bt else "",
                "part": "am" if p <= 4 else ("pm" if p <= 8 else "eve"),
            }
        )
    return rows


def get_group_schedule(
    campus: str = "东渡校区",
    grade: str = "",
    subject: str = "",
    week_type: str = "all",
) -> dict[str, Any]:
    """备课组长视角：查看某校区+年级+学科同备课组全体教师全周授课总表。"""
    grades_set: list[str] = []
    subjects_set: list[str] = []
    for cg in store.classes.values():
        if campus and campus != "全部" and cg["campus"] != campus:
            continue
        if cg["grade"] not in grades_set:
            grades_set.append(cg["grade"])

    chosen_grade = grade if grade in grades_set else (grades_set[0] if grades_set else "")

    # Gather all subjects taught in this campus + grade
    for t in store.teachers.values():
        if campus and campus != "全部" and campus not in t["campuses"]:
            continue
        if chosen_grade and chosen_grade not in t["grades"]:
            continue
        for s in t["subjects"]:
            ns = _norm_subj(s)
            if ns and ns != "班会" and ns not in subjects_set:
                subjects_set.append(ns)

    chosen_subj = subject if subject else (subjects_set[0] if subjects_set else "语文")

    grid: dict[str, list[dict[str, Any]]] = {}
    group_teachers: set[str] = set()

    for t in store.teachers.values():
        if campus and campus != "全部" and campus not in t["campuses"]:
            continue
        for sl in t["slots"]:
            if campus and campus != "全部" and sl["campus"] != campus:
                continue
            if chosen_grade and sl["grade"] != chosen_grade:
                continue
            if not _same_subj(sl["subject"], chosen_subj):
                continue
            if not _week_matches(sl.get("week_type", "all"), week_type):
                continue
            group_teachers.add(t["name"])
            key = f"{sl['day']}-{sl['period']}"
            bucket = grid.setdefault(key, [])
            existing = next((x for x in bucket if x["teacher"] == t["name"]), None)
            if existing:
                if sl["class_label"] not in existing["classes"]:
                    existing["classes"].append(sl["class_label"])
            else:
                bucket.append({"teacher": t["name"], "classes": [sl["class_label"]]})

    return {
        "campus": campus,
        "grades": grades_set,
        "grade": chosen_grade,
        "subjects": sorted(subjects_set),
        "subject": chosen_subj,
        "week_type": week_type,
        "teachers": sorted(group_teachers),
        "periods": _bell_periods_for(campus, chosen_grade),
        "grid": grid,
    }


def get_observer_matrix(
    observer: str,
    observed: str,
    week_type: str = "all",
) -> dict[str, Any]:
    """听课视角：对比听课人与被听课人整周课表，标注可听课（绿）/时间冲突或无课（红）。"""
    t_obs = store.get_teacher(observer) if observer else None
    t_tar = store.get_teacher(observed) if observed else None
    if not t_obs or not t_tar:
        return {
            "ok": False,
            "error": "请选择有效的听课人与被听课人",
        }
    if t_obs["name"] == t_tar["name"]:
        return {"ok": False, "error": "听课人与被听课人不能相同"}

    campus = (t_tar["campuses"][0] if t_tar["campuses"] else (t_obs["campuses"][0] if t_obs["campuses"] else "东渡校区"))
    grade = t_tar["grades"][0] if t_tar["grades"] else ""
    periods = _bell_periods_for(campus, grade)

    obs_map: dict[str, list[dict[str, Any]]] = {}
    for sl in t_obs["slots"]:
        if _week_matches(sl.get("week_type", "all"), week_type):
            obs_map.setdefault(f"{sl['day']}-{sl['period']}", []).append(
                {"class_label": sl["class_label"], "subject": sl["subject"], "campus": sl["campus"]}
            )

    tar_map: dict[str, list[dict[str, Any]]] = {}
    for sl in t_tar["slots"]:
        if _week_matches(sl.get("week_type", "all"), week_type):
            tar_map.setdefault(f"{sl['day']}-{sl['period']}", []).append(
                {"class_label": sl["class_label"], "subject": sl["subject"], "campus": sl["campus"]}
            )

    cells: dict[str, dict[str, Any]] = {}
    ok_count = 0
    conflict_count = 0
    for d in range(1, 6):
        for p_row in periods:
            p = p_row["period"]
            k = f"{d}-{p}"
            me = obs_map.get(k, [])
            ob = tar_map.get(k, [])
            if ob and me:
                status = "conflict"
                conflict_count += 1
            elif ob and not me:
                status = "ok"
                ok_count += 1
            elif me and not ob:
                status = "no_class"
            else:
                status = "empty"
            cells[k] = {"status": status, "observed": ob, "observer": me}

    return {
        "ok": True,
        "observer": t_obs["name"],
        "observed": t_tar["name"],
        "campus": campus,
        "week_type": week_type,
        "ok_count": ok_count,
        "conflict_count": conflict_count,
        "periods": periods,
        "cells": cells,
    }


def get_open_class_matrix(
    teacher_name: str,
    campus: str = "",
    grade: str = "",
    subject: str = "",
    week_type: str = "all",
    tolerance: int = 2,
) -> dict[str, Any]:
    """公开课选课热力图：评估全周每节课同备课组能来听课的人数比例。"""
    t = store.get_teacher(teacher_name)
    if not t:
        return {"ok": False, "error": f"未找到教师：{teacher_name}"}

    chosen_campus = campus if (campus and campus in t["campuses"]) else (t["campuses"][0] if t["campuses"] else "东渡校区")
    chosen_grade = grade if (grade and grade in t["grades"]) else (t["grades"][0] if t["grades"] else "")
    chosen_subj = subject if subject else (t["subjects"][0] if t["subjects"] else "")

    # Collect colleagues in the same (campus, grade, subject), excluding self
    colleagues: list[dict[str, Any]] = []
    for cand in store.teachers.values():
        if cand["name"] == t["name"] or not cand["has_timetable"]:
            continue
        if chosen_campus and chosen_campus not in cand["campuses"]:
            continue
        if chosen_grade and chosen_grade not in cand["grades"]:
            continue
        if chosen_subj and not any(_same_subj(s, chosen_subj) for s in cand["subjects"]):
            continue
        colleagues.append(cand)
    colleagues.sort(key=lambda x: x["name"])

    # Build busy map for colleagues
    busy_map: dict[str, dict[str, list[str]]] = {}
    for col in colleagues:
        bmap: dict[str, list[str]] = {}
        for sl in col["slots"]:
            if not _week_matches(sl.get("week_type", "all"), week_type):
                continue
            k = f"{sl['day']}-{sl['period']}"
            bmap.setdefault(k, []).append(f"{sl['class_label']} {sl['subject']}")
        busy_map[col["name"]] = bmap

    # Build self hits map
    self_hits: dict[str, list[str]] = {}
    for sl in t["slots"]:
        if chosen_campus and sl["campus"] != chosen_campus:
            continue
        if chosen_grade and sl["grade"] != chosen_grade:
            continue
        if chosen_subj and not _same_subj(sl["subject"], chosen_subj):
            continue
        if not _week_matches(sl.get("week_type", "all"), week_type):
            continue
        k = f"{sl['day']}-{sl['period']}"
        self_hits.setdefault(k, []).append(sl["class_label"])

    periods = _bell_periods_for(chosen_campus, chosen_grade)
    cells: dict[str, dict[str, Any]] = {}
    fit_count = 0
    total_slots = 0
    for d in range(1, 6):
        for p_row in periods:
            p = p_row["period"]
            if p > 8:
                continue
            k = f"{d}-{p}"
            can: list[str] = []
            cannot: list[dict[str, str]] = []
            for col in colleagues:
                reasons = busy_map[col["name"]].get(k)
                if reasons:
                    cannot.append({"name": col["name"], "why": "、".join(dict.fromkeys(reasons))})
                else:
                    can.append(col["name"])
            total = len(can) + len(cannot)
            fits = len(cannot) <= max(0, int(tolerance))
            if fits:
                fit_count += 1
            total_slots += 1
            cells[k] = {
                "can": can,
                "cannot": cannot,
                "total": total,
                "ratio": round(len(can) / total, 3) if total else 0.0,
                "fits": fits,
                "hits": self_hits.get(k, []),
                "jiaoyan": jiaoyan_at(d, p),
            }

    return {
        "ok": True,
        "teacher": t["name"],
        "campus": chosen_campus,
        "grade": chosen_grade,
        "subject": chosen_subj,
        "campuses": t["campuses"],
        "grades": t["grades"],
        "subjects": t["subjects"],
        "week_type": week_type,
        "tolerance": tolerance,
        "colleague_count": len(colleagues),
        "fit_count": fit_count,
        "total_slots": total_slots,
        "periods": [p for p in periods if p["period"] <= 8],
        "cells": cells,
    }


def get_visual_swap_matrix(
    campus: str,
    class_label: str,
    day: int,
    period: int,
    teacher_name: str = "",
    week_type: str = "all",
    scope: str = "day",
) -> dict[str, Any]:
    """可视化调课判断：选中某班某节课，评估当天（或全周）该班其他节次能否双向无冲突对调。"""
    cg = store.classes.get(f"{campus}::{class_label}")
    if not cg:
        return {"ok": False, "error": f"未找到班级：{campus} {class_label}"}

    # Find target cell
    target_cell = next(
        (c for c in cg["cells"] if c["day"] == day and c["period"] == period),
        None,
    )
    if not target_cell:
        return {"ok": False, "error": f"{class_label} {WEEKDAY_CN.get(day)}第{period}节无排课"}

    target_subj = (target_cell.get("raw_token") or "").strip()
    target_teachers = target_cell.get("teachers") or []
    chosen_teacher = teacher_name.strip() if teacher_name.strip() else (target_teachers[0] if target_teachers else "")
    if not chosen_teacher:
        return {"ok": False, "error": "该节未录入任课教师，无法判断"}

    t_me = store.get_teacher(chosen_teacher)
    if not t_me:
        return {"ok": False, "error": f"未找到教师：{chosen_teacher}"}

    pe_self = "体育" in target_subj
    jy_at_p = jiaoyan_at(day, period)

    # Helper to check busy slots of any teacher at (d, p) excluding this class
    def teacher_other_classes(tname: str, d_chk: int, p_chk: int) -> list[str]:
        tobj = store.get_teacher(tname)
        if not tobj:
            return []
        hits = []
        for sl in tobj["slots"]:
            if sl["day"] == d_chk and sl["period"] == p_chk:
                if not _week_matches(sl.get("week_type", "all"), week_type):
                    continue
                if sl["campus"] == campus and sl["class_label"] == class_label:
                    continue
                hits.append(f"{sl['class_label']} {sl['subject']}")
        return list(dict.fromkeys(hits))

    marks: dict[str, dict[str, Any]] = {}
    ok_count = 0
    bad_count = 0
    unknown_count = 0

    for c2 in cg["cells"]:
        d2, p2 = int(c2["day"]), int(c2["period"])
        if scope == "day" and d2 != day:
            continue
        if d2 == day and p2 == period:
            continue

        subj2 = (c2.get("raw_token") or "").strip()
        ts2 = c2.get("teachers") or []
        key = f"{d2}-{p2}"
        day1_s = WEEKDAY_CN.get(day, f"周{day}").replace("星期", "周")
        day2_s = WEEKDAY_CN.get(d2, f"周{d2}").replace("星期", "周")

        # Hard rule: PE cannot be swapped
        if pe_self or ("体育" in subj2):
            reason = f"体育课一律不能调课（{subj2 or target_subj}）"
            marks[key] = {
                "day": d2,
                "period": p2,
                "subject": subj2,
                "teachers": ts2,
                "state": "bad",
                "pe": True,
                "dir_a": [],
                "dir_b": [],
                "jiaoyan_note": "",
                "reason": reason,
                "wechat_message": "",
            }
            bad_count += 1
            continue

        # Soft hint: 市教研时间表 (if target period `p` is subj2's city research time)
        jy_hit = [s for s in jy_at_p if _same_subj(s, subj2)]
        jy_note = (
            f"提示：{day1_s}第{period}节为{'、'.join(jy_hit)}市教研时间，{'、'.join(ts2) or '该科'}老师可能无法调课。"
            if jy_hit
            else ""
        )

        if not ts2:
            marks[key] = {
                "day": d2,
                "period": p2,
                "subject": subj2,
                "teachers": [],
                "state": "unknown",
                "pe": False,
                "dir_a": [],
                "dir_b": [],
                "jiaoyan_note": jy_note,
                "reason": f"未录入{subj2}任课教师，无法判断",
                "wechat_message": "",
            }
            unknown_count += 1
            continue

        # Direction A: can ts2 teach at (day, period)?
        dir_a: list[str] = []
        for tn in ts2:
            other_cls = teacher_other_classes(tn, day, period)
            if other_cls:
                dir_a.append(f"{tn} → {'、'.join(other_cls)}")

        # Direction B: can chosen_teacher teach at (d2, p2)?
        dir_b_cls = teacher_other_classes(chosen_teacher, d2, p2)
        dir_b = [f"{chosen_teacher} → {'、'.join(dir_b_cls)}"] if dir_b_cls else []

        state = "bad" if (dir_a or dir_b) else "ok"
        if state == "ok":
            ok_count += 1
        else:
            bad_count += 1

        reason = (
            f"① {subj2}教师({','.join(ts2)})→{day1_s}第{period}节："
            + (f"✗ {'；'.join(dir_a)}" if dir_a else "✓ 不冲突")
            + f" ｜ ② {chosen_teacher}→{day2_s}第{p2}节："
            + (f"✗ {'；'.join(dir_b)}" if dir_b else "✓ 不冲突")
        )
        t1_lbl = (target_cell.get("time") or {}).get("label", "")
        t2_lbl = (c2.get("time") or {}).get("label", "")
        wechat_msg = (
            f"{ts2[0]}老师您好，不好意思打扰！因故想把【{class_label}】{day1_s}第{period}节"
            f"{('（' + t1_lbl + '）') if t1_lbl else ''}的{target_subj}课，和您{day2_s}第{p2}节"
            f"{('（' + t2_lbl + '）') if t2_lbl else ''}的{subj2}课互换一下，您看方便吗？谢谢！"
            if state == "ok"
            else ""
        )

        marks[key] = {
            "day": d2,
            "period": p2,
            "subject": subj2,
            "teachers": ts2,
            "state": state,
            "pe": False,
            "dir_a": dir_a,
            "dir_b": dir_b,
            "jiaoyan_note": jy_note,
            "reason": reason,
            "wechat_message": wechat_msg,
        }

    return {
        "ok": True,
        "campus": campus,
        "class_label": class_label,
        "day": day,
        "period": period,
        "subject": target_subj,
        "teacher": chosen_teacher,
        "all_teachers_at_slot": target_teachers,
        "scope": scope,
        "ok_count": ok_count,
        "bad_count": bad_count,
        "unknown_count": unknown_count,
        "marks": marks,
    }
