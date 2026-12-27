#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PID_DIR="$ROOT_DIR/out/pids"
LOG_DIR="$ROOT_DIR/out/logs"
API_PORT="${API_PORT:-8000}"
WEB_PORT="${WEB_PORT:-3000}"
OLLAMA_PORT="${OLLAMA_PORT:-11434}"

MODE="dev"
RUN_PREFLIGHT=0
for arg in "$@"; do
  case "$arg" in
    --prod) MODE="prod" ;;
    --check) RUN_PREFLIGHT=1 ;;
    --open) OPEN_BROWSER=1 ;;
    -h|--help)
      echo "Usage: ./start.sh [--prod] [--check] [--open]"
      echo "  --prod   Build & run Next.js dashboard in production mode"
      echo "  --check  Run lint, pytest, eslint & TypeScript checks before starting"
      echo "  --open   Open http://127.0.0.1:$WEB_PORT in default browser once ready"
      exit 0
      ;;
  esac
done

export PYTORCH_ENABLE_MPS_FALLBACK="${PYTORCH_ENABLE_MPS_FALLBACK:-1}"
export OLLAMA_KEEP_ALIVE="${OLLAMA_KEEP_ALIVE:--1}"

mkdir -p "$PID_DIR" "$LOG_DIR"

# Trim oversized log files (> 5 MB) to keep disk lean across long autopilot runs
for logf in "$LOG_DIR/api.log" "$LOG_DIR/dashboard.log" "$LOG_DIR/ollama.log"; do
  if [[ -f "$logf" ]] && [[ "$(wc -c < "$logf")" -gt 5242880 ]]; then
    tail -n 2000 "$logf" > "$logf.tmp" && mv "$logf.tmp" "$logf"
  fi
done

# Drop stale PID files left over from unexpected shutdowns
for pidf in "$PID_DIR"/*.pid; do
  [[ -e "$pidf" ]] || continue
  old_pid="$(cat "$pidf" 2>/dev/null || true)"
  if [[ -z "$old_pid" ]] || ! kill -0 "$old_pid" 2>/dev/null; then
    rm -f "$pidf"
  fi
done

preflight_check() {
  echo "Running pre-flight checks (ruff + pytest + eslint + tsc)..."
  (cd "$ROOT_DIR" && uv run ruff check .)
  (cd "$ROOT_DIR" && uv run pytest -q)
  (cd "$ROOT_DIR/dashboard" && pnpm lint)
  (cd "$ROOT_DIR/dashboard" && pnpm exec tsc --noEmit)
  echo "Pre-flight checks passed."
}

spawn_detached() {
  local workdir="$1"
  local logfile="$2"
  local pidfile="$3"
  shift 3
  python3 - "$workdir" "$logfile" "$pidfile" "$@" <<'PY'
import os, subprocess, sys
workdir, logfile, pidfile, *cmd = sys.argv[1:]
with open(logfile, "ab", buffering=0) as logf, open(os.devnull, "rb") as devnull:
    proc = subprocess.Popen(
        cmd,
        cwd=workdir,
        stdin=devnull,
        stdout=logf,
        stderr=subprocess.STDOUT,
        start_new_session=True,
        close_fds=True,
    )
    with open(pidfile, "w") as pf:
        pf.write(str(proc.pid))
PY
}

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

if [[ "$RUN_PREFLIGHT" -eq 1 ]]; then
  preflight_check || exit 1
fi

if [[ ! -f "$ROOT_DIR/db/projukti.db" ]]; then
  echo "Initializing SQLite & DuckDB schemas..."
  (cd "$ROOT_DIR" && uv run python -m scripts.init_db)
fi

# Keep ports in sync with Settings (.env + SQLite overrides)
read_ports="$(cd "$ROOT_DIR" && uv run python -c '
from urllib.parse import urlparse
from core.config import settings
from core.runtime import get_runtime_setting
from core.model_registry import ollama_base_url
api_p = get_runtime_setting("API_PORT", str(settings.api_port)) or "8000"
ol_u = urlparse(ollama_base_url())
ol_p = str(ol_u.port or 11434)
print(f"{api_p} {ol_p}")
' 2>/dev/null || true)"
if [[ -n "$read_ports" ]]; then
  read -r resolved_api resolved_ollama <<< "$read_ports"
  API_PORT="${resolved_api:-$API_PORT}"
  OLLAMA_PORT="${resolved_ollama:-$OLLAMA_PORT}"
fi

if is_port_listening "$OLLAMA_PORT"; then
  echo "Ollama already running on http://127.0.0.1:$OLLAMA_PORT (keep-alive: $OLLAMA_KEEP_ALIVE)"
elif command -v ollama >/dev/null 2>&1; then
  echo "Starting local Ollama server on http://127.0.0.1:$OLLAMA_PORT (keep-alive: $OLLAMA_KEEP_ALIVE)..."
  spawn_detached "$ROOT_DIR" "$LOG_DIR/ollama.log" "$PID_DIR/ollama.pid" \
    env OLLAMA_KEEP_ALIVE="$OLLAMA_KEEP_ALIVE" ollama serve
  wait_for_url "http://127.0.0.1:$OLLAMA_PORT/api/tags" "Ollama LLM server" 15 || {
    echo "Warning: Ollama did not respond cleanly; check $LOG_DIR/ollama.log"
  }
else
  echo "Warning: ollama binary not found; falling back to Gemini cloud only."
fi

if is_port_listening "$API_PORT"; then
  echo "Backend already running on http://127.0.0.1:$API_PORT"
else
  echo "Starting FastAPI backend on http://127.0.0.1:$API_PORT ..."
  spawn_detached "$ROOT_DIR" "$LOG_DIR/api.log" "$PID_DIR/api.pid" \
    uv run python -m api.serve
  wait_for_url "http://127.0.0.1:$API_PORT/api/health" "FastAPI backend" 20 || {
    tail -n 30 "$LOG_DIR/api.log" || true
    exit 1
  }
fi

if is_port_listening "$WEB_PORT"; then
  echo "Dashboard already running on http://127.0.0.1:$WEB_PORT"
else
  if [[ "$MODE" == "prod" ]]; then
    echo "Building Next.js 16 dashboard (production)..."
    (cd "$ROOT_DIR/dashboard" && env -u NODE_ENV pnpm build)
    echo "Starting Next.js 16 dashboard (production) on http://127.0.0.1:$WEB_PORT ..."
    spawn_detached "$ROOT_DIR/dashboard" "$LOG_DIR/dashboard.log" "$PID_DIR/dashboard.pid" \
      env NODE_ENV=production PORT="$WEB_PORT" HOSTNAME=127.0.0.1 ./node_modules/.bin/next start --hostname 127.0.0.1 --port "$WEB_PORT"
  else
    echo "Starting Next.js 16 dashboard (development) on http://127.0.0.1:$WEB_PORT ..."
    spawn_detached "$ROOT_DIR/dashboard" "$LOG_DIR/dashboard.log" "$PID_DIR/dashboard.pid" \
      env NODE_ENV=development ./node_modules/.bin/next dev --hostname 127.0.0.1 --port "$WEB_PORT"
  fi
  wait_for_url "http://127.0.0.1:$WEB_PORT/queue" "Next.js dashboard" 30 || {
    tail -n 30 "$LOG_DIR/dashboard.log" || true
    exit 1
  }
fi

BANGLABOX_STATUS="Not installed"
if [[ -x "$ROOT_DIR/models/banglabox_tts/.venv/bin/python" ]] && [[ -f "$ROOT_DIR/models/banglabox_tts/kit/pretrained_models/t3_cfg.safetensors" ]]; then
  BANGLABOX_STATUS="Ready (Apple Silicon MPS/CPU)"
fi

echo ""
echo "Projukti Reels Studio is running (mode: $MODE):"
echo "  Dashboard : http://127.0.0.1:$WEB_PORT"
echo "  API Docs  : http://127.0.0.1:$API_PORT/docs"
echo "  Ollama    : http://127.0.0.1:$OLLAMA_PORT"
echo "  BanglaBox : $BANGLABOX_STATUS"
echo "  Logs      : $LOG_DIR/{api.log,dashboard.log,ollama.log}"
echo "  Stop      : ./stop.sh"
echo "  Help      : ./start.sh [--prod] [--check] [--open]"

if [[ "${OPEN_BROWSER:-0}" -eq 1 ]] && command -v open >/dev/null 2>&1; then
  open "http://127.0.0.1:$WEB_PORT"
fi
