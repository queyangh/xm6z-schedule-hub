"""Offline unit tests for built-in stdlib Google Calendar backend (mocked urllib)."""

from __future__ import annotations

import datetime
import io
import json
import os
import tempfile
import unittest
import urllib.error
import urllib.parse
from pathlib import Path
from unittest import mock

from backend.services import calendar_sync as cs


class _FakeHTTPResponse:
    def __init__(self, payload: dict, status: int = 200) -> None:
        self._body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.status = status

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "_FakeHTTPResponse":
        return self

    def __exit__(self, *args) -> None:
        return None


class TestNativeGoogleCalendar(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.token_file = self.tmp_dir / "google_token.json"
        self.map_file = self.tmp_dir / "calendar_map.json"
        self.exports_dir = self.tmp_dir / "exports"
        self._orig_exports = cs.EXPORTS_DIR
        cs.EXPORTS_DIR = self.exports_dir

        self._env_patch = mock.patch.dict(
            os.environ,
            {
                "XM6Z_GOOGLE_TOKEN_FILE": str(self.token_file),
                "XM6Z_CALENDAR_MAP_FILE": str(self.map_file),
                "XM6Z_DEFAULT_CALENDAR": "",
            },
            clear=False,
        )
        self._env_patch.start()

    def tearDown(self) -> None:
        self._env_patch.stop()
        cs.EXPORTS_DIR = self._orig_exports
        self._tmp.cleanup()

    def _write_token(self, expired: bool = True) -> dict:
        if expired:
            expiry = "2020-01-01T00:00:00Z"
        else:
            expiry = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=1)).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            )
        data = {
            "token": "old_access_token",
            "refresh_token": "refresh_xyz",
            "token_uri": "https://oauth2.googleapis.com/token",
            "client_id": "cid_123",
            "client_secret": "csec_456",
            "scopes": ["https://www.googleapis.com/auth/calendar"],
            "expiry": expiry,
            "extra_field": "preserve_me",
        }
        self.token_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return data

    def test_token_refresh_writes_back_and_preserves_fields(self) -> None:
        self._write_token(expired=True)
        captured_reqs = []

        def fake_urlopen(req, timeout=15):
            captured_reqs.append(req)
            return _FakeHTTPResponse({"access_token": "fresh_tok_999", "expires_in": 3600})

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            tok, path = cs._load_and_refresh_google_token()

        self.assertEqual(tok, "fresh_tok_999")
        self.assertEqual(path, self.token_file)
        self.assertEqual(len(captured_reqs), 1)
        self.assertEqual(captured_reqs[0].full_url, "https://oauth2.googleapis.com/token")
        form = urllib.parse.parse_qs(captured_reqs[0].data.decode("utf-8"))
        self.assertEqual(form["grant_type"], ["refresh_token"])
        self.assertEqual(form["refresh_token"], ["refresh_xyz"])

        saved = json.loads(self.token_file.read_text(encoding="utf-8"))
        self.assertEqual(saved["token"], "fresh_tok_999")
        self.assertEqual(saved["extra_field"], "preserve_me")
        self.assertEqual(saved["refresh_token"], "refresh_xyz")
        self.assertNotEqual(saved["expiry"], "2020-01-01T00:00:00Z")

    def test_valid_token_skips_refresh(self) -> None:
        self._write_token(expired=False)
        with mock.patch("urllib.request.urlopen") as m_open:
            tok, _ = cs._load_and_refresh_google_token()
        self.assertEqual(tok, "old_access_token")
        m_open.assert_not_called()

    def test_detect_backends_native_and_missing_token(self) -> None:
        # 1. Missing token & no CLI
        with mock.patch("shutil.which", return_value=None):
            det = cs.detect_calendar_backends()
        self.assertFalse(det["backends"]["google"]["available"])
        self.assertIn("google_token.json", det["backends"]["google"]["reason"])

        # 2. Native token present & no CLI
        self._write_token(expired=False)

        def fake_urlopen(req, timeout=15):
            self.assertIn("/users/me/calendarList", req.full_url)
            return _FakeHTTPResponse(
                {
                    "items": [
                        {
                            "id": "user@gmail.com",
                            "summary": "主日历",
                            "primary": True,
                            "timeZone": "Asia/Shanghai",
                        },
                        {
                            "id": "misc@group.calendar.google.com",
                            "summary": "学校杂事",
                            "primary": False,
                            "timeZone": "Asia/Shanghai",
                        },
                    ]
                }
            )

        with mock.patch("shutil.which", return_value=None), mock.patch(
            "urllib.request.urlopen", side_effect=fake_urlopen
        ):
            det2 = cs.detect_calendar_backends()

        self.assertTrue(det2["backends"]["google"]["available"])
        self.assertEqual(det2["backends"]["google"]["via"], "native")
        self.assertEqual(det2["recommended"], "google")
        self.assertEqual(len(det2["backends"]["google"]["calendars"]), 2)
        self.assertEqual(det2["backends"]["google"]["calendars"][1]["summary"], "学校杂事")

    def test_calendar_id_resolution_priority(self) -> None:
        self.map_file.write_text(
            json.dumps(
                {
                    "上课": {"id": "class@group.calendar.google.com", "color": "#ffad46"},
                    "学校杂事": {"id": "misc@group.calendar.google.com"},
                    "primary": {"id": "primary"},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        # Explicit full google_calendar_id wins over calendar_name
        self.assertEqual(
            cs.resolve_google_calendar_id(
                calendar_name="上课",
                google_calendar_id="explicit@group.calendar.google.com",
            ),
            "explicit@group.calendar.google.com",
        )
        # Chinese calendar_name maps via calendar_map.json
        self.assertEqual(
            cs.resolve_google_calendar_id(calendar_name="学校杂事", google_calendar_id="primary"),
            "misc@group.calendar.google.com",
        )
        # Both empty -> XM6Z_DEFAULT_CALENDAR (Chinese alias) -> mapped ID
        with mock.patch.dict(os.environ, {"XM6Z_DEFAULT_CALENDAR": "上课"}):
            self.assertEqual(
                cs.resolve_google_calendar_id(calendar_name="", google_calendar_id=""),
                "class@group.calendar.google.com",
            )
        # All empty -> primary
        self.assertEqual(cs.resolve_google_calendar_id(), "primary")

    def test_dedup_and_create_event_schema(self) -> None:
        self._write_token(expired=False)
        self.map_file.write_text(
            json.dumps({"学校杂事": {"id": "misc@group.calendar.google.com"}}, ensure_ascii=False),
            encoding="utf-8",
        )
        calls: list[tuple[str, str, dict | None]] = []

        def fake_urlopen(req, timeout=15):
            body = json.loads(req.data.decode("utf-8")) if req.data else None
            calls.append((req.get_method(), req.full_url, body))
            if req.get_method() == "GET" and "/events" in req.full_url:
                return _FakeHTTPResponse({"items": [{"id": "e1", "summary": "已存在会议"}]})
            if req.get_method() == "POST" and "/events" in req.full_url:
                return _FakeHTTPResponse(
                    {"id": "e_new", "htmlLink": "https://www.google.com/calendar/event?eid=abc"}
                )
            raise AssertionError(f"Unexpected request: {req.get_method()} {req.full_url}")

        with mock.patch("shutil.which", return_value=None), mock.patch(
            "urllib.request.urlopen", side_effect=fake_urlopen
        ):
            res = cs.add_events_to_calendar(
                events=[
                    {
                        "title": "已存在会议",
                        "start": "2026-12-18 09:00",
                        "end": "2026-12-18 10:00",
                        "location": "会议室",
                        "description": "重复项测试",
                    },
                    {
                        "title": "新建教研活动",
                        "start": "2026-12-18 14:30",
                        "end": "2026-12-18 16:00",
                        "location": "东渡校区",
                        "description": "测试描述",
                    },
                ],
                target="google",
                calendar_name="学校杂事",
            )

        self.assertTrue(res["ok"])
        self.assertEqual(res["via"], "native")
        self.assertEqual(res["calendar_id"], "misc@group.calendar.google.com")
        self.assertEqual(res["created_count"], 1)
        self.assertEqual(len(res["skipped_duplicates"]), 1)
        self.assertEqual(res["created"][0]["link"], "https://www.google.com/calendar/event?eid=abc")
        self.assertTrue(Path(res["ics_file"]).exists())

        # Verify GET query params and POST JSON schema
        self.assertEqual(len(calls), 2)
        get_method, get_url, _ = calls[0]
        self.assertEqual(get_method, "GET")
        self.assertIn("misc%40group.calendar.google.com/events", get_url)
        self.assertIn("singleEvents=true", get_url)
        self.assertIn("orderBy=startTime", get_url)
        self.assertIn("2026-12-18T00%3A00%3A00%2B08%3A00", get_url)

        post_method, post_url, post_body = calls[1]
        self.assertEqual(post_method, "POST")
        self.assertIn("misc%40group.calendar.google.com/events", post_url)
        self.assertEqual(post_body["summary"], "新建教研活动")
        self.assertEqual(
            post_body["start"],
            {"dateTime": "2026-12-18T14:30:00+08:00", "timeZone": "Asia/Shanghai"},
        )
        self.assertEqual(
            post_body["end"],
            {"dateTime": "2026-12-18T16:00:00+08:00", "timeZone": "Asia/Shanghai"},
        )
        self.assertEqual(post_body["location"], "东渡校区")
        self.assertEqual(post_body["description"], "测试描述")
        self.assertEqual(
            post_body["reminders"],
            {"useDefault": False, "overrides": [{"method": "popup", "minutes": 30}]},
        )

    def test_graceful_failure_preserves_ics_fallback(self) -> None:
        self._write_token(expired=True)
        http_err = urllib.error.HTTPError(
            url="https://oauth2.googleapis.com/token",
            code=400,
            msg="Bad Request",
            hdrs=None,
            fp=io.BytesIO(b'{"error":"invalid_grant"}'),
        )
        with mock.patch("shutil.which", return_value=None), mock.patch(
            "urllib.request.urlopen", side_effect=http_err
        ):
            res = cs.add_events_to_calendar(
                events=[{"title": "测试事件", "start": "2026-12-18 09:00"}],
                target="google",
            )

        self.assertFalse(res["ok"])
        self.assertTrue(len(res["errors"]) >= 1)
        self.assertTrue(Path(res["ics_file"]).exists())
        self.assertEqual(len(res["google_quick_add_links"]), 1)


if __name__ == "__main__":
    unittest.main()
