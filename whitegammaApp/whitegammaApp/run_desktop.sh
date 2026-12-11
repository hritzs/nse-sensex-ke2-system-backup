#!/usr/bin/env bash
# WhiteGamma Live — Desktop Application (native window)
# Usage: bash run_desktop.sh [config.json]
cd "$(dirname "$0")"
PY=${PY:-python3}

"$PY" -c "import fastapi, uvicorn, websockets, webview" 2>/dev/null || {
  echo "Installing required packages ..."
  "$PY" -m pip install -r requirements.txt
}

exec "$PY" -u desktop_app.py --config "${1:-config.json}"
