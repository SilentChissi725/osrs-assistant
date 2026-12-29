#!/bin/bash
# Tests deploy/update.sh with a local "GitHub" and a fake docker. Changes nothing outside a temp folder.
set -uo pipefail
SCRIPT="$(cd "$(dirname "$0")/.." && pwd)/deploy/update.sh"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
export GIT_CONFIG_GLOBAL="$T/gitconfig" GIT_CONFIG_NOSYSTEM=1
git config --global user.name test; git config --global user.email test@test; git config --global init.defaultBranch main
passed=0; failed=0
check() { if eval "$2"; then passed=$((passed+1)); echo "ok   - $1"; else failed=$((failed+1)); echo "FAIL - $1"; fi; }

mkdir "$T/bin"
cat >"$T/bin/docker" <<'D'
#!/bin/bash
echo "$*" >>"$FAKE/docker.log"
case "$*" in
  *config*) ! grep -q BROKEN docker-compose.yml ;;
  *up*) ! grep -q CRASH docker-compose.yml ;;
esac
D
cat >"$T/bin/notify" <<'N'
#!/bin/bash
echo "$*" >>"$FAKE/notify.log"
N
chmod +x "$T/bin/"*
export PATH="$T/bin:$PATH"

setup() { # makes a clean server and GitHub
  FAKE="$T/$1"; export FAKE; mkdir -p "$FAKE"
  export OSRS_NOTIFY="$T/bin/notify" OSRS_LOCK="$FAKE/lock"
  git init -q --bare "$FAKE/github.git"
  git clone -q "$FAKE/github.git" "$FAKE/dev" 2>/dev/null
  mkdir "$FAKE/dev/deploy"; cp "$SCRIPT" "$FAKE/dev/deploy/"
  echo v1 >"$FAKE/dev/docker-compose.yml"; echo .env >"$FAKE/dev/.gitignore"
  publish "first"
  git clone -q "$FAKE/github.git" "$FAKE/server/app"
  touch "$FAKE/docker.log" "$FAKE/notify.log"
}
publish() { git -C "$FAKE/dev" add -A; git -C "$FAKE/dev" commit -qm "$1"; git -C "$FAKE/dev" push -q origin HEAD:main 2>/dev/null; }
run() { out="$(bash "$FAKE/server/app/deploy/update.sh" "$@" 2>&1)"; code=$?; }
version() { cat "$FAKE/server/app/docker-compose.yml"; }
notes() { wc -l <"$FAKE/notify.log"; }

setup same; run
check "no new version: does nothing" '[ $code = 0 ] && [[ $out == "Up to date"* ]] && [ ! -s "$FAKE/docker.log" ] && [ "$(notes)" = 0 ]'

setup files; echo v2 >"$FAKE/dev/docker-compose.yml"; publish "second"; run --check
check "--check shows the change but does not apply it" '[ $code = 0 ] && [[ $out == *"- second"* ]] && [ "$(version)" = v1 ]'
run
check "no .env: updates only the files" '[ $code = 0 ] && [ "$(version)" = v2 ] && [ ! -s "$FAKE/docker.log" ]'
check "tells the owner what changed" 'grep -q "second" "$FAKE/notify.log"'

setup norestart; printf 'DISCORD_TOKEN=secret\nAUTO_RESTART=no\n' >"$FAKE/server/app/.env"; echo v2 >"$FAKE/dev/docker-compose.yml"; publish "second"; run
check "AUTO_RESTART=no: checks settings, starts nothing" '[ $code = 0 ] && [ "$(version)" = v2 ] && grep -q config "$FAKE/docker.log" && ! grep -q "up -d" "$FAKE/docker.log"'
check ".env stays the same" 'grep -q "DISCORD_TOKEN=secret" "$FAKE/server/app/.env"'

setup restart; echo 'AUTO_RESTART=yes' >"$FAKE/server/app/.env"; echo v2 >"$FAKE/dev/docker-compose.yml"; publish "second"; run
check "AUTO_RESTART=yes: starts the new version" '[ $code = 0 ] && grep -q "up -d --build" "$FAKE/docker.log"'

setup broken; echo 'AUTO_RESTART=yes' >"$FAKE/server/app/.env"; echo BROKEN >"$FAKE/dev/docker-compose.yml"; publish "bad"; run
check "settings not valid: goes back to the old version" '[ $code = 1 ] && [ "$(version)" = v1 ] && grep -q "is back" "$FAKE/notify.log"'
run; run
check "does not try the failed version again" '[ $code = 0 ] && [[ $out == *"failed before"* ]] && [ "$(notes)" = 1 ]'
echo v3 >"$FAKE/dev/docker-compose.yml"; publish "fixed"; run
check "installs the fix after a failed version" '[ $code = 0 ] && [ "$(version)" = v3 ]'

setup crash; echo 'AUTO_RESTART=yes' >"$FAKE/server/app/.env"; echo CRASH >"$FAKE/dev/docker-compose.yml"; publish "crash"; run
check "containers do not start: old version runs again" '[ $code = 1 ] && [ "$(version)" = v1 ] && [ "$(grep -c "up -d" "$FAKE/docker.log")" = 2 ]'

setup edited; echo mine >"$FAKE/server/app/docker-compose.yml"; echo v2 >"$FAKE/dev/docker-compose.yml"; publish "second"; run
check "file changed on the server: keeps it and stops" '[ $code = 1 ] && [ "$(version)" = mine ]'

setup rewritten; git -C "$FAKE/dev" commit -q --amend -m "other"; git -C "$FAKE/dev" push -qf origin HEAD:main 2>/dev/null; run
check "history rewritten: stops" '[ $code = 1 ] && [[ $out == *rewritten* ]]'

setup offline; mv "$FAKE/github.git" "$FAKE/gone"; run; run; run
check "GitHub not available: one notification, not three" '[ $code = 1 ] && [ "$(notes)" = 1 ]'

setup self; { sed 's/^main "\$@"$//' "$SCRIPT"; echo '# much longer file'; echo 'main "$@"'; } >"$FAKE/dev/deploy/update.sh"; publish "new updater"; run
check "can replace its own file while it runs" '[ $code = 0 ] && grep -q "much longer" "$FAKE/server/app/deploy/update.sh"'

setup busy; ( flock 8; sleep 2 ) 8>"$FAKE/lock" & sleep 0.5; run; wait
check "two updates at the same time: the second one stops" '[ $code = 0 ] && [[ $out == *"running already"* ]]'

echo; echo "$passed passed, $failed failed"; [ "$failed" = 0 ]
