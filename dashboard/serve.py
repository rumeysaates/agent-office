"""Agent Office dashboard: a local web view of vault/ and logs/.

Usage:
    python dashboard/serve.py             # real data (vault/, logs/)
    python dashboard/serve.py --examples  # fake data (examples/vault, examples/logs)
    python dashboard/serve.py --port 9000

Binds to 127.0.0.1 only. Reads vault/ and logs/. Rooms come from vault/rooms.json, which is
created from rooms.default.json (empty: the user creates every room) on first start. The
Manager's Office is built into the page and is not a room in rooms.json.
The only files it ever writes (paths are under examples/ in --examples mode):
    vault/rooms.json                          first start; POST /api/rooms/{add,rename,edit,delete}
    vault/backups/rooms-*.json.bak            a backup before every rooms.json change (newest 20 kept)
    vault/<slug>/                             created (mkdir only) by POST /api/rooms/add
    vault/workers.json                        edited characters: POST /api/looks/{save,reset};
                                              kept in step with task and room changes
    vault/backups/workers-*.json.bak          a backup before every workers.json change
    vault/checks.json                         daily checks: POST /api/checks/{add,edit,answer,look,delete}
    vault/backups/checks-*.json.bak           a backup before every checks.json change
    vault/personal/tasks.md                   POST /api/tasks/{add,complete,delete,deadline};
                                              POST /api/rooms/rename (category field only);
                                              housekeeping on every GET /api/data (see below)
    vault/personal/archive.md                 housekeeping: completed tasks older than 7 days
    vault/personal/backups/tasks-*.md.bak     a backup before every tasks.md write (newest 20 kept)
    logs/dashboard.jsonl                      one line per write attempt
Task lines follow the rules of .claude/agents/task-assistant.md. A completed line ends with
"| done: YYYY-MM-DD". Housekeeping stamps today's date on completed lines of tasks.md that have
none, and moves lines completed KEEP_DONE_DAYS or more days ago to archive.md.
"""

import argparse
import hashlib
import json
import os
import re
import tempfile
import threading
import unicodedata
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import chat
import checks
import staff
import update
from chat import ChatError
from checks import CheckError
from staff import StaffError, fold, nfc

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
AGENTS_DIR = ROOT / ".claude" / "agents"
ROOMS_DEFAULT = ROOT / "rooms.default.json"

# Legacy names from before the English migration (see CLAUDE.md).
LEGACY_AGENTS = {"gorev-asistani": "task-assistant"}
LEGACY_ROOMS = {"Kişisel": "Personal"}

TASK_RE = re.compile(
    r"^\s*- \[( |x|X)\] (.+?) \| (.+?) \| deadline: (\S+) \| priority: (\w+)"
    r"(?: \| done: (\d{4}-\d{2}-\d{2}))?\s*$"
)
SKIP_NAMES = {"config.md", "archive.md"}
SKIP_DIRS = {"backups"}
SECRET_HINTS = ("secret", "credential", ".env", "kaggle.json", ".key", ".pem")

# --- Write side (task-assistant rules) ---
TASKS_REL = Path("vault") / "personal" / "tasks.md"   # relative to the data base
WRITABLE_FILE = "personal/tasks.md"                   # same file, relative to vault/
BACKUPS_REL = Path("vault") / "personal" / "backups"
ARCHIVE_REL = Path("vault") / "personal" / "archive.md"
ARCHIVE_SKELETON = ("# Archive\n\nCompleted tasks, moved here by the dashboard "
                    "7 days after completion.\n\n")
KEEP_DONE_DAYS = 7
DASHBOARD_LOG_REL = Path("logs") / "dashboard.jsonl"
BACKUP_KEEP = 20
BACKUP_RE = re.compile(r"^tasks-\d{8}T\d{12}(-\d+)?\.md\.bak$")
MAX_BODY = 4096
MAX_TITLE = 120
PRIORITIES = ("high", "medium", "low")
TASK_SKELETON = "# Tasks\n\n## Active\n\n## Completed\n"
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CATEGORY_RE = re.compile(r"^[A-Za-z][A-Za-z0-9 -]{0,29}$")
WRITE_LOCK = threading.RLock()   # re-entrant: load_rooms() also takes it

# --- Rooms (vault/rooms.json) ---
ROOMS_REL = Path("vault") / "rooms.json"
ROOMS_BACKUPS_REL = Path("vault") / "backups"
ROOMS_BACKUP_RE = re.compile(r"^rooms-\d{8}T\d{12}(-\d+)?\.json\.bak$")
WORKERS_REL = Path("vault") / "workers.json"            # edited characters, see staff.py
WORKERS_BACKUP_RE = re.compile(r"^workers-\d{8}T\d{12}(-\d+)?\.json\.bak$")
CHECKS_REL = Path("vault") / "checks.json"              # daily checks, see checks.py
CHECKS_BACKUP_RE = re.compile(r"^checks-\d{8}T\d{12}(-\d+)?\.json\.bak$")
ROOM_FIELDS = {"name", "slug", "agent", "color", "theme"}
THEMES = ("school", "work", "health", "sports", "living", "lab", "workshop", "plain")
# Theme of a room that has none saved: the Turkish and English names of the ready-made rooms.
THEME_NAMES = {"school": ("okul", "school"), "work": ("iş", "work"),
               "health": ("sağlık", "health"), "sports": ("spor", "sports"),
               "living": ("kişisel", "personal"), "lab": ("araştırma", "research"),
               "workshop": ("proje", "project")}
MAX_ROOMS = 50
MAX_ROOM_NAME = 30
SLUG_RE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,28}[a-z0-9])?")    # used with fullmatch
AGENT_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
COLOR_RE = re.compile(r"#[0-9a-fA-F]{6}")
DEFAULT_COLOR = "#6f6a62"
RESERVED_SLUGS = ({"backups", "con", "prn", "aux", "nul"}
                  | {f"com{i}" for i in range(1, 10)} | {f"lpt{i}" for i in range(1, 10)})
# Turkish letters first (NFKD alone would turn 'ı' into nothing and 'İ' into 'I' + dot).
SLUG_TR = str.maketrans({"ı": "i", "İ": "i", "ş": "s", "Ş": "s", "ğ": "g", "Ğ": "g",
                         "ü": "u", "Ü": "u", "ö": "o", "Ö": "o", "ç": "c", "Ç": "c"})


def is_secret(path: Path) -> bool:
    name = path.name.lower()
    return any(h in name for h in SECRET_HINTS)


# ---------------------------------------------------------------------------
# Errors and character checks
# ---------------------------------------------------------------------------

# Stable codes the page translates (dashboard/web/text.js has "srv_<code>" for each).
CODES = frozenset("""
    task_added task_completed task_deleted deadline_changed
    room_added room_renamed room_deleted room_edited look_saved look_reset
    title_empty title_too_long title_bad_chars date_invalid task_duplicate task_stale
    task_identical task_not_editable deadline_same
    room_name_empty room_name_too_long room_name_bad_chars room_exists room_limit
    room_not_found room_has_tasks slug_invalid slug_taken theme_invalid look_invalid look_no_room
    rooms_invalid workers_invalid file_error
    overdue_already priority_estimated folder_reused folder_kept agent_missing archived
    category_new look_not_saved
    check_added check_saved check_deleted check_done check_undone
    check_exists check_limit check_not_found check_day_over time_invalid checks_invalid
    room_has_checks
    chat_text_invalid chat_busy chat_missing chat_old chat_signed_out chat_limit chat_offline
    chat_timeout chat_stopped chat_failed update_installed update_failed
""".split())


class Msg(str):
    """An English message that also carries a code and parameters for translation."""
    code = ""
    params: dict = {}


def coded(code: str, text: str, **params) -> Msg:
    if code not in CODES:
        raise ValueError(f"unknown message code: {code}")
    m = Msg(text)
    m.code, m.params = code, params
    return m


def msg_json(m: str) -> dict:
    return {"text": str(m), "code": getattr(m, "code", ""), "params": getattr(m, "params", {})}


class TaskError(Exception):
    """A rejected write. `log` = whether it goes to dashboard.jsonl."""

    def __init__(self, code: int, message: str, log: bool = True):
        super().__init__(message)
        self.code = code
        self.message = message
        self.log = log


def _has_breaks(s: str) -> bool:
    # Cc/Zl/Zp include \n, \r, tab and everything else str.splitlines() treats as a line break.
    return any(unicodedata.category(c) in ("Cc", "Zl", "Zp") for c in s)


def _bad_chars(s: str) -> bool:
    # '|' would break the field layout of a task line.
    return "|" in s or _has_breaks(s)


def _short(s: str, n: int = 80) -> str:
    s = "".join(" " if _has_breaks(c) else c for c in str(s))
    return s if len(s) <= n else s[: n - 1] + "…"


# ---------------------------------------------------------------------------
# Rooms
# ---------------------------------------------------------------------------

def clean_room_name(name) -> str:
    if not isinstance(name, str):
        raise TaskError(400, "room name must be a string")
    name = nfc(name)
    if _bad_chars(name):
        raise TaskError(400, coded(
            "room_name_bad_chars",
            "room name must not contain '|', line breaks or control characters"))
    name = name.strip()
    if not name:
        raise TaskError(400, coded("room_name_empty", "room name is empty"))
    if len(name) > MAX_ROOM_NAME:
        raise TaskError(400, coded(
            "room_name_too_long", f"room name is longer than {MAX_ROOM_NAME} characters",
            max=MAX_ROOM_NAME))
    return name


def slugify(name: str) -> str:
    """'Okul İşleri' -> 'okul-isleri'. May return '' (e.g. for non-Latin names)."""
    s = unicodedata.normalize("NFKD", name.translate(SLUG_TR))
    s = "".join(c for c in s if not unicodedata.category(c).startswith("M")).lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:30].strip("-")


def check_slug(slug) -> str:
    if not isinstance(slug, str) or not SLUG_RE.fullmatch(slug):
        raise TaskError(400, coded(
            "slug_invalid", "slug must be 1-30 characters of a-z, 0-9 and '-', "
                            "not starting or ending with '-'"))
    if slug in RESERVED_SLUGS:
        raise TaskError(400, coded("slug_invalid", f"slug '{slug}' is reserved"))
    return slug


def check_agent(agent):
    if agent is None:
        return None
    if not isinstance(agent, str):
        raise TaskError(400, "agent must be a string or null")
    agent = agent.strip()
    if not agent:
        return None
    if not AGENT_RE.fullmatch(agent):
        raise TaskError(400, "agent must be 1-40 characters of a-z, 0-9 and '-'")
    return agent


def check_color(color) -> str:
    if not isinstance(color, str) or not COLOR_RE.fullmatch(color.strip()):
        raise TaskError(400, "color must look like #3b5bdb")
    return color.strip().lower()


def check_theme(theme):
    """A theme name, or None when not set."""
    if theme is None or theme == "":
        return None
    if theme not in THEMES:
        raise TaskError(400, coded("theme_invalid",
                                   f"theme must be one of: {', '.join(THEMES)}"))
    return theme


def resolve_theme(name: str, theme) -> str:
    if theme:
        return theme
    key = fold(name)
    return next((t for t, names in THEME_NAMES.items() if key in map(fold, names)), "plain")


def validate_rooms_doc(doc):
    """Return the normalized room list of a rooms.json document or raise TaskError(400)."""
    if not isinstance(doc, dict) or not isinstance(doc.get("rooms"), list):
        raise TaskError(400, "must be a JSON object with a 'rooms' list")
    if doc.get("version", 1) != 1:
        raise TaskError(400, "unsupported version (expected 1)")
    if len(doc["rooms"]) > MAX_ROOMS:
        raise TaskError(400, f"more than {MAX_ROOMS} rooms")
    rooms, names, slugs = [], set(), set()
    for i, r in enumerate(doc["rooms"], 1):
        try:
            if not isinstance(r, dict):
                raise TaskError(400, "not a JSON object")
            unknown = set(r) - ROOM_FIELDS
            if unknown:
                raise TaskError(400, f"unknown field(s): {', '.join(sorted(unknown))[:60]}")
            name = clean_room_name(r.get("name"))
            slug = check_slug(r.get("slug"))
            agent = check_agent(r.get("agent"))
            color = check_color(r.get("color", DEFAULT_COLOR))
            theme = check_theme(r.get("theme"))
        except TaskError as e:
            raise TaskError(400, f"room {i}: {e.message}")
        if fold(name) in names:
            raise TaskError(400, f"room {i}: duplicate name {name}")
        if slug in slugs:
            raise TaskError(400, f"room {i}: duplicate slug {slug}")
        names.add(fold(name))
        slugs.add(slug)
        room = {"name": name, "slug": slug, "agent": agent, "color": color}
        if theme:   # an unset theme stays unset in the file
            room["theme"] = theme
        rooms.append(room)
    return rooms


def rooms_json(rooms) -> str:
    return json.dumps({"version": 1, "rooms": rooms}, ensure_ascii=False, indent=2) + "\n"


def _read_rooms_file(path: Path):
    return validate_rooms_doc(json.loads(read_raw(path)))


def _err_text(e) -> str:
    return e.message if isinstance(e, TaskError) else str(e)


def load_rooms(base: Path):
    """Return (rooms, error). error is None when vault/rooms.json is usable.

    A missing rooms.json is created from rooms.default.json. An invalid one is never
    overwritten: the default rooms are returned for display together with an error."""
    path = base / ROOMS_REL
    try:
        default = _read_rooms_file(ROOMS_DEFAULT)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TaskError) as e:
        return [], _short(f"rooms.default.json is unusable: {_err_text(e)}", 200)
    with WRITE_LOCK:
        if not path.exists():
            try:
                atomic_write(path, rooms_json(default))
            except OSError as e:
                return default, _short(f"could not create {ROOMS_REL.as_posix()}: {e}", 200)
            try:
                append_log(base / DASHBOARD_LOG_REL, "rooms.json created from defaults",
                           "success", f"{len(default)} rooms")
            except OSError:
                pass
            return default, None
        try:
            return _read_rooms_file(path), None
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, TaskError) as e:
            return default, _short(f"{ROOMS_REL.as_posix()} is invalid: {_err_text(e)}", 200)


def list_agents():
    if not AGENTS_DIR.is_dir():
        return []
    return sorted(p.stem for p in AGENTS_DIR.glob("*.md") if AGENT_RE.fullmatch(p.stem))


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------

def parse_tasks(vault: Path, today: date, rooms):
    folder_to_room = {r["slug"]: r["name"] for r in rooms}
    by_name = {fold(r["name"]): r["name"] for r in rooms}
    tasks = []
    if not vault.is_dir():
        return tasks
    for md in sorted(vault.rglob("*.md")):
        if md.name in SKIP_NAMES or is_secret(md):
            continue
        rel = md.relative_to(vault)
        if SKIP_DIRS.intersection(rel.parts[:-1]):
            continue
        folder = rel.parts[0] if len(rel.parts) > 1 else ""
        room = folder_to_room.get(folder)     # None: no room for this folder
        try:
            lines = md.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        for line in lines:
            m = TASK_RE.match(line)
            if not m:
                continue
            category = m.group(3).strip()
            # task-assistant keeps every room's tasks in one file: show a task in the
            # room its category names; otherwise in the room of its folder (None: no room).
            task_room = by_name.get(fold(category), room)
            done = m.group(1).lower() == "x"
            deadline = m.group(4)
            days_left = None
            if deadline != "none":
                try:
                    days_left = (date.fromisoformat(deadline) - today).days
                except ValueError:
                    pass
            done_date, done_ago = m.group(6), None
            if done and done_date:
                try:
                    done_ago = (today - date.fromisoformat(done_date)).days
                except ValueError:
                    done_date = None
            tasks.append({
                "title": m.group(2).strip(),
                "category": category,
                "deadline": deadline,
                "priority": m.group(5).lower(),
                "done": done,
                "done_date": done_date,
                "done_ago": done_ago,
                "days_left": days_left,
                "room": task_room,
                "file": rel.as_posix(),
                "line": line.strip(),
            })
    return tasks


def parse_logs(logs: Path):
    entries, skipped = [], 0
    if not logs.is_dir():
        return entries, skipped
    for jl in sorted(logs.glob("*.jsonl")):
        if is_secret(jl):
            continue
        try:
            lines = jl.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        for line in lines:
            if not line.strip():
                continue
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                skipped += 1
                continue
            if not isinstance(e, dict):
                skipped += 1
                continue
            agent = LEGACY_AGENTS.get(e.get("agent"), e.get("agent") or jl.stem)
            room = LEGACY_ROOMS.get(e.get("room"), e.get("room") or "")
            entries.append({
                "timestamp": str(e.get("timestamp", "")),
                "agent": agent,
                "room": room,
                "task": str(e.get("task", "")),
                "status": e.get("status", ""),
                "note": str(e.get("note", "")),
            })
    entries.sort(key=lambda x: x["timestamp"], reverse=True)
    return entries, skipped


def build_data(base: Path, examples: bool):
    today = date.today()
    notices = housekeeping(base, today)
    room_cfg, rooms_error = load_rooms(base)
    tasks = parse_tasks(base / "vault", today, room_cfg)
    logs, skipped = parse_logs(base / "logs")
    looks, looks_error = load_staff(base)
    checks_doc, checks_error = load_checks(base)
    names = {r["slug"]: r["name"] for r in room_cfg}
    for t in tasks:
        t["look"] = None if t["done"] else staff.look_of(looks, t["category"], t["title"])
    rooms = []
    for r in room_cfg:
        room, slug, agent = r["name"], r["slug"], r["agent"]
        open_tasks = [t for t in tasks if t["room"] == room and not t["done"]]
        agent_logs = [e for e in logs if agent and e["agent"] == agent]
        last = agent_logs[0] if agent_logs else None
        rooms.append({
            "room": room,
            "slug": slug,
            "folder": slug,
            "color": r["color"],
            "theme": resolve_theme(room, r.get("theme")),
            "agent": agent,
            "agent_defined": bool(agent) and (AGENTS_DIR / f"{agent}.md").is_file(),
            "last_run": last,
            "runs": len(agent_logs),
            "errors": sum(1 for e in agent_logs if e["status"] == "error"),
            "open": len(open_tasks),
            "done": sum(1 for t in tasks if t["room"] == room and t["done"]),
            "overdue": sum(1 for t in open_tasks
                           if t["days_left"] is not None and t["days_left"] < 0),
            "due_7": sum(1 for t in open_tasks
                         if t["days_left"] is not None and 0 <= t["days_left"] <= 7),
        })
    return {
        "today": today.isoformat(),
        "mode": "examples" if examples else "real",
        "rooms": rooms,
        "rooms_error": msg_json(coded("rooms_invalid", rooms_error)) if rooms_error else None,
        "looks_error": msg_json(looks_error) if looks_error else None,
        "checks": [{**checks.view(c, today), "room": names.get(c["room"])}
                   for c in checks_doc["checks"]],
        "checks_error": msg_json(checks_error) if checks_error else None,
        "notices": [msg_json(n) for n in notices],
        "keep_done_days": KEEP_DONE_DAYS,
        "tasks": tasks,
        "logs": logs,
        "skipped_log_lines": skipped,
        "writable_file": WRITABLE_FILE,
        "categories": [r["name"] for r in room_cfg],
        "agents": list_agents(),
    }


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def parse_deadline(deadline, today: date):
    """'none' or a real YYYY-MM-DD. Returns (deadline, days_left or None, warnings)."""
    if not isinstance(deadline, str):
        raise TaskError(400, "deadline must be a string")
    warnings = []
    deadline = deadline.strip().lower()
    days = None
    if deadline != "none":
        if not DATE_RE.match(deadline):
            raise TaskError(400, coded(
                "date_invalid", f"invalid date: {deadline[:20]} (use YYYY-MM-DD or none)"))
        try:
            days = (date.fromisoformat(deadline) - today).days
        except ValueError:
            raise TaskError(400, coded("date_invalid", f"invalid date: {deadline}"))
        if days < 0:
            warnings.append(coded(
                "overdue_already", f"deadline {deadline} is in the past: task is already overdue"))
    return deadline, days, warnings


def clean_title(title: str) -> str:
    if _bad_chars(title):
        raise TaskError(400, coded(
            "title_bad_chars", "title must not contain '|' or line breaks"))
    title = title.strip()
    if not title:
        raise TaskError(400, coded("title_empty", "title is empty"))
    if len(title) > MAX_TITLE:
        raise TaskError(400, coded(
            "title_too_long", f"title is longer than {MAX_TITLE} characters", max=MAX_TITLE))
    return title


def validate_add(body: dict, today: date, known: dict):
    """Return (title, category, deadline, priority, warnings) or raise TaskError.
    known: fold(category) -> spelling, for room names and categories already in use."""
    title = body.get("title")
    category = body.get("category")
    deadline = body.get("deadline")
    priority = body.get("priority", "")
    if not all(isinstance(v, str) for v in (title, category, deadline, priority)):
        raise TaskError(400, "title, category and deadline must be strings")

    title = clean_title(title)

    category = nfc(category)
    if _bad_chars(category):
        raise TaskError(400, "category must not contain '|' or line breaks")
    category = category.strip()
    if fold(category) in known:
        category = known[fold(category)]
        warnings = []
    else:
        if not CATEGORY_RE.match(category):
            raise TaskError(400, "category must be a room name, or 1-30 ASCII letters, "
                                 "digits, spaces or '-' starting with a letter")
        category = category[0].upper() + category[1:]
        warnings = [coded("category_new", f"new category: {category}", name=category)]

    deadline, days, dl_warnings = parse_deadline(deadline, today)
    warnings += dl_warnings

    priority = priority.strip().lower()
    if priority in ("", "auto"):
        if days is not None and days <= 7:
            priority = "high"
        elif days is not None and days <= 14:
            priority = "medium"
        else:
            priority = "low"
        warnings.append(coded("priority_estimated", f"priority estimated: {priority}",
                              priority=priority))
    elif priority not in PRIORITIES:
        raise TaskError(400, "priority must be high, medium, low or empty")

    return title, category, deadline, priority, warnings


def parse_line_in(body: dict):
    """The 'line' field of a request: an active task line. Returns (line, match)."""
    line_in = body.get("line")
    if not isinstance(line_in, str) or len(line_in) > 400:
        raise TaskError(400, "line must be a string of at most 400 characters")
    m = TASK_RE.match(line_in)
    if not m or m.group(1) != " " or _has_breaks(line_in.strip()):
        raise TaskError(400, coded("task_not_editable", "line is not an active task line"))
    return line_in, m


# ---------------------------------------------------------------------------
# Text operations on tasks.md (lossless: line endings and other lines are kept)
# ---------------------------------------------------------------------------

def read_raw(path: Path) -> str:
    # Not read_text(): universal-newline mode would turn CRLF into LF on rewrite.
    return path.read_bytes().decode("utf-8")


def _split(text: str):
    """Split losslessly: join(lines, nl) == text."""
    nl = "\r\n" if "\r\n" in text else "\n"
    return text.split(nl), nl


def _heading(lines, name: str):
    for i, line in enumerate(lines):
        if line.strip() == name:
            return i
    return None


def _section_end(lines, start: int) -> int:
    """Index of the next heading after `start` (or len(lines))."""
    for i in range(start + 1, len(lines)):
        if lines[i].lstrip().startswith("#"):
            return i
    return len(lines)


def _find_active(lines, line: str) -> int:
    """Index of the single active line equal to `line` (task-assistant matching rules)."""
    active = _heading(lines, "## Active")
    if active is None:
        raise TaskError(409, "tasks.md has no '## Active' heading")
    end = _section_end(lines, active)
    target = line.strip()
    matches = [i for i in range(active + 1, end) if lines[i].strip() == target]
    if not matches:
        raise TaskError(404, coded(
            "task_stale", "task not found among active tasks (the page may be stale)"))
    if len(matches) > 1:
        # task-assistant rule: several matches -> change nothing, no log line.
        raise TaskError(409, coded(
            "task_identical", f"{len(matches)} identical active tasks; nothing changed",
            count=len(matches)), log=False)
    return matches[0]


def add_task_text(text: str, title, category, deadline, priority) -> (str, str):
    lines, nl = _split(text)
    active = _heading(lines, "## Active")
    if active is None:
        raise TaskError(409, "tasks.md has no '## Active' heading")
    end = _section_end(lines, active)

    last_task = active
    for i in range(active + 1, end):
        m = TASK_RE.match(lines[i])
        if not m:
            continue
        last_task = i
        if (m.group(1) == " " and m.group(2).strip().casefold() == title.casefold()
                and fold(m.group(3).strip()) == fold(category)):
            raise TaskError(409, coded(
                "task_duplicate", f"an active task with this title and category exists: "
                                  f"{lines[i].strip()}", title=title))

    new_line = f"- [ ] {title} | {category} | deadline: {deadline} | priority: {priority}"
    m = TASK_RE.match(new_line)
    if not m or (m.group(2), m.group(3), m.group(4), m.group(5)) != (
            title, category, deadline, priority):
        raise TaskError(400, "task line could not be built from these fields")
    lines.insert(last_task + 1, new_line)
    return nl.join(lines), new_line


def complete_task_text(text: str, line: str, today: date) -> (str, str):
    lines, nl = _split(text)
    i = _find_active(lines, line)
    if _heading(lines, "## Completed") is None:
        raise TaskError(409, "tasks.md has no '## Completed' heading")
    original = lines.pop(i)
    done_line = original.replace("- [ ]", "- [x]", 1).rstrip() + f" | done: {today.isoformat()}"
    if not TASK_RE.match(done_line):
        raise TaskError(400, "completed task line could not be built")
    completed = _heading(lines, "## Completed")
    lines.insert(completed + 1, done_line)
    return nl.join(lines), done_line


def delete_task_text(text: str, line: str) -> (str, str):
    lines, nl = _split(text)
    i = _find_active(lines, line)
    removed = lines.pop(i)
    return nl.join(lines), removed.strip()


def deadline_task_text(text: str, line: str, deadline: str) -> (str, str, str):
    """Replace only the deadline field. Returns (text, new line, old deadline)."""
    lines, nl = _split(text)
    i = _find_active(lines, line)
    m = TASK_RE.match(lines[i])
    old = m.group(4)
    if old == deadline:
        raise TaskError(409, coded(
            "deadline_same", f"deadline is already {deadline}; nothing changed"), log=False)
    new_line = lines[i][:m.start(4)] + deadline + lines[i][m.end(4):]
    m2 = TASK_RE.match(new_line)
    if not m2 or m2.groups() != (m.group(1), m.group(2), m.group(3), deadline, m.group(5),
                                 m.group(6)):
        raise TaskError(400, "task line could not be rebuilt with this deadline")
    lines[i] = new_line
    return nl.join(lines), new_line.strip(), old


def rename_category_text(text: str, old: str, new: str) -> (str, int):
    """Set the category field to `new` on every task line (active and completed) whose
    category is `old` (fold-compared). Returns (text, number of lines changed)."""
    lines, nl = _split(text)
    n = 0
    for i, line in enumerate(lines):
        m = TASK_RE.match(line)
        if not m or fold(m.group(3).strip()) != fold(old):
            continue
        new_line = line[:m.start(3)] + new + line[m.end(3):]
        m2 = TASK_RE.match(new_line)
        if not m2 or m2.groups() != (m.group(1), m.group(2), new, m.group(4), m.group(5),
                                     m.group(6)):
            raise TaskError(400, f"task line could not be rebuilt with category {new}")
        lines[i] = new_line
        n += 1
    return nl.join(lines), n


def sweep_done_text(text: str, today: date):
    """Stamp `| done: <today>` on completed lines without a done date and take out lines
    completed KEEP_DONE_DAYS or more days ago. Returns (text, moved lines, stamped count)."""
    lines, nl = _split(text)
    keep, moved, stamped = [], [], 0
    for line in lines:
        m = TASK_RE.match(line)
        if m and m.group(1) != " ":
            if m.group(6) is None:
                new_line = line.rstrip() + f" | done: {today.isoformat()}"
                if TASK_RE.match(new_line):
                    line = new_line
                    stamped += 1
            else:
                try:
                    age = (today - date.fromisoformat(m.group(6))).days
                except ValueError:
                    age = None
                if age is not None and age >= KEEP_DONE_DAYS:
                    moved.append(line.strip())
                    continue
        keep.append(line)
    return nl.join(keep), moved, stamped


# ---------------------------------------------------------------------------
# File helpers
# ---------------------------------------------------------------------------

def make_backup(src: Path, backups: Path, prefix: str, suffix: str, pattern) -> list:
    """Copy src into backups/ and prune that kind to the newest BACKUP_KEEP. Returns warnings."""
    warnings = []
    backups.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%dT%H%M%S%f")
    data = src.read_bytes()
    for n in range(100):
        name = f"{prefix}-{stamp}{suffix}" if n == 0 else f"{prefix}-{stamp}-{n}{suffix}"
        try:
            with open(backups / name, "xb") as f:
                f.write(data)
            break
        except FileExistsError:
            continue
    else:
        raise OSError("could not pick a free backup file name")
    ours = sorted(p for p in backups.iterdir() if p.is_file() and pattern.match(p.name))
    for old in ours[:-BACKUP_KEEP]:
        try:
            old.unlink()
        except OSError as e:
            warnings.append(f"could not delete old backup {old.name}: {e.strerror}")
    return warnings


def atomic_write(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(text.encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def append_log(log_file: Path, task: str, status: str, note: str):
    log_file.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
        "agent": "dashboard",
        "room": "Personal",
        "task": task,
        "status": status,
        "note": note,
    }
    data = (json.dumps(entry, ensure_ascii=False) + "\n").encode("utf-8")
    with open(log_file, "a+b") as f:
        f.seek(0, os.SEEK_END)
        if f.tell() > 0:
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":
                data = b"\n" + data
        f.seek(0, os.SEEK_END)
        f.write(data)


def backup_tasks(base: Path) -> list:
    f = base / TASKS_REL
    if not f.exists():
        return []
    return make_backup(f, base / BACKUPS_REL, "tasks", ".md.bak", BACKUP_RE)


def backup_rooms(base: Path) -> list:
    f = base / ROOMS_REL
    if not f.exists():
        return []
    return make_backup(f, base / ROOMS_BACKUPS_REL, "rooms", ".json.bak", ROOMS_BACKUP_RE)


def save_tasks(base: Path, text: str, warnings: list):
    warnings += backup_tasks(base)
    atomic_write(base / TASKS_REL, text)


def save_rooms(base: Path, rooms, warnings: list):
    validate_rooms_doc({"version": 1, "rooms": rooms})   # never write an invalid file
    warnings += backup_rooms(base)
    atomic_write(base / ROOMS_REL, rooms_json(rooms))


def load_staff(base: Path):
    """Return (document, error). A broken workers.json is never overwritten."""
    path = base / WORKERS_REL
    try:
        if not path.exists():
            return staff.empty(), None
        return staff.validate(json.loads(read_raw(path))), None
    except (OSError, ValueError, StaffError) as e:
        return staff.empty(), coded("workers_invalid",
                                    _short(f"{WORKERS_REL.as_posix()} is invalid: {e}", 200))


def save_staff(base: Path, doc, warnings: list):
    f = base / WORKERS_REL
    if f.exists():
        warnings += make_backup(f, base / ROOMS_BACKUPS_REL, "workers", ".json.bak",
                                WORKERS_BACKUP_RE)
    atomic_write(f, json.dumps(staff.validate(doc), ensure_ascii=False, indent=2) + "\n")


def load_checks(base: Path):
    """Return (document, error). A broken checks.json is never overwritten."""
    path = base / CHECKS_REL
    try:
        if not path.exists():
            return checks.empty(), None
        return checks.validate(json.loads(read_raw(path))), None
    except (OSError, ValueError, CheckError) as e:
        return checks.empty(), coded("checks_invalid",
                                     _short(f"{CHECKS_REL.as_posix()} is invalid: {e}", 200))


def checks_for_write(base: Path):
    doc, error = load_checks(base)
    if error:
        raise TaskError(409, error)
    return doc


def save_checks(base: Path, doc, warnings: list):
    f = base / CHECKS_REL
    if f.exists():
        warnings += make_backup(f, base / ROOMS_BACKUPS_REL, "checks", ".json.bak",
                                CHECKS_BACKUP_RE)
    atomic_write(f, json.dumps(checks.validate(doc), ensure_ascii=False, indent=2) + "\n")


def update_staff(base: Path, warnings: list, change):
    """Apply change(doc) after a task or room change that is already saved: a problem here is
    a warning, never a failure. Does nothing while workers.json is missing or broken."""
    doc, error = load_staff(base)
    if error:
        return
    new = change(doc)
    if new == doc:
        return
    try:
        save_staff(base, new, warnings)
    except OSError as e:
        warnings.append(coded("look_not_saved", f"workers.json could not be saved: {e}"))


def read_tasks(base: Path, required: bool = True) -> str:
    f = base / TASKS_REL
    if not f.exists():
        if required:
            raise TaskError(404, "tasks.md does not exist")
        return TASK_SKELETON
    return read_raw(f)


def housekeeping(base: Path, today: date) -> list:
    """Run sweep_done_text on tasks.md; moved lines are appended to archive.md first, so a
    failure never loses a line (at worst it is archived twice). Returns notices for the page."""
    f = base / TASKS_REL
    notices = []
    with WRITE_LOCK:
        try:
            if not f.exists():
                return notices
            new_text, moved, stamped = sweep_done_text(read_raw(f), today)
            if not moved and not stamped:
                return notices
            if moved:
                a = base / ARCHIVE_REL
                old = read_raw(a) if a.exists() else ARCHIVE_SKELETON
                nl = "\r\n" if "\r\n" in old else "\n"
                if old and not old.endswith(("\n", "\r")):
                    old += nl
                atomic_write(a, old + nl.join(moved) + nl)
            save_tasks(base, new_text, notices)
        except (OSError, UnicodeDecodeError) as e:
            notices.append(f"housekeeping failed: {e}")
            try:
                append_log(base / DASHBOARD_LOG_REL, "housekeeping failed", "error",
                           _short(str(e), 160))
            except OSError:
                pass
            return notices
        note = f"{len(moved)} task(s) archived, {stamped} done date(s) added"
        try:
            append_log(base / DASHBOARD_LOG_REL, "done tasks housekeeping", "success", note)
        except OSError:
            pass
    if moved:
        notices.append(coded(
            "archived", f"{len(moved)} task(s) completed {KEEP_DONE_DAYS}+ days ago moved to "
                        f"{ARCHIVE_REL.relative_to('vault').as_posix()}", count=len(moved)))
    return notices


def safe_room_dir(base: Path, slug: str) -> bool:
    """Create vault/<slug>/ (mkdir only). Returns True if it already existed."""
    check_slug(slug)
    vault_dir = base / "vault"
    vault_dir.mkdir(parents=True, exist_ok=True)
    vault = vault_dir.resolve()
    p = vault / slug
    # resolve() follows symlinks and junctions: anything that leads elsewhere is refused.
    # normcase: on Windows an existing 'School' folder is the same as 'school'.
    if p.parent != vault or os.path.normcase(p.resolve()) != os.path.normcase(p):
        raise TaskError(400, f"vault/{slug} is a link or outside vault/; refused")
    if p.exists() and not p.is_dir():
        raise TaskError(409, f"vault/{slug} exists and is not a folder")
    existed = p.is_dir()
    p.mkdir(exist_ok=True)
    return existed


# ---------------------------------------------------------------------------
# Actions. Each returns a dict: summary, note, message, detail, warnings.
# They run under WRITE_LOCK with a valid room list.
# ---------------------------------------------------------------------------

def act_task_add(base, body, rooms, today):
    text = read_tasks(base, required=False)
    known = {}
    for line in text.splitlines():
        m = TASK_RE.match(line)
        if m:
            c = nfc(m.group(3).strip())
            if not _bad_chars(c):
                known.setdefault(fold(c), c)
    known.update({fold(r["name"]): r["name"] for r in rooms})   # room spelling wins
    title, category, deadline, priority, warnings = validate_add(body, today, known)
    new_text, line = add_task_text(text, title, category, deadline, priority)
    save_tasks(base, new_text, warnings)
    slug = next((r["slug"] for r in rooms if r["name"] == category), None)
    if slug:
        keys = {staff.task_key(t["category"], t["title"])
                for t in parse_tasks(base / "vault", today, rooms) if not t["done"]}
        update_staff(base, warnings, lambda d: staff.assign(d, slug, category, title, keys))
    return {"summary": f"task added: {title}",
            "note": f"category: {category}, deadline: {deadline}, priority: {priority}",
            "message": coded("task_added", "Task added", title=title),
            "detail": line, "warnings": warnings}


def act_task_complete(base, body, rooms, today):
    line_in, m = parse_line_in(body)
    new_text, line = complete_task_text(read_tasks(base), line_in, today)
    warnings = []
    save_tasks(base, new_text, warnings)
    update_staff(base, warnings, lambda d: staff.release(d, m.group(3), m.group(2)))
    return {"summary": f"task completed: {m.group(2).strip()}",
            "note": f"category: {m.group(3).strip()}, deadline: {m.group(4)}",
            "message": coded("task_completed", "Task completed", title=m.group(2).strip()),
            "detail": line, "warnings": warnings}


def act_task_delete(base, body, rooms, today):
    line_in, m = parse_line_in(body)
    new_text, line = delete_task_text(read_tasks(base), line_in)
    warnings = []
    save_tasks(base, new_text, warnings)
    update_staff(base, warnings, lambda d: staff.release(d, m.group(3), m.group(2)))
    return {"summary": f"task deleted: {m.group(2).strip()}",
            "note": f"category: {m.group(3).strip()}, deadline: {m.group(4)}, "
                    f"priority: {m.group(5)}; backup kept",
            "message": coded("task_deleted", "Task deleted", title=m.group(2).strip()),
            "detail": line, "warnings": warnings}


def act_task_deadline(base, body, rooms, today):
    line_in, m = parse_line_in(body)
    deadline, _, warnings = parse_deadline(body.get("deadline"), today)
    new_text, line, old = deadline_task_text(read_tasks(base), line_in, deadline)
    save_tasks(base, new_text, warnings)
    return {"summary": f"task deadline changed: {m.group(2).strip()}",
            "note": f"deadline: {old} -> {deadline}",
            "message": coded("deadline_changed", "Deadline changed", title=m.group(2).strip()),
            "detail": line, "warnings": warnings}


def _room_index(rooms, slug) -> int:
    check_slug(slug)
    for i, r in enumerate(rooms):
        if r["slug"] == slug:
            return i
    raise TaskError(404, coded("room_not_found",
                               f"no room with slug {slug} (the page may be stale)"))


def warn_missing_agent(agent, warnings):
    if agent and not (AGENTS_DIR / f"{agent}.md").is_file():
        warnings.append(coded(
            "agent_missing", f"agent {agent} is not defined in .claude/agents/ yet", agent=agent))


def act_room_add(base, body, rooms, today):
    warnings = []
    name = clean_room_name(body.get("name"))
    if any(fold(r["name"]) == fold(name) for r in rooms):
        raise TaskError(409, coded("room_exists", f"a room named {name} already exists",
                                   name=name))
    slug = body.get("slug", "")
    if not isinstance(slug, str):
        raise TaskError(400, "slug must be a string")
    slug = slug.strip()
    auto = not slug
    if auto:
        slug = slugify(name)
        if not slug:
            raise TaskError(400, coded(
                "slug_invalid", "no folder name can be made from this room name; "
                                "give a slug by hand (a-z, 0-9, '-')"))
    try:
        check_slug(slug)
    except TaskError as e:
        raise TaskError(400, coded(
            "slug_invalid", f"{e.message}; give a slug by hand" if auto else str(e.message)))
    if any(r["slug"] == slug for r in rooms):
        raise TaskError(409, coded(
            "slug_taken", f"slug {slug} is already used by another room"
                          + ("; give a slug by hand" if auto else ""), slug=slug))
    agent = check_agent(body.get("agent"))
    color = check_color(body.get("color", DEFAULT_COLOR))
    if len(rooms) >= MAX_ROOMS:
        raise TaskError(409, coded("room_limit", f"at most {MAX_ROOMS} rooms", max=MAX_ROOMS))
    theme = check_theme(body.get("theme"))
    room = {"name": name, "slug": slug, "agent": agent, "color": color}
    if theme:
        room["theme"] = theme
    validate_rooms_doc({"version": 1, "rooms": rooms + [room]})
    if safe_room_dir(base, slug):
        warnings.append(coded(
            "folder_reused", f"folder vault/{slug}/ already existed and is used as is", slug=slug))
    save_rooms(base, rooms + [room], warnings)
    warn_missing_agent(agent, warnings)
    return {"summary": f"room added: {name}",
            "note": f"slug: {slug}, agent: {agent or 'none'}, color: {color}",
            "message": coded("room_added", "Room added", name=name),
            "detail": f"{name} (vault/{slug}/)", "warnings": warnings}


def act_room_rename(base, body, rooms, today):
    warnings = []
    idx = _room_index(rooms, body.get("slug"))
    old = rooms[idx]["name"]
    name = clean_room_name(body.get("name"))
    if name == old:
        raise TaskError(409, "the name did not change", log=False)
    if any(fold(r["name"]) == fold(name) for i, r in enumerate(rooms) if i != idx):
        raise TaskError(409, coded("room_exists", f"a room named {name} already exists",
                                   name=name))
    new_rooms = [dict(r) for r in rooms]
    new_rooms[idx]["name"] = name
    theme = resolve_theme(old, rooms[idx].get("theme"))
    if resolve_theme(name, rooms[idx].get("theme")) != theme:
        new_rooms[idx]["theme"] = theme   # it came from the old name: keep what the user sees
    validate_rooms_doc({"version": 1, "rooms": new_rooms})

    tasks_file = base / TASKS_REL
    text = read_raw(tasks_file) if tasks_file.exists() else None
    n = 0
    if text is not None:
        new_text, n = rename_category_text(text, old, name)
    if n:
        warnings += backup_tasks(base)
        atomic_write(tasks_file, new_text)
    try:
        save_rooms(base, new_rooms, warnings)
    except BaseException:
        if n:   # keep the two files consistent: put tasks.md back
            try:
                atomic_write(tasks_file, text)
            except OSError:
                warnings.append("tasks.md could not be restored; use the newest backup")
        raise
    keys = {staff.task_key(t["category"], t["title"])
            for t in parse_tasks(base / "vault", today, new_rooms) if not t["done"]}
    update_staff(base, warnings, lambda d: staff.rename_category(d, old, name, keys))
    return {"summary": f"room renamed: {old} -> {name}",
            "note": f"slug: {rooms[idx]['slug']}, {n} task line(s) updated",
            "message": coded("room_renamed", "Room renamed", name=name),
            "detail": f"{old} → {name} ({n} task line(s) in tasks.md updated)",
            "warnings": warnings}


def act_room_edit(base, body, rooms, today):
    warnings = []
    idx = _room_index(rooms, body.get("slug"))
    theme, color = check_theme(body.get("theme")), check_color(body.get("color"))
    new_rooms = [dict(r) for r in rooms]
    new_rooms[idx]["color"] = color
    if theme:
        new_rooms[idx]["theme"] = theme
    if "agent" in body:
        new_rooms[idx]["agent"] = check_agent(body["agent"])
    save_rooms(base, new_rooms, warnings)
    agent = new_rooms[idx]["agent"]
    if agent != rooms[idx]["agent"]:
        warn_missing_agent(agent, warnings)
    name = rooms[idx]["name"]
    return {"summary": f"room settings changed: {name}",
            "note": f"theme: {theme or 'unchanged'}, color: {color}, agent: {agent or 'none'}",
            "message": coded("room_edited", "Room settings changed", name=name),
            "detail": name, "warnings": warnings}


def act_room_delete(base, body, rooms, today):
    warnings = []
    idx = _room_index(rooms, body.get("slug"))
    room = rooms[idx]
    slug, name = room["slug"], room["name"]
    tasks = parse_tasks(base / "vault", today, rooms)
    active = [t for t in tasks if not t["done"]
              and (t["room"] == name or t["file"].startswith(slug + "/"))]
    if active:
        raise TaskError(409, coded(
            "room_has_tasks", f"room {name} has {len(active)} active task(s); "
                              "complete or delete them first", name=name, count=len(active)))
    daily = sum(c["room"] == slug for c in checks_for_write(base)["checks"])
    if daily:
        raise TaskError(409, coded(
            "room_has_checks", f"room {name} has {daily} daily check(s); delete them first",
            name=name, count=daily))
    new_rooms = [r for i, r in enumerate(rooms) if i != idx]
    save_rooms(base, new_rooms, warnings)
    update_staff(base, warnings, lambda d: staff.drop_room(d, slug))
    if (base / "vault" / slug).is_dir():
        warnings.append(coded(
            "folder_kept", f"folder vault/{slug}/ and its files were kept", slug=slug))
    return {"summary": f"room deleted: {name}",
            "note": f"slug: {slug}; folder kept",
            "message": coded("room_deleted", "Room deleted", name=name),
            "detail": name, "warnings": warnings}


def _check_fields(body):
    """Return (title, time or None, medicine) of a daily check."""
    title, time, medicine = body.get("title"), body.get("time"), body.get("medicine")
    if not isinstance(title, str) or not isinstance(time, str) or not isinstance(medicine, bool):
        raise TaskError(400, "title and time must be strings, medicine true or false")
    if time and not checks.is_time(time):
        raise TaskError(400, coded("time_invalid", "time must be HH:MM or empty"))
    return clean_title(nfc(title)), time or None, medicine


def _check_target(base, body):
    doc = checks_for_write(base)
    check = checks.find(doc, body.get("id"))
    if not check:
        raise TaskError(404, coded("check_not_found", "no such daily check (the page may be stale)"))
    return doc, check


def _check_result(code, text, title, slug, warnings):
    return {"summary": f"{text}: {title}", "note": f"room: {slug}",
            "message": coded(code, text, title=title), "detail": title, "warnings": warnings}


def _check_is_new(doc, slug, title, but=None):
    if checks.same(doc, slug, title, but):
        raise TaskError(409, coded("check_exists", f"this room already has a daily check: {title}",
                                   title=title))


def act_check_add(base, body, rooms, today):
    warnings = []
    slug = rooms[_room_index(rooms, body.get("slug"))]["slug"]
    title, time, medicine = _check_fields(body)
    doc = checks_for_write(base)
    _check_is_new(doc, slug, title)
    if len(doc["checks"]) >= checks.MAX_CHECKS:
        raise TaskError(409, coded("check_limit", f"at most {checks.MAX_CHECKS} daily checks",
                                   max=checks.MAX_CHECKS))
    save_checks(base, checks.add(doc, slug, title, time, medicine, today), warnings)
    return _check_result("check_added", "daily check added", title, slug, warnings)


def act_check_edit(base, body, rooms, today):
    warnings = []
    doc, check = _check_target(base, body)
    title, time, medicine = _check_fields(body)
    _check_is_new(doc, check["room"], title, check["id"])
    save_checks(base, checks.edit(doc, check["id"], title, time, medicine), warnings)
    return _check_result("check_saved", "daily check changed", title, check["room"], warnings)


def act_check_delete(base, body, rooms, today):
    warnings = []
    doc, check = _check_target(base, body)
    save_checks(base, checks.delete(doc, check["id"]), warnings)
    return _check_result("check_deleted", "daily check deleted", check["title"], check["room"],
                         warnings)


def act_check_answer(base, body, rooms, today):
    warnings = []
    doc, check = _check_target(base, body)
    done = body.get("done")
    if not isinstance(done, bool):
        raise TaskError(400, "done must be true or false")
    if body.get("day") != today.isoformat():      # a page left open since yesterday
        raise TaskError(409, coded("check_day_over", "the page shows another day; it is refreshed"))
    new = checks.answer(doc, check["id"], today, datetime.now().strftime("%H:%M"), done)
    if new != doc:
        save_checks(base, new, warnings)
    code, text = (("check_done", "daily check done") if done
                  else ("check_undone", "daily check open again"))
    return _check_result(code, text, check["title"], check["room"], warnings)


def act_check_look(base, body, rooms, today):
    """The character of a daily check. look null: back to the automatic one."""
    warnings = []
    doc, check = _check_target(base, body)
    look, title = body.get("look"), check["title"]
    try:
        new = checks.set_look(doc, check["id"], look)
    except StaffError as e:
        raise TaskError(400, coded("look_invalid", str(e)))
    if new != doc:
        save_checks(base, new, warnings)
    code, text = ("look_reset", "character reset") if look is None else ("look_saved", "character edited")
    return _check_result(code, text, title, check["room"], warnings)


def _look_target(base, body, rooms, today):
    """(document, category, title, room slug) of the open task a look request names."""
    category, title = body.get("category"), body.get("title")
    if not isinstance(category, str) or not isinstance(title, str):
        raise TaskError(400, "category and title must be strings")
    doc, error = load_staff(base)
    if error:
        raise TaskError(409, error)
    key = staff.task_key(category, title)
    found = [t for t in parse_tasks(base / "vault", today, rooms)
             if not t["done"] and staff.task_key(t["category"], t["title"]) == key]
    if not found:
        raise TaskError(404, coded("task_stale", "task not found (the page may be stale)"))
    name = next((t["room"] for t in found if t["room"]), None)
    if name is None:
        raise TaskError(409, coded("look_no_room", "this task has no room yet"))
    slug = next(r["slug"] for r in rooms if r["name"] == name)
    return doc, found[0]["category"], found[0]["title"], slug


def act_look_save(base, body, rooms, today):
    warnings = []
    doc, category, title, slug = _look_target(base, body, rooms, today)
    try:
        new = staff.save_look(doc, slug, category, title, body.get("look"))
    except StaffError as e:
        raise TaskError(400, coded("look_invalid", str(e)))
    save_staff(base, new, warnings)
    return {"summary": f"character edited: {title}", "note": f"room: {slug}",
            "message": coded("look_saved", "Character saved", title=title),
            "detail": title, "warnings": warnings}


def act_look_reset(base, body, rooms, today):
    warnings = []
    doc, category, title, slug = _look_target(base, body, rooms, today)
    new = staff.reset_look(doc, category, title)
    if new != doc:
        save_staff(base, new, warnings)
    return {"summary": f"character reset: {title}", "note": f"room: {slug}",
            "message": coded("look_reset", "Character reset", title=title),
            "detail": title, "warnings": warnings}


ACTIONS = {
    "task_add": ("task add", act_task_add),
    "task_complete": ("task complete", act_task_complete),
    "task_delete": ("task delete", act_task_delete),
    "task_deadline": ("task deadline change", act_task_deadline),
    "look_save": ("character edit", act_look_save),
    "look_reset": ("character reset", act_look_reset),
    "check_add": ("daily check add", act_check_add),
    "check_edit": ("daily check change", act_check_edit),
    "check_answer": ("daily check answer", act_check_answer),
    "check_look": ("daily check character", act_check_look),
    "check_delete": ("daily check delete", act_check_delete),
    "room_add": ("room add", act_room_add),
    "room_rename": ("room rename", act_room_rename),
    "room_edit": ("room settings change", act_room_edit),
    "room_delete": ("room delete", act_room_delete),
}


def _response(ok: bool, message: str, detail: str = "", warnings=()) -> dict:
    m = msg_json(message)
    return {"ok": ok, "message": m["text"], "code": m["code"], "params": m["params"],
            "detail": detail, "warnings": [msg_json(w) for w in warnings]}


def handle_write(base: Path, action: str, body: dict):
    """Run one action. Returns (http_code, response_dict). Never raises TaskError."""
    label, fn = ACTIONS[action]
    log_file = base / DASHBOARD_LOG_REL
    today = date.today()
    with WRITE_LOCK:
        try:
            rooms, rooms_error = load_rooms(base)
            if rooms_error:
                raise TaskError(409, coded("rooms_invalid",
                                           f"{rooms_error}; fix or delete it, then refresh"))
            res = fn(base, body, rooms, today)
        except TaskError as e:
            if e.log:
                try:
                    append_log(log_file, f"{label} failed", "error", _short(e.message, 160))
                except OSError:
                    pass
            return e.code, _response(False, e.message)
        except (OSError, UnicodeDecodeError) as e:
            try:
                append_log(log_file, f"{label} failed", "error", _short(f"file error: {e}", 160))
            except OSError:
                pass
            return 500, _response(False, coded("file_error", f"file error: {e}"))

        warnings = res["warnings"]
        try:
            append_log(log_file, _short(res["summary"]), "success", res["note"])
        except OSError as e:
            warnings.append(f"log line could not be written: {e.strerror}")
    return 200, _response(True, res["message"], res["detail"], warnings)


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------

ROUTES = {
    "/api/tasks/add": ("task_add", {"title", "category", "deadline", "priority"}),
    "/api/tasks/complete": ("task_complete", {"line"}),
    "/api/tasks/delete": ("task_delete", {"line"}),
    "/api/tasks/deadline": ("task_deadline", {"line", "deadline"}),
    "/api/looks/save": ("look_save", {"category", "title", "look"}),
    "/api/looks/reset": ("look_reset", {"category", "title"}),
    "/api/checks/add": ("check_add", {"slug", "title", "time", "medicine"}),
    "/api/checks/edit": ("check_edit", {"id", "title", "time", "medicine"}),
    "/api/checks/answer": ("check_answer", {"id", "day", "done"}),
    "/api/checks/look": ("check_look", {"id", "look"}),
    "/api/checks/delete": ("check_delete", {"id"}),
    "/api/rooms/add": ("room_add", {"name", "slug", "agent", "color", "theme"}),
    "/api/rooms/edit": ("room_edit", {"slug", "theme", "color", "agent"}),
    "/api/rooms/rename": ("room_rename", {"slug", "name"}),
    "/api/rooms/delete": ("room_delete", {"slug"}),
}


# The only files served besides the page itself. Never built from the request path.
_TYPES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8"}
ASSETS = {f"/web/{name}": (HERE / "web" / name, _TYPES[Path(name).suffix]) for name in (
    "api.js", "checks.js", "layout.js", "looks.js", "main.js", "movement.js", "panels.js", "scene.js",
    "sprites.js", "stamps.js", "style.css", "text.js")}


CHAT_ROUTES = {"/api/chat/send": {"text"}, "/api/chat/stop": set(), "/api/chat/clear": set()}
OTHER_ROUTES = {**CHAT_ROUTES, "/api/update": set()}


def handle_update(base: Path, updater):
    with WRITE_LOCK:
        ok = updater.install()
        try:
            append_log(base / DASHBOARD_LOG_REL, "office updated" if ok else "office update failed",
                       "success" if ok else "error", (updater.target or "")[:7])
        except OSError:
            pass
    if ok:
        return 200, _response(True, coded("update_installed", "updated; restart the office"))
    return 409, _response(False, coded("update_failed", "git could not update without overwriting a file"))


def handle_chat(base: Path, examples: bool, manager, path: str, body: dict):
    """Chat with the manager. Never holds WRITE_LOCK while Claude answers: the rest of the office
    keeps working. The log says only that a message was answered, never what was said."""
    if path == "/api/chat/stop":
        manager.stop()
        return 200, _response(True, "stopped")
    if path == "/api/chat/clear":
        manager.clear()
        return 200, _response(True, "cleared")
    try:
        text = chat.clean_text(body.get("text"))
    except ValueError as e:
        return 400, _response(False, coded("chat_text_invalid", str(e), max=chat.MAX_TEXT))
    error = None
    try:
        manager.ask(build_data(base, examples), text, clean_title)
    except ChatError as e:
        error = e
    if error and error.code in ("chat_busy", "chat_stopped"):
        return 409, _response(False, coded(error.code, str(error)))
    try:
        with WRITE_LOCK:
            append_log(base / DASHBOARD_LOG_REL, "chat with the manager", "error" if error else "success",
                       error.code if error else "answered")
    except OSError:
        pass
    if error:
        return 502, _response(False, coded(error.code, str(error)))
    return 200, _response(True, "answered")


def make_handler(base: Path, examples: bool, updater=None):
    manager = chat.Manager()
    updater = updater or update.Updater(ROOT)
    # Read once: after an update on disk the running office keeps its own page until it restarts.
    page = (HERE / "index.html").read_bytes()
    assets = {path: (file.read_bytes(), ctype) for path, (file, ctype) in ASSETS.items()}
    build = hashlib.sha256(page + b"".join(body for body, _ in assets.values())).hexdigest()[:12]

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code, body: bytes, ctype: str):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code, obj):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self._send(code, body, "application/json; charset=utf-8")

        def _hosts(self):
            port = self.server.server_address[1]
            return {f"127.0.0.1:{port}", f"localhost:{port}"}

        def do_GET(self):
            if (self.headers.get("Host") or "").lower() not in self._hosts():
                # another website's name pointing at this computer (DNS rebinding)
                return self._send(403, b"Forbidden host", "text/plain; charset=utf-8")
            # GET routes: /, the files in ASSETS and /api/data. Every other path is 404.
            path = self.path.split("?", 1)[0]
            if path == "/":
                self._send(200, page, "text/html; charset=utf-8")
            elif path in ASSETS:
                self._send(200, *assets[path])
            elif path == "/api/data":
                data = {**build_data(base, examples), "chat": manager.state(),
                        "update": updater.state(), "build": build}
                body = json.dumps(data, ensure_ascii=False).encode("utf-8")
                self._send(200, body, "application/json; charset=utf-8")
            else:
                self._not_found()

        def _request_error(self):
            """Reject anything that is not a same-origin JSON POST from this page.
            Returns (code, message) or None. Nothing is logged for these."""
            hosts = self._hosts()
            if (self.headers.get("Host") or "").lower() not in hosts:
                return 403, "forbidden host"
            if (self.headers.get("Origin") or "").lower() not in {f"http://{h}" for h in hosts}:
                return 403, "forbidden origin"
            sfs = self.headers.get("Sec-Fetch-Site")
            if sfs is not None and sfs.lower() != "same-origin":
                return 403, "forbidden cross-site request"
            ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if ctype != "application/json":
                return 415, "Content-Type must be application/json"
            if self.headers.get("Transfer-Encoding"):
                return 400, "chunked bodies are not accepted"
            return None

        def _refuse(self, err):
            """Answer a rejected POST. Its body is read first (up to a limit): closing a
            connection with unread data makes Windows drop it before the answer arrives."""
            self.close_connection = True
            try:
                left = min(int(self.headers.get("Content-Length") or 0), 16 * MAX_BODY)
                self.connection.settimeout(2)
                if left > 0 and not self._body_read:
                    self.rfile.read(left)
            except (ValueError, OSError):
                pass
            self._json(err[0], _response(False, err[1]))

        def _read_body(self, fields):
            try:
                length = int(self.headers.get("Content-Length", ""))
            except ValueError:
                return None, (411, "Content-Length required")
            if length <= 0 or length > MAX_BODY:
                return None, (413, f"body must be 1-{MAX_BODY} bytes")
            raw = self.rfile.read(length)
            self._body_read = True
            try:
                body = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                return None, (400, "body is not valid JSON")
            if not isinstance(body, dict):
                return None, (400, "body must be a JSON object")
            unknown = set(body) - fields
            if unknown:
                return None, (400, f"unknown field(s): {', '.join(sorted(unknown))[:80]}")
            return body, None

        def do_POST(self):
            path = self.path.split("?", 1)[0]
            if path not in ROUTES and path not in OTHER_ROUTES:
                return self._not_found()
            action, fields = ROUTES.get(path) or (None, OTHER_ROUTES[path])
            self._body_read = False
            err = self._request_error()
            if err:
                return self._refuse(err)
            body, err = self._read_body(fields)
            if err:
                return self._refuse(err)
            if action:
                code, resp = handle_write(base, action, body)
            elif path == "/api/update":
                code, resp = handle_update(base, updater)
            else:
                code, resp = handle_chat(base, examples, manager, path, body)
            self._json(code, resp)

        def _not_found(self):
            self._send(404, b"Not found", "text/plain; charset=utf-8")

        # Every other method is answered with 404 (no 501, no CORS preflight).
        do_HEAD = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = _not_found

        def log_message(self, fmt, *args):
            pass  # keep the console quiet

    return Handler


class OfficeServer(ThreadingHTTPServer):
    # On Windows this option would let a second office open on the same port, and the browser
    # would then talk to either of them.
    allow_reuse_address = os.name != "nt"


def main():
    ap = argparse.ArgumentParser(description="Agent Office local dashboard")
    ap.add_argument("--examples", action="store_true", help="use fake data from examples/")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-update-check", action="store_true",
                    help="do not ask GitHub whether there is a new version")
    args = ap.parse_args()
    updater = update.Updater(ROOT)
    base = ROOT / "examples" if args.examples else ROOT
    try:
        server = OfficeServer(("127.0.0.1", args.port), make_handler(base, args.examples, updater))
    except OSError as e:
        raise SystemExit(f"Could not open http://127.0.0.1:{args.port} ({e.strerror}). Is the office "
                         "already running? Close it first (Ctrl+C in its window) or use --port.")
    mode = "EXAMPLES (fake data)" if args.examples else "REAL data"
    print(f"Agent Office dashboard [{mode}] -> http://127.0.0.1:{args.port}  (Ctrl+C to stop)")
    print(f"Rooms: {base / ROOMS_REL} (created from rooms.default.json if missing)")
    print(f"Writes only rooms.json, workers.json, checks.json, {base / TASKS_REL} (+ backups), {base / ARCHIVE_REL}, "
          f"new room folders and {base / DASHBOARD_LOG_REL}")
    if not args.no_update_check:
        updater.watch()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
