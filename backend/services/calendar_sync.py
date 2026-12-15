"""Multi-backend calendar integration (Google Calendar CLI / native REST API, macOS Apple Calendar, RFC5545 .ics)."""

from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from backend.services.store import DATA_DIR, store

EXPORTS_DIR = DATA_DIR / "exports"
DEFAULT_GOOGLE_TOKEN_FILE = DATA_DIR / "google_token.json"
DEFAULT_CALENDAR_MAP_FILE = DATA_DIR / "calendar_map.json"
GOOGLE_OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_CALENDAR_API_BASE = "https://www.googleapis.com/calendar/v3"
TZ_OFFSET = "+08:00"
TZ_NAME = "Asia/Shanghai"


def _get_google_token_path() -> Path:
    env_p = os.environ.get("XM6Z_GOOGLE_TOKEN_FILE", "").strip()
    return Path(env_p).expanduser() if env_p else DEFAULT_GOOGLE_TOKEN_FILE


def _get_calendar_map_path() -> Path:
    env_p = os.environ.get("XM6Z_CALENDAR_MAP_FILE", "").strip()
    return Path(env_p).expanduser() if env_p else DEFAULT_CALENDAR_MAP_FILE


def _load_calendar_map() -> dict[str, dict[str, Any]]:
    path = _get_calendar_map_path()
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(raw, dict):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for k, v in raw.items():
        key = str(k).strip()
        if not key:
            continue
        if isinstance(v, str) and v.strip():
            out[key] = {"id": v.strip()}
        elif isinstance(v, dict) and v.get("id"):
            out[key] = v
    return out


def resolve_google_calendar_id(
    calendar_name: str = "",
    google_calendar_id: str = "",
    available_calendars: list[dict[str, Any]] | None = None,
) -> str:
    """Resolve target Google Calendar ID.

    Priority:
    1. Explicit full `google_calendar_id` (non-empty and not default 'primary')
    2. `calendar_name` mapped via calendar_map.json (or matched against calendarList summary / direct ID)
    3. Env var `XM6Z_DEFAULT_CALENDAR` (also supports Chinese name via calendar_map.json)
    4. Explicit 'primary' or fallback 'primary'
    """
    cal_map = _load_calendar_map()

    def _lookup(val: str) -> str:
        s = (val or "").strip()
        if not s:
            return ""
        if s in cal_map:
            return str(cal_map[s]["id"]).strip()
        if available_calendars:
            for c in available_calendars:
                if str(c.get("summary") or "").strip() == s and c.get("id"):
                    return str(c["id"]).strip()
        return s

    gid = (google_calendar_id or "").strip()
    cname = (calendar_name or "").strip()

    # 1. Explicit full google_calendar_id takes top priority
    if gid and gid != "primary":
        return _lookup(gid)

    # 2. calendar_name (Chinese alias in calendar_map.json, calendarList summary, or direct ID)
    if cname:
        mapped = _lookup(cname)
        if mapped != cname or "@" in cname or cname == "primary":
            return mapped

    # 3. Environment default XM6Z_DEFAULT_CALENDAR
    env_def = os.environ.get("XM6Z_DEFAULT_CALENDAR", "").strip()
    if env_def:
        return _lookup(env_def)

    # 4. Fallback to 'primary'
    return gid or "primary"


def _parse_utc_expiry(raw: str) -> datetime.datetime | None:
    s = (raw or "").strip()
    if not s:
        return None
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt.astimezone(datetime.timezone.utc)
    except ValueError:
        return None


def _load_and_refresh_google_token(force_refresh: bool = False) -> tuple[str, Path]:
    """Load authorized_user JSON token and refresh via OAuth2 endpoint when expired."""
    token_path = _get_google_token_path()
    if not token_path.exists():
        raise FileNotFoundError(f"未配置 {token_path.name}（路径：{token_path}）")

    try:
        data = json.loads(token_path.read_text(encoding="utf-8"))
    except Exception as e:
        raise ValueError(f"读取 {token_path.name} 失败：{e}") from e

    if not isinstance(data, dict):
        raise ValueError(f"{token_path.name} 格式无效，应为 JSON 对象")

    access_token = str(data.get("token") or "").strip()
    expiry_dt = _parse_utc_expiry(str(data.get("expiry") or ""))
    now_utc = datetime.datetime.now(datetime.timezone.utc)

    if (
        not force_refresh
        and access_token
        and expiry_dt is not None
        and expiry_dt > (now_utc + datetime.timedelta(seconds=60))
    ):
        return access_token, token_path

    refresh_token = str(data.get("refresh_token") or "").strip()
    client_id = str(data.get("client_id") or "").strip()
    client_secret = str(data.get("client_secret") or "").strip()
    token_uri = str(data.get("token_uri") or GOOGLE_OAUTH_TOKEN_URL).strip()

    if not (refresh_token and client_id and client_secret):
        raise ValueError(f"{token_path.name} 缺少 refresh_token / client_id / client_secret")

    payload = urllib.parse.urlencode(
        {
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        token_uri,
        data=payload,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            resp_data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="ignore")[:300]
        except Exception:
            pass
        raise RuntimeError(f"刷新 Google token 失败 (HTTP {e.code}): {body or e.reason}") from e
    except Exception as e:
        raise RuntimeError(f"刷新 Google token 网络失败：{e}") from e

    new_token = str(resp_data.get("access_token") or "").strip()
    if not new_token:
        raise RuntimeError(f"刷新 Google token 返回缺少 access_token：{resp_data}")

    expires_in = int(resp_data.get("expires_in") or 3600)
    new_expiry = (now_utc + datetime.timedelta(seconds=expires_in)).strftime("%Y-%m-%dT%H:%M:%SZ")

    data["token"] = new_token
    data["expiry"] = new_expiry
    try:
        token_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        # Don't fail the API call if token file is read-only
        pass

    return new_token, token_path


def _google_api_request(
    method: str,
    path: str,
    query: dict[str, Any] | None = None,
    body: dict[str, Any] | None = None,
    timeout: int = 15,
) -> dict[str, Any]:
    """Call Google Calendar v3 REST API using stdlib urllib with 401 auto-refresh retry."""
    url = GOOGLE_CALENDAR_API_BASE + path
    if query:
        url += "?" + urllib.parse.urlencode(query)

    body_bytes = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None

    for attempt in range(2):
        token, _ = _load_and_refresh_google_token(force_refresh=(attempt == 1))
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        }
        if body_bytes is not None:
            headers["Content-Type"] = "application/json; charset=utf-8"

        req = urllib.request.Request(url, data=body_bytes, headers=headers, method=method.upper())
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8").strip()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            if e.code == 401 and attempt == 0:
                continue
            err_body = ""
            try:
                err_body = e.read().decode("utf-8", errors="ignore")[:300]
            except Exception:
                pass
            raise RuntimeError(f"Google Calendar API 错误 (HTTP {e.code}): {err_body or e.reason}") from e
        except Exception as e:
            raise RuntimeError(f"Google Calendar API 请求失败：{e}") from e

    raise RuntimeError("Google Calendar API 鉴权重试失败")


def _native_google_list_calendars() -> list[dict[str, Any]]:
    data = _google_api_request("GET", "/users/me/calendarList")
    items = data.get("items") or []
    return [
        {
            "id": c.get("id", ""),
            "summary": c.get("summary", ""),
            "primary": bool(c.get("primary")),
            "timeZone": c.get("timeZone", ""),
        }
        for c in items
        if isinstance(c, dict)
    ]


def _native_google_list_day_events(calendar_id: str, date_str: str) -> list[dict[str, Any]]:
    cal_enc = urllib.parse.quote(calendar_id, safe="")
    data = _google_api_request(
        "GET",
        f"/calendars/{cal_enc}/events",
        query={
            "timeMin": f"{date_str}T00:00:00{TZ_OFFSET}",
            "timeMax": f"{date_str}T23:59:59{TZ_OFFSET}",
            "singleEvents": "true",
            "orderBy": "startTime",
        },
    )
    items = data.get("items") or []
    return [row for row in items if isinstance(row, dict)]


def _build_google_event_body(ev: dict[str, Any]) -> dict[str, Any]:
    body: dict[str, Any] = {
        "summary": ev["title"],
        "start": {"dateTime": _to_rfc3339(ev["start_dt"]), "timeZone": TZ_NAME},
        "end": {"dateTime": _to_rfc3339(ev["end_dt"]), "timeZone": TZ_NAME},
        "reminders": {
            "useDefault": False,
            "overrides": [{"method": "popup", "minutes": 30}],
        },
    }
    if ev.get("location"):
        body["location"] = ev["location"]
    if ev.get("description"):
        body["description"] = ev["description"]
    return body


def _native_google_create_event(calendar_id: str, ev: dict[str, Any]) -> dict[str, Any]:
    cal_enc = urllib.parse.quote(calendar_id, safe="")
    body = _build_google_event_body(ev)
    return _google_api_request("POST", f"/calendars/{cal_enc}/events", body=body)


def _native_google_delete_event(calendar_id: str, event_id: str) -> None:
    cal_enc = urllib.parse.quote(calendar_id, safe="")
    ev_enc = urllib.parse.quote(event_id, safe="")
    _google_api_request("DELETE", f"/calendars/{cal_enc}/events/{ev_enc}")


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
    """Detect available calendar backends (Google Calendar CLI / native REST API, macOS Apple Calendar, ICS)."""
    backends: dict[str, Any] = {
        "google": {"available": False, "calendars": [], "reason": ""},
        "apple": {"available": False, "reason": ""},
        "ics": {"available": True, "exports_dir": str(EXPORTS_DIR)},
    }

    cli_reason = ""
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
                    "via": "cli",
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
                cli_reason = (proc.stderr or proc.stdout or "gcalendar CLI 未登录或无权限").strip()[:200]
        except Exception as e:
            cli_reason = str(e)

    # Fallback to built-in stdlib Google Calendar REST backend if CLI is unavailable
    if not backends["google"]["available"]:
        token_path = _get_google_token_path()
        if token_path.exists():
            try:
                cals = _native_google_list_calendars()
                backends["google"] = {
                    "available": True,
                    "via": "native",
                    "token_file": str(token_path),
                    "calendars": cals,
                }
            except Exception as e:
                backends["google"]["reason"] = f"原生 Google 日历鉴权失败：{e}"
        else:
            backends["google"]["reason"] = (
                f"{cli_reason}；且未配置 {token_path.name}" if cli_reason else f"未配置 {token_path.name}"
            )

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


def _create_google_events_via_cli(
    gcal_bin: str,
    normalized: list[dict[str, Any]],
    calendar_id: str = "primary",
) -> dict[str, Any]:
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
        "via": "cli",
        "calendar_id": calendar_id,
        "created_count": len(created),
        "created": created,
        "skipped_duplicates": skipped_dup,
        "errors": errors,
    }


def _create_google_events_via_native(
    normalized: list[dict[str, Any]],
    calendar_id: str = "primary",
) -> dict[str, Any]:
    existing_by_date: dict[str, set[str]] = {}
    created: list[dict[str, Any]] = []
    skipped_dup: list[str] = []
    errors: list[str] = []

    for ev in normalized:
        d_str = ev["start_dt"].strftime("%Y-%m-%d")
        if d_str not in existing_by_date:
            titles: set[str] = set()
            try:
                rows = _native_google_list_day_events(calendar_id, d_str)
                for row in rows:
                    if row.get("summary"):
                        titles.add(str(row["summary"]).strip())
            except Exception as e:
                errors.append(f"查询 {d_str} 已有日程失败：{e}")
                break
            existing_by_date[d_str] = titles

        if ev["title"] in existing_by_date[d_str]:
            skipped_dup.append(f"{d_str} {ev['title']}")
            continue

        try:
            resp = _native_google_create_event(calendar_id, ev)
            existing_by_date[d_str].add(ev["title"])
            created.append(
                {
                    "id": resp.get("id", ""),
                    "title": ev["title"],
                    "start": _to_rfc3339(ev["start_dt"]),
                    "link": resp.get("htmlLink", ""),
                }
            )
        except Exception as e:
            errors.append(f"{ev['title']}: {e}")

    return {
        "ok": len(errors) == 0,
        "backend": "google",
        "via": "native",
        "calendar_id": calendar_id,
        "created_count": len(created),
        "created": created,
        "skipped_duplicates": skipped_dup,
        "errors": errors,
    }


def _create_google_events(
    normalized: list[dict[str, Any]],
    calendar_id: str = "primary",
    calendar_name: str = "",
) -> dict[str, Any]:
    gcal_bin = shutil.which("gcalendar")
    if gcal_bin:
        resolved_id = resolve_google_calendar_id(calendar_name=calendar_name, google_calendar_id=calendar_id)
        cli_res = _create_google_events_via_cli(gcal_bin, normalized, calendar_id=resolved_id)
        if cli_res.get("ok") or not _get_google_token_path().exists():
            return cli_res

    token_path = _get_google_token_path()
    if not token_path.exists():
        return {
            "ok": False,
            "backend": "google",
            "calendar_id": calendar_id or "primary",
            "created_count": 0,
            "created": [],
            "skipped_duplicates": [],
            "errors": [f"未找到 gcalendar CLI，且未配置 {token_path.name}"],
        }

    # Resolve calendar name (including matching calendarList summary if not in calendar_map.json)
    cals: list[dict[str, Any]] | None = None
    cal_map = _load_calendar_map()
    if calendar_name and calendar_name not in cal_map and "@" not in calendar_name and calendar_name != "primary":
        try:
            cals = _native_google_list_calendars()
        except Exception:
            cals = None

    resolved_id = resolve_google_calendar_id(
        calendar_name=calendar_name,
        google_calendar_id=calendar_id,
        available_calendars=cals,
    )
    return _create_google_events_via_native(normalized, calendar_id=resolved_id)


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
    calendar_name: str = "",
    google_calendar_id: str = "",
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
        result = _create_google_events(
            normalized,
            calendar_id=google_calendar_id,
            calendar_name=calendar_name,
        )
        if not result.get("ok") and target == "auto" and sys.platform == "darwin":
            # Graceful fallback to Apple Calendar if Google write fails on macOS
            apple_res = _create_apple_events(normalized, calendar_name=calendar_name or "学校日程")
            result["fallback_apple"] = apple_res
            if apple_res.get("ok"):
                result["ok"] = True
    elif chosen == "apple":
        result = _create_apple_events(normalized, calendar_name=calendar_name or "学校日程")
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
