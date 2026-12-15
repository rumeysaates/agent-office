// Who is where, and who walks. Pure simulation in tiles and seconds; scene.js draws it.
import { seatOf } from "./layout.js";

const SPEED = 2.5;          // tiles per second
const DOOR_OUT = -0.8;      // x of the entrance, just outside the corridor
const COFFEE_TIME = 2.2;

export function createCrew({ random = Math.random, calm = false, breaks = true } = {}) {
  let workers = [], layout = null, slots = new Map(), started = false, time = 0;
  const marks = new Map();

  const block = (w) => layout.blocks[w.slot.block];
  const nextBreak = () => 8 + random() * 40;
  const inRoom = (w) => w.x >= w.slot.x && w.x <= w.slot.x + w.slot.w && w.y >= w.slot.y && w.y <= w.slot.y + w.slot.depth;

  // Straight lines only: along the aisle of the room, through its door, along the corridor lane.
  function toLane(w) {
    const { doorX, laneY, row, y, depth } = w.slot;
    return inRoom(w) ? [[doorX, w.y], [doorX, row ? y : y + depth], [doorX, laneY]] : [[w.x, laneY]];
  }
  function toSeat(w) {
    const s = seatOf(w.slot, w.desk), { doorX } = w.slot;
    if (inRoom(w)) return w.y === s.y ? [[s.x, s.y]] : [[doorX, w.y], [doorX, s.y], [s.x, s.y]];
    return [...toLane(w), [doorX, w.slot.laneY], [doorX, s.y], [s.x, s.y]];
  }
  const toExit = (w) => [...toLane(w), [DOOR_OUT, w.slot.laneY]];
  function toCoffee(w) {
    const x = block(w).coffee.x + 0.3 + random() * 1.1;
    return [...toLane(w), [x, w.slot.laneY], [x, w.slot.laneY + 0.6 + random() * 0.3]];
  }

  function sit(w) {
    Object.assign(w, seatOf(w.slot, w.desk), { state: "seated", path: [], wait: 0, dir: "down", moving: false, frame: 0 });
  }
  function send(w, state) {
    if (calm) return sit(w);
    w.state = state; w.wait = 0; w.path = toSeat(w);
  }
  function leave(w) {
    Object.assign(w, { state: "leaving", wait: 0, mark: marks.get(w.key) === "done" ? "done" : null });
    w.path = toExit(w);
  }
  const freeDesk = (slug, desks) => {
    const taken = new Set(workers.filter((w) => w.slug === slug && w.state !== "leaving").map((w) => w.desk));
    return Array.from({ length: desks }, (_, i) => i).find((i) => !taken.has(i));
  };

  // The office was rearranged: keep everybody at the same place of their own room or corridor.
  function relocate(w, slot, newLayout) {
    const old = w.slot;
    if (inRoom(w)) {
      w.x += slot.x - old.x;
      w.y = Math.min(w.y + slot.y - old.y, slot.y + slot.depth);
    } else {
      w.x = Math.min(w.x, newLayout.blocks[slot.block].cols * slot.w - 0.5);
      w.y += slot.laneY - old.laneY;
    }
    w.slot = slot;
  }

  function sync(tasks, newLayout) {
    const newSlots = new Map(newLayout.slots.filter((s) => s.slug !== null).map((s) => [s.slug, s]));
    const changed = newLayout !== layout, wanted = new Set(tasks.map((x) => x.key));
    workers = workers.filter((w) => newSlots.has(w.slug));
    for (const w of workers) if (w.state !== "leaving" && !wanted.has(w.key)) leave(w);   // first: this frees desks
    if (changed) {
      const old = layout;
      for (const w of workers) relocate(w, newSlots.get(w.slug), newLayout);
      layout = newLayout; slots = newSlots;
      if (old) {
        for (const w of workers) {
          if (w.state === "leaving") { w.path = toExit(w); continue; }
          const lost = w.desk >= w.slot.desks;
          if (lost) { w.desk = -1; w.desk = freeDesk(w.slug, w.slot.desks) ?? 0; }
          if (w.state === "coffee") w.state = "break";
          if (w.state !== "seated") { w.path = toSeat(w); w.wait = 0; }
          else if (lost) send(w, "break");
          else sit(w);
        }
      }
    }
    if (calm) workers = workers.filter((w) => w.state !== "leaving");
    marks.clear();

    for (const task of tasks) {
      const slot = slots.get(task.slug);
      if (!slot) continue;
      let w = workers.find((x) => x.key === task.key);
      if (w) {
        w.look = task.look;
        if (w.state !== "leaving") continue;
      }
      const desk = freeDesk(task.slug, slot.desks);
      if (desk === undefined) continue;
      if (w) {                                   // the task came back before its worker was out
        w.desk = desk; w.mark = null; send(w, "entering");
        continue;
      }
      w = { key: task.key, slug: task.slug, look: task.look, slot, desk, x: DOOR_OUT, y: slot.laneY, dir: "right",
            moving: false, frame: 0, state: "seated", mark: null, path: [], wait: 0, next: nextBreak(), phase: random() * 6 };
      workers.push(w);
      if (started) send(w, "entering"); else sit(w);
    }
    started = true;
  }

  function walk(w, dt) {
    let left = SPEED * dt;
    w.moving = true;
    w.frame = Math.floor(time * 8 + w.phase) % 4;
    while (left > 0 && w.path.length) {
      const [tx, ty] = w.path[0], dx = tx - w.x, dy = ty - w.y, dist = Math.abs(dx) + Math.abs(dy);
      if (dist > 1e-6) w.dir = Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? "right" : "left") : dy > 0 ? "down" : "up";
      const len = Math.hypot(dx, dy);
      if (len <= left) { w.x = tx; w.y = ty; w.path.shift(); left -= len; }
      else { w.x += (dx / len) * left; w.y += (dy / len) * left; left = 0; }
    }
    if (w.path.length) return;
    if (w.state === "leaving") w.gone = true;
    else if (w.state === "coffee") { w.state = "break"; w.wait = COFFEE_TIME; w.dir = "up"; w.moving = false; w.frame = 0; }
    else sit(w);
  }

  function step(dt) {
    time += dt;
    let away = workers.filter((w) => w.state === "coffee" || w.state === "break").length;
    const limit = Math.max(1, Math.ceil(workers.length / 12));
    for (const w of workers) {
      if (w.wait > 0) {
        w.wait -= dt;
        if (w.wait <= 0) w.path = toSeat(w);
      } else if (w.path.length) walk(w, dt);
      else if (breaks && !calm && (w.next -= dt) < 0) {
        w.next = nextBreak();
        if (away < limit) { away++; w.state = "coffee"; w.path = toCoffee(w); }
      }
    }
    workers = workers.filter((w) => !w.gone);
  }

  return {
    get workers() { return workers; },
    sync, step,
    depart: (key, how) => marks.set(key, how),
    setCalm: (on) => { calm = on; if (calm) { workers = workers.filter((w) => w.state !== "leaving"); workers.forEach(sit); } },
    setBreaks: (on) => { breaks = on; },
  };
}
