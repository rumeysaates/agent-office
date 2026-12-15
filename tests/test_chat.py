import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import ServerCase, TODAY_LINE, room, serve, tasks_text
import chat

FAKE = '''
import json, pathlib, sys, time
here = pathlib.Path(__file__).parent
(here / "args.json").write_text(json.dumps(sys.argv[1:]), encoding="utf-8")
(here / "prompt.txt").write_bytes(sys.stdin.buffer.read())
plan = json.loads((here / "plan.json").read_text(encoding="utf-8"))
time.sleep(plan.get("sleep", 0))
sys.stderr.write(plan.get("err", ""))
sys.stdout.buffer.write(plan.get("out", "").encode("utf-8"))
sys.exit(plan.get("rc", 0))
'''


def answer(reply="Merhaba", *actions):
    return {"out": json.dumps({"type": "result", "is_error": False,
                               "structured_output": {"reply": reply, "actions": list(actions)}})}


class ChatCase(ServerCase):
    tasks = tasks_text(TODAY_LINE)
    rooms = [room("Okul", "okul"), room("Sağlık", "saglik")]

    def setUp(self):
        super().setUp()
        self.fake = Path(tempfile.mkdtemp(prefix="office-fake-"))
        (self.fake / "fake.py").write_text(FAKE, encoding="utf-8")
        p = mock.patch.object(chat, "find_claude", lambda: [sys.executable, str(self.fake / "fake.py")])
        p.start()
        self.addCleanup(p.stop)
        self.plan(answer())

    def plan(self, plan):
        (self.fake / "plan.json").write_text(json.dumps(plan), encoding="utf-8")

    def say(self, text="Bugün ne var?"):
        code, _, res = self.post("/api/chat/send", {"text": text})
        return code, res

    def state(self):
        return self.get("/api/data")[2]["chat"]

    def prompt(self):
        return (self.fake / "prompt.txt").read_text(encoding="utf-8")

    def fails(self, plan, status, code):
        self.plan(plan)
        got, res = self.say()
        self.assertEqual((got, res["code"]), (status, code))
        self.assertEqual(self.state(), {"turns": [], "busy": False})


class Talking(ChatCase):
    def test_answer_and_memory(self):
        self.assertEqual(self.say()[0], 200)
        self.assertEqual([(t["who"], t["text"]) for t in self.state()["turns"]],
                         [("user", "Bugün ne var?"), ("manager", "Merhaba")])
        self.say("Peki yarın?")
        self.assertIn("Bugün ne var?", self.prompt())
        self.assertIn("Ödev", self.prompt())
        self.assertEqual(self.post("/api/chat/clear", {})[0], 200)
        self.assertEqual(self.state()["turns"], [])

    def test_claude_gets_no_tools_and_no_user_text_in_the_command(self):
        self.say("gizli & whoami")
        args = json.loads((self.fake / "args.json").read_text(encoding="utf-8"))
        self.assertEqual(args[args.index("--tools") + 1], "")
        self.assertEqual(args[args.index("--setting-sources") + 1], "")
        for flag in ("-p", "--safe-mode", "--strict-mcp-config", "--no-session-persistence"):
            self.assertIn(flag, args)
        self.assertNotIn("gizli", " ".join(args))
        self.assertIn("gizli & whoami", self.prompt())

    def test_proposals_change_nothing_by_themselves(self):
        before = self.text()
        self.plan(answer("Ekleyeyim mi?",
                         {"type": "add", "title": "Rapor", "room": "okul", "deadline": "2027-01-05", "priority": ""},
                         {"type": "complete", "task": 1}))
        self.say()
        self.assertEqual(self.state()["turns"][1]["actions"], [
            {"type": "add", "title": "Rapor", "category": "Okul", "deadline": "2027-01-05", "priority": ""},
            {"type": "complete", "title": "Ödev", "category": "Okul", "line": TODAY_LINE}])
        self.assertEqual(self.text(), before)

    def test_bad_proposals_are_dropped(self):
        self.plan(answer("x", {"type": "add", "title": "a|b", "room": "Okul"},
                         {"type": "add", "title": "a", "room": "Yok"},
                         {"type": "add", "title": "a", "room": "Okul", "deadline": "yarın"},
                         {"type": "complete", "task": 99}, {"type": "complete", "task": True},
                         {"type": "delete", "task": 1}, {"type": "add", "title": 5, "room": "Okul"}))
        self.say()
        self.assertEqual(self.state()["turns"][1]["actions"], [])

    def test_the_log_does_not_hold_the_words(self):
        self.say("çok özel")
        log = (self.base / "logs" / "dashboard.jsonl").read_text(encoding="utf-8")
        self.assertNotIn("özel", log)
        self.assertEqual(json.loads(log.splitlines()[-1])["status"], "success")

    def test_text_rules(self):
        for text in ("", "  ", None, "a" * (chat.MAX_TEXT + 1)):
            self.assertEqual(self.say(text)[0], 400)
        self.assertEqual(self.post("/api/chat/send", {"text": "x"}, Origin="http://evil.test")[0], 403)


class Trouble(ChatCase):
    def test_reasons(self):
        def error(text):
            return {"rc": 1, "out": json.dumps({"is_error": True, "result": text})}
        self.fails(error("Not logged in · Please run /login"), 502, "chat_signed_out")
        self.fails(error("You've hit your limit · resets 3pm"), 502, "chat_limit")
        self.fails(error("Unable to connect to API (ENOTFOUND)"), 502, "chat_offline")
        self.fails(error("something"), 502, "chat_failed")
        self.fails({"rc": 1, "err": "error: unknown option '--safe-mode'"}, 502, "chat_old")
        self.fails({"out": "not json"}, 502, "chat_failed")
        self.fails({"out": "{}"}, 502, "chat_failed")

    def test_missing_claude_stops_only_the_chat(self):
        with mock.patch.object(chat, "find_claude", lambda: None):
            self.assertEqual(self.say()[1]["code"], "chat_missing")
            self.assertEqual(self.post("/api/tasks/add", {"title": "x", "category": "Okul", "deadline": "none"})[0], 200)

    def test_timeout(self):
        with mock.patch.object(chat, "TIMEOUT", 0.5):
            self.fails({"sleep": 20}, 502, "chat_timeout")

    def test_one_at_a_time_and_stop(self):
        self.plan({"sleep": 20})
        got = []
        worker = threading.Thread(target=lambda: got.append(self.say()))
        worker.start()
        for _ in range(100):
            if (self.fake / "prompt.txt").exists():
                break
            time.sleep(0.05)
        self.assertTrue(self.state()["busy"])
        self.assertEqual(self.say()[1]["code"], "chat_busy")
        self.assertEqual(self.post("/api/tasks/add", {"title": "y", "category": "Okul", "deadline": "none"})[0], 200)
        self.assertEqual(self.post("/api/chat/stop", {})[0], 200)
        worker.join(5)
        self.assertEqual(got[0][1]["code"], "chat_stopped")
        self.plan(answer())
        self.assertEqual(self.say()[0], 200)


class Finding(unittest.TestCase):
    def test_a_cmd_file_is_never_started(self):
        base = Path(tempfile.mkdtemp())
        shim = base / "claude.cmd"
        shim.write_text("")
        with mock.patch("shutil.which", lambda name: str(shim)):
            self.assertIsNone(chat.find_claude())
            exe = base / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
            exe.parent.mkdir(parents=True)
            exe.write_text("")
            self.assertEqual(chat.find_claude(), [str(exe)])


if __name__ == "__main__":
    unittest.main()
