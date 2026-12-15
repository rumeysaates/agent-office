import json
import unittest

from helpers import TODAY_LINE, BaseCase, ServerCase, room, serve, tasks_text


class Codes(BaseCase):
    tasks = tasks_text(TODAY_LINE)
    rooms = [room("Okul", "okul")]

    def fail(self, action, status, code, params=None, **body):
        got, res = self.act(action, **body)
        self.assertEqual((got, res["code"]), (status, code))
        self.assertTrue(res["message"])
        if params is not None:
            self.assertEqual(res["params"], params)

    def test_duplicate_has_code(self):
        self.fail("task_add", 409, "task_duplicate", title="Ödev", category="Okul",
                  deadline="none")

    def test_title_codes(self):
        for title, code in (("  ", "title_empty"), ("a|b", "title_bad_chars"),
                            ("a" * 121, "title_too_long")):
            self.fail("task_add", 400, code, title=title, category="Okul", deadline="none")

    def test_date_and_stale_codes(self):
        self.fail("task_add", 400, "date_invalid", title="x", category="Okul",
                  deadline="2027-02-30")
        self.fail("task_complete", 404, "task_stale", line=TODAY_LINE.replace("low", "high"))

    def test_room_codes(self):
        self.fail("room_add", 409, "room_exists", {"name": "OKUL"}, name="OKUL")
        self.fail("room_add", 400, "room_name_empty", name=" ")
        self.fail("room_add", 400, "slug_invalid", name="Spor", slug="A b")
        self.fail("room_add", 409, "slug_taken", name="Spor", slug="okul")
        self.fail("room_edit", 400, "theme_invalid", slug="okul", theme="x", color="#112233")
        self.fail("room_edit", 404, "room_not_found", slug="yok", theme="lab", color="#112233")

    def test_room_has_tasks_params(self):
        self.fail("room_delete", 409, "room_has_tasks", {"name": "Okul", "count": 1}, slug="okul")

    def test_success_code_and_estimated_priority_warning(self):
        code, res = self.act("task_add", title="x", category="Okul", deadline="none")
        self.assertEqual((code, res["code"]), (200, "task_added"))
        self.assertIn({"code": "priority_estimated", "params": {"priority": "low"},
                       "text": "priority estimated: low"}, res["warnings"])

    def test_log_note_is_plain_text(self):
        self.act("task_add", title="Ödev", category="Okul", deadline="none")
        log = (self.base / "logs" / "dashboard.jsonl").read_text(encoding="utf-8")
        self.assertIn("an active task with this title", json.loads(log.splitlines()[-1])["note"])

    def test_invalid_rooms_is_coded(self):
        (self.base / "vault" / "rooms.json").write_bytes(b"{")
        self.assertEqual(self.data()["rooms_error"]["code"], "rooms_invalid")

    def test_coded_rejects_unknown_code(self):
        with self.assertRaises(ValueError):
            serve.coded("nope", "text")


class Translations(unittest.TestCase):
    def test_every_code_is_in_text_js(self):
        text = (serve.HERE / "web" / "text.js").read_text(encoding="utf-8")
        missing = [c for c in serve.CODES if text.count(f"srv_{c}:") != 2]
        self.assertEqual(missing, [])


class OverHttp(ServerCase):
    tasks = tasks_text(done=["- [x] Eski | Okul | deadline: none | priority: low | done: 2020-01-01"])

    def test_notice_is_coded(self):
        notice = self.get("/api/data")[2]["notices"][0]
        self.assertEqual((notice["code"], notice["params"]), ("archived", {"count": 1}))


if __name__ == "__main__":
    unittest.main()
