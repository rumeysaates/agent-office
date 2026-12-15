"""Rules for vault/workers.json: the edited characters ("staff") of each room.

A character joins the staff of its room when the user edits it. It holds one task at a time;
when that task is gone it is free, and the next task added in that room gets it. Everything
here is pure: each function takes a document and returns a new one. serve.py reads and writes.

    {"version": 1,
     "staff": [{"id": "s1", "room": "<room folder>", "look": {...}}],
     "held":  [{"category": "...", "title": "...", "staff": "s1"}]}
"""

import copy
import re
import unicodedata

# Number of choices for each part of a look (the palettes are in dashboard/web/looks.js).
LOOK_SIZES = {"hair": 5, "hairColor": 9, "eyes": 5, "outfit": 7, "outfitColor": 9, "skin": 6}
ID_RE = re.compile(r"s([1-9]\d{0,8})")

# Case-insensitive comparison that also treats I/İ/ı/i as the same letter.
FOLD_TR = str.maketrans({"İ": "i", "ı": "i"})


def nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def fold(s: str) -> str:
    return nfc(s).translate(FOLD_TR).casefold()


class StaffError(Exception):
    pass


def empty() -> dict:
    return {"version": 1, "staff": [], "held": []}


def task_key(category: str, title: str) -> tuple:
    """Same comparison as the duplicate-task rule: one active task per category and title."""
    return fold(category.strip()), title.strip().casefold()


def check_look(look) -> dict:
    if not isinstance(look, dict) or set(look) != set(LOOK_SIZES):
        raise StaffError(f"look must have exactly: {', '.join(LOOK_SIZES)}")
    for part, size in LOOK_SIZES.items():
        v = look[part]
        if part == "outfitColor" and v is None:   # None: the color of the room
            continue
        if type(v) is not int or not 0 <= v < size:
            raise StaffError(f"{part} must be a whole number from 0 to {size - 1}")
    return {part: look[part] for part in LOOK_SIZES}


def validate(doc) -> dict:
    if not isinstance(doc, dict) or doc.get("version") != 1:
        raise StaffError("must be a JSON object with version 1")
    staff, held = doc.get("staff"), doc.get("held")
    if not isinstance(staff, list) or not isinstance(held, list):
        raise StaffError("must have 'staff' and 'held' lists")
    out, ids = empty(), set()
    for s in staff:
        if (not isinstance(s, dict) or not isinstance(s.get("id"), str)
                or not ID_RE.fullmatch(s["id"]) or s["id"] in ids
                or not isinstance(s.get("room"), str)):
            raise StaffError("invalid or repeated staff entry")
        ids.add(s["id"])
        out["staff"].append({"id": s["id"], "room": s["room"], "look": check_look(s.get("look"))})
    for h in held:
        if (not isinstance(h, dict) or not isinstance(h.get("staff"), str) or h["staff"] not in ids
                or not isinstance(h.get("category"), str) or not isinstance(h.get("title"), str)):
            raise StaffError("invalid held entry")
        out["held"].append({k: h[k] for k in ("category", "title", "staff")})
    return out


def _hold(doc, category, title):
    key = task_key(category, title)
    return next((h for h in doc["held"] if task_key(h["category"], h["title"]) == key), None)


def _member(doc, staff_id):
    return next((s for s in doc["staff"] if s["id"] == staff_id), None)


def look_of(doc, category: str, title: str):
    h = _hold(doc, category, title)
    return dict(_member(doc, h["staff"])["look"]) if h else None


def save_look(doc, room: str, category: str, title: str, look) -> dict:
    look, doc = check_look(look), copy.deepcopy(doc)
    h = _hold(doc, category, title)
    if h:
        _member(doc, h["staff"]).update(look=look, room=room)
        return doc
    n = max((int(ID_RE.fullmatch(s["id"]).group(1)) for s in doc["staff"]), default=0) + 1
    doc["staff"].append({"id": f"s{n}", "room": room, "look": look})
    doc["held"].append({"category": category, "title": title, "staff": f"s{n}"})
    return doc


def release(doc, category: str, title: str) -> dict:
    doc = copy.deepcopy(doc)
    h = _hold(doc, category, title)
    if h:
        doc["held"].remove(h)
    return doc


def reset_look(doc, category: str, title: str) -> dict:
    h = _hold(doc, category, title)
    doc = release(doc, category, title)
    if h:
        doc["staff"].remove(_member(doc, h["staff"]))
    return doc


def assign(doc, room: str, category: str, title: str, open_keys: set) -> dict:
    """Give a new task to the first free staff member of its room, if there is one."""
    doc = copy.deepcopy(doc)
    new = task_key(category, title)
    doc["held"] = [h for h in doc["held"]
                   if task_key(h["category"], h["title"]) in open_keys - {new}]
    busy = {h["staff"] for h in doc["held"]}
    free = next((s for s in doc["staff"] if s["room"] == room and s["id"] not in busy), None)
    if free:
        doc["held"].append({"category": category, "title": title, "staff": free["id"]})
    return doc


def rename_category(doc, old: str, new: str, open_keys: set = frozenset()) -> dict:
    """open_keys: the open tasks after the rename. Tasks in an agent's own file keep the old
    category, so a hold on one of those keeps it too."""
    doc = copy.deepcopy(doc)
    for h in doc["held"]:
        if fold(h["category"]) == fold(old):
            before, after = task_key(old, h["title"]), task_key(new, h["title"])
            if after in open_keys or before not in open_keys:
                h["category"] = new
    return doc


def drop_room(doc, room: str) -> dict:
    doc = copy.deepcopy(doc)
    doc["staff"] = [s for s in doc["staff"] if s["room"] != room]
    ids = {s["id"] for s in doc["staff"]}
    doc["held"] = [h for h in doc["held"] if h["staff"] in ids]
    return doc
