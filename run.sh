#!/usr/bin/env bash
# YTVidSave - launcher for macOS / Linux
set -e
cd "$(dirname "$0")"

PY=""
command -v python3 >/dev/null 2>&1 && PY=python3
[ -z "$PY" ] && command -v python >/dev/null 2>&1 && PY=python

if [ -z "$PY" ]; then
  echo "[ERROR] Python was not found. Install Python 3.10+ and try again."
  exit 1
fi

echo "Using: $PY"

if ! $PY -c "import fastapi, uvicorn, yt_dlp, httpx" >/dev/null 2>&1; then
  echo "First run detected - installing required packages..."
  $PY -m pip install -r requirements.txt
fi

echo ""
echo "YTVidSave is now running at:  http://127.0.0.1:8000"
echo "Press Ctrl+C to stop the server."
echo ""

# open browser automatically (macOS / Linux with xdg-open)
( sleep 3 && command -v xdg-open >/dev/null 2>&1 && xdg-open http://127.0.0.1:8000 ) >/dev/null 2>&1 &

exec $PY -m uvicorn server.main:app --host 127.0.0.1 --port 8000
