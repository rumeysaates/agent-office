"""Windows toast for open daily checks (vault/checks.json) and for overdue and soon-due tasks
in vault/personal/tasks.md.

Usage:
    python dashboard/notify.py              # real data
    python dashboard/notify.py --examples   # examples/vault/personal/tasks.md
    python dashboard/notify.py --dry-run    # print the toast text instead of showing it
    python dashboard/notify.py --days 5     # "due soon" window (default 3)

Python standard library + Windows PowerShell only. Reads two files, writes nothing.
If no check is open and no task is overdue or due soon, it shows nothing and exits 0.
"""

import argparse
import base64
import os
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from xml.sax.saxutils import escape

import checks
from serve import ROOT, TASK_RE, TASKS_REL, load_checks

MAX_LINES = 4
# PowerShell's own registered AppUserModelID: toasts work without registering an app.
APP_ID = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"

PS_TEMPLATE = r"""
$ErrorActionPreference = 'Stop'
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
$toastXml = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('__XML_B64__'))
$doc = New-Object Windows.Data.Xml.Dom.XmlDocument
$doc.LoadXml($toastXml)
$toast = New-Object Windows.UI.Notifications.ToastNotification $doc
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('__APP_ID__').Show($toast)
"""


def due_tasks(text: str, today: date, days: int):
    """Open tasks that are overdue or due within `days` days: [(days_left, title)]."""
    overdue, soon = [], []
    for line in text.splitlines():
        m = TASK_RE.match(line)
        if not m or m.group(1) != " " or m.group(4) == "none":
            continue
        try:
            left = (date.fromisoformat(m.group(4)) - today).days
        except ValueError:
            continue
        if left < 0:
            overdue.append((left, m.group(2).strip()))
        elif left <= days:
            soon.append((left, m.group(2).strip()))
    overdue.sort()
    soon.sort()
    return overdue, soon


def when(left: int) -> str:
    if left < 0:
        return f"{-left}d overdue"
    if left == 0:
        return "today"
    if left == 1:
        return "tomorrow"
    return f"in {left}d"


def build_message(overdue, soon, daily=()):
    head = []
    if daily:
        head.append(f"{len(daily)} daily check{'s' if len(daily) > 1 else ''}")
    if overdue:
        head.append(f"{len(overdue)} overdue")
    if soon:
        head.append(f"{len(soon)} due soon")
    title = "Agent Office: " + ", ".join(head)
    items = [f"{t} (daily check)" for t in daily] + [f"{t} ({when(d)})" for d, t in overdue + soon]
    lines = items[:MAX_LINES]
    if len(items) > MAX_LINES:
        lines.append(f"+{len(items) - MAX_LINES} more")
    return title, lines


def show_toast(title: str, lines) -> int:
    xml = ("<toast><visual><binding template=\"ToastGeneric\">"
           f"<text>{escape(title)}</text>"
           f"<text>{escape(chr(10).join(lines))}</text>"
           "</binding></visual></toast>")
    xml_b64 = base64.b64encode(xml.encode("utf-8")).decode("ascii")
    # Task titles travel only inside base64 data, never as PowerShell code.
    script = PS_TEMPLATE.replace("__XML_B64__", xml_b64).replace("__APP_ID__", APP_ID)
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    try:
        r = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
             "-EncodedCommand", encoded],
            capture_output=True, text=True, timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"notify: could not run PowerShell: {e}", file=sys.stderr)
        return 1
    if r.returncode != 0:
        print(f"notify: PowerShell failed: {r.stderr.strip()[:500]}", file=sys.stderr)
        return 1
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Toast for overdue / soon-due tasks")
    ap.add_argument("--examples", action="store_true", help="use examples/ fake data")
    ap.add_argument("--dry-run", action="store_true", help="print instead of showing a toast")
    ap.add_argument("--days", type=int, default=3, help="due-soon window in days (default 3)")
    args = ap.parse_args()

    base = ROOT / "examples" if args.examples else ROOT
    tasks_file = base / TASKS_REL
    try:
        text = tasks_file.read_text(encoding="utf-8")
    except FileNotFoundError:
        text = ""
    except (OSError, UnicodeDecodeError) as e:
        print(f"notify: cannot read {tasks_file}: {e}", file=sys.stderr)
        return 1

    overdue, soon = due_tasks(text, date.today(), args.days)
    doc, error = load_checks(base)
    if error:
        print(f"notify: {error}", file=sys.stderr)
    now = datetime.now()
    daily = checks.pending(doc, now.date(), now.strftime("%H:%M"))
    if not overdue and not soon and not daily:
        return 0
    title, lines = build_message(overdue, soon, daily)
    if args.dry_run or os.name != "nt":
        print(title)
        for line in lines:
            print("  " + line)
        return 0
    return show_toast(title, lines)


if __name__ == "__main__":
    sys.exit(main())
