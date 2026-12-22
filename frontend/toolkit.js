/* 厦门六中 · 教研与调课工作台 / 实时上课高亮 / 午休值班 / 配色主题 / 全屏与单日双栏模块 */
(() => {
  const WD_SHORT = ["", "周一", "周二", "周三", "周四", "周五", "周六", "周日"];
  const WD_FULL = ["", "星期一", "星期二", "星期三", "星期四", "星期五"];
  const LEADER_COLORS = [
    "#2563eb", "#dc2626", "#059669", "#d97706", "#7c3aed", "#0891b2",
    "#db2777", "#65a30d", "#ea580c", "#4f46e5", "#0d9488", "#c026d3",
  ];

  // 同安校区 2026-2027上学期 午休值班数据（1=高一，2=高二）
  const DUTY_DATA = {
    1: [
      ["一", [[8,31,1,"",""],[9,1,2,"马晓佩",""],[9,2,3,"张悦",""],[9,3,4,"孙平",""],[9,4,5,"陈雯",""],[9,5,6,"休息",""],[9,6,7,"休息",""]]],
      ["二", [[9,7,1,"李琳",""],[9,8,2,"吴雯莉",""],[9,9,3,"毛丽娟",""],[9,10,4,"唐涛",""],[9,11,5,"廖婉玲",""],[9,12,6,"休息",""],[9,13,7,"休息",""]]],
      ["三", [[9,14,1,"冯雅珺",""],[9,15,2,"叶育鹏",""],[9,16,3,"刘婧怡",""],[9,17,4,"钟美玲",""],[9,18,5,"沈泽錡",""],[9,19,6,"休息",""],[9,20,7,"休息",""]]],
      ["四", [[9,21,1,"李晶晶",""],[9,22,2,"郭俊延",""],[9,23,3,"熊仕鑫",""],[9,24,4,"许锦茹",""],[9,25,5,"休息",""],[9,26,6,"休息",""],[9,27,7,"曾嘉玥","中秋"]]],
      ["五", [[9,28,1,"杨心怡",""],[9,29,2,"何昕翼",""],[9,30,3,"赖毅红",""],[10,1,4,"休息","国庆"],[10,2,5,"休息","国庆"],[10,3,6,"休息","国庆"],[10,4,7,"休息","国庆"]]],
      ["六", [[10,5,1,"休息","国庆"],[10,6,2,"休息","国庆"],[10,7,3,"休息","国庆"],[10,8,4,"林小欣",""],[10,9,5,"陈炀炀",""],[10,10,6,"叶智慧","调休"],[10,11,7,"休息",""]]],
      ["七", [[10,12,1,"刘钰滢",""],[10,13,2,"郑大伟",""],[10,14,3,"刘美霞",""],[10,15,4,"胡贵艳",""],[10,16,5,"杨越蓉",""],[10,17,6,"休息",""],[10,18,7,"休息",""]]],
      ["八", [[10,19,1,"葛雯琳",""],[10,20,2,"黄哲涛",""],[10,21,3,"张佳怡",""],[10,22,4,"白欣冉",""],[10,23,5,"黄鸿毅",""],[10,24,6,"休息",""],[10,25,7,"休息",""]]],
      ["九", [[10,26,1,"黄怡宁",""],[10,27,2,"陈燕灵",""],[10,28,3,"肖远芳",""],[10,29,4,"林亭萱",""],[10,30,5,"姚滢婷",""],[10,31,6,"休息",""],[11,1,7,"休息",""]]],
      ["十", [[11,2,1,"陈珍黎",""],[11,3,2,"庄滟彤",""],[11,4,3,"兰锦辉",""],[11,5,4,"陈铱霖",""],[11,6,5,"陈伯斯",""],[11,7,6,"休息",""],[11,8,7,"休息",""]]],
      ["十一", [[11,9,1,"王莹",""],[11,10,2,"陈锦泓",""],[11,11,3,"李香艳",""],[11,12,4,"吴梦盈",""],[11,13,5,"林京津",""],[11,14,6,"休息",""],[11,15,7,"休息",""]]],
      ["十二", [[11,16,1,"彭芮珣",""],[11,17,2,"吴祎涵",""],[11,18,3,"庄小燕",""],[11,19,4,"梁欣贤",""],[11,20,5,"刘娟",""],[11,21,6,"休息",""],[11,22,7,"休息",""]]],
      ["十三", [[11,23,1,"李雅琪",""],[11,24,2,"黄琳",""],[11,25,3,"尚欣宇",""],[11,26,4,"欧阳泽榕",""],[11,27,5,"吴裕宸",""],[11,28,6,"休息",""],[11,29,7,"休息",""]]],
      ["十四", [[11,30,1,"马晓佩",""],[12,1,2,"张悦",""],[12,2,3,"孙平",""],[12,3,4,"陈雯",""],[12,4,5,"李琳",""],[12,5,6,"休息",""],[12,6,7,"休息",""]]],
      ["十五", [[12,7,1,"吴雯莉",""],[12,8,2,"毛丽娟",""],[12,9,3,"唐涛",""],[12,10,4,"廖婉玲",""],[12,11,5,"冯雅珺",""],[12,12,6,"休息",""],[12,13,7,"休息",""]]],
      ["十六", [[12,14,1,"叶育鹏",""],[12,15,2,"刘婧怡",""],[12,16,3,"钟美玲",""],[12,17,4,"沈泽錡",""],[12,18,5,"李晶晶",""],[12,19,6,"休息",""],[12,20,7,"休息",""]]],
      ["十七", [[12,21,1,"郭俊延",""],[12,22,2,"熊仕鑫",""],[12,23,3,"许锦茹",""],[12,24,4,"曾嘉玥",""],[12,25,5,"杨心怡",""],[12,26,6,"休息",""],[12,27,7,"休息",""]]],
      ["十八", [[12,28,1,"何昕翼",""],[12,29,2,"赖毅红",""],[12,30,3,"林小欣",""],[12,31,4,"陈炀炀",""],[1,1,5,"休息","元旦"],[1,2,6,"休息",""],[1,3,7,"休息",""]]],
      ["十九", [[1,4,1,"叶智慧",""],[1,5,2,"刘钰滢",""],[1,6,3,"郑大伟",""],[1,7,4,"刘美霞",""],[1,8,5,"胡贵艳",""],[1,9,6,"休息",""],[1,10,7,"休息",""]]],
      ["二十", [[1,11,1,"杨越蓉",""],[1,12,2,"葛雯琳",""],[1,13,3,"黄哲涛",""],[1,14,4,"张佳怡",""],[1,15,5,"白欣冉",""],[1,16,6,"休息",""],[1,17,7,"休息",""]]],
      ["二十一", [[1,18,1,"黄鸿毅",""],[1,19,2,"黄怡宁",""],[1,20,3,"陈燕灵",""],[1,21,4,"肖远芳",""],[1,22,5,"林亭萱",""],[1,23,6,"休息",""],[1,24,7,"休息",""]]],
      ["二十二", [[1,25,1,"姚滢婷",""],[1,26,2,"陈珍黎",""],[1,27,3,"庄滟彤",""],[1,28,4,"兰锦辉",""],[1,29,5,"",""],[1,30,6,"",""],[1,31,7,"",""]]],
    ],
    2: [
      ["一", [[8,31,1,"",""],[9,1,2,"高展展",""],[9,2,3,"陈沐阳",""],[9,3,4,"林惠玲",""],[9,4,5,"邱思豪",""],[9,5,6,"",""],[9,6,7,"",""]]],
      ["二", [[9,7,1,"林梦铫",""],[9,8,2,"廖美琦",""],[9,9,3,"陈淑真",""],[9,10,4,"刘明媚",""],[9,11,5,"颜芳",""],[9,12,6,"",""],[9,13,7,"",""]]],
      ["三", [[9,14,1,"徐楚婷",""],[9,15,2,"陈明艺",""],[9,16,3,"薛晓婷",""],[9,17,4,"郑莹莹",""],[9,18,5,"卢昕悦",""],[9,19,6,"",""],[9,20,7,"瞿凯莲",""]]],
      ["四", [[9,21,1,"陈予昕",""],[9,22,2,"张馨予",""],[9,23,3,"游子涵",""],[9,24,4,"雷文清",""],[9,25,5,"","中秋"],[9,26,6,"",""],[9,27,7,"",""]]],
      ["五", [[9,28,1,"张艺",""],[9,29,2,"黄筱贞",""],[9,30,3,"刘高飞",""],[10,1,4,"","国庆"],[10,2,5,"",""],[10,3,6,"",""],[10,4,7,"",""]]],
      ["六", [[10,5,1,"",""],[10,6,2,"",""],[10,7,3,"",""],[10,8,4,"黄盛豪",""],[10,9,5,"卢莉萍",""],[10,10,6,"全婉倩",""],[10,11,7,"",""]]],
      ["七", [[10,12,1,"郭晓惠",""],[10,13,2,"邱悦",""],[10,14,3,"叶竑睿",""],[10,15,4,"郭伟鸿",""],[10,16,5,"朱黄轶",""],[10,17,6,"",""],[10,18,7,"",""]]],
      ["八", [[10,19,1,"严晓莉",""],[10,20,2,"沈雅婷",""],[10,21,3,"刘疆梅",""],[10,22,4,"袁红霞",""],[10,23,5,"黄雅贞",""],[10,24,6,"",""],[10,25,7,"",""]]],
      ["九", [[10,26,1,"李若菲",""],[10,27,2,"朱文政",""],[10,28,3,"施星宇",""],[10,29,4,"许洛铫",""],[10,30,5,"林阳睿",""],[10,31,6,"",""],[11,1,7,"",""]]],
      ["十", [[11,2,1,"陈露睛",""],[11,3,2,"黄玮",""],[11,4,3,"林俞西",""],[11,5,4,"谢燕清",""],[11,6,5,"熊诗慧",""],[11,7,6,"",""],[11,8,7,"",""]]],
      ["十一", [[11,9,1,"卢燕楠",""],[11,10,2,"张清和",""],[11,11,3,"雷雅蓉",""],[11,12,4,"邹坤恒",""],[11,13,5,"洪瑛霓",""],[11,14,6,"",""],[11,15,7,"",""]]],
      ["十二", [[11,16,1,"李婷",""],[11,17,2,"卢裕榕",""],[11,18,3,"林茗芳",""],[11,19,4,"解春晓",""],[11,20,5,"王雨",""],[11,21,6,"",""],[11,22,7,"",""]]],
      ["十三", [[11,23,1,"冯芳",""],[11,24,2,"黄筱贞",""],[11,25,3,"刘高飞",""],[11,26,4,"黄盛豪",""],[11,27,5,"卢莉萍",""],[11,28,6,"",""],[11,29,7,"",""]]],
      ["十四", [[11,30,1,"全婉倩",""],[12,1,2,"郭晓惠",""],[12,2,3,"邱悦",""],[12,3,4,"叶竑睿",""],[12,4,5,"郭伟鸿",""],[12,5,6,"",""],[12,6,7,"",""]]],
      ["十五", [[12,7,1,"朱黄轶",""],[12,8,2,"严晓莉",""],[12,9,3,"沈雅婷",""],[12,10,4,"刘疆梅",""],[12,11,5,"袁红霞",""],[12,12,6,"",""],[12,13,7,"",""]]],
      ["十六", [[12,14,1,"黄雅贞",""],[12,15,2,"李若菲",""],[12,16,3,"朱文政",""],[12,17,4,"施星宇",""],[12,18,5,"许洛铫",""],[12,19,6,"",""],[12,20,7,"",""]]],
      ["十七", [[12,21,1,"林阳睿",""],[12,22,2,"陈露睛",""],[12,23,3,"黄玮",""],[12,24,4,"林俞西",""],[12,25,5,"谢燕清",""],[12,26,6,"",""],[12,27,7,"",""]]],
      ["十八", [[12,28,1,"熊诗慧",""],[12,29,2,"卢燕楠",""],[12,30,3,"张清和",""],[12,31,4,"雷雅蓉",""],[1,1,5,"","元旦"],[1,2,6,"",""],[1,3,7,"",""]]],
      ["十九", [[1,4,1,"邹坤恒",""],[1,5,2,"洪瑛霓",""],[1,6,3,"李婷",""],[1,7,4,"卢裕榕",""],[1,8,5,"林茗芳",""],[1,9,6,"",""],[1,10,7,"",""]]],
      ["二十", [[1,11,1,"解春晓",""],[1,12,2,"王雨",""],[1,13,3,"冯芳",""],[1,14,4,"黄筱贞",""],[1,15,5,"刘高飞",""],[1,16,6,"",""],[1,17,7,"",""]]],
      ["二十一", [[1,18,1,"黄盛豪",""],[1,19,2,"卢莉萍",""],[1,20,3,"全婉倩",""],[1,21,4,"郭晓惠",""],[1,22,5,"邱悦",""],[1,23,6,"",""],[1,24,7,"",""]]],
      ["二十二", [[1,25,1,"叶竑睿",""],[1,26,2,"郭伟鸿",""],[1,27,3,"朱黄轶",""],[1,28,4,"严晓莉",""],[1,29,5,"沈雅婷",""],[1,30,6,"","寒假"],[1,31,7,"",""]]],
    ],
  };

  // ==================== 1. THEME SYSTEM ====================
  const THEME_KEY = "xm6z_theme_v1";
  const THEME_PRESETS = [
    { id: "default", name: "默认暖雅", vals: { bg: "#f6f5f0", surface: "#ffffff", border: "#e6e3da", brand: "#1b3b5f", teal: "#0f766e", ink: "#1b2430" } },
    { id: "blue", name: "经典蓝", vals: { bg: "#eef2f7", surface: "#ffffff", border: "#dbe3ee", brand: "#2563eb", teal: "#0284c7", ink: "#1f2937" } },
    { id: "forest", name: "森林绿", vals: { bg: "#ecfdf5", surface: "#ffffff", border: "#d1fae5", brand: "#059669", teal: "#047857", ink: "#1f2937" } },
    { id: "violet", name: "优雅紫", vals: { bg: "#f5f3ff", surface: "#ffffff", border: "#ddd6fe", brand: "#7c3aed", teal: "#6d28d9", ink: "#1f2937" } },
    { id: "sunset", name: "暖阳橙", vals: { bg: "#fff7ed", surface: "#ffffff", border: "#fed7aa", brand: "#ea580c", teal: "#c2410c", ink: "#1f2937" } },
    { id: "slate", name: "石墨灰", vals: { bg: "#f1f5f9", surface: "#ffffff", border: "#cbd5e1", brand: "#334155", teal: "#475569", ink: "#0f172a" } },
  ];
  const THEME_FIELDS = [
    { k: "brand", n: "主色" },
    { k: "teal", n: "辅助强调" },
    { k: "bg", n: "页面背景" },
    { k: "surface", n: "卡片底色" },
    { k: "border", n: "边框线" },
    { k: "ink", n: "主文字" },
  ];

  let themeState = (() => {
    try {
      const o = JSON.parse(localStorage.getItem(THEME_KEY) || "null");
      if (o && typeof o === "object") return { id: o.id || "default", custom: o.custom || {} };
    } catch {}
    return { id: "default", custom: {} };
  })();

  function getThemeVal(k) {
    if (themeState.custom && themeState.custom[k]) return themeState.custom[k];
    const p = THEME_PRESETS.find((x) => x.id === themeState.id) || THEME_PRESETS[0];
    return p.vals[k];
  }

  function applyTheme() {
    THEME_FIELDS.forEach(({ k }) => {
      document.documentElement.style.setProperty(`--${k}`, getThemeVal(k));
    });
  }

  function saveTheme() {
    try { localStorage.setItem(THEME_KEY, JSON.stringify(themeState)); } catch {}
  }

  function renderThemeModal() {
    const pBox = document.getElementById("themePresets");
    const cBox = document.getElementById("themeColorGrid");
    if (!pBox || !cBox) return;
    pBox.innerHTML = THEME_PRESETS.map(
      (p) => `<button class="theme-preset-btn ${p.id === themeState.id ? "active" : ""}" data-tid="${p.id}">${p.id === themeState.id ? "✓ " : ""}${p.name}</button>`
    ).join("");
    pBox.querySelectorAll("button").forEach((b) => {
      b.onclick = () => {
        themeState.id = b.dataset.tid;
        themeState.custom = {};
        applyTheme();
        saveTheme();
        renderThemeModal();
      };
    });
    cBox.innerHTML = THEME_FIELDS.map(
      (f) => `<label><span>${f.n}</span><input type="color" data-ck="${f.k}" value="${getThemeVal(f.k)}" /></label>`
    ).join("");
    cBox.querySelectorAll("input[type=color]").forEach((inp) => {
      inp.oninput = () => {
        themeState.custom[inp.dataset.ck] = inp.value;
        applyTheme();
        saveTheme();
      };
    });
  }

  // ==================== 2. RICH HOVER TOOLTIP ====================
  function showRichTip(e, html) {
    const t = document.getElementById("richTip");
    if (!t) return;
    t.innerHTML = html;
    t.classList.remove("hidden");
    moveRichTip(e);
  }
  function moveRichTip(e) {
    const t = document.getElementById("richTip");
    if (!t || t.classList.contains("hidden")) return;
    let x = e.clientX + 14;
    let y = e.clientY + 14;
    const w = t.offsetWidth;
    const h = t.offsetHeight;
    if (x + w > window.innerWidth - 10) x = e.clientX - w - 14;
    if (y + h > window.innerHeight - 10) y = e.clientY - h - 14;
    t.style.left = Math.max(8, x) + "px";
    t.style.top = Math.max(8, y) + "px";
  }
  function hideRichTip() {
    const t = document.getElementById("richTip");
    if (t) t.classList.add("hidden");
  }
  function bindRichTips(root) {
    (root || document).querySelectorAll("[data-tip]").forEach((el) => {
      el.onmouseenter = (e) => showRichTip(e, el.getAttribute("data-tip"));
      el.onmousemove = moveRichTip;
      el.onmouseleave = hideRichTip;
    });
  }
  window.addEventListener("scroll", hideRichTip, true);

  // ==================== 3. LIVE STATUS + "正在上课" + NOON DUTY ====================
  const BASE_DATE_KEY = "xm6z_base_date";
  let baseDate = localStorage.getItem(BASE_DATE_KEY) || "2026-08-31";
  let dutyGrade = 2;
  let dutyWeekIdx = null;
  let dutyOpen = false;

  // Standard bell schedule fallback for live status clock (东渡/同安高中常规作息)
  const LIVE_BELL_MON = [
    ["升旗", "07:30", "08:00", 0], ["第1节", "08:15", "09:00", 1], ["第2节", "09:10", "09:55", 2],
    ["大课间", "09:55", "10:20", 0], ["第3节", "10:20", "11:05", 3], ["第4节", "11:20", "12:05", 4],
    ["第5节", "14:15", "15:00", 5], ["第6节", "15:15", "16:00", 6], ["第7节", "16:10", "16:55", 7],
    ["第8节", "17:05", "17:45", 8],
  ];
  const LIVE_BELL_OTHER = [
    ["晨检", "07:30", "08:00", 0], ["第1节", "08:05", "08:50", 1], ["第2节", "09:00", "09:45", 2],
    ["大课间", "09:45", "10:20", 0], ["第3节", "10:20", "11:05", 3], ["第4节", "11:20", "12:05", 4],
    ["第5节", "14:15", "15:00", 5], ["第6节", "15:15", "16:00", 6], ["第7节", "16:10", "16:55", 7],
    ["第8节", "17:05", "17:45", 8],
  ];

  function toMin(hm) {
    const [h, m] = hm.split(":").map(Number);
    return h * 60 + m;
  }

  function calcSchoolWeek() {
    const b = new Date(baseDate + "T00:00:00");
    const n = new Date();
    n.setHours(0, 0, 0, 0);
    const diff = Math.round((n - b) / 86400000);
    return diff >= 0 ? Math.floor(diff / 7) + 1 : 1;
  }

  function getActivePeriodNow() {
    const now = new Date();
    const wd = now.getDay(); // 0=Sun, 1=Mon..6=Sat
    const mins = now.getHours() * 60 + now.getMinutes();
    const hm = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
    if (wd === 0 || wd === 6) return { wd, hm, period: 0, label: "周末休息", time: "" };
    const rows = wd === 1 ? LIVE_BELL_MON : LIVE_BELL_OTHER;
    for (const [label, s, e, p] of rows) {
      if (mins >= toMin(s) && mins < toMin(e)) {
        return { wd, hm, period: p, label, time: `${s}–${e}` };
      }
    }
    return { wd, hm, period: 0, label: "课间 / 非上课时间", time: "" };
  }

  function updateLiveStatusAndHighlight() {
    const wk = calcSchoolWeek();
    const oddEven = wk % 2 === 1 ? "单周" : "双周";
    const cur = getActivePeriodNow();
    const wdTxt = ["周日", "周一", "周二", "周三", "周四", "周五", "周六"][cur.wd];

    const sumEl = document.getElementById("liveWeekSummary");
    const pillEl = document.getElementById("liveNowPill");
    if (sumEl) {
      sumEl.innerHTML = `🗓 今天是 <b>${wdTxt}</b> · 第 <b>${wk}</b> 周 <span class="live-wk-tag">${oddEven}</span>`;
    }
    if (pillEl) {
      pillEl.textContent = cur.time
        ? `⏰ ${cur.hm} 正在：${cur.label}（${cur.time}）`
        : `⏰ ${cur.hm} ${cur.label}`;
    }

    // Apply pulsing "正在上课" highlight to active slot cards in Teacher & Class timetables
    document.querySelectorAll(".slot-card.now-active, .wb-card.now-active").forEach((el) => el.classList.remove("now-active"));
    if (cur.wd >= 1 && cur.wd <= 5 && cur.period > 0) {
      const targetCol = cur.wd; // column index 1..5 in timetable tables
      ["teacherTimetableTable", "classTimetableTable"].forEach((tid) => {
        const tbl = document.getElementById(tid);
        if (!tbl) return;
        tbl.querySelectorAll("tbody tr").forEach((tr) => {
          const pCell = tr.querySelector("td.period-col");
          if (!pCell || !pCell.textContent.includes(`第${cur.period}节`)) return;
          const tds = tr.querySelectorAll("td");
          const cell = tds[targetCol];
          if (cell) {
            cell.querySelectorAll(".slot-card").forEach((c) => c.classList.add("now-active"));
          }
        });
      });
    }
  }

  function dutyISO(m, d) {
    return `${m >= 8 ? 2026 : 2027}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
  }
  function localISO(dt) {
    return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}-${String(dt.getDate()).padStart(2, "0")}`;
  }
  function dutyTodayWeekIdx(g) {
    const arr = DUTY_DATA[g] || DUTY_DATA[2];
    const iso = localISO(new Date());
    for (let i = 0; i < arr.length; i++) {
      if (arr[i][1].some((x) => dutyISO(x[0], x[1]) === iso)) return i;
    }
    return Math.max(0, Math.min(arr.length - 1, calcSchoolWeek() - 1));
  }

  function refreshDutyTicker() {
    const track = document.getElementById("dutyTickerTrack");
    const box = document.getElementById("dutyTicker");
    if (!track || !box) return;

    const focusName = (window.state?.currentTeacher?.name || window.state?.pinnedTeacher || "").trim();
    const now = new Date();
    now.setHours(0, 0, 0, 0);
    const end = new Date(now.getTime() + 14 * 86400000);
    const a = localISO(now);
    const b = localISO(end);

    const hits = [];
    if (focusName) {
      [1, 2].forEach((g) => {
        (DUTY_DATA[g] || []).forEach((wk) => {
          wk[1].forEach((day) => {
            if (day[3] === focusName) {
              const iso = dutyISO(day[0], day[1]);
              if (iso >= a && iso <= b) {
                hits.push({ g, m: day[0], d: day[1], wd: day[2], iso });
              }
            }
          });
        });
      });
    }

    track.classList.remove("scroll");
    track.style.animationDuration = "";
    if (!hits.length) {
      track.textContent = focusName
        ? `【${focusName}】近两周在同安午休值班表中暂无安排`
        : "同安校区午休值班提醒（收藏/查询教师后自动提示近两周值班）";
      track.style.color = "";
      box.classList.remove("warn");
    } else {
      const txt =
        hits
          .map((r) => `⏰ 请注意（同安${r.g === 1 ? "高一" : "高二"}）：${r.m}月${r.d}日（${WD_SHORT[r.wd]}）午休值班，请提前安排`)
          .join("　｜　") + "　｜　";
      track.innerHTML = `<span>${esc(txt)}</span><span>${esc(txt)}</span>`;
      track.style.color = "#b45309";
      box.classList.add("warn");
      track.classList.add("scroll");
      track.style.animationDuration = `${Math.max(12, txt.length * 0.45)}s`;
    }
    if (dutyOpen) renderDutyWeekPanel();
  }

  function renderDutyWeekPanel() {
    const arr = DUTY_DATA[dutyGrade] || DUTY_DATA[2];
    if (dutyWeekIdx == null || dutyWeekIdx < 0 || dutyWeekIdx >= arr.length) {
      dutyWeekIdx = dutyTodayWeekIdx(dutyGrade);
    }
    const wk = arr[dutyWeekIdx];
    const cur = dutyTodayWeekIdx(dutyGrade);
    const tag = dutyWeekIdx === cur ? "（本周）" : dutyWeekIdx === cur - 1 ? "（上周）" : dutyWeekIdx === cur + 1 ? "（下周）" : "";
    const subEl = document.getElementById("dwSub");
    if (subEl) subEl.textContent = `同安${dutyGrade === 1 ? "高一" : "高二"} · 第 ${wk[0]} 周${tag}`;
    const tISO = localISO(new Date());
    const grid = document.getElementById("dwGrid");
    if (!grid) return;
    grid.innerHTML = wk[1]
      .filter((x) => x[2] <= 5)
      .map((x) => {
        const isToday = dutyISO(x[0], x[1]) === tISO;
        const rest = !x[3] || x[3] === "休息";
        return `<div class="dw-card ${isToday ? "today" : ""}">
          <div class="dw-wd">${WD_SHORT[x[2]]}</div>
          <div class="dw-date">${x[0]}月${x[1]}日</div>
          <div class="dw-name ${rest ? "rest" : ""}">${esc(x[3] || "—")}</div>
          ${x[4] ? `<div class="dw-tag">${esc(x[4])}</div>` : ""}
        </div>`;
      })
      .join("");
  }

  // ==================== 4. FULLSCREEN & PINCH-ZOOM ====================
  function bindFullscreenButton(btnId, targetElId) {
    const btn = document.getElementById(btnId);
    const target = document.getElementById(targetElId);
    if (!btn || !target) return;
    target.classList.add("fs-active");
    btn.onclick = async () => {
      if (document.fullscreenElement) {
        try { if (screen.orientation?.unlock) screen.orientation.unlock(); } catch {}
        try { await document.exitFullscreen(); } catch {}
      } else if (target.requestFullscreen) {
        try { await target.requestFullscreen(); } catch {}
        const isTouch = "ontouchstart" in window || navigator.maxTouchPoints > 0;
        if (isTouch && screen.orientation?.lock) {
          try { await screen.orientation.lock("landscape"); } catch {}
        }
      }
    };
  }

  // ==================== 5. CLASS TIMETABLE SINGLE-DAY SPLIT VIEW ====================
  let classLayout = "week"; // week | day
  let classDay = (() => { const d = new Date().getDay(); return d >= 1 && d <= 5 ? d : 1; })();
  let showClassTeachers = true;

  async function renderClassDayColumns() {
    const campus = document.getElementById("classCampusSelect")?.value;
    const classLabel = document.getElementById("classPickerSelect")?.value;
    const wrap = document.getElementById("classDayColumnsWrap");
    if (!campus || !classLabel || !wrap) return;
    try {
      const cg = await apiGet(`/api/class/${encodeURIComponent(campus)}/${encodeURIComponent(classLabel)}`);
      const cells = (cg.cells || []).filter((c) => c.day === classDay).sort((a, b) => a.period - b.period);
      const am = cells.filter((c) => c.period <= 4);
      const pm = cells.filter((c) => c.period > 4);
      const buildRows = (list, part) =>
        list.length
          ? list
              .map((c) => {
                const tLbl = c.time?.label || "";
                const subj = c.raw_token || "—";
                const teachersHtml = (c.teachers || [])
                  .map((tn) => `<span class="teacher-link slot-teacher" data-teacher="${esc(tn)}">${esc(tn)}</span>`)
                  .join(" / ");
                return `<div class="day-slot-row">
                  <div class="day-slot-time ${part}"><strong>第${c.period}节</strong><span>${esc(tLbl)}</span></div>
                  <div class="slot-card ${subjectClass(subj)}" style="padding:10px 12px">
                    <div class="slot-class" style="font-size:15px">${esc(subj)}</div>
                    ${teachersHtml ? `<div class="slot-teacher" style="font-size:12.5px">👤 ${teachersHtml}</div>` : ""}
                  </div>
                </div>`;
              })
              .join("")
          : `<div class="empty-state" style="padding:16px">该时段无排课</div>`;

      wrap.innerHTML = `
        <div class="day-col-card">
          <div class="day-col-head am">上午 · ${esc(classLabel)} · ${WD_FULL[classDay]}</div>
          <div class="day-col-list">${buildRows(am, "am")}</div>
        </div>
        <div class="day-col-card">
          <div class="day-col-head pm">下午 / 晚上 · ${esc(classLabel)} · ${WD_FULL[classDay]}</div>
          <div class="day-col-list">${buildRows(pm, "pm")}</div>
        </div>
      `;
      wrap.querySelectorAll(".teacher-link[data-teacher]").forEach((el) => {
        el.onclick = (ev) => {
          ev.stopPropagation();
          openTeacherContactModal(el.dataset.teacher);
        };
      });
    } catch {}
  }

  // ==================== 5B. TEACHER CONTACTS (HOVER TOOLTIP + CLICK MODAL + IMPORT) ====================
  let contactsCache = {};
  const teacherMetaCache = {};
  let activeContactTeacher = "";

  async function loadAllContacts() {
    try {
      const res = await apiGet("/api/contacts");
      contactsCache = res.items || {};
      const stEl = document.getElementById("contactImportStatus");
      if (stEl) stEl.textContent = `已录入 ${res.total || 0} 位教师联系方式`;
    } catch {}
  }

  function buildContactTooltipHtml(name) {
    const c = contactsCache[name] || {};
    const meta = teacherMetaCache[name];
    const metaStr = meta
      ? [meta.campuses?.join(" / "), meta.subjects?.join(" · ")].filter(Boolean).join(" ｜ ")
      : "";
    const phoneHtml = c.phone
      ? `<div style="font-size:15px;font-weight:800;margin-top:4px;color:#fde68a">📞 ${esc(c.phone)}</div>`
      : `<div style="opacity:0.8;margin-top:4px">📞 联系电话：暂未录入（点击可添加）</div>`;
    const extraLines = [];
    if (c.short_phone) extraLines.push(`☎️ 短号/办公：${esc(c.short_phone)}`);
    if (c.office) extraLines.push(`📍 办公室：${esc(c.office)}`);
    if (c.remark) extraLines.push(`📝 备注：${esc(c.remark)}`);
    if (meta?.homerooms?.length) {
      extraLines.push(`🏅 班主任：${esc(meta.homerooms.map((h) => h.class_label).join("、"))}`);
    }
    return `<div class="tip-h">👤 ${esc(name)}${metaStr ? ` <small style="font-weight:500;opacity:.88">· ${esc(metaStr)}</small>` : ""}</div>
      ${phoneHtml}
      ${extraLines.length ? `<div style="margin-top:4px;font-size:12.5px;opacity:.94">${extraLines.join("<br>")}</div>` : ""}
      <div style="margin-top:6px;padding-top:5px;border-top:1px solid rgba(255,255,255,.2);font-size:11.5px;opacity:.82">👆 点击弹出联系方式 / 编辑 / 查看课表</div>`;
  }

  let hoveredTeacherEl = null;
  document.addEventListener("mouseover", (e) => {
    const el = e.target.closest?.(".teacher-link[data-teacher], .leader-pair[data-t]");
    if (!el) return;
    // Skip if element already has a dedicated swap/open-class tooltip
    if (el.closest?.("[data-tip]")) return;
    const name = (el.dataset.teacher || el.dataset.t || "").trim();
    if (!name) return;
    hoveredTeacherEl = el;
    showRichTip(e, buildContactTooltipHtml(name));
    if (!teacherMetaCache[name]) {
      apiGet(`/api/teacher/${encodeURIComponent(name)}`)
        .then((t) => {
          teacherMetaCache[name] = t;
          if (t.contact && Object.keys(t.contact).length) contactsCache[name] = t.contact;
          if (hoveredTeacherEl === el) {
            const tip = document.getElementById("richTip");
            if (tip && !tip.classList.contains("hidden")) {
              tip.innerHTML = buildContactTooltipHtml(name);
            }
          }
        })
        .catch(() => {});
    }
  });
  document.addEventListener("mousemove", (e) => {
    if (hoveredTeacherEl) moveRichTip(e);
  });
  document.addEventListener("mouseout", (e) => {
    if (hoveredTeacherEl && !hoveredTeacherEl.contains(e.relatedTarget)) {
      hoveredTeacherEl = null;
      hideRichTip();
    }
  });

  function renderContactQuickCard(name, c) {
    const card = document.getElementById("cmQuickCard");
    if (!card) return;
    if (c && c.phone) {
      card.innerHTML = `<div class="cm-phone-row">
        <div>
          <div style="font-size:11.5px;color:var(--ink-muted)">联系电话</div>
          <div class="cm-phone-num">📞 ${esc(c.phone)}</div>
        </div>
        <div style="display:flex;gap:6px">
          <button class="btn-outline btn-xs" id="cmCopyPhoneBtn">📋 复制号码</button>
          <a class="btn-primary btn-xs" href="tel:${esc(c.phone.replace(/\s+/g, ""))}" style="text-decoration:none">📱 拨号</a>
        </div>
      </div>
      ${c.short_phone || c.office ? `<div style="margin-top:6px;font-size:12.5px;color:var(--ink-secondary)">${[c.short_phone ? `☎️ 短号：${esc(c.short_phone)}` : "", c.office ? `📍 ${esc(c.office)}` : ""].filter(Boolean).join("　｜　")}</div>` : ""}`;
      document.getElementById("cmCopyPhoneBtn").onclick = () => {
        navigator.clipboard?.writeText(c.phone);
        showToast(`已复制 ${name} 的电话：${c.phone}`);
      };
    } else {
      card.innerHTML = `<div style="color:var(--ink-secondary);font-size:13px">暂未录入 <b>${esc(name)}</b> 的联系电话，可在下方填写保存，或在「平台同步与导入」一键同步学校通讯录。</div>`;
    }
  }

  async function openTeacherContactModal(name) {
    const clean = (name || "").trim();
    if (!clean) return;
    activeContactTeacher = clean;
    hideRichTip();

    const mask = document.getElementById("contactMask");
    document.getElementById("cmTitle").textContent = `👤 ${clean} · 联系方式`;
    document.getElementById("cmMeta").textContent = "加载教师信息中...";

    let c = contactsCache[clean] || {};
    renderContactQuickCard(clean, c);
    document.getElementById("cmPhone").value = c.phone || "";
    document.getElementById("cmShort").value = c.short_phone || "";
    document.getElementById("cmOffice").value = c.office || "";
    document.getElementById("cmRemark").value = c.remark || "";
    mask.classList.remove("hidden");

    try {
      const t = await apiGet(`/api/teacher/${encodeURIComponent(clean)}`);
      teacherMetaCache[clean] = t;
      if (t.contact) {
        contactsCache[clean] = t.contact;
        c = t.contact;
        renderContactQuickCard(clean, c);
        document.getElementById("cmPhone").value = c.phone || "";
        document.getElementById("cmShort").value = c.short_phone || "";
        document.getElementById("cmOffice").value = c.office || "";
        document.getElementById("cmRemark").value = c.remark || "";
      }
      const bits = [
        t.campuses?.join(" / "),
        t.subjects?.length ? `任教：${t.subjects.join("、")}` : "",
        t.homerooms?.length ? `班主任：${t.homerooms.map((h) => h.class_label).join("、")}` : "",
        t.classes?.length ? `班级：${t.classes.slice(0, 6).join("、")}${t.classes.length > 6 ? "…" : ""}` : "",
      ].filter(Boolean);
      document.getElementById("cmMeta").textContent = bits.join(" ｜ ") || "本校教师";
    } catch {
      document.getElementById("cmMeta").textContent = "本校教师";
    }
  }
  window.openTeacherContactModal = openTeacherContactModal;

  function syncClassLayoutUI() {
    const tblWrap = document.getElementById("classTimetableWrap");
    const dayWrap = document.getElementById("classDayColumnsWrap");
    const pickerRow = document.getElementById("classDayPickerRow");
    if (!tblWrap || !dayWrap || !pickerRow) return;
    const isDay = classLayout === "day";
    tblWrap.classList.toggle("hidden", isDay);
    dayWrap.classList.toggle("hidden", !isDay);
    pickerRow.classList.toggle("hidden", !isDay);
    document.querySelectorAll("#classDayChips button").forEach((b) => {
      b.classList.toggle("active", Number(b.dataset.day) === classDay);
    });
    if (isDay) renderClassDayColumns();
  }

  // ==================== 6. WORKBENCH (教研与调课 4 视角) ====================
  let wbActiveTab = "swap";
  let allTeacherNamesCache = [];
  // Visual Swap state
  let wbSwapClassData = null;
  let wbSwapScope = "day";
  let wbSwapSel = null; // {day, period, teacher}
  let wbSwapResult = null;
  // Open-Class state
  let wbOpenData = null;
  let wbOpenSel = null; // {day, period}
  let wbOpenSwapMarks = null;
  // Leader state
  let wbLeaderHi = "";

  function teacherColor(name) {
    let h = 0;
    for (let i = 0; i < name.length; i++) h = (h * 31 + name.charCodeAt(i)) >>> 0;
    return LEADER_COLORS[h % LEADER_COLORS.length];
  }

  function heatColor(ratio) {
    const r = Math.max(0, Math.min(1, ratio));
    const hue = Math.round(r * 140);
    const sat = Math.round(72 + r * 8);
    const bgL = Math.round(94 - r * 12);
    const bdL = Math.round(62 - r * 26);
    return {
      bg: `hsl(${hue},${sat}%,${bgL}%)`,
      bd: `hsl(${hue},${sat - 8}%,${bdL}%)`,
      fg: `hsl(${hue},${sat}%,${Math.max(18, bdL - 18)}%)`,
    };
  }

  async function ensureTeacherNamesCache() {
    if (allTeacherNamesCache.length) return allTeacherNamesCache;
    try {
      const res = await apiGet("/api/teachers?limit=300");
      allTeacherNamesCache = (res.items || []).map((x) => x.name);
    } catch {}
    return allTeacherNamesCache;
  }

  function bindTeacherAutocomplete(inputId, sugId, onSelect) {
    const inp = document.getElementById(inputId);
    const box = document.getElementById(sugId);
    if (!inp || !box) return;
    let timer;
    const doQuery = async () => {
      const q = inp.value.trim();
      if (!q) {
        box.classList.add("hidden");
        return;
      }
      try {
        const res = await apiGet(`/api/teachers?q=${encodeURIComponent(q)}&limit=12`);
        const items = res.items || [];
        if (!items.length) {
          box.innerHTML = `<div class="sug-item" style="color:var(--ink-muted)">无匹配教师</div>`;
        } else {
          box.innerHTML = items
            .map((t) => {
              const meta = [t.campuses[0]?.replace("校区", ""), t.subjects[0]].filter(Boolean).join("·");
              return `<div class="sug-item" data-name="${esc(t.name)}"><b>${esc(t.name)}</b> <small style="opacity:.7">${esc(meta)}</small></div>`;
            })
            .join("");
          box.querySelectorAll(".sug-item[data-name]").forEach((el) => {
            el.onmousedown = (ev) => {
              ev.preventDefault();
              inp.value = el.dataset.name;
              box.classList.add("hidden");
              onSelect(el.dataset.name);
            };
          });
        }
        box.classList.remove("hidden");
      } catch {}
    };
    inp.oninput = () => { clearTimeout(timer); timer = setTimeout(doQuery, 120); };
    inp.onfocus = doQuery;
    inp.onblur = () => setTimeout(() => box.classList.add("hidden"), 160);
    inp.onkeydown = (e) => {
      if (e.key === "Enter" && inp.value.trim()) {
        box.classList.add("hidden");
        onSelect(inp.value.trim());
      }
    };
  }

  // --- 6A. VISUAL SWAP ---
  function populateWbSwapGrades() {
    const campus = document.getElementById("wbSwapCampus").value;
    const grades = [...new Set((window.state?.allClasses || []).filter((c) => c.campus === campus).map((c) => c.grade))];
    const gSel = document.getElementById("wbSwapGrade");
    gSel.innerHTML = grades.map((g) => `<option value="${esc(g)}">${esc(g)}</option>`).join("");
    populateWbSwapClasses();
  }

  function populateWbSwapClasses() {
    const campus = document.getElementById("wbSwapCampus").value;
    const grade = document.getElementById("wbSwapGrade").value;
    const classes = (window.state?.allClasses || []).filter((c) => c.campus === campus && c.grade === grade);
    const cSel = document.getElementById("wbSwapClass");
    cSel.innerHTML = classes.map((c) => `<option value="${esc(c.class_label)}">${esc(c.class_label)}</option>`).join("");
    wbSwapSel = null;
    wbSwapResult = null;
    loadWbSwapClass();
  }

  async function loadWbSwapClass() {
    const campus = document.getElementById("wbSwapCampus").value;
    const cls = document.getElementById("wbSwapClass").value;
    if (!campus || !cls) return;
    try {
      wbSwapClassData = await apiGet(`/api/class/${encodeURIComponent(campus)}/${encodeURIComponent(cls)}`);
      renderWbSwapGrid();
    } catch (e) {
      document.getElementById("wbSwapGridWrap").innerHTML = `<div class="empty-state">${esc(e.message)}</div>`;
    }
  }

  async function runWbSwapCheck(day, period, teacher) {
    const campus = document.getElementById("wbSwapCampus").value;
    const cls = document.getElementById("wbSwapClass").value;
    const wt = document.getElementById("wbSwapWeek").value;
    wbSwapSel = { day, period, teacher };
    try {
      wbSwapResult = await apiGet(
        `/api/visual-swap?campus=${encodeURIComponent(campus)}&class_label=${encodeURIComponent(cls)}&day=${day}&period=${period}&teacher=${encodeURIComponent(teacher || "")}&week_type=${wt}&scope=${wbSwapScope}`
      );
      renderWbSwapGrid();
    } catch (e) {
      showToast(e.message);
    }
  }

  function renderWbSwapGrid() {
    const wrap = document.getElementById("wbSwapGridWrap");
    const banner = document.getElementById("wbSwapBanner");
    const wxBox = document.getElementById("wbSwapWechatBox");
    if (!wbSwapClassData || !wrap) return;

    const cg = wbSwapClassData;
    const cellMap = {};
    let maxP = 8;
    (cg.cells || []).forEach((c) => {
      cellMap[`${c.day}-${c.period}`] = c;
      if (c.period > maxP) maxP = c.period;
    });
    const todayWd = new Date().getDay();
    const marks = wbSwapResult?.ok ? wbSwapResult.marks || {} : {};

    if (wbSwapResult?.ok) {
      banner.innerHTML = `🎯 已选 <b>${esc(cg.class_label)} ${WD_FULL[wbSwapResult.day]}第${wbSwapResult.period}节 ${esc(wbSwapResult.subject)}</b>（教师：<b>${esc(wbSwapResult.teacher)}</b>）｜
        <b style="color:#059669">✓ 可调 ${wbSwapResult.ok_count} 节</b> · <b style="color:#dc2626">✗ 冲突 ${wbSwapResult.bad_count} 节</b>
        （悬停任意带标记卡片查看双向冲突原因与市教研提示；点击绿色卡片可复制微信调课话术）`;
    } else {
      banner.innerHTML = `👆 <b>${esc(cg.campus)} ${esc(cg.class_label)}</b>：点击下方任意一节课，立即标注${wbSwapScope === "day" ? "当天" : "全周"}本班其他节次的可调状态（<b style="color:#059669">■绿 可调</b> / <b style="color:#dc2626">■红 冲突</b>）。`;
      wxBox.classList.add("hidden");
    }

    let html = `<table class="wb-table"><thead><tr><th class="tc-head">节次 / 时间</th>`;
    for (let d = 1; d <= 5; d++) {
      const clsH = `${todayWd === d ? "today-head" : ""} ${wbSwapSel?.day === d ? "swap-day-head" : ""}`;
      html += `<th class="${clsH}">${WD_FULL[d]}${todayWd === d ? "·今" : ""}</th>`;
    }
    html += `</tr></thead><tbody>`;

    for (let p = 1; p <= maxP; p++) {
      const part = p <= 4 ? "am" : p <= 8 ? "pm" : "eve";
      const sample = cellMap[`2-${p}`] || cellMap[`1-${p}`];
      const tLbl = sample?.time?.label || "";
      html += `<tr><td class="wb-tc ${part}"><strong>第${p}节</strong><span>${esc(tLbl)}</span></td>`;
      for (let d = 1; d <= 5; d++) {
        const k = `${d}-${p}`;
        const cell = cellMap[k];
        if (!cell) {
          html += `<td><div class="wb-card empty">—</div></td>`;
          continue;
        }
        const subj = cell.raw_token || "—";
        const teachers = (cell.teachers || []).join("、");
        const isPicked = wbSwapSel && wbSwapSel.day === d && wbSwapSel.period === p;
        const mk = !isPicked ? marks[k] : null;
        const stCls = isPicked ? "picked" : mk ? `swap-${mk.state}` : "";
        const badge = mk
          ? `<span class="swap-mark ${mk.state}">${mk.state === "ok" ? "✓" : mk.state === "bad" ? "✗" : "?"}</span>`
          : "";
        let tipAttr = "";
        if (mk) {
          const tipHtml = `<div class="tip-h">🔄 ${WD_SHORT[d]}第${p}节 · ${esc(subj)}（${esc(teachers || "未录入")}）</div>
            <div>${esc(mk.reason)}</div>
            ${mk.jiaoyan_note ? `<div class="tip-jy">ℹ️ ${esc(mk.jiaoyan_note)}</div>` : ""}`;
          tipAttr = `data-tip="${esc(tipHtml)}"`;
        }
        html += `<td><div class="wb-card clickable ${subjectClass(subj)} ${stCls}" data-d="${d}" data-p="${p}" data-t="${esc((cell.teachers || [])[0] || "")}" data-ok="${mk?.state === "ok" ? "1" : ""}" ${tipAttr}>
          <div>${esc(subj)}</div>
          ${teachers ? `<div class="wb-sub">👤 ${esc(teachers)}</div>` : ""}
          ${badge}
        </div></td>`;
      }
      html += `</tr>`;
    }
    html += `</tbody></table>`;
    wrap.innerHTML = html;

    wrap.querySelectorAll(".wb-card.clickable").forEach((card) => {
      card.onclick = () => {
        const d = Number(card.dataset.d);
        const p = Number(card.dataset.p);
        const mk = marks[`${d}-${p}`];
        if (mk && mk.state === "ok" && mk.wechat_message) {
          wxBox.innerHTML = `<div><b>💬 可直接复制发送的调课话术：</b><div style="margin-top:4px">${esc(mk.wechat_message)}</div></div>
            <button class="btn-primary btn-xs" id="copyWxSwapBtn">复制话术</button>`;
          wxBox.classList.remove("hidden");
          document.getElementById("copyWxSwapBtn").onclick = () => {
            navigator.clipboard?.writeText(mk.wechat_message);
            showToast("已复制调课沟通话术");
          };
          return;
        }
        wxBox.classList.add("hidden");
        runWbSwapCheck(d, p, card.dataset.t);
      };
    });
    bindRichTips(wrap);
  }

  // --- 6B. OPEN-CLASS HEATMAP ---
  async function loadWbOpenClass(teacherName, keepFilters = false) {
    const tName = (teacherName || document.getElementById("wbOpenTeacher").value || "").trim();
    if (!tName) return;
    const campus = keepFilters ? document.getElementById("wbOpenCampus").value : "";
    const grade = keepFilters ? document.getElementById("wbOpenGrade").value : "";
    const subject = keepFilters ? document.getElementById("wbOpenSubject").value : "";
    const tol = document.getElementById("wbOpenTol").value;
    const wt = document.getElementById("wbOpenWeek").value;
    wbOpenSel = null;
    wbOpenSwapMarks = null;
    try {
      const data = await apiGet(
        `/api/open-class?teacher=${encodeURIComponent(tName)}&campus=${encodeURIComponent(campus)}&grade=${encodeURIComponent(grade)}&subject=${encodeURIComponent(subject)}&tolerance=${tol}&week_type=${wt}`
      );
      if (!data.ok) {
        document.getElementById("wbOpenGridWrap").innerHTML = `<div class="empty-state">${esc(data.error)}</div>`;
        return;
      }
      wbOpenData = data;
      const cSel = document.getElementById("wbOpenCampus");
      const gSel = document.getElementById("wbOpenGrade");
      const sSel = document.getElementById("wbOpenSubject");
      cSel.innerHTML = (data.campuses || []).map((x) => `<option value="${esc(x)}" ${x === data.campus ? "selected" : ""}>${esc(x)}</option>`).join("");
      gSel.innerHTML = (data.grades || []).map((x) => `<option value="${esc(x)}" ${x === data.grade ? "selected" : ""}>${esc(x)}</option>`).join("");
      sSel.innerHTML = (data.subjects || []).map((x) => `<option value="${esc(x)}" ${x === data.subject ? "selected" : ""}>${esc(x)}</option>`).join("");
      renderWbOpenGrid();
    } catch (e) {
      showToast(e.message);
    }
  }

  async function selectOpenClassSlot(day, period) {
    if (!wbOpenData) return;
    if (wbOpenSel && wbOpenSel.day === day && wbOpenSel.period === period) {
      wbOpenSel = null;
      wbOpenSwapMarks = null;
      renderWbOpenGrid();
      return;
    }
    wbOpenSel = { day, period };
    const cell = wbOpenData.cells[`${day}-${period}`];
    // Pick the class this teacher teaches at (day, period), or their first class in that campus/grade
    let targetClass = cell?.hits?.[0] || "";
    if (!targetClass) {
      const anyHit = Object.values(wbOpenData.cells).find((c) => c.hits && c.hits.length);
      targetClass = anyHit ? anyHit.hits[0] : "";
    }
    if (targetClass) {
      try {
        wbOpenSwapMarks = await apiGet(
          `/api/visual-swap?campus=${encodeURIComponent(wbOpenData.campus)}&class_label=${encodeURIComponent(targetClass)}&day=${day}&period=${period}&teacher=${encodeURIComponent(wbOpenData.teacher)}&week_type=${wbOpenData.week_type}&scope=day`
        );
      } catch {
        wbOpenSwapMarks = null;
      }
    } else {
      wbOpenSwapMarks = null;
    }
    renderWbOpenGrid();
  }

  function renderWbOpenGrid() {
    const wrap = document.getElementById("wbOpenGridWrap");
    const banner = document.getElementById("wbOpenBanner");
    const tblWrap = document.getElementById("wbOpenSwapTableWrap");
    if (!wbOpenData || !wrap) return;

    const d = wbOpenData;
    const todayWd = new Date().getDay();
    const marks = wbOpenSwapMarks?.ok ? wbOpenSwapMarks.marks || {} : {};

    banner.innerHTML = `🎤 <b>${esc(d.teacher)}</b>（${esc(d.campus)} · ${esc(d.grade)} · ${esc(d.subject)}）｜同备课组同事 <b>${d.colleague_count}</b> 人，
      全周 <b style="color:#059669">${d.fit_count}/${d.total_slots}</b> 节适合开课（容忍最多 ${d.tolerance} 人不能听）。颜色越绿＝能听同事越多；悬停看两张卡片，点击任意节查当天调课可行性。`;

    let html = `<table class="wb-table"><thead><tr><th class="tc-head">节次 / 时间</th>`;
    for (let wd = 1; wd <= 5; wd++) {
      html += `<th class="${todayWd === wd ? "today-head" : ""}">${WD_FULL[wd]}${todayWd === wd ? "·今" : ""}</th>`;
    }
    html += `</tr></thead><tbody>`;

    d.periods.forEach((pRow) => {
      const p = pRow.period;
      html += `<tr><td class="wb-tc ${pRow.part}"><strong>${pRow.label}</strong><span>${esc(pRow.time_label)}</span></td>`;
      for (let wd = 1; wd <= 5; wd++) {
        const k = `${wd}-${p}`;
        const c = d.cells[k];
        const col = heatColor(c.ratio);
        const isSel = wbOpenSel && wbOpenSel.day === wd && wbOpenSel.period === p;
        const mk = wbOpenSel && wd === wbOpenSel.day && !isSel ? marks[k] : null;
        const swMark = mk
          ? `<span class="swap-mark left ${mk.state}">${mk.state === "ok" ? "✓" : mk.state === "bad" ? "✗" : "?"}</span>`
          : "";
        const mainTxt = c.hits.length ? c.hits.join(" · ") : "";

        let tipHtml = `<div class="tip-h">🎤 ${WD_SHORT[wd]}第${p}节${mainTxt ? ` · ${esc(mainTxt)}` : ""}</div>`;
        tipHtml += `<div class="tip-card"><b>🎧 同组能否来听（${c.can.length}/${c.total}）</b>
          <div style="margin-top:4px">✅ 能听：${c.can.length ? c.can.map((n) => `<span class="tip-nm yes">${esc(n)}</span>`).join("") : "无"}</div>
          <div style="margin-top:4px">⛔ 有课：${c.cannot.length ? c.cannot.map((x) => `<span class="tip-nm no">${esc(x.name)}</span> <small>${esc(x.why)}</small>`).join("<br>") : "无"}</div>
          <div style="margin-top:4px">${c.fits ? "🟢 适合开课" : "⚪ 超出容忍人数"}</div>
          ${c.jiaoyan?.length ? `<div class="tip-jy">ℹ️ 市教研时段：${esc(c.jiaoyan.join("、"))}</div>` : ""}
        </div>`;
        if (mk) {
          tipHtml += `<div class="tip-card"><b>🔄 当天调课判断</b><div style="margin-top:3px">${esc(mk.reason)}</div>${mk.jiaoyan_note ? `<div class="tip-jy">ℹ️ ${esc(mk.jiaoyan_note)}</div>` : ""}</div>`;
        }

        html += `<td><div class="wb-card clickable ${isSel ? "picked" : ""} ${mk ? `swap-${mk.state}` : ""}"
          data-d="${wd}" data-p="${p}" data-tip="${esc(tipHtml)}"
          style="background:${col.bg};border-color:${col.bd};color:${col.fg}">
          <div style="font-size:12.5px">${esc(mainTxt)}</div>
          <span class="open-badge">${c.can.length}/${c.total}</span>
          ${swMark}
        </div></td>`;
      }
      html += `</tr>`;
    });
    html += `</tbody></table>`;
    wrap.innerHTML = html;

    wrap.querySelectorAll(".wb-card.clickable").forEach((card) => {
      card.onclick = () => selectOpenClassSlot(Number(card.dataset.d), Number(card.dataset.p));
    });
    bindRichTips(wrap);

    // Bottom breakdown table when a slot is selected
    if (wbOpenSel && wbOpenSwapMarks?.ok) {
      const rows = Object.values(marks).sort((a, b) => a.period - b.period);
      tblWrap.innerHTML = `<div class="wb-banner" style="margin-bottom:8px">🔄 已选 <b>${esc(wbOpenSwapMarks.class_label)} ${WD_SHORT[wbOpenSel.day]}第${wbOpenSel.period}节</b>（当天逐节调课判断：可调 ${wbOpenSwapMarks.ok_count} / 冲突 ${wbOpenSwapMarks.bad_count}）</div>
        <table class="data-table"><thead><tr><th>目标节次</th><th>科目与教师</th><th>能否调</th><th>判断说明</th></tr></thead><tbody>
        ${rows
          .map((r) => `<tr>
            <td>第${r.period}节</td>
            <td>${esc(r.subject)}（${esc((r.teachers || []).join("、") || "—")}）</td>
            <td><span class="swap-mark ${r.state}" style="position:static">${r.state === "ok" ? "✓ 可调" : r.state === "bad" ? "✗ 不可调" : "? 待补录"}</span></td>
            <td>${esc(r.reason)}${r.jiaoyan_note ? `<div style="color:var(--warn);font-size:12px">${esc(r.jiaoyan_note)}</div>` : ""}</td>
          </tr>`)
          .join("")}
        </tbody></table>`;
    } else {
      tblWrap.innerHTML = "";
    }
  }

  // --- 6C. GROUP LEADER VIEW ---
  async function loadWbLeader(keepGrade = false, keepSubject = false) {
    const campus = document.getElementById("wbLeaderCampus").value;
    const grade = keepGrade ? document.getElementById("wbLeaderGrade").value : "";
    const subject = keepSubject ? document.getElementById("wbLeaderSubject").value : "";
    const wt = document.getElementById("wbLeaderWeek").value;
    try {
      const data = await apiGet(
        `/api/group-schedule?campus=${encodeURIComponent(campus)}&grade=${encodeURIComponent(grade)}&subject=${encodeURIComponent(subject)}&week_type=${wt}`
      );
      const gSel = document.getElementById("wbLeaderGrade");
      const sSel = document.getElementById("wbLeaderSubject");
      gSel.innerHTML = (data.grades || []).map((x) => `<option value="${esc(x)}" ${x === data.grade ? "selected" : ""}>${esc(x)}</option>`).join("");
      sSel.innerHTML = (data.subjects || []).map((x) => `<option value="${esc(x)}" ${x === data.subject ? "selected" : ""}>${esc(x)}</option>`).join("");
      renderWbLeaderGrid(data);
    } catch (e) {
      showToast(e.message);
    }
  }

  function renderWbLeaderGrid(data) {
    const wrap = document.getElementById("wbLeaderGridWrap");
    const banner = document.getElementById("wbLeaderBanner");
    const hiInfo = document.getElementById("wbLeaderHiInfo");
    if (!wrap) return;

    banner.innerHTML = `📚 <b>${esc(data.campus)} · ${esc(data.grade)} · ${esc(data.subject)}备课组</b>（共 <b>${data.teachers.length}</b> 位教师）｜点击任意教师姓名高亮其全周授课，再点取消。`;
    hiInfo.innerHTML = wbLeaderHi
      ? `当前高亮：<b style="color:${teacherColor(wbLeaderHi)}">${esc(wbLeaderHi)}</b> <button class="btn-outline btn-xs" id="clearLeaderHiBtn">清除</button>`
      : "";
    const clrBtn = document.getElementById("clearLeaderHiBtn");
    if (clrBtn) clrBtn.onclick = () => { wbLeaderHi = ""; renderWbLeaderGrid(data); };

    const todayWd = new Date().getDay();
    let html = `<table class="wb-table"><thead><tr><th class="tc-head">节次 / 时间</th>`;
    for (let wd = 1; wd <= 5; wd++) {
      html += `<th class="${todayWd === wd ? "today-head" : ""}">${WD_FULL[wd]}${todayWd === wd ? "·今" : ""}</th>`;
    }
    html += `</tr></thead><tbody>`;

    (data.periods || []).forEach((pRow) => {
      const p = pRow.period;
      html += `<tr><td class="wb-tc ${pRow.part}"><strong>${pRow.label}</strong><span>${esc(pRow.time_label)}</span></td>`;
      for (let wd = 1; wd <= 5; wd++) {
        const list = data.grid[`${wd}-${p}`] || [];
        if (!list.length) {
          html += `<td><div class="wb-card empty">—</div></td>`;
          continue;
        }
        const hit = wbLeaderHi && list.some((x) => x.teacher === wbLeaderHi);
        const dim = wbLeaderHi && !hit;
        const inner = list
          .map((x) => {
            const col = teacherColor(x.teacher);
            const isHi = wbLeaderHi === x.teacher;
            return `<span class="leader-pair ${isHi ? "hi" : ""} ${wbLeaderHi && !isHi ? "dim" : ""}" data-t="${esc(x.teacher)}">
              <span class="leader-name" style="color:${col}">${esc(x.teacher)}</span>
              <span class="leader-cls">${esc(x.classes.join("、"))}</span>
            </span>`;
          })
          .join("");
        html += `<td><div class="wb-card wb-leader-card ${subjectClass(data.subject)} ${hit ? "hit-card" : ""} ${dim ? "dim-card" : ""}">
          <div class="leader-grid">${inner}</div>
        </div></td>`;
      }
      html += `</tr>`;
    });
    html += `</tbody></table>`;
    wrap.innerHTML = html;

    wrap.querySelectorAll(".leader-pair[data-t]").forEach((el) => {
      el.onclick = () => {
        const n = el.dataset.t;
        wbLeaderHi = wbLeaderHi === n ? "" : n;
        renderWbLeaderGrid(data);
      };
    });
  }

  // --- 6D. OBSERVER VIEW ---
  async function loadWbObserver() {
    const a = document.getElementById("wbObsA").value.trim();
    const b = document.getElementById("wbObsB").value.trim();
    const wt = document.getElementById("wbObsWeek").value;
    const wrap = document.getElementById("wbObsGridWrap");
    const banner = document.getElementById("wbObsBanner");
    if (!a || !b) {
      wrap.innerHTML = `<div class="empty-state">请输入「听课人」与「被听课人」姓名后点击对比课表。</div>`;
      return;
    }
    try {
      const data = await apiGet(`/api/observer?observer=${encodeURIComponent(a)}&observed=${encodeURIComponent(b)}&week_type=${wt}`);
      if (!data.ok) {
        wrap.innerHTML = `<div class="empty-state">${esc(data.error)}</div>`;
        return;
      }
      banner.innerHTML = `🔍 听课人 <b>${esc(data.observer)}</b> ← 被听课人 <b>${esc(data.observed)}</b>｜
        <b style="color:#059669">✓ 可听课 ${data.ok_count} 节</b> · <b style="color:#dc2626">⚠ 时间冲突 ${data.conflict_count} 节</b>`;

      const todayWd = new Date().getDay();
      let html = `<table class="wb-table"><thead><tr><th class="tc-head">节次 / 时间</th>`;
      for (let wd = 1; wd <= 5; wd++) {
        html += `<th class="${todayWd === wd ? "today-head" : ""}">${WD_FULL[wd]}${todayWd === wd ? "·今" : ""}</th>`;
      }
      html += `</tr></thead><tbody>`;

      const fmtSlots = (arr) => arr.map((x) => `${x.class_label} ${x.subject}`).join("、");
      (data.periods || []).forEach((pRow) => {
        const p = pRow.period;
        html += `<tr><td class="wb-tc ${pRow.part}"><strong>${pRow.label}</strong><span>${esc(pRow.time_label)}</span></td>`;
        for (let wd = 1; wd <= 5; wd++) {
          const c = data.cells[`${wd}-${p}`];
          if (c.status === "empty") {
            html += `<td><div class="obs-card empty">—</div></td>`;
          } else if (c.status === "ok") {
            html += `<td><div class="obs-card ok"><div><b>${esc(data.observed)}</b>：${esc(fmtSlots(c.observed))}</div><small>✓ 可听课</small></div></td>`;
          } else if (c.status === "conflict") {
            html += `<td><div class="obs-card conflict"><div><b>被听：</b>${esc(fmtSlots(c.observed))}</div><div><b>听课：</b>${esc(fmtSlots(c.observer))}</div><small>⚠ 时间冲突</small></div></td>`;
          } else {
            html += `<td><div class="obs-card no-class"><div><b>${esc(data.observer)}</b>：${esc(fmtSlots(c.observer))}</div><small>被听课人无课</small></div></td>`;
          }
        }
        html += `</tr>`;
      });
      html += `</tbody></table>`;
      wrap.innerHTML = html;
    } catch (e) {
      showToast(e.message);
    }
  }

  // ==================== 7. INIT & EVENT BINDING ====================
  function initToolkit() {
    applyTheme();

    // Theme modal controls
    const themeMask = document.getElementById("themeMask");
    document.getElementById("themeOpenBtn")?.addEventListener("click", () => {
      renderThemeModal();
      themeMask.classList.remove("hidden");
    });

    // Contact modal & batch importer controls
    loadAllContacts();
    const contactMask = document.getElementById("contactMask");
    const closeContact = () => contactMask?.classList.add("hidden");
    document.getElementById("cmCloseBtn")?.addEventListener("click", closeContact);
    document.getElementById("cmCancelBtn")?.addEventListener("click", closeContact);
    contactMask?.addEventListener("click", (e) => { if (e.target === contactMask) closeContact(); });
    document.getElementById("cmJumpScheduleBtn")?.addEventListener("click", () => {
      const target = activeContactTeacher;
      closeContact();
      if (target && window.switchView && window.openTeacherDetail) {
        window.switchView("teacher");
        window.openTeacherDetail(target);
      }
    });
    document.getElementById("cmSaveBtn")?.addEventListener("click", async () => {
      if (!activeContactTeacher) return;
      const payload = {
        phone: document.getElementById("cmPhone").value.trim(),
        short_phone: document.getElementById("cmShort").value.trim(),
        office: document.getElementById("cmOffice").value.trim(),
        remark: document.getElementById("cmRemark").value.trim(),
      };
      try {
        const res = await fetch(`/api/contacts/${encodeURIComponent(activeContactTeacher)}`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "保存失败");
        if (data.contact && Object.keys(data.contact).length) {
          contactsCache[activeContactTeacher] = data.contact;
        } else {
          delete contactsCache[activeContactTeacher];
        }
        renderContactQuickCard(activeContactTeacher, data.contact || {});
        const stEl = document.getElementById("contactImportStatus");
        if (stEl) stEl.textContent = `已录入 ${Object.keys(contactsCache).length} 位教师联系方式`;
        // Refresh profile card if currently viewing this teacher
        if (window.state?.currentTeacher?.name === activeContactTeacher && window.openTeacherDetail) {
          window.openTeacherDetail(activeContactTeacher);
        }
        showToast(`已保存 ${activeContactTeacher} 的联系方式`);
      } catch (err) {
        showToast(err.message || "保存失败");
      }
    });
    document.getElementById("teacherContactBtn")?.addEventListener("click", () => {
      const tName = window.state?.currentTeacher?.name;
      if (tName) openTeacherContactModal(tName);
    });
    const syncPortalCtBtn = document.getElementById("syncPortalContactsBtn");
    syncPortalCtBtn?.addEventListener("click", async () => {
      const oldTxt = syncPortalCtBtn.textContent;
      syncPortalCtBtn.disabled = true;
      syncPortalCtBtn.textContent = "⏳ 正在从学校平台同步...";
      try {
        const res = await fetch("/api/contacts/sync-portal", { method: "POST" });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "同步失败");
        await loadAllContacts();
        showToast(
          `学校通讯录同步成功：拉取 ${data.fetched_count} 人，课表教师已匹配 ${data.timetable_matched}/${data.timetable_teachers} 人`
        );
      } catch (err) {
        showToast(err.message || "同步学校通讯录失败");
      } finally {
        syncPortalCtBtn.disabled = false;
        syncPortalCtBtn.textContent = oldTxt;
      }
    });
    const ctImportFile = document.getElementById("contactImportFile");
    document.getElementById("contactImportBtn")?.addEventListener("click", () => ctImportFile?.click());
    ctImportFile?.addEventListener("change", async () => {
      const f = ctImportFile.files?.[0];
      if (!f) return;
      ctImportFile.value = "";
      const fd = new FormData();
      fd.append("file", f);
      try {
        const res = await fetch("/api/contacts/import", { method: "POST", body: fd });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "导入失败");
        await loadAllContacts();
        showToast(`通讯录导入成功：新增 ${data.imported_count} 位，更新 ${data.updated_count} 位（共 ${data.total_contacts} 位）`);
      } catch (err) {
        showToast(err.message || "导入失败");
      }
    });
    const closeTheme = () => themeMask.classList.add("hidden");
    document.getElementById("themeCloseBtn")?.addEventListener("click", closeTheme);
    document.getElementById("themeDoneBtn")?.addEventListener("click", closeTheme);
    themeMask?.addEventListener("click", (e) => { if (e.target === themeMask) closeTheme(); });
    document.getElementById("themeResetBtn")?.addEventListener("click", () => {
      themeState = { id: "default", custom: {} };
      applyTheme();
      saveTheme();
      renderThemeModal();
    });

    // Base date + live status + duty panel
    const bdInp = document.getElementById("semesterBaseDate");
    if (bdInp) {
      bdInp.value = baseDate;
      bdInp.onchange = () => {
        baseDate = bdInp.value || "2026-08-31";
        localStorage.setItem(BASE_DATE_KEY, baseDate);
        updateLiveStatusAndHighlight();
      };
    }
    document.getElementById("dutyGradeSelect")?.addEventListener("change", (e) => {
      dutyGrade = Number(e.target.value);
      dutyWeekIdx = dutyTodayWeekIdx(dutyGrade);
      if (dutyOpen) renderDutyWeekPanel();
    });
    document.getElementById("dutyWeekToggleBtn")?.addEventListener("click", () => {
      dutyOpen = !dutyOpen;
      document.getElementById("dwPanel").classList.toggle("hidden", !dutyOpen);
      if (dutyOpen) {
        dutyWeekIdx = dutyTodayWeekIdx(dutyGrade);
        renderDutyWeekPanel();
      }
    });
    document.getElementById("dwClose")?.addEventListener("click", () => {
      dutyOpen = false;
      document.getElementById("dwPanel").classList.add("hidden");
    });
    document.getElementById("dwPrev")?.addEventListener("click", () => {
      dutyWeekIdx = Math.max(0, (dutyWeekIdx ?? 0) - 1);
      renderDutyWeekPanel();
    });
    document.getElementById("dwThis")?.addEventListener("click", () => {
      dutyWeekIdx = dutyTodayWeekIdx(dutyGrade);
      renderDutyWeekPanel();
    });
    document.getElementById("dwNext")?.addEventListener("click", () => {
      const maxIdx = (DUTY_DATA[dutyGrade] || DUTY_DATA[2]).length - 1;
      dutyWeekIdx = Math.min(maxIdx, (dutyWeekIdx ?? 0) + 1);
      renderDutyWeekPanel();
    });

    // Fullscreen buttons
    bindFullscreenButton("teacherFullscreenBtn", "teacherTimetableCard");
    bindFullscreenButton("classFullscreenBtn", "view-classes");
    bindFullscreenButton("wbSwapFullscreenBtn", "wb-swap");

    // Class Timetable: week/day split & show/hide teacher names
    const dayChipsBox = document.getElementById("classDayChips");
    if (dayChipsBox) {
      dayChipsBox.innerHTML = [1, 2, 3, 4, 5]
        .map((d) => `<button class="chip ${d === classDay ? "active" : ""}" data-day="${d}">${WD_SHORT[d]}</button>`)
        .join("");
      dayChipsBox.querySelectorAll("button").forEach((b) => {
        b.onclick = () => { classDay = Number(b.dataset.day); syncClassLayoutUI(); };
      });
    }
    document.querySelectorAll("#classLayoutSeg .seg-btn").forEach((b) => {
      b.onclick = () => {
        document.querySelectorAll("#classLayoutSeg .seg-btn").forEach((x) => x.classList.remove("active"));
        b.classList.add("active");
        classLayout = b.dataset.layout;
        syncClassLayoutUI();
      };
    });
    ["classCampusSelect", "classGradeSelect", "classPickerSelect"].forEach((id) => {
      document.getElementById(id)?.addEventListener("change", () => {
        if (classLayout === "day") setTimeout(renderClassDayColumns, 80);
      });
    });
    const tBtn = document.getElementById("toggleClassTeacherBtn");
    if (tBtn) {
      tBtn.onclick = () => {
        showClassTeachers = !showClassTeachers;
        tBtn.textContent = showClassTeachers ? "👤 姓名：开" : "👤 姓名：关";
        document.getElementById("view-classes")?.classList.toggle("hide-class-teachers", !showClassTeachers);
      };
    }

    // Workbench sub-tabs
    document.querySelectorAll("#wbSubTabSeg .seg-btn").forEach((b) => {
      b.onclick = () => {
        document.querySelectorAll("#wbSubTabSeg .seg-btn").forEach((x) => x.classList.remove("active"));
        b.classList.add("active");
        wbActiveTab = b.dataset.wb;
        ["swap", "open", "leader", "observer"].forEach((k) => {
          document.getElementById(`wb-${k}`)?.classList.toggle("hidden", k !== wbActiveTab);
        });
        if (wbActiveTab === "leader" && !document.getElementById("wbLeaderGridWrap").innerHTML) {
          loadWbLeader(false, false);
        }
        if (wbActiveTab === "open" && !document.getElementById("wbOpenTeacher").value) {
          const defT = window.state?.currentTeacher?.name || window.state?.pinnedTeacher || "";
          if (defT) {
            document.getElementById("wbOpenTeacher").value = defT;
            loadWbOpenClass(defT, false);
          }
        }
      };
    });

    // Visual Swap bindings
    document.getElementById("wbSwapCampus")?.addEventListener("change", populateWbSwapGrades);
    document.getElementById("wbSwapGrade")?.addEventListener("change", populateWbSwapClasses);
    document.getElementById("wbSwapClass")?.addEventListener("change", () => { wbSwapSel = null; wbSwapResult = null; loadWbSwapClass(); });
    document.getElementById("wbSwapWeek")?.addEventListener("change", () => {
      if (wbSwapSel) runWbSwapCheck(wbSwapSel.day, wbSwapSel.period, wbSwapSel.teacher);
    });
    document.querySelectorAll("#wbSwapScopeSeg .seg-btn").forEach((b) => {
      b.onclick = () => {
        document.querySelectorAll("#wbSwapScopeSeg .seg-btn").forEach((x) => x.classList.remove("active"));
        b.classList.add("active");
        wbSwapScope = b.dataset.scope;
        if (wbSwapSel) runWbSwapCheck(wbSwapSel.day, wbSwapSel.period, wbSwapSel.teacher);
        else renderWbSwapGrid();
      };
    });

    // Open-class bindings
    bindTeacherAutocomplete("wbOpenTeacher", "wbOpenSug", (name) => loadWbOpenClass(name, false));
    ["wbOpenCampus", "wbOpenGrade", "wbOpenSubject", "wbOpenTol", "wbOpenWeek"].forEach((id) => {
      document.getElementById(id)?.addEventListener("change", () => loadWbOpenClass(null, true));
    });

    // Leader bindings
    document.getElementById("wbLeaderCampus")?.addEventListener("change", () => { wbLeaderHi = ""; loadWbLeader(false, false); });
    document.getElementById("wbLeaderGrade")?.addEventListener("change", () => { wbLeaderHi = ""; loadWbLeader(true, false); });
    document.getElementById("wbLeaderSubject")?.addEventListener("change", () => { wbLeaderHi = ""; loadWbLeader(true, true); });
    document.getElementById("wbLeaderWeek")?.addEventListener("change", () => loadWbLeader(true, true));

    // Observer bindings
    bindTeacherAutocomplete("wbObsA", "wbObsASug", () => { if (document.getElementById("wbObsB").value.trim()) loadWbObserver(); });
    bindTeacherAutocomplete("wbObsB", "wbObsBSug", () => { if (document.getElementById("wbObsA").value.trim()) loadWbObserver(); });
    document.getElementById("wbObsCompareBtn")?.addEventListener("click", loadWbObserver);
    document.getElementById("wbObsWeek")?.addEventListener("change", loadWbObserver);

    // Wait briefly for app.js to finish loading allClasses, then initialize workbench defaults
    const bootWb = () => {
      if (window.state?.allClasses?.length) {
        populateWbSwapGrades();
      } else {
        setTimeout(bootWb, 250);
      }
    };
    bootWb();

    // Refresh live status & duty ticker periodically (and after teacher changes)
    updateLiveStatusAndHighlight();
    refreshDutyTicker();
    setInterval(() => {
      updateLiveStatusAndHighlight();
      refreshDutyTicker();
    }, 30000);
    // Re-apply highlight right after user clicks into a teacher/class timetable
    document.addEventListener("click", () => {
      setTimeout(() => {
        updateLiveStatusAndHighlight();
        refreshDutyTicker();
      }, 280);
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initToolkit);
  } else {
    initToolkit();
  }
})();
