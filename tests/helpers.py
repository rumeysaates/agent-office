"""Shared test helpers. Every test works in a temporary folder, never in vault/ or logs/."""
import http.client
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "dashboard"))
import serve  # noqa: E402

TODAY_LINE = "- [ ] Ödev | Okul | deadline: 2027-01-10 | priority: low"


def room(name, slug, **extra):
    return {"name": name, "slug": slug, "agent": None, "color": "#3b5bdb", **extra}


def tasks_text(*active, done=()):
    return "\n".join(["# Tasks", "", "## Active", *active, "", "## Completed", *done, ""])


def make_base(tasks=None, rooms=None) -> Path:
    base = Path(tempfile.mkdtemp(prefix="office-test-"))
    (base / "vault" / "personal").mkdir(parents=True)
    (base / "logs").mkdir()
    if tasks is not None:
        (base / "vault" / "personal" / "tasks.md").write_bytes(tasks.encode("utf-8"))
    if rooms is not None:
        (base / "vault" / "rooms.json").write_bytes(
            json.dumps({"version": 1, "rooms": rooms}, ensure_ascii=False).encode("utf-8"))
        for r in rooms:
            (base / "vault" / r["slug"]).mkdir(exist_ok=True)
    return base


class BaseCase(unittest.TestCase):
    """Calls the server's actions directly on self.base."""
    tasks = None
    rooms = None

    def setUp(self):
        self.base = make_base(self.tasks, self.rooms)

    @property
    def tasks_file(self):
        return self.base / "vault" / "personal" / "tasks.md"

    def text(self):
        return self.tasks_file.read_bytes().decode("utf-8")

    def act(self, action, **body):
        return serve.handle_write(self.base, action, body)

    def data(self):
        return serve.build_data(self.base, False)

    def rooms_doc(self):
        return json.loads((self.base / "vault" / "rooms.json").read_text(encoding="utf-8"))


class ServerCase(BaseCase):
    """Runs the real HTTP server on a free port."""

    def setUp(self):
        super().setUp()
        self.server = serve.OfficeServer(("127.0.0.1", 0), serve.make_handler(self.base, False))
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def _send(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            c.request(method, path, body, headers or {})
            r = c.getresponse()
            raw = r.read()
            h = {k.lower(): v for k, v in r.getheaders()}
            if h.get("content-type", "").startswith("application/json"):
                return r.status, h, json.loads(raw)
            return r.status, h, raw
        finally:
            c.close()

    def get(self, path):
        return self._send("GET", path)

    def post(self, path, body, **headers):
        h = {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{self.port}"}
        h.update({k.replace("_", "-"): v for k, v in headers.items()})
        raw = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        return self._send("POST", path, raw, h)
