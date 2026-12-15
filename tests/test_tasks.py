import unittest
from datetime import date

from helpers import TODAY_LINE, BaseCase, room, tasks_text


class Tasks(BaseCase):
    tasks = tasks_text("- [ ] Kitap | Okul | deadline: none | priority: low")
    rooms = [room("Okul", "okul")]

    def add(self, **kw):
        body = {"title": "Ödev", "category": "Okul", "deadline": "2027-01-10", "priority": "low"}
        return self.act("task_add", **{**body, **kw})

    def test_add_puts_line_under_active(self):
        code, _ = self.add()
        self.assertEqual(code, 200)
        self.assertEqual(self.text(), tasks_text(
            "- [ ] Kitap | Okul | deadline: none | priority: low", TODAY_LINE))

    def test_duplicate_active_title_is_409(self):
        before = self.text()
        self.assertEqual(self.add(title="KITAP", deadline="none")[0], 409)
        self.assertEqual(self.text(), before)

    def test_crlf_is_kept(self):
        self.tasks_file.write_bytes(self.tasks.replace("\n", "\r\n").encode("utf-8"))
        self.add()
        t = self.text()
        self.assertIn(TODAY_LINE + "\r\n", t)
        self.assertEqual(t.count("\n"), t.count("\r\n"))

    def test_complete_appends_done_date(self):
        line = "- [ ] Kitap | Okul | deadline: none | priority: low"
        self.assertEqual(self.act("task_complete", line=line)[0], 200)
        done = line.replace("[ ]", "[x]") + f" | done: {date.today().isoformat()}"
        self.assertEqual(self.text(), tasks_text(done=[done]))

    def test_delete_keeps_backup(self):
        before = self.text()
        self.act("task_delete", line="- [ ] Kitap | Okul | deadline: none | priority: low")
        self.assertNotIn("Kitap", self.text())
        backups = list((self.base / "vault" / "personal" / "backups").iterdir())
        self.assertEqual([b.read_bytes().decode("utf-8") for b in backups], [before])

    def test_stale_line_is_404_and_file_unchanged(self):
        self.tasks_file.write_bytes(tasks_text(
            "- [ ] Kitap | Okul | deadline: 2027-02-01 | priority: low").encode("utf-8"))
        before = self.text()
        code, _ = self.act("task_complete",
                           line="- [ ] Kitap | Okul | deadline: none | priority: low")
        self.assertEqual(code, 404)
        self.assertEqual(self.text(), before)


if __name__ == "__main__":
    unittest.main()
