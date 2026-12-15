#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PID_DIR="$ROOT_DIR/out/pids"

stop_pid_file() {
  local pid_file="$1"
  local name="$2"
  if [[ -f "$pid_file" ]]; then
    local pid
    pid="$(cat "$pid_file" || true)"
    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
      echo "Stopping $name (PID $pid)..."
      kill "$pid" 2>/dev/null || true
      for _ in {1..10}; do
        kill -0 "$pid" 2>/dev/null || break
        sleep 0.3
      done
      if kill -0 "$pid" 2>/dev/null; then
        kill -9 "$pid" 2>/dev/null || true
      fi
    fi
    rm -f "$pid_file"
  fi
}

stop_port() {
  local port="$1"
  local name="$2"
  local pids
  pids="$(lsof -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null || true)"
  if [[ -n "$pids" ]]; then
    echo "Stopping $name listener(s) on port $port ($pids)..."
    echo "$pids" | xargs kill 2>/dev/null || true
    sleep 1
    pids="$(lsof -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null || true)"
    if [[ -n "$pids" ]]; then
      echo "$pids" | xargs kill -9 2>/dev/null || true
    fi
  fi
}

stop_pid_file "$PID_DIR/api.pid" "FastAPI backend"
stop_pid_file "$PID_DIR/dashboard.pid" "Next.js dashboard"
stop_pid_file "$PID_DIR/ollama.pid" "Ollama LLM server"
stop_port 8000 "FastAPI backend"
stop_port 3000 "Next.js dashboard"

if command -v brew >/dev/null 2>&1 && brew services list 2>/dev/null | grep -q "^ollama\s\+started"; then
  echo "Stopping Homebrew Ollama service..."
  brew services stop ollama >/dev/null 2>&1 || true
fi
stop_port 11434 "Ollama LLM server"

# Catch any detached workspace uvicorn, next, or ollama processes whose listening socket already closed
pkill -f "$ROOT_DIR/.venv/bin/uvicorn api.main:app" 2>/dev/null || true
pkill -f "$ROOT_DIR/dashboard.*next" 2>/dev/null || true
pkill -f "ollama serve" 2>/dev/null || true
sleep 0.5
pkill -9 -f "$ROOT_DIR/.venv/bin/uvicorn api.main:app" 2>/dev/null || true

echo "Projukti Reels Studio & Ollama stopped."
