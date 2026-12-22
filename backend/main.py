"""FastAPI backend server for 厦门六中教师课表与监考时间查询系统."""

from __future__ import annotations

import asyncio
import datetime
import json
import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.services.auto_sync import _send_webhook, auto_sync_engine
from backend.services.contacts import contacts_store
from backend.services.store import BASE_DIR, store
from backend.services.teaching_tools import (
    get_group_schedule,
    get_observer_matrix,
    get_open_class_matrix,
    get_visual_swap_matrix,
)
from backend.services.topeti_client import portal_session

FRONTEND_DIR = BASE_DIR / "frontend"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    auto_sync_engine.start()
    try:
        yield
    finally:
        await auto_sync_engine.stop()


app = FastAPI(title="厦门六中 · 教师课表与监考查询系统", version="1.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def private_network_cors_middleware(request: Request, call_next):
    """Support Chrome Private Network Access (https://eduxm.topeti.com -> http://127.0.0.1:8060)."""
    if request.method == "OPTIONS":
        resp = Response(status_code=204)
    else:
        resp = await call_next(request)
    origin = request.headers.get("origin") or "*"
    resp.headers["Access-Control-Allow-Origin"] = origin
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
    resp.headers["Access-Control-Allow-Headers"] = request.headers.get("access-control-request-headers") or "*"
    resp.headers["Access-Control-Allow-Private-Network"] = "true"
    return resp


class PortalLoginReq(BaseModel):
    username: str
    password: str
    accounttype: int = 1


class PortalQueryReq(BaseModel):
    accesstoken: str = ""
    cookie: str = ""
    keyword: str = ""
    curpage: int = 1
    pagesize: int = 40
    filter_mode: str = "relevant"
    appid: str | int | None = None


class PortalImportReq(BaseModel):
    accesstoken: str = ""
    cookie: str = ""
    file_path: str
    filename: str
    category: str = "auto"


class AutoSyncConfigReq(BaseModel):
    enabled: bool | None = None
    interval_seconds: int | None = None
    auto_import_invigilation: bool | None = None
    auto_import_primary_timetable: bool | None = None
    only_key_publishers_for_timetable: bool | None = None
    focus_teacher: str | None = None
    webhook_url: str | None = None


class TestWebhookReq(BaseModel):
    webhook_url: str


class ContactUpdateReq(BaseModel):
    phone: str = ""
    short_phone: str = ""
    office: str = ""
    remark: str = ""


@app.get("/api/overview")
def get_overview() -> dict[str, Any]:
    today_iso = datetime.date.today().isoformat()
    upcoming_exams = [
        ex for ex in store.exams if any(d >= today_iso for d in ex.get("dates", []))
    ]
    campus_counts: dict[str, int] = {"东渡校区": 0, "同安校区": 0, "初中部": 0}
    for t in store.teachers.values():
        for c in t["campuses"]:
            if c in campus_counts:
                campus_counts[c] += 1

    return {
        "today": today_iso,
        "teacher_count": len(store.teachers),
        "class_count": len(store.classes),
        "exam_count": len(store.exams),
        "upcoming_exam_count": len(upcoming_exams),
        "invigilation_record_count": len(store.invigilation_records),
        "campus_counts": campus_counts,
        "upcoming_exams": upcoming_exams[:6],
        "sources": store.sources,
        "last_reloaded_at": store.last_reloaded_at,
    }


@app.get("/api/teachers")
def list_teachers(
    q: str = Query(default="", description="姓名、学科、班级关键词"),
    campus: str = Query(default="全部", description="校区筛选"),
    limit: int = Query(default=48, ge=1, le=300),
) -> dict[str, Any]:
    items = store.search_teachers(query=q, campus=campus, limit=limit)
    return {"total": len(items), "items": items}


@app.get("/api/teacher/{name}")
def get_teacher_detail(name: str) -> dict[str, Any]:
    data = store.get_teacher(name)
    if not data:
        raise HTTPException(status_code=404, detail=f"未找到教师：{name}")
    return {**data, "contact": contacts_store.get(data["name"])}


@app.get("/api/contacts")
def api_list_contacts() -> dict[str, Any]:
    items = contacts_store.all()
    return {"total": len(items), "items": items}


@app.put("/api/contacts/{name}")
def api_upsert_contact(name: str, req: ContactUpdateReq) -> dict[str, Any]:
    try:
        entry = contacts_store.upsert(
            name=name,
            phone=req.phone,
            short_phone=req.short_phone,
            office=req.office,
            remark=req.remark,
        )
        return {"ok": True, "name": name, "contact": entry}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.delete("/api/contacts/{name}")
def api_delete_contact(name: str) -> dict[str, Any]:
    ok = contacts_store.delete(name)
    return {"ok": ok, "name": name}


@app.post("/api/contacts/import")
async def api_import_contacts(file: UploadFile = File(...)) -> dict[str, Any]:
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="上传文件为空")
    try:
        return contacts_store.import_from_bytes(raw, file.filename or "contacts.xlsx")
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"通讯录解析失败：{e}")


@app.post("/api/contacts/sync-portal")
def api_sync_portal_contacts() -> dict[str, Any]:
    """Sync staff contacts directly from eduxm.topeti.com (/openapi/getuserlist)."""
    try:
        items = portal_session.fetch_staff_contacts()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"拉取学校通讯录失败：{e}")

    res = contacts_store.merge_portal_contacts(items)
    matched = sum(
        1
        for tname in store.teachers.keys()
        if contacts_store.get(tname).get("phone")
    )
    return {
        **res,
        "timetable_teachers": len(store.teachers),
        "timetable_matched": matched,
    }


@app.get("/api/teacher/{name}/invigilations.ics")
def export_teacher_ics(name: str) -> PlainTextResponse:
    """Export a teacher's invigilation schedule as an .ics iCalendar file with 20-min reminder."""
    data = store.get_teacher(name)
    if not data:
        raise HTTPException(status_code=404, detail=f"未找到教师：{name}")

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//XM6Z//Teacher Schedule & Invigilation Hub//CN",
        "CALSCALE:GREGORIAN",
        f"X-WR-CALNAME:{data['name']} 监考日程（厦门六中）",
        "X-WR-TIMEZONE:Asia/Shanghai",
    ]
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    for idx, inv in enumerate(data.get("invigilations", [])):
        d_iso = inv.get("date")
        st = inv.get("start_time")
        et = inv.get("end_time")
        if not (d_iso and st and et):
            continue
        d_clean = d_iso.replace("-", "")
        st_clean = st.replace(":", "") + "00"
        et_clean = et.replace(":", "") + "00"
        summary = f"[{inv['role']}] {inv['subject']} · {inv['location']}"
        desc_parts = [
            f"考试：{inv['exam_title']}",
            f"校区：{inv['campus']} {inv['grade']}",
            f"科目：{inv['subject']}",
            f"考场/职责：{inv['location']}" + (f"（第{inv['room_no']}考场）" if inv.get("room_no") else ""),
        ]
        if inv.get("note"):
            desc_parts.append(f"提示：{inv['note']}")
        desc = "\\n".join(desc_parts)

        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:xm6z-inv-{d_clean}-{st_clean}-{idx}@xm6z.local",
                f"DTSTAMP:{stamp}",
                f"DTSTART;TZID=Asia/Shanghai:{d_clean}T{st_clean}",
                f"DTEND;TZID=Asia/Shanghai:{d_clean}T{et_clean}",
                f"SUMMARY:{summary}",
                f"LOCATION:{inv['campus']} {inv['location']}",
                f"DESCRIPTION:{desc}",
                "BEGIN:VALARM",
                "TRIGGER:-PT20M",
                "ACTION:DISPLAY",
                f"DESCRIPTION:20分钟后监考：{summary}，请提前领卷！",
                "END:VALARM",
                "END:VEVENT",
            ]
        )

    lines.append("END:VCALENDAR")
    ics_text = "\r\n".join(lines) + "\r\n"
    safe_fn = re.sub(r"[^\w\u4e00-\u9fff-]+", "_", data["name"])
    return PlainTextResponse(
        content=ics_text,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="invigilations_{safe_fn}.ics"'},
    )


@app.get("/api/classes")
def list_classes(
    campus: str = Query(default="全部"),
    grade: str = Query(default=""),
) -> dict[str, Any]:
    out = []
    for cg in store.classes.values():
        if campus and campus != "全部" and cg["campus"] != campus:
            continue
        if grade and cg["grade"] != grade:
            continue
        out.append(
            {
                "id": cg["id"],
                "campus": cg["campus"],
                "grade": cg["grade"],
                "class_num": cg["class_num"],
                "class_label": cg["class_label"],
                "track": cg["track"],
                "homeroom": cg["homeroom"],
            }
        )
    return {"total": len(out), "items": out}


@app.get("/api/class/{campus}/{class_label}")
def get_class_detail(campus: str, class_label: str) -> dict[str, Any]:
    key = f"{campus}::{class_label}"
    cg = store.classes.get(key)
    if not cg:
        raise HTTPException(status_code=404, detail=f"未找到班级：{campus} {class_label}")
    bell_ref = store.bell_schedules.get(campus, {})
    return {**cg, "bell_schedules": bell_ref}


@app.get("/api/group-schedule")
def api_group_schedule(
    campus: str = Query(default="东渡校区"),
    grade: str = Query(default=""),
    subject: str = Query(default=""),
    week_type: str = Query(default="all"),
) -> dict[str, Any]:
    return get_group_schedule(campus=campus, grade=grade, subject=subject, week_type=week_type)


@app.get("/api/observer")
def api_observer(
    observer: str = Query(default=""),
    observed: str = Query(default=""),
    week_type: str = Query(default="all"),
) -> dict[str, Any]:
    return get_observer_matrix(observer=observer, observed=observed, week_type=week_type)


@app.get("/api/open-class")
def api_open_class(
    teacher: str = Query(...),
    campus: str = Query(default=""),
    grade: str = Query(default=""),
    subject: str = Query(default=""),
    week_type: str = Query(default="all"),
    tolerance: int = Query(default=2, ge=0, le=20),
) -> dict[str, Any]:
    return get_open_class_matrix(
        teacher_name=teacher,
        campus=campus,
        grade=grade,
        subject=subject,
        week_type=week_type,
        tolerance=tolerance,
    )


@app.get("/api/visual-swap")
def api_visual_swap(
    campus: str = Query(...),
    class_label: str = Query(...),
    day: int = Query(..., ge=1, le=5),
    period: int = Query(..., ge=1, le=12),
    teacher: str = Query(default=""),
    week_type: str = Query(default="all"),
    scope: str = Query(default="day"),
) -> dict[str, Any]:
    return get_visual_swap_matrix(
        campus=campus,
        class_label=class_label,
        day=day,
        period=period,
        teacher_name=teacher,
        week_type=week_type,
        scope=scope,
    )


@app.get("/api/exams")
def list_exams(campus: str = Query(default="全部")) -> dict[str, Any]:
    items = [
        ex for ex in store.exams if campus in ("", "全部") or ex["campus"] == campus
    ]
    return {"total": len(items), "items": items}


@app.get("/api/exam-records")
def get_exam_records(
    source_file: str = Query(default=""),
    exam_title: str = Query(default=""),
    q: str = Query(default=""),
) -> dict[str, Any]:
    q_clean = re.sub(r"\s+", "", q).lower()
    recs = []
    for r in store.invigilation_records:
        if source_file and r["source_file"] != source_file:
            continue
        if exam_title and r["exam_title"] != exam_title:
            continue
        if q_clean:
            hay = f"{r['teacher']} {r['location']} {r['subject']} {r['role']} {r['date_display']}".lower()
            if q_clean not in hay:
                continue
        recs.append(r)
    recs.sort(key=lambda x: (x["date"], x["start_time"], x["role"] != "监考", str(x["room_no"]).zfill(3)))
    return {"total": len(recs), "items": recs[:500]}


@app.get("/api/sources")
def get_sources() -> dict[str, Any]:
    return {"sources": store.sources, "last_reloaded_at": store.last_reloaded_at}


@app.post("/api/upload")
async def upload_excel(
    file: UploadFile = File(...),
    category: str = Form(default="auto"),
) -> dict[str, Any]:
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="上传文件为空")
    try:
        res = store.save_uploaded_file(raw, file.filename or "uploaded.xlsx", category=category)
        return {"ok": True, **res, "teacher_count": len(store.teachers), "exam_count": len(store.exams)}
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"解析失败：{e}")


@app.delete("/api/sources/{category}/{filename}")
def delete_source(category: str, filename: str) -> dict[str, Any]:
    ok = store.delete_source_file(category, filename)
    if not ok:
        raise HTTPException(status_code=404, detail="文件不存在")
    return {"ok": True, "teacher_count": len(store.teachers), "exam_count": len(store.exams)}


@app.get("/api/platform/session")
def api_platform_session() -> dict[str, Any]:
    return portal_session.status_dict()


@app.post("/api/platform/login")
def api_platform_login(req: PortalLoginReq) -> dict[str, Any]:
    try:
        res = portal_session.login(
            username=req.username,
            password=req.password,
            accounttype=req.accounttype,
        )
        if not auto_sync_engine.config.get("focus_teacher") and res.get("realname"):
            auto_sync_engine.update_config({"focus_teacher": res["realname"]})
        return res
    except Exception as e:
        raise HTTPException(status_code=401, detail=str(e))


@app.post("/api/platform/logout")
def api_platform_logout() -> dict[str, Any]:
    portal_session.logout()
    return {"ok": True}


@app.post("/api/platform/notices")
def api_platform_notices(req: PortalQueryReq) -> dict[str, Any]:
    try:
        res = portal_session.query_notices(
            accesstoken=req.accesstoken,
            cookie=req.cookie,
            keyword=req.keyword,
            curpage=req.curpage,
            pagesize=req.pagesize,
            filter_mode=req.filter_mode,
            appid=req.appid,
        )
        # Annotate each attachment with whether it is already imported locally
        imported = {
            item["filename"]
            for grp in store.sources.values()
            for item in grp
        }
        for n in res.get("notices", []):
            for a in n.get("attachments", []):
                a["already_imported"] = a["name"] in imported
        return res
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e))


@app.post("/api/platform/import")
def api_platform_import(req: PortalImportReq) -> dict[str, Any]:
    try:
        raw = portal_session.download_attachment(
            req.file_path, accesstoken=req.accesstoken, cookie=req.cookie
        )
        res = store.save_uploaded_file(raw, req.filename, category=req.category)
        return {"ok": True, **res, "teacher_count": len(store.teachers), "exam_count": len(store.exams)}
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"下载或解析失败：{e}")


# ==================== AUTO-SYNC & REALTIME SSE ====================


@app.get("/api/sync/status")
def api_sync_status() -> dict[str, Any]:
    return auto_sync_engine.status_dict()


@app.post("/api/sync/config")
def api_sync_config(req: AutoSyncConfigReq) -> dict[str, Any]:
    patch = {k: v for k, v in req.model_dump().items() if v is not None}
    return auto_sync_engine.update_config(patch)


@app.post("/api/sync/run-now")
async def api_sync_run_now() -> dict[str, Any]:
    return await auto_sync_engine.run_check_once(trigger="manual")


@app.post("/api/sync/test-webhook")
def api_sync_test_webhook(req: TestWebhookReq) -> dict[str, Any]:
    if not req.webhook_url.strip():
        raise HTTPException(status_code=400, detail="请先填写 Webhook 地址")
    result = _send_webhook(
        req.webhook_url,
        "厦门六中教务查询 · 推送测试成功",
        "自动监听已就绪！学校发布新监考表或新学期主课表后，将在数分钟内自动同步并推送到此通道。",
    )
    if result.startswith("推送失败"):
        raise HTTPException(status_code=502, detail=result)
    return {"ok": True, "result": result}


@app.get("/api/sync/stream")
async def api_sync_stream(request: Request):
    """Server-Sent Events stream for real-time auto-import alerts in open browser tabs."""
    q = auto_sync_engine.subscribe()

    async def event_gen():
        try:
            yield f"data: {json.dumps({'type': 'connected', 'status': auto_sync_engine.status_dict()}, ensure_ascii=False)}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=25.0)
                    yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            auto_sync_engine.unsubscribe(q)

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# Serve frontend assets
FRONTEND_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "index.html")
