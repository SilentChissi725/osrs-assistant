#!/bin/bash
# Puts the OSRS-Assistant template in the "Add Container" list of Unraid.
# If the settings file of the first installation exists, it fills in the values from there.
# It starts nothing, and it does not replace a template that exists.
set -euo pipefail
SOURCE="${OSRS_SOURCE:-https://raw.githubusercontent.com/SilentChissi725/osrs-assistant/main/deploy/unraid/my-OSRS-Assistant.xml}"
ENV_FILE="${OSRS_ENV:-/mnt/user/appdata/OSRS_Assistant/app/.env}"
TARGET="${OSRS_TEMPLATES:-/boot/config/plugins/dockerMan/templates-user}/my-OSRS-Assistant.xml"

[ -d "$(dirname "$(dirname "$TARGET")")" ] || { echo "This is not an Unraid server."; exit 1; }
[ ! -e "$TARGET" ] || { echo "The template exists already. Nothing was changed."; exit 0; }

work="$(mktemp)"
trap 'rm -f "$work"' EXIT
curl -fsSL "$SOURCE" -o "$work"
grep -q '<Name>OSRS-Assistant</Name>' "$work" || { echo "The download is not the template."; exit 1; }

setting() { if [ -f "$ENV_FILE" ]; then sed -n "s/^$1=//p" "$ENV_FILE" | tail -n 1 | tr -d "\r\"' "; fi; }

# fill FIELD VALUE PATTERN: accepts only a value with the expected form, and never shows it
fill() {
  if [[ "$2" =~ ^$3$ ]]; then
    sed -i "/Target=\"$1\"/s|/>\$|>$2</Config>|" "$work"
    echo "$1: filled in"
  else
    echo "$1: type it in Unraid"
  fi
}
fill DISCORD_TOKEN "$(setting DISCORD_TOKEN)" '[A-Za-z0-9._-]{50,100}'
fill DISCORD_GUILD_ID "$(setting DISCORD_GUILD_ID)" '[0-9]{17,20}'
fill OWNER_ID "$(setting OWNER_ID)" '[0-9]{17,20}'
fill NVIDIA_VISIBLE_DEVICES "$(setting GPU_UUID)" 'GPU-[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}'

mkdir -p "$(dirname "$TARGET")"
cp "$work" "$TARGET"
echo "Done. The template is in the list. Nothing was started."
