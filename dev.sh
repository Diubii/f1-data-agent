#!/usr/bin/env bash
# Starts the agent backend (FastAPI on :8000) and the dashboard (Vite on :5173) together.
# Ctrl+C stops both. Usage: ./dev.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
AGENT_PORT="${AGENT_PORT:-8000}"

if [[ ! -x "$ROOT/agent/.venv/bin/uvicorn" ]]; then
  echo "Missing agent/.venv: cd agent && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt" >&2
  exit 1
fi
if [[ ! -d "$ROOT/web/node_modules" ]]; then
  echo "Installing web dependencies…"
  (cd "$ROOT/web" && bun install)
fi
if [[ ! -f "$ROOT/.env" ]]; then
  echo "Warning: no .env at the repo root, the dashboard will use the mock agent (cp .env.example .env)." >&2
fi

# Job control: each service gets its own process group, so cleanup stops the whole tree
# (uvicorn's reloader, Vite, the log prefixers) and nothing outside this script.
set -m
groups=()
cleanup() {
  trap - INT TERM EXIT
  for g in "${groups[@]}"; do kill -TERM -- "-$g" 2>/dev/null || true; done
  wait 2>/dev/null || true
}
trap cleanup INT TERM EXIT

prefix() { awk -v p="$1" '{ print p " " $0; fflush() }'; }

# Prefix each line with its service, so the two logs stay readable in one terminal.
(cd "$ROOT/agent" && exec .venv/bin/uvicorn f1agent.server:app --port "$AGENT_PORT" --reload 2>&1 | prefix "[agent]") &
groups+=($!)
(cd "$ROOT/web" && exec bun run dev 2>&1 | prefix "[web]  ") &
groups+=($!)

wait
