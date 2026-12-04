"""Updates from GitHub, as seen from the running program.

The install is a git checkout (/opt/matrixd/app). matrixd itself runs without root
and never changes code: it only
  - reads the installed commit (from .git, no git binary needed),
  - asks the GitHub API what is new on the followed branch,
  - writes a request file; a root systemd job (deploy/update.sh, started by
    matrixd-update.path) installs it, restarts matrixd and rolls back on failure,
    then reports in update-status.json.
"""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

log = logging.getLogger(__name__)

APP_DIR = Path(__file__).resolve().parents[1]
DEFAULT_REPO = "jonasradke/spotify-matrix-mvp"
_SHA = re.compile(r"^[0-9a-f]{40}$")
_REPO = re.compile(r"github\.com[:/]([A-Za-z0-9._-]+/[A-Za-z0-9._-]+?)(?:\.git)?/?$")


def installed_commit(app_dir: Path = APP_DIR) -> str | None:
    """The checked-out commit sha, read straight from .git (None if not a checkout)."""
    git = app_dir / ".git"
    try:
        head = (git / "HEAD").read_text().strip()
    except OSError:
        return None
    if _SHA.match(head):
        return head
    if head.startswith("ref: "):
        ref = head[5:].strip()
        try:
            sha = (git / ref).read_text().strip()
            if _SHA.match(sha):
                return sha
        except OSError:
            pass
        try:
            for line in (git / "packed-refs").read_text().splitlines():
                parts = line.split()
                if len(parts) == 2 and parts[1] == ref and _SHA.match(parts[0]):
                    return parts[0]
        except OSError:
            pass
    return None


def github_repo(app_dir: Path = APP_DIR) -> str:
    """owner/name of the 'origin' remote, or the default repository."""
    try:
        config = (app_dir / ".git" / "config").read_text()
    except OSError:
        return DEFAULT_REPO
    section = re.search(r'\[remote "origin"\](.*?)(?:\n\[|\Z)', config, re.S)
    if section:
        url = re.search(r"^\s*url\s*=\s*(\S+)", section.group(1), re.M)
        if url:
            m = _REPO.search(url.group(1))
            if m:
                return m.group(1)
    return DEFAULT_REPO


@dataclass
class Available:
    sha: str
    behind: int  # how many commits the install is behind (0 = up to date)
    changes: list[str]  # first lines of the new commit messages, newest first
    checked_at: float


class Updater:
    def __init__(self, data_dir: Path, http: httpx.AsyncClient, app_dir: Path = APP_DIR,
                 branch: callable = lambda: "main"):
        self.data_dir = Path(data_dir)
        self.http = http
        self.app_dir = app_dir
        self.branch = branch
        self.available: Available | None = None
        self.check_error: str | None = None
        self._news: dict[tuple[str, str], list[str]] = {}

    @property
    def request_file(self) -> Path:
        return self.data_dir / "update-request"

    @property
    def status_file(self) -> Path:
        return self.data_dir / "update-status.json"

    def current(self) -> str | None:
        return installed_commit(self.app_dir)

    def managed(self) -> bool:
        """True on an installed panel (git checkout with the root update job)."""
        return self.current() is not None and Path("/etc/systemd/system/matrixd-update.path").exists()

    def last_result(self) -> dict | None:
        try:
            return json.loads(self.status_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def pending(self) -> bool:
        return self.request_file.exists()

    async def check(self) -> Available | None:
        repo, branch, current = github_repo(self.app_dir), self.branch(), self.current()
        try:
            if current:
                r = await self.http.get(f"https://api.github.com/repos/{repo}/compare/{current}...{branch}",
                                        headers={"Accept": "application/vnd.github+json"})
                if r.status_code == 200:
                    data = r.json()
                    commits = data.get("commits") or []
                    head = commits[-1]["sha"] if commits else current
                    behind = int(data.get("ahead_by", len(commits)))
                    if data.get("status") in ("behind", "identical"):
                        head, behind, commits = current, 0, []
                    changes = [c["commit"]["message"].splitlines()[0] for c in reversed(commits)][:20]
                    self.available = Available(head, behind, changes, time.time())
                    self.check_error = None
                    return self.available
            # Not a checkout, or the local commit is unknown to GitHub: compare by branch head.
            r = await self.http.get(f"https://api.github.com/repos/{repo}/commits/{branch}",
                                    headers={"Accept": "application/vnd.github+json"})
            r.raise_for_status()
            head = r.json()["sha"]
            msg = r.json()["commit"]["message"].splitlines()[0]
            self.available = Available(head, 0 if head == current else 1, [] if head == current else [msg],
                                       time.time())
            self.check_error = None
        except httpx.HTTPStatusError as e:
            self.check_error = ("GitHub-Limit erreicht, später erneut versuchen"
                                if e.response.status_code in (403, 429) else f"GitHub antwortet mit {e.response.status_code}")
        except (httpx.HTTPError, KeyError, ValueError, TypeError) as e:
            log.info("update check failed: %s", e)
            self.check_error = "GitHub nicht erreichbar"
        return self.available

    async def changes_between(self, old: str, new: str) -> list[str]:
        """First lines of the commit messages from ``old`` to ``new``, newest first."""
        key = (old, new)
        if key not in self._news:
            r = await self.http.get(f"https://api.github.com/repos/{github_repo(self.app_dir)}/compare/{old}...{new}",
                                    headers={"Accept": "application/vnd.github+json"})
            r.raise_for_status()
            commits = r.json().get("commits") or []
            self._news[key] = [c["commit"]["message"].splitlines()[0] for c in reversed(commits)][:20]
        return self._news[key]

    def request_install(self) -> None:
        """Ask the root update job to install the newest commit of the branch."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.data_dir, prefix=".update-", suffix=".tmp")
        with os.fdopen(fd, "w") as f:
            json.dump({"branch": self.branch(), "requested_at": time.time()}, f)
        os.replace(tmp, self.request_file)
