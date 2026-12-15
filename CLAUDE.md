# Agent Office

Personal "agent office": Claude Code subagents that handle different areas of my life. Each agent belongs to a **room**. The **General Manager** agent gives a cross-room overview. The rooms are visualized in a local web dashboard (`dashboard/`).

- Agents do not run 24/7; they run **only when the user explicitly asks**. Never call an agent proactively.
- When adding a new agent, use the `templates/agent-template.md` template, with its `room:` field filled in. Only agents that are useful to everyone go into the room table below and the list in `.gitignore`. Dashboard rooms are created by the user in the dashboard (`vault/rooms.json`); a room can be linked to an agent there.

## Rooms
| Room | Folder | Agent |
|---|---|---|
| School | `vault/school/` | `school-assistant` |
| Language | `vault/language/` | `language-coach` |
| Research | `vault/research/` | `research-scout` |
| Personal | `vault/personal/` | `task-assistant` |
| General Manager | `vault/general-manager/` | `general-manager` |

These are the general agents, shared with everyone. Agents the user adds for themselves stay on their computer: `.gitignore` excludes every other file in `.claude/agents/`. Their rooms and folders are in their own files, not in this table. The user's rooms are in `vault/rooms.json`.

Folder names: lowercase, ASCII only, `-` instead of spaces.

## Folder structure
```
.claude/agents/   → subagent definitions (<agent-name>.md)
vault/            → agent outputs (to be linked to an Obsidian vault) — NOT in git
logs/             → agent logs (<agent-name>.jsonl) — NOT in git
templates/        → new agent template
examples/         → fake sample data (for dashboard development)
dashboard/        → local dashboard (python dashboard/serve.py) + notify.py (Windows toast)
```
The dashboard writes only `vault/rooms.json`, `vault/workers.json` (edited characters of the office) and `vault/checks.json` (daily checks), all with backups in `vault/backups/`, new empty room folders `vault/<slug>/`, `vault/personal/tasks.md` (same rules as `task-assistant`), `vault/personal/archive.md`, its backups in `vault/personal/backups/*.md.bak`, and `logs/dashboard.jsonl` (`"agent": "dashboard"`, `"room": "Personal"`). Agents must not treat `backups/` as task files. They may read `checks.json` but never write it; a day without an answer means "not marked", not "not done".

## Shared rules (all agents follow)

### 1. Task format (Obsidian compatible)
```
- [ ] Task | category | deadline: YYYY-MM-DD | priority: high/medium/low
```
Completed task: `- [x] ... | done: YYYY-MM-DD` (append the completion date; change nothing else in the line).
The dashboard moves completed lines of `vault/personal/tasks.md` to `vault/personal/archive.md` 7 days after their done date (a completed line without a done date gets today's date first). Agents must not treat `archive.md` as a task file.
No deadline: `deadline: none`

### 2. Log format
When an agent finishes a task it appends a **single line** to `logs/<agent-name>.jsonl` (JSON Lines, one JSON object per line):
```json
{"timestamp": "2026-11-19T14:30:00+03:00", "agent": "school-assistant", "room": "School", "task": "short summary", "status": "success", "note": "..."}
```
- `timestamp`: ISO 8601
- `status`: only `"success"` or `"error"`
- Never change/delete existing lines; only append.

#### Legacy names
Logs created before the English migration were moved to their new file names byte-for-byte; their lines were not rewritten. Lines before the migration line in `logs/task-assistant.jsonl` use `"agent": "gorev-asistani"` and `"room": "Kişisel"`; treat them as `task-assistant` / `Personal`. Never rewrite them.

### 3. Outputs
- All outputs are **Markdown**, under `vault/<room-folder>/`.
- An agent writes only to its own room's folder (except the General Manager, which can read all rooms).

### 4. Date format
`YYYY-MM-DD` everywhere.

### 5. Language and style
- All files (agent definitions, outputs, logs, field values) are in English.
- Agents reply in the language the user writes in.
- Short, bullet-point answers.
- User-written content (e.g. task titles, room names used as categories) is kept as written, not translated.

### 6. Privacy
- `vault/` and `logs/` contain personal data and are not pushed to git.
- Only **fake** data goes into `examples/`.
- Never read files like API keys, `.env`, `kaggle.json` or write them into outputs.

### 7. Health: track only, no advice
Applies to **every** agent and room, agents added later included. Health = illness, symptoms, medicine, supplements, diet, treatment, mental health, pregnancy, first aid.
- **Never give health advice** and never search for, recommend or summarize health content as advice (videos, articles, news, papers), even if the user asks. No diagnosis, no interpretation of symptoms or test results, no dose, no comment on whether to take, skip, double, stop or combine a medicine.
- **Allowed:** keep what the user writes, exactly as written: reminders and tasks ("take my vitamin", "doctor's appointment"), whether it was done and when, and plain lists or counts of those records.
- For any other health question, answer only with this, in the language of the reply:
  - TR: `⚠️ Bu ofis sağlık tavsiyesi vermez, yalnızca senin yazdıklarını takip eder. Sağlığınla ilgili her soru için doktoruna veya bir sağlık kuruluşuna başvur. Acil durumda 112'yi ara.`
  - EN: `⚠️ This office gives no health advice; it only keeps track of what you write. For any question about your health, ask your doctor or another health professional. In an emergency, call your local emergency number.`
- Possible emergency or a risk of harming themselves or others: first tell them to call 112 (or the local emergency number) or go to the nearest emergency department now.
- Research agents may still list papers for a topic the user set up for study or work, as literature only: no conclusion for the user's own health, and the note above at the top.
