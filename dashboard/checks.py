"""Rules for vault/checks.json: things the user does every day, such as taking a medicine.

A check is open every day until the user says it is done; the next day it is open again and the
old answers stay. It only records. It gives no advice, and a day without an answer means "not
marked", not "not done". Everything here is pure, like staff.py. serve.py reads and writes.

    {"version": 1, "next": 2,
     "checks": [{"id": "c1", "room": "<room folder>", "title": "...", "time": "09:00" or null,
                 "medicine": true, "created": "YYYY-MM-DD", "answers": {"YYYY-MM-DD": "HH:MM"},
                 "look": {...}}]}          (only when the user edited its character, see staff.py)
"""

import copy
import re
import unicodedata
from datetime import date, timedelta

from staff import StaffError, check_look, fold

MAX_CHECKS = 50
MAX_TITLE = 120
WEEK, MONTH = 7, 30              # days shown one by one, and days counted
ID_RE = re.compile(r"c([1-9]\d{0,8})")
TIME_RE = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d")


class CheckError(Exception):
    pass


def empty() -> dict:
    return {"version": 1, "next": 1, "checks": []}


def is_time(v) -> bool:
    return isinstance(v, str) and bool(TIME_RE.fullmatch(v))


def is_day(v) -> bool:
    try:
        return isinstance(v, str) and date.fromisoformat(v).isoformat() == v
    except ValueError:
        return False


def _valid_look(look) -> bool:
    try:
        return look is None or bool(check_look(look))
    except StaffError:
        return False


def _valid(c) -> bool:
    return (isinstance(c, dict) and _valid_look(c.get("look")) and isinstance(c.get("id"), str) and bool(ID_RE.fullmatch(c["id"]))
            and isinstance(c.get("room"), str)
            and isinstance(c.get("title"), str) and 0 < len(c["title"].strip()) <= MAX_TITLE
            and not any(unicodedata.category(x) in ("Cc", "Zl", "Zp") for x in c["title"])
            and (c.get("time") is None or is_time(c["time"]))
            and isinstance(c.get("medicine"), bool) and is_day(c.get("created"))
            and isinstance(c.get("answers"), dict)
            and all(is_day(d) and is_time(t) for d, t in c["answers"].items()))


def validate(doc) -> dict:
    if not isinstance(doc, dict) or doc.get("version") != 1 or not isinstance(doc.get("checks"), list):
        raise CheckError("must be a JSON object with version 1 and a 'checks' list")
    top = 0
    ids = set()
    for c in doc["checks"]:
        if not _valid(c) or c["id"] in ids:
            raise CheckError("invalid or repeated check")
        ids.add(c["id"])
        top = max(top, int(ID_RE.fullmatch(c["id"]).group(1)))
    if type(doc.get("next")) is not int or doc["next"] <= top:
        raise CheckError("'next' must be a number above every id")
    return doc


def find(doc, check_id):
    return next((c for c in doc["checks"] if c["id"] == check_id), None)


def same(doc, room: str, title: str, but=None):
    """Another check with this title in this room."""
    return next((c for c in doc["checks"] if c["id"] != but and c["room"] == room
                 and fold(c["title"]) == fold(title)), None)


def add(doc, room: str, title: str, time, medicine: bool, today: date) -> dict:
    doc = copy.deepcopy(doc)
    doc["checks"].append({"id": f"c{doc['next']}", "room": room, "title": title, "time": time,
                          "medicine": medicine, "created": today.isoformat(), "answers": {}})
    doc["next"] += 1                 # ids are never used again: an old page cannot hit a new check
    return doc


def edit(doc, check_id: str, title: str, time, medicine: bool) -> dict:
    doc = copy.deepcopy(doc)
    find(doc, check_id).update(title=title, time=time, medicine=medicine)
    return doc


def set_look(doc, check_id: str, look) -> dict:
    """look None: back to the automatic one."""
    doc = copy.deepcopy(doc)
    check = find(doc, check_id)
    check.pop("look", None)
    if look is not None:
        check["look"] = check_look(look)
    return doc


def delete(doc, check_id: str) -> dict:
    doc = copy.deepcopy(doc)
    doc["checks"] = [c for c in doc["checks"] if c["id"] != check_id]
    return doc


def answer(doc, check_id: str, day: date, now: str, done: bool) -> dict:
    """A second "yes" on the same day keeps the first time. "Not done" removes the answer."""
    doc = copy.deepcopy(doc)
    answers = find(doc, check_id)["answers"]
    if done:
        answers.setdefault(day.isoformat(), now)
    else:
        answers.pop(day.isoformat(), None)
    return doc


def view(check: dict, today: date) -> dict:
    """What the page shows: today's answer, the last days one by one, and a plain count."""
    days = [today - timedelta(days=n) for n in range(MONTH)]
    days = [d.isoformat() for d in days if d == today or d.isoformat() >= check["created"]]
    answers = check["answers"]
    return {"id": check["id"], "slug": check["room"], "title": check["title"],
            "time": check["time"], "medicine": check["medicine"],
            "look": check.get("look"), "done": answers.get(today.isoformat()),
            "week": [{"date": d, "at": answers.get(d)} for d in reversed(days[:WEEK])],
            "count": sum(d in answers for d in days), "days": len(days)}


def pending(doc, today: date, now: str) -> list:
    """Titles that are not done today and whose time has come."""
    return [c["title"] for c in doc["checks"]
            if today.isoformat() not in c["answers"] and (c["time"] or "") <= now]
