#!/bin/bash
# Connect this Matrix to Home Assistant (MQTT), typed on the Pi itself. The password is
# not shown while typing. Run as root:
#   ssh -t root@<name>.local matrix-ha [mqtt-server]
set -euo pipefail
cd /opt/matrixd/app
HOST=${1:-}
[ -n "$HOST" ] || read -r -p "MQTT-Server (z. B. homeassistant.local): " HOST
read -r -p "MQTT-Benutzer: " USER_
read -r -s -p "MQTT-Passwort: " PASS; echo
HOST="$HOST" USER_="$USER_" PASS="$PASS" /opt/matrixd/venv/bin/python - <<'EOF'
import os, sys
from pathlib import Path
from matrixd.credentials import SecretStore
patch = {"mqtt_enabled": True, "mqtt_host": os.environ["HOST"].strip(), "mqtt_port": 1883,
         "mqtt_user": os.environ["USER_"].strip()}
if os.environ["PASS"]:
    patch["mqtt_password"] = os.environ["PASS"]
try:
    SecretStore(Path("/var/lib/matrixd/secrets.json")).update(patch)
except ValueError as e:
    sys.exit(f"Nicht gespeichert: {e}")
EOF
chown matrix:matrix /var/lib/matrixd/secrets.json && chmod 600 /var/lib/matrixd/secrets.json
systemctl restart matrixd
echo -n "Verbinde"
for _ in $(seq 15); do
  sleep 1; echo -n "."
  if journalctl -u matrixd --since "-20s" --no-pager 2>/dev/null | grep -qi "mqtt.*connected\|mqtt.*verbunden"; then echo " verbunden."; exit 0; fi
done
echo; echo "Status steht in der Weboberfläche unter Einrichtung → Home Assistant."
