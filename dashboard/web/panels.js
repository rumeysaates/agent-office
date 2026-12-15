// Everything the user can do, as ordinary forms and buttons in one side panel.
// User-written text only ever goes through textContent (see h()).
import { SKIN, HAIR, EYES, CLOTH, HAIRSTYLES, OUTFITS, autoLook, randomLook } from "./looks.js";
import { sprite, SPRITE_W, SPRITE_H, makeCanvas } from "./sprites.js";
import { t, whenText } from "./text.js";

export const THEMES = ["school", "work", "health", "sports", "living", "lab", "workshop", "plain"];
const READY = [["school", "#4f7fd9"], ["work", "#5b6784"], ["health", "#c9485b"], ["sports", "#e2703a"],
               ["living", "#3f9d6b"], ["lab", "#8a63c9"], ["workshop", "#c9922f"]];
const OWN_COLORS = ["#2f9aa8", "#b04f93", "#6c9a3a", "#c4524a", "#3d8fc2", "#8d6a4a"];

// Same letters as fold() in staff.py.
export const fold = (s) => s.normalize("NFC").replace(/[İı]/g, "i").toLowerCase();

// Health is recognized by words, because a room can have any name and theme. The words are written as
// fold() leaves them (ı and İ become i). A word list cannot know everything: the theme "health" always works.
const HEALTH = new RegExp("(?<!\\p{L})(?:" + [
  "sağli[kğ]", "ila[çc]", "vitamin", "hap(?:i|lar|im|in)?(?:i|im|imi|ini|lari|larimi)?(?!\\p{L})", "doktor", "hasta", "muayene", "tansiyon",
  "tahlil", "reçete", "aşi(?:si|lari|m|mi)?(?!\\p{L})", "iğne", "ameliyat", "antibiyoti[kğ]", "ins[uü]lin", "diş(?: ?hek|çi| dokt)", "diyabet", "kolesterol",
  "psikolo[gğj]", "psikiyatr", "terapi", "tedavi", "hamile", "gebeli", "regl", "ağri", "alerji", "beslenme", "diyet", "medikal", "tibbi", "mr(?!\\p{L})",
  "health", "medic", "pills?(?!\\p{L})", "doctor", "hospital", "dentist", "vaccin", "prescription", "blood (?:pressure|test|sugar)", "surgery",
  "therap", "psycholog", "psychiatr", "pregnan", "allerg", "symptom", "diabet", "diet", "nutrition", "supplement",
].join("|") + ")", "u");
// The worker of a daily check. A task key is a JSON list, so the two never look alike.
export const checkKey = (id) => "check " + id;
export const isHealthText = (text) => HEALTH.test(fold(text));
export const isHealth = (room, tasks = [], checks = []) => room.theme === "health" || isHealthText(room.room) ||
  tasks.some((x) => x.room === room.room && !x.done && isHealthText(x.title)) ||
  checks.some((c) => c.room === room.room && (c.medicine || isHealthText(c.title)));

export function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "style") for (const [p, value] of Object.entries(v)) el.style.setProperty(p, value);
    else if (k === "value" || k === "disabled") el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

// office: {data, lang, act(url, payload, depart?), roomOf(task), selected(key), time(stamp)} - see main.js
export function createPanels(panel, office) {
  let current = null, returnTo = null, editor = null;
  const tr = (key, params) => t(office.lang, key, params);

  function open(view) {
    if (panel.hidden) returnTo = document.activeElement;
    current = view; editor = null;
    office.selected(null);
    render();
    panel.scrollTop = 0;
    panel.focus();
  }
  function close() {
    if (panel.hidden) return;
    current = editor = null; panel.hidden = true; panel.replaceChildren();
    if (returnTo && returnTo.isConnected) returnTo.focus();
    office.selected(null);
  }
  panel.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.stopPropagation(); close(); } });
  panel.addEventListener("input", (e) => { if (e.target.name) e.target.dataset.typed = "1"; });

  const tasks = () => office.data.tasks;
  const taskBy = (key) => tasks().find((x) => x.key === key && !x.done);
  const checkBy = (id) => office.data.checks.find((c) => c.id === id);
  const roomBy = (slug) => office.data.rooms.find((r) => r.slug === slug);
  const locked = () => !!office.data.rooms_error;
  const healthNote = (show) => show && h("div", { class: "health", role: "note" },
    h("p", {}, tr("health_note")), h("p", {}, tr("health_limit")));
  const late = (x) => x.days_left !== null && x.days_left < 0;
  const button = (label, onclick, cls = "", props = {}) => h("button", { type: "button", class: cls || null, onclick, ...props }, label);

  function frame(title, body, big = false) {
    panel.className = big ? "big" : "";
    panel.replaceChildren(
      h("div", { class: "top" }, h("h2", { id: "panelTitle" }, title), button(tr("close"), close)), ...body.filter(Boolean));
    panel.hidden = false;
  }
  // A question inside the panel, in place of the browser's confirm box.
  function ask(asker, text, label, yes) {
    const box = h("div", { class: "ask stack", role: "alertdialog", "aria-label": text }, h("p", {}, text), h("div", { class: "row" },
      button(label, yes, "bad"),
      button(tr("cancel"), () => { box.remove(); asker.disabled = false; asker.focus(); })));
    asker.disabled = true;
    asker.closest("[data-group]").after(box);
    box.querySelector("button").focus();
    box.scrollIntoView({ block: "nearest" });
  }
  const when = (x) => h("span", { class: late(x) ? "over soft" : "soft" }, whenText(office.lang, x.days_left));
  const finish = (x) => office.act("/api/tasks/complete", { line: x.line }, [x.key, "done"]);
  const editable = (x) => x.file === office.data.writable_file && !locked();

  // ---------- one task ----------
  function taskView({ key }) {
    const x = taskBy(key);
    if (!x) return close();
    office.selected(key);
    const mine = x.file === office.data.writable_file, can = editable(x), dated = x.deadline !== "none";
    const prio = ["high", "medium", "low"].includes(x.priority) ? tr("prio_" + x.priority) : String(x.priority ?? "-");
    const facts = `${dated ? `${x.deadline} · ${whenText(office.lang, x.days_left)}` : tr("no_deadline")} · ${tr("priority")}: ${prio}`;
    const setDate = (deadline) => office.act("/api/tasks/deadline", { line: x.line, deadline });
    const date = h("input", { type: "date", name: "deadline", value: dated ? x.deadline : "", disabled: !can });
    const look = x.room !== null && button(tr("look"), () => open({ view: editorView, key }), "", { disabled: !!office.data.looks_error || locked() });
    const end = { style: { "align-self": "end" }, disabled: !can };
    frame(x.title, [
      h("p", { class: late(x) ? "over" : null }, facts),
      h("p", { class: "soft" }, x.room ?? tr("no_room", { name: x.category })),
      healthNote(isHealthText(x.title) || (office.roomOf(x) && isHealth(office.roomOf(x)))),
      !mine && h("p", {}, tr("agent_owned", { file: x.file })),
      !mine && look && h("div", { class: "row" }, look),
      mine && h("div", { class: "row", "data-group": "" },
        button(tr("done"), () => finish(x), "go", { disabled: !can }), look,
        button(tr("delete"), (e) => ask(e.currentTarget, tr("confirm_delete_task", { title: x.title }), tr("delete"),
          () => office.act("/api/tasks/delete", { line: x.line }, [x.key, "deleted"])), "bad", { disabled: !can })),
      mine && h("form", { class: "row", onsubmit: (e) => { e.preventDefault(); setDate(date.value || "none"); } },
        h("label", { class: "field" }, tr("change_deadline"), date),
        h("button", end, tr("save")),
        dated && button(tr("no_deadline"), () => setDate("none"), "", end)),
    ]);
  }

  const taskLink = (x) => h("span", { class: "grow" }, button(x.title, () => open({ view: taskView, key: x.key }), "link", { "data-focus": "task " + x.key }), when(x));

  // ---------- daily checks ----------
  const checksLocked = () => locked() || !!office.data.checks_error;
  const answer = (c, done) => office.act("/api/checks/answer", { id: c.id, day: office.data.today, done });
  const checkRow = (c) => h("li", { class: "daily" },
    h("span", { class: "grow" }, button(c.title, () => open({ view: checkView, id: c.id }), "link", { "data-focus": "check " + c.id }),
      h("span", { class: "soft" }, c.done ? "✓ " + tr("marked_at", { time: c.done }) : `${c.time || tr("any_time")} · ${tr(c.medicine ? "ask_medicine" : "ask_other")}`)),
    c.done ? button(tr("undo"), () => answer(c, false), "", { disabled: checksLocked(), "data-focus": "undo " + c.id })
      : button(tr(c.medicine ? "yes_medicine" : "yes_other"), () => answer(c, true), "go", { disabled: checksLocked(), "data-focus": "yes " + c.id }));
  const byTime = (a, b) => (a.time || "99").localeCompare(b.time || "99");

  function checkForm(c, label, send) {
    const title = h("input", { name: "title", maxlength: 120, required: true, value: c.title, disabled: checksLocked() });
    const time = h("input", { type: "time", name: "time", value: c.time || "", disabled: checksLocked() });
    const medicine = h("input", { type: "checkbox", name: "medicine", checked: c.medicine, disabled: checksLocked() });
    return h("form", { class: "stack", autocomplete: "off", onsubmit: (e) => {
      e.preventDefault();
      send({ title: title.value, time: time.value, medicine: medicine.checked });
    } },
      h("label", { class: "field" }, tr("daily_title"), title),
      h("label", { class: "field" }, tr("daily_time"), time),
      h("label", { class: "row" }, medicine, tr("is_medicine")),
      h("div", { class: "row" }, h("button", { class: "go", disabled: checksLocked() }, label)));
  }

  function checkView({ id }) {
    const c = checkBy(id);
    if (!c) return close();
    office.selected(checkKey(id));
    const room = office.roomOf(c);
    const day = (d) => new Date(d + "T12:00").toLocaleDateString(office.lang, { weekday: "short", day: "numeric" });
    frame(c.title, [
      h("p", { class: "soft" }, c.room ?? tr("no_room", { name: c.slug })),
      healthNote(c.medicine || isHealthText(c.title) || (room && isHealth(room))),
      h("ul", {}, checkRow(c)),
      h("ul", { class: "week" }, c.week.map((d) => h("li", { class: d.at ? "marked" : null }, h("span", {}, day(d.date)),
        h("span", { "aria-label": d.at ? null : tr("not_marked") }, d.at || "–")))),
      h("p", { class: "soft" }, tr("daily_count", { count: c.count, days: c.days }) + " " + tr("daily_rule")),
      checkForm(c, tr("save"), (fields) => office.act("/api/checks/edit", { id, ...fields })),
      h("div", { class: "row", "data-group": "" }, room && button(tr("look"), () => open({ view: editorView, id }), "", { disabled: checksLocked() }),
        button(tr("delete"), (e) => ask(e.currentTarget, tr("confirm_delete_daily", { title: c.title }), tr("delete"),
        () => office.act("/api/checks/delete", { id })), "bad", { disabled: checksLocked() })),
    ]);
  }

  // ---------- one room ----------
  const themeSelect = (value) => h("select", { name: "theme", disabled: locked() },
    THEMES.map((k) => h("option", { value: k, selected: k === value }, tr("theme_" + k))));

  // A room may name an agent that has no file (yet): keep it in the list, so saving does not drop it.
  const agentSelect = (value) => h("select", { name: "agent", disabled: locked() }, h("option", { value: "" }, tr("no_agent")),
    [...new Set([...office.data.agents, ...(value ? [value] : [])])].map((a) => h("option", { value: a, selected: a === value },
      office.data.agents.includes(a) ? a : tr("agent_undefined", { agent: a }))));

  function roomView({ slug }) {
    const r = roomBy(slug);
    if (!r) return close();
    const list = tasks().filter((x) => x.room === r.room && !x.done).sort(byUrgency);
    const daily = office.data.checks.filter((c) => c.slug === slug).sort(byTime);
    const name = h("input", { name: "name", value: r.room, maxlength: 30, required: true, disabled: locked() });
    const theme = themeSelect(r.theme), color = h("input", { type: "color", name: "color", value: r.color, disabled: locked() });
    const agent = agentSelect(r.agent);
    const info = r.agent && `${tr("agent")}: ${r.agent_defined ? r.agent : tr("agent_undefined", { agent: r.agent })} · ` +
      (r.last_run ? tr("last_run", { when: office.time(r.last_run.timestamp) }) : tr("never_run"));
    frame(r.room, [
      healthNote(isHealth(r, tasks(), office.data.checks)),
      h("div", {}, h("h3", {}, `${tr("room_tasks")} (${list.length})`),
        list.length ? h("ul", {}, list.map((x) => h("li", {}, taskLink(x)))) : h("p", { class: "soft" }, tr("no_tasks"))),
      h("div", {}, h("h3", {}, tr("daily")),
        daily.length > 0 && h("ul", {}, daily.map(checkRow)),
        h("details", {}, h("summary", {}, tr("add_daily")), checkForm({ title: "", medicine: false }, tr("add"),
          (fields) => office.act("/api/checks/add", { slug, ...fields })))),
      info && h("p", { class: "soft" }, info),
      h("form", { class: "stack", "data-group": "", onsubmit: async (e) => {
        e.preventDefault();
        const steps = [];
        if (name.value.trim() !== r.room) steps.push(["/api/rooms/rename", { slug, name: name.value }]);
        if (theme.value !== r.theme || color.value !== r.color.toLowerCase() || agent.value !== (r.agent || ""))
          steps.push(["/api/rooms/edit", { slug, theme: theme.value, color: color.value, agent: agent.value }]);
        for (const [url, payload] of steps) if (!await office.act(url, payload)) return;
      } },
        h("h3", {}, tr("room_settings")),
        h("label", { class: "field" }, tr("name"), name),
        h("div", { class: "row" }, h("label", { class: "field" }, tr("theme"), theme), h("label", { class: "field" }, tr("color"), color)),
        h("label", { class: "field" }, tr("agent"), agent),
        h("div", { class: "row" }, h("button", { class: "go", disabled: locked() }, tr("save")),
          button(tr("delete_room"), (e) => ask(e.currentTarget, tr("confirm_delete_room", { name: r.room, slug }), tr("delete_room"),
            () => office.act("/api/rooms/delete", { slug })), "bad", { disabled: locked() }))),
    ]);
  }

  // ---------- new room ----------
  function newRoomView({ name: given = "" }) {
    const taken = new Set(office.data.rooms.map((r) => fold(r.room)));
    const ownColor = OWN_COLORS[office.data.rooms.length % OWN_COLORS.length];
    const name = h("input", { name: "name", maxlength: 30, required: true, value: given });
    const theme = themeSelect("plain");
    const color = h("input", { type: "color", name: "color", value: ownColor });
    const slug = h("input", { name: "slug", maxlength: 30, placeholder: tr("auto") });
    const agent = agentSelect(null);
    const choose = (e, ...values) => {
      [name, theme, color].forEach((el, i) => { el.value = values[i]; el.dataset.typed = "1"; });
      for (const b of e.currentTarget.parentNode.children) b.setAttribute("aria-pressed", String(b === e.currentTarget));
      name.focus();
    };
    const ready = READY.filter(([k]) => !["tr", "en"].some((l) => taken.has(fold(t(l, "ready_" + k)))));
    frame(tr("new_room"), [
      h("div", { class: "stack" }, h("h3", {}, tr("ready_rooms")), h("div", { class: "ready" },
        ready.map(([k, c]) => button(tr("ready_" + k), (e) => choose(e, tr("ready_" + k), k, c), "", { style: { "--c": c }, "aria-pressed": "false" })),
        button(tr("own_room"), (e) => choose(e, "", "plain", ownColor), "", { "aria-pressed": "false" }))),
      h("form", { class: "stack", autocomplete: "off", onsubmit: async (e) => {
        e.preventDefault();
        if (await office.act("/api/rooms/add", { name: name.value, slug: slug.value.trim(), agent: agent.value, theme: theme.value, color: color.value })) close();
      } },
        h("label", { class: "field" }, tr("name"), name),
        h("div", { class: "row" }, h("label", { class: "field" }, tr("theme"), theme), h("label", { class: "field" }, tr("color"), color)),
        h("details", {}, h("summary", {}, tr("advanced")), h("div", { class: "stack" },
          h("label", { class: "field" }, tr("folder"), slug), h("label", { class: "field" }, tr("agent"), agent))),
        h("div", { class: "row" }, h("button", { class: "go", disabled: locked() }, tr("open_room")))),
    ]);
  }

  // ---------- chat with the manager ----------
  let pending = null;                              // the message being answered
  const pressed = new Set();                       // proposals the user already used
  async function say(text) {
    if (pending !== null || !text.trim()) return;
    pending = text;
    const box = panel.querySelector("[name=chat]");
    if (box) { box.value = ""; delete box.dataset.typed; }
    refresh();
    panel.querySelector("[name=chat]")?.scrollIntoView({ block: "center" });
    const ok = await office.chat("/api/chat/send", { text });
    pending = null;
    refresh();
    const now = panel.querySelector("[name=chat]");
    if (!ok && now && !now.value) { now.value = text; now.dataset.typed = "1"; }   // nothing the user wrote is lost
  }
  function proposal(turn, a, i) {
    const id = `${turn.id}/${i}`, add = a.type === "add";
    const label = add ? tr("chat_add", { title: a.title, room: a.category, deadline: a.deadline === "none" ? tr("no_deadline") : a.deadline })
      : tr("chat_complete", { title: a.title });
    return button((pressed.has(id) ? "✓ " : "") + label, async () => {
      const x = !add && tasks().find((x) => x.line === a.line && !x.done);
      const ok = add ? await office.act("/api/tasks/add", { title: a.title, category: a.category, deadline: a.deadline, priority: a.priority })
        : await office.act("/api/tasks/complete", { line: a.line }, x && [x.key, "done"]);
      if (ok) { pressed.add(id); refresh(); }
    }, "", { disabled: pressed.has(id) || locked(), "data-focus": "proposal " + id });
  }
  function chatBox() {
    const { turns, busy } = office.data.chat, waiting = busy || pending !== null;
    const bubble = (who, text, extra) => h("div", { class: "turn " + who }, h("span", { class: "soft" }, tr(who === "user" ? "chat_you" : "manager")), h("p", {}, text), extra);
    const box = h("textarea", { name: "chat", rows: 2, maxlength: 1000, placeholder: tr("chat_hint"), "aria-label": tr("chat"),
      onkeydown: (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); say(box.value); } } });
    const words = [...turns.map((x) => x.text), pending || ""].join(" ");
    return h("section", { class: "stack" }, h("h3", {}, tr("chat")),
      (turns.length > 0 || waiting) && h("div", { class: "chat", role: "log", tabindex: "0", "aria-label": tr("chat") },
        turns.map((x) => bubble(x.who, x.text, x.actions.length > 0 && h("div", { class: "stack" }, x.actions.map((a, i) => proposal(x, a, i))))),
        pending !== null && bubble("user", pending), waiting && h("p", { class: "soft" }, tr("chat_thinking"))),
      box,
      h("div", { class: "row" },
        waiting ? button(tr("stop"), () => office.chat("/api/chat/stop", {}), "bad") : button(tr("send"), () => say(box.value), "go"),
        turns.length > 0 && !waiting && button(tr("new_chat"), () => office.chat("/api/chat/clear", {}))),
      healthNote(isHealthText(words)),
      h("p", { class: "soft" }, tr("chat_about")));
  }

  // ---------- overview ----------
  function overviewView() {
    const d = office.data, all = tasks(), keep = d.keep_done_days;
    const openTasks = all.filter((x) => !x.done);
    const recent = (x) => x.done && x.done_ago !== null && x.done_ago < keep;
    const tick = (x) => h("input", { type: "checkbox", "aria-label": `${tr("done")}: ${x.title}`, disabled: !editable(x), "data-focus": "tick " + x.key,
      onchange: async (e) => {                       // stays enabled: disabling it would drop the keyboard focus
        const box = e.target, again = box.dataset.sent;
        box.checked = box.dataset.sent = true;
        if (!again && !await finish(x)) { box.checked = false; delete box.dataset.sent; }
      } });
    const area = (title, color, list, extra) => {
      const rows = [
        ...list.filter((x) => !x.done).sort(byUrgency).map((x) => h("li", {}, tick(x), taskLink(x))),
        ...list.filter(recent).sort((a, b) => a.done_ago - b.done_ago).map((x) => h("li", { class: "finished" },
          h("span", { class: "grow" }, h("span", {}, x.title), h("span", { class: "soft" }, tr("done_on", { date: x.done_date }))))),
      ];
      if (!rows.length && extra) return null;
      return h("section", { class: "area", style: { "--c": color } }, title, extra,
        rows.length ? h("ul", {}, rows) : h("p", { class: "soft" }, tr("no_tasks")));
    };
    const homeless = new Map();
    for (const x of all.filter((x) => x.room === null)) homeless.set(x.category, [...(homeless.get(x.category) || []), x]);
    frame(tr("manager_office"), [
      h("p", {}, d.rooms.length ? tr("say_summary", { open: openTasks.length, rooms: d.rooms.length,
        over: openTasks.filter(late).length, done: all.filter(recent).length, days: keep }) : tr("say_empty")),
      h("div", { class: "row" }, button(tr("new_room"), () => open({ view: newRoomView }), "go", { disabled: locked() })),
      chatBox(),
      d.checks.length > 0 && h("section", {}, h("h3", {}, tr("daily")), h("ul", {}, [...d.checks].sort(byTime).map(checkRow))),
      h("div", { class: "areas" },
        d.rooms.map((r) => area(h("h3", {}, button(r.room, () => open({ view: roomView, slug: r.slug }), "link")), r.color, all.filter((x) => x.room === r.room))),
        [...homeless].map(([name, list]) => area(h("h3", {}, tr("no_room", { name })), "var(--line)", list,
          button(tr("create_room"), () => open({ view: newRoomView, name }), "", { disabled: locked() })))),
      h("p", { class: "soft" }, tr("done_rule", { days: keep })),
    ], true);
    const chat = panel.querySelector(".chat");
    if (chat) chat.scrollTop = chat.scrollHeight;
  }

  function infoView() {
    frame(tr("info"), [healthNote(true), h("div", { class: "row" }, button(tr("got_it"), close, "go"))]);
  }

  function activityView() {
    const logs = office.data.logs.slice(0, 30);
    frame(tr("activity"), [logs.length
      ? h("ul", { class: "log" }, logs.map((e) => h("li", {},
          h("span", { class: "soft" }, `${office.time(e.timestamp)} · ${e.agent}`),
          h("span", { class: e.status === "error" ? "over" : null }, e.task), e.note && h("span", { class: "soft" }, e.note))))
      : h("p", { class: "soft" }, tr("no_activity"))]);
  }

  // ---------- character ----------
  function editorView({ key, id }) {               // of a task (key) or of a daily check (id)
    const x = id ? checkBy(id) : taskBy(key), room = x && office.roomOf(x);
    if (!room) return close();
    office.selected(id ? checkKey(id) : key);
    const look = editor ? editor.look : { ...(x.look || autoLook(x.title, room.theme)) };
    const views = ["down", "right", "up"].map((dir) => ({ dir, canvas: makeCanvas(SPRITE_W, SPRITE_H) }));
    editor = { look, views, color: room.color };
    const group = (label, part, values, make) => h("fieldset", {}, h("legend", {}, label), values.map((v, i) => {
      const value = v === null ? null : i;
      return make(v, i, { type: "button", "aria-pressed": String(look[part] === value), onclick: (e) => {
        look[part] = value;
        for (const b of e.currentTarget.parentNode.querySelectorAll("button")) b.setAttribute("aria-pressed", String(b === e.currentTarget));
      } });
    }));
    const named = (prefix) => (v, i, props) => h("button", props, tr(prefix + v));
    const colored = (label) => (v, i, props) => v === null ? h("button", props, tr("room_color"))
      : h("button", { ...props, class: "swatch", style: { background: v }, "aria-label": tr("choice", { group: label, n: i + 1 }) });
    const ids = { category: x.category, title: x.title }, back = () => open(id ? { view: checkView, id } : { view: taskView, key });
    const save = (look) => id ? office.act("/api/checks/look", { id, look })
      : look ? office.act("/api/looks/save", { ...ids, look }) : office.act("/api/looks/reset", ids);
    frame(tr("look_of", { title: x.title }), [
      h("div", { class: "preview", "aria-hidden": "true" }, views.map((v) => v.canvas)),
      h("div", { class: "row" }, button(tr("random"), () => { Object.assign(look, randomLook()); render(); panel.querySelector("[data-random]").focus(); }, "", { "data-random": "" })),
      group(tr("hair"), "hair", HAIRSTYLES, named("hair_")),
      group(tr("hair_color"), "hairColor", HAIR, colored(tr("hair_color"))),
      group(tr("eye_color"), "eyes", EYES, colored(tr("eye_color"))),
      group(tr("outfit"), "outfit", OUTFITS, named("outfit_")),
      group(tr("outfit_color"), "outfitColor", [...CLOTH, null], colored(tr("outfit_color"))),
      group(tr("skin"), "skin", SKIN, colored(tr("skin"))),
      h("p", { class: "soft" }, tr(id ? "look_note_daily" : "look_note")),
      h("div", { class: "row" },
        button(tr("save"), async () => { if (await save(look)) back(); }, "go"),
        button(tr("cancel"), back),
        x.look && button(tr("reset_look"), async () => { if (await save(null)) back(); })),
    ]);
    tick(0, true);
  }

  // Animates the preview; called once per frame by main.js.
  function tick(time, frozen) {
    if (!editor) return;
    for (const { dir, canvas } of editor.views) {
      const g = canvas.getContext("2d");
      g.clearRect(0, 0, SPRITE_W, SPRITE_H);
      g.drawImage(sprite(editor.look, editor.color, dir, frozen ? 0 : Math.floor(time * 5) % 4), 0, 0);
    }
  }

  function render() { if (current) current.view(current); }

  // New data or language: draw the panel again, keeping what was typed and where the focus was.
  function refresh() {
    if (!current) return;
    const typed = [...panel.querySelectorAll("[data-typed]")].map((el) => [el.name, el.value, el.checked]);
    const unfolded = panel.querySelector("details")?.open, scroll = panel.scrollTop;
    const controls = () => [...panel.querySelectorAll("button, input, select, textarea, summary")];
    const nameOf = (el) => el.dataset.focus || el.name || el.textContent;
    const inside = panel.contains(document.activeElement), old = controls(), at = old.indexOf(document.activeElement);
    const wanted = at < 0 ? [] : [...old.slice(at), ...old.slice(0, at).reverse()].map(nameOf);   // same control, else the nearest
    render();
    if (!current) return;
    for (const [name, value, checked] of typed) {
      const el = panel.querySelector(`[name="${name}"]`);
      if (el) { el.value = value; el.checked = checked; el.dataset.typed = "1"; }
    }
    if (unfolded) panel.querySelector("details").open = true;
    panel.scrollTop = scroll;
    if (!inside) return;
    const now = new Map(controls().map((el) => [nameOf(el), el]));
    (now.get(wanted.find((name) => now.has(name))) || panel).focus({ preventScroll: true });
  }

  return {
    openWorker: (key) => open(key.startsWith("check ") ? { view: checkView, id: key.slice(6) } : { view: taskView, key }), openRoom: (slug) => open({ view: roomView, slug }),
    openManager: () => open({ view: overviewView }), openNewRoom: () => open({ view: newRoomView }),
    openInfo: () => open({ view: infoView }), openActivity: () => open({ view: activityView }),
    close, refresh, tick,
    forget: () => panel.querySelectorAll("[data-typed]").forEach((el) => delete el.dataset.typed),
  };
}

export function byUrgency(a, b) {
  const day = (x) => x.days_left ?? 1e9, prio = { high: 0, medium: 1, low: 2 };
  return day(a) - day(b) || (prio[a.priority] ?? 3) - (prio[b.priority] ?? 3);
}
