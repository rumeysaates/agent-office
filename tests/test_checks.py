import json
import unittest
from datetime import date, timedelta

from helpers import BaseCase, ServerCase, room, serve, tasks_text
import checks
import notify

TODAY = date.today().isoformat()
D = date(2027, 3, 10)
LOOK = {"hair": 1, "hairColor": 8, "eyes": 3, "outfit": 3, "outfitColor": None, "skin": 0}


def doc(**over):
    c = {"id": "c1", "room": "saglik", "title": "Vitamin", "time": "09:00", "medicine": True,
         "created": "2027-03-01", "answers": {}, **over}
    return {"version": 1, "next": 2, "checks": [c]}


class Rules(unittest.TestCase):
    def test_open_again_the_next_day_and_history_is_kept(self):
        d = checks.answer(doc(), "c1", D, "09:05", True)
        self.assertEqual(checks.view(d["checks"][0], D)["done"], "09:05")
        tomorrow = checks.view(d["checks"][0], D + timedelta(days=1))
        self.assertIsNone(tomorrow["done"])
        self.assertEqual(tomorrow["week"][-2:], [{"date": "2027-03-10", "at": "09:05"},
                                                 {"date": "2027-03-11", "at": None}])

    def test_second_yes_keeps_the_first_time_and_undo_removes_it(self):
        d = checks.answer(doc(), "c1", D, "09:05", True)
        self.assertEqual(checks.answer(d, "c1", D, "21:00", True), d)
        self.assertEqual(checks.answer(d, "c1", D, "21:00", False), doc())

    def test_days_before_it_was_added_are_not_shown(self):
        v = checks.view(doc(created="2027-03-09")["checks"][0], D)
        self.assertEqual([x["date"] for x in v["week"]], ["2027-03-09", "2027-03-10"])
        self.assertEqual((v["count"], v["days"]), (0, 2))

    def test_count_covers_30_days(self):
        answers = {(D - timedelta(days=n)).isoformat(): "09:00" for n in range(40)}
        v = checks.view(doc(created="2027-01-01", answers=answers)["checks"][0], D)
        self.assertEqual((v["count"], v["days"], len(v["week"])), (30, 30, 7))

    def test_ids_are_never_used_again(self):
        d = checks.delete(doc(), "c1")
        d = checks.add(d, "saglik", "Su", None, False, D)
        self.assertEqual(d["checks"][0]["id"], "c2")

    def test_broken_documents_are_refused(self):
        bad = [[], {}, {"version": 1, "next": 1, "checks": doc()["checks"]},
               doc(time="25:00"), doc(medicine=1), doc(created="x"), doc(answers=[]),
               doc(answers={"2027-02-30": "09:00"}), doc(answers={"2027-03-01": "9"}),
               doc(title=""), doc(title="a\nb"), doc(id="x"), doc(room=None),
               {**doc(), "checks": doc()["checks"] * 2}, doc(look={"hair": 1}), doc(look=3)]
        for d in bad:
            with self.subTest(d), self.assertRaises(checks.CheckError):
                checks.validate(d)
        self.assertEqual(checks.validate(doc(time=None)), doc(time=None))

    def test_look_stays_through_edits_and_answers_and_can_be_reset(self):
        d = checks.validate(checks.set_look(doc(), "c1", LOOK))
        d = checks.answer(checks.edit(d, "c1", "Su", None, False), "c1", D, "09:00", True)
        self.assertEqual(checks.view(d["checks"][0], D)["look"], LOOK)
        self.assertIsNone(checks.view(doc()["checks"][0], D)["look"])     # a file from before looks
        self.assertEqual(checks.set_look(checks.set_look(doc(), "c1", LOOK), "c1", None), doc())

    def test_pending_waits_for_the_time(self):
        self.assertEqual(checks.pending(doc(), D, "08:59"), [])
        self.assertEqual(checks.pending(doc(), D, "09:00"), ["Vitamin"])
        self.assertEqual(checks.pending(doc(time=None), D, "00:00"), ["Vitamin"])
        self.assertEqual(checks.pending(checks.answer(doc(), "c1", D, "09:00", True), D, "10:00"), [])


class Actions(BaseCase):
    tasks = tasks_text()
    rooms = [room("Sağlık", "saglik", theme="health"), room("Okul", "okul")]

    def file(self):
        return self.base / "vault" / "checks.json"

    def add(self, **over):
        return self.act("check_add", **{"slug": "saglik", "title": "Vitamin", "time": "09:00",
                                        "medicine": True, **over})

    def fail(self, got, status, code):
        self.assertEqual((got[0], got[1]["code"]), (status, code))

    def test_whole_life(self):
        self.assertEqual(self.add()[1]["code"], "check_added")
        c = self.data()["checks"][0]
        self.assertEqual((c["title"], c["room"], c["slug"], c["time"], c["medicine"], c["done"]),
                         ("Vitamin", "Sağlık", "saglik", "09:00", True, None))
        code, res = self.act("check_answer", id="c1", day=TODAY, done=True)
        self.assertEqual((code, res["code"]), (200, "check_done"))
        self.assertRegex(self.data()["checks"][0]["done"], r"^\d\d:\d\d$")
        self.assertEqual(self.act("check_answer", id="c1", day=TODAY, done=False)[1]["code"], "check_undone")
        self.assertIsNone(self.data()["checks"][0]["done"])
        self.act("check_answer", id="c1", day=TODAY, done=True)
        code, res = self.act("check_edit", id="c1", title="D vitamini", time="", medicine=False)
        self.assertEqual((code, res["code"]), (200, "check_saved"))
        c = self.data()["checks"][0]
        self.assertEqual((c["title"], c["time"], c["medicine"]), ("D vitamini", None, False))
        self.assertTrue(c["done"])                        # an edit keeps the answers
        self.assertEqual(self.act("check_delete", id="c1")[1]["code"], "check_deleted")
        self.assertEqual(self.data()["checks"], [])
        self.assertTrue(list((self.base / "vault" / "backups").glob("checks-*.json.bak")))
        self.assertEqual(self.text(), self.tasks)         # tasks are never touched

    def test_refused(self):
        self.add()
        self.fail(self.add(title=" vitamin "), 409, "check_exists")
        self.assertEqual(self.add(slug="okul")[0], 200)   # the same name in another room is fine
        self.fail(self.add(title=" "), 400, "title_empty")
        self.fail(self.add(title="a\nb"), 400, "title_bad_chars")
        self.fail(self.add(title="a" * 121), 400, "title_too_long")
        self.fail(self.add(title="x", time="9:00"), 400, "time_invalid")
        self.fail(self.add(title="x", slug="yok"), 404, "room_not_found")
        self.assertEqual(self.add(title="x", medicine="yes")[0], 400)
        self.fail(self.act("check_edit", id="c9", title="x", time="", medicine=False), 404, "check_not_found")
        self.fail(self.act("check_answer", id=["c1"], day=TODAY, done=True), 404, "check_not_found")
        self.assertEqual(self.act("check_answer", id="c1", day=TODAY, done="x")[0], 400)

    def test_yesterdays_page_cannot_answer_for_today(self):
        self.add()
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        self.fail(self.act("check_answer", id="c1", day=yesterday, done=True), 409, "check_day_over")
        self.assertIsNone(self.data()["checks"][0]["done"])

    def test_look_of_the_worker(self):
        self.add()
        self.assertEqual(self.act("check_look", id="c1", look=LOOK)[0], 200)
        self.assertEqual(self.data()["checks"][0]["look"], LOOK)
        before = self.file().read_bytes()
        self.assertEqual(self.act("check_look", id="c1", look={**LOOK, "hair": 99})[0], 400)
        self.assertEqual(self.act("check_look", id="c9", look=LOOK)[0], 404)
        self.assertEqual(self.file().read_bytes(), before)
        self.assertEqual(self.act("check_look", id="c1", look=None)[0], 200)
        self.assertIsNone(self.data()["checks"][0]["look"])

    def test_limit(self):
        for n in range(checks.MAX_CHECKS):
            self.assertEqual(self.add(title=f"t{n}")[0], 200)
        self.fail(self.add(title="one more"), 409, "check_limit")

    def test_room_with_checks_stays_and_rename_keeps_them(self):
        self.add()
        self.fail(self.act("room_delete", slug="saglik"), 409, "room_has_checks")
        self.act("room_rename", slug="saglik", name="İlaç")
        self.assertEqual(self.data()["checks"][0]["room"], "İlaç")
        self.act("check_delete", id="c1")
        self.assertEqual(self.act("room_delete", slug="saglik")[0], 200)

    def test_broken_file_is_shown_and_never_overwritten(self):
        self.file().write_bytes(b"{")
        data = self.data()
        self.assertEqual((data["checks"], data["checks_error"]["code"]), ([], "checks_invalid"))
        self.fail(self.add(), 409, "checks_invalid")
        self.fail(self.act("room_delete", slug="okul"), 409, "checks_invalid")
        self.assertEqual(self.file().read_bytes(), b"{")
        self.assertEqual(self.act("task_add", title="x", category="Okul", deadline="none")[0], 200)

    def test_check_of_a_room_that_is_gone_can_still_be_deleted(self):
        self.file().write_text(json.dumps(doc(room="eski", created=TODAY)), encoding="utf-8")
        self.assertIsNone(self.data()["checks"][0]["room"])
        self.assertEqual(self.act("check_delete", id="c1")[0], 200)


class Http(ServerCase):
    rooms = [room("Sağlık", "saglik")]

    def test_routes(self):
        code, _, res = self.post("/api/checks/add", {"slug": "saglik", "title": "Su", "time": "", "medicine": False})
        self.assertEqual((code, res["code"]), (200, "check_added"))
        self.assertEqual(self.post("/api/checks/answer", {"id": "c1", "day": TODAY, "done": True})[0], 200)
        self.assertEqual(self.post("/api/checks/edit", {"id": "c1", "title": "Su iç", "time": "", "medicine": False})[0], 200)
        self.assertEqual(self.post("/api/checks/delete", {"id": "c1"})[0], 200)
        self.assertEqual(self.get("/web/checks.js")[0], 200)
        self.assertEqual(self.post("/api/checks/delete", {"id": "c1"}, Origin="http://evil.test")[0], 403)


class Toast(unittest.TestCase):
    def test_open_checks_come_first(self):
        title, lines = notify.build_message([(-1, "Ödev")], [], ["Vitamin"])
        self.assertEqual(title, "Agent Office: 1 daily check, 1 overdue")
        self.assertEqual(lines, ["Vitamin (daily check)", "Ödev (1d overdue)"])


if __name__ == "__main__":
    unittest.main()
