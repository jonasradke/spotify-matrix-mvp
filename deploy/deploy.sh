#!/bin/bash
# Deploy the committed HEAD to the panel with automatic rollback.
#   deploy/deploy.sh [host]        (default host: matrix.local, user root)
# Each release lives in /opt/matrixd/releases/<sha>; /opt/matrixd/current points to the
# active one. If /health does not answer after the restart, the previous release is restored.
set -euo pipefail
HOST=${1:-matrix.local}
# mDNS on Wi-Fi sometimes misses a lookup: retry the connection instead of failing.
SSH="ssh -o ConnectTimeout=10 -o ConnectionAttempts=3 -o ServerAliveInterval=15"
cd "$(git rev-parse --show-toplevel)"

SHA=$(git rev-parse --short HEAD)
if [ -n "$(git status --porcelain -- matrixd deploy pyproject.toml)" ]; then
  echo "warning: uncommitted changes are NOT deployed (deploying $SHA)"
fi

echo "==> uploading $SHA to $HOST"
git archive --format=tar HEAD matrixd deploy pyproject.toml |
  $SSH "root@$HOST" "rm -rf /opt/matrixd/releases/$SHA && mkdir -p /opt/matrixd/releases/$SHA && tar -x -C /opt/matrixd/releases/$SHA"

$SSH "root@$HOST" SHA="$SHA" bash -s <<'REMOTE'
set -euo pipefail
cd /opt/matrixd
REL=releases/$SHA
PREV=$(readlink current 2>/dev/null || true)

echo "==> python dependencies"
DEPS=$(venv/bin/python -c "import tomllib;print(' '.join(tomllib.load(open('$REL/pyproject.toml','rb'))['project']['dependencies']))")
# Pillow comes from Debian (python3-pil, matches rgbmatrix's headers); never upgrade it here.
DEPS=$(echo "$DEPS" | tr ' ' '\n' | grep -vi '^pillow' | tr '\n' ' ')
venv/bin/pip install -q --upgrade-strategy only-if-needed $DEPS
venv/bin/python -c "import PIL, rgbmatrix; assert PIL.__file__.startswith('/usr/lib/python3/'), PIL.__file__"

echo "==> web setup (certificate, sudo rule)"
bash "$REL/deploy/setup-web.sh"

echo "==> switching current -> $REL (previous: ${PREV:-none})"
ln -sfn "$REL" current.new && mv -T current.new current
if ! cmp -s "$REL/deploy/matrixd.service" /etc/systemd/system/matrixd.service; then
  install -m 644 "$REL/deploy/matrixd.service" /etc/systemd/system/matrixd.service
  systemctl daemon-reload
fi
systemctl enable -q matrixd
systemctl restart matrixd

echo "==> health check"
for i in $(seq 1 20); do
  if curl -fsS -m 2 http://127.0.0.1:8080/health >/dev/null 2>&1; then
    echo "OK: $SHA is running"
    curl -fsSk -m 3 https://127.0.0.1/health >/dev/null 2>&1 || echo "warning: HTTPS on port 443 does not answer"
    ls -1t releases | tail -n +6 | while read -r old; do [ "releases/$old" != "$PREV" ] && rm -rf "releases/$old"; done
    exit 0
  fi
  sleep 1
done

echo "FAILED: matrixd did not become healthy"
journalctl -u matrixd -n 30 --no-pager || true
if [ -n "$PREV" ] && [ -d "$PREV" ]; then
  echo "==> rolling back to $PREV"
  ln -sfn "$PREV" current.new && mv -T current.new current
  systemctl restart matrixd
fi
exit 1
REMOTE
