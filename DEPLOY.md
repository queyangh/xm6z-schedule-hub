# 详细安装、部署与使用指南（DEPLOY.md）

本文档面向零基础用户及运维老师，完整说明如何在 **个人电脑（macOS / Windows）**、**校内局域网共享**、**Linux 云服务器 / NAS** 以及 **Docker** 环境中安装、部署、开机自启并配置全自动同步与手机推送。

---

## 目录

1. [环境要求](#一环境要求)
2. [方式 A：macOS 本地安装运行（推荐个人使用）](#二方式-amacos-本地安装运行)
3. [方式 B：Windows 本地安装运行](#三方式-bwindows-本地安装运行)
4. [方式 C：Docker / Docker Compose 部署（推荐服务器与 NAS）](#四方式-cdocker--docker-compose-部署)
5. [方式 D：Linux 服务器部署（systemd 常驻 + Nginx 反向代理）](#五方式-dlinux-服务器部署systemd--nginx)
6. [局域网共享给同办公室 / 全校老师访问](#六局域网共享给同事访问)
7. [首次使用：导入数据与开启全自动实时同步](#七首次使用导入数据与开启全自动实时同步)
8. [配置手机推送（Bark / 企业微信 / 钉钉 / 飞书）](#八配置手机推送webhook)
9. [macOS 开机自动后台运行（launchd）](#九macos-开机自动后台运行launchd)
10. [数据维护、备份与常见问题排查](#十数据维护备份与常见问题排查)

---

## 一、环境要求

| 项目 | 要求 |
| :--- | :--- |
| **操作系统** | macOS 12+ / Windows 10/11 / Ubuntu 20.04+ / Debian / CentOS / 群晖或飞牛 NAS |
| **Python 版本** | Python **3.9 ~ 3.13**（推荐 3.11 或 3.12）；若使用 Docker 则无需宿主机安装 Python |
| **网络要求** | 可正常访问 `https://eduxm.topeti.com`（仅用于自动同步通知；离线手动导入 Excel 时无需外网） |
| **硬件占用** | 极低：约 60–100 MB 内存，几乎不占 CPU |

---

## 二、方式 A：macOS 本地安装运行

### 1. 安装基础工具

打开 macOS **终端（Terminal）**，检查是否已安装 `python3` 与 `git`：

```bash
python3 --version
git --version
```

- 如果提示未安装，执行 `xcode-select --install` 或前往 [python.org](https://www.python.org/downloads/) 下载安装 Python 3.12。
- *(可选，极速依赖管理)* 推荐安装 `uv`：
  ```bash
  curl -LsSf https://astral.sh/uv/install.sh | sh
  ```

### 2. 下载项目代码

```bash
git clone https://gitee.com/queyangh/xm6z-schedule-hub.git
cd xm6z-schedule-hub
```
*(若为私有仓库，请使用 SSH 地址 `git@gitee.com:queyangh/xm6z-schedule-hub.git` 或在 Gitee 页面点击「下载 ZIP」解压)*

### 3. 一键启动

```bash
chmod +x start.sh
./start.sh
```

- 默认监听 `http://127.0.0.1:8060`；如需修改端口（例如改为 `9000`）：
  ```bash
  ./start.sh 9000
  ```
- 首次运行会自动创建 `.venv` 并安装 `fastapi`、`uvicorn`、`openpyxl`、`xlrd` 等依赖（耗时约 10–30 秒）。
- 看到以下提示即启动成功，直接打开浏览器访问 <http://127.0.0.1:8060>：
  ```text
  🚀 启动厦门六中教师课表与监考查询系统：http://127.0.0.1:8060
  INFO:     Uvicorn running on http://127.0.0.1:8060 (Press CTRL+C to quit)
  ```

---

## 三、方式 B：Windows 本地安装运行

### 1. 安装 Python

1. 前往 [Python 官网](https://www.python.org/downloads/windows/) 下载 **Python 3.11 或 3.12** 安装包。
2. **关键步骤**：安装界面最底部务必勾选 **`Add python.exe to PATH`**，再点 `Install Now`。

### 2. 获取代码并启动

1. 从 Gitee 点击 **「克隆/下载」→「下载 ZIP」** 并解压到任意英文路径（例如 `D:\xm6z-schedule-hub`），或使用 Git Bash 执行 `git clone`。
2. 进入文件夹，**直接双击 `start.bat`**。
3. 首次运行会自动使用清华 PyPI 镜像安装依赖，安装完成后自动启动服务。
4. 保持黑色命令行窗口开启，打开 Chrome / Edge 浏览器访问：<http://127.0.0.1:8060>。

> **手动命令方式（如双击闪退排查用）**：在文件夹地址栏输入 `cmd` 回车，执行：
> ```bat
> python -m venv .venv
> .venv\Scripts\pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
> .venv\Scripts\uvicorn backend.main:app --host 127.0.0.1 --port 8060
> ```

---

## 四、方式 C：Docker / Docker Compose 部署

**最推荐用于云服务器、校内机房服务器、群晖/威联通/绿联/飞牛 NAS 等 7×24 小时在线环境。**

### 1. 准备代码与数据目录

```bash
git clone https://gitee.com/queyangh/xm6z-schedule-hub.git
cd xm6z-schedule-hub
mkdir -p data/timetables data/bell_schedules data/invigilations
```

### 2. 启动容器

```bash
docker compose up -d --build
```

- 服务默认暴露在宿主机 **8060** 端口（访问 `http://<服务器IP>:8060`）。
- 所有课表、监考表、登录会话与自动同步状态均通过卷挂载持久化在宿主机 `./data` 目录，**升级代码或重建容器不会丢失数据**。

### 3. 常用 Docker 运维命令

```bash
# 查看实时运行日志（包括后台自动巡检日志）
docker compose logs -f

# 拉取最新代码并重建更新
git pull && docker compose up -d --build

# 停止服务
docker compose down
```

---

## 五、方式 D：Linux 服务器部署（systemd + Nginx）

以 **Ubuntu 22.04 / Debian 12** 为例：

### 1. 安装 Python 与虚拟环境

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip git
cd /opt
sudo git clone https://gitee.com/queyangh/xm6z-schedule-hub.git
sudo chown -R $USER:$USER /opt/xm6z-schedule-hub
cd /opt/xm6z-schedule-hub

python3 -m venv .venv
.venv/bin/pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
```

### 2. 配置 systemd 开机自启常驻服务

创建服务文件 `/etc/systemd/system/xm6z-schedule.service`：

```ini
[Unit]
Description=XM6Z Teacher Schedule and Invigilation Hub
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/opt/xm6z-schedule-hub
Environment="TZ=Asia/Shanghai"
ExecStart=/opt/xm6z-schedule-hub/.venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8060
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```
*(请将 `User=ubuntu` 替换为你的实际 Linux 用户名)*

启用并启动服务：

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now xm6z-schedule
sudo systemctl status xm6z-schedule
```

### 3. 配置 Nginx 反向代理（支持 SSE 实时推送与 HTTPS）

安装 Nginx 后创建 `/etc/nginx/sites-available/xm6z-schedule`：

```nginx
server {
    listen 80;
    server_name schedule.yourdomain.com;  # 替换为你的域名或服务器 IP

    client_max_body_size 30M;

    location / {
        proxy_pass http://127.0.0.1:8060;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    # SSE 实时推送接口需关闭缓冲，确保新通知秒级到达前端
    location /api/sync/stream {
        proxy_pass http://127.0.0.1:8060/api/sync/stream;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_buffering off;
        proxy_cache off;
        proxy_read_timeout 3600s;
    }
}
```

启用配置并重载 Nginx：

```bash
sudo ln -s /etc/nginx/sites-available/xm6z-schedule /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
```
*(建议配合 Certbot `sudo certbot --nginx` 启用免费 HTTPS 证书)*

---

## 六、局域网共享给同事访问

如果你想在**自己的电脑上启动**，并让**同一校园网 / 同一 Wi-Fi** 下的同事直接用手机或电脑打开查询：

- **macOS / Linux**：
  ```bash
  HOST=0.0.0.0 ./start.sh 8060
  ```
- **Windows**：用记事本打开 `start.bat`，把 `set HOST=127.0.0.1` 改为 `set HOST=0.0.0.0` 保存后双击运行（若弹窗询问防火墙权限，请允许“专用网络”）。
- 查看本机局域网 IP（macOS 运行 `ipconfig getifaddr en0`，Windows 运行 `ipconfig` 查看 IPv4），将 `http://<你的IP>:8060` 发给同事即可免登录直接查课表和监考！

> ⚠️ **共享部署安全提示**：如果开放给多人访问，建议只由管理员维护「平台同步与导入」页，或通过 Nginx Basic Auth 保护 `/api/platform/*`、`/api/sync/*`、`/api/upload` 及 `DELETE /api/sources/*` 管理接口，普通老师只访问查询页面。

---

## 七、首次使用：导入数据与开启全自动实时同步

打开网页后点击右上角 **「平台同步与导入」**，有 **3 种方式** 导入课表、作息表和监考表：

### 方式 1：账号密码登录 + 全自动后台实时监听（最推荐）

1. 在顶部登录框选择登录方式（**学校账号** / **手机号** / **身份证号**），输入你的 `eduxm.topeti.com` 账号密码，点 **「登录学校平台」**。
   - 密码在本地经 `SHA-1 + SM2` 加密直发学校官网，**不会保存明文密码**。
2. 登录成功后会自动出现 **「全自动后台实时监听」** 绿色卡片，且右上角显示呼吸灯 **`● 自动监听中 (5m)`**：
   - **巡检频率**：默认每 5 分钟检查一次学校「最新通知」，最快可设为每 **1 分钟**。
   - **会话自动保活**：后台定期调用学校平台 `/api/refreshaccesstoken` 续期，无需反复登录。
   - **自动过滤与换新规则**：
     - ✅ **新监考表**：自动下载并试解析，剔除空模板/通报批评，解析到真实监考记录后立即入库。
     - ✅ **新学期主课表 / 作息表**：自动忽略“课程表调整”等临时变动；同一校区同一学期只认第一份；新学期首份主课表发布时，自动把旧学期文件归档至 `data/archive/` 并切换为新学期课表。
3. **首次历史补录**（如果当前 `data/` 为空）：
   - 在下方「手动检索关键词」依次搜 `课程`、`初中部`、`监考`，点 **「手动拉取学校平台通知」**，对本学期东渡（吴晨强）、同安（刘舜）、初中部（刘艳）的主课程表、作息表以及近期监考表点击 **「🆕 一键导入」** 即可完成初始化。

### 方式 2：站内同步书签（适合微信 / iAM 扫码登录用户）

如果你平时用微信扫码登录学校平台、未设置独立密码：
1. 展开「备选方式：微信 / iAM 扫码登录用户可使用『站内同步书签』」。
2. 按住 **`🔄 同步六中通知`** 按钮拖到浏览器书签栏。
3. 在已登录的 `https://eduxm.topeti.com/index` 页面点一下该书签，右上角即弹出同源同步浮窗，直接一键导入最新表格。

### 方式 3：离线手动拖拽 Excel

随时从学校平台下载 `.xls` / `.xlsx` 文件，直接拖入页面右侧虚线上传框，系统自动识别表格类型并即时刷新索引。

---

## 八、配置手机推送（Webhook）

不想一直开着网页？在「全自动后台实时监听」卡片里填上 **「重点关注教师」**（如你的姓名）和 **「手机推送 Webhook」**，学校一发新监考表，后台解析完就会把具体监考时间、考场及是否跨年段撞课直接推到手机上：

| 推送通道 | 填写格式示例 | 获取方式 |
| :--- | :--- | :--- |
| **iPhone Bark**（最简单） | `https://api.day.app/你的Key/` | App Store 下载免费应用 **Bark**，打开首页复制链接 |
| **企业微信群机器人** | `https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=xxx` | 企微群设置 → 群机器人 → 添加机器人 → 复制 Webhook |
| **钉钉群机器人** | `https://oapi.dingtalk.com/robot/send?access_token=xxx` | 钉钉群设置 → 智能群助手 → 自定义机器人（关键词填 `厦门六中`） |
| **飞书群机器人** | `https://open.feishu.cn/open-apis/bot/v2/hook/xxx` | 飞书群设置 → 群机器人 → 添加自定义机器人 |

填好后点 **「保存设置」** → **「测试推送」**，手机收到测试消息即配置成功！

---

## 九、macOS 开机自动后台运行（launchd）

希望你的 Mac 每次开机后网站就在后台静默常驻（无需手动开终端）：

1. 创建 `~/Library/LaunchAgents/com.xm6z.schedulehub.plist`（请将路径替换为你实际的仓库目录）：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.xm6z.schedulehub</string>
    <key>ProgramArguments</key>
    <array>
        <string>/bin/bash</string>
        <string>/你的项目绝对路径/xm6z-schedule-hub/start.sh</string>
        <string>8060</string>
    </array>
    <key>WorkingDirectory</key>
    <string>/你的项目绝对路径/xm6z-schedule-hub</string>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>StandardOutPath</key>
    <string>/tmp/xm6z-schedule.out.log</string>
    <key>StandardErrorPath</key>
    <string>/tmp/xm6z-schedule.err.log</string>
</dict>
</plist>
```

2. 加载并启动开机自启：
```bash
launchctl load ~/Library/LaunchAgents/com.xm6z.schedulehub.plist
```

3. 如需停止并取消开机自启：
```bash
launchctl unload ~/Library/LaunchAgents/com.xm6z.schedulehub.plist
```

---

## 十、数据维护、备份与常见问题排查

### 1. 数据备份

整个系统的所有数据都在 `data/` 目录中（纯文件存储，无需数据库）：
- `data/timetables/`：当前学期三校区主课程表
- `data/bell_schedules/`：当前学期作息时间表
- `data/invigilations/`：历次期中/月考监考表
- `data/archive/`：跨学期自动归档的旧学期课表

备份或迁移到新电脑/新服务器时，直接打包复制 `data/` 目录即可。

### 2. 常见问题排查

- **Q1：提示 `address already in use`（端口 8060 被占用）**
  - 说明服务已经在运行，或被其他程序占用了 8060 端口。可换端口启动：`./start.sh 8061`，或先结束旧进程：`pkill -f "uvicorn backend.main:app"`。
- **Q2：自动同步日志提示 `code=10001` 会话过期**
  - 当电脑长时间休眠超过平台 Token 有效期，或同一账号在其他设备重新登录触发单点踢出时会出现。只需在「平台同步与导入」页重新登录一次学校账号即可恢复自动监听。
- **Q3：登录时提示需要滑块验证**
  - 学校平台安全策略在连续输错密码 3 次后会触发图形滑块验证。请核对账号密码（注意区分「学校账号」与「手机号」下拉项），等待几分钟后重试，或改用「站内同步书签」方式。
- **Q4：新上传的某份表格解析不完整或识别错类别**
  - 在「手动导入 Excel 表格」下方把「表格类型」从「自动识别」手动切为 `监考表` / `课程表` / `作息时间表` 重新上传即可；若学校下学期大幅修改了 Excel 表头排版，可在 `backend/parsers/` 对应解析器中调整表头匹配规则。
- **Q5：导出的 `.ics` 监考日历怎么导入手机？**
  - **iPhone / Mac**：点击「📅 导出监考日历 (.ics)」下载后直接打开（或隔空投送/微信发给自己用“日历”打开），点击「全部添加」即可，每场监考已自动附带提前 20 分钟领卷提醒。
  - **安卓手机**：下载 `.ics` 文件后在系统日历或导入工具中选择打开即可。
