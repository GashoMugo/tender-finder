#!/usr/bin/env bash
# publish-snapshot.sh — generate the Tender Finder snapshot and publish it to
# the gasho.tech repo (data/tenders-snapshot.json) on main.
#
# Usage:
#   scripts/publish-snapshot.sh            real publish (copy + commit + push)
#   scripts/publish-snapshot.sh --dry-run  generate + copy + log only;
#                                          NEVER commits or pushes.
#
# Flow:
#   1. run tender_finder.py --json into a temp file
#   2. validate it parses as JSON
#   3. copy to gasho.tech/data/tenders-snapshot.json
#   4. if the file changed in git: commit (GashoMugo) and push origin main
#      (on push rejection: git pull --rebase origin main, retry push once)
#      if unchanged: log 'no change', exit 0
#
# Cache freshness: the fetch cache TTL defaults to 24h but this runs every 3h,
# so a publish run must never serve data older than the schedule. We therefore
# export TENDERFINDER_CACHE_TTL_HOURS=3 here (documented env override) — cache
# is still used, but only entries <= 3h old count as fresh; anything older is
# refetched.
#
# Every publish is appended to logs/publish.log.
set -euo pipefail

# Paths derive from this script's location so the job runs from any clone;
# override with ROOT=/path DEST_REPO=/path if the layout ever moves.
ROOT="${ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
DEST_REPO="${DEST_REPO:-$ROOT/../gasho.tech}"
DEST_REL="data/tenders-snapshot.json"
DEST="$DEST_REPO/$DEST_REL"
LOG="$ROOT/logs/publish.log"

DRY_RUN=0
case "${1:-}" in
  "") ;;
  "--dry-run") DRY_RUN=1 ;;
  *) echo "usage: $0 [--dry-run]" >&2; exit 2 ;;
esac

mkdir -p "$ROOT/logs"
MODE=$([ "$DRY_RUN" -eq 1 ] && echo dry-run || echo publish)
log() { echo "$(date -Is) [$MODE] $*" >> "$LOG"; }

TMP="$(mktemp "${TMPDIR:-/tmp}/tenders-snapshot-XXXXXX.json")"
trap 'rm -f "$TMP"' EXIT

log "start: generating snapshot -> $TMP"
export TENDERFINDER_CACHE_TTL_HOURS=3
if ! python3 "$ROOT/tender_finder.py" --json "$TMP"; then
  log "ERROR: tender_finder.py failed (exit $?)"
  exit 1
fi

if ! python3 -m json.tool "$TMP" > /dev/null 2>&1; then
  log "ERROR: generated snapshot is not valid JSON: $TMP"
  exit 1
fi
log "snapshot generated ($(wc -c < "$TMP") bytes)"

mkdir -p "$DEST_REPO/data"
cp "$TMP" "$DEST"
log "copied snapshot to $DEST"

if [ "$DRY_RUN" -eq 1 ]; then
  log "dry-run: skipped commit/push"
  echo "dry-run complete: snapshot copied, nothing committed or pushed"
  exit 0
fi

cd "$DEST_REPO"
# DEST_REPO is env-overridable: refuse to commit/push anywhere but a gasho.tech clone.
if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1 \
   || ! git remote get-url origin 2>/dev/null | grep -q 'gasho\.tech'; then
  log "ERROR: $DEST_REPO is not a gasho.tech clone; refusing to publish"
  echo "ERROR: $DEST_REPO is not a gasho.tech clone; refusing to publish" >&2
  exit 1
fi
# Always publish from main — a stray feature branch would strand the commit.
if [ "$(git rev-parse --abbrev-ref HEAD)" != "main" ]; then
  if ! git checkout main; then
    log "ERROR: git checkout main failed in $DEST_REPO"
    echo "ERROR: git checkout main failed in $DEST_REPO" >&2
    exit 1
  fi
  if ! git pull --rebase origin main; then
    log "ERROR: git pull --rebase origin main failed in $DEST_REPO"
    echo "ERROR: git pull --rebase origin main failed in $DEST_REPO" >&2
    exit 1
  fi
fi
git add -- "$DEST_REL"
if git diff --cached --quiet -- "$DEST_REL"; then
  log "no change"
  echo "no change"
  exit 0
fi

git -c user.name='GashoMugo' -c user.email='denismugo101@gmail.com' \
  commit -m "data(tenders): refresh tender snapshot ($(date +%F))" -- "$DEST_REL"
log "committed $DEST_REL"

if git push origin main; then
  log "pushed origin main"
  echo "published: $DEST"
  exit 0
fi

log "push rejected; rebasing on origin main and retrying once"
if git pull --rebase origin main && git push origin main; then
  log "pushed origin main after rebase"
  echo "published: $DEST"
  exit 0
fi

log "ERROR: push failed after rebase retry"
echo "ERROR: push failed after rebase retry" >&2
exit 1
