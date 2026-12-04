#!/bin/bash
# Install the newest commit from GitHub (or a given ref) with health check and rollback.
#   update.sh            started by matrixd-update.service: an update request from the
#                        web UI, or the hourly timer (installs only at the nightly hour
#                        if auto updates are on)
#   update.sh ref <ref>  install a local ref (development deploys)
# Runs as root from a copy in /run, because it replaces the checkout it came from.
set -uo pipefail
export PYTHONUTF8=1 LC_ALL=C.UTF-8   # status messages contain umlauts
APP=/opt/matrixd/app
DATA=/var/lib/matrixd
REQ=$DATA/update-request
STATUS=$DATA/update-status.json
RUNNING=$DATA/update-running
HEALTH=http://127.0.0.1:8080/health

exec 9>/run/matrixd-update.lock
flock -n 9 || { echo "update already running"; exit 0; }

setting() {  # setting <section> <key> <default>
  python3 - "$DATA/settings.json" "$1" "$2" "$3" <<'PY'
import json, sys
try:
    v = json.load(open(sys.argv[1]))[sys.argv[2]][sys.argv[3]]
except Exception:
    v = sys.argv[4]
print(str(v).lower() if isinstance(v, bool) else v)
PY
}

report() {  # report <state> <message> [from] [to]
  python3 - "$STATUS" "$@" <<'PY'
import json, os, sys, time
path, state, msg = sys.argv[1:4]
frm = sys.argv[4] if len(sys.argv) > 4 else ""
to = sys.argv[5] if len(sys.argv) > 5 else ""
tmp = path + ".tmp"
with open(tmp, "w") as f:
    json.dump({"state": state, "message": msg, "from": frm, "to": to, "at": time.time()}, f)
os.chmod(tmp, 0o644)
os.replace(tmp, path)
PY
  echo "[$1] $2"
}

healthy() {
  for _ in $(seq 1 90); do
    curl -fsS -m 2 "$HEALTH" >/dev/null 2>&1 && return 0
    sleep 1
  done
  return 1
}

MODE=${1:-auto}
BRANCH=$(setting system branch main)
if [ "$MODE" = ref ]; then
  TARGET=${2:?ref missing}
elif [ -f "$REQ" ]; then
  MODE=request
  BRANCH=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1])).get('branch','$BRANCH'))" "$REQ" 2>/dev/null || echo "$BRANCH")
  rm -f "$REQ"
else
  [ "$(setting system auto_update true)" = true ] || exit 0
  [ "$(date +%-H)" = "$(setting system update_hour 4)" ] || exit 0
fi
case "$BRANCH" in *..*|-*|*[!A-Za-z0-9._/-]*) report failed "Ungültiger Branch: $BRANCH"; exit 1;; esac

PREV=$(git -C "$APP" rev-parse HEAD)
if [ "$MODE" != ref ]; then
  if ! git -C "$APP" fetch --quiet origin "+refs/heads/$BRANCH:refs/remotes/origin/$BRANCH"; then
    report failed "GitHub nicht erreichbar" "$PREV"
    exit 1
  fi
  TARGET=origin/$BRANCH
fi
NEW=$(git -C "$APP" rev-parse "$TARGET^{commit}") || { report failed "Unbekannte Version: $TARGET" "$PREV"; exit 1; }
if [ "$MODE" != ref ] && { [ "$NEW" = "$PREV" ] || git -C "$APP" merge-base --is-ancestor "$NEW" "$PREV"; }; then
  report uptodate "Bereits aktuell" "$PREV" "$NEW"   # never go back to an older version
  exit 0
fi

install() {  # install <commit>
  git -C "$APP" checkout --quiet --force --detach "$1" && git -C "$APP" clean -fdq &&
    bash "$APP/deploy/install-system.sh"
}

touch "$RUNNING"; chmod 644 "$RUNNING"
trap 'rm -f "$RUNNING"' EXIT
# A panel that ran before the update must still run after it (the web UI alone is not enough).
panel_ok() { curl -fsS -m 3 "$HEALTH" 2>/dev/null | grep -q '"display":"ok"'; }
PANEL_WAS_OK=0; panel_ok && PANEL_WAS_OK=1
report installing "Update wird installiert" "$PREV" "$NEW"
if install "$NEW" && systemctl restart matrixd && healthy && { [ $PANEL_WAS_OK = 0 ] || panel_ok; }; then
  report ok "Aktualisiert" "$PREV" "$NEW"
  exit 0
fi

journalctl -u matrixd -n 30 --no-pager || true
report rollback "Neue Version startet nicht, stelle vorherige wieder her" "$PREV" "$NEW"
if install "$PREV" && systemctl restart matrixd && healthy; then
  report failed "Update fehlgeschlagen, vorherige Version läuft wieder" "$PREV" "$NEW"
else
  report failed "Update und Wiederherstellung fehlgeschlagen" "$PREV" "$NEW"
fi
exit 1
