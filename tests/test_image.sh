#!/bin/bash
# Starts the finished image with bad settings and checks that it explains the problem.
set -uo pipefail
IMAGE="${1:?give the image name}"
failed=0
docker image inspect "$IMAGE" >/dev/null || exit 1
check() { if eval "$2"; then echo "ok   - $1"; else failed=1; echo "FAIL - $1"; fi; }

out="$(docker run --rm "$IMAGE" 2>&1)"; code=$?
check "no settings: stops and names both settings" '[ $code = 1 ] && [[ $out == *"DISCORD_TOKEN is empty"* && $out == *"DISCORD_GUILD_ID must be"* ]]'

out="$(timeout 60 docker run --rm -e DISCORD_TOKEN=not-a-real-token -e DISCORD_GUILD_ID=1234567890123456789 "$IMAGE" 2>&1)"; code=$?
check "false token: stops with a clear message" '[ $code = 1 ] && [[ $out == *"Discord login failed"* ]]'
check "false token: does not show the token" '[[ $out != *"not-a-real-token"* ]]'

out="$(docker run --rm --entrypoint id "$IMAGE" 2>&1)"
check "does not run as root" '[[ $out == *"uid=99"* && $out == *"gid=100"* ]]'

out="$(docker run --rm --entrypoint node "$IMAGE" -e "import('@snazzah/davey').then((d) => console.log('voice', (d.default ?? d).DAVE_PROTOCOL_VERSION))" 2>&1)"
check "voice encryption module loads" '[[ $out == voice\ [0-9]* ]]'

docker run --rm --entrypoint node "$IMAGE" dist/healthcheck.js >/dev/null 2>&1; code=$?
check "health check fails if the bot does not run" '[ $code = 1 ]'

out="$(docker run --rm --entrypoint sh "$IMAGE" -c 'ls dist; echo "version=$APP_VERSION"' 2>&1)"
check "has a version and no test files" '[[ $out == *main.js* && $out != *.test.js* && $out =~ version=[0-9a-z]+ && $out != *"version=dev"* ]]'
[ "$failed" = 0 ]
