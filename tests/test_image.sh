#!/bin/bash
# Starts the finished image and checks it. It needs no GPU and downloads no model.
set -uo pipefail
IMAGE="${1:?give the image name}"
NAME="osrs-image-test"
docker image inspect "$IMAGE" >/dev/null || exit 1
trap 'docker rm -f "$NAME" >/dev/null 2>&1' EXIT
failed=0
check() { if eval "$2"; then echo "ok   - $1"; else failed=1; echo "FAIL - $1"; fi; }
# Read the full log first. With "docker logs | grep -q", grep stops at the first match, docker then
# fails, and "pipefail" reports a text as absent although it is there.
log_has() { local text; text="$(docker logs "$NAME" 2>&1)"; grep -qE -- "$1" <<<"$text"; }
wait_for() { for _ in $(seq 60); do log_has "$1" && return 0; sleep 1; done; return 1; }
ids=(-e DISCORD_TOKEN=not-a-real-token -e DISCORD_GUILD_ID=1234567890123456789)

out="$(docker run --rm "$IMAGE" 2>&1)"; code=$?
check "no settings: stops and names both settings" '[ $code = 1 ] && [[ $out == *"DISCORD_TOKEN is empty"* && $out == *"DISCORD_GUILD_ID must be"* ]]'

# A model name that does not exist: the model server must start, fail and start again.
docker run -d --name "$NAME" "${ids[@]}" -e LLAMA_ARG_HF_REPO=osrs-test/does-not-exist "$IMAGE" >/dev/null
wait_for "\[bot\] Discord login failed"; check "the bot starts and explains a wrong token" '[ $? = 0 ]'
wait_for "\[model\] "
# No contact here, so this test never sends a request to the wiki.
wait_for "\[prices\] stopped. Correct the problem"; code=$?
check "the price log asks for the contact and is not started again" '[ $code = 0 ] && log_has "Contact for the OSRS Wiki"'
out="$(docker exec -u 99:100 -w /opt/osrs/wiki-sync -e PYTHONPATH=/opt/osrs/python "$NAME" python3 -c '
from pathlib import Path
from prices.store import Store
store = Store(Path("/data/Prices"))
store.add("hour", 1790812800, [(2, 1.5, 1, None, 0)])
print("log", store.hours("hour"), Path("/etc/ssl/certs/ca-certificates.crt").exists(), Path("/data/Prices/status.json").exists())' 2>&1)"
check "the price log can write and read as user 99:100" '[[ $out == "log {1790812800} True True" ]] || { echo "$out"; false; }'
wait_for "\[accounts\] Ready"; code=$?
out="$(docker exec "$NAME" sh -c 'curl -sk https://127.0.0.1:8443/v1/health; curl -sk -o /dev/null -w " %{http_code}" "https://127.0.0.1:8443/accounts?discord=1"; stat -c " %a %u" /data/Accounts /data/Accounts/tls/key.pem' 2>&1)"
check "the upload server answers with TLS, and its folder is private" '[ $code = 0 ] && [[ $out == *"\"ok\": true"*404*700\ 99*600\ 99* ]] || { echo "$out"; false; }'
wait_for "\[wiki\] stopped. Correct the problem"; code=$?
check "the wiki copy asks for the contact, and the bot can start an update" '[ $code = 0 ] && docker exec -u 99:100 "$NAME" sh -c "test -s /data/Wiki/pages.db && touch /data/Wiki/update-now"'
out="$(docker exec -u 99:100 "$NAME" curl -s "http://127.0.0.1:8090/search?question=whip" 2>&1)"
check "the search says that the wiki copy is not ready" '[[ $out == *"not ready yet"* ]] || { echo "$out"; false; }'
out="$(docker exec -u 99:100 -w /opt/osrs/wiki-sync "$NAME" python3 -c '
import sqlite3
sqlite3.connect(":memory:").execute("CREATE VIRTUAL TABLE t USING fts5 (a)")
print("full text search works")' 2>&1)"
check "SQLite has the full text search" '[[ $out == "full text search works" ]] || { echo "$out"; false; }'
# An error message also starts with [model], so a line in the log is not sufficient.
check "the model server finds its libraries" '! log_has "shared librar|code 127|ENOENT|EACCES"'
users="$(docker exec "$NAME" sh -c 'for p in /proc/[0-9]*; do tr "\0" " " <$p/cmdline 2>/dev/null | grep -qE "^(/app/llama-server|/usr/local/bin/node /opt/osrs/dist/main)" && sed -n "s/^Uid:\t\([0-9]*\).*/\1/p" $p/status; done; stat -c %u:%g /data/Models /data/Prices /data/Accounts /data/Wiki')"
check "the data folders belong to 99:100 and no program runs as root" '[ "$(grep -cx 99:100 <<<"$users")" = 4 ] && ! grep -qx 0 <<<"$users"'
start=$SECONDS; docker stop -t 20 "$NAME" >/dev/null; took=$((SECONDS - start))
check "stops cleanly (${took} s)" '[ $took -lt 12 ] && [ "$(docker inspect -f "{{.State.ExitCode}}" "$NAME")" = 0 ]'
logs="$(docker logs "$NAME" 2>&1)"
check "the log does not show the token" '[ -n "$logs" ] && [[ $logs != *not-a-real-token* ]]'

version="$(docker run --rm --entrypoint node "$IMAGE" /opt/osrs/dist/model-check.js 2>&1)"; code=$?
check "the model server runs as user 99:100 and shows its version" '[ $code = 0 ] && [[ $version == *version* ]]'

# A very small real model (1 MB, it writes nonsense): shows that this model server accepts the form of the plans.
docker rm -f "$NAME" >/dev/null 2>&1
docker run -d --name "$NAME" "${ids[@]}" -e LLAMA_ARG_HF_REPO=ggml-org/test-model-stories260K "$IMAGE" >/dev/null
wait_for "\[assistant\] Ready"
ready=1; for _ in $(seq 90); do docker exec "$NAME" curl -fs http://127.0.0.1:8080/health >/dev/null 2>&1 && ready=0 && break; sleep 1; done
plans="$(docker exec -i -u 99:100 -w /opt/osrs/api -e PYTHONPATH=/opt/osrs/python:/opt/osrs/wiki-sync "$NAME" python3 - <"$(dirname "$0")/plan_check.py" 2>&1)"
check "a real model server plans and answers from start to end" '[ $ready = 0 ] && [[ $plans == *"first plan starts well"*"later plan starts well"*"writes: True - answer at the end: True"* ]] || { echo "$plans"; docker logs "$NAME" 2>&1 | grep "\[model\]" | tail -n 15; false; }'
ask() { docker exec "$NAME" curl -s -m 300 -H "Content-Type: application/json" -d '{"discord":"1","question":"hello"}' http://127.0.0.1:8091/ask 2>&1; }
answer="$(ask)"
check "without search data, the assistant says that it is not ready" '[[ $answer == *"preparing my wiki search"* ]] || { echo "$answer"; false; }'
check "the check command of the assistant can start" 'docker exec "$NAME" sh -c "grep -q assistant.check /usr/local/bin/assistant-check && command -v setpriv" >/dev/null'

docker exec -u 99:100 -w /opt/osrs/wiki-sync -e PYTHONPATH=/opt/osrs/python "$NAME" python3 -c '
from pathlib import Path
from search.index import build
build(Path("/data/Wiki/pages.db"), Path("/data/Wiki/search.db"))' >/dev/null 2>&1
# The small model cannot hold our questions. Here it counts only that the second server starts, stops, and the file is there.
compared="$(timeout 400 docker exec "$NAME" assistant-compare ggml-org/test-model-stories260K 2>&1)"
check "two models can be compared" '[[ $compared == *"Ready. The answers are in answers.md"* ]] && docker exec "$NAME" grep -q "^Model 2: ggml-org" /data/Compare/key.txt && ! docker exec "$NAME" curl -fs -m 3 http://127.0.0.1:8082/health >/dev/null 2>&1 || { echo "$compared" | tail -n 20; false; }'

run() { docker run --rm --entrypoint "$1" "$IMAGE" "${@:2}" 2>&1; }
out="$(run node -e "import('/opt/osrs/node_modules/@snazzah/davey/index.js').then((d) => console.log('voice', (d.default ?? d).DAVE_PROTOCOL_VERSION))")"
check "the voice encryption module loads" '[[ $out == voice\ [0-9]* ]]'
run node /opt/osrs/dist/healthcheck.js >/dev/null; code=$?
check "the health check fails if the bot does not run" '[ $code = 1 ]'
out="$(run sh -c 'ls /opt/osrs/dist; echo "version=$APP_VERSION"')"
check "has a version and no test files" '[[ $out == *main.js* && $out != *.test.js* && $out =~ version=[0-9a-z]+ && $out != *"version=dev"* ]]'
[ "$failed" = 0 ] || { echo "--- model check"; echo "$version" | tail -n 5; echo "--- log"; echo "$logs" | tail -n 40; }
[ "$failed" = 0 ]
