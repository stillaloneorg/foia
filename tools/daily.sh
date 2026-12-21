#!/bin/bash
# Daily export of the data branch. Not agentic: launchd runs it on Fred's Mac at 06:30
# (installed by tools/install-daily.sh).
#
# launchd runs this file as it is on origin/main (see tools/install-daily.sh). It works in the
# dedicated clone install-daily.sh made ($FOIA_DAILY_CLONE, default ~/FluxCapacitor/foia-daily) on
# the data branch, takes the tools from origin/main, exports the records folder into the clone,
# runs check.py, refuses a run whose request count falls by more than 2% or whose letter count
# falls by more than 5% against the data branch, commits with the count message, runs the gate
# (Keychain exact match and pattern check) and pushes, where the pre-push hook runs it again. If
# anything refuses, the job fails and nothing is pushed. One line per run goes to the log: time,
# outcome and counts, never content. The output of the steps stays on this Mac in
# <clone>/.git/foia-daily-last.out.
set -euo pipefail

RECORDS=${FOIA_RECORDS:-"$HOME/Library/Mobile Documents/com~apple~CloudDocs/stillalone/21-foia"}
CLONE=${FOIA_DAILY_CLONE:-"$HOME/FluxCapacitor/foia-daily"}
LOG=${FOIA_DAILY_LOG:-"$HOME/Library/Logs/stillalone-foia-daily.log"}
# One run at a time: the lock holds the running pid and is broken only when that pid is dead.
LOCK=${FOIA_DAILY_LOCK:-"$HOME/.stillalone-foia-daily.lock"}
ZERO=0000000000000000000000000000000000000000
# Lines that change on every run; a run that changes nothing else is not committed.
STAMPS='generated_at|^- Generated at: |^- Last successful export: |>Updated [0-9]{4}-'

step=start
tmp=""
counts=""
mkdir -p "$(dirname "$LOG")"
log() { printf '%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" >> "$LOG"; }

take_lock() { (set -o noclobber; echo "$$" > "$LOCK") 2>/dev/null; }
if ! take_lock; then
  holder=$(cat "$LOCK" 2>/dev/null || true)
  if [ -n "$holder" ] && kill -0 "$holder" 2>/dev/null; then
    log "outcome=skipped reason=locked"
    exit 0
  fi
  rm -f "$LOCK"
  if ! take_lock; then
    log "outcome=skipped reason=locked"
    exit 0
  fi
fi
finish() {
  rc=$?
  [ -n "$tmp" ] && rm -rf "$tmp"
  if [ "$(cat "$LOCK" 2>/dev/null || true)" = "$$" ]; then rm -f "$LOCK"; fi
  if [ "$rc" -ne 0 ]; then log "outcome=failed step=$step ${counts:-}"; fi
}
trap finish EXIT

step=clone
[ -d "$CLONE/.git" ]
out="$CLONE/.git/foia-daily-last.out"
: > "$out"
git -C "$CLONE" config user.name "Still Alone export"
git -C "$CLONE" config user.email "fred@stillalone.org"

step=fetch
git -C "$CLONE" fetch -q --prune origin >> "$out" 2>&1
git -C "$CLONE" checkout -q data >> "$out" 2>&1
git -C "$CLONE" reset -q --hard origin/data >> "$out" 2>&1
git -C "$CLONE" clean -q -fdx >> "$out" 2>&1

step=tools
tmp=$(mktemp -d "$CLONE/.git/foia-daily.XXXXXX")
git -C "$CLONE" archive origin/main tools texts .github | tar -x -C "$tmp"
(cd "$CLONE" && sh "$tmp/tools/install-hooks.sh" "$tmp/tools") >> "$out" 2>&1

step=export
counts=$(python3 "$tmp/tools/export.py" "$RECORDS" "$tmp/data" --message-file "$tmp/message" 2>> "$out")
counts=$(printf '%s\n' "$counts" | grep -E '^requests=[0-9]+ ' | tail -n 1)
[ -n "$counts" ]

step=counts
old_requests=$(git -C "$CLONE" ls-files 'requests/*.yaml' | wc -l | tr -d ' ')
old_letters=$(git -C "$CLONE" ls-files 'requests/*.letter.md' | wc -l | tr -d ' ')
new_requests=$(printf '%s\n' "$counts" | sed -E 's/.*requests=([0-9]+).*/\1/')
new_letters=$(printf '%s\n' "$counts" | sed -E 's/.*letters=([0-9]+).*/\1/')
counts="$counts before_requests=$old_requests before_letters=$old_letters"
[ $((new_requests * 100)) -ge $((old_requests * 98)) ]
[ $((new_letters * 100)) -ge $((old_letters * 95)) ]
git -C "$CLONE" ls-files -z | (cd "$CLONE" && xargs -0 rm -f)
cp -R "$tmp/data/." "$CLONE/"

step=check
python3 "$tmp/tools/check.py" "$CLONE" >> "$out" 2>&1

step=compare
git -C "$CLONE" add -A
if git -C "$CLONE" diff --cached --quiet -I "$STAMPS"; then
  git -C "$CLONE" reset -q --hard HEAD
fi
if [ -z "$(git -C "$CLONE" status --porcelain)" ]; then
  log "outcome=no-change $counts"
  exit 0
fi

step=commit
git -C "$CLONE" commit -q -s -F "$tmp/message" >> "$out" 2>&1

step=gate
remote_sha=$(git -C "$CLONE" rev-parse -q --verify refs/remotes/origin/data || echo "$ZERO")
printf 'refs/heads/data %s refs/heads/data %s\n' "$(git -C "$CLONE" rev-parse HEAD)" "$remote_sha" |
  (cd "$CLONE" && python3 "$tmp/tools/gate.py") >> "$out" 2>&1

step=push
git -C "$CLONE" push -q origin data >> "$out" 2>&1

step=verify
local_sha=$(git -C "$CLONE" rev-parse HEAD)
remote_sha=$(git -C "$CLONE" ls-remote origin refs/heads/data | cut -f1)
[ "$local_sha" = "$remote_sha" ]
log "outcome=pushed sha=${local_sha:0:12} $counts"
