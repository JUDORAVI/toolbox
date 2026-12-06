#!/usr/bin/env bash
set -euo pipefail
ROOT="${SRE_REPOS_DIR:-$HOME/projects/sre-repos}"
OWNER="${GITHUB_OWNER:-JUDORAVI}"
VISIBILITY="${VISIBILITY:-public}"
SLEEP_BETWEEN="${SLEEP_BETWEEN:-3}"

for d in "$ROOT"/sre-*; do
  [ -f "$d/go.mod" ] || continue
  repo="$(basename "$d")"
  desc="$(sed -n 's/^\*\*\(.*\)\*\*$/\1/p' "$d/README.md" | head -1)"
  echo "== $OWNER/$repo =="
  cd "$d"
  if [ ! -d .git ]; then
    git init -q -b main
    git config user.name "${GIT_NAME:-JUDORAVI}"
    git config user.email "${GIT_EMAIL:-196148445+JUDORAVI@users.noreply.github.com}"
  fi
  git add -A
  if ! git diff --cached --quiet; then
    git commit -q -m "${COMMIT_MSG:-feat: initial ${repo#sre-} service}"
  fi
  if gh repo view "$OWNER/$repo" >/dev/null 2>&1; then
    if ! git remote get-url origin >/dev/null 2>&1; then
      git remote add origin "git@github.com:$OWNER/$repo.git"
    fi
    git push -u origin main
  else
    if ! gh repo create "$OWNER/$repo" "--$VISIBILITY" --description "$desc" \
      --source=. --remote=origin --push; then
      echo "Failed to create $OWNER/$repo (probably GitHub rate limiting)." >&2
      echo "Re-run this script later; existing repos are skipped." >&2
      exit 1
    fi
    sleep "$SLEEP_BETWEEN"
  fi
done
