/**
 * 厦门六中教务日程 · 站内一键同步桥接脚本 (Portal Sync Bridge)
 *
 * 运行于已登录的 https://eduxm.topeti.com/index 页面内：
 * - 同源直连学校接口，自动携带浏览器全部登录 Cookie（含 HttpOnly）与实时 accesstoken，彻底避免 10001 报错
 * - 自动发现「最新通知」模块并查询 /openapi/getcustomdata，同时监听页面 XHR 实时捕获通知与附件
 * - 自动过滤临时「课程表调整」，对比本地已导入清单，支持一键拉取新监考表与新学期主课表入库
 */
(function () {
  const HUB_ORIGIN = window.__XM6Z_HUB__ || "http://127.0.0.1:8060";
  const PANEL_ID = "xm6z-sync-bridge-panel";
  const KEY_PUBLISHERS = { "吴晨强": "东渡校区", "刘舜": "同安校区", "刘艳": "初中部" };

  if (document.getElementById(PANEL_ID)) {
    document.getElementById(PANEL_ID).style.display = "flex";
    return;
  }

  // ==================== Crypto & Signed Fetch ====================
  async function hmacSha1Hex(message, keyStr) {
    const enc = new TextEncoder();
    const key = await crypto.subtle.importKey(
      "raw",
      enc.encode(keyStr),
      { name: "HMAC", hash: "SHA-1" },
      false,
      ["sign"]
    );
    const sig = await crypto.subtle.sign("HMAC", key, enc.encode(message));
    return Array.from(new Uint8Array(sig))
      .map((b) => b.toString(16).padStart(2, "0"))
      .join("");
  }

  function getAuthContext() {
    let user = null;
    try { user = JSON.parse(localStorage.getItem("user") || "null"); } catch {}
    let visitor = null;
    try { visitor = JSON.parse(localStorage.getItem("visitorUser") || "null"); } catch {}
    const temp = sessionStorage.getItem("temporaryToken");
    const token =
      (user && (user.accesstoken_external || user.accesstoken)) ||
      (visitor && visitor.accesstoken) ||
      temp ||
      "";
    const differ = Number(localStorage.getItem("differTime") || "0");
    const urlParams = new URLSearchParams(location.search);
    const spaceid = urlParams.get("spaceid") || (urlParams.has("space") ? localStorage.getItem("spaceid") : "");
    const upaceid = urlParams.get("upaceid") || (urlParams.has("upace") ? localStorage.getItem("upaceid") : "");
    return { token, differ, spaceid, upaceid };
  }

  function canonicalString(obj) {
    return Object.keys(obj)
      .sort()
      .map((k) => {
        const v = obj[k];
        const s = v !== null && typeof v === "object" ? JSON.stringify(v) : String(v);
        return `${k}=${s}`;
      })
      .join("&");
  }

  async function portalPost(path, data = {}, explicitKey = null) {
    const ctx = getAuthContext();
    if (!ctx.token) throw new Error("当前页面未检测到登录态（localStorage.user 为空），请先登录学校平台。");
    const payload = {};
    for (const [k, v] of Object.entries(data)) {
      if (v === undefined || v === null) continue;
      payload[k] = typeof v === "object" ? JSON.stringify(v) : v;
    }
    if (ctx.spaceid && !payload.spaceid) payload.spaceid = ctx.spaceid;
    if (ctx.upaceid && !payload.upaceid) payload.upaceid = ctx.upaceid;
    const hashkey = explicitKey || String(Date.now() - ctx.differ);
    payload.accesstoken = ctx.token;
    payload.hashkey = hashkey;
    payload.hashcode = await hmacSha1Hex(canonicalString(payload), hashkey);

    const body = new URLSearchParams();
    for (const [k, v] of Object.entries(payload)) body.append(k, String(v));

    const resp = await fetch(path, {
      method: "POST",
      credentials: "include",
      headers: {
        "Content-Type": "application/x-www-form-urlencoded",
        Accept: "application/json, text/plain, */*",
      },
      body: body.toString(),
    });
    return resp.json();
  }

  async function portalGet(path, data = {}, hashkey) {
    const ctx = getAuthContext();
    const payload = {};
    for (const [k, v] of Object.entries(data)) {
      if (v === undefined || v === null) continue;
      payload[k] = typeof v === "object" ? JSON.stringify(v) : v;
    }
    if (ctx.spaceid && !payload.spaceid) payload.spaceid = ctx.spaceid;
    if (ctx.upaceid && !payload.upaceid) payload.upaceid = ctx.upaceid;
    payload.accesstoken = ctx.token;
    payload.hashkey = hashkey;
    payload.hashcode = await hmacSha1Hex(canonicalString(payload), hashkey);

    const qs = new URLSearchParams();
    for (const [k, v] of Object.entries(payload)) qs.append(k, String(v));
    const resp = await fetch(`${path}?${qs.toString()}`, {
      method: "GET",
      credentials: "include",
      headers: { Accept: "application/json, text/plain, */*" },
    });
    return resp.json();
  }

  // ==================== Parsing Portal Responses ====================
  function walkWidgets(obj, out) {
    if (Array.isArray(obj)) {
      obj.forEach((x) => walkWidgets(x, out));
    } else if (obj && typeof obj === "object") {
      if (obj.appid && ("inquire" in obj || "rulerData" in obj || "appenField" in obj)) {
        out.push({
          name: String(obj.name || obj.title || obj.label || `模块 ${obj.appid}`),
          appid: obj.appid,
          inquire: obj.inquire ?? 0,
          rulerData: obj.rulerData || {},
          appenField: obj.appenField || {},
        });
      }
      Object.values(obj).forEach((v) => {
        if (v && typeof v === "object") walkWidgets(v, out);
      });
    }
  }

  function extractAttachments(obj, out) {
    if (Array.isArray(obj)) {
      obj.forEach((x) => extractAttachments(x, out));
    } else if (obj && typeof obj === "object") {
      const ref = obj.response || obj.url || obj.path;
      if (typeof ref === "string" && ref.includes("userfiles/")) {
        const rel = ref.slice(ref.indexOf("userfiles/")).split("?")[0];
        const base = decodeURIComponent(rel.split("/").pop() || "");
        const m = base.match(/^\d+-(.+)$/);
        const name = m ? m[1] : base;
        out.push({
          name,
          path: "/" + rel.replace(/^\/+/, ""),
          is_excel: /\.(xls|xlsx)$/i.test(name),
        });
      }
      Object.values(obj).forEach((v) => {
        if (v && typeof v === "object") extractAttachments(v, out);
      });
    } else if (typeof obj === "string" && obj.includes("userfiles/")) {
      const re = /userfiles\/[^\s"'<>?]+/g;
      let m;
      while ((m = re.exec(obj)) !== null) {
        const rel = m[0];
        const base = decodeURIComponent(rel.split("/").pop() || "");
        const m2 = base.match(/^\d+-(.+)$/);
        const name = m2 ? m2[1] : base;
        out.push({
          name,
          path: "/" + rel.replace(/^\/+/, ""),
          is_excel: /\.(xls|xlsx)$/i.test(name),
        });
      }
    }
  }

  function classifyNotice(title, atts) {
    const joined = title + " " + atts.map((a) => a.name).join(" ");
    if (joined.includes("监考")) return "invigilation";
    if (title.includes("调整") && (title.includes("课表") || title.includes("课程"))) return "temp_adjustment";
    if ((joined.includes("课程") || joined.includes("课表") || joined.includes("作息")) && !title.includes("调整")) {
      return "timetable_or_bell";
    }
    return "other";
  }

  function normalizeNoticeItem(item, widget) {
    const approving = item.approving || {};
    let formdata = {};
    try {
      formdata = typeof approving.formdata === "string" ? JSON.parse(approving.formdata) : (approving.formdata || {});
    } catch {}

    let title = "";
    if (widget && widget.appenField && widget.appenField.title && widget.appenField.type) {
      const v = formdata[`${widget.appenField.title}_${widget.appenField.type}`];
      if (typeof v === "string" && v.trim()) title = v.trim();
    }
    if (!title) {
      for (const [k, v] of Object.entries(formdata)) {
        if ((k.includes("标题") || k.includes("名称") || k.includes("主题")) && typeof v === "string" && v.trim()) {
          title = v.trim();
          break;
        }
      }
    }
    if (!title) title = String(item.title || item.name || item.appname || "未命名通知");

    let author = String(approving.realname || item.realname || item.username || item.creater || "");
    if (!author) {
      for (const [k, v] of Object.entries(formdata)) {
        if ((k.includes("发布人") || k.includes("发起人") || k.includes("老师")) && typeof v === "string" && v.trim()) {
          author = v.trim();
          break;
        }
      }
    }

    const ctime = String(approving.ctime || item.ctime || "");
    const rawAtts = [];
    extractAttachments(formdata, rawAtts);
    const seen = new Set();
    const attachments = rawAtts.filter((a) => {
      if (seen.has(a.path)) return false;
      seen.add(a.path);
      return true;
    });

    return {
      id: item.approvingId || approving.id || `${title}-${ctime}`,
      title,
      author,
      author_campus: KEY_PUBLISHERS[author] || "",
      ctime,
      category: classifyNotice(title, attachments),
      attachments,
    };
  }

  // ==================== Bridge State ====================
  const bridgeState = {
    widgets: [],
    selectedWidget: null,
    notices: [],
    importedFiles: new Set(),
    filterMode: "relevant",
    keyword: "",
    hubOnline: false,
  };

  async function refreshImportedFiles() {
    try {
      const r = await fetch(`${HUB_ORIGIN}/api/sources`);
      if (!r.ok) throw new Error();
      const data = await r.json();
      const set = new Set();
      for (const grp of Object.values(data.sources || {})) {
        for (const item of grp || []) set.add(item.filename);
      }
      bridgeState.importedFiles = set;
      bridgeState.hubOnline = true;
    } catch {
      bridgeState.hubOnline = false;
    }
  }

  async function discoverWidgets() {
    const desksRes = await portalPost("/openapi/getuserdesks", {});
    if (desksRes.code !== 0) {
      throw new Error(`getuserdesks 失败 (code=${desksRes.code}): ${desksRes.msg || "请确认已登录"}`);
    }
    const d = desksRes.data || {};
    const deskIds = [];
    if (d.openrole === false) {
      deskIds.push("-1");
    } else {
      if (d.default !== undefined && d.default !== null && String(d.default) !== "-1") {
        deskIds.push(String(d.default));
      }
      for (const item of d.list || []) {
        if (item && item.customDeskId != null && !deskIds.includes(String(item.customDeskId))) {
          deskIds.push(String(item.customDeskId));
        }
      }
    }
    if (!deskIds.length) deskIds.push("-1");

    const found = [];
    for (const cid of deskIds.slice(0, 3)) {
      if (cid === "-1") {
        const r = await portalPost("/openapi/getcustomdesklist", { type: 0, curpage: 1, pagesize: 5, sence: 2 });
        if (r.code === 0) extractDeskJson(r.data, found);
      } else {
        const params = { type: 4, curpage: 1, pagesize: 1, customDeskId: cid, sence: 2 };
        const kr = await portalPost("/openapi/getcustomdeskkey", params);
        if (kr.code === 0 && kr.data) {
          const dr = await portalGet("/openapi/getcustomdesk", params, String(kr.data));
          if (dr.code === 0) extractDeskJson(dr.data, found);
        }
      }
    }

    const seen = new Set();
    const unique = found.filter((w) => {
      const k = `${w.appid}|${w.name}`;
      if (seen.has(k)) return false;
      seen.add(k);
      return true;
    });
    unique.sort((a, b) => {
      const score = (n) => (n.includes("最新通知") ? 0 : n.includes("通知") ? 1 : 2);
      return score(a.name) - score(b.name);
    });
    bridgeState.widgets = unique;
    if (!bridgeState.selectedWidget && unique.length) bridgeState.selectedWidget = unique[0];
    return unique;
  }

  function extractDeskJson(dataObj, found) {
    const arr = Array.isArray(dataObj) ? dataObj : dataObj ? [dataObj] : [];
    for (const desk of arr) {
      if (!desk || !desk.content) continue;
      try {
        const parsed = typeof desk.content === "string" ? JSON.parse(desk.content) : desk.content;
        walkWidgets(parsed, found);
      } catch {}
    }
  }

  async function fetchNoticesFromWidget(widget, keyword = "") {
    if (!widget) throw new Error("未发现通知模块，请在页面上点一下「最新通知」翻页或搜索，脚本会自动捕获。");
    const params = {
      curpage: 1,
      pagesize: 40,
      appid: widget.appid,
      inquire: widget.inquire ?? 0,
    };
    if (widget.rulerData && typeof widget.rulerData === "object") {
      if (widget.rulerData.fixorder) params.fixorder = widget.rulerData.fixorder;
    }
    if (keyword.trim()) params.key = keyword.trim();

    const res = await portalPost("/openapi/getcustomdata", params);
    if (res.code !== 0) {
      throw new Error(`getcustomdata 返回 code=${res.code}: ${res.msg || ""}`);
    }
    const items = (res.data || []).map((it) => normalizeNoticeItem(it, widget));
    mergeNotices(items);
    return { total: res.total ?? items.length, count: items.length };
  }

  function mergeNotices(items) {
    const byId = new Map(bridgeState.notices.map((n) => [String(n.id), n]));
    for (const n of items) byId.set(String(n.id), n);
    bridgeState.notices = Array.from(byId.values()).sort((a, b) =>
      String(b.ctime).localeCompare(String(a.ctime))
    );
  }

  async function importAttachmentToHub(att, btnEl) {
    const ctx = getAuthContext();
    if (!ctx.token) throw new Error("登录态失效");
    if (btnEl) {
      btnEl.disabled = true;
      btnEl.textContent = "下载中...";
    }
    const encodedPath = att.path
      .split("/")
      .map((seg) => encodeURIComponent(seg))
      .join("/");
    const dlUrl = `${encodedPath}?accesstoken=${encodeURIComponent(ctx.token)}`;
    const dlResp = await fetch(dlUrl, { credentials: "include" });
    if (!dlResp.ok) throw new Error(`平台附件下载失败 (${dlResp.status})`);
    const blob = await dlResp.blob();

    if (btnEl) btnEl.textContent = "入库中...";
    const fd = new FormData();
    fd.append("file", blob, att.name);
    fd.append("category", "auto");

    const upResp = await fetch(`${HUB_ORIGIN}/api/upload`, {
      method: "POST",
      body: fd,
    });
    const upData = await upResp.json().catch(() => ({}));
    if (!upResp.ok) throw new Error(upData.detail || `本地网站入库失败 (${upResp.status})`);

    bridgeState.importedFiles.add(upData.filename || att.name);
    if (btnEl) {
      btnEl.textContent = "已导入 ✓";
      btnEl.style.background = "#15803d";
    }
    return upData;
  }

  // ==================== Passive XHR Sniffer Fallback ====================
  if (!window.__xm6zXhrHooked) {
    window.__xm6zXhrHooked = true;
    const origOpen = XMLHttpRequest.prototype.open;
    const origSend = XMLHttpRequest.prototype.send;
    XMLHttpRequest.prototype.open = function (method, url) {
      this.__xm6zUrl = String(url || "");
      return origOpen.apply(this, arguments);
    };
    XMLHttpRequest.prototype.send = function (body) {
      const url = this.__xm6zUrl || "";
      if (url.includes("/openapi/getcustomdata") || url.includes("/openapi/getapproval")) {
        this.addEventListener("load", () => {
          try {
            const json = JSON.parse(this.responseText);
            if (json && json.code === 0 && Array.isArray(json.data)) {
              const items = json.data.map((it) => normalizeNoticeItem(it, bridgeState.selectedWidget));
              if (items.length) {
                mergeNotices(items);
                renderNoticeList();
                setStatus(`已自动捕获页面通知 ${items.length} 条`);
              }
            }
          } catch {}
        });
      }
      return origSend.apply(this, arguments);
    };
  }

  // ==================== Floating UI ====================
  const panel = document.createElement("div");
  panel.id = PANEL_ID;
  panel.style.cssText = [
    "position:fixed",
    "top:16px",
    "right:16px",
    "width:440px",
    "max-width:calc(100vw - 32px)",
    "max-height:calc(100vh - 32px)",
    "background:#ffffff",
    "border:1px solid #d5d1c5",
    "border-radius:14px",
    "box-shadow:0 16px 44px rgba(15,23,42,0.22)",
    "z-index:2147483647",
    "display:flex",
    "flex-direction:column",
    "font-family:'PingFang SC','Hiragino Sans GB',system-ui,sans-serif",
    "font-size:13px",
    "color:#1b2430",
    "overflow:hidden",
  ].join(";");

  panel.innerHTML = `
    <div style="background:linear-gradient(135deg,#1b3b5f,#0f766e);color:#fff;padding:12px 15px;display:flex;align-items:center;justify-content:space-between;gap:8px;">
      <div>
        <div style="font-weight:700;font-size:14.5px;">厦门六中 · 课表与监考同步助手</div>
        <div style="font-size:11px;opacity:0.86;">站内同源直连 · 自动携带登录 Cookie</div>
      </div>
      <div style="display:flex;gap:6px;align-items:center;">
        <a href="${HUB_ORIGIN}" target="_blank" style="color:#fff;background:rgba(255,255,255,0.18);padding:4px 9px;border-radius:6px;text-decoration:none;font-size:12px;">打开查询站 ↗</a>
        <button id="xm6z-close-btn" style="background:none;border:none;color:#fff;font-size:18px;cursor:pointer;line-height:1;padding:2px 6px;">×</button>
      </div>
    </div>
    <div style="padding:12px 14px;border-bottom:1px solid #e6e3da;background:#faf9f5;display:flex;flex-direction:column;gap:8px;">
      <div style="display:flex;gap:6px;">
        <input id="xm6z-kw" type="text" placeholder="关键词（如：监考、初中部、课程、吴晨强）" style="flex:1;height:34px;padding:0 10px;border:1px solid #cbd5e1;border-radius:8px;font-size:13px;outline:none;" />
        <button id="xm6z-fetch-btn" style="height:34px;padding:0 14px;border:none;border-radius:8px;background:#1b3b5f;color:#fff;font-weight:600;cursor:pointer;white-space:nowrap;">拉取通知</button>
      </div>
      <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
        <select id="xm6z-widget-sel" style="flex:1;height:30px;padding:0 8px;border:1px solid #cbd5e1;border-radius:7px;font-size:12px;background:#fff;"></select>
        <select id="xm6z-filter-sel" style="height:30px;padding:0 8px;border:1px solid #cbd5e1;border-radius:7px;font-size:12px;background:#fff;">
          <option value="relevant">监考表 + 主课表（过滤临时调课）</option>
          <option value="invigilation">仅监考表</option>
          <option value="timetable">仅主课表/作息表</option>
          <option value="all">全部通知</option>
        </select>
      </div>
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
        <span id="xm6z-status" style="font-size:12px;color:#475569;">正在连接本地服务与学校门户...</span>
        <button id="xm6z-import-all-btn" style="display:none;padding:4px 10px;border:none;border-radius:7px;background:#0f766e;color:#fff;font-size:12px;font-weight:600;cursor:pointer;">一键导入全部新文件</button>
      </div>
    </div>
    <div id="xm6z-list" style="padding:10px 14px;overflow-y:auto;flex:1;display:flex;flex-direction:column;gap:9px;background:#f6f5f0;"></div>
  `;

  document.body.appendChild(panel);

  const statusEl = panel.querySelector("#xm6z-status");
  const listEl = panel.querySelector("#xm6z-list");
  const kwInput = panel.querySelector("#xm6z-kw");
  const widgetSel = panel.querySelector("#xm6z-widget-sel");
  const filterSel = panel.querySelector("#xm6z-filter-sel");
  const fetchBtn = panel.querySelector("#xm6z-fetch-btn");
  const importAllBtn = panel.querySelector("#xm6z-import-all-btn");

  function setStatus(msg, isErr = false) {
    statusEl.textContent = msg;
    statusEl.style.color = isErr ? "#b91c1c" : "#475569";
  }

  function esc(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function getVisibleNotices() {
    const fm = bridgeState.filterMode;
    return bridgeState.notices.filter((n) => {
      if (fm === "relevant") return n.category === "invigilation" || n.category === "timetable_or_bell";
      if (fm === "invigilation") return n.category === "invigilation";
      if (fm === "timetable") return n.category === "timetable_or_bell";
      return true;
    });
  }

  function renderNoticeList() {
    const items = getVisibleNotices();
    const newExcelAtts = [];
    for (const n of items) {
      for (const a of n.attachments) {
        if (a.is_excel && !bridgeState.importedFiles.has(a.name)) {
          newExcelAtts.push(a);
        }
      }
    }
    importAllBtn.style.display = newExcelAtts.length > 0 && bridgeState.hubOnline ? "inline-block" : "none";
    importAllBtn.textContent = `一键导入全部新文件 (${newExcelAtts.length})`;

    if (!items.length) {
      listEl.innerHTML = `<div style="text-align:center;padding:24px 10px;color:#64748b;font-size:12.5px;">
        当前筛选下暂无匹配通知。<br/>你可以清空关键词、切换为「全部通知」，或直接在学校页面翻页/搜索触发自动捕获。
      </div>`;
      return;
    }

    listEl.innerHTML = items
      .map((n) => {
        const badge =
          n.category === "invigilation"
            ? `<span style="background:#fef3c7;color:#92400e;padding:1px 7px;border-radius:5px;font-size:11px;font-weight:600;">监考表</span>`
            : n.category === "timetable_or_bell"
            ? `<span style="background:#eaf0f7;color:#1b3b5f;padding:1px 7px;border-radius:5px;font-size:11px;font-weight:600;">主课表/作息表</span>`
            : n.category === "temp_adjustment"
            ? `<span style="background:#e2e8f0;color:#475569;padding:1px 7px;border-radius:5px;font-size:11px;">临时调课</span>`
            : `<span style="background:#e2e8f0;color:#475569;padding:1px 7px;border-radius:5px;font-size:11px;">通知</span>`;

        const attsHtml = n.attachments.length
          ? n.attachments
              .map((a) => {
                const imported = bridgeState.importedFiles.has(a.name);
                let actionHtml = `<span style="font-size:11px;color:#94a3b8;">非Excel</span>`;
                if (a.is_excel) {
                  if (imported) {
                    actionHtml = `<button class="xm6z-imp-btn" data-path="${esc(a.path)}" data-name="${esc(a.name)}" style="padding:3px 9px;border:1px solid #bbf7d0;border-radius:6px;background:#dcfce7;color:#15803d;font-size:11.5px;font-weight:600;cursor:pointer;">已导入 · 重导</button>`;
                  } else {
                    actionHtml = `<button class="xm6z-imp-btn" data-path="${esc(a.path)}" data-name="${esc(a.name)}" style="padding:3px 9px;border:none;border-radius:6px;background:#1b3b5f;color:#fff;font-size:11.5px;font-weight:600;cursor:pointer;">🆕 一键导入</button>`;
                  }
                }
                return `
                  <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;background:#fff;border:1px solid #e6e3da;border-radius:7px;padding:6px 8px;margin-top:5px;">
                    <span style="word-break:break-all;font-size:12px;">📎 ${esc(a.name)}</span>
                    ${actionHtml}
                  </div>
                `;
              })
              .join("")
          : `<div style="font-size:11.5px;color:#94a3b8;margin-top:4px;">无 Excel 附件</div>`;

        return `
          <div style="background:#ffffff;border:1px solid #e6e3da;border-radius:10px;padding:10px 12px;">
            <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:6px;">
              <div style="font-weight:600;font-size:13px;line-height:1.4;">${esc(n.title)}</div>
              ${badge}
            </div>
            <div style="font-size:11.5px;color:#64748b;margin-top:3px;">
              ${esc(n.author || "未知")}${n.author_campus ? `（${esc(n.author_campus)}）` : ""} · ${esc(n.ctime)}
            </div>
            ${attsHtml}
          </div>
        `;
      })
      .join("");

    listEl.querySelectorAll(".xm6z-imp-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          const res = await importAttachmentToHub(
            { path: btn.dataset.path, name: btn.dataset.name, is_excel: true },
            btn
          );
          setStatus(`✅ 已导入 ${res.filename}（共 ${res.teacher_count} 位教师，${res.exam_count} 场考试）`);
        } catch (err) {
          btn.disabled = false;
          btn.textContent = "重试导入";
          setStatus(`导入失败：${err.message}`, true);
        }
      });
    });
  }

  // Events
  panel.querySelector("#xm6z-close-btn").addEventListener("click", () => {
    panel.style.display = "none";
  });

  filterSel.addEventListener("change", () => {
    bridgeState.filterMode = filterSel.value;
    renderNoticeList();
  });

  widgetSel.addEventListener("change", async () => {
    bridgeState.selectedWidget = bridgeState.widgets[Number(widgetSel.value)] || null;
    await doFetch();
  });

  fetchBtn.addEventListener("click", doFetch);
  kwInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") doFetch();
  });

  importAllBtn.addEventListener("click", async () => {
    const items = getVisibleNotices();
    const pending = [];
    for (const n of items) {
      for (const a of n.attachments) {
        if (a.is_excel && !bridgeState.importedFiles.has(a.name)) pending.push(a);
      }
    }
    importAllBtn.disabled = true;
    let ok = 0;
    for (const a of pending) {
      setStatus(`正在批量导入 (${ok + 1}/${pending.length})：${a.name}...`);
      try {
        await importAttachmentToHub(a, null);
        ok++;
      } catch (err) {
        setStatus(`批量导入中断 (${a.name})：${err.message}`, true);
        importAllBtn.disabled = false;
        renderNoticeList();
        return;
      }
    }
    importAllBtn.disabled = false;
    setStatus(`✅ 批量导入完成！共新增 ${ok} 份表格，查询网站已实时更新。`);
    renderNoticeList();
  });

  async function doFetch() {
    fetchBtn.disabled = true;
    setStatus("正在拉取学校平台通知...");
    try {
      await refreshImportedFiles();
      if (!bridgeState.hubOnline) {
        setStatus("⚠️ 本地查询网站 (127.0.0.1:8060) 未启动，请先运行 ./start.sh", true);
      }
      if (!bridgeState.widgets.length) {
        await discoverWidgets();
        widgetSel.innerHTML = bridgeState.widgets
          .map((w, i) => `<option value="${i}">${esc(w.name)} (appid:${esc(w.appid)})</option>`)
          .join("");
      }
      bridgeState.notices = [];
      const r = await fetchNoticesFromWidget(bridgeState.selectedWidget, kwInput.value);
      setStatus(
        `${bridgeState.hubOnline ? "✅ 已连本地站" : "⚠️ 本地站离线"} · 拉取到 ${r.count} 条（总计 ${r.total} 条）`
      );
      renderNoticeList();
    } catch (err) {
      setStatus(err.message, true);
      renderNoticeList();
    } finally {
      fetchBtn.disabled = false;
    }
  }

  // Kick off immediately!
  doFetch();
})();
