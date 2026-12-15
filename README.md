# 厦门六中 · 教师课表与监考时间查询系统

面向厦门六中（**东渡校区**、**同安校区**、**初中部**）的一站式教师课表与监考查询平台。自动汇总三校区学期主课程表、作息时间表及各类期中/月考监考表，并支持直连学校通知平台实现**后台全自动实时同步**。

> 📘 **详细安装部署教程（含 macOS / Windows / Linux 服务器 / Docker / 开机自启 / 手机推送配置）** 请阅读 👉 [**DEPLOY.md**](./DEPLOY.md)
>
> 🤖 **AI Agent / MCP 工具接入指南（支持 Hermes Agent、Claude Desktop、Cursor、Antigravity，含新监考自动提醒 Cron 模板）** 请阅读 👉 [**MCP.md**](./MCP.md)

---

## 核心特性

- **极速全局教师搜索**：按教师姓名、学科、班级秒查全校课表与监考安排；支持校区筛选与 **「设为我的课表」** 一键置顶。
- **三校区课表与作息精准解析**：
  - 兼容 **东渡校区**（`.xls` 单表式 + 高三周六 A/B/C 表）、**同安校区**（`.xlsx` 任课表+课程表双表式）、**初中部**（初一/初二平行班/博雅书院/初三）。
  - 完整支持 **单双周课**（`通/心`、`英/语`、`政/地`、`音/物`、`化音`、`历美` 等，支持「全部周 / 仅单周 / 仅双周」切换）、合并格高三辅导课、男女分组体育与走班聚合。
  - 自动匹配各校区/年级的精确上下课作息时间（区分周一与周二至周五、高一二与高三、初一二与初三）。
- **跨年段监考汇总 + 智能撞课提醒**：
  - 统一汇总 **监考 / 机动监考 / 主考 / 副主考 / 巡考 / 备课组长**，识别高二/高三「选科一+选科二」连场监考，自动提取领卷地点与提前领卷要求。
  - 自动核对常规周课表时间，精准区分 **红色「跨年段撞课（需提前调课）」** 与 **灰色「同年段原课（考试停课）」**。
  - 支持 **导出 `.ics` 日历**（导入 Apple/手机日历，内置提前 20 分钟领卷提醒）与 **A4 排版打印**。
- **监考总览 & 班级课表反查**：支持浏览全校各场考试明细，也支持按班级反查课表及任课教师，方便协调调课。
- **全自动实时同步学校通知平台**：
  - 本地复现 `https://eduxm.topeti.com` 登录协议（`SHA-1` + 国密 `SM2` 加密 + `CookieJar` 会话托管 + `/api/refreshaccesstoken` 自动保活，**不保存明文密码**）。
  - 后台定时自动巡检（默认每 5 分钟，最快可设每 1 分钟），自动过滤临时「课程表调整」、空报名模板与非监考通报；新监考表通过内容级试解析后自动入库，新学期首份主课表自动归档旧学期并无缝换新。
  - 网页通过 **SSE 实时推送** 自动刷新，支持 **浏览器桌面通知** 与 **手机 Webhook 推送**（Bark / 企业微信 / 钉钉 / 飞书机器人）。
- **AI Agent MCP 服务内置**（[MCP.md](./MCP.md)）：支持 `stdio` 与 `streamable-http` 两种标准 MCP 传输，提供 **12 个工具**（今日日程、周课表、监考查询、班级反查、空堂找代课、全站 6 栏目正文+Word/Excel/PDF 附件个人点名与培训扫描、每周五/周六《下周工作安排》与《教研活动通知》会议防漏整理、以及四合一未读提醒检查），可直接接入 **Hermes Agent** 等智能体做对话查课与定时提醒。

---

## 30 秒快速体验

### macOS / Linux

```bash
git clone https://gitee.com/queyangh/xm6z-schedule-hub.git
cd xm6z-schedule-hub
chmod +x start.sh
./start.sh
```

打开浏览器访问：<http://127.0.0.1:8060>

### Windows

1. 安装 [Python 3.10+](https://www.python.org/downloads/)（安装时勾选 `Add Python to PATH`）。
2. 下载或克隆本项目后，双击运行 **`start.bat`**。
3. 打开浏览器访问：<http://127.0.0.1:8060>

### Docker Compose

```bash
docker compose up -d --build
```

打开浏览器访问：<http://127.0.0.1:8060>

---

## 项目目录结构

```text
xm6z-schedule-hub/
├── backend/
│   ├── main.py                      # FastAPI 入口、API 路由、SSE 实时推送与静态资源服务
│   ├── parsers/
│   │   ├── workbook.py              # .xls/.xlsx 统一网格读取、合并单元格与姓名清洗
│   │   ├── bell_schedule_parser.py  # 三校区作息时间表解析器
│   │   ├── timetable_parser.py      # 东渡 / 同安 / 初中部通用课程表解析器
│   │   └── invigilation_parser.py   # 高中部（单块/选科双块）与初中部监考表解析器
│   └── services/
│       ├── store.py                 # 内存索引、走班聚合、跨年段撞课检测与 Excel 自动分类
│       ├── sm_crypto.py             # 纯 Python SM3 & 国密 SM2 (C1C3C2) 加密
│       ├── topeti_client.py         # 学校平台登录、CookieJar 会话托管、Token 续期与通知抓取
│       └── auto_sync.py             # 后台自动巡检、去重账本、新学期归档与 Webhook 推送
├── frontend/
│   ├── index.html                   # 主页面（教师查询 / 监考总览 / 班级课表 / 平台同步）
│   ├── styles.css                   # 响应式与 A4 打印样式
│   ├── app.js                       # 前端交互与 SSE 实时更新
│   └── portal-sync-bridge.js        # 学校平台站内一键同步书签脚本
├── data/
│   ├── timetables/                  # 学期主课程表 (.xls / .xlsx)
│   ├── bell_schedules/              # 校区作息时间表 (.xls / .xlsx)
│   └── invigilations/               # 期中/月考监考表 (.xls / .xlsx)
├── start.sh                         # macOS / Linux 一键启动脚本
├── start.bat                        # Windows 一键启动脚本
├── Dockerfile                       # Docker 镜像构建文件
├── docker-compose.yml               # Docker Compose 编排文件
├── pyproject.toml                   # uv / Python 项目配置
├── requirements.txt                 # pip 依赖清单
└── DEPLOY.md                        # 详细安装、部署、开机自启与运维手册
```

---

## 安全与隐私说明

- **绝不保存明文密码**：账号密码仅在本地完成 `SHA-1` + `SM2` 加密后直发 `https://eduxm.topeti.com`，本地仅以 `0600` 权限持久化活跃会话（`data/.portal_session.json`），且已加入 `.gitignore`。
- **请勿将个人登录态或敏感数据提交到公开仓库**：`.gitignore` 已默认屏蔽 `data/.portal_session.json`、`data/.auto_sync_config.json`、`data/.auto_sync_state.json` 及 `data/archive/`。

详细配置与服务器部署指南请查看 [**DEPLOY.md**](./DEPLOY.md)。
