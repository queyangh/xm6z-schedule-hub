# MCP 工具接入指南（Hermes Agent / Claude Desktop / Cursor / Antigravity）

本项目内置标准的 **Model Context Protocol (MCP)** 服务（`backend/mcp_server.py`），支持 **`stdio`**（本地进程直连）与 **`streamable-http` / `sse`**（远程 HTTP 连接）两种协议，可直接接入 **Hermes Agent**、Claude Desktop、Cursor、Windsurf、Antigravity 等各类 AI Agent，实现：

- 🗣️ **自然语言随时问课表**：*“我明天上午有几节课？”*、*“帮我查高一14班周四第4节是谁的课？”*、*“周四第7节高一还有哪位老师空堂可以代课？”*
- 🔍 **全站个人点名与培训监测**：跨「最新通知 / 一周安排 / 公开课公告 / 德育公告 / 党务公开 / 校务公开」6 大栏目，深度扫描通知正文及 **`.xlsx` / `.xls` / `.docx` / `.doc` / `.pdf`** 附件，只要出现**本人姓名**或自定义关键词（培训、会议、党员、课题等），立刻提取原文上下文片段提醒！
- 📅 **每周下周工作安排与会议防漏整理**：自动解析每周五/周六发布的《第X周工作安排.xlsx》（含学校工作安排 + 教科室教研活动）及同期《第X周教研活动通知.doc》，结合你的校区、年级、学科、班主任/段长/备课组长身份，整理出所有与你相关的会议、教研和全校事项。
- 🔔 **一站式定时巡检提醒**：配合 Hermes Agent 定时任务（Cron），调用 `check_all_school_alerts` 自动完成「新监考 + 临近监考 + 个人点名/培训附件 + 新一期下周工作安排」四合一监测（内置按教师隔离的已读去重与身份证号自动脱敏，无新内容安静跳过不打扰）。

---

## 一、提供的 MCP 工具清单（共 12 个工具 + 3 个只读资源）

| 工具名 | 作用说明 | 典型提问 / 场景 |
| :--- | :--- | :--- |
| `check_all_school_alerts` | **【定时任务首选】四合一全能提醒**：新监考表 + 临近监考 + 全站正文/附件个人点名与培训 + 新一期《第X周工作安排》，自动已读去重 | 交给 Hermes Agent 定时 Cron 自动巡检提醒 |
| `get_weekly_work_plan` | 解析每周五/周六《第X周工作安排.xlsx》与同期《第X周教研活动通知.doc》，按本人身份列出相关会议与教研 | “整理一下下周工作安排里和我有关的会议和教研” |
| `scan_personal_notices` | 深度扫描 6 大栏目近 N 天通知正文与 Word/Excel/PDF 附件，检索本人姓名、培训、会议及自定义关键词 | “最近两周学校通知和附件里有没有提到我名字的培训或名单？” |
| `get_today_agenda` | 查询某位老师今天/明天/指定日期的完整日程（当天课表 + 监考 + 撞课提醒） | “我今天有什么课和监考？” |
| `get_teacher_schedule` | 查询教师完整周课表（支持按星期、单周/双周筛选，含高三周六 A/B/C 表） | “查一下我这周（单周）的课表” |
| `get_teacher_invigilations` | 查询教师待执行或全学期监考/机动监考/主考/巡考记录 | “我接下来还有哪些监考？” |
| `search_teachers` | 按姓名、学科、班级模糊搜索教师 | “东渡校区高二有哪些化学老师？” |
| `get_class_schedule` | 按校区和班级反查完整周课表及任课教师 | “查高二1班周三有哪些课” |
| `find_free_teachers` | 查找某校区某年级在指定星期与节次**空堂没课**的老师 | “周四第7节高一哪些老师没课可以代课？” |
| `list_exams` | 列出已加载的全部考试监考表 | “本学期已导入哪些考试的监考表？” |
| `sync_school_notices` | 立即联网检查 `eduxm.topeti.com` 最新通知，自动导入新监考表/新学期主课表 | “帮我同步一下学校平台看有没有新监考表” |
| `check_invigilation_reminders` | 单独检查新监考表与未来 N 小时临近监考 | 仅需监考提醒时调用 |

只读资源（Resources）：`xm6z://overview`（全校索引概况）、`xm6z://exams`（已导入考试清单）、`xm6z://weekly-work-plan`（最新一周工作安排整理）。

> 💡 **环境变量配置**：
> - `XM6Z_DEFAULT_TEACHER`：默认教师姓名（配置后问“我的课表 / 有没有提到我的通知 / 下周和我有关的会”无需反复报姓名）。
> - `XM6Z_WATCH_KEYWORDS`（可选）：额外关注词（逗号分隔，如 `"培训,通用技术,党员,工会"`），会与系统自动识别的校区/年级/学科/班主任/段长身份自动合并匹配！

---

## 二、接入 Hermes Agent（推荐）

### 1. 配置 `~/.hermes/config.yaml`

#### 方式 A：本地 `stdio` 模式（最简单，Hermes 自动拉起）

```yaml
mcp_servers:
  xm6z_schedule:
    command: "uv"
    args:
      - "--directory"
      - "/你的项目绝对路径/xm6z-schedule-hub"
      - "run"
      - "python"
      - "-m"
      - "backend.mcp_server"
    env:
      XM6Z_DEFAULT_TEACHER: "你的姓名"
      XM6Z_WATCH_KEYWORDS: "培训,党员,教研"
```

#### 方式 B：远程 / Docker `streamable-http` 模式

先启动 HTTP MCP 服务（默认监听 `8061` 端口）：

```bash
chmod +x start-mcp.sh
./start-mcp.sh streamable-http 8061
```

在 `~/.hermes/config.yaml` 中填 URL：

```yaml
mcp_servers:
  xm6z_schedule:
    url: "http://127.0.0.1:8061/mcp"
```

### 2. 在 Hermes Agent 里配好 3 条黄金定时任务（直接复制发给 Hermes）

> 前提：先打开 Web 页面（`./start.sh` → `http://127.0.0.1:8060` →「平台同步与导入」）用学校账号密码登录一次，会话会自动持久化并续期。

1. **全天候实时监听（新监考 + 附件/正文点名 + 培训会议 + 新周安排）**：
   > 每天 8:00 到 22:00，每隔 15 分钟执行一次定时任务：调用 `xm6z_schedule` 的 `check_all_school_alerts(within_hours=24, only_unread=True)`。如果 `should_notify` 为 `true`，就把 `alert_summary` 清晰整理发给我（特别突出我的新监考时间考场、跨年段撞课提醒、通知附件点名原文以及新一周与我有关的会议）；如果为 `false` 就保持安静不要打扰我。如果 `session_warning` 提示会话过期，提醒我去 `http://127.0.0.1:8060` 重新登录一次。

2. **周五晚 / 周六早「下周工作安排与防漏会简报」**：
   > 每周五 19:30（或周六 09:00）调用 `get_weekly_work_plan(week_offset=0, include_teaching_research_doc=True)`，帮我通读最新一期学校《工作安排表》和《教研活动通知》，重点列出所有与我（以及我所在校区、学科、全体教职工）有关的会议、教研、培训时间地点，避免下周漏会。

3. **工作日早间日程简报**：
   > 工作日每天早上 07:20 调用 `get_today_agenda(date="today")`，把今天的课表和监考任务发给我一份简短早报。

---

## 三、接入 Claude Desktop / Cursor / Antigravity / 其他标准 MCP 客户端

```json
{
  "mcpServers": {
    "xm6z-schedule-hub": {
      "command": "uv",
      "args": [
        "--directory",
        "/你的项目绝对路径/xm6z-schedule-hub",
        "run",
        "python",
        "-m",
        "backend.mcp_server"
      ],
      "env": {
        "XM6Z_DEFAULT_TEACHER": "你的姓名",
        "XM6Z_WATCH_KEYWORDS": "培训"
      }
    }
  }
}
```
