#!/usr/bin/env bash
set -euo pipefail
ROOT="${SRE_REPOS_DIR:-$HOME/projects/sre-repos}"
fail=0
for d in "$ROOT"/sre-*; do
  [ -f "$d/go.mod" ] || continue
  echo "== $(basename "$d") =="
  if ! (cd "$d" && test -z "$(gofmt -l .)" && go vet ./... && go test ./... && go build ./...); then
    fail=1
  fi
done
exit "$fail"
