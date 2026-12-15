import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import ServerCase, room, serve
import update


def git(folder, *args):
    r = subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@example.com",
                        "-c", "commit.gpgsign=false", *args], capture_output=True, text=True)
    if r.returncode:
        raise AssertionError(r.stderr)
    return r.stdout.strip()


def commit(folder, name, text):
    (folder / name).parent.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(text, encoding="utf-8")
    git(folder, "add", "-f", name)
    git(folder, "commit", "-qm", name)


class FromGit(unittest.TestCase):
    """author: the one who publishes. user: someone who cloned the project earlier."""

    def setUp(self):
        top = Path(tempfile.mkdtemp(prefix="office-update-"))
        self.author, self.user, hub = top / "author", top / "user", top / "hub.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(hub)], check=True)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.author)], check=True)
        git(self.author, "remote", "add", "origin", str(hub))
        commit(self.author, "app.txt", "one")
        commit(self.author, ".gitignore", "vault/*\nagents/*\n")
        git(self.author, "push", "-q", "origin", "main")
        subprocess.run(["git", "clone", "-q", str(hub), str(self.user)], check=True)
        (self.user / "vault").mkdir()
        (self.user / "vault" / "tasks.md").write_text("mine")
        self.up = update.Updater(self.user)

    def publish(self, name="app.txt", text="two"):
        commit(self.author, name, text)
        git(self.author, "push", "-q", "origin", "main")

    def state(self):
        self.up.check()
        return self.up.state()["state"]

    def test_notice_then_update_keeps_own_files(self):
        self.assertEqual(self.state(), "none")
        self.publish()
        self.assertEqual(self.state(), "available")
        self.assertEqual(self.up.state()["how"], "git")
        self.assertEqual((self.user / "app.txt").read_text(), "one")     # looking changes nothing
        self.assertTrue(self.up.install())
        self.assertEqual((self.user / "app.txt").read_text(), "two")
        self.assertEqual((self.user / "vault" / "tasks.md").read_text(), "mine")
        self.assertEqual(self.up.state()["state"], "updated")
        self.assertEqual(self.state(), "updated")                        # until the office is restarted

    def test_only_what_was_announced_is_installed(self):
        self.publish()
        self.state()
        self.publish(text="three")
        self.up.install()
        self.assertEqual((self.user / "app.txt").read_text(), "two")

    def test_changed_program_file_is_never_overwritten(self):
        self.publish()
        (self.user / "app.txt").write_text("my change")
        self.assertEqual(self.state(), "available")
        self.assertFalse(self.up.install())
        self.assertEqual((self.user / "app.txt").read_text(), "my change")
        self.assertEqual(self.up.state()["state"], "available")

    def test_own_ignored_file_with_the_same_name_is_never_overwritten(self):
        (self.user / "agents").mkdir()
        (self.user / "agents" / "coach.md").write_text("my agent")
        self.publish("agents/coach.md", "new shared agent")
        self.state()
        self.assertFalse(self.up.install())
        self.assertEqual((self.user / "agents" / "coach.md").read_text(), "my agent")
        self.assertEqual(git(self.user, "status", "--porcelain"), "")

    def test_someone_who_develops_gets_no_notice(self):
        self.publish()
        git(self.user, "switch", "-qc", "idea")
        self.assertEqual(self.state(), "none")
        git(self.user, "switch", "-q", "main")
        commit(self.user, "own.txt", "x")
        self.assertEqual(self.state(), "none")

    def test_offline_is_quiet_and_tracking_branch_is_untouched(self):
        before = git(self.user, "rev-parse", "origin/main")
        self.publish()
        self.state()
        self.assertEqual(git(self.user, "rev-parse", "origin/main"), before)
        git(self.user, "remote", "set-url", "origin", str(self.user / "nowhere"))
        self.assertEqual(update.Updater(self.user).check(), None)

    def test_page_knows_that_the_first_look_is_still_running(self):
        self.assertFalse(self.up.state()["checking"])
        go = threading.Event()
        with mock.patch.object(self.up, "check", go.wait):
            self.up.watch()
            self.assertTrue(self.up.state()["checking"])
            go.set()
            for _ in range(100):
                if not self.up.state()["checking"]:
                    break
                time.sleep(0.02)
        self.assertFalse(self.up.state()["checking"])

    def test_install_without_a_notice_does_nothing(self):
        self.assertFalse(self.up.install())


class FromZip(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="office-zip-"))
        (self.root / "dashboard").mkdir()

    def state(self, local, newest):
        (self.root / "dashboard" / "version.txt").write_text(local)
        up = update.Updater(self.root)
        with mock.patch.object(update, "newest_on_github", newest):
            up.check()
            self.assertFalse(up.install())
        return up.state()

    def test_zip_gets_a_link(self):
        s = self.state("a" * 40 + "\n", lambda: "b" * 40)
        self.assertEqual((s["state"], s["how"]), ("available", "zip"))
        self.assertTrue(s["url"].startswith("https://github.com/"))
        self.assertEqual(self.state("a" * 40, lambda: "a" * 40)["state"], "none")

    def test_unknown_version_or_no_answer_is_quiet(self):
        def offline():
            raise OSError("offline")
        self.assertEqual(self.state("$Format:%H$", lambda: "b" * 40)["state"], "none")
        self.assertEqual(self.state("a" * 40, offline)["state"], "none")
        self.assertEqual(self.state("a" * 40, lambda: "<html>")["state"], "none")

    def test_github_puts_the_version_into_the_zip(self):
        text = (serve.ROOT / ".gitattributes").read_text(encoding="utf-8")
        self.assertIn("dashboard/version.txt export-subst", text)
        self.assertEqual((serve.HERE / "version.txt").read_text(encoding="utf-8").strip(), "$Format:%H$")


class Page(ServerCase):
    rooms = [room("Okul", "okul")]

    def test_route_and_data(self):
        data = self.get("/api/data")[2]
        self.assertEqual(data["update"]["state"], "none")
        self.assertTrue(data["build"])
        code, _, res = self.post("/api/update", {})
        self.assertEqual((code, res["code"]), (409, "update_failed"))
        self.assertEqual(self.post("/api/update", {}, Origin="http://evil.test")[0], 403)

    def test_running_office_keeps_serving_its_own_version(self):
        before = self.get("/web/main.js")[2]
        with mock.patch.object(Path, "read_bytes", lambda self: b"new version"):
            self.assertEqual(self.get("/web/main.js")[2], before)


if __name__ == "__main__":
    unittest.main()
