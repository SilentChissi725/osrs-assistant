#!/bin/bash
# Tests the GPU hand-over with false programs. Needs no GPU, no VM and no container.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
HOOK="$ROOT/deploy/unraid/gpu-handover.sh"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
failed=0; passed=0
check() { if eval "$2"; then passed=$((passed + 1)); echo "ok   - $1"; else failed=1; echo "FAIL - $1"; fi; }

mkdir "$T/bin"
cat >"$T/bin/docker" <<'D'
#!/bin/bash
echo "docker $*" >>"$F/calls"
case "$1" in
  inspect) if [[ "$*" == *State.Running* ]]; then cat "$F/running"; else echo '"NVIDIA_VISIBLE_DEVICES=GPU-0a-1b"'; fi ;;
  stop) [ -e "$F/will-not-stop" ] || echo false >"$F/running" ;;
  start) n=$(($(cat "$F/start-fails" 2>/dev/null || echo 0))); if [ $n -gt 0 ]; then echo $((n - 1)) >"$F/start-fails"; exit 1; fi; echo true >"$F/running" ;;
esac
D
cat >"$T/bin/nvidia-smi" <<'D'
#!/bin/bash
echo "nvidia-smi $*" >>"$F/calls"
[[ "$*" == *pci.bus_id* ]] && { echo "00000000:0A:00.0"; exit; }
n=$(($(cat "$F/smi-fails" 2>/dev/null || echo 0))); if [ $n -gt 0 ]; then echo $((n - 1)) >"$F/smi-fails"; exit 1; fi
exit 0
D
printf '#!/bin/bash\ncat "$F/users" 2>/dev/null\n' >"$T/bin/fuser"
printf '#!/bin/bash\necho "$*" >>"$F/notes"\n' >"$T/bin/notify"
cat >"$T/bin/virsh" <<'D'
#!/bin/bash
case "$1" in
  list) [[ "$*" == *--name* ]] && printf 'Windows 11\nLinux\n\n'; exit 0 ;;
  dumpxml) [ "$2" = "Windows 11" ] && echo "<address domain='0x0000' bus='0x0a' slot='0x00' function='0x0'/>" || echo "<x/>" ;;
  create) [ -e "$F/no-hook" ] || "$OSRS_HOOKS/qemu.d/osrs-gpu-handover" osrs-hook-test prepare begin - <"$2" ;;
esac
D
chmod +x "$T/bin/"*

export OSRS_PATH="$T/bin:$PATH" OSRS_NOTIFY="$T/bin/notify" OSRS_PAUSE=0 OSRS_GPU_ADDRESS=0000:01:00.0
setup() {
  export F="$T/$1"; mkdir -p "$F/sys/0000:01:00.0" "$F/proc/0000:01:00.0" "$F/drivers/nvidia"
  ln -s "$F/drivers/nvidia" "$F/sys/0000:01:00.0/driver"
  printf 'Model: \t test\nDevice Minor: \t 0\n' >"$F/proc/0000:01:00.0/information"
  echo "${2:-true}" >"$F/running"; touch "$F/calls" "$F/notes"
  export OSRS_STATE="$F/state" OSRS_LOG="$F/log" OSRS_SYS="$F/sys" OSRS_PROC="$F/proc"
}
XML="<hostdev mode='subsystem' type='pci' managed='yes'><source>
<address domain='0x0000' bus='0x01' slot='0x00' function='0x0'/></source></hostdev>"
# The address inside the VM looks almost the same. It must not count.
OTHER="<address type='pci' domain='0x0000' bus='0x01' slot='0x00' function='0x0'/>"
hook() { out="$(printf '%s' "$2" | "$HOOK" "Windows 11" "$1" "${3:-begin}" - 2>&1)"; code=$?; }
line() { grep -n -m1 -- "$1" "$F/calls" | cut -d: -f1; }
later() { for _ in $(seq 100); do eval "$1" && return 0; sleep 0.05; done; return 1; }

setup normal; hook prepare "$XML"
check "a VM with the card: stops the bot, then frees the card" '[ $code = 0 ] && [ "$(cat "$F/running")" = false ] && [ "$(line "docker stop")" -lt "$(line "-pm 0")" ]'
hook start "$XML"; hook started "$XML"; hook stopped "$XML" end
check "other steps do nothing" '[ "$(cat "$F/running")" = false ] && ! grep -q "docker start" "$F/calls"'
start=$(date +%s%N); hook release "$XML" end; ms=$((($(date +%s%N) - start) / 1000000))
check "after the VM: the card is ready and the bot runs again" 'later "[ \"\$(cat \"$F/running\")\" = true ]" && [ "$(line "-pm 1")" -lt "$(line "docker start")" ]'
check "libvirt does not wait for that (${ms} ms)" '[ $ms -lt 1000 ]'
later '[ ! -e "$F/state/vm-has-card" ] && [ ! -e "$F/state/bot-was-running" ]'
check "the state is clean after a full turn" '[ -z "$(ls "$F/state")" ]'

setup other; hook prepare "$OTHER"
check "a VM without the card: the bot continues" '[ $code = 0 ] && [ "$(cat "$F/running")" = true ] && ! grep -q "docker stop" "$F/calls"'
hook release "$OTHER" end; sleep 0.3
check "a VM without the card: nothing after it stops" '! grep -q "docker start" "$F/calls"'

setup off false; hook prepare "$XML"; hook release "$XML" end; later 'grep -q "stays off" "$F/log"'
check "the owner stopped the bot before: it stays off" '[ "$(cat "$F/running")" = false ] && ! grep -q "docker start" "$F/calls"'

setup stuck; touch "$F/will-not-stop"; hook prepare "$XML"
check "the bot does not stop: the VM does not start, with a reason" '[ $code != 0 ] && [[ $out == *"did not stop"* ]] && [ -s "$F/notes" ]'

setup busy; sleep 60 & P=$!; echo "$P" >"$F/users"; hook prepare "$XML"
check "a different program uses the card: the VM does not start" '[ $code != 0 ] && [[ $out == *"different program"*"$P"* ]]'
check "a different program uses the card: the bot comes back" 'later "[ \"\$(cat \"$F/running\")\" = true ]"'
kill $P

setup flaky; hook prepare "$XML"; echo 2 >"$F/smi-fails"; echo 2 >"$F/start-fails"; hook release "$XML" end
check "the card and the bot fail two times: it tries again" 'later "[ \"\$(cat \"$F/running\")\" = true ]"'

setup dead; hook prepare "$XML"; echo 99 >"$F/start-fails"; hook release "$XML" end
check "the bot does not come back: the owner gets a message" 'later "grep -q \"did not start after\" \"$F/notes\""'

INSTALL="$ROOT/deploy/unraid/install-gpu-handover.sh"
install_run() { out="$(PATH="$T/bin:$PATH" OSRS_SOURCE="file://$HOOK" OSRS_HOOKS="$F/hooks" env -u OSRS_GPU_ADDRESS bash "$INSTALL" "$@" 2>&1)"; code=$?; }
setup install; mkdir -p "$F/hooks"; printf '#!/bin/bash\n' >"$F/hooks/qemu"; chmod +x "$F/hooks/qemu"; install_run
check "installer: finds the card and the correct VM, and the test passes" '[ $code = 0 ] && [[ $out == *"0000:0a:00.0"* && $out == *"turns with the bot: Windows 11"* && $out != *"bot: Linux"* && $out == *"TEST PASSED"* ]]'
touch "$F/no-hook"; install_run
check "installer: says so if Unraid does not call the script" '[ $code != 0 ] && [[ $out == *"TEST FAILED"* ]]'
install_run --remove
check "installer: can remove it" '[ $code = 0 ] && [ ! -e "$F/hooks/qemu.d/osrs-gpu-handover" ]'

echo; echo "$passed passed"; [ "$failed" = 0 ]
