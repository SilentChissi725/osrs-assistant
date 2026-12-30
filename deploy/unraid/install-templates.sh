#!/bin/bash
# Puts the two templates in the Unraid "Add Container" list and fills in the values from .env.
# It does not start anything and does not replace a template that exists.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="${OSRS_ENV:-$HERE/../../.env}"
TARGET="${OSRS_TEMPLATES:-/boot/config/plugins/dockerMan/templates-user}"

[ -d "$(dirname "$TARGET")" ] || { echo "This is not an Unraid server: $TARGET not found."; exit 1; }
mkdir -p "$TARGET"

setting() { [ -f "$ENV_FILE" ] && sed -n "s/^$1=//p" "$ENV_FILE" | tail -n 1 | tr -d "\r\"' " || true; }

# fill FILE FIELD VALUE PATTERN: accepts only a value with the expected form
fill() {
  if [[ "$3" =~ ^$4$ ]]; then
    sed -i "/Target=\"$2\"/s|/>\$|>$3</Config>|" "$1"
    echo "  $2: filled in from .env"
  else
    echo "  $2: empty, type it in Unraid"
  fi
}

for name in my-OSRS-LLM.xml my-OSRS-Assistant.xml; do
  if [ -e "$TARGET/$name" ]; then
    echo "$name: exists, not changed"
    continue
  fi
  echo "$name:"
  work="$(mktemp)"
  cp "$HERE/$name" "$work"
  if [ "$name" = my-OSRS-LLM.xml ]; then
    fill "$work" NVIDIA_VISIBLE_DEVICES "$(setting GPU_UUID)" 'GPU-[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}'
  else
    fill "$work" DISCORD_TOKEN "$(setting DISCORD_TOKEN)" '[A-Za-z0-9._-]{50,100}'
    fill "$work" DISCORD_GUILD_ID "$(setting DISCORD_GUILD_ID)" '[0-9]{17,20}'
    fill "$work" OWNER_ID "$(setting OWNER_ID)" '[0-9]{17,20}'
  fi
  cp "$work" "$TARGET/$name"
  rm -f "$work"
done
echo "Done. Nothing was started."
