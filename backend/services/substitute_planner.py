"""Smart class-swap (互换调课) and substitute (空堂代课) planner."""

from __future__ import annotations

import datetime
import re
from typing import Any

from backend.services.store import lookup_period_time, store

WEEKDAY_CN = {1: "星期一", 2: "星期二", 3: "星期三", 4: "星期四", 5: "星期五", 6: "星期六", 7: "星期日"}

_SKIP_SWAP_SUBJECTS = {"班会", "自习", "自修", "晚自习", "主题班会"}


def _week_types_conflict(wt1: str, wt2: str) -> bool:
    if wt1 == "all" or wt2 == "all":
        return True
    return wt1 == wt2


def _is_teacher_busy(
    teacher_name: str,
    weekday: int,
    period: int,
    week_type: str = "all",
    target_date: str = "",
) -> tuple[bool, str]:
    """Return (busy, reason) if `teacher_name` has a class or invigilation at `(weekday, period)`."""
    t = store.get_teacher(teacher_name)
    if not t:
        return True, "未在课表库中找到该教师"

    for sl in t["slots"]:
        if sl["day"] == weekday and sl["period"] == period:
            if _week_types_conflict(sl.get("week_type", "all"), week_type):
                return True, f"有课：{sl['class_label']} {sl['subject']}"

    if target_date:
        for inv in t["invigilations"]:
            if inv.get("date") != target_date:
                continue
            for cf in inv.get("conflicts", []):
                if cf.get("period") == period:
                    return True, f"有监考撞课：{inv.get('exam_title', '监考')}"
            # Also check time overlap with bell schedule if available
            bt = lookup_period_time(
                store.bell_schedules,
                t["campuses"][0] if t["campuses"] else "",
                t["grades"][0] if t["grades"] else "",
                weekday,
                period,
            )
            if bt and inv.get("start_time") and inv.get("end_time"):
                if not (inv["end_time"] <= bt["start"] or bt["end"] <= inv["start_time"]):
                    return True, f"有监考：{inv.get('time')} {inv.get('subject')}"

    return False, ""


def _resolve_class_grid(
    class_label: str,
    campus: str = "",
    teacher_campuses: list[str] | None = None,
) -> dict[str, Any] | None:
    c_norm = (
        "东渡校区" if "东渡" in campus else
        "同安校区" if "同安" in campus else
        "初中部" if "初中" in campus else
        campus.strip()
    )
    lbl = re.sub(r"\s+", "", class_label)
    if not lbl:
        return None

    # Exact match with campus
    if c_norm:
        exact = store.classes.get(f"{c_norm}::{lbl}")
        if exact:
            return exact

    # Try teacher's campuses first, then all campuses
    candidates: list[dict[str, Any]] = []
    for cg in store.classes.values():
        if c_norm and cg["campus"] != c_norm:
            continue
        if cg["class_label"] == lbl:
            candidates.insert(0, cg)
        elif lbl in cg["class_label"]:
            candidates.append(cg)

    if not candidates:
        return None
    if teacher_campuses:
        for cg in candidates:
            if cg["campus"] in teacher_campuses:
                return cg
    return candidates[0]


def suggest_substitute_plan(
    teacher_name: str,
    class_label: str = "",
    weekday: int = 0,
    period: int = 0,
    target_date: str = "",
    campus: str = "",
) -> dict[str, Any]:
    """Generate ranked mutual class-swap (互换调课) and free substitute (空堂代课) plans."""
    t = store.get_teacher(teacher_name)
    if not t:
        return {"ok": False, "error": f"未找到教师「{teacher_name}」"}

    # Parse date -> weekday if weekday not explicitly given
    if target_date and not weekday:
        try:
            dt = datetime.date.fromisoformat(target_date.strip())
            weekday = dt.weekday() + 1
        except ValueError:
            return {"ok": False, "error": f"无法解析日期「{target_date}」，请使用 YYYY-MM-DD。"}

    # Auto-infer from teacher's schedule or invigilation conflict if partially specified
    if (not weekday or not period or not class_label) and target_date:
        for inv in t["invigilations"]:
            if inv.get("date") == target_date and inv.get("conflicts"):
                cf = inv["conflicts"][0]
                weekday = weekday or (inv.get("weekday") or 0)
                period = period or int(cf.get("period") or 0)
                class_label = class_label or cf.get("class_label", "")
                break

    if not (1 <= weekday <= 5) or not (1 <= period <= 12):
        return {
            "ok": False,
            "error": "请指定有效的星期（1-5 或 date）与节次（period，如 5）。",
        }

    # If class_label omitted, look up what class `teacher_name` teaches at (weekday, period)
    if not class_label:
        hits = [sl for sl in t["slots"] if sl["day"] == weekday and sl["period"] == period]
        if not hits:
            return {
                "ok": False,
                "error": f"{t['name']} 在 {WEEKDAY_CN.get(weekday)} 第{period}节没有排课，无需调课。",
            }
        class_label = hits[0]["class_label"]
        if not campus:
            campus = hits[0]["campus"]

    cg = _resolve_class_grid(class_label, campus=campus, teacher_campuses=t["campuses"])
    if not cg:
        return {"ok": False, "error": f"未找到班级「{class_label}」的课表。"}

    # Find the target cell in that class
    target_cells = [
        c for c in cg["cells"]
        if c["day"] == weekday and c["period"] == period and t["name"] in (c.get("teachers") or [])
    ]
    if not target_cells:
        target_cells = [c for c in cg["cells"] if c["day"] == weekday and c["period"] == period]
    if not target_cells:
        return {
            "ok": False,
            "error": f"{cg['campus']} {cg['class_label']} 在 {WEEKDAY_CN.get(weekday)} 第{period}节暂无排课记录。",
        }

    target_cell = target_cells[0]
    target_subject = (target_cell.get("subject") or target_cell.get("raw_token") or "").strip()
    target_wt = target_cell.get("week_type", "all")
    target_time = (target_cell.get("time") or {}).get("label", "")

    # 1. Mutual 2-way swap candidates within the SAME class
    swap_candidates: list[dict[str, Any]] = []
    seen_swap: set[tuple[int, int, str]] = set()
    for c2 in cg["cells"]:
        c2_teachers = c2.get("teachers") or ([c2["teacher"]] if c2.get("teacher") else [])
        # Skip multi-teacher pool/elective blocks (e.g. 体育选项 / 校本选修)
        if len(c2_teachers) != 1:
            continue
        other_teacher = c2_teachers[0].strip()
        subj2 = (c2.get("subject") or c2.get("raw_token") or "").strip()
        d2, p2 = int(c2["day"]), int(c2["period"])
        wt2 = c2.get("week_type", "all")

        if not other_teacher or other_teacher == t["name"]:
            continue
        if d2 == weekday and p2 == period:
            continue
        if subj2 in _SKIP_SWAP_SUBJECTS or any(k in subj2 for k in ("体育", "选修", "班会", "自习")):
            continue
        if c2.get("is_pool"):
            continue

        sk = (d2, p2, other_teacher)
        if sk in seen_swap:
            continue
        seen_swap.add(sk)

        # Check A: Is other_teacher FREE at original slot (weekday, period)?
        busy_other, _ = _is_teacher_busy(other_teacher, weekday, period, target_wt, target_date)
        if busy_other:
            continue

        # Check B: Is requesting teacher FREE at candidate slot (d2, p2)?
        busy_me, _ = _is_teacher_busy(t["name"], d2, p2, wt2)
        if busy_me:
            continue

        # Score swap convenience
        score = 100
        notes: list[str] = []
        if target_wt != wt2:
            score -= 25
            notes.append(f"单双周提示：原课({target_wt}) vs 对方({wt2})")
        if d2 == weekday:
            score += 20
            notes.append("同一天内对调，无需跨天")
        elif abs(d2 - weekday) == 1:
            score += 10

        other_t_obj = store.get_teacher(other_teacher)
        day_load = sum(1 for sl in (other_t_obj["slots"] if other_t_obj else []) if sl["day"] == weekday)
        if day_load >= 4:
            score -= 10
            notes.append(f"对方{WEEKDAY_CN.get(weekday)}已有{day_load}节课")

        c2_time = (c2.get("time") or {}).get("label", "")
        day1_cn = WEEKDAY_CN.get(weekday, f"周{weekday}")
        day2_cn = WEEKDAY_CN.get(d2, f"周{d2}")
        wechat_msg = (
            f"{other_teacher}老师您好，不好意思打扰！因故想把【{cg['class_label']}】"
            f"{day1_cn}第{period}节（{target_time}）的{target_subject}课，"
            f"和您{day2_cn}第{p2}节（{c2_time}）的{subj2}课互换一下，您看方便吗？谢谢！"
        )

        swap_candidates.append(
            {
                "score": score,
                "other_teacher": other_teacher,
                "other_subject": subj2,
                "swap_to_day": d2,
                "swap_to_weekday": day2_cn,
                "swap_to_period": p2,
                "swap_to_time": c2_time,
                "week_type": wt2,
                "notes": notes,
                "wechat_message": wechat_msg,
            }
        )

    swap_candidates.sort(key=lambda x: (-x["score"], x["swap_to_day"], x["swap_to_period"]))

    # 2. Free substitute candidates (same subject first, then same grade)
    free_subs: list[dict[str, Any]] = []
    for cand in store.teachers.values():
        if cand["name"] == t["name"] or not cand["has_timetable"]:
            continue
        if cg["campus"] not in cand["campuses"]:
            continue
        if cg["grade"] not in cand["grades"]:
            continue

        busy, _ = _is_teacher_busy(cand["name"], weekday, period, target_wt, target_date)
        if busy:
            continue

        same_subj = target_subject in cand["subjects"]
        teaches_this_class = cg["class_label"] in cand["classes"]
        if not same_subj and not teaches_this_class:
            continue

        free_subs.append(
            {
                "teacher": cand["name"],
                "subjects": cand["subjects"],
                "same_subject": same_subj,
                "teaches_this_class": teaches_this_class,
                "day_periods": sum(1 for sl in cand["slots"] if sl["day"] == weekday),
            }
        )

    free_subs.sort(
        key=lambda x: (
            0 if x["same_subject"] else 1,
            0 if x["teaches_this_class"] else 1,
            x["day_periods"],
            x["teacher"],
        )
    )

    # Build concise summary text
    day1_cn = WEEKDAY_CN.get(weekday, f"周{weekday}")
    lines = [
        f"📋 **调课/代课方案：{cg['campus']} {cg['class_label']} · {day1_cn}第{period}节（{target_time}）{target_subject}**（原任课：{t['name']}）",
    ]
    if swap_candidates:
        lines.append(f"\n🔄 **推荐互换调课方案（共找到 {len(swap_candidates)} 个可双向无冲突对调时段，列出前 5 项）**：")
        for idx, s in enumerate(swap_candidates[:5], 1):
            note_txt = f"｜{'；'.join(s['notes'])}" if s["notes"] else ""
            lines.append(
                f"{idx}. 找 **{s['other_teacher']}**（{s['other_subject']}）→ 互换至 **{s['swap_to_weekday']}第{s['swap_to_period']}节**（{s['swap_to_time']}）{note_txt}"
            )
    else:
        lines.append("\nℹ️ 本班暂未找到双向完全空堂的互换调课时段。")

    if free_subs:
        same_s = [x for x in free_subs if x["same_subject"]]
        other_s = [x for x in free_subs if not x["same_subject"]]
        if same_s:
            lines.append(
                f"\n🧑‍🏫 **同年级同学科空堂可代课（{target_subject}）**："
                + "、".join(f"{x['teacher']}(当天{x['day_periods']}节)" for x in same_s[:8])
            )
        if other_s:
            lines.append(
                "\n🤝 **本班其他任课老师此时空堂（可临时看班/占课）**："
                + "、".join(f"{x['teacher']}({'/'.join(x['subjects'][:2])})" for x in other_s[:8])
            )

    if swap_candidates:
        lines.append(f"\n💬 **可直接复制发送的沟通话术（首选）**：\n> {swap_candidates[0]['wechat_message']}")

    return {
        "ok": True,
        "teacher": t["name"],
        "campus": cg["campus"],
        "grade": cg["grade"],
        "class_label": cg["class_label"],
        "target_date": target_date,
        "weekday": day1_cn,
        "period": period,
        "time": target_time,
        "subject": target_subject,
        "swap_candidate_count": len(swap_candidates),
        "swap_candidates": swap_candidates[:12],
        "free_substitute_count": len(free_subs),
        "free_substitutes": free_subs[:15],
        "summary_text": "\n".join(lines),
    }
