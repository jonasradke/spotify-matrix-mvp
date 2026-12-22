#!/bin/bash
# Pi Zero 2 W and Pi 3: the SD card driver in current kernels loses the card during DMA
# writes ("unexpected command 25 error", "card removed", raspberrypi/linux#7025), and with
# it the whole system. Without DMA the card is a little slower and stays. Newer Pis use
# another SD controller and are left alone. Works from the next reboot on; idempotent.
set -euo pipefail
CONFIG=${1:-/boot/firmware/config.txt}
MODEL=${2:-$(tr -d '\0' < /proc/device-tree/model 2>/dev/null || true)}
case "$MODEL" in
  *"Pi Zero 2"*|*"Pi 3 "*|*"Compute Module 3"*) ;;
  *) exit 0 ;;
esac
[ -f "$CONFIG" ] || exit 0
grep -q '^dtparam=sd_pio_limit=' "$CONFIG" && exit 0
echo "==> SD card without DMA (kernel bug, from the next reboot)"
cp "$CONFIG" "$CONFIG.new"
printf '\n[all]\n# Kernel bug raspberrypi/linux#7025: DMA writes can lose the SD card on this Pi\ndtparam=sd_pio_limit=65535\n' >> "$CONFIG.new"
sync "$CONFIG.new"
mv "$CONFIG.new" "$CONFIG"
