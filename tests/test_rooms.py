import unittest

from helpers import BaseCase, room, serve, tasks_text


class Rooms(BaseCase):
    tasks = tasks_text("- [ ] Kitap | Okul | deadline: none | priority: low")
    rooms = [room("Okul", "okul"), room("Spor", "spor")]

    def test_rename_room_updates_categories(self):
        self.assertEqual(self.act("room_rename", slug="okul", name="Üniversite")[0], 200)
        self.assertIn("- [ ] Kitap | Üniversite | deadline: none", self.text())
        self.assertEqual(self.rooms_doc()["rooms"][0]["slug"], "okul")

    def test_delete_room_with_open_task_is_409(self):
        self.assertEqual(self.act("room_delete", slug="okul")[0], 409)
        self.assertEqual(self.act("room_delete", slug="spor")[0], 200)
        self.assertTrue((self.base / "vault" / "spor").is_dir())

    def test_invalid_rooms_file_is_not_overwritten(self):
        f = self.base / "vault" / "rooms.json"
        f.write_bytes(b"{")
        self.assertTrue(self.data()["rooms_error"])
        self.assertEqual(self.act("room_add", name="Yeni")[0], 409)
        self.assertEqual(f.read_bytes(), b"{")


class FirstStart(BaseCase):
    def test_missing_rooms_file_is_created_empty(self):
        self.assertEqual(self.data()["rooms"], [])
        self.assertEqual(self.rooms_doc(), {"version": 1, "rooms": []})


class Themes(BaseCase):
    rooms = [room("Okul", "okul"), room("Robotics", "robotics", theme="workshop")]

    def test_theme_from_common_names(self):
        for name, want in {"Okul": "school", "School": "school", "İş": "work", "Work": "work",
                           "Sağlık": "health", "Health": "health", "SPOR": "sports",
                           "Sports": "sports", "KİŞİSEL": "living", "Personal": "living",
                           "Araştırma": "lab", "Research": "lab", "Proje": "workshop",
                           "Project": "workshop", "Music": "plain"}.items():
            self.assertEqual(serve.resolve_theme(name, None), want, name)
        self.assertEqual(serve.resolve_theme("Okul", "lab"), "lab")

    def test_data_has_resolved_theme(self):
        self.assertEqual([r["theme"] for r in self.data()["rooms"]], ["school", "workshop"])

    def test_room_without_theme_is_saved_without_theme(self):
        self.assertEqual(self.act("room_add", name="Yeni", slug="", agent="", color="#3b5bdb", theme="lab")[0], 200)
        self.assertNotIn("theme", self.rooms_doc()["rooms"][0])

    def test_rename_keeps_the_theme_that_came_from_the_name(self):
        before = self.data()["rooms"][0]
        self.assertNotEqual(before["theme"], "plain")
        self.assertEqual(self.act("room_rename", slug=before["slug"], name="Bambaska")[0], 200)
        self.assertEqual(self.data()["rooms"][0]["theme"], before["theme"])

    def test_add_with_theme(self):
        self.assertEqual(self.act("room_add", name="Koşu", theme="sports")[0], 200)
        self.assertEqual(self.rooms_doc()["rooms"][2]["theme"], "sports")

    def test_edit_changes_theme_and_color_only(self):
        self.assertEqual(self.act("room_edit", slug="okul", theme="lab", color="#112233")[0], 200)
        self.assertEqual(self.rooms_doc()["rooms"][0],
                         {"name": "Okul", "slug": "okul", "agent": None,
                          "color": "#112233", "theme": "lab"})

    def test_edit_can_set_and_clear_the_agent(self):
        edit = lambda **more: self.act("room_edit", slug="okul", theme="lab", color="#112233", **more)
        agent = lambda: self.rooms_doc()["rooms"][0]["agent"]
        self.assertEqual(edit(agent="school-assistant")[0], 200)
        self.assertEqual(agent(), "school-assistant")
        edit()                                   # not sent: unchanged
        self.assertEqual(agent(), "school-assistant")
        code, resp = edit(agent="not-there-yet")
        self.assertEqual((code, resp["warnings"][0]["code"]), (200, "agent_missing"))
        self.assertEqual(edit(agent="../x")[0], 400)
        self.assertEqual(agent(), "not-there-yet")
        edit(agent="")
        self.assertIsNone(agent())

    def test_edit_makes_backup(self):
        self.act("room_edit", slug="okul", theme="lab", color="#112233")
        self.assertEqual(len(list((self.base / "vault" / "backups").iterdir())), 1)

    def test_unknown_theme_is_400(self):
        self.assertEqual(self.act("room_edit", slug="okul", theme="disco", color="#112233")[0], 400)
        self.assertEqual(self.act("room_add", name="Koşu", theme="disco")[0], 400)

    def test_edit_unknown_slug_is_404(self):
        self.assertEqual(self.act("room_edit", slug="yok", theme="lab", color="#112233")[0], 404)


if __name__ == "__main__":
    unittest.main()
