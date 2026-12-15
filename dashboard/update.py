"""Tells the user about a new version of the office, and installs it when they ask.

Looking: asks the project's own GitHub address for its newest version, when the office starts and
twice a day. Nothing about the user or the office is sent. Without internet it stays quiet.
Installing: only for a copy made with git, only the version that was announced, and only as a
plain step forward. Git refuses the whole step if it would overwrite a file the user changed or
an own file that git ignores (vault/, logs/, own agents). A ZIP copy gets a link instead.
"""

import os
import re
import shutil
import subprocess
import threading
import urllib.request
from pathlib import Path

REPO = "rumeysaates/agent-office"
PAGE = f"https://github.com/{REPO}"
BRANCH = "main"
EVERY = 12 * 60 * 60             # seconds
SHA_RE = re.compile(r"[0-9a-f]{40}")


def newest_on_github() -> str:
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/commits/{BRANCH}", headers={
        "Accept": "application/vnd.github.sha", "User-Agent": "agent-office"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read(100).decode("ascii", "replace").strip()


class Updater:
    def __init__(self, root: Path):
        self.root, self.lock = root, threading.Lock()
        self.target, self.how, self.done = None, None, False
        self.checking = False        # the first look is still running: the page asks again soon

    def state(self) -> dict:
        name = "updated" if self.done else "available" if self.target else "none"
        return {"state": name, "how": self.how, "url": PAGE, "checking": self.checking}

    def _git(self, *args):
        """Output of one git command, or None if it failed. Never asks for a password."""
        exe = shutil.which("git")
        if not exe:
            return None
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "LC_ALL": "C"}
        try:
            r = subprocess.run([exe, "-C", str(self.root), *args], capture_output=True, env=env, timeout=60,
                               encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired):
            return None
        return r.stdout.strip() if r.returncode == 0 else None

    def _is_clone(self) -> bool:
        top = self._git("rev-parse", "--show-toplevel")
        return bool(top) and Path(top).resolve() == self.root.resolve()

    def _newer_in_git(self):
        if self._git("symbolic-ref", "--short", "HEAD") != BRANCH:
            return None                        # someone who develops
        # --refmap= leaves the user's origin/main as it is
        if self._git("fetch", "--quiet", "--no-tags", "--refmap=", "origin", BRANCH) is None:
            return None
        new, now = self._git("rev-parse", "FETCH_HEAD"), self._git("rev-parse", "HEAD")
        if not new or new == now or self._git("merge-base", "--is-ancestor", "HEAD", new) is None:
            return None                        # up to date, or with own commits
        return new

    def _newer_than_zip(self):
        try:
            mine = (self.root / "dashboard" / "version.txt").read_text(encoding="utf-8").strip()
            if not SHA_RE.fullmatch(mine):
                return None
            new = newest_on_github()
        except (OSError, ValueError):
            return None
        return new if SHA_RE.fullmatch(new) and new != mine else None

    def check(self):
        with self.lock:
            if self.done:
                return
            how = "git" if self._is_clone() else "zip"
            new = self._newer_in_git() if how == "git" else self._newer_than_zip()
            if new:
                self.target, self.how = new, how

    def install(self) -> bool:
        with self.lock:
            if self.done:
                return True
            if not self.target or self.how != "git" or self._git("symbolic-ref", "--short", "HEAD") != BRANCH:
                return False
            self.done = self._git("merge", "--ff-only", "--no-overwrite-ignore", self.target) is not None
            return self.done

    def watch(self):
        """Check now and then twice a day, in the background."""
        def loop():
            wait = threading.Event()
            while True:
                self.check()
                self.checking = False
                wait.wait(EVERY)
        self.checking = True
        threading.Thread(target=loop, daemon=True).start()
