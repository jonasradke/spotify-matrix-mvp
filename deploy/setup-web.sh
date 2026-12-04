#!/bin/bash
# Idempotent: TLS certificate for the web UI and the sudo rule for reboot/poweroff.
# Run as root on the Pi (bootstrap.sh and deploy.sh call it).
set -euo pipefail
DATA=/var/lib/matrixd
TLS=$DATA/tls

command -v openssl >/dev/null || DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends openssl
command -v sudo >/dev/null || DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends sudo

# Certificate authority of this Matrix and the server certificate it signs (tls.sh).
install -d -m 750 -o root -g matrix "$TLS"
bash "$(dirname "$0")/tls.sh" "$TLS"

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
