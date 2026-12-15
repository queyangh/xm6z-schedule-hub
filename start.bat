@echo off
chcp 65001 >nul
cd /d "%~dp0"

set HOST=127.0.0.1
set PORT=8060
if not "%1"=="" set PORT=%1

echo 🚀 正在启动厦门六中教师课表与监考查询系统：http://%HOST%:%PORT%

where uv >nul 2>nul
if %errorlevel%==0 (
    uv run uvicorn backend.main:app --host %HOST% --port %PORT%
    goto :eof
)

if not exist ".venv\Scripts\python.exe" (
    echo 📦 首次运行：正在创建 Python 虚拟环境并安装依赖...
    python -m venv .venv
    .venv\Scripts\pip.exe install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
)

.venv\Scripts\uvicorn.exe backend.main:app --host %HOST% --port %PORT%
pause
