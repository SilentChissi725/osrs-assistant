#!/bin/bash
# libvirt hook for Unraid. The bot and a virtual machine (VM) share one NVIDIA card.
#
#   Before a VM with this card starts: stop the bot and free the card. If that fails, the VM does not start.
#   After the VM stopped:              prepare the card and start the bot again, if it was running before.
#
# libvirt calls it with: VM name, operation, sub-operation. The settings of the VM come on standard input.
# install-gpu-handover.sh puts it in /etc/libvirt/hooks/qemu.d and fills in GPU_ADDRESS.
# Never call virsh from here: libvirt waits for this script, so both would wait forever.
set -uo pipefail
export PATH="${OSRS_PATH:-/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin}"

GPU_ADDRESS="${OSRS_GPU_ADDRESS:-@GPU_ADDRESS@}" # for example 0000:01:00.0
CONTAINER="OSRS-Assistant"
STATE="${OSRS_STATE:-/var/run/osrs-gpu-handover}"
LOG="${OSRS_LOG:-/var/log/osrs-gpu-handover.log}"
SYS="${OSRS_SYS:-/sys/bus/pci/devices}"
PROC="${OSRS_PROC:-/proc/driver/nvidia/gpus}"
NOTIFY="${OSRS_NOTIFY:-/usr/local/emhttp/webGui/scripts/notify}"
PAUSE="${OSRS_PAUSE:-1}"

VM="${1:-}"
STEP="${2:-}/${3:-}"

log() { echo "$(date '+%F %T') [$VM] $*" >>"$LOG"; }

notify() {
  [ -x "$NOTIFY" ] || return 0
  "$NOTIFY" -e "OSRS Assistant" -s "$1" -d "$2" -i "$3" >/dev/null 2>&1 || true
}

running() { [ "$(docker inspect -f '{{.State.Running}}' "$CONTAINER" 2>/dev/null)" = true ]; }

driver() { basename "$(readlink "$SYS/$GPU_ADDRESS/driver" 2>/dev/null)" 2>/dev/null; }

# Is this card in the settings of the VM? The address of the host device starts with "domain".
uses_card() {
  local domain bus slot
  IFS=':.' read -r domain bus slot _ <<<"$GPU_ADDRESS"
  [[ "$(cat)" == *"<address domain='0x$domain' bus='0x$bus' slot='0x$slot'"* ]]
}

# Programs that have the card open. The persistence service of NVIDIA lets go of it by itself.
users_of_card() {
  local minor
  minor="$(sed -n 's/^Device Minor:[[:space:]]*//p' "$PROC/$GPU_ADDRESS/information" 2>/dev/null)"
  [ -n "$minor" ] || return 0
  local pid
  for pid in $(fuser "/dev/nvidia$minor" 2>/dev/null); do
    [ "$(cat "/proc/$pid/comm" 2>/dev/null)" = nvidia-persiste ] || echo "$pid"
  done
}

stop_vm_start() { # reason
  log "The VM does not start: $1"
  echo "OSRS Assistant: $1" >&2
  notify "VM not started" "$1" warning
  if [ -e "$STATE/bot-was-running" ]; then give_back_later; fi
  exit 1
}

take_card() {
  mkdir -p "$STATE"
  rm -f "$STATE/bot-was-running"
  if running; then
    touch "$STATE/bot-was-running"
    log "Stop the bot"
    docker stop -t 20 "$CONTAINER" >/dev/null 2>&1
    if running; then stop_vm_start "The bot did not stop, so the graphics card is not free."; fi
  fi
  touch "$STATE/vm-has-card"
  if [ "$(driver)" = nvidia ]; then
    timeout 30 nvidia-smi -i "$GPU_ADDRESS" -pm 0 >>"$LOG" 2>&1
    local try
    for try in 1 2 3 4 5 6 7 8 9 10; do
      [ -z "$(users_of_card)" ] && break
      sleep "$PAUSE"
    done
    if [ -n "$(users_of_card)" ]; then
      rm -f "$STATE/vm-has-card"
      stop_vm_start "A different program uses the graphics card (process $(users_of_card | paste -sd ' '))."
    fi
  fi
  log "The card is free for the VM"
}

give_back() {
  local try
  for try in $(seq 30); do
    [ "$(driver)" = nvidia ] && break
    sleep "$PAUSE"
  done
  # The start of the card can fail one time, so try again.
  for try in 1 2 3 4 5; do
    timeout 30 nvidia-smi -i "$GPU_ADDRESS" -pm 1 >>"$LOG" 2>&1 && break
    sleep "$PAUSE"
  done
  rm -f "$STATE/vm-has-card"
  if [ ! -e "$STATE/bot-was-running" ]; then
    log "The bot was not running before, so it stays off"
    return
  fi
  for try in 1 2 3 4 5; do
    docker start "$CONTAINER" >>"$LOG" 2>&1
    if running; then
      rm -f "$STATE/bot-was-running"
      log "The bot runs again"
      return
    fi
    sleep "$((PAUSE * 3))"
  done
  log "The bot did not start"
  notify "The bot did not start after the VM" "Start OSRS-Assistant on the Docker page. Log: $LOG" alert
}

# In the background and without open output, so that libvirt does not wait for it.
give_back_later() {
  give_back </dev/null >/dev/null 2>&1 &
  disown
}

if [ "$VM" = --uses-card ]; then # for the installer
  uses_card
  exit
fi

case "$STEP" in
  prepare/begin)
    if uses_card; then take_card; else log "This VM does not use the card"; fi
    ;;
  release/end)
    # Only if this script gave the card to a VM.
    if [ -e "$STATE/vm-has-card" ]; then
      log "The VM stopped"
      give_back_later
    fi
    ;;
esac
exit 0
