#!/usr/bin/env bash
# Commit and push the private state (run from inside the _state checkout). Fails loudly if it cannot push.
set -euo pipefail
git config user.name "ideascrapper-bot"
git config user.email "ideascrapper-bot@users.noreply.github.com"
git add -A
git commit -qm "${1:-state} $(date -u +%FT%TZ)" || { echo "nothing to commit"; exit 0; }
# The app may have dropped a new note in inbox/ meanwhile: rebase onto it (never conflicts: different files).
ok=0
for _ in 1 2 3; do
  if git pull -q --rebase && git push -q; then ok=1; break; fi
  sleep 5
done
[ "$ok" = 1 ]
