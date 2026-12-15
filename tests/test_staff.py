import json
import unittest
from unittest import mock

from helpers import BaseCase, ServerCase, room, serve, tasks_text
import staff

LOOK = {"hair": 1, "hairColor": 8, "eyes": 3, "outfit": 3, "outfitColor": 6, "skin": 0}
LOOK2 = {**LOOK, "hair": 4, "outfitColor": None}


def keys(*pairs):
    return {staff.task_key(c, t) for c, t in pairs}


class Rules(unittest.TestCase):
    def setUp(self):
        self.doc = staff.save_look(staff.empty(), "okul", "Okul", "A", LOOK)

    def test_edited_worker_returns_for_next_task(self):
        doc = staff.release(self.doc, "Okul", "A")
        self.assertIsNone(staff.look_of(doc, "Okul", "A"))
        doc = staff.assign(doc, "okul", "Okul", "B", keys(("Okul", "B")))
        self.assertEqual(staff.look_of(doc, "okul", "b"), LOOK)

    def test_staff_stays_in_its_room(self):
        doc = staff.release(self.doc, "Okul", "A")
        doc = staff.assign(doc, "spor", "Spor", "B", keys(("Spor", "B")))
        self.assertIsNone(staff.look_of(doc, "Spor", "B"))

    def test_busy_staff_is_not_taken(self):
        doc = staff.assign(self.doc, "okul", "Okul", "B", keys(("Okul", "A"), ("Okul", "B")))
        self.assertEqual(staff.look_of(doc, "Okul", "A"), LOOK)
        self.assertIsNone(staff.look_of(doc, "Okul", "B"))

    def test_first_free_staff_is_chosen(self):
        doc = staff.save_look(self.doc, "okul", "Okul", "B", LOOK2)
        doc = staff.release(staff.release(doc, "Okul", "B"), "Okul", "A")
        doc = staff.assign(doc, "okul", "Okul", "C", keys(("Okul", "C")))
        self.assertEqual(staff.look_of(doc, "Okul", "C"), LOOK)

    def test_stale_hold_is_freed(self):
        doc = staff.assign(self.doc, "okul", "Okul", "B", keys(("Okul", "B")))
        self.assertEqual(staff.look_of(doc, "Okul", "B"), LOOK)
        self.assertEqual(len(doc["held"]), 1)

    def test_same_title_in_two_rooms(self):
        doc = staff.save_look(self.doc, "spor", "Spor", "A", LOOK2)
        self.assertEqual(staff.look_of(doc, "Okul", "A"), LOOK)
        self.assertEqual(staff.look_of(doc, "Spor", "A"), LOOK2)

    def test_second_save_updates_the_same_worker(self):
        doc = staff.save_look(self.doc, "okul", "Okul", "A", LOOK2)
        self.assertEqual(len(doc["staff"]), 1)
        self.assertEqual(staff.look_of(doc, "Okul", "A"), LOOK2)
        self.assertEqual(staff.look_of(self.doc, "Okul", "A"), LOOK)   # input not changed

    def test_reset_removes_the_worker(self):
        self.assertEqual(staff.reset_look(self.doc, "Okul", "A"), staff.empty())

    def test_rename_and_drop(self):
        doc = staff.rename_category(self.doc, "okul", "Lise")
        self.assertEqual(staff.look_of(doc, "Lise", "A"), LOOK)
        self.assertEqual(staff.drop_room(doc, "okul"), staff.empty())

    def test_look_out_of_range_is_rejected(self):
        bad = [{**LOOK, "skin": 6}, {**LOOK, "hair": -1}, {**LOOK, "hair": True},
               {**LOOK, "eyes": None}, {**LOOK, "hat": 1}, {"hair": 1}, None, {**LOOK, "skin": 1.0}]
        for look in bad:
            with self.assertRaises(staff.StaffError, msg=str(look)):
                staff.check_look(look)

    def test_invalid_documents(self):
        for doc in ([], {"version": 2, "staff": [], "held": []},
                    {**self.doc, "staff": self.doc["staff"] * 2},
                    {**self.doc, "staff": []}):
            with self.assertRaises(staff.StaffError, msg=str(doc)):
                staff.validate(doc)


class Server(BaseCase):
    tasks = tasks_text("- [ ] A | Okul | deadline: none | priority: low",
                       "- [ ] Tek | Yok | deadline: none | priority: low")
    rooms = [room("Okul", "okul"), room("Spor", "spor")]
    LINE = "- [ ] A | Okul | deadline: none | priority: low"

    @property
    def file(self):
        return self.base / "vault" / "workers.json"

    def look(self, title):
        return next(t["look"] for t in self.data()["tasks"] if t["title"] == title)

    def save(self, title="A", category="Okul", look=LOOK):
        return self.act("look_save", category=category, title=title, look=look)

    def add(self, title, category="Okul"):
        return self.act("task_add", title=title, category=category, deadline="none")

    def test_save_and_reset(self):
        self.assertIsNone(self.look("A"))
        self.assertEqual(self.save()[1]["code"], "look_saved")
        self.assertEqual(self.look("A"), LOOK)
        self.assertEqual(self.act("look_reset", category="Okul", title="A")[1]["code"], "look_reset")
        self.assertIsNone(self.look("A"))

    def test_task_add_assigns_staff(self):
        self.save()
        self.act("task_complete", line=self.LINE)
        self.add("B")
        self.assertEqual(self.look("B"), LOOK)

    def test_complete_and_delete_release(self):
        for action in ("task_complete", "task_delete"):
            self.save()
            self.act(action, line=self.LINE)
            self.assertEqual(json.loads(self.file.read_text("utf-8"))["held"], [])
            self.add("A")

    def test_room_rename_keeps_character(self):
        self.save()
        self.act("room_rename", slug="okul", name="Lise")
        self.assertEqual(self.look("A"), LOOK)

    def test_room_delete_drops_staff(self):
        self.save()
        self.act("task_complete", line=self.LINE)
        self.act("room_delete", slug="okul")
        self.assertEqual(json.loads(self.file.read_text("utf-8")), staff.empty())

    def test_task_added_by_hand_gets_no_staff(self):
        self.save()
        self.tasks_file.write_bytes(tasks_text(self.LINE.replace(" A ", " B ")).encode("utf-8"))
        before = self.file.read_bytes()
        self.assertIsNone(self.look("B"))
        self.assertEqual(self.file.read_bytes(), before)

    def test_no_file_until_a_look_is_saved(self):
        self.data()
        self.add("B")
        self.assertFalse(self.file.exists())

    def test_odd_held_entry_does_not_stop_the_office(self):
        path = self.base / "vault" / "workers.json"
        for bad in ([], {}, 5, None):
            path.write_text(json.dumps({"version": 1, "staff": [], "held": [
                {"category": "Okul", "title": "A", "staff": bad}]}), encoding="utf-8")
            self.assertEqual(self.data()["looks_error"]["code"], "workers_invalid")

    def test_room_rename_keeps_look_of_agent_owned_task(self):
        (self.base / "vault" / "okul" / "plan.md").write_text(
            "- [ ] Proje | Okul | deadline: none | priority: low\n", encoding="utf-8")
        self.assertEqual(self.act("look_save", category="Okul", title="Proje", look=LOOK)[0], 200)
        self.assertEqual(self.act("room_rename", slug="okul", name="Lise")[0], 200)
        self.assertEqual([t["look"] for t in self.data()["tasks"] if t["title"] == "Proje"], [LOOK])

    def test_agent_owned_task_can_get_a_look(self):
        f = self.base / "vault" / "okul" / "tasks.md"
        f.write_bytes("- [ ] Sınav | exam | deadline: none | priority: low\r\n".encode("utf-8"))
        before = f.read_bytes()
        self.assertEqual(self.save("Sınav", "exam")[0], 200)
        self.assertEqual(self.look("Sınav"), LOOK)
        self.assertEqual(f.read_bytes(), before)

    def test_refusals(self):
        self.assertEqual(self.save("Tek", "Yok")[1]["code"], "look_no_room")
        self.assertEqual(self.save("Olmayan")[1]["code"], "task_stale")
        self.assertEqual(self.save(look={**LOOK, "skin": 9})[1]["code"], "look_invalid")
        self.assertFalse(self.file.exists())

    def test_backup_before_change(self):
        self.save()
        first = self.file.read_bytes()
        self.save(look=LOOK2)
        backups = list((self.base / "vault" / "backups").glob("workers-*.json.bak"))
        self.assertEqual([b.read_bytes() for b in backups], [first])

    def test_broken_workers_file(self):
        self.file.write_bytes(b"{")
        d = self.data()
        self.assertEqual(len(d["tasks"]), 2)
        self.assertEqual(d["looks_error"]["code"], "workers_invalid")
        status, res = self.save()
        self.assertEqual((status, res["code"]), (409, "workers_invalid"))
        self.assertEqual(self.add("B")[0], 200)
        self.assertEqual(self.file.read_bytes(), b"{")

    def test_failed_look_write_keeps_the_task_change(self):
        self.save()
        real = serve.atomic_write

        def broken(path, text):
            if path.name == "workers.json":
                raise OSError("disk full")
            real(path, text)
        with mock.patch.object(serve, "atomic_write", broken):
            status, res = self.act("task_complete", line=self.LINE)
        self.assertEqual(status, 200)
        self.assertIn("look_not_saved", [w["code"] for w in res["warnings"]])
        self.assertNotIn(self.LINE, self.text())


class OverHttp(ServerCase):
    tasks = Server.tasks
    rooms = Server.rooms

    def test_routes(self):
        self.assertEqual(self.post("/api/looks/save",
                                   {"category": "Okul", "title": "A", "look": LOOK})[0], 200)
        self.assertEqual(self.get("/api/data")[2]["tasks"][0]["look"], LOOK)
        self.assertEqual(self.post("/api/looks/reset", {"category": "Okul", "title": "A"})[0], 200)


if __name__ == "__main__":
    unittest.main()
