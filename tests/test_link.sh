#!/bin/bash
# The real uploader against the real upload server, on this computer. Needs go, python3 with aiohttp, openssl.
set -uo pipefail
cd "$(dirname "$0")/.."
PYTHON="${PYTHON:-python3}"
work="$(mktemp -d)"; failed=0
trap 'kill "${server:-}" 2>/dev/null; rm -rf "$work"' EXIT
check() { if eval "$2"; then echo "ok   - $1"; else failed=1; echo "FAIL - $1"; fi; }
(cd uploader && go build -o "$work/uploader" .) || exit 1
mkdir "$work/plugin"
sed 's/"ExampleAccount"/"Tester One"/' tests/samples/account-example.json > "$work/plugin/Tester One.json"

run_server() {
  (cd api && PYTHONPATH=../wiki-sync ACCOUNTS_FOLDER="$work/Accounts" PUBLIC_ADDRESS=127.0.0.1:18443 PUBLIC_PORT=18443 PRIVATE_PORT=18090 \
    exec "$PYTHON" -m accounts) >"$work/log" 2>&1 &
  server=$!
  for _ in $(seq 50); do curl -s -o /dev/null "http://127.0.0.1:18090/accounts?discord=1" && return; sleep 0.2; done
  cat "$work/log"; exit 1
}
ask() { curl -s -H 'Content-Type: application/json' "http://127.0.0.1:18090$1" "${@:2}"; }
up() { "$work/uploader" "$work/plugin" "$work/settings.json" "$1"; }

run_server
text="$(ask /register -d '{"discord":"1"}' | sed 's/.*"text": *"\([^"]*\)".*/\1/')"
out="$(up "$text")"; check "links and sends" '[[ $out == "Last sent: Tester One, "* ]] || { echo "$out"; false; }'
list="$(ask '/accounts?discord=1')"; check "the bot sees the account" '[[ $list == *"Tester One"*ironman* ]]'
out="$(up "$text")"; check "the link text works only one time" '[[ $out == *"was used before"* ]]'
out="$(up -)"; check "no change: sends nothing" '[[ $out == "Last sent: Tester One, "*"No change, checked"* ]]'
xp() { sed -i "s/\"totalXp\": *[0-9]*/\"totalXp\": $1/" "$work/plugin/Tester One.json"; }
kill "$server"; wait "$server" 2>/dev/null
out="$(up -)"; check "server offline and no change: does not try to reach it" '[[ $out == *"No change, checked"* ]]'
xp 11
out="$(up -)"; check "server offline and a change: says so" '[[ $out == *"no contact with the server"* ]]'
run_server
out="$(up -)"; check "server is back: sends the change" '[[ $out == "Last sent: Tester One, "* && $out != *"No change"* ]]'
ask /unlink -d '{"discord":"1","rsn":"tester one"}' >/dev/null
xp 12
out="$(up -)"; check "after unlink, the PC is not linked" '[[ $out == "Not linked any more"* ]]'
check "the log has no names and no link text" '! grep -qiE "tester|OSRS1" "$work/log"'
[ "$failed" = 0 ]
