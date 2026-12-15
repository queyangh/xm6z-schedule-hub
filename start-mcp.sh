#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

TRANSPORT="${1:-stdio}"
PORT="${2:-8061}"
HOST="${HOST:-127.0.0.1}"

if command -v uv >/dev/null 2>&1; then
  if [ "$TRANSPORT" = "stdio" ]; then
    exec uv run python -m backend.mcp_server --transport stdio
  else
    exec uv run python -m backend.mcp_server --transport "$TRANSPORT" --host "$HOST" --port "$PORT"
  fi
fi

if [ ! -d ".venv" ]; then
  python3 -m venv .venv >&2
  .venv/bin/pip install -r requirements.txt >&2
fi

if [ "$TRANSPORT" = "stdio" ]; then
  exec .venv/bin/python -m backend.mcp_server --transport stdio
else
  exec .venv/bin/python -m backend.mcp_server --transport "$TRANSPORT" --host "$HOST" --port "$PORT"
fi
