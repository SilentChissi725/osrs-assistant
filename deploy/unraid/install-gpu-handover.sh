#!/bin/bash
# Installs gpu-handover.sh as a libvirt hook on Unraid, and proves that libvirt calls it.
#   install-gpu-handover.sh            install or update
#   install-gpu-handover.sh --remove   remove
set -euo pipefail
SOURCE="${OSRS_SOURCE:-https://raw.githubusercontent.com/SilentChissi725/osrs-assistant/main/deploy/unraid/gpu-handover.sh}"
HOOKS="${OSRS_HOOKS:-/etc/libvirt/hooks}"
LOG="${OSRS_LOG:-/var/log/osrs-gpu-handover.log}"
CONTAINER="OSRS-Assistant"
TARGET="$HOOKS/qemu.d/osrs-gpu-handover"
TEST_VM="osrs-hook-test"

if [ "${1:-}" = --remove ]; then
  rm -f "$TARGET"
  echo "Removed. The bot does not stop by itself any more when a VM starts."
  exit 0
fi

virsh list >/dev/null 2>&1 || { echo "The VM service does not run. Turn it on in Settings > VM Manager."; exit 1; }
[ -x "$HOOKS/qemu" ] || { echo "The standard VM hook of Unraid was not found: $HOOKS/qemu"; exit 1; }

gpu="$(docker inspect "$CONTAINER" | grep -oE 'NVIDIA_VISIBLE_DEVICES=GPU-[0-9a-f-]+' | head -n 1 | cut -d= -f2)" ||
  { echo "The container $CONTAINER has no GPU ID."; exit 1; }
# nvidia-smi writes 00000000:01:00.0. Linux and libvirt write 0000:01:00.0.
address="$(nvidia-smi -i "$gpu" --query-gpu=pci.bus_id --format=csv,noheader | tr 'A-F' 'a-f' | sed 's/^0000//')"
[[ "$address" =~ ^[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]$ ]] || { echo "Could not read the address of the card."; exit 1; }
echo "Card of the bot: $address"

work="$(mktemp)"
trap 'rm -f "$work"; virsh destroy "$TEST_VM" >/dev/null 2>&1 || true' EXIT
curl -fsSL "$SOURCE" -o "$work"
sed -i "s/@GPU_ADDRESS@/$address/" "$work"
bash -n "$work" && grep -q "OSRS_GPU_ADDRESS:-$address" "$work" || { echo "The download is not correct."; exit 1; }
mkdir -p "$HOOKS/qemu.d"
install -m 755 "$work" "$TARGET"
echo "Installed: $TARGET"

found=0
while IFS= read -r vm; do
  [ -n "$vm" ] || continue
  if virsh dumpxml "$vm" </dev/null | "$TARGET" --uses-card; then
    echo "This VM takes turns with the bot: $vm"
    found=1
  fi
done < <(virsh list --all --name)
[ "$found" = 1 ] || echo "No VM uses this card at this time."

# A very small paused VM without devices. It only shows that libvirt calls the script.
cat >"$work" <<XML
<domain type='kvm'><name>$TEST_VM</name><memory unit='MiB'>64</memory><os><type arch='x86_64' machine='q35'>hvm</type></os></domain>
XML
before="$(grep -c "\[$TEST_VM\]" "$LOG" 2>/dev/null || true)"
if ! message="$(virsh create "$work" --paused 2>&1)"; then
  echo "TEST FAILED: the small test VM did not start: $message"
  echo "Do not start a VM with this card while the bot runs."
  exit 1
fi
virsh destroy "$TEST_VM" >/dev/null 2>&1 || true
after="$(grep -c "\[$TEST_VM\]" "$LOG" 2>/dev/null || true)"
if [ "${after:-0}" -gt "${before:-0}" ]; then
  echo "TEST PASSED: Unraid calls the script before a VM starts."
else
  echo "TEST FAILED: Unraid did not call the script. Stop and start the VM service, then run this again."
  echo "Do not start a VM with this card while the bot runs."
  exit 1
fi
