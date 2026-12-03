#!/bin/bash
# One-time (idempotent) setup of a fresh DietPi/Raspberry Pi OS for matrixd. Run as root on the Pi.
set -euo pipefail

APP=/opt/matrixd
DATA=/var/lib/matrixd
RGBMATRIX_REF=${RGBMATRIX_REF:-master}

echo "[1/6] packages"
apt-get update -q
DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends \
  git build-essential cmake python3-dev python3-venv python3-pil curl ca-certificates

echo "[2/6] service user and folders"
id matrix &>/dev/null || useradd --system --no-create-home --shell /usr/sbin/nologin matrix
install -d -m 755 "$APP" "$APP/releases"
install -d -m 750 -o matrix -g matrix "$DATA"

echo "[3/6] python venv"
# rgbmatrix compiles against Debian's Pillow headers (python3-pil) and reads Pillow's
# internal image struct, so the venv must use that same Pillow: system site packages,
# and never a pip-installed Pillow on top.
if [ -x "$APP/venv/bin/python" ] && ! grep -q "include-system-site-packages = true" "$APP/venv/pyvenv.cfg"; then
  rm -rf "$APP/venv"
fi
[ -x "$APP/venv/bin/python" ] || python3 -m venv --system-site-packages "$APP/venv"
"$APP/venv/bin/pip" uninstall -y -q pillow 2>/dev/null || true
"$APP/venv/bin/pip" install -q --upgrade pip wheel

echo "[4/6] rpi-rgb-led-matrix ($RGBMATRIX_REF)"
if ! "$APP/venv/bin/python" -c "import rgbmatrix" 2>/dev/null; then
  "$APP/venv/bin/pip" install "git+https://github.com/hzeller/rpi-rgb-led-matrix.git@$RGBMATRIX_REF"
fi
"$APP/venv/bin/python" -c "import rgbmatrix; print('rgbmatrix ok')"

echo "[5/6] boot settings for the matrix"
BOOT=/boot/firmware; [ -f $BOOT/cmdline.txt ] || BOOT=/boot
REBOOT=0
if ! grep -q "isolcpus=3" $BOOT/cmdline.txt; then
  cp $BOOT/cmdline.txt $BOOT/cmdline.txt.bak-matrixd
  sed -i '1 s/$/ isolcpus=3/' $BOOT/cmdline.txt   # keep core 3 free for the matrix refresh thread
  REBOOT=1
fi
if ! grep -q "^dtparam=audio=off" $BOOT/config.txt; then
  echo "dtparam=audio=off" >> $BOOT/config.txt   # onboard audio clashes with the matrix PWM
  REBOOT=1
fi
echo "blacklist snd_bcm2835" > /etc/modprobe.d/matrixd-no-audio.conf

echo "[6/6] env file"
if [ ! -f "$DATA/.env" ]; then
  cat > "$DATA/.env" <<'EOF'
# Spotify app credentials (https://developer.spotify.com/dashboard)
SPOTIFY_CLIENT_ID=
SPOTIFY_CLIENT_SECRET=
SPOTIFY_REDIRECT_URI=https://matrix.local/callback
EOF
  chown root:matrix "$DATA/.env"; chmod 640 "$DATA/.env"
fi

echo "[web] certificate and sudo rule"
bash "$(dirname "$0")/setup-web.sh"

echo "bootstrap done"
echo "set the web password: cd $APP/current && $APP/venv/bin/python -m matrixd passwd --data-dir $DATA"
[ "$REBOOT" = 1 ] && echo "REBOOT REQUIRED for boot settings" || true
