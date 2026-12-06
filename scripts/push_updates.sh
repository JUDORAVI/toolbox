#!/usr/bin/env bash
set -euo pipefail
ROOT="${SRE_REPOS_DIR:-$HOME/projects/platform-repos}"
MSG="${COMMIT_MSG:-chore: sync generated changes}"
for d in "$ROOT"/*; do
  [ -d "$d/.git" ] || continue
  echo "== $(basename "$d") =="
  cd "$d"
  git add -A
  if ! git diff --cached --quiet; then
    git commit -q -m "$MSG"
  fi
  if git remote get-url origin >/dev/null 2>&1; then
    git push
  else
    echo "no origin remote; skipping push"
  fi
done
