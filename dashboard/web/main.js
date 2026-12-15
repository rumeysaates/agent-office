// Starts the page and connects the parts: server data -> layout -> people -> picture, and
// pointer, keyboard and forms -> panels -> server.
import { load, post } from "./api.js";
import { SNOOZE_MINUTES, dayOf, dueChecks, markOf, snoozeUntil } from "./checks.js";
import { computeLayout } from "./layout.js";
import { autoLook } from "./looks.js";
import { createCrew } from "./movement.js";
import { checkKey, createPanels, h } from "./panels.js";
import { createScene } from "./scene.js";
import { pickLang, serverText, t } from "./text.js";

const $ = (id) => document.getElementById(id);
const canvas = $("office"), form = $("taskForm");
const field = (name) => form.elements.namedItem(name);      // form.title would be the tooltip
const motion = matchMedia("(prefers-reduced-motion: reduce)");
const store = {
  get() { try { return localStorage.getItem("lang"); } catch { return null; } },
  set(v) { try { localStorage.setItem("lang", v); } catch { /* storage is blocked */ } },
};

const scene = createScene(canvas);
const crew = createCrew({ calm: motion.matches });
let urgency = new Map(), layout = null, layoutKey = "", loads = 0;

const office = {
  data: null,
  lang: pickLang(store.get(), navigator.language),
  selected: (key) => scene.setSelected(key),
  roomOf: (task) => office.data.rooms.find((r) => r.room === task.room) || null,
  time(stamp) {
    const d = new Date(stamp);
    return isNaN(d) ? String(stamp) : d.toLocaleString(office.lang, { dateStyle: "medium", timeStyle: "short" });
  },
  // Post a change, say what happened, load fresh data. depart: [task key, "done" | "deleted"].
  async act(url, payload, depart) {
    const res = await post(url, payload);
    toast(res);
    if (res.ok) panels.forget();
    if (res.ok && depart) crew.depart(...depart);
    if (res.code !== "offline") await refresh();
    return res.ok;
  },
};
// A message to the manager: no confirmation bubble, only problems are shown.
office.chat = async (url, payload) => {
  const res = await post(url, payload);
  if (!res.ok) toast(res);
  if (res.code !== "offline") await refresh();
  return res.ok;
};
const panels = createPanels($("panel"), office);

// A task keeps its key when its room is renamed, so its worker does not walk out and back in.
// A rename changes the category only in the file this page writes.
function keyOf(x) {
  const room = office.roomOf(x), follows = x.file === office.data.writable_file && x.category === x.room;
  return JSON.stringify([x.file, room && room.slug, follows ? "" : x.category, x.title]);
}

function show() {
  const { data, lang } = office;
  document.documentElement.lang = lang;
  document.querySelectorAll("[data-t]").forEach((el) => { el.textContent = t(lang, el.dataset.t); });
  document.querySelectorAll("[data-label]").forEach((el) => { el.title = t(lang, el.dataset.label); el.setAttribute("aria-label", el.title); });
  canvas.setAttribute("aria-label", t(lang, "office_label"));
  canvas.title = t(lang, "hint");
  $("lang").value = lang;
  remind();
  if (!data) return;
  offerUpdate();

  $("mode").hidden = data.mode !== "examples";
  const problems = [data.rooms_error, data.looks_error, data.checks_error].filter(Boolean), messages = [...problems, ...data.notices];
  $("banner").hidden = !messages.length;
  $("banner").className = problems.length ? "" : "info";
  $("banner").textContent = messages.map((m) => serverText(lang, m)).join(" · ");

  // A task has a worker until it is done. A daily check has one for good, so it gets its desk first.
  const open = data.tasks.filter((x) => !x.done && x.room !== null), daily = data.checks.filter((c) => c.room !== null);
  const rooms = data.rooms.map((r) => ({ slug: r.slug, name: r.room, color: r.color, theme: r.theme,
    open: [...daily, ...open].filter((x) => x.room === r.room).length,                          // people, for the desks
    waiting: [...daily.filter((c) => !c.done), ...open].filter((x) => x.room === r.room).length }));   // on the sign
  const key = JSON.stringify(rooms.map((r) => [r.slug, r.open]));
  if (key !== layoutKey) { layoutKey = key; layout = computeLayout(rooms); }
  scene.setOffice({ layout, rooms, labels: { manager: t(lang, "manager"), plot: t(lang, "open_plot") } });
  crew.sync([...daily, ...open].map((x) => {
    const room = office.roomOf(x);
    return { key: x.key ?? checkKey(x.id), slug: room.slug, look: x.look || autoLook(x.title, room.theme) };
  }), layout);
  markAll();

  const select = field("room"), chosen = select.value, first = !select.options.length;
  form.hidden = !rooms.length;
  $("firstRoom").hidden = rooms.length > 0;
  select.replaceChildren(...rooms.map((r) => h("option", { value: r.slug }, r.name)));
  if (!first) select.value = chosen;                // a deleted room leaves the choice empty, never another room
  for (const el of [...form.elements, $("firstRoom")]) el.disabled = !!data.rooms_error;
  panels.refresh();
}

function markAll() {
  const { tasks, checks } = office.data, now = new Date();
  urgency = new Map([...checks.map((c) => [checkKey(c.id), markOf(c, now)]),
    ...tasks.filter((x) => !x.done && x.days_left !== null && x.days_left <= 1).map((x) => [x.key, x.days_left < 0 ? "over" : "soon"])]);
}

async function refresh() {
  const mine = ++loads;
  let data;
  try {
    data = await load();
  } catch {
    if (mine === loads) toast({ ok: false, code: "offline", message: "offline", params: {}, warnings: [] });
    return;
  }
  if (mine !== loads) return;                      // a newer request is on its way
  const first = !office.data;
  if (!first && office.data.build !== data.build) return location.reload();   // the office was restarted with a new version
  if (!first && office.data.today !== data.today) asleep.clear();   // "not yet" was about the old day
  office.data = data;
  for (const x of data.tasks) x.key = keyOf(x);
  $("loading").hidden = true;
  show();
  if (first) panels.openInfo();                    // on every start, see also the "i" button
}

// A new version of the office: shown, and installed only when the user asks (see update.py).
let later = false, updating = false;
function offerUpdate() {
  const { state, how, url } = office.data.update, bar = $("update"), tr = (key) => t(office.lang, key);
  bar.hidden = state === "none" || (state === "available" && later);
  if (bar.hidden) return bar.replaceChildren();
  if (state === "updated") return bar.replaceChildren(h("p", {}, tr("restart_now")));
  const link = (href, text) => h("a", { href, target: "_blank", rel: "noopener noreferrer" }, text), git = how === "git";
  bar.replaceChildren(
    h("p", {}, `${tr("new_version")} ${tr(git ? "update_safe" : "update_zip")}`),
    link(`${url}/commits/main`, tr("whats_new")),
    git ? h("button", { type: "button", class: "go", disabled: updating, onclick: async () => {
      updating = true; offerUpdate();
      const res = await post("/api/update", {});
      updating = false; toast(res);
      await refresh();
    } }, tr(updating ? "updating" : "update_now")) : link(`${url}/archive/refs/heads/main.zip`, tr("download_zip")),
    h("button", { type: "button", disabled: updating, onclick: () => { later = true; offerUpdate(); } }, tr("later")));
}
// After the update the user restarts the office: load the new page as soon as it answers.
async function lookForRestart() {
  try { if ((await load()).build !== office.data.build) location.reload(); } catch { /* still closed */ }
}

// Daily checks whose time has come ask in a bar above the office, and in the title of the tab.
const asleep = new Map();
let asked = "", day = "";
function remind() {
  const { data, lang } = office, now = new Date();
  const due = data && !data.rooms_error ? dueChecks(data.checks, now, asleep) : [];
  document.title = (due.length ? `(${due.length}) ` : "") + t(lang, "app");
  const key = JSON.stringify([lang, data?.today, due.map((c) => [c.id, c.title, c.medicine, c.time])]);
  if (key === asked) return;                       // keep the buttons, and the keyboard focus on them
  asked = key;
  const bar = $("reminders"), focused = bar.contains(document.activeElement);
  bar.hidden = !due.length;
  bar.replaceChildren(...due.map((c) => h("div", {},
    h("span", {}, `${c.time ? c.time + " · " : ""}${c.title}: ${t(lang, c.medicine ? "ask_medicine" : "ask_other")}`),
    h("button", { type: "button", class: "go", onclick: () => office.act("/api/checks/answer", { id: c.id, day: data.today, done: true }) },
      t(lang, c.medicine ? "yes_medicine" : "yes_other")),
    h("button", { type: "button", onclick: () => {
      asleep.set(c.id, snoozeUntil(c, new Date()));
      if (c.time) toast({ ok: true, message: t(lang, "ask_again", { n: SNOOZE_MINUTES }), code: "", params: {} });
      remind();
    } }, t(lang, "not_yet")))));
  if (focused) (bar.querySelector("button") || $("overview")).focus();
}
setInterval(() => {                                // a page left open overnight asks for the new day
  const today = dayOf(new Date());
  if (office.data && day !== today && office.data.today !== today) refresh();
  day = today;
  if (office.data?.update.state === "updated") lookForRestart();
  if (office.data?.chat.busy || office.data?.update.checking) refresh();   // an answer is on its way
  remind();
  if (office.data) markAll();                      // the time of a daily check may have come
}, 15000);

let toastTimer;
function toast(res) {
  const el = $("toast"), warnings = res.warnings || [];
  el.className = res.ok ? "" : "bad";
  el.replaceChildren(h("div", {}, serverText(office.lang, { text: res.message, code: res.code, params: res.params })),
    ...warnings.map((w) => h("div", {}, serverText(office.lang, w))));
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, res.ok && !warnings.length ? 3500 : 7000);
}

// ---------- header and forms ----------
$("info").onclick = () => office.data && panels.openInfo();
$("overview").onclick = () => office.data && panels.openManager();
$("activity").onclick = () => office.data && panels.openActivity();
$("firstRoom").onclick = () => panels.openNewRoom();
$("refresh").onclick = refresh;
$("fit").onclick = () => scene.fit();
$("zoomIn").onclick = () => scene.zoom(1.4);
$("zoomOut").onclick = () => scene.zoom(1 / 1.4);
$("lang").onchange = (e) => { office.lang = e.target.value; store.set(office.lang); show(); };
let sending = false;
form.onsubmit = async (e) => {
  e.preventDefault();
  if (sending) return;
  sending = true;
  const ok = await office.act("/api/tasks/add", { title: field("title").value, category: office.data.rooms.find((r) => r.slug === field("room").value)?.room ?? "",
                                                  deadline: field("deadline").value || "none", priority: field("priority").value });
  sending = false;
  if (ok) {
    for (const name of ["title", "deadline", "priority"]) field(name).value = "";
    field("title").focus();
  }
};
document.addEventListener("keydown", (e) => { if (e.key === "Escape") panels.close(); });
document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
motion.addEventListener("change", () => crew.setCalm(motion.matches));

// ---------- the office itself ----------
let drag = null;
canvas.onpointerdown = (e) => {
  if (e.button !== 0) return;
  drag = { x: e.clientX, y: e.clientY, moved: false };
  canvas.setPointerCapture(e.pointerId);
};
canvas.onpointermove = (e) => {
  if (!drag) { canvas.style.cursor = scene.hit(e.clientX, e.clientY) ? "pointer" : "grab"; return; }
  if (!drag.moved && Math.hypot(e.clientX - drag.x, e.clientY - drag.y) < 6) return;
  drag.moved = true;
  scene.pan(e.clientX - drag.x, e.clientY - drag.y);
  drag.x = e.clientX; drag.y = e.clientY;
};
canvas.onpointercancel = () => { drag = null; };
canvas.onpointerup = (e) => {
  const click = drag && !drag.moved;
  drag = null;
  if (!click || !office.data) return;
  const hit = scene.hit(e.clientX, e.clientY);
  if (!hit) panels.close();
  else if (hit.kind === "worker") panels.openWorker(hit.key);
  else if (hit.kind === "sign") panels.openRoom(hit.slug);
  else if (hit.kind === "manager") panels.openManager();
  else panels.openNewRoom();
};
canvas.addEventListener("wheel", (e) => { e.preventDefault(); scene.zoom(e.deltaY < 0 ? 1.15 : 1 / 1.15, e.clientX, e.clientY); }, { passive: false });

let last = 0;
function tick(now) {                               // the browser does not call this while the tab is hidden
  const dt = Math.min(0.1, (now - last) / 1000), time = now / 1000;
  last = now;
  crew.step(dt);
  scene.draw(crew, urgency, time, motion.matches);
  panels.tick(time, motion.matches);
  requestAnimationFrame(tick);
}
show();
refresh();
requestAnimationFrame(tick);
