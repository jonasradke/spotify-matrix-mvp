#!/bin/bash
# Enter this Matrix's own Spotify app keys on the Pi itself (nothing goes through a browser
# or a chat). The secret is not shown while typing. Run as root:
#   ssh -t root@<name>.local matrix-spotify-keys
set -euo pipefail
cd /opt/matrixd/app
read -r -p "Spotify Client ID: " ID
read -r -s -p "Spotify Client secret (leer lassen = ohne Secret, PKCE): " SECRET; echo
ID="$ID" SECRET="$SECRET" /opt/matrixd/venv/bin/python - <<'EOF'
import os, sys
from pathlib import Path
from matrixd.credentials import SecretStore
patch = {"spotify_client_id": os.environ["ID"].strip(), "spotify_client_secret": os.environ["SECRET"].strip()}
try:
    SecretStore(Path("/var/lib/matrixd/secrets.json")).update(patch)
except ValueError as e:
    sys.exit(f"Nicht gespeichert: {e}")
EOF
chown matrix:matrix /var/lib/matrixd/secrets.json && chmod 600 /var/lib/matrixd/secrets.json
systemctl restart matrixd
echo "Gespeichert. Jetzt im Browser unter Einrichtung „Mit Spotify anmelden“."
