#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

HOST="${HOST:-127.0.0.1}"
PORT="${1:-${PORT:-8060}}"

echo "🚀 启动厦门六中教师课表与监考查询系统：http://${HOST}:${PORT}"

if command -v uv >/dev/null 2>&1; then
  exec uv run uvicorn backend.main:app --host "${HOST}" --port "${PORT}"
fi

# Fallback for environments without uv (standard Python venv)
if [ ! -d ".venv" ]; then
  echo "📦 首次运行：正在创建 Python 虚拟环境并安装依赖..."
  python3 -m venv .venv
  .venv/bin/pip install --upgrade pip
  .venv/bin/pip install -r requirements.txt
fi

exec .venv/bin/uvicorn backend.main:app --host "${HOST}" --port "${PORT}"
