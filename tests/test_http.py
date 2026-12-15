import unittest

from helpers import ServerCase, serve


class Http(ServerCase):
    ADD = {"name": "Okul", "slug": "", "agent": "", "color": "#3b5bdb"}

    def test_room_can_be_added_over_http(self):
        self.assertEqual(self.post("/api/rooms/add", self.ADD)[0], 200)
        self.assertEqual(self.get("/api/data")[2]["rooms"][0]["room"], "Okul")

    def test_room_agent_can_be_changed_over_http(self):
        self.post("/api/rooms/add", {"name": "Deneme", "slug": "", "agent": "", "color": "#3b5bdb"})
        self.assertEqual(self.post("/api/rooms/edit", {"slug": "deneme", "theme": "lab", "color": "#3b5bdb",
                                                       "agent": "school-assistant"})[0], 200)

    def test_foreign_origin_is_403(self):
        self.assertEqual(self.post("/api/rooms/add", self.ADD, Origin="http://evil.test")[0], 403)
        self.assertEqual(self.get("/api/data")[2]["rooms"], [])

    def test_refused_requests_always_get_an_answer(self):
        # Closing with an unread body makes Windows drop the connection before the answer arrives.
        for _ in range(150):
            self.assertEqual(self.post("/api/rooms/add", b"x" * 4000, Origin="http://evil.test")[0],
                             403)

    def test_pages_and_data_need_our_host(self):
        for path in ("/", "/api/data", "/web/main.js"):
            self.assertEqual(self._send("GET", path, None, {"Host": f"evil.example:{self.port}"})[0], 403)
            self.assertEqual(self._send("GET", path, None, {"Host": f"localhost:{self.port}"})[0], 200)

    def test_unknown_path_is_404(self):
        for p in ("/serve.py", "/vault/rooms.json", "/api/nope"):
            self.assertEqual(self.get(p)[0], 404, p)

    def test_page_files_are_served_with_their_type(self):
        files = {p.name for p in (serve.HERE / "web").iterdir()}
        self.assertEqual({f"/web/{n}" for n in files}, set(serve.ASSETS))
        for path in serve.ASSETS:
            status, headers, body = self.get(path)
            self.assertEqual(status, 200, path)
            kind = "text/css" if path.endswith(".css") else "text/javascript"
            self.assertEqual(headers["content-type"], f"{kind}; charset=utf-8")
            self.assertEqual(headers["x-content-type-options"], "nosniff")
            self.assertTrue(body)

    def test_nothing_else_is_served(self):
        for p in ("/web/", "/web", "/web/../serve.py", "/web/%2e%2e/serve.py", "/web/nope.js",
                  "/index.html", "/next"):
            self.assertEqual(self.get(p)[0], 404, p)

    def test_page_loads_only_its_own_files(self):
        page = self.get("/")[2].decode("utf-8")
        self.assertIn('src="/web/main.js"', page)
        self.assertNotIn("http", page.replace("http-equiv", ""))

    def test_body_over_4096_is_413(self):
        self.assertEqual(self.post("/api/rooms/add", b" " * 4097)[0], 413)



class OneOffice(ServerCase):
    def test_second_office_on_the_same_port_is_refused(self):
        with self.assertRaises(OSError):
            serve.OfficeServer(("127.0.0.1", self.port), serve.make_handler(self.base, False)).server_close()


if __name__ == "__main__":
    unittest.main()
