"""Entry point kept for installs of the old version (spotify-matrix.service).

The old update button runs `git pull` and restarts `python main.py` in its checkout.
After that pull this file is what runs. It
  1. starts the one-time move to the new version in its own systemd job
     (deploy/migrate-legacy.sh), which keeps Spotify login, keys and settings, and
  2. meanwhile keeps the panel running with the old code, taken from git history,
     until the new version has started successfully.
If the move fails, the old code keeps running and it is retried later.
Standard library only, and old-Python compatible: it runs in the old environment.
"""
import json
import os
import subprocess
import sys
import time

OLD = os.path.dirname(os.path.abspath(__file__))
LEGACY_COMMIT = "d7e80bc96a59291e59c5835af86f95513835d14e"  # last commit of the old version
LEGACY_FILES = ["main.py", "web_ui.py", "icon.svg", "manifest.webmanifest", "sw.js"]
LEGACY_DIR = os.path.join(OLD, ".legacy")
LINKED = [".env", "settings.json", "cert.pem", "key.pem"]  # the old code looks for these next to itself
MIGRATED = "/var/lib/matrixd/.migrated"
ATTEMPTS = os.path.join(OLD, ".migrate-attempts")
MAX_ATTEMPTS = 5
RETRY_AFTER = 6 * 3600


def log(msg):
    print("[legacy] " + msg, flush=True)


def run(cmd):
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)


def start_migration():
    if run(["systemctl", "is-active", "--quiet", "matrixd-migrate.service"]).returncode == 0:
        log("migration already running")
        return
    commit = run(["git", "-c", "safe.directory=*", "-C", OLD, "rev-parse", "HEAD"]).stdout.strip()
    try:
        with open(ATTEMPTS) as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = {"count": 0, "last": 0, "commit": ""}
    if state.get("commit") != commit:  # new code arrived (e.g. a fix): try again right away
        state = {"count": 0, "last": 0, "commit": commit}
    if state["count"] >= MAX_ATTEMPTS:
        log("migration failed %d times, not trying again (see /var/log/matrixd-migrate.log)" % state["count"])
        return
    if state["count"] and time.time() - state["last"] < RETRY_AFTER:
        log("last migration attempt failed recently, retrying later")
        return
    state = {"count": state["count"] + 1, "last": time.time(), "commit": commit}
    with open(ATTEMPTS, "w") as f:
        json.dump(state, f)
    script = os.path.join(OLD, "deploy", "migrate-legacy.sh")
    r = run(["systemd-run", "--unit=matrixd-migrate", "--collect", "--description=Move to the new matrixd",
             "/bin/bash", script, OLD])
    log("migration started (attempt %d): %s" % (state["count"], r.stdout.strip()))


def prepare_legacy_code():
    marker = os.path.join(LEGACY_DIR, ".commit")
    try:
        with open(marker) as f:
            if f.read().strip() == LEGACY_COMMIT:
                return
    except OSError:
        pass
    os.makedirs(LEGACY_DIR, exist_ok=True)
    # The checkout belongs to the user the old code dropped to (e.g. dietpi); we run as
    # root, which git refuses ("dubious ownership") unless the folder is allowed.
    archive = subprocess.Popen(["git", "-c", "safe.directory=*", "-C", OLD, "archive", LEGACY_COMMIT] + LEGACY_FILES,
                               stdout=subprocess.PIPE)
    subprocess.check_call(["tar", "-x", "-C", LEGACY_DIR], stdin=archive.stdout)
    if archive.wait() != 0:
        raise RuntimeError("git archive failed")
    for name in LINKED:
        link = os.path.join(LEGACY_DIR, name)
        if not os.path.lexists(link):
            os.symlink(os.path.join("..", name), link)
    with open(marker, "w") as f:
        f.write(LEGACY_COMMIT)


def main():
    if os.path.exists(MIGRATED):
        log("already moved to the new version: switching the old service off")
        subprocess.Popen(["systemctl", "disable", "--now", "spotify-matrix.service"])
        time.sleep(60)
        return 0
    if os.geteuid() == 0:
        try:
            start_migration()
        except Exception as e:  # never let this stop the panel
            log("could not start migration: %r" % (e,))
    prepare_legacy_code()
    os.chdir(OLD)
    legacy_main = os.path.join(LEGACY_DIR, "main.py")
    os.execv(sys.executable, [sys.executable, legacy_main])


if __name__ == "__main__":
    sys.exit(main())
