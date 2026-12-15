# Agent Office

A personal **Claude Code subagent** office that manages different areas of my life. Each agent works in a "room"; a **General Manager** agent coordinates them all. Agents do not run continuously; they are called only on demand.

## Rooms
You create the rooms yourself in the dashboard. The general agents below work in the rooms School, Language, Research, Personal and General Manager.

> **Health:** this project gives no health advice and is not a medical device. It only keeps track of what you write, and it cannot remind you while the computer is off or the page is closed, so it does not replace a phone alarm for vital medicine. For any question about your health, ask a health professional. In an emergency, call your local emergency number.

## Folder structure
```
.claude/agents/   Subagent definitions
templates/        New agent template
vault/            Agent outputs (Markdown, Obsidian compatible)
logs/             Agent logs (JSON Lines)
examples/         Fake sample data
dashboard/        Local dashboard (+ task add/complete) and Windows notifications
CLAUDE.md         Project rules (all agents follow)
```

## Agents
| Agent | What it does |
|---|---|
| `task-assistant` | adds, lists and completes tasks; "what should I do today?" |
| `school-assistant` | missing topics, practice questions, hints |
| `research-scout` | new papers and news on your topics |
| `language-coach` | any language you choose: videos, podcasts and articles for your level, study log |
| `general-manager` | overview of all rooms and agents |

**Your own agents:** copy `templates/agent-template.md` to `.claude/agents/<name>.md` and fill it in. It appears in the dashboard's agent list. It is private: git ignores every agent except the five above, so back it up yourself.

Agents run only when you ask (e.g. "genel durum ne?" → `general-manager`).

## Dashboard
```
python dashboard/serve.py             # real data → http://127.0.0.1:8765
python dashboard/serve.py --examples  # fake sample data
```
Python 3 standard library only, no install. It binds to 127.0.0.1 and reads `vault/` and `logs/`. Only two things use the internet: the [chat](#chat-and-claude) and the [check for a new version](#updating).

### The office
The page is one pixel-art office, seen from above, with **virtual workers**. It starts empty and grows with you.
- **Rooms:** click an empty plot ("+ Open room") and pick a ready-made room (School, Work, Health, Sports, Personal, Research, Project) or your own name, theme and color. Click a room's sign to rename it, change its theme, color or agent, or delete it. A room with open tasks cannot be deleted, and its folder is always kept.
- **Workers:** each open task of a room is one worker at a desk. Add a task at the bottom and a worker walks in; click a worker to complete, reschedule or delete the task. A finished worker walks out with a check mark. Red "!" = overdue, yellow clock = due today or tomorrow. A room shows up to 12 workers, its sign counts the rest.
- **Characters:** "Appearance" on a worker's card changes hair, eye color, outfit, colors and skin tone. An edited character stays in its room and comes back with the next task you add there.
- **Daily checks:** in a room's panel, "Add a daily check" adds something you do every day, with a time if you like ("Vitamin, 09:00"). It gets its own worker, who sits at a desk in that room every day: a clock over the head means it is waiting for you, a green tick means you marked it today. Click the worker to answer or to change how it looks. When the time comes, a bar above the office asks "Did you take it?" (or "Did you do it?"). "Not yet" asks again after 15 minutes; a check without a time asks each time you open the page. The next day it is open again. Click its name for the last 7 days and a 30-day count. An empty day means "not marked", not "not done". It asks only while the page is open.
- **Chat with the manager:** click the manager and write, for example "What should I do first today?" The manager knows your rooms, open and recently done tasks and daily checks. If you ask for a change, it shows a button ("Add: ..."); nothing changes until you click it. See [Chat and Claude](#chat-and-claude).
- **Manager:** click the manager, or "Overview", for every room's open tasks, the tasks done in the last 7 days, and tasks whose category has no room yet. 7 days after completion a task moves to `vault/personal/archive.md`.
- **Language:** Turkish or English; the first choice follows the browser.
- Everything in the picture is also in the Overview panel, so it works with the keyboard alone. With "reduce motion" set in the system, nobody walks.

**Health:** the office and its agents give no health advice. They only keep track of what you write (for example "take my vitamin"). Opening a health room, or any room, task or daily check that has health words in its name or is marked as a medicine, shows a note saying so, and that the office is no replacement for a phone alarm. The same note opens on every start and from the **i** button.

The workers show your tasks. They do not do them: no agent is started from this page.

### Chat and Claude
Only the chat uses Claude. Tasks, rooms, characters and daily checks work without it, also when your usage limit is reached.
- It needs [Claude Code](https://claude.com/claude-code) on your computer, signed in with **your own** account, and counts toward your own usage. One message at a time; a Stop button ends an answer.
- Each message sends Claude what you wrote, the last turns of the chat and a summary of the office (room names, task titles and dates, daily checks).
- Claude is started without any tools: it cannot open files, run commands or use the web, and it ignores your Claude settings and plugins.
- The chat is kept in memory only and is gone when you close the office. The log says that a message was answered, not what was said.

Tasks are saved in `vault/personal/tasks.md` with the room name as category, following the `task-assistant` rules: invalid dates and duplicate active tasks are rejected, an empty priority is estimated from the deadline (≤7 days high, ≤14 medium, else low), and a completed line becomes `- [x] ... | done: YYYY-MM-DD`. Tasks in other rooms' files (written by agents) are shown as workers too, but only their agent changes them. Line endings (CRLF/LF) are kept.

The dashboard writes **only** these files (under `examples/` with `--examples`):
| File | When |
|---|---|
| `vault/rooms.json` | first start (from `rooms.default.json`, empty) and room add / edit / rename / delete |
| `vault/backups/rooms-<timestamp>.json.bak` | a copy before every `rooms.json` change; newest 20 kept |
| `vault/workers.json` | edited characters: first saved look, then kept in step with tasks and rooms |
| `vault/backups/workers-<timestamp>.json.bak` | a copy before every `workers.json` change; newest 20 kept |
| `vault/checks.json` | daily checks, their answers and characters: add / edit / answer / look / delete |
| `vault/backups/checks-<timestamp>.json.bak` | a copy before every `checks.json` change; newest 20 kept |
| `vault/<folder>/` | created empty when a room is added |
| `vault/personal/tasks.md` | task add / complete / delete / deadline, room rename (category), done-date housekeeping |
| `vault/personal/archive.md` | tasks completed 7+ days ago |
| `vault/personal/backups/tasks-<timestamp>.md.bak` | a copy before every `tasks.md` write; newest 20 kept |
| `logs/dashboard.jsonl` | one line per write (`"agent": "dashboard"`, `"room": "Personal"`) |

Undo a change: copy the newest `.md.bak` / `.json.bak` back over the file.

Routes: `GET /`, `GET /web/<page file>` (fixed list), `GET /api/data`, `POST /api/tasks/{add,complete,delete,deadline}`, `POST /api/rooms/{add,edit,rename,delete}`, `POST /api/looks/{save,reset}`, `POST /api/checks/{add,edit,answer,look,delete}`, `POST /api/chat/{send,stop,clear}`, `POST /api/update`. Everything else returns 404.
POSTs are accepted only from the dashboard page itself: `Host` must be `127.0.0.1:<port>`/`localhost:<port>`, `Origin` must be the same address, `Content-Type` must be `application/json` and the body at most 4 KB. Requests from other websites are rejected with 403/415 and leave no trace in the files or the log.

### Updating
When there is a new version, a green bar appears above the office. Nothing is installed until you click **Update**; then close the office and start it again. Git refuses the update if it would overwrite a program file you edited or a file of your own. If you downloaded a ZIP, the bar has a download link instead.

To know this, the office asks GitHub for the newest version when it starts and twice a day. It sends nothing about you or your tasks. Turn it off with `python dashboard/serve.py --no-update-check`.

By hand: in the project folder run `git pull`, then start the office again. Your `vault/`, `logs/` and own agents are not in git, so they stay as they are. (Downloaded as a ZIP? Download the new one and copy your `vault/`, `logs/` and own agents into it.)

### Tests
```
python -m unittest discover -s tests       # server
node --test "tests/web/*.test.js"          # page logic (needs Node.js; only for development)
```
The tests use temporary folders and never touch `vault/` or `logs/`.

## Notifications (Windows)
`dashboard/notify.py` shows a Windows toast listing open daily checks (no time set, or the time has passed), **overdue** tasks and tasks **due within 3 days** from `vault/personal/tasks.md`. If there are none, it shows nothing. Standard library + built-in Windows PowerShell; it writes no files.
```
python dashboard/notify.py              # show the toast (real data)
python dashboard/notify.py --dry-run    # print the text instead
python dashboard/notify.py --examples   # use examples/ fake data
python dashboard/notify.py --days 5     # wider "due soon" window
```

### Run it every morning at 09:00 and at sign-in
Run this once yourself in PowerShell from the repo folder (if you get "Access denied", use an administrator PowerShell):
```powershell
$py = (Get-Command pythonw).Source
$script = (Resolve-Path .\dashboard\notify.py).Path
$action = New-ScheduledTaskAction -Execute $py -Argument "`"$script`""
$triggers = @(
  (New-ScheduledTaskTrigger -Daily -At 09:00),
  (New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME)
)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 2)
Register-ScheduledTask -TaskName "AgentOffice-Notify" -Action $action -Trigger $triggers -Settings $settings
```
- `pythonw` runs without a console window. `-StartWhenAvailable` runs a missed 09:00 check once the PC is on.
- Test it now: `Start-ScheduledTask -TaskName "AgentOffice-Notify"`
- Remove it: `Unregister-ScheduledTask -TaskName "AgentOffice-Notify" -Confirm:$false`

## Real data vs sample data
- `vault/` and `logs/` contain **personal data** and are kept out of the repo via `.gitignore` (only the `.gitkeep` files are committed).
- `examples/` contains **fake data** in the same format; it is used to document the formats and to develop the dashboard.

## Roadmap
- [x] Skeleton
- [x] Room agents
- [x] General Manager agent
- [x] Web dashboard (rooms view)
- [x] Dashboard: add / complete personal tasks
- [x] Windows notifications for overdue / soon-due tasks
- [x] Pixel office with characters
- [x] Daily checks
- [x] Chat with the manager in the page
- [ ] Workers that do a task on request, checked by the manager
- [ ] Weekly routines (papers, AI news)
