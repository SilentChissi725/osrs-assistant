#!/bin/bash
# Updates this folder from the "main" branch on GitHub.
#
#   update.sh           update if there is something new
#   update.sh --check   only show what would change
#
# It never touches .env, models or data. If an update fails, it goes back to the old version
# and does not try that version again.
#
# Everything is inside functions, because an update can replace this file while it runs.
set -uo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BASE_DIR="$(dirname "$APP_DIR")"
KEY="${OSRS_KEY:-$BASE_DIR/keys/github_readonly}"
STATE_DIR="${OSRS_STATE_DIR:-$BASE_DIR/updater}"
LOCK="${OSRS_LOCK:-/tmp/osrs-assistant-update.lock}"
NOTIFY="${OSRS_NOTIFY:-/usr/local/emhttp/webGui/scripts/notify}"
LOG="$STATE_DIR/update.log"

export GIT_SSH_COMMAND="ssh -i '$KEY' -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=20 -o StrictHostKeyChecking=yes -o UserKnownHostsFile='$BASE_DIR/keys/known_hosts'"
export GIT_TERMINAL_PROMPT=0

repo() { git -c safe.directory="$APP_DIR" -c core.fileMode=false -c core.hooksPath=/dev/null -C "$APP_DIR" "$@"; }
compose() { (cd "$APP_DIR" && docker compose "$@"); }
log() { echo "$(date '+%F %T') $*" | tee -a "$LOG"; }

notify() { # level, title, text
  [ -x "$NOTIFY" ] || return 0
  "$NOTIFY" -e "OSRS Assistant" -s "$2" -d "$3" -i "$1" >/dev/null 2>&1 || true
}

# The timer runs often. Send a notification only the first time that a problem shows.
fail() {
  log "ERROR: $1"
  if [ "$(cat "$STATE_DIR/last_error" 2>/dev/null)" != "$1" ]; then
    echo "$1" >"$STATE_DIR/last_error"
    notify alert "OSRS Assistant update problem" "$1"
  fi
  exit 1
}

auto_restart() {
  [ -f "$APP_DIR/.env" ] && grep -qiE '^AUTO_RESTART=["'\'']?yes["'\'']?[[:space:]]*$' "$APP_DIR/.env"
}

start_containers() { compose up -d --build --wait --wait-timeout 600 >>"$LOG" 2>&1; }

go_back() { # old commit, new commit, reason
  echo "$2" >"$STATE_DIR/failed_version"
  repo reset -q --hard "$1" || fail "$3 The old version could not be restored. Look at $LOG"
  if auto_restart && ! start_containers; then
    fail "$3 The old version is back, but its containers did not start. Look at $LOG"
  fi
  fail "$3 The old version (${1:0:7}) is back. Look at $LOG"
}

main() {
  mkdir -p "$STATE_DIR"
  exec 9>"$LOCK"
  flock -n 9 || { echo "An update is running already."; exit 0; }
  [ -f "$LOG" ] && tail -n 1000 "$LOG" >"$LOG.tmp" && mv "$LOG.tmp" "$LOG"

  [ "$(repo rev-parse --abbrev-ref HEAD 2>/dev/null)" = main ] || fail "$APP_DIR is not on the main branch."
  [ -z "$(repo status --porcelain --untracked-files=no)" ] ||
    fail "A project file was changed on the server. The update stopped so that your change is not lost."
  repo fetch -q origin +refs/heads/main:refs/remotes/origin/main 2>>"$LOG" || fail "Could not get updates from GitHub."

  local old new
  old="$(repo rev-parse HEAD)" && new="$(repo rev-parse origin/main)" || fail "Could not read the versions."

  if [ "$old" = "$new" ]; then
    rm -f "$STATE_DIR/last_error"
    echo "Up to date (${old:0:7})."
    exit 0
  fi
  repo merge-base --is-ancestor "$old" "$new" || fail "The history on GitHub was rewritten. Update by hand."

  if [ "${1:-}" = --check ]; then
    echo "New version: ${old:0:7} -> ${new:0:7}"
    repo log --no-merges --format='- %s' "$old..$new"
    exit 0
  fi
  if [ "$(cat "$STATE_DIR/failed_version" 2>/dev/null)" = "$new" ]; then
    echo "Version ${new:0:7} failed before. Wait for a newer version."
    exit 0
  fi

  log "Update ${old:0:7} -> ${new:0:7}"
  repo merge -q --ff-only "$new" >>"$LOG" 2>&1 || fail "Git could not update the files. Look at $LOG"

  if [ -f "$APP_DIR/.env" ]; then
    # --quiet: without it, this command prints the secrets from .env.
    compose --profile test config --quiet 2>>"$LOG" ||
      go_back "$old" "$new" "The new settings are not valid. Perhaps .env needs a new line."
    if auto_restart; then
      start_containers || go_back "$old" "$new" "The new version did not start."
    fi
  fi

  rm -f "$STATE_DIR/last_error" "$STATE_DIR/failed_version"
  log "Done. Now on ${new:0:7}"
  notify normal "OSRS Assistant updated" "$(repo log --no-merges --format='%s' -n 5 "$old..$new" | paste -sd ';' | sed 's/;/; /g')"
  exit 0
}

main "$@"
