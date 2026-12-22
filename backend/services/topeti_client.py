"""Full stateful session client for https://eduxm.topeti.com.

Implements the exact authentication & API protocol from the portal SPA:
1. POST /api/login (or /api/getphonemultipleaccounts) with SM2(SHA1(password)) + HMAC-SHA1
2. GET  /api/getaccesstoken with full CookieJar session persistence (captures HttpOnly cookies)
3. POST /openapi/getuserdesks -> POST /openapi/getcustomdeskkey -> GET /openapi/getcustomdesk
4. POST /openapi/getcustomdata (notification list & search)
5. GET  /userfiles/<id>-<filename>?accesstoken=<token> (attachment download)
"""

from __future__ import annotations

import datetime
import hashlib
import hmac
import html
import http.cookiejar
import json
import os
import re
import secrets
import time
import urllib.parse
import urllib.request
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

from backend.services.sm_crypto import encrypt_topeti_password

PORTAL_BASE = "https://eduxm.topeti.com"
SESSION_FILE = Path(__file__).resolve().parent.parent.parent / "data" / ".portal_session.json"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

KEY_PUBLISHERS = {
    "吴晨强": "东渡校区",
    "刘舜": "同安校区",
    "刘艳": "初中部",
}


def compute_hashcode(params: dict[str, Any], hashkey: str) -> str:
    """Compute Topeti HMAC-SHA1 hex signature over alphabetically sorted raw params."""
    parts: list[str] = []
    for k in sorted(params.keys()):
        v = params[k]
        if isinstance(v, (dict, list)):
            v_str = json.dumps(v, ensure_ascii=False, separators=(",", ":"))
        else:
            v_str = str(v)
        parts.append(f"{k}={v_str}")
    payload = "&".join(parts)
    return hmac.new(hashkey.encode("utf-8"), payload.encode("utf-8"), hashlib.sha1).hexdigest()


def _get_server_timestamp_ms() -> str:
    try:
        req = urllib.request.Request(PORTAL_BASE + "/index", method="HEAD")
        with urllib.request.urlopen(req, timeout=6) as resp:
            date_hdr = resp.headers.get("Date")
            if date_hdr:
                return str(int(parsedate_to_datetime(date_hdr).timestamp() * 1000))
    except Exception:
        pass
    return str(int(time.time() * 1000))


def _serialize_params(data: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in data.items():
        if v is None:
            continue
        if isinstance(v, (dict, list)):
            out[k] = json.dumps(v, ensure_ascii=False, separators=(",", ":"))
        else:
            out[k] = v
    return out


class TopetiSession:
    """Holds a live CookieJar + accesstoken session for https://eduxm.topeti.com."""

    def __init__(self) -> None:
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.accesstoken: str = ""
        self.realname: str = ""
        self.username: str = ""
        self.school_name: str = ""
        self.school_id: str = ""
        self.user_id: str = ""
        self.logged_in_at: str = ""
        self.token_expired_at: int = 0
        self.last_refreshed_at: str = ""
        self.cached_widgets: list[dict[str, Any]] = []
        self._load_persisted_session()

    def is_logged_in(self) -> bool:
        return bool(self.accesstoken)

    def status_dict(self) -> dict[str, Any]:
        return {
            "logged_in": self.is_logged_in(),
            "realname": self.realname,
            "username": self.username,
            "school_name": self.school_name,
            "logged_in_at": self.logged_in_at,
            "last_refreshed_at": self.last_refreshed_at,
            "token_expired_at": self.token_expired_at,
            "cookie_count": len(self.jar),
            "widget_count": len(self.cached_widgets),
        }

    def logout(self) -> None:
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.accesstoken = ""
        self.realname = ""
        self.username = ""
        self.school_name = ""
        self.school_id = ""
        self.user_id = ""
        self.logged_in_at = ""
        self.cached_widgets = []
        if SESSION_FILE.exists():
            try:
                SESSION_FILE.unlink()
            except Exception:
                pass

    def _save_persisted_session(self) -> None:
        """Persist active session cookies + token (NEVER the password) with 0600 permissions."""
        cookies_list = []
        for c in self.jar:
            cookies_list.append(
                {
                    "version": c.version,
                    "name": c.name,
                    "value": c.value,
                    "domain": c.domain,
                    "domain_specified": c.domain_specified,
                    "domain_initial_dot": c.domain_initial_dot,
                    "path": c.path,
                    "path_specified": c.path_specified,
                    "secure": c.secure,
                    "expires": c.expires,
                    "discard": c.discard,
                }
            )
        payload = {
            "accesstoken": self.accesstoken,
            "realname": self.realname,
            "username": self.username,
            "school_name": self.school_name,
            "school_id": self.school_id,
            "user_id": self.user_id,
            "logged_in_at": self.logged_in_at,
            "last_refreshed_at": self.last_refreshed_at,
            "token_expired_at": self.token_expired_at,
            "cookies": cookies_list,
        }
        SESSION_FILE.parent.mkdir(parents=True, exist_ok=True)
        SESSION_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            os.chmod(SESSION_FILE, 0o600)
        except Exception:
            pass

    def _load_persisted_session(self) -> None:
        if not SESSION_FILE.exists():
            return
        try:
            data = json.loads(SESSION_FILE.read_text(encoding="utf-8"))
            self.accesstoken = data.get("accesstoken") or ""
            self.realname = data.get("realname") or ""
            self.username = data.get("username") or ""
            self.school_name = data.get("school_name") or ""
            self.school_id = data.get("school_id") or ""
            self.user_id = data.get("user_id") or ""
            self.logged_in_at = data.get("logged_in_at") or ""
            self.last_refreshed_at = data.get("last_refreshed_at") or ""
            self.token_expired_at = int(data.get("token_expired_at") or 0)
            for c in data.get("cookies") or []:
                ck = http.cookiejar.Cookie(
                    version=c.get("version", 0),
                    name=c["name"],
                    value=c["value"],
                    port=None,
                    port_specified=False,
                    domain=c.get("domain", "eduxm.topeti.com"),
                    domain_specified=c.get("domain_specified", True),
                    domain_initial_dot=c.get("domain_initial_dot", False),
                    path=c.get("path", "/"),
                    path_specified=c.get("path_specified", True),
                    secure=c.get("secure", False),
                    expires=c.get("expires"),
                    discard=c.get("discard", False),
                    comment=None,
                    comment_url=None,
                    rest={},
                    rfc2109=False,
                )
                self.jar.set_cookie(ck)
        except Exception:
            pass

    def _set_cookie(self, name: str, value: str) -> None:
        ck = http.cookiejar.Cookie(
            version=0,
            name=name,
            value=value,
            port=None,
            port_specified=False,
            domain="eduxm.topeti.com",
            domain_specified=True,
            domain_initial_dot=False,
            path="/",
            path_specified=True,
            secure=True,
            expires=None,
            discard=True,
            comment=None,
            comment_url=None,
            rest={},
            rfc2109=False,
        )
        self.jar.set_cookie(ck)

    def _post(
        self,
        path: str,
        data: dict[str, Any],
        token_override: str | None = None,
        hashkey: str | None = None,
        extra_cookie: str = "",
        timeout: int = 15,
    ) -> dict[str, Any]:
        payload = _serialize_params(data)
        hk = str(hashkey) if hashkey else _get_server_timestamp_ms()
        tok = token_override if token_override is not None else self.accesstoken
        if tok:
            payload["accesstoken"] = tok
        payload["hashkey"] = hk
        payload["hashcode"] = compute_hashcode(payload, hk)

        encoded = urllib.parse.urlencode(payload).encode("utf-8")
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json, text/plain, */*",
            "Origin": PORTAL_BASE,
            "Referer": f"{PORTAL_BASE}/index",
            "User-Agent": USER_AGENT,
        }
        if extra_cookie.strip():
            headers["Cookie"] = extra_cookie.strip()

        req = urllib.request.Request(PORTAL_BASE + path, data=encoded, method="POST", headers=headers)
        with self.opener.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw)

    def _get(
        self,
        path: str,
        data: dict[str, Any],
        token_override: str | None = None,
        hashkey: str | None = None,
        extra_cookie: str = "",
        timeout: int = 15,
    ) -> dict[str, Any]:
        payload = _serialize_params(data)
        hk = str(hashkey) if hashkey else _get_server_timestamp_ms()
        tok = token_override if token_override is not None else self.accesstoken
        if tok:
            payload["accesstoken"] = tok
        payload["hashkey"] = hk
        payload["hashcode"] = compute_hashcode(payload, hk)

        url = PORTAL_BASE + path + "?" + urllib.parse.urlencode(payload)
        headers = {
            "Accept": "application/json, text/plain, */*",
            "Origin": PORTAL_BASE,
            "Referer": f"{PORTAL_BASE}/index",
            "User-Agent": USER_AGENT,
        }
        if extra_cookie.strip():
            headers["Cookie"] = extra_cookie.strip()

        req = urllib.request.Request(url, method="GET", headers=headers)
        with self.opener.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw)

    def login(self, username: str, password: str, accounttype: int = 1) -> dict[str, Any]:
        """Perform full 2-step Topeti login (SM2 password + CookieJar + /api/getaccesstoken)."""
        uname = username.strip()
        if not uname or not password:
            raise ValueError("账号和密码不能为空")

        # Reset cookie jar for a clean login
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.cached_widgets = []

        # Step 1: Encrypt password via SM2(SHA1(password)) and call /api/login
        pre_token = "".join(str(secrets.randbelow(10)) for _ in range(6))
        enc_pw = encrypt_topeti_password(password)
        login_params: dict[str, Any] = {
            "username": uname,
            "password": enc_pw,
            "accesstoken": pre_token,
            "accounttype": int(accounttype),
            "smtype": 1,
        }

        endpoint = "/api/getphonemultipleaccounts" if int(accounttype) == 3 else "/api/login"
        res1 = self._post(endpoint, login_params, token_override="")
        if res1.get("code") != 0:
            msg = res1.get("msg") or f"登录失败 (code={res1.get('code')})"
            data_err = res1.get("data")
            if isinstance(data_err, dict) and data_err.get("num"):
                msg += f"（当前失败次数：{data_err.get('num')}，若触发滑块验证请稍后重试或改用站内书签同步）"
            raise ValueError(msg)

        d1 = res1.get("data")
        user_info = None
        if isinstance(d1, dict) and "listschool" in d1:
            user_info = d1
        elif isinstance(d1, list) and d1:
            user_info = d1[0]
        if not user_info or not user_info.get("listschool"):
            raise ValueError("登录返回中未找到学校或用户信息")

        school = user_info["listschool"][0]
        school_id = str(school.get("schoolId", ""))
        user_id = str(user_info.get("userId", ""))
        realname = str(user_info.get("realname") or user_info.get("name") or uname)
        school_name = str(school.get("name") or school.get("schoolname") or "")

        # Step 2: GET /api/getaccesstoken (mirroring module 19113 function _)
        tok_params = {
            "ispc": 0,
            "fromurl": f"{PORTAL_BASE}/login",
            "schoolId": school_id,
            "openId": user_id,
            "accesstoken": pre_token,
        }
        res2 = self._get("/api/getaccesstoken", tok_params, token_override="")
        if res2.get("code") != 0 or not isinstance(res2.get("data"), dict):
            raise ValueError(f"获取登录凭证失败 (code={res2.get('code')}): {res2.get('msg') or ''}")

        tok_data = res2["data"]
        if str(tok_data.get("login", "1")) == "0" or tok_data.get("resetpwd"):
            raise ValueError("学校平台要求该账号先在官网重置密码后才能登录")

        real_token = str(tok_data.get("accesstoken_external") or tok_data.get("accesstoken") or "")
        if not real_token:
            raise ValueError("未能从 /api/getaccesstoken 获取有效 accesstoken")

        self.accesstoken = real_token
        self.realname = realname
        self.username = uname
        self.school_name = school_name
        self.school_id = school_id
        self.user_id = user_id
        self.logged_in_at = datetime.datetime.now().isoformat(timespec="seconds")
        self.last_refreshed_at = self.logged_in_at
        self.token_expired_at = int(tok_data.get("expired") or 0)
        # Mirror browser's document.cookie="accesstoken=...;path=/"
        self._set_cookie("accesstoken", real_token)
        self._save_persisted_session()

        # Immediately warm widget discovery to verify the session works end-to-end!
        try:
            self.cached_widgets = self.discover_widgets()
        except Exception:
            self.cached_widgets = []

        return {
            **self.status_dict(),
            "widgets": [{"name": w["name"], "appid": w["appid"]} for w in self.cached_widgets[:10]],
        }

    def refresh_token(self) -> bool:
        """Keep the portal session alive via POST /api/refreshaccesstoken."""
        if not self.accesstoken:
            return False
        res = self._post("/api/refreshaccesstoken", {})
        if res.get("code") == 0 and isinstance(res.get("data"), dict):
            new_tok = str(res["data"].get("accesstoken") or "")
            if new_tok:
                self.accesstoken = new_tok
                self._set_cookie("accesstoken", new_tok)
            if res["data"].get("expired"):
                self.token_expired_at = int(res["data"]["expired"])
            self.last_refreshed_at = datetime.datetime.now().isoformat(timespec="seconds")
            self._save_persisted_session()
            return True
        if res.get("code") == 10001:
            self.accesstoken = ""
            self.cached_widgets = []
            self._save_persisted_session()
        return False

    def discover_widgets(
        self, token_override: str | None = None, extra_cookie: str = ""
    ) -> list[dict[str, Any]]:
        widgets: list[dict[str, Any]] = []
        desks_res = self._post(
            "/openapi/getuserdesks", {}, token_override=token_override, extra_cookie=extra_cookie
        )
        _check_portal_code(desks_res, "/openapi/getuserdesks")

        d_data = desks_res.get("data")
        desk_ids: list[str] = []
        if isinstance(d_data, dict):
            if d_data.get("openrole") is False:
                desk_ids.append("-1")
            else:
                default_id = d_data.get("default")
                if default_id is not None and str(default_id) not in ("", "-1"):
                    desk_ids.append(str(default_id))
                for item in d_data.get("list") or []:
                    cid = item.get("customDeskId") if isinstance(item, dict) else None
                    if cid is not None and str(cid) not in desk_ids:
                        desk_ids.append(str(cid))
        if not desk_ids:
            desk_ids = ["-1"]

        for cid in desk_ids[:3]:
            if cid == "-1":
                res = self._post(
                    "/openapi/getcustomdesklist",
                    {"type": 0, "curpage": 1, "pagesize": 5, "sence": 2},
                    token_override=token_override,
                    extra_cookie=extra_cookie,
                )
                if res.get("code") == 0:
                    _extract_desk_contents(res.get("data"), widgets)
            else:
                params = {
                    "type": 4,
                    "curpage": 1,
                    "pagesize": 1,
                    "customDeskId": cid,
                    "sence": 2,
                }
                key_res = self._post(
                    "/openapi/getcustomdeskkey",
                    params,
                    token_override=token_override,
                    extra_cookie=extra_cookie,
                )
                if key_res.get("code") == 0 and key_res.get("data"):
                    key_one = str(key_res["data"])
                    desk_res = self._get(
                        "/openapi/getcustomdesk",
                        params,
                        token_override=token_override,
                        hashkey=key_one,
                        extra_cookie=extra_cookie,
                    )
                    if desk_res.get("code") == 0:
                        _extract_desk_contents(desk_res.get("data"), widgets)

        seen: set[tuple[Any, str]] = set()
        unique: list[dict[str, Any]] = []
        for w in widgets:
            k = (w.get("appid"), w.get("name", ""))
            if k not in seen and w.get("appid"):
                seen.add(k)
                unique.append(w)

        unique.sort(
            key=lambda w: (
                0 if "最新通知" in w["name"] else 1 if "通知" in w["name"] else 2,
                str(w["name"]),
            )
        )
        return unique

    def query_notices(
        self,
        keyword: str = "",
        curpage: int = 1,
        pagesize: int = 40,
        filter_mode: str = "relevant",
        appid: str | int | None = None,
        inquire: int | None = None,
        accesstoken: str = "",
        cookie: str = "",
    ) -> dict[str, Any]:
        use_manual = bool(accesstoken.strip())
        tok = accesstoken.strip() if use_manual else self.accesstoken
        if not tok:
            raise ValueError("尚未登录学校平台，请先使用学校账号密码登录。")

        widgets = (
            self.discover_widgets(token_override=tok, extra_cookie=cookie)
            if (use_manual or not self.cached_widgets)
            else self.cached_widgets
        )
        if not use_manual:
            self.cached_widgets = widgets

        chosen = None
        if appid:
            chosen = next((w for w in widgets if str(w["appid"]) == str(appid)), None)
        if chosen is None and widgets:
            chosen = widgets[0]
        if not chosen and not appid:
            raise ValueError("未在学校门户首页找到带 appid 的『最新通知』组件。")

        req_params: dict[str, Any] = {
            "curpage": curpage,
            "pagesize": pagesize,
            "appid": appid or chosen["appid"],
            "inquire": inquire if inquire is not None else (chosen.get("inquire", 0) if chosen else 0),
        }
        if chosen and isinstance(chosen.get("rulerData"), dict):
            # Preserve fixorder if configured
            if chosen["rulerData"].get("fixorder"):
                req_params["fixorder"] = chosen["rulerData"]["fixorder"]
        if keyword.strip():
            req_params["key"] = keyword.strip()

        res = self._post(
            "/openapi/getcustomdata", req_params, token_override=tok, extra_cookie=cookie
        )
        # If session expired on cached widgets, clear cache and raise clear prompt
        if res.get("code") == 10001 and not use_manual:
            self.cached_widgets = []
            _check_portal_code(res, "/openapi/getcustomdata")
        _check_portal_code(res, "/openapi/getcustomdata")

        raw_items = res.get("data") or []
        notices: list[dict[str, Any]] = []
        for item in raw_items:
            notices.append(_parse_notice_item(item, chosen))

        filtered = []
        for n in notices:
            cat = n["category"]
            if filter_mode == "relevant" and cat not in ("invigilation", "timetable_or_bell"):
                continue
            if filter_mode == "invigilation" and cat != "invigilation":
                continue
            if filter_mode == "timetable" and cat != "timetable_or_bell":
                continue
            filtered.append(n)

        return {
            "total": res.get("total", len(raw_items)),
            "raw_count": len(raw_items),
            "widget": chosen["name"] if chosen else "",
            "appid": req_params["appid"],
            "widgets": [{"name": w["name"], "appid": w["appid"]} for w in widgets[:12]],
            "notices": filtered,
        }

    def download_attachment(
        self, file_path: str, accesstoken: str = "", cookie: str = ""
    ) -> bytes:
        tok = accesstoken.strip() or self.accesstoken
        if not tok:
            raise ValueError("尚未登录学校平台，无法下载附件。")
        clean_path = "/" + file_path.lstrip("/")
        if not clean_path.startswith("/userfiles/"):
            raise ValueError("无效的平台附件路径")
        encoded_path = urllib.parse.quote(clean_path, safe="/-_.~()")
        url = f"{PORTAL_BASE}{encoded_path}?accesstoken={urllib.parse.quote(tok)}"
        headers = {"Referer": f"{PORTAL_BASE}/index", "User-Agent": USER_AGENT}
        if cookie.strip():
            headers["Cookie"] = cookie.strip()
        req = urllib.request.Request(url, headers=headers)
        with self.opener.open(req, timeout=25) as resp:
            return resp.read()

    def fetch_staff_contacts(
        self,
        pagesize: int = 2000,
        max_pages: int = 20,
        accesstoken: str = "",
        cookie: str = "",
    ) -> list[dict[str, str]]:
        """Fetch full unmasked staff contacts from the portal's 「新通讯录」 report.

        Uses POST /api/getapprovalreportlist -> POST /api/getapprovaldashboardpreview
        (L新通讯录) to obtain complete unmasked phone numbers, department/teaching
        groups, and roles. Enriches missing department info from /openapi/getuserlist
        while strictly discarding any masked (`*`) phone numbers and sensitive fields
        (idcard, birthday, openid).
        """
        tok_override = accesstoken.strip() if accesstoken.strip() else None
        if not (tok_override or self.accesstoken):
            raise ValueError("尚未登录学校平台，请先在「平台同步与导入」登录学校账号后再同步通讯录。")

        by_name: dict[str, dict[str, str]] = {}

        # 1) Primary source: 「新通讯录」 report (full unmasked phone numbers)
        rep_res = self._post(
            "/api/getapprovalreportlist",
            {"curpage": 1, "pagesize": 500},
            token_override=tok_override,
            extra_cookie=cookie,
            timeout=25,
        )
        _check_portal_code(rep_res, "/api/getapprovalreportlist")
        reports = rep_res.get("data") or []
        target_rep = None
        for rep in reports:
            if not isinstance(rep, dict):
                continue
            rname = str(rep.get("appname") or "")
            if "新通讯录" in rname:
                target_rep = rep
                break
        if target_rep is None:
            for rep in reports:
                if isinstance(rep, dict) and "通讯录" in str(rep.get("appname") or ""):
                    target_rep = rep
                    break

        if target_rep and target_rep.get("config"):
            cfg_raw = target_rep["config"]
            cfg = json.loads(cfg_raw) if isinstance(cfg_raw, str) else cfg_raw
            if isinstance(cfg, list) and cfg:
                node_id = cfg[-1].get("id")
                page = 1
                while page <= max_pages:
                    prev_res = self._post(
                        "/api/getapprovaldashboardpreview",
                        {
                            "curpage": page,
                            "pagesize": pagesize,
                            "config": cfg,
                            "nodeId": node_id,
                        },
                        token_override=tok_override,
                        extra_cookie=cookie,
                        timeout=30,
                    )
                    _check_portal_code(prev_res, "/api/getapprovaldashboardpreview")
                    rows = prev_res.get("data") or []
                    if not isinstance(rows, list) or not rows:
                        break

                    for row in rows:
                        if not isinstance(row, dict):
                            continue
                        name = ""
                        org_from_user = ""
                        u_field = row.get("姓名")
                        if isinstance(u_field, list) and u_field and isinstance(u_field[0], dict):
                            name = str(u_field[0].get("realname") or "").strip()
                            org_from_user = str(u_field[0].get("orgname") or "").strip()
                        elif isinstance(u_field, str):
                            name = u_field.strip()
                        if not name:
                            t_field = row.get("教师姓名")
                            if isinstance(t_field, list) and t_field:
                                name = str(t_field[0] or "").strip()
                            elif isinstance(t_field, str):
                                name = t_field.strip()
                        name = re.sub(r"\s+", "", name)
                        if not name:
                            continue

                        phone = str(row.get("联系电话") or row.get("手机号") or row.get("电话") or "").strip()
                        if "*" in phone:
                            phone = ""
                        dept = str(row.get("处室/教研组") or row.get("部门") or "").strip()
                        if not dept:
                            dept = org_from_user
                        # Clean department separators
                        dept_parts: list[str] = []
                        for part in re.split(r"[,，、;；]+", dept):
                            p = part.strip()
                            if p and p not in dept_parts:
                                dept_parts.append(p)
                        office = " / ".join(dept_parts[:4])
                        title = str(row.get("行政职务") or row.get("职务") or "").strip()

                        if not (phone or office or title):
                            continue
                        prev = by_name.get(name, {})
                        by_name[name] = {
                            "name": name,
                            "phone": phone or prev.get("phone", ""),
                            "short_phone": prev.get("short_phone", ""),
                            "office": office or prev.get("office", ""),
                            "remark": title or prev.get("remark", ""),
                        }

                    total = int(prev_res.get("total") or 0)
                    if len(rows) < pagesize or (total and page * pagesize >= total):
                        break
                    page += 1

        # 2) Secondary enrichment: fill missing department / short_phone from /openapi/getuserlist
        #    (strictly skipping masked '*' phone numbers!)
        try:
            u_page = 1
            u_pages = 1
            while u_page <= u_pages and u_page <= 10:
                u_res = self._post(
                    "/openapi/getuserlist",
                    {"curpage": u_page, "pagesize": 200, "usertype": 1},
                    token_override=tok_override,
                    extra_cookie=cookie,
                    timeout=25,
                )
                if u_res.get("code") != 0:
                    break
                if u_page == 1:
                    u_pages = max(1, int(u_res.get("pages") or 1))
                u_rows = u_res.get("data") or []
                if not isinstance(u_rows, list) or not u_rows:
                    break
                for row in u_rows:
                    if not isinstance(row, dict):
                        continue
                    name = re.sub(r"\s+", "", str(row.get("realname") or ""))
                    if not name:
                        continue
                    raw_phone = str(row.get("phone") or "").strip()
                    phone = "" if "*" in raw_phone else raw_phone
                    raw_tel = str(row.get("tel") or "").strip()
                    short_phone = "" if "*" in raw_tel else raw_tel

                    dept_raw = str(row.get("部门") or "").strip()
                    dept_parts = []
                    for part in re.split(r"[,，、;；]+", dept_raw):
                        p = part.strip()
                        if p and p not in dept_parts:
                            dept_parts.append(p)
                    office = " / ".join(dept_parts[:4])

                    if name in by_name:
                        cur = by_name[name]
                        if not cur.get("phone") and phone:
                            cur["phone"] = phone
                        if not cur.get("short_phone") and short_phone:
                            cur["short_phone"] = short_phone
                        if not cur.get("office") and office:
                            cur["office"] = office
                    elif phone or short_phone or office:
                        by_name[name] = {
                            "name": name,
                            "phone": phone,
                            "short_phone": short_phone,
                            "office": office,
                            "remark": "",
                        }
                u_page += 1
        except Exception:
            pass

        return list(by_name.values())


def _check_portal_code(res: dict[str, Any], step: str) -> None:
    code = res.get("code")
    if code == 0:
        return
    if code == 10001:
        raise ValueError("学校平台登录会话已过期（code=10001），请重新登录学校账号。")
    raise ValueError(f"学校平台接口 {step} 返回错误 (code={code}): {res.get('msg') or '未知错误'}")


def _walk_for_notice_widgets(obj: Any, found: list[dict[str, Any]]) -> None:
    if isinstance(obj, list):
        for item in obj:
            _walk_for_notice_widgets(item, found)
    elif isinstance(obj, dict):
        if "appid" in obj and ("inquire" in obj or "rulerData" in obj or "appenField" in obj):
            name = str(obj.get("name") or obj.get("title") or obj.get("label") or f"模块 {obj.get('appid')}")
            found.append(
                {
                    "name": name,
                    "appid": obj.get("appid"),
                    "inquire": obj.get("inquire", 0),
                    "rulerData": obj.get("rulerData") or {},
                    "appenField": obj.get("appenField") or {},
                    "appenTime": obj.get("appenTime") or {},
                }
            )
        for v in obj.values():
            if isinstance(v, (dict, list)):
                _walk_for_notice_widgets(v, found)


def _extract_desk_contents(data_obj: Any, widgets: list[dict[str, Any]]) -> None:
    items = data_obj if isinstance(data_obj, list) else ([data_obj] if isinstance(data_obj, dict) else [])
    for desk in items:
        if not isinstance(desk, dict):
            continue
        content = desk.get("content")
        if isinstance(content, str) and content.strip():
            try:
                parsed = json.loads(content)
                _walk_for_notice_widgets(parsed, widgets)
            except json.JSONDecodeError:
                pass
        elif isinstance(content, (dict, list)):
            _walk_for_notice_widgets(content, widgets)


def _extract_attachments(obj: Any, out: list[dict[str, Any]]) -> None:
    if isinstance(obj, list):
        for item in obj:
            _extract_attachments(item, out)
    elif isinstance(obj, dict):
        resp_val = obj.get("response") or obj.get("url") or obj.get("path")
        if isinstance(resp_val, str) and "userfiles/" in resp_val:
            idx = resp_val.find("userfiles/")
            rel = resp_val[idx:]
            base = rel.split("/")[-1].split("?")[0]
            decoded = urllib.parse.unquote(base)
            m = re.match(r"^\d+-(.+)$", decoded)
            clean_name = m.group(1) if m else decoded
            out.append(
                {
                    "name": clean_name,
                    "path": "/" + rel.split("?")[0].lstrip("/"),
                    "is_excel": clean_name.lower().endswith((".xls", ".xlsx")),
                }
            )
        for v in obj.values():
            if isinstance(v, (dict, list)):
                _extract_attachments(v, out)
    elif isinstance(obj, str) and "userfiles/" in obj:
        for m in re.finditer(r"userfiles/[^\s\"'<>?]+", obj):
            rel = m.group(0)
            base = urllib.parse.unquote(rel.split("/")[-1])
            m2 = re.match(r"^\d+-(.+)$", base)
            clean_name = m2.group(1) if m2 else base
            out.append(
                {
                    "name": clean_name,
                    "path": "/" + rel.lstrip("/"),
                    "is_excel": clean_name.lower().endswith((".xls", ".xlsx")),
                }
            )


def _format_ctime(raw: Any) -> tuple[str, int]:
    """Convert Topeti 13-digit epoch ms timestamp into ('YYYY-MM-DD HH:MM', ms_int)."""
    if raw is None or raw == "":
        return "", 0
    try:
        ms = int(raw)
        if ms > 1_000_000_000_000:
            dt = datetime.datetime.fromtimestamp(ms / 1000.0)
            return dt.strftime("%Y-%m-%d %H:%M"), ms
        if ms > 1_000_000_000:
            dt = datetime.datetime.fromtimestamp(ms)
            return dt.strftime("%Y-%m-%d %H:%M"), ms * 1000
    except (ValueError, TypeError, OSError):
        pass
    return str(raw), 0


def _classify_notice(title: str, attachments: list[dict[str, Any]]) -> str:
    excel_names = " ".join(a["name"] for a in attachments if a.get("is_excel"))
    joined = title + " " + excel_names
    # Exclude disciplinary notices, blank templates, training/registration notices
    if any(k in title for k in ("通报", "培训", "申报", "课题")) and "监考表" not in joined:
        return "other"
    if "监考" in joined and ("监考" in title or "监考表" in excel_names or "监考安排" in excel_names):
        return "invigilation"
    # Temporary schedule adjustment / single-day / summer schedule -> temp_adjustment
    if any(k in title for k in ("调整", "临时", "调课", "暑假", "补课")) and (
        "课表" in title or "课程" in title or "作息" in title
    ):
        return "temp_adjustment"
    if re.search(r"\d{1,2}月\d{1,2}日.*课(?:程)?表", title):
        return "temp_adjustment"
    if ("课程" in joined or "课表" in joined or "作息" in joined) and "调整" not in title:
        return "timetable_or_bell"
    return "other"


def _parse_notice_item(item: dict[str, Any], chosen: dict[str, Any] | None) -> dict[str, Any]:
    approving = item.get("approving") or {}
    formdata_raw = approving.get("formdata") or "{}"
    try:
        formdata = json.loads(formdata_raw) if isinstance(formdata_raw, str) else (formdata_raw or {})
    except json.JSONDecodeError:
        formdata = {}

    # Real title in Topeti 最新通知 is approving['appname'] (or item['appname'] before '/author')
    title = str(approving.get("appname") or "").strip()
    if not title:
        raw_appname = str(item.get("appname") or "").strip()
        if "/" in raw_appname:
            title = raw_appname.rsplit("/", 1)[0].strip()
        else:
            title = raw_appname
    if not title and chosen and isinstance(chosen.get("appenField"), dict):
        af = chosen["appenField"]
        if af.get("title") and af.get("type"):
            v = formdata.get(f"{af['title']}_{af['type']}")
            if isinstance(v, str) and v.strip():
                title = v.strip()
    if not title:
        title = str(item.get("title") or "未命名通知")

    # Real author is item['user']['realname'] or item['name'] or approving['name']
    user_obj = item.get("user") if isinstance(item.get("user"), dict) else {}
    author = str(
        user_obj.get("realname")
        or item.get("name")
        or approving.get("name")
        or approving.get("realname")
        or ""
    ).strip()
    orgname = str(item.get("orgname") or "").strip()

    ctime_str, ctime_ms = _format_ctime(approving.get("ctime") or item.get("ctime"))

    # Attachments: prioritize formdata['文件附件_file'], then recursive scan
    atts: list[dict[str, Any]] = []
    if isinstance(formdata.get("文件附件_file"), list):
        for att in formdata["文件附件_file"]:
            if not isinstance(att, dict):
                continue
            ref = str(att.get("response") or att.get("url") or "")
            if "userfiles/" not in ref:
                continue
            rel = "/" + ref[ref.find("userfiles/") :].split("?")[0].lstrip("/")
            name = str(att.get("name") or "").strip()
            if not name:
                base = urllib.parse.unquote(rel.split("/")[-1])
                m = re.match(r"^\d+-(.+)$", base)
                name = m.group(1) if m else base
            atts.append(
                {
                    "name": name,
                    "path": rel,
                    "is_excel": name.lower().endswith((".xls", ".xlsx")),
                }
            )
    if not atts:
        _extract_attachments(formdata, atts)

    seen_paths: set[str] = set()
    unique_atts = []
    for a in atts:
        if a["path"] not in seen_paths:
            seen_paths.add(a["path"])
            unique_atts.append(a)

    # Extract plain text from rich-text / text fields inside formdata
    body_parts: list[str] = []
    for fk, fv in formdata.items():
        if not isinstance(fv, str) or not fv.strip():
            continue
        if fk == "linkedMessage" or fk.endswith("_file") or fk.endswith("_image"):
            continue
        if "richText" in fk or "text" in fk.lower() or "内容" in fk or "说明" in fk:
            txt = re.sub(r"<(style|script)[^>]*>.*?</\1>", "", fv, flags=re.I | re.S)
            txt = re.sub(r"</t[dh]\s*>", " | ", txt, flags=re.I)
            txt = re.sub(r"<(br|p|div|li|tr|/p|/div|/li|/tr)[^>]*>", "\n", txt, flags=re.I)
            txt = re.sub(r"<[^>]+>", "", txt)
            txt = html.unescape(txt)
            txt = re.sub(r"[ \t\xa0]+", " ", txt)
            txt = re.sub(r"\s*\|\s*(\|\s*)+", " | ", txt)
            txt = re.sub(r"(?m)^\s*\|\s*|\s*\|\s*$", "", txt)
            txt = re.sub(r"\n{3,}", "\n\n", txt).strip()
            if txt and txt != title:
                body_parts.append(txt)
    body_text = "\n".join(body_parts).strip()

    return {
        "approvingId": item.get("approvingId") or approving.get("approvingId") or approving.get("id"),
        "title": title,
        "author": author,
        "orgname": orgname,
        "author_campus": KEY_PUBLISHERS.get(author, ""),
        "ctime": ctime_str,
        "ctime_ms": ctime_ms,
        "category": _classify_notice(title, unique_atts),
        "body_text": body_text,
        "attachments": unique_atts,
    }


portal_session = TopetiSession()
