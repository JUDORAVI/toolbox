#!/usr/bin/env bash
set -euo pipefail
ROOT="${SRE_REPOS_DIR:-$HOME/projects/platform-repos}"
BIN="${SMOKE_BIN_DIR:-$ROOT/.smoke-bin}"
mkdir -p "$BIN"
pids=()
cleanup() {
  for pid in "${pids[@]:-}"; do kill "$pid" 2>/dev/null || true; done
  wait 2>/dev/null || true
}
trap cleanup EXIT

i=0
for d in "$ROOT"/*; do
  [ -f "$d/go.mod" ] || continue
  i=$((i + 1))
  port=$((18100 + i))
  name="$(basename "$d")"
  echo "== $name :$port =="
  (cd "$d" && go build -o "$BIN/$name" ./cmd/server)
  "$BIN/$name" -addr "127.0.0.1:$port" >"$BIN/$name.log" 2>&1 &
  pid=$!
  pids+=("$pid")
  ok=0
  for _ in $(seq 1 30); do
    if curl -fsS "http://127.0.0.1:$port/api/health" >/dev/null 2>&1; then ok=1; break; fi
    sleep 0.2
  done
  if [ "$ok" != 1 ]; then
    echo "SMOKE_FAIL $name"
    tail -5 "$BIN/$name.log"
    exit 1
  fi
  for path in / /api/items /metrics; do
    curl -fsS -o /dev/null "http://127.0.0.1:$port$path"
  done
  echo "SMOKE_OK $name"
  kill "$pid" 2>/dev/null || true
  wait "$pid" 2>/dev/null || true
done
