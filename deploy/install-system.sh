#!/bin/bash
# Idempotent install steps for the current checkout in /opt/matrixd/app (as root):
# Python dependencies, rgbmatrix, certificate and sudo rule, systemd units.
# Called by bootstrap.sh (first install) and update.sh (every update).
set -euo pipefail
APP=/opt/matrixd/app
VENV=/opt/matrixd/venv
DEPLOY=$APP/deploy
RGBMATRIX_REF=${RGBMATRIX_REF:-master}

echo "==> python dependencies"
DEPS=$("$VENV/bin/python" -c "import tomllib;print(' '.join(tomllib.load(open('$APP/pyproject.toml','rb'))['project']['dependencies']))")
# Pillow comes from Debian (python3-pil, matches rgbmatrix's headers); never install it with pip.
DEPS=$(echo "$DEPS" | tr ' ' '\n' | grep -vi '^pillow' | tr '\n' ' ')
"$VENV/bin/pip" install -q --disable-pip-version-check --upgrade-strategy only-if-needed $DEPS
"$VENV/bin/pip" uninstall -y -q pillow >/dev/null 2>&1 || true
# rgbmatrix.core is the compiled part: a cut power can leave it empty while the package imports
if ! "$VENV/bin/python" -c "import rgbmatrix.core" 2>/dev/null; then
  echo "==> building rpi-rgb-led-matrix ($RGBMATRIX_REF), this takes a while"
  # Under 1 GB of RAM (Pi Zero 2, Pi 3A) parallel compilers swap the Pi to a standstill
  if [ "$(awk '/MemTotal/ {print $2}' /proc/meminfo)" -lt 1000000 ]; then
    export CMAKE_BUILD_PARALLEL_LEVEL=1 MAKEFLAGS=-j1
  fi
  "$VENV/bin/pip" install -q --force-reinstall --no-deps "git+https://github.com/hzeller/rpi-rgb-led-matrix.git@$RGBMATRIX_REF"
fi
"$VENV/bin/python" -c "import PIL, rgbmatrix; assert PIL.__file__.startswith('/usr/lib/python3/'), PIL.__file__"

# matrixd cannot write these itself after dropping root, and compiling costs seconds at every start
"$VENV/bin/python" -m compileall -q "$APP/matrixd" || true

echo "==> certificate and sudo rule"
bash "$DEPLOY/setup-web.sh"
install -m 755 "$DEPLOY/spotify-keys.sh" /usr/local/sbin/matrix-spotify-keys
install -m 755 "$DEPLOY/ha-login.sh" /usr/local/sbin/matrix-ha

bash "$DEPLOY/sd-safe.sh"

echo "==> systemd units"
CHANGED=0
for unit in matrixd.service matrixd-update.service matrixd-update.path matrixd-update.timer; do
  if ! cmp -s "$DEPLOY/$unit" "/etc/systemd/system/$unit"; then
    install -m 644 "$DEPLOY/$unit" "/etc/systemd/system/$unit"
    CHANGED=1
  fi
done
[ "$CHANGED" = 1 ] && systemctl daemon-reload
if [ "${MATRIXD_NO_START:-}" != 1 ]; then  # during a migration the caller enables them once healthy
  systemctl enable -q matrixd.service matrixd-update.path matrixd-update.timer
  systemctl start matrixd-update.path matrixd-update.timer
fi
echo "install ok"
