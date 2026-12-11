#!/usr/bin/env bash
# Start WhiteGamma live (the feed adapter on :9002 must already be running, e.g. via run_all.sh).
cd "$(dirname "$0")"
PY=${PY:-python3}          # set PY=/path/to/python to use another interpreter
exec "$PY" -u server.py --config "${1:-config.json}"
