#!/bin/bash
# One-time (idempotent) setup of a fresh DietPi/Raspberry Pi OS for matrixd. Run as root on the Pi.
set -euo pipefail

ROOT=/opt/matrixd   # app/ = git checkout, venv/ = Python environment
DATA=/var/lib/matrixd
RGBMATRIX_REF=${RGBMATRIX_REF:-master}

echo "[1/6] packages"
[ -d "$ROOT/app/.git" ] || { echo "run deploy/install.sh (it clones the code to $ROOT/app)"; exit 1; }
apt-get update -q
DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends \
  git build-essential cmake python3-dev python3-venv python3-pil curl ca-certificates

echo "[2/6] service user and folders"
id matrix &>/dev/null || useradd --system --no-create-home --shell /usr/sbin/nologin matrix
install -d -m 755 "$ROOT"
install -d -m 750 -o matrix -g matrix "$DATA"

echo "[3/6] python venv"
# rgbmatrix compiles against Debian's Pillow headers (python3-pil) and reads Pillow's
# internal image struct, so the venv must use that same Pillow: system site packages,
# and never a pip-installed Pillow on top.
if [ -x "$ROOT/venv/bin/python" ] && ! grep -q "include-system-site-packages = true" "$ROOT/venv/pyvenv.cfg"; then
  rm -rf "$ROOT/venv"
fi
[ -x "$ROOT/venv/bin/python" ] || python3 -m venv --system-site-packages "$ROOT/venv"
"$ROOT/venv/bin/pip" install -q --disable-pip-version-check --upgrade pip wheel

echo "[4/6] boot settings for the matrix"
BOOT=/boot/firmware; [ -f $BOOT/cmdline.txt ] || BOOT=/boot
REBOOT=0
CORES=$(nproc)
if [ "$CORES" -ge 4 ] && ! grep -q "isolcpus=3" $BOOT/cmdline.txt; then
  cp $BOOT/cmdline.txt $BOOT/cmdline.txt.bak-matrixd
  sed -i '1 s/$/ isolcpus=3/' $BOOT/cmdline.txt   # keep core 3 free for the matrix refresh thread
  REBOOT=1
fi
if ! grep -q "^dtparam=audio=off" $BOOT/config.txt; then
  echo "dtparam=audio=off" >> $BOOT/config.txt   # onboard audio clashes with the matrix PWM
  REBOOT=1
fi
echo "blacklist snd_bcm2835" > /etc/modprobe.d/matrixd-no-audio.conf

echo "[5/6] install (dependencies, rgbmatrix, certificate, services)"
bash "$ROOT/app/deploy/install-system.sh"

echo "[6/6] start"
systemctl restart matrixd
echo
echo "Fertig. Ã–ffne https://$(hostname).local und folge der Einrichtung."
[ "$REBOOT" = 1 ] && echo "Danach einmal neu starten (Boot-Einstellungen geÃ¤ndert): reboot" || true
