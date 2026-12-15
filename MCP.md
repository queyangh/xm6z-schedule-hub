# MCP 工具接入指南（Hermes Agent / Claude Desktop / Cursor / Antigravity）

本项目内置标准的 **Model Context Protocol (MCP)** 服务（`backend/mcp_server.py`），支持 **`stdio`**（本地进程直连）与 **`streamable-http` / `sse`**（远程 HTTP 连接）两种协议，可直接接入 **Hermes Agent**、Claude Desktop、Cursor、Windsurf、Antigravity 等各类 AI Agent，实现：

- 🗣️ **自然语言随时问课表**：*“我明天上午有几节课？”*、*“帮我查高一14班周四第4节是谁的课？”*、*“周四第7节高一还有哪位老师空堂可以代课？”*
- 🔔 **自动监测新监考并主动提醒**：配合 Hermes Agent 定时任务（Cron），每隔一段时间自动调用 `check_invigilation_reminders`，一旦学校发布新监考表或临近监考（如未来 24–48 小时内），自动向你发送提醒（含考场地点、领卷要求和跨年段撞课警告）。

---

## 一、提供的 MCP 工具清单（共 9 个工具 + 2 个只读资源）

| 工具名 | 作用说明 | 典型提问 / 场景 |
| :--- | :--- | :--- |
| `get_today_agenda` | 查询某位老师今天/明天/指定日期的完整日程（当天课表 + 监考 + 撞课提醒） | “我今天有什么课和监考？” |
| `get_teacher_schedule` | 查询教师完整周课表（支持按星期、单周/双周筛选，含高三周六 A/B/C 表） | “查一下我这周（单周）的课表” |
| `get_teacher_invigilations` | 查询教师待执行或全学期监考/机动监考/主考/巡考记录 | “我接下来还有哪些监考？” |
| `search_teachers` | 按姓名、学科、班级模糊搜索教师 | “东渡校区高二有哪些化学老师？” |
| `get_class_schedule` | 按校区和班级反查完整周课表及任课教师 | “查高二1班周三有哪些课” |
| `find_free_teachers` | 查找某校区某年级在指定星期与节次**空堂没课**的老师 | “周四第7节高一哪些老师没课可以代课？” |
| `list_exams` | 列出已加载的全部考试监考表 | “本学期已导入哪些考试的监考表？” |
| `sync_school_notices` | 立即联网检查 `eduxm.topeti.com` 最新通知，自动导入新监考表/新学期主课表 | “帮我同步一下学校平台看有没有新监考表” |
| `check_invigilation_reminders` | **定时提醒专用**：先自动联网同步新通知，再检查新增监考 + 未来 N 小时临近监考，返回 `should_notify` 与现成提醒文案 | 交给 Hermes Agent 定时 Cron 自动巡检提醒 |

只读资源（Resources）：`xm6z://overview`（全校索引概况）、`xm6z://exams`（已导入考试清单）。

> 💡 **默认教师配置**：在 MCP 配置的 `env` 中设置 `XM6Z_DEFAULT_TEACHER: "你的姓名"` 后，平时问“我今天有什么课 / 我有没有新监考”时无需反复报名字，工具会自动查询你的数据。

---

## 二、接入 Hermes Agent（推荐）

### 1. 配置 `~/.hermes/config.yaml`

打开 Hermes Agent 配置文件 `~/.hermes/config.yaml`，在 `mcp_servers` 下添加（将 `/绝对路径/xm6z-schedule-hub` 替换为你的实际目录，把 `你的姓名` 改为你的教师姓名）：

#### 方式 A：本地 `stdio` 模式（最简单，Hermes 自动拉起，无需单独常驻 MCP 端口）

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
```

*(若本机没有安装 `uv`，可将 `command` 改为虚拟环境中的 Python 绝对路径，例如 `/绝对路径/xm6z-schedule-hub/.venv/bin/python`，`args: ["-m", "backend.mcp_server"]`，并确保工作目录为项目根目录)*

#### 方式 B：远程 / Docker `streamable-http` 模式

先启动 HTTP MCP 服务（默认监听 `8061` 端口）：

```bash
chmod +x start-mcp.sh
./start-mcp.sh streamable-http 8061
```

然后在 `~/.hermes/config.yaml` 中直接填 URL：

```yaml
mcp_servers:
  xm6z_schedule:
    url: "http://127.0.0.1:8061/mcp"
```

### 2. 在 Hermes Agent 里设置「新监考自动提醒」定时任务

> 前提：先启动一次 Web 页面（`./start.sh`，访问 `http://127.0.0.1:8060` →「平台同步与导入」）用学校账号密码登录一次，会话会自动持久化在 `data/.portal_session.json`。此后 MCP 工具调用 `sync_school_notices` / `check_invigilation_reminders` 时会自动复用并续期该会话。

在 Hermes Agent 对话中直接对它说（创建定时巡检提醒）：

> **每天 8:00 到 22:00 之间，每隔 15 分钟帮我执行一次定时任务**：调用 `xm6z_schedule` 的 `check_invigilation_reminders(within_hours=24, auto_sync_first=True)`。
> - 如果返回的 `should_notify` 为 `true`（发现学校刚发了新监考表，或者 24 小时内有我的监考），把 `reminder_text` 清晰地推送给我提醒（特别标出领卷地点和是否跨年段撞课）；
> - 如果 `should_notify` 为 `false`，则保持安静不要发消息打扰我。
> - 如果 `session_warning` 提示会话过期，请提醒我打开 `http://127.0.0.1:8060` 重新登录一次学校平台。

也可以再加一条**每日早报定时任务**（例如工作日早上 `07:20`）：

> 工作日每天早上 7:20 调用 `get_today_agenda(date="today")`，把我今天的课表（含节次、时间、班级）和当天的监考任务整理成简短早报发给我。

---

## 三、接入 Claude Desktop / Cursor / Antigravity / 其他标准 MCP 客户端

在客户端的 `mcpServers` JSON 配置（如 Claude Desktop 的 `claude_desktop_config.json` 或 Cursor 的 `.cursor/mcp.json`）中加入：

```json
{
  "mcpServers": {
    "xm6z-schedule-hub": {
      "command": "uv",
      "args": [
        "--directory",
        "/绝对路径/xm6z-schedule-hub",
        "run",
        "python",
        "-m",
        "backend.mcp_server"
      ],
      "env": {
        "XM6Z_DEFAULT_TEACHER": "你的姓名"
      }
    }
  }
}
```

---

## 四、本地快速自测 MCP 服务

运行以下命令可验证 MCP 服务能否正常通过 `stdio` 握手并列出全部 9 个工具：

```bash
uv run python -c "
import asyncio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

async def test():
    params = StdioServerParameters(command='uv', args=['run', 'python', '-m', 'backend.mcp_server'])
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools = await s.list_tools()
            print('Tools:', [t.name for t in tools.tools])

asyncio.run(test())
"
```
