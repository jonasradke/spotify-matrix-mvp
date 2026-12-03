#!/bin/bash
# One-time move from the old version (spotify-matrix.service in a git checkout) to
# matrixd. Started by the old checkout's main.py in its own systemd job, as root:
#   migrate-legacy.sh <old checkout>
# The old service keeps the panel running until matrixd is installed and healthy;
# if anything fails, the old service stays (or comes back) and main.py retries later.
set -uo pipefail
OLD=${1:?old checkout}
ROOT=/opt/matrixd
APP=$ROOT/app
DATA=/var/lib/matrixd
LOG=/var/log/matrixd-migrate.log
exec >>"$LOG" 2>&1
# The old checkout belongs to the user the old code ran as (e.g. dietpi): allow git
# to read it as root despite the different owner.
git() { command git -c safe.directory='*' "$@"; }
echo "=== $(date -Is) moving $OLD to matrixd"

fail() {
  echo "FAILED: $*"
  if systemctl is-active --quiet matrixd || ! systemctl is-active --quiet spotify-matrix; then
    systemctl disable --now matrixd matrixd-update.path matrixd-update.timer 2>/dev/null || true
    systemctl enable --now spotify-matrix.service || true
  fi
  exit 1
}

python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' || fail "Python 3.11+ needed (OS too old)"

echo "--> code"
# Clone from GitHub, not from the old folder: git refuses to serve a repository owned
# by another user even with safe.directory. The commit came from there, so it exists.
URL=$(git -C "$OLD" remote get-url origin) || fail "remote"
COMMIT=$(git -C "$OLD" rev-parse HEAD) || fail "commit"
if [ ! -d "$APP/.git" ]; then
  mkdir -p "$ROOT"
  rm -rf "$APP"
  git clone --quiet "$URL" "$APP" || fail "clone $URL"
fi
git -C "$APP" remote set-url origin "$URL"
git -C "$APP" cat-file -e "$COMMIT^{commit}" 2>/dev/null || git -C "$APP" fetch --quiet origin || fail "fetch"
git -C "$APP" checkout --quiet --force --detach "$COMMIT" || fail "checkout $COMMIT"
BRANCH=$(git -C "$OLD" rev-parse --abbrev-ref --symbolic-full-name '@{u}' 2>/dev/null | sed 's#^[^/]*/##')
BRANCH=${BRANCH:-main}

echo "--> data (settings, Spotify login and keys, certificate)"
id matrix &>/dev/null || useradd --system --no-create-home --shell /usr/sbin/nologin matrix
install -d -m 750 -o matrix -g matrix "$DATA"
( cd "$APP" && python3 -m matrixd.legacy "$OLD" "$DATA" ) || fail "import"
( cd "$APP" && python3 -c "
import sys; from pathlib import Path; from matrixd.config import SettingsStore
SettingsStore(Path(sys.argv[1]) / 'settings.json').update({'system': {'branch': sys.argv[2]}})" "$DATA" "$BRANCH" ) || fail "branch"
chown -R matrix:matrix "$DATA"

echo "--> install (packages, environment, rgbmatrix build: this can take 30 minutes on a Pi Zero)"
export MATRIXD_NO_START=1
bash "$APP/deploy/bootstrap.sh" || fail "bootstrap"

echo "--> switching from the old service to matrixd"
systemctl disable --now spotify-matrix.service
systemctl start matrixd
for _ in $(seq 1 120); do
  if curl -fsS -m 2 http://127.0.0.1:8080/health >/dev/null 2>&1; then
    systemctl enable -q matrixd.service matrixd-update.path matrixd-update.timer
    systemctl start matrixd-update.path matrixd-update.timer
    touch "$DATA/.migrated"
    rm -f "$OLD/.migrate-attempts"
    echo "=== done: matrixd is running"
    if [ -f /run/matrixd-reboot-needed ]; then
      echo "rebooting for the new boot settings"
      systemctl reboot
    fi
    exit 0
  fi
  sleep 1
done
journalctl -u matrixd -n 40 --no-pager
fail "matrixd did not start"
