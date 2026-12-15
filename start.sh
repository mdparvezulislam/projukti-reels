#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PID_DIR="$ROOT_DIR/out/pids"
LOG_DIR="$ROOT_DIR/out/logs"
API_PORT=8000
WEB_PORT=3000

mkdir -p "$PID_DIR" "$LOG_DIR"

is_port_listening() {
  lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1
}

wait_for_url() {
  local url="$1"
  local label="$2"
  local max_tries="$3"
  local i=0
  while (( i < max_tries )); do
    if curl -fsS "$url" >/dev/null 2>&1; then
      return 0
    fi
    sleep 1
    i=$((i + 1))
  done
  echo "ERROR: $label did not become ready at $url within ${max_tries}s."
  return 1
}

if [[ ! -f "$ROOT_DIR/db/projukti.db" ]]; then
  echo "Initializing SQLite & DuckDB schemas..."
  (cd "$ROOT_DIR" && uv run python -m scripts.init_db)
fi

if is_port_listening "$API_PORT"; then
  echo "Backend already running on http://127.0.0.1:$API_PORT"
else
  echo "Starting FastAPI backend on http://127.0.0.1:$API_PORT ..."
  (
    cd "$ROOT_DIR"
    nohup uv run uvicorn api.main:app --host 127.0.0.1 --port "$API_PORT" \
      > "$LOG_DIR/api.log" 2>&1 < /dev/null &
    echo $! > "$PID_DIR/api.pid"
  )
  wait_for_url "http://127.0.0.1:$API_PORT/api/health" "FastAPI backend" 20 || {
    tail -n 30 "$LOG_DIR/api.log" || true
    exit 1
  }
fi

if is_port_listening "$WEB_PORT"; then
  echo "Dashboard already running on http://127.0.0.1:$WEB_PORT"
else
  echo "Starting Next.js 16 dashboard on http://127.0.0.1:$WEB_PORT ..."
  (
    cd "$ROOT_DIR/dashboard"
    nohup env NODE_ENV=development ./node_modules/.bin/next dev --hostname 127.0.0.1 --port "$WEB_PORT" \
      > "$LOG_DIR/dashboard.log" 2>&1 < /dev/null &
    echo $! > "$PID_DIR/dashboard.pid"
  )
  wait_for_url "http://127.0.0.1:$WEB_PORT/queue" "Next.js dashboard" 30 || {
    tail -n 30 "$LOG_DIR/dashboard.log" || true
    exit 1
  }
fi

echo ""
echo "Projukti Reels Studio is running:"
echo "  Dashboard : http://127.0.0.1:$WEB_PORT"
echo "  API Docs  : http://127.0.0.1:$API_PORT/docs"
echo "  Logs      : $LOG_DIR/{api.log,dashboard.log}"
echo "  Stop      : ./stop.sh"

if [[ "${1:-}" == "--open" ]] && command -v open >/dev/null 2>&1; then
  open "http://127.0.0.1:$WEB_PORT"
fi
