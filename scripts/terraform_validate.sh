#!/usr/bin/env bash
set -euo pipefail
ROOT="${SRE_REPOS_DIR:-$HOME/projects/platform-repos}"
TF="${TF_BIN:-terraform}"
if ! command -v "$TF" >/dev/null 2>&1; then
  echo "terraform not found; set TF_BIN=/path/to/terraform" >&2
  exit 1
fi
for d in "$ROOT"/*; do
  [ -d "$d/terraform" ] || continue
  for target in ecs eks; do
    dir="$d/terraform/$target"
    [ -d "$dir" ] || continue
    echo "== $(basename "$d") / $target =="
    "$TF" -chdir="$dir" fmt -check -recursive
    "$TF" -chdir="$dir" init -backend=false -input=false
    "$TF" -chdir="$dir" validate
  done
done
