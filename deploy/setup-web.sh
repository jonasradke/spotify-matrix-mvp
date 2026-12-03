#!/bin/bash
# Idempotent: TLS certificate for the web UI and the sudo rule for reboot/poweroff.
# Run as root on the Pi (bootstrap.sh and deploy.sh call it).
set -euo pipefail
DATA=/var/lib/matrixd
TLS=$DATA/tls

command -v openssl >/dev/null || DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends openssl
command -v sudo >/dev/null || DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends sudo

# Self-signed certificate (10 years). The browser warns once; after that the
# connection, login and session cookie are encrypted on the network.
install -d -m 750 -o root -g matrix "$TLS"
if [ ! -s "$TLS/cert.pem" ] || [ ! -s "$TLS/key.pem" ]; then
  echo "creating TLS certificate for $(hostname).local"
  openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -days 3650     -subj "/CN=$(hostname).local"     -addext "subjectAltName=DNS:$(hostname).local,DNS:$(hostname)"     -keyout "$TLS/key.pem" -out "$TLS/cert.pem" 2>/dev/null
fi
# matrixd reads them after dropping root, as the matrix user
chown root:matrix "$TLS/cert.pem" "$TLS/key.pem"
chmod 640 "$TLS/key.pem"; chmod 644 "$TLS/cert.pem"

# The web UI may reboot / power off the Pi, and nothing else.
RULE=/etc/sudoers.d/matrixd
printf 'matrix ALL=(root) NOPASSWD: /usr/sbin/reboot, /usr/sbin/poweroff
' > "$RULE.tmp"
chmod 440 "$RULE.tmp"
visudo -cqf "$RULE.tmp" && mv "$RULE.tmp" "$RULE"

# Files matrixd writes belong to the matrix user (older versions wrote some as root).
for f in auth.json secrets.json settings.json spotify_token.json; do
  [ -f "$DATA/$f" ] && chown matrix:matrix "$DATA/$f" && chmod 600 "$DATA/$f"
done
echo "web setup ok"
