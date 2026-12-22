/* 厦门六中 · 教师课表与监考查询系统 Frontend App */

const state = {
  overview: null,
  activeView: "teacher",
  campusFilter: "全部",
  searchQuery: "",
  currentTeacher: null,
  weekMode: "all",       // all | odd | even
  invigFilter: "all",    // all | upcoming
  showHomeroom: true,
  examCampusFilter: "全部",
  selectedExam: null,
  allClasses: [],
  pinnedTeacher: localStorage.getItem("xm6z_pinned_teacher") || "",
};
window.state = state;

const DAYS = [
  { num: 1, label: "星期一" },
  { num: 2, label: "星期二" },
  { num: 3, label: "星期三" },
  { num: 4, label: "星期四" },
  { num: 5, label: "星期五" },
];

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function showToast(msg, duration = 2600) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => el.classList.add("hidden"), duration);
}

function campusClass(campus) {
  if (campus.includes("东渡")) return "campus-dongdu";
  if (campus.includes("同安")) return "campus-tongan";
  return "campus-junior";
}

function subjectClass(subj) {
  const s = String(subj || "");
  if (s.includes("语文") || s === "语" || s.includes("影评")) return "subj-yw";
  if (s.includes("数学") || s === "数" || s.includes("几何")) return "subj-sx";
  if (s.includes("英语") || s === "英" || s.includes("听说")) return "subj-yy";
  if (s.includes("物理") || s === "物") return "subj-wl";
  if (s.includes("化学") || s === "化") return "subj-hx";
  if (s.includes("生物") || s === "生") return "subj-sw";
  if (s.includes("政治") || s.includes("道法") || s === "政") return "subj-zz";
  if (s.includes("历史") || s === "历") return "subj-ls";
  if (s.includes("地理") || s === "地") return "subj-dl";
  if (s.includes("体育") || s === "体") return "subj-pe";
  if (s.includes("音乐") || s.includes("音鉴") || s.includes("美术") || s.includes("艺") || s.includes("心理")) return "subj-art";
  if (s.includes("班会")) return "subj-hr";
  return "subj-tech";
}

function roleClass(role) {
  if (role === "监考") return "role-invig";
  if (role.includes("机动")) return "role-standby";
  if (role.includes("主考") || role.includes("巡考")) return "role-chief";
  return "role-leader";
}

function getTodayIso() {
  return state.overview?.today || new Date().toISOString().slice(0, 10);
}

function daysDiff(targetIso, baseIso) {
  if (!targetIso || !baseIso) return null;
  const t = new Date(targetIso + "T00:00:00");
  const b = new Date(baseIso + "T00:00:00");
  return Math.round((t - b) / 86400000);
}

async function apiGet(url) {
  const r = await fetch(url);
  if (!r.ok) {
    const err = await r.json().catch(() => ({}));
    throw new Error(err.detail || `请求失败 (${r.status})`);
  }
  return r.json();
}

async function apiPost(url, body) {
  const r = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!r.ok) {
    const err = await r.json().catch(() => ({}));
    throw new Error(err.detail || `请求失败 (${r.status})`);
  }
  return r.json();
}

// ==================== INITIALIZATION ====================

async function init() {
  bindGlobalEvents();
  updatePinnedButton();
  initBookmarkletOrigin();
  await loadOverview();
  await loadTeacherList();
  await loadQuickChips();
  await loadExamsOverview();
  await loadClassesIndex();
  await loadPortalSession();
  await loadAutoSyncStatus();
  connectSyncEventStream();
  renderSourcesPanel();

  // Check URL hash or pinned teacher
  const params = new URLSearchParams(window.location.search);
  const qTeacher = params.get("teacher");
  if (qTeacher) {
    openTeacherDetail(qTeacher);
  }
}

function initBookmarkletOrigin() {
  const origin = window.location.origin;
  const loader = `(()=>{window.__XM6Z_HUB__='${origin}';const s=document.createElement('script');s.src='${origin}/static/portal-sync-bridge.js?t='+Date.now();document.body.appendChild(s)})()`;
  const link = document.getElementById("bookmarkletLink");
  const code = document.getElementById("bridgeLoaderSnippet");
  if (link) link.href = `javascript:${loader}`;
  if (code) code.textContent = loader;
}

async function loadQuickChips() {
  const bar = document.getElementById("quickBar");
  if (!bar) return;
  try {
    const data = await apiGet("/api/teachers?limit=6");
    if (!data.items || !data.items.length) {
      bar.innerHTML = `<span class="quick-label">暂无课表数据：请前往右上角「平台同步与导入」登录学校平台或上传 Excel 表格。</span>`;
      return;
    }
    bar.innerHTML =
      `<span class="quick-label">快速查看：</span>` +
      data.items
        .slice(0, 6)
        .map((t) => {
          const c = (t.campuses[0] || "").replace("校区", "");
          const s = t.subjects[0] || "";
          const badge = t.upcoming_invigilation_count > 0 ? "·近期监考" : "";
          return `<button class="quick-chip" data-teacher="${esc(t.name)}">${esc(t.name)} <small>${esc([c, s].filter(Boolean).join("·"))}${badge}</small></button>`;
        })
        .join("");
    bar.querySelectorAll(".quick-chip").forEach((chip) => {
      chip.addEventListener("click", () => openTeacherDetail(chip.dataset.teacher));
    });
  } catch {}
}

function bindGlobalEvents() {
  // Navigation tabs
  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });

  document.getElementById("brandHome").addEventListener("click", () => {
    switchView("teacher");
    showTeacherList();
  });

  // Pinned teacher shortcut
  document.getElementById("pinnedTeacherBtn").addEventListener("click", () => {
    if (state.pinnedTeacher) {
      switchView("teacher");
      openTeacherDetail(state.pinnedTeacher);
    }
  });

  // Teacher search input
  const searchInput = document.getElementById("teacherSearchInput");
  const clearBtn = document.getElementById("searchClearBtn");
  let debounceTimer;
  searchInput.addEventListener("input", () => {
    state.searchQuery = searchInput.value.trim();
    clearBtn.classList.toggle("hidden", !state.searchQuery);
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(() => {
      showTeacherList();
      loadTeacherList();
    }, 120);
  });
  searchInput.addEventListener("keydown", async (e) => {
    if (e.key === "Enter" && state.searchQuery) {
      const data = await apiGet(`/api/teachers?q=${encodeURIComponent(state.searchQuery)}&campus=${encodeURIComponent(state.campusFilter)}&limit=10`);
      if (data.items.length === 1 || (data.items[0] && data.items[0].name === state.searchQuery)) {
        openTeacherDetail(data.items[0].name);
      }
    }
  });
  clearBtn.addEventListener("click", () => {
    searchInput.value = "";
    state.searchQuery = "";
    clearBtn.classList.add("hidden");
    showTeacherList();
    loadTeacherList();
    searchInput.focus();
  });

  // Campus filter chips (teacher view)
  document.querySelectorAll("#teacherCampusFilter .chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      document.querySelectorAll("#teacherCampusFilter .chip").forEach((c) => c.classList.remove("active"));
      chip.classList.add("active");
      state.campusFilter = chip.dataset.campus;
      showTeacherList();
      loadTeacherList();
    });
  });

  // Quick demo chips
  document.querySelectorAll(".quick-chip").forEach((chip) => {
    chip.addEventListener("click", () => openTeacherDetail(chip.dataset.teacher));
  });

  // Teacher detail controls
  document.getElementById("backToListBtn").addEventListener("click", showTeacherList);
  document.getElementById("printScheduleBtn").addEventListener("click", () => window.print());
  document.getElementById("pinCurrentTeacherBtn").addEventListener("click", () => {
    if (!state.currentTeacher) return;
    const name = state.currentTeacher.name;
    if (state.pinnedTeacher === name) {
      state.pinnedTeacher = "";
      localStorage.removeItem("xm6z_pinned_teacher");
      showToast("已取消我的课表置顶");
    } else {
      state.pinnedTeacher = name;
      localStorage.setItem("xm6z_pinned_teacher", name);
      showToast(`已将「${name}」设为我的课表，右上角可一键直达`);
    }
    updatePinnedButton();
    updateDetailPinButton();
  });

  // Week mode segmented control
  document.querySelectorAll("#weekModeControl .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#weekModeControl .seg-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.weekMode = btn.dataset.week;
      if (state.currentTeacher) renderTeacherTimetable(state.currentTeacher);
    });
  });

  document.getElementById("showHomeroomCheck").addEventListener("change", (e) => {
    state.showHomeroom = e.target.checked;
    if (state.currentTeacher) renderTeacherTimetable(state.currentTeacher);
  });

  // Invigilation filter control
  document.querySelectorAll("#invigFilterControl .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#invigFilterControl .seg-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.invigFilter = btn.dataset.invigFilter;
      if (state.currentTeacher) renderTeacherInvigilations(state.currentTeacher);
    });
  });

  // Exam overview campus filter
  document.querySelectorAll("#examCampusFilter .chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      document.querySelectorAll("#examCampusFilter .chip").forEach((c) => c.classList.remove("active"));
      chip.classList.add("active");
      state.examCampusFilter = chip.dataset.campus;
      loadExamsOverview();
    });
  });

  let examFilterTimer;
  document.getElementById("examRecordFilterInput").addEventListener("input", () => {
    clearTimeout(examFilterTimer);
    examFilterTimer = setTimeout(() => {
      if (state.selectedExam) loadExamDetailRecords(state.selectedExam);
    }, 150);
  });

  // Class view selects
  document.getElementById("classCampusSelect").addEventListener("change", populateClassGrades);
  document.getElementById("classGradeSelect").addEventListener("change", populateClassPicker);
  document.getElementById("classPickerSelect").addEventListener("change", loadSelectedClassGrid);

  // Platform sync events
  document.getElementById("topbarSyncPill").addEventListener("click", () => switchView("sync"));
  document.getElementById("portalLoginBtn").addEventListener("click", handlePortalLogin);
  document.getElementById("loginPassword").addEventListener("keydown", (e) => {
    if (e.key === "Enter") handlePortalLogin();
  });
  document.getElementById("portalLogoutBtn").addEventListener("click", handlePortalLogout);

  // Auto-sync controls
  document.getElementById("autoSyncEnabledCheck").addEventListener("change", saveAutoSyncConfig);
  document.getElementById("saveAutoSyncBtn").addEventListener("click", saveAutoSyncConfig);
  document.getElementById("runSyncNowBtn").addEventListener("click", handleRunSyncNow);
  document.getElementById("testWebhookBtn").addEventListener("click", handleTestWebhook);
  document.getElementById("enableDesktopNotifBtn").addEventListener("click", handleEnableDesktopNotif);

  document.getElementById("copyBridgeSnippetBtn").addEventListener("click", async () => {
    const code = document.getElementById("bridgeLoaderSnippet").textContent;
    try {
      await navigator.clipboard.writeText(code);
      showToast("已复制！去学校平台页面按 F12 控制台粘贴回车即可弹出同步浮窗");
    } catch {
      showToast("请手动选中上方代码复制");
    }
  });

  document.getElementById("fetchNoticesBtn").addEventListener("click", handleFetchPortalNotices);
  document.getElementById("portalKeywordInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter") handleFetchPortalNotices();
  });
  document.getElementById("importAllNewBtn").addEventListener("click", handleImportAllNew);

  // Drag & drop Excel upload
  const dz = document.getElementById("excelDropzone");
  const fi = document.getElementById("excelFileInput");
  dz.addEventListener("click", () => fi.click());
  dz.addEventListener("dragover", (e) => { e.preventDefault(); dz.classList.add("dragover"); });
  dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
  dz.addEventListener("drop", (e) => {
    e.preventDefault();
    dz.classList.remove("dragover");
    if (e.dataTransfer.files.length) handleExcelUpload(e.dataTransfer.files);
  });
  fi.addEventListener("change", () => {
    if (fi.files.length) handleExcelUpload(fi.files);
    fi.value = "";
  });
}

function switchView(viewName) {
  state.activeView = viewName;
  document.querySelectorAll(".nav-tab").forEach((t) => {
    t.classList.toggle("active", t.dataset.view === viewName);
  });
  document.querySelectorAll(".view").forEach((v) => {
    v.classList.toggle("active", v.id === `view-${viewName}`);
  });
}
window.switchView = switchView;

function updatePinnedButton() {
  const btn = document.getElementById("pinnedTeacherBtn");
  const lbl = document.getElementById("pinnedTeacherLabel");
  if (state.pinnedTeacher) {
    lbl.textContent = `${state.pinnedTeacher} · 我的课表`;
    btn.classList.remove("hidden");
  } else {
    btn.classList.add("hidden");
  }
}

function updateDetailPinButton() {
  const btn = document.getElementById("pinCurrentTeacherBtn");
  if (!state.currentTeacher) return;
  const isPinned = state.pinnedTeacher === state.currentTeacher.name;
  btn.textContent = isPinned ? "★ 已设为我的课表" : "☆ 设为我的课表";
  btn.classList.toggle("pinned-active", isPinned);
}

// ==================== DATA LOADERS ====================

async function loadOverview() {
  window.openTeacherDetail = openTeacherDetail;
  const data = await apiGet("/api/overview");
  state.overview = data;
  document.getElementById("statTeachers").textContent = data.teacher_count;
  document.getElementById("statClasses").textContent = data.class_count;
  document.getElementById("statUpcoming").textContent = data.upcoming_exam_count;
  document.getElementById("navExamBadge").textContent = data.exam_count;
}

async function loadTeacherList() {
  const params = new URLSearchParams({
    q: state.searchQuery,
    campus: state.campusFilter,
    limit: "60",
  });
  const data = await apiGet(`/api/teachers?${params}`);
  const grid = document.getElementById("teacherResultsGrid");
  const title = document.getElementById("teacherListTitle");
  const meta = document.getElementById("teacherListMeta");

  if (state.searchQuery) {
    title.textContent = `搜索“${state.searchQuery}”的结果`;
  } else {
    title.textContent = state.campusFilter === "全部" ? "全校教师（近期有监考优先展示）" : `${state.campusFilter}教师`;
  }
  meta.textContent = `展示 ${data.items.length} 位教师`;

  if (!data.items.length) {
    grid.innerHTML = `<div class="empty-state" style="grid-column:1/-1">没有找到匹配“${esc(state.searchQuery)}”的教师，请检查姓名或切换校区。</div>`;
    return;
  }

  grid.innerHTML = data.items
    .map((t) => {
      const campusHtml = t.campuses
        .map((c) => `<span class="tc-campus ${campusClass(c)}">${esc(c.replace("校区", ""))}</span>`)
        .join(" ");
      const tags = [
        ...t.grades.map((g) => `<span class="mini-tag">${esc(g)}</span>`),
        ...t.subjects.map((s) => `<span class="mini-tag">${esc(s)}</span>`),
        ...t.homerooms.map((h) => `<span class="mini-tag mini-tag-hr">班主任·${esc(h)}</span>`),
      ].join("");

      const invBadge =
        t.upcoming_invigilation_count > 0
          ? `<span class="tc-upcoming">近期 ${t.upcoming_invigilation_count} 场监考</span>`
          : `<span>监考 ${t.invigilation_count} 场</span>`;

      return `
        <div class="teacher-card" data-name="${esc(t.name)}">
          <div class="tc-top">
            <span class="tc-name">${esc(t.name)}</span>
            <div>${campusHtml}</div>
          </div>
          <div class="tc-tags">${tags || '<span class="mini-tag">仅监考/考务记录</span>'}</div>
          <div class="tc-footer">
            <span>${t.has_timetable ? `周课时 ${t.weekly_periods} 节` : "无排课记录"}</span>
            ${invBadge}
          </div>
        </div>
      `;
    })
    .join("");

  grid.querySelectorAll(".teacher-card").forEach((card) => {
    card.addEventListener("click", () => openTeacherDetail(card.dataset.name));
  });
}

function showTeacherList() {
  document.getElementById("teacherListPanel").classList.remove("hidden");
  document.getElementById("teacherDetailPanel").classList.add("hidden");
  state.currentTeacher = null;
}

async function openTeacherDetail(name) {
  try {
    const t = await apiGet(`/api/teacher/${encodeURIComponent(name)}`);
    state.currentTeacher = t;
    document.getElementById("teacherListPanel").classList.add("hidden");
    document.getElementById("teacherDetailPanel").classList.remove("hidden");

    // Update ICS link & pin button
    document.getElementById("exportIcsBtn").href = `/api/teacher/${encodeURIComponent(t.name)}/invigilations.ics`;
    document.getElementById("exportIcsBtn").classList.toggle("hidden", t.invigilation_count === 0);
    updateDetailPinButton();

    renderTeacherProfile(t);
    renderTeacherInvigilations(t);
    renderTeacherTimetable(t);
    window.scrollTo({ top: 0, behavior: "smooth" });
  } catch (err) {
    showToast(err.message);
  }
}

function renderTeacherProfile(t) {
  const today = getTodayIso();
  const upcomingCount = t.invigilations.filter((r) => (r.date || "") >= today).length;
  const campusPills = t.campuses.map((c) => `<span class="profile-pill">${esc(c)}</span>`).join("");
  const hrPills = t.homerooms.map((h) => `<span class="profile-pill profile-pill-gold">班主任 · ${esc(h.class_label)}</span>`).join("");
  const leaderPills = t.leaders.map((l) => `<span class="profile-pill profile-pill-gold">${esc(l)}</span>`).join("");

  const classesStr = t.classes.length ? t.classes.join("、") : "暂无任教班级记录";
  const subjStr = t.subjects.length ? t.subjects.join(" / ") : "考务/监考教师";
  const phonePill = t.contact?.phone
    ? `<span class="profile-pill" style="cursor:pointer" onclick="window.openTeacherContactModal && window.openTeacherContactModal('${esc(t.name)}')">📞 ${esc(t.contact.phone)}</span>`
    : "";

  document.getElementById("teacherProfileCard").innerHTML = `
    <div>
      <div class="profile-name-row">
        <h2 class="profile-name">${esc(t.name)}</h2>
        ${campusPills}
        ${hrPills}
        ${leaderPills}
        ${phonePill}
      </div>
      <div class="profile-meta">
        <span><strong>任教学科：</strong>${esc(subjStr)}</span>
        <span><strong>任教班级：</strong>${esc(classesStr)}</span>
      </div>
    </div>
    <div class="profile-kpis">
      <div class="kpi-box">
        <div class="kpi-val">${t.weekly_periods}</div>
        <div class="kpi-lbl">周课时</div>
      </div>
      <div class="kpi-box">
        <div class="kpi-val">${upcomingCount}</div>
        <div class="kpi-lbl">近期监考</div>
      </div>
      <div class="kpi-box">
        <div class="kpi-val">${t.invigilation_count}</div>
        <div class="kpi-lbl">学期总监考</div>
      </div>
    </div>
  `;
}

function renderTeacherInvigilations(t) {
  const today = getTodayIso();
  const all = t.invigilations || [];
  const upcoming = all.filter((r) => (r.date || "") >= today);
  const list = state.invigFilter === "upcoming" ? upcoming : all;

  document.getElementById("invigSubtext").textContent =
    all.length === 0
      ? "当前已导入的监考表中暂无该老师的监考或考务记录。"
      : `共查到 ${all.length} 场记录（其中 ${upcoming.length} 场为今日及之后），已自动核对常规周课表时间冲突。`;

  const container = document.getElementById("invigilationList");
  if (!list.length) {
    container.innerHTML = `<div class="empty-state">${
      state.invigFilter === "upcoming" ? "近期暂无待执行的监考任务，可切换“全部记录”查看历史期中/月考记录。" : "暂无监考记录。"
    }</div>`;
    return;
  }

  // Sort upcoming first (ascending), then past (descending)
  const sorted = [...list].sort((a, b) => {
    const aUp = (a.date || "") >= today ? 0 : 1;
    const bUp = (b.date || "") >= today ? 0 : 1;
    if (aUp !== bUp) return aUp - bUp;
    if (aUp === 0) return (a.date + a.start_time).localeCompare(b.date + b.start_time);
    return (b.date + b.start_time).localeCompare(a.date + a.start_time);
  });

  container.innerHTML = sorted
    .map((r) => {
      const diff = daysDiff(r.date, today);
      let cardCls = "past";
      let cdHtml = `<span class="invig-countdown cd-past">已结束</span>`;
      if (diff !== null && diff >= 0) {
        cardCls = "upcoming";
        if (diff === 0) cdHtml = `<span class="invig-countdown cd-today">今日监考</span>`;
        else if (diff === 1) cdHtml = `<span class="invig-countdown cd-soon">明天 · 1天后</span>`;
        else cdHtml = `<span class="invig-countdown cd-soon">${diff}天后</span>`;
      }

      const locText =
        r.role === "监考"
          ? `${r.room_no ? `第${r.room_no}考场 · ` : ""}${r.location}`
          : r.location;

      const conflictsHtml = (r.conflicts || [])
        .map((c) => {
          const wt = c.week_type === "odd" ? "单周" : c.week_type === "even" ? "双周" : "";
          const leadNote = c.severity === "lead_time" ? "（含提前领卷）" : "";
          if (!c.same_grade_exam) {
            return `<span class="conflict-pill conflict-cross">⚠ 跨年段撞课：第${c.period}节 ${esc(c.class_label)}${esc(c.subject)}${wt ? `(${wt})` : ""} ${esc(c.time_label)}${leadNote}，需提前调课</span>`;
          }
          return `<span class="conflict-pill conflict-same">ℹ 同年段原课：第${c.period}节 ${esc(c.class_label)}${esc(c.subject)}（考试停课）</span>`;
        })
        .join("");

      return `
        <div class="invig-card ${cardCls}">
          <div class="invig-date-col">
            <div class="invig-date-main">${esc(r.date_display || r.date)} <small style="font-weight:500;color:var(--ink-secondary)">${esc(r.weekday_label)}</small></div>
            <div class="invig-time">${esc(r.time_label)}</div>
            ${cdHtml}
          </div>
          <div class="invig-body">
            <div class="invig-top-line">
              <span class="role-badge ${roleClass(r.role)}">${esc(r.role)}</span>
              <span class="invig-subject">${esc(r.subject)}</span>
              <span class="invig-loc">${esc(locText)}</span>
              <span class="tc-campus ${campusClass(r.campus)}">${esc(r.campus)} ${esc(r.grade)}</span>
            </div>
            <div class="invig-exam-title">${esc(r.exam_title)}</div>
            ${conflictsHtml ? `<div class="conflict-box">${conflictsHtml}</div>` : ""}
            ${r.note ? `<div class="invig-note">📌 ${esc(r.note)}</div>` : ""}
          </div>
        </div>
      `;
    })
    .join("");
}

function getBellLabelForPeriod(t, period) {
  const campus = t.campuses[0];
  const grade = t.grades[0] || "";
  const campBells = t.bell_schedules?.[campus];
  if (!campBells) return "";
  let grp = "";
  if (campus === "初中部") grp = grade.includes("初三") ? "初三" : "初一初二";
  else grp = grade.includes("高三") ? "高三" : "高一高二";
  const gMap = campBells[grp];
  if (!gMap) return "";
  const mon = gMap["1"]?.[String(period)]?.label || "";
  const tue = gMap["2"]?.[String(period)]?.label || "";
  if (mon && tue && mon !== tue) {
    return `周一 ${mon}<br/>二至五 ${tue}`;
  }
  return mon || tue || "";
}

function renderTeacherTimetable(t) {
  const table = document.getElementById("teacherTimetableTable");
  const sub = document.getElementById("timetableSubtext");
  const satWrap = document.getElementById("saturdayScheduleWrap");

  const hasHomeroomSlot = (t.slots || []).some((s) => s.subject === "班会");
  document.getElementById("homeroomToggleWrap").classList.toggle("hidden", !hasHomeroomSlot);

  if (!t.slots || t.slots.length === 0) {
    sub.textContent = "该老师在主课程表中无排课记录（可能是行政/考务人员或外聘监考）。";
    table.innerHTML = `<tbody><tr><td class="empty-state">暂无周课表记录</td></tr></tbody>`;
    satWrap.classList.add("hidden");
    return;
  }

  const filtered = t.slots.filter((s) => {
    if (!state.showHomeroom && s.subject === "班会") return false;
    if (state.weekMode === "odd" && s.week_type === "even") return false;
    if (state.weekMode === "even" && s.week_type === "odd") return false;
    return true;
  });

  const isGrade12 = t.grades.some((g) => g.includes("高三"));
  const maxPeriod = Math.max(7, ...filtered.map((s) => s.period), isGrade12 ? 8 : 7);
  const afternoonStart = isGrade12 ? 6 : 5;

  const weekDesc =
    state.weekMode === "all"
      ? "显示全部课程（含单双周标记）"
      : state.weekMode === "odd"
      ? "当前仅显示单周课程"
      : "当前仅显示双周课程";
  sub.textContent = `${weekDesc} · 左侧时间已自动匹配${t.campuses[0] || ""}作息表，点击任意课程卡片可查看该班完整课表。`;

  // Index filtered slots by (day, period)
  const cellMap = {};
  for (const s of filtered) {
    const k = `${s.day}-${s.period}`;
    (cellMap[k] ||= []).push(s);
  }

  let html = `<thead><tr><th>节次 / 作息</th>${DAYS.map((d) => `<th>${d.label}</th>`).join("")}</tr></thead><tbody>`;
  for (let p = 1; p <= maxPeriod; p++) {
    const bellHtml = getBellLabelForPeriod(t, p);
    const dividerCls = p === afternoonStart ? "afternoon-divider" : "";
    html += `<tr class="${dividerCls}">`;
    html += `<td class="period-cell"><div class="period-num">第 ${p} 节</div><div class="period-time">${bellHtml}</div></td>`;

    for (const d of DAYS) {
      const items = cellMap[`${d.num}-${p}`] || [];
      if (!items.length) {
        html += `<td></td>`;
      } else {
        const cards = items
          .map((s) => {
            const wBadge =
              s.week_type === "odd"
                ? `<span class="slot-badge slot-odd">单周</span>`
                : s.week_type === "even"
                ? `<span class="slot-badge slot-even">双周</span>`
                : "";
            const noteHtml = s.note ? `<div class="slot-note">${esc(s.note)}</div>` : "";
            const singleClass = s.merged_classes ? s.merged_classes[0] : s.class_label;
            return `
              <div class="slot-card ${subjectClass(s.subject)}" data-campus="${esc(s.campus)}" data-class="${esc(singleClass)}" title="点击查看 ${esc(singleClass)} 课表">
                <div class="slot-class">${esc(s.class_label)}</div>
                <div class="slot-subj-row">
                  <span class="slot-subj">${esc(s.subject)}</span>
                  ${wBadge}
                </div>
                ${noteHtml}
              </div>
            `;
          })
          .join("");
        html += `<td><div class="slot-stack">${cards}</div></td>`;
      }
    }
    html += `</tr>`;
  }
  html += `</tbody>`;
  table.innerHTML = html;

  // Click a slot card -> jump to class timetable
  table.querySelectorAll(".slot-card").forEach((card) => {
    card.addEventListener("click", () => {
      jumpToClassView(card.dataset.campus, card.dataset.class);
    });
  });

  // Render Grade 12 Saturday A/B/C schedule if present
  const sat = t.saturday_slots || [];
  if (sat.length > 0) {
    const byGroup = {};
    for (const s of sat) {
      const g = s.saturday_group || "A";
      (byGroup[g] ||= { dates: s.saturday_dates || "", items: [] }).items.push(s);
    }
    const satCards = Object.keys(byGroup)
      .sort()
      .map((g) => {
        const grp = byGroup[g];
        const rows = grp.items
          .sort((a, b) => a.period - b.period)
          .map(
            (s) =>
              `<div style="display:flex;justify-content:space-between;padding:4px 0;border-top:1px solid #ece9e0;font-size:12.5px">
                <span><strong>第${s.period}节</strong> ${s.time_label ? `<small style="color:var(--ink-muted)">(${esc(s.time_label)})</small>` : ""}</span>
                <span>${esc(s.class_label)} · ${esc(s.subject)}</span>
              </div>`
          )
          .join("");
        return `
          <div class="sat-card">
            <div class="sat-head"><span class="sat-title">周六 ${esc(g)} 表</span><span class="mini-tag">${grp.items.length} 节</span></div>
            <div class="sat-dates">执行日期：${esc(grp.dates)}</div>
            ${rows}
          </div>
        `;
      })
      .join("");
    satWrap.innerHTML = `<h3 style="margin:0;font-size:15px">高三周六轮值课表（A / B / C 表）</h3><div class="sat-grid">${satCards}</div>`;
    satWrap.classList.remove("hidden");
  } else {
    satWrap.classList.add("hidden");
  }
}

// ==================== VIEW 2: EXAMS OVERVIEW ====================

async function loadExamsOverview() {
  const data = await apiGet(`/api/exams?campus=${encodeURIComponent(state.examCampusFilter)}`);
  const grid = document.getElementById("examCardsGrid");
  const today = getTodayIso();

  if (!data.items.length) {
    grid.innerHTML = `<div class="empty-state">暂无监考表数据</div>`;
    return;
  }

  grid.innerHTML = data.items
    .map((ex, idx) => {
      const isUp = (ex.dates || []).some((d) => d >= today);
      const dateSpan = ex.dates?.length ? `${ex.dates[0]} 至 ${ex.dates[ex.dates.length - 1]}` : "日期未知";
      const badge = isUp
        ? `<span class="invig-countdown cd-soon">即将进行</span>`
        : `<span class="invig-countdown cd-past">已归档</span>`;
      const isSel = state.selectedExam && state.selectedExam.title === ex.title && state.selectedExam.source_file === ex.source_file;
      return `
        <div class="exam-card ${isSel ? "selected" : ""}" data-idx="${idx}">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
            <span class="tc-campus ${campusClass(ex.campus)}">${esc(ex.campus)} ${esc(ex.grade)}</span>
            ${badge}
          </div>
          <div class="exam-card-title">${esc(ex.title)}</div>
          <div class="exam-card-meta">
            <span>📅 ${esc(dateSpan)}</span>
            <span>${ex.record_count} 条记录</span>
          </div>
        </div>
      `;
    })
    .join("");

  grid.querySelectorAll(".exam-card").forEach((card) => {
    card.addEventListener("click", () => {
      const ex = data.items[Number(card.dataset.idx)];
      state.selectedExam = ex;
      grid.querySelectorAll(".exam-card").forEach((c) => c.classList.remove("selected"));
      card.classList.add("selected");
      document.getElementById("examRecordFilterInput").value = "";
      loadExamDetailRecords(ex);
    });
  });

  // Auto-select first exam if none selected
  if (!state.selectedExam && data.items.length) {
    state.selectedExam = data.items[0];
    grid.querySelector(".exam-card")?.classList.add("selected");
    loadExamDetailRecords(data.items[0]);
  }
}

async function loadExamDetailRecords(ex) {
  const card = document.getElementById("examDetailCard");
  card.classList.remove("hidden");
  document.getElementById("examDetailTitle").textContent = ex.title;
  document.getElementById("examDetailNotes").textContent = ex.notes?.length ? ex.notes.join(" · ") : `来源文件：${ex.source_file}`;

  const q = document.getElementById("examRecordFilterInput").value.trim();
  const params = new URLSearchParams({ source_file: ex.source_file, exam_title: ex.title, q });
  const data = await apiGet(`/api/exam-records?${params}`);
  const tbody = document.getElementById("examDetailTbody");

  if (!data.items.length) {
    tbody.innerHTML = `<tr><td colspan="7" class="empty-state">没有匹配的监考记录</td></tr>`;
    return;
  }

  tbody.innerHTML = data.items
    .map(
      (r) => `
      <tr>
        <td>${esc(r.date_display)} ${esc(r.weekday_label)}</td>
        <td>${esc(r.time_label)}</td>
        <td><strong>${esc(r.subject)}</strong></td>
        <td><span class="role-badge ${roleClass(r.role)}">${esc(r.role)}</span></td>
        <td>${r.room_no ? `第${esc(r.room_no)}考场 · ` : ""}${esc(r.location)}</td>
        <td>${esc(r.track || "—")}</td>
        <td><span class="teacher-link" data-teacher="${esc(r.teacher)}">${esc(r.teacher)}</span></td>
      </tr>
    `
    )
    .join("");

  tbody.querySelectorAll(".teacher-link").forEach((el) => {
    el.addEventListener("click", () => {
      switchView("teacher");
      openTeacherDetail(el.dataset.teacher);
    });
  });
}

// ==================== VIEW 3: CLASS TIMETABLE ====================

async function loadClassesIndex() {
  const data = await apiGet("/api/classes");
  state.allClasses = data.items;
  populateClassGrades();
}

function populateClassGrades() {
  const campus = document.getElementById("classCampusSelect").value;
  const grades = [...new Set(state.allClasses.filter((c) => c.campus === campus).map((c) => c.grade))];
  const gradeSel = document.getElementById("classGradeSelect");
  gradeSel.innerHTML = grades.map((g) => `<option value="${esc(g)}">${esc(g)}</option>`).join("");
  populateClassPicker();
}

function populateClassPicker() {
  const campus = document.getElementById("classCampusSelect").value;
  const grade = document.getElementById("classGradeSelect").value;
  const classes = state.allClasses.filter((c) => c.campus === campus && c.grade === grade);
  const picker = document.getElementById("classPickerSelect");
  picker.innerHTML = classes
    .map((c) => `<option value="${esc(c.class_label)}">${esc(c.class_label)}${c.track ? ` (${esc(c.track)})` : ""}</option>`)
    .join("");
  loadSelectedClassGrid();
}

async function loadSelectedClassGrid() {
  const campus = document.getElementById("classCampusSelect").value;
  const classLabel = document.getElementById("classPickerSelect").value;
  if (!campus || !classLabel) return;
  const cg = await apiGet(`/api/class/${encodeURIComponent(campus)}/${encodeURIComponent(classLabel)}`);

  const hrHtml = cg.homeroom.length
    ? cg.homeroom.map((n) => `<span class="teacher-link" data-teacher="${esc(n)}">${esc(n)}</span>`).join("、")
    : "—";

  const metaBar = document.getElementById("classHeaderMeta");
  metaBar.innerHTML = `
    <span class="tc-campus ${campusClass(cg.campus)}">${esc(cg.campus)}</span>
    <strong>${esc(cg.class_label)}</strong>
    ${cg.track ? `<span class="mini-tag">${esc(cg.track)}</span>` : ""}
    <span>班主任：${hrHtml}</span>
    <span style="color:var(--ink-muted);margin-left:auto;font-size:12px">悬停教师姓名查看电话 · 点击弹出联系方式 / 编辑 / 查课表</span>
  `;
  metaBar.querySelectorAll(".teacher-link").forEach((el) => {
    el.addEventListener("click", () => {
      if (window.openTeacherContactModal) window.openTeacherContactModal(el.dataset.teacher);
      else { switchView("teacher"); openTeacherDetail(el.dataset.teacher); }
    });
  });

  const cellMap = {};
  let maxP = 7;
  for (const c of cg.cells) {
    cellMap[`${c.day}-${c.period}`] = c;
    if (c.period > maxP) maxP = c.period;
  }
  const afternoonStart = cg.grade.includes("高三") ? 6 : 5;
  const grp = cg.campus === "初中部" ? (cg.grade.includes("初三") ? "初三" : "初一初二") : (cg.grade.includes("高三") ? "高三" : "高一高二");
  const bellGrp = cg.bell_schedules?.[grp] || {};

  let html = `<thead><tr><th>节次 / 作息</th>${DAYS.map((d) => `<th>${d.label}</th>`).join("")}</tr></thead><tbody>`;
  for (let p = 1; p <= maxP; p++) {
    const monT = bellGrp["1"]?.[String(p)]?.label || "";
    const tueT = bellGrp["2"]?.[String(p)]?.label || "";
    const bellStr = monT && tueT && monT !== tueT ? `周一 ${monT}<br/>二至五 ${tueT}` : (monT || tueT);
    html += `<tr class="${p === afternoonStart ? "afternoon-divider" : ""}">`;
    html += `<td class="period-cell"><div class="period-num">第 ${p} 节</div><div class="period-time">${bellStr}</div></td>`;
    for (const d of DAYS) {
      const cell = cellMap[`${d.num}-${p}`];
      if (!cell) {
        html += `<td></td>`;
      } else {
        const tLinks = (cell.teachers || [])
          .map((tn) => `<span class="teacher-link slot-teacher" data-teacher="${esc(tn)}" style="font-size:11.5px;color:inherit">${esc(tn)}</span>`)
          .join(" / ");
        html += `<td><div class="slot-card ${subjectClass(cell.raw_token)}" style="cursor:default">
          <div class="slot-class">${esc(cell.raw_token)}</div>
          <div class="slot-note" style="opacity:0.95">${tLinks || ""}</div>
        </div></td>`;
      }
    }
    html += `</tr>`;
  }
  html += `</tbody>`;
  const tbl = document.getElementById("classTimetableTable");
  tbl.innerHTML = html;
  tbl.querySelectorAll(".teacher-link").forEach((el) => {
    el.addEventListener("click", (ev) => {
      ev.stopPropagation();
      if (window.openTeacherContactModal) window.openTeacherContactModal(el.dataset.teacher);
      else { switchView("teacher"); openTeacherDetail(el.dataset.teacher); }
    });
  });
}

function jumpToClassView(campus, classLabel) {
  switchView("classes");
  const target = state.allClasses.find((c) => c.campus === campus && c.class_label === classLabel);
  if (!target) return;
  document.getElementById("classCampusSelect").value = target.campus;
  populateClassGrades();
  document.getElementById("classGradeSelect").value = target.grade;
  populateClassPicker();
  document.getElementById("classPickerSelect").value = target.class_label;
  loadSelectedClassGrid();
}

// ==================== VIEW 4: PLATFORM SYNC & SOURCES ====================

let lastFetchedNotices = [];

async function loadPortalSession() {
  try {
    const s = await apiGet("/api/platform/session");
    renderPortalSessionUI(s);
  } catch {}
}

function renderPortalSessionUI(s) {
  const banner = document.getElementById("portalSessionBanner");
  const loginBox = document.getElementById("portalLoginBox");
  const queryBox = document.getElementById("portalQueryBox");
  if (s && s.logged_in) {
    document.getElementById("sessionUserName").textContent = `${s.realname || s.username}${s.school_name ? `（${s.school_name}）` : ""}`;
    document.getElementById("sessionMetaInfo").textContent = `登录时间：${s.logged_in_at || "刚刚"} · 已托管会话 Cookie（${s.cookie_count} 项）与 accesstoken`;
    banner.classList.remove("hidden");
    queryBox.classList.remove("hidden");
    loginBox.classList.add("hidden");
  } else {
    banner.classList.add("hidden");
    queryBox.classList.add("hidden");
    loginBox.classList.remove("hidden");
  }
}

async function handlePortalLogin() {
  const accounttype = Number(document.getElementById("loginAccountType").value);
  const username = document.getElementById("loginUsername").value.trim();
  const password = document.getElementById("loginPassword").value;
  const statusEl = document.getElementById("portalLoginStatus");
  const btn = document.getElementById("portalLoginBtn");

  if (!username || !password) {
    showToast("请输入学校平台账号和密码");
    return;
  }

  btn.disabled = true;
  btn.textContent = "SM2 加密登录中...";
  statusEl.textContent = "正在通过 SHA-1 + SM2 加密并建立学校平台会话...";

  try {
    const s = await apiPost("/api/platform/login", { username, password, accounttype });
    document.getElementById("loginPassword").value = "";
    renderPortalSessionUI(s);
    await loadAutoSyncStatus();
    showToast(`登录成功！欢迎 ${s.realname || s.username}，后台已开启自动实时监听`);
    await handleFetchPortalNotices();
  } catch (err) {
    statusEl.textContent = `登录失败：${err.message}`;
    showToast(err.message, 3600);
  } finally {
    btn.disabled = false;
    btn.textContent = "登录学校平台";
  }
}

async function handlePortalLogout() {
  await apiPost("/api/platform/logout", {});
  lastFetchedNotices = [];
  document.getElementById("portalNoticesResult").classList.add("hidden");
  document.getElementById("importAllNewBtn").classList.add("hidden");
  document.getElementById("portalLoginStatus").textContent = "已退出学校平台会话。";
  renderPortalSessionUI({ logged_in: false });
  await loadAutoSyncStatus();
  showToast("已退出学校平台登录");
}

// ==================== AUTO-SYNC & SSE REALTIME ====================

async function loadAutoSyncStatus() {
  try {
    const st = await apiGet("/api/sync/status");
    renderAutoSyncStatus(st);
  } catch {}
}

function renderAutoSyncStatus(st) {
  const cfg = st.config || {};
  const live = Boolean(cfg.enabled && st.session_logged_in);

  // Topbar pill
  const pill = document.getElementById("topbarSyncPill");
  const topDot = document.getElementById("topbarLiveDot");
  const topLbl = document.getElementById("topbarSyncLabel");
  pill.classList.toggle("live", live);
  topDot.className = "live-dot " + (live ? "on" : st.last_error ? "warn" : "");
  if (live) {
    const mins = Math.max(1, Math.round((cfg.interval_seconds || 300) / 60));
    topLbl.textContent = `自动监听中 (${mins}m)`;
  } else if (!st.session_logged_in) {
    topLbl.textContent = "未连平台";
  } else {
    topLbl.textContent = "监听已暂停";
  }

  // Sync panel controls
  const dot = document.getElementById("autoSyncDot");
  if (dot) dot.className = "live-dot " + (live ? "on" : st.last_error ? "warn" : "");

  const enabledChk = document.getElementById("autoSyncEnabledCheck");
  if (enabledChk) enabledChk.checked = Boolean(cfg.enabled);
  const intSel = document.getElementById("autoSyncIntervalSelect");
  if (intSel) intSel.value = String(cfg.interval_seconds || 300);
  const focusInp = document.getElementById("autoSyncFocusTeacher");
  if (focusInp && document.activeElement !== focusInp) focusInp.value = cfg.focus_teacher || "";
  const invChk = document.getElementById("autoImpInvigCheck");
  if (invChk) invChk.checked = Boolean(cfg.auto_import_invigilation);
  const ttChk = document.getElementById("autoImpTtCheck");
  if (ttChk) ttChk.checked = Boolean(cfg.auto_import_primary_timetable);
  const whInp = document.getElementById("autoSyncWebhookInput");
  if (whInp && document.activeElement !== whInp) whInp.value = cfg.webhook_url || "";

  const metaEl = document.getElementById("autoSyncMetaText");
  if (metaEl) {
    const terms = Object.entries(st.campus_timetable_terms || {})
      .map(([c, t]) => `${c.replace("校区", "")}:${t}`)
      .join(" / ");
    const lastStr = st.last_check_at ? `上次巡检：${st.last_check_at}` : "等待首次自动巡检";
    const errStr = st.last_error ? ` · ⚠️ ${st.last_error}` : "";
    metaEl.textContent = `${lastStr}${terms ? ` · 当前主课表学期 [${terms}]` : ""}${errStr}`;
  }

  const logsWrap = document.getElementById("autoSyncLogsWrap");
  if (logsWrap) {
    const logs = st.logs || [];
    if (!logs.length) {
      logsWrap.innerHTML = `<div style="color:var(--ink-muted)">暂无巡检记录，点击右上角「⚡ 立即巡检一次」可马上测试自动抓取与保活。</div>`;
    } else {
      logsWrap.innerHTML = logs
        .slice(0, 8)
        .map((lg) => {
          const trig = lg.trigger === "auto" ? "定时" : "手动";
          let desc = `扫描 ${lg.checked} 条，无新增文件`;
          let cls = "";
          if (lg.error) {
            desc = `异常：${lg.error}`;
            cls = "sync-log-err";
          } else if (lg.imported && lg.imported.length) {
            desc = `自动入库 ${lg.imported.length} 份：${lg.imported.join("、")}`;
            cls = "sync-log-new";
          }
          return `<div class="sync-log-row"><span class="${cls}">[${trig}] ${esc(desc)}</span><span>${esc(lg.at)}</span></div>`;
        })
        .join("");
    }
  }
}

async function saveAutoSyncConfig() {
  try {
    const payload = {
      enabled: document.getElementById("autoSyncEnabledCheck").checked,
      interval_seconds: Number(document.getElementById("autoSyncIntervalSelect").value),
      auto_import_invigilation: document.getElementById("autoImpInvigCheck").checked,
      auto_import_primary_timetable: document.getElementById("autoImpTtCheck").checked,
      focus_teacher: document.getElementById("autoSyncFocusTeacher").value.trim(),
      webhook_url: document.getElementById("autoSyncWebhookInput").value.trim(),
    };
    const st = await apiPost("/api/sync/config", payload);
    renderAutoSyncStatus(st);
    showToast("自动监听设置已保存并立即生效");
  } catch (err) {
    showToast(err.message);
  }
}

async function handleRunSyncNow() {
  const btn = document.getElementById("runSyncNowBtn");
  btn.disabled = true;
  btn.textContent = "巡检中...";
  try {
    const res = await apiPost("/api/sync/run-now", {});
    await loadAutoSyncStatus();
    if (!res.ok) {
      showToast(res.message || "巡检未完成", 3200);
    } else if (res.imported_count > 0) {
      showToast(`✅ 发现并自动导入 ${res.imported_count} 份新表格！`, 4000);
      await refreshAllData();
      if (state.currentTeacher) openTeacherDetail(state.currentTeacher.name);
    } else {
      showToast(`巡检完成（扫描最新 ${res.checked_notices} 条通知），暂无新增表格`);
    }
  } catch (err) {
    showToast(err.message);
  } finally {
    btn.disabled = false;
    btn.textContent = "⚡ 立即巡检一次";
  }
}

async function handleTestWebhook() {
  const url = document.getElementById("autoSyncWebhookInput").value.trim();
  if (!url) {
    showToast("请先输入 Bark / 企业微信 / 钉钉 / 飞书 Webhook 地址");
    return;
  }
  try {
    await saveAutoSyncConfig();
    const res = await apiPost("/api/sync/test-webhook", { webhook_url: url });
    showToast(`✅ 测试推送已发送 (${res.result})，请查看手机通知！`, 3500);
  } catch (err) {
    showToast(`推送失败：${err.message}`, 4000);
  }
}

async function handleEnableDesktopNotif() {
  if (!("Notification" in window)) {
    showToast("当前浏览器不支持桌面通知");
    return;
  }
  const perm = await Notification.requestPermission();
  if (perm === "granted") {
    showToast("✅ 已开启桌面通知！学校发布新监考表时会自动弹窗提醒");
    new Notification("厦门六中 · 教务日程查询", {
      body: "桌面通知已启用，后续自动抓取到新监考表或新学期课表将立即提醒。",
    });
  } else {
    showToast("桌面通知权限未授予，请在浏览器地址栏设置中允许");
  }
}

function connectSyncEventStream() {
  if (!("EventSource" in window)) return;
  const es = new EventSource("/api/sync/stream");
  es.onmessage = async (ev) => {
    try {
      const msg = JSON.parse(ev.data);
      if (msg.type === "connected" && msg.status) {
        renderAutoSyncStatus(msg.status);
      } else if (msg.type === "new_imports") {
        showToast(`📢 ${msg.summary}`, 6000);
        await refreshAllData();
        await loadAutoSyncStatus();
        if (state.currentTeacher) {
          openTeacherDetail(state.currentTeacher.name);
        }
        if ("Notification" in window && Notification.permission === "granted") {
          const hits = msg.details?.focus_hits || [];
          const body = hits.length
            ? `${msg.details.focus_teacher} 新监考：${hits[0]}`
            : msg.summary;
          new Notification("厦门六中 · 检测到新教务通知并已导入", { body });
        }
      } else if (msg.type === "session_expired") {
        showToast(`⚠️ ${msg.summary}`, 5000);
        await loadPortalSession();
        await loadAutoSyncStatus();
      }
    } catch {}
  };
}

async function handleFetchPortalNotices() {
  const keyword = document.getElementById("portalKeywordInput").value.trim();
  const filterMode = document.getElementById("portalFilterSelect").value;
  const statusEl = document.getElementById("portalSyncStatus");
  const listEl = document.getElementById("portalNoticesResult");
  const importAllBtn = document.getElementById("importAllNewBtn");

  statusEl.textContent = "正在使用已托管会话拉取学校平台通知...";
  listEl.classList.add("hidden");
  importAllBtn.classList.add("hidden");

  try {
    const res = await apiPost("/api/platform/notices", {
      keyword,
      filter_mode: filterMode,
      pagesize: 50,
    });
    lastFetchedNotices = res.notices || [];
    statusEl.textContent = `同步成功（模块：${res.widget || res.appid}），筛选出 ${res.notices.length} 条相关通知（总计 ${res.total} 条）`;
    listEl.classList.remove("hidden");

    const pendingNew = [];
    for (const n of lastFetchedNotices) {
      for (const a of n.attachments || []) {
        if (a.is_excel && !a.already_imported) pendingNew.push(a);
      }
    }
    if (pendingNew.length > 0) {
      importAllBtn.textContent = `🆕 一键导入全部新文件 (${pendingNew.length})`;
      importAllBtn.classList.remove("hidden");
    }

    if (!res.notices.length) {
      listEl.innerHTML = `<div class="empty-state">当前关键词或筛选条件下未匹配到通知，可尝试切换为“显示全部通知”或清空关键词。</div>`;
      return;
    }

    listEl.innerHTML = res.notices
      .map((n) => {
        const catMap = {
          invigilation: `<span class="role-badge role-standby">监考表</span>`,
          timetable_or_bell: `<span class="role-badge role-invig">主课表/作息表</span>`,
          temp_adjustment: `<span class="mini-tag">临时调课</span>`,
          other: `<span class="mini-tag">通知</span>`,
        };
        const attsHtml = n.attachments.length
          ? n.attachments
              .map((a) => {
                let btnHtml = `<span style="color:var(--ink-muted);font-size:11.5px">非Excel附件</span>`;
                if (a.is_excel) {
                  btnHtml = a.already_imported
                    ? `<button class="btn-outline btn-xs import-att-btn" data-path="${esc(a.path)}" data-name="${esc(a.name)}">✅ 已导入 · 重导</button>`
                    : `<button class="btn-primary btn-xs import-att-btn" data-path="${esc(a.path)}" data-name="${esc(a.name)}">🆕 一键导入</button>`;
                }
                return `
                  <div class="att-row">
                    <span>📎 ${esc(a.name)}</span>
                    ${btnHtml}
                  </div>
                `;
              })
              .join("")
          : `<div style="font-size:12px;color:var(--ink-muted);margin-top:6px">该通知无直接解析的 Excel 附件</div>`;

        return `
          <div class="notice-item">
            <div class="notice-head">
              <div class="notice-title">${esc(n.title)}</div>
              ${catMap[n.category] || ""}
            </div>
            <div class="notice-meta">
              发布人：<strong>${esc(n.author || "未知")}</strong>${n.author_campus ? `（${esc(n.author_campus)}）` : ""} · 时间：${esc(n.ctime)}
            </div>
            <div class="notice-atts">${attsHtml}</div>
          </div>
        `;
      })
      .join("");

    listEl.querySelectorAll(".import-att-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        btn.textContent = "导入中...";
        try {
          const imp = await apiPost("/api/platform/import", {
            file_path: btn.dataset.path,
            filename: btn.dataset.name,
            category: "auto",
          });
          btn.textContent = "✅ 已导入";
          showToast(`已成功导入 ${imp.filename}（识别为：${imp.category}）`);
          await refreshAllData();
        } catch (err) {
          btn.disabled = false;
          btn.textContent = "重试导入";
          showToast(err.message);
        }
      });
    });
  } catch (err) {
    statusEl.textContent = `请求失败：${err.message}`;
    if (err.message.includes("10001")) {
      renderPortalSessionUI({ logged_in: false });
    }
    showToast(err.message, 3600);
  }
}

async function handleImportAllNew() {
  const pending = [];
  for (const n of lastFetchedNotices) {
    for (const a of n.attachments || []) {
      if (a.is_excel && !a.already_imported) pending.push(a);
    }
  }
  if (!pending.length) return;
  const btn = document.getElementById("importAllNewBtn");
  const statusEl = document.getElementById("portalSyncStatus");
  btn.disabled = true;
  let ok = 0;
  for (const a of pending) {
    statusEl.textContent = `正在批量导入 (${ok + 1}/${pending.length})：${a.name}...`;
    try {
      await apiPost("/api/platform/import", {
        file_path: a.path,
        filename: a.name,
        category: "auto",
      });
      ok++;
    } catch (err) {
      statusEl.textContent = `批量导入中断 (${a.name})：${err.message}`;
      showToast(err.message);
      btn.disabled = false;
      return;
    }
  }
  btn.disabled = false;
  showToast(`成功批量导入 ${ok} 份新表格！`);
  await refreshAllData();
  await handleFetchPortalNotices();
}

async function handleExcelUpload(fileList) {
  const cat = document.getElementById("uploadCategorySelect").value;
  const statusEl = document.getElementById("uploadStatus");
  let okCount = 0;
  for (const file of fileList) {
    statusEl.textContent = `正在解析并导入 ${file.name}...`;
    const fd = new FormData();
    fd.append("file", file);
    fd.append("category", cat);
    try {
      const r = await fetch("/api/upload", { method: "POST", body: fd });
      const data = await r.json();
      if (!r.ok) throw new Error(data.detail || "导入失败");
      okCount++;
    } catch (err) {
      statusEl.textContent = `${file.name} 导入失败：${err.message}`;
      showToast(err.message);
      return;
    }
  }
  statusEl.textContent = `已成功导入 ${okCount} 个表格并重建全校索引！`;
  showToast(`成功导入 ${okCount} 份表格，索引已刷新`);
  await refreshAllData();
}

async function refreshAllData() {
  await loadOverview();
  await loadTeacherList();
  await loadExamsOverview();
  await loadClassesIndex();
  renderSourcesPanel();
}

function renderSourcesPanel() {
  if (!state.overview) return;
  const s = state.overview.sources;
  document.getElementById("sourcesMetaText").textContent = `最近索引刷新：${state.overview.last_reloaded_at}`;

  const renderGroup = (title, catKey, items) => {
    if (!items.length) return "";
    const rows = items
      .map((item) => {
        let sub = `${(item.size / 1024).toFixed(1)} KB`;
        if (item.error) sub = `⚠ ${item.error}`;
        else if (catKey === "timetables") sub = `${item.campus} · ${item.grades.join("/")} · ${item.teacher_count}位老师 · ${item.class_count}班`;
        else if (catKey === "invigilations") sub = `${item.exams.length}场考试 · ${item.record_count}条监考记录`;
        else if (catKey === "bell_schedules") sub = item.tables.map((t) => `${t.campus}${t.grade_group || ""}`).join("、");

        return `
          <div class="source-row">
            <div class="source-info">
              <div class="source-name">${esc(item.filename)}</div>
              <div class="source-sub">${esc(sub)}</div>
            </div>
            <button class="btn-outline btn-xs delete-src-btn" data-cat="${catKey}" data-name="${esc(item.filename)}">移除</button>
          </div>
        `;
      })
      .join("");
    return `<div class="source-group-title">${title}（${items.length}）</div>${rows}`;
  };

  const el = document.getElementById("sourcesList");
  el.innerHTML =
    renderGroup("学期主课程表", "timetables", s.timetables) +
    renderGroup("监考表", "invigilations", s.invigilations) +
    renderGroup("作息时间表", "bell_schedules", s.bell_schedules);

  el.querySelectorAll(".delete-src-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!confirm(`确定要移除 ${btn.dataset.name} 吗？`)) return;
      const r = await fetch(`/api/sources/${btn.dataset.cat}/${encodeURIComponent(btn.dataset.name)}`, { method: "DELETE" });
      if (r.ok) {
        showToast("已移除并刷新索引");
        await refreshAllData();
      }
    });
  });
}

init();
