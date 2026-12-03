#!/bin/bash
# Development deploy: push the committed HEAD to the panel and install it with the
# same update script the panel uses for GitHub updates (health check + rollback).
#   deploy/deploy.sh [host]        (default host: matrix.local, user root)
set -euo pipefail
HOST=${1:-matrix.local}
cd "$(git rev-parse --show-toplevel)"
# mDNS on Wi-Fi sometimes misses a lookup: retry the connection instead of failing.
export GIT_SSH_COMMAND="ssh -o ConnectTimeout=10 -o ConnectionAttempts=3 -o ServerAliveInterval=15"
SSH="$GIT_SSH_COMMAND"

if [ -n "$(git status --porcelain -- matrixd deploy pyproject.toml)" ]; then
  echo "warning: uncommitted changes are NOT deployed"
fi
SHA=$(git rev-parse --short HEAD)
echo "==> pushing $SHA to $HOST"
git push --quiet --force "root@$HOST:/opt/matrixd/app" HEAD:refs/heads/deploy
echo "==> installing"
$SSH "root@$HOST" 'cp /opt/matrixd/app/deploy/update.sh /run/matrixd-update.sh && bash /run/matrixd-update.sh ref deploy'
