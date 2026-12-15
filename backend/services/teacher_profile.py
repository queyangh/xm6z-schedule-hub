"""Persistent personal teacher profile for MCP & notice matching (`data/.teacher_profile.json`)."""

from __future__ import annotations

import datetime
import json
import re
from typing import Any

from backend.services.store import DATA_DIR, store

PROFILE_FILE = DATA_DIR / ".teacher_profile.json"


def _split_list(val: str | list[str] | None) -> list[str]:
    if val is None:
        return []
    if isinstance(val, list):
        items = [str(x).strip() for x in val]
    else:
        items = [x.strip() for x in re.split(r"[,，、;\s]+", str(val))]
    return list(dict.fromkeys(x for x in items if x))


def load_teacher_profile() -> dict[str, Any]:
    """Load persisted personal profile from disk (returns empty defaults if absent)."""
    base: dict[str, Any] = {
        "teacher_name": "",
        "departments": [],
        "roles": [],
        "watch_keywords": [],
        "preferred_calendar": "auto",
        "apple_calendar_name": "学校日程",
        "google_calendar_id": "primary",
        "updated_at": "",
    }
    if PROFILE_FILE.exists():
        try:
            data = json.loads(PROFILE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                base.update(data)
        except Exception:
            pass
    return base


def save_teacher_profile(
    teacher_name: str | None = None,
    departments: str | list[str] | None = None,
    roles: str | list[str] | None = None,
    watch_keywords: str | list[str] | None = None,
    preferred_calendar: str | None = None,
    apple_calendar_name: str | None = None,
    google_calendar_id: str | None = None,
    append: bool = True,
) -> dict[str, Any]:
    """Create or update the persistent teacher profile."""
    prof = load_teacher_profile()

    if teacher_name is not None and teacher_name.strip():
        prof["teacher_name"] = teacher_name.strip()

    for key, raw in (
        ("departments", departments),
        ("roles", roles),
        ("watch_keywords", watch_keywords),
    ):
        if raw is None:
            continue
        new_items = _split_list(raw)
        if append:
            prof[key] = list(dict.fromkeys((prof.get(key) or []) + new_items))
        else:
            prof[key] = new_items

    if preferred_calendar is not None and preferred_calendar.strip():
        cal = preferred_calendar.strip().lower()
        if cal in {"auto", "google", "apple", "ics"}:
            prof["preferred_calendar"] = cal

    if apple_calendar_name is not None and apple_calendar_name.strip():
        prof["apple_calendar_name"] = apple_calendar_name.strip()

    if google_calendar_id is not None and google_calendar_id.strip():
        prof["google_calendar_id"] = google_calendar_id.strip()

    prof["updated_at"] = datetime.datetime.now().isoformat(timespec="seconds")
    PROFILE_FILE.parent.mkdir(parents=True, exist_ok=True)
    PROFILE_FILE.write_text(json.dumps(prof, ensure_ascii=False, indent=2), encoding="utf-8")
    return get_enriched_profile()


def get_enriched_profile() -> dict[str, Any]:
    """Return saved profile merged with auto-inferred timetable/role info from `store`."""
    saved = load_teacher_profile()
    name = saved.get("teacher_name", "")
    t = store.get_teacher(name) if name else None
    inferred = (
        {
            "campuses": t["campuses"],
            "grades": t["grades"],
            "subjects": t["subjects"],
            "homerooms": [h["class_label"] for h in t["homerooms"]],
            "leaders": t["leaders"],
            "classes": t["classes"],
            "weekly_periods": t["weekly_periods"],
        }
        if t
        else {}
    )
    all_keywords = list(
        dict.fromkeys(
            (saved.get("departments") or [])
            + (saved.get("roles") or [])
            + (saved.get("watch_keywords") or [])
        )
    )
    return {
        **saved,
        "merged_watch_keywords": all_keywords,
        "inferred_from_schedule": inferred,
    }
