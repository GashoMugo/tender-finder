#!/usr/bin/env bash
# publish-snapshot.sh — generate the Tender Finder snapshot and publish it to
# the gasho.tech repo (data/tenders-snapshot.json) on main.
#
# Usage:
#   scripts/publish-snapshot.sh            real publish (commit + push)
#   scripts/publish-snapshot.sh --dry-run  generate + copy into the publisher
#                                          clone; NEVER commits or pushes.
#
# DEST_REPO (default: ../gasho.tech beside this checkout) must be a clone that
# ONLY this job uses. It is hard-reset to origin/main on every run, so the
# script refuses any clone not marked with:
#   git -C <clone> config publisher.owned true
#
# Flow:
#   1. take a lock; the whole run is limited to 15 minutes
#   2. run tender_finder.py --json into a temp file
#   3. refuse invalid JSON or an empty tender list
#   4. reset the publisher clone to origin/main, copy the snapshot in
#   5. if it changed: commit and push that one commit (on rejection: reset to
#      the new origin/main, commit again, push once more)
#
# Cache freshness: the fetch cache TTL defaults to 24h but this runs every 3h,
# so we export TENDERFINDER_CACHE_TTL_HOURS=3 (documented env override).
#
# Every publish is appended to logs/publish.log.
set -euo pipefail

ROOT="${ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
DEST_REPO="${DEST_REPO:-$ROOT/../gasho.tech}"
DEST_REL="data/tenders-snapshot.json"
DEST="$DEST_REPO/$DEST_REL"
LOG="$ROOT/logs/publish.log"
LIMIT="${PUBLISH_TIMEOUT:-900}"

DRY_RUN=0
case "${1:-}" in
  "") ;;
  "--dry-run") DRY_RUN=1 ;;
  *) echo "usage: $0 [--dry-run]" >&2; exit 2 ;;
esac

mkdir -p "$ROOT/logs"
MODE=$([ "$DRY_RUN" -eq 1 ] && echo dry-run || echo publish)
log() { echo "$(date -Is) [$MODE] $*" >> "$LOG"; }
die() { log "ERROR: $*"; echo "ERROR: $*" >&2; exit 1; }

# Re-run ourselves under a lock and a hard time limit. -o keeps the lock out of
# child processes, so a stray one cannot hold it after the run ends.
if [ "${PUBLISH_LOCKED:-}" != 1 ]; then
  rc=0
  PUBLISH_LOCKED=1 flock -n -o -E 75 "$ROOT/logs/publish.lock" \
    timeout --kill-after=10 "$LIMIT" bash "${BASH_SOURCE[0]}" "$@" || rc=$?
  case "$rc" in
    75) log "another run holds the lock; skipping" ;;
    124|137) log "ERROR: run exceeded ${LIMIT}s and was stopped" ;;
  esac
  exit "$rc"
fi
unset PUBLISH_LOCKED

# Refuse before doing any work: this clone gets hard-reset below.
[ "$(git -C "$DEST_REPO" rev-parse --show-prefix 2>/dev/null || echo no)" = "" ] \
  && git -C "$DEST_REPO" remote get-url origin 2>/dev/null | grep -q 'gasho\.tech' \
  || die "$DEST_REPO is not a gasho.tech clone; refusing to publish"
[ "$(git -C "$DEST_REPO" config --local --get publisher.owned || true)" = "true" ] \
  || die "$DEST_REPO is not marked as the publisher's own clone; refusing to touch it"

TMP="$(mktemp "${TMPDIR:-/tmp}/tenders-snapshot-XXXXXX.json")"
trap 'rm -f "$TMP"' EXIT

log "start: generating snapshot -> $TMP"
export TENDERFINDER_CACHE_TTL_HOURS=3
python3 "$ROOT/tender_finder.py" --json "$TMP" || die "tender_finder.py failed (exit $?)"

# An empty list means the sources failed; keep the last good page instead.
python3 -c 'import json,sys; sys.exit(0 if json.load(open(sys.argv[1])).get("tenders") else 1)' "$TMP" \
  || die "snapshot is not valid JSON or holds no tenders; nothing published"
log "snapshot generated ($(wc -c < "$TMP") bytes)"

cd "$DEST_REPO"
# A source outage can leave a few tenders behind. Refuse the list only when it is
# under half of what the page shows now AND a source that supplied records then
# is not "ok" now. A small list from working sources is published, and sources
# that supplied nothing last time are ignored.
check_not_short() {
  python3 - "$DEST_REL" "$TMP" <<'PY' || die "list is short and a source is failing; nothing published"
import json, sys
try:
    with open(sys.argv[1]) as f:
        old = json.load(f)
    before = len(old["tenders"])
    supplied = {s["source"] for s in old["source_health"] if s["records"] > 0}
except (OSError, ValueError, KeyError, TypeError):
    sys.exit(0)  # nothing usable to compare with
with open(sys.argv[2]) as f:
    new = json.load(f)
failing = [s["source"] for s in new.get("source_health", [])
           if s["source"] in supplied and s["status"] != "ok"]
if failing and len(new["tenders"]) * 2 < before:
    sys.exit(f"{len(new['tenders'])} tenders against {before} published; not ok: {', '.join(failing)}")
PY
}

# Start from exactly what origin has: nothing left behind in this clone can ship.
sync_and_copy() {
  # A killed run can leave git locks. The clone is ours and we hold the run lock.
  rm -f .git/index.lock .git/HEAD.lock .git/ORIG_HEAD.lock .git/packed-refs.lock \
    .git/refs/heads/main.lock .git/refs/remotes/origin/main.lock
  git fetch -q origin main || die "git fetch failed in $DEST_REPO"
  git checkout -q -f -B main FETCH_HEAD || die "git checkout failed in $DEST_REPO"
  git reset -q --hard FETCH_HEAD || die "git reset failed in $DEST_REPO"
  BASE="$(git rev-parse HEAD)"
  check_not_short
  mkdir -p data
  rm -f "$DEST_REL"  # never write through a symlink
  cp "$TMP" "$DEST"
  chmod 644 "$DEST"
}

# 0 = pushed or nothing to do, 1 = push rejected
commit_and_push() {
  git add -- "$DEST_REL" || die "git add failed"
  if git diff --cached --quiet; then
    log "no change"
    echo "no change"
    return 0
  fi
  git -c user.name='GashoMugo' -c user.email='denismugo101@gmail.com' \
    commit -q -m "data(tenders): refresh tender snapshot ($(date +%F))"
  [ "$(git rev-parse HEAD^)" = "$BASE" ] \
    && [ "$(git diff --name-only "$BASE" HEAD)" = "$DEST_REL" ] \
    || die "the commit holds more than the snapshot; not pushing"
  git push -q origin HEAD:refs/heads/main || return 1
  log "pushed origin main $(git rev-parse --short HEAD)"
  echo "published: $DEST"
}

sync_and_copy
if [ "$DRY_RUN" -eq 1 ]; then
  log "dry-run: copied snapshot, skipped commit/push"
  git status --short
  echo "dry-run complete: snapshot copied, nothing committed or pushed"
  exit 0
fi
commit_and_push && exit 0

log "push rejected; redoing the commit on the new origin/main once"
sync_and_copy
commit_and_push && exit 0
die "push failed after one retry"
