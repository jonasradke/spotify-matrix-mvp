#!/bin/bash
# Install matrixd on a fresh Raspberry Pi (DietPi or Raspberry Pi OS), as root:
#   curl -fsSL https://raw.githubusercontent.com/jonasradke/spotify-matrix-mvp/main/deploy/install.sh | sudo bash
# Afterwards open https://<hostname>.local and follow the setup.
set -euo pipefail
REPO=${MATRIXD_REPO:-https://github.com/jonasradke/spotify-matrix-mvp.git}
BRANCH=${MATRIXD_BRANCH:-main}
APP=/opt/matrixd/app

[ "$(id -u)" = 0 ] || { echo "Bitte als root ausführen (sudo)."; exit 1; }
command -v git >/dev/null || { apt-get update -q && DEBIAN_FRONTEND=noninteractive apt-get install -y -q git; }
if [ ! -d "$APP/.git" ]; then
  mkdir -p /opt/matrixd
  git clone --quiet --branch "$BRANCH" "$REPO" "$APP"
fi
git -C "$APP" checkout --quiet --detach
exec bash "$APP/deploy/bootstrap.sh"
