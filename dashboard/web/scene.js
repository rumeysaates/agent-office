// Draws the office and says what is under the pointer. It never changes data.
//
// Three steps per frame: (1) the visible part in art pixels, (2) enlarged without smoothing,
// (3) scaled to the screen. Signs and marks are drawn on top in screen pixels, so they stay sharp.
import { CORRIDOR, seatOf } from "./layout.js";
import { MANAGER_LOOK } from "./looks.js";
import { makeCanvas, shade, sprite } from "./sprites.js";
import { drawStamp, painter } from "./stamps.js";

const U = 24;                              // art pixels per tile
const MX = 24, MY = 44, MB = 12;           // margin around the office, in art pixels
const CREAM = "#fffaf0", INK = "#2a1f2e", EMPTY = "#59637a", NIGHT = "#1d2336";
const MAX_SCALE = 4;                       // screen pixels per art pixel
const FONT = '"Segoe UI Variable Text","Segoe UI",system-ui,sans-serif';
const px = (tiles) => Math.round(tiles * U);

export function createScene(canvas) {
  const g = canvas.getContext("2d");
  const low = makeCanvas(1, 1), lg = low.getContext("2d");
  const mid = makeCanvas(1, 1), mg = mid.getContext("2d");
  let office = null, floor = null, things = [], rooms = new Map();
  let width = 0, height = 0, dpr = 1;
  let zoom = 1, panX = 0, panY = 0, scale = 1, left = 0, top = 0;
  let people = [], signs = [], selected = null;

  // ---------- what does not move ----------
  function wallFace(p, x, w, y, color) {
    p.rect(x, y - 34, w, 34, "#efe3cc"); p.rect(x, y - 12, w, 12, color); p.rect(x, y - 13, w, 1, "#fff8e8");
    p.rect(x, y - 3, w, 3, shade(color, 0.7)); p.rect(x, y - 38, w, 4, CREAM);
  }
  function roomFloor(p, x, y, h, color) {
    for (let k = 0; k * 12 < h; k++) {
      const rowH = Math.min(12, h - k * 12);
      p.rect(x, y + k * 12, 192, rowH, k % 2 ? "#d8b384" : "#d0aa7b"); p.rect(x, y + k * 12, 192, 1, "#bd9568");
      for (let j = 0; j < 4; j++) p.rect(x + (j * 53 + k * 29) % 192, y + k * 12, 1, rowH, "#bd9568");
    }
    const rug = h - 102;
    p.rect(x + 62, y + 72, 68, rug, shade(color, 0.72)); p.rect(x + 64, y + 74, 64, rug - 4, color);
    p.rect(x + 68, y + 78, 56, rug - 12, shade(color, 1.18)); p.rect(x + 70, y + 80, 52, rug - 16, color);
  }
  function plotFloor(p, x, y, h) {
    p.rect(x, y, 192, h, "#39415c");
    for (let k = 0; k * 40 + 14 < h; k++) for (let j = 0; j < 6; j++) p.rect(x + 8 + j * 32, y + 12 + k * 40, 12, 2, "#465073");
  }
  function windowAt(p, x, y) {
    p.slab(x, y - 33, 26, 18, "#fff8e8"); p.rect(x + 2, y - 31, 22, 14, "#86c5ea");
    p.rect(x + 4, y - 29, 7, 4, "#d5effb"); p.rect(x + 12, y - 31, 2, 14, "#fff8e8");
  }

  function build() {
    const { layout, rooms: list } = office;
    rooms = new Map(list.map((r) => [r.slug, r]));
    floor = makeCanvas(px(layout.width) + 2 * MX, px(layout.height) + MY + MB);
    const p = painter(floor.getContext("2d"), MX, MY);
    p.rect(-MX, -MY, floor.width, floor.height, NIGHT);
    things = [];
    const put = (y, name, x, at, color) => things.push({ y, name, x, at, color });

    for (const b of layout.blocks) {
      const y = px(b.y), w = b.cols * 192, h = px(b.height), cy = px(b.corridorY), ch = px(CORRIDOR);
      p.rect(-5, y - 39, w + 10, h + 45, INK); p.rect(-4, y - 38, w + 8, h + 43, "#e2d3b6");
      for (let k = 0; k * 12 < w; k++) for (let j = 0; j * 12 < ch; j++) p.rect(k * 12, cy + j * 12, 12, 12, (k + j) % 2 ? "#9aa7c2" : "#92a0bc");
      p.rect(0, cy + 18, w, 28, "#5f6f9c"); p.rect(0, cy + 20, w, 24, "#6b7cab");
      p.rect(-5, cy + 6, 5, 40, "#6b7cab");                                     // entrance
      put(b.coffee.y - 0.1, "coffee", px(b.coffee.x), px(b.coffee.y));
      if (b.cols > 1) put(b.corridorY + 0.8, "plant", 9.2 * U, cy + 19);
    }
    for (const s of layout.slots) {
      const x = px(s.x), y = px(s.y), h = px(s.depth), room = rooms.get(s.slug);
      const color = s.kind === "manager" ? "#b5485d" : room ? room.color : EMPTY, lit = s.kind !== "plot";
      if (lit) roomFloor(p, x, y, h, color); else plotFloor(p, x, y, h);
      const face = lit ? shade(color, 1.05) : EMPTY;
      if (s.row === 0) wallFace(p, x, 192, y, face);
      else {
        p.rect(x + 72, y - 38, 48, 38, lit ? "#c8a273" : "#39415c");
        wallFace(p, x, 72, y, face); wallFace(p, x + 120, 72, y, face);
        p.rect(x + 69, y - 40, 3, 40, "#7a4a35"); p.rect(x + 120, y - 40, 3, 40, "#7a4a35"); p.rect(x + 69, y - 42, 54, 4, "#8c5740");
      }
      if (s.row === 0) {                                                        // wall to the corridor
        put(s.y + s.depth + 0.05, "lowWall", x, y + h); put(s.y + s.depth + 0.05, "lowWall", x + 120, y + h);
      }
      if (s.col > 0) { p.rect(x - 3, y - 39, 6, h + 39, INK); p.rect(x - 2, y - 38, 4, h + 37, CREAM); }
      if (!lit) continue;
      const theme = s.kind === "manager" ? "manager" : room.theme;
      windowAt(p, x + 124, y);
      if (theme === "living") windowAt(p, x + 10, y);
      put(s.y + 0.5, "bookcase", x + 150, y + 6, color);
      put(s.y + 0.45, theme, x + 8, y + 10);
      put(s.y + s.depth - 0.4, "plant", x + 12, y + h - 8);
      put(s.y + s.depth - 0.4, "plant", x + 180, y + h - 8);
      for (let d = 0; d < s.desks; d++) { const seat = seatOf(s, d); put(seat.y + 0.5, "desk", px(seat.x), px(seat.y)); }
    }
    things.sort((a, b) => a.y - b.y);
  }

  // ---------- people ----------
  function drawPerson(p, w, color, time, frozen) {
    const x = px(w.x), y = px(w.y), seated = w.state === "seated";
    const breathe = seated && !frozen && Math.sin(time * 2.6 + w.phase) > 0 ? 1 : 0;
    if (seated) drawStamp(lg, "chair", x + p.ox, y + p.oy); else p.rect(x - 8, y - 1, 16, 3, "#0003");
    lg.drawImage(sprite(w.look, color, w.dir, w.frame), p.ox + x - 13, p.oy + y - 36 + breathe);
    if (!frozen && w.dir === "down" && (time + w.phase * 3) % 4 < 0.12) {       // blink
      p.rect(x - 4, y - 23 + breathe, 2, 2, "#2a2230"); p.rect(x + 2, y - 23 + breathe, 2, 2, "#2a2230");
    }
    if (w.state === "break" && w.wait > 0) { p.rect(x + 6, y - 12, 5, 5, "#fff"); p.rect(x + 7, y - 12, 3, 1, "#6b4226"); }
  }

  function camera() {
    const fitScale = Math.min(width / floor.width, height / floor.height);
    scale = fitScale * zoom;
    const ex = Math.max(0, (floor.width * scale - width) / 2), ey = Math.max(0, (floor.height * scale - height) / 2);
    panX = Math.max(-ex, Math.min(ex, panX)); panY = Math.max(-ey, Math.min(ey, panY));
    left = (width - floor.width * scale) / 2 + panX; top = (height - floor.height * scale) / 2 + panY;
  }

  function draw(crew, urgency, time, frozen = false) {
    const box = canvas.getBoundingClientRect(), ratio = window.devicePixelRatio || 1;
    if (!office || !box.width || !box.height) return;
    if (width !== box.width || height !== box.height || dpr !== ratio) {
      width = box.width; height = box.height; dpr = ratio;
      canvas.width = Math.round(width * dpr); canvas.height = Math.round(height * dpr);
    }
    camera();
    // (1) visible art pixels
    const x0 = Math.max(0, Math.floor(-left / scale)), y0 = Math.max(0, Math.floor(-top / scale));
    const vw = Math.min(floor.width, Math.ceil((width - left) / scale)) - x0, vh = Math.min(floor.height, Math.ceil((height - top) / scale)) - y0;
    if (vw <= 0 || vh <= 0) return;
    if (low.width !== vw || low.height !== vh) { low.width = vw; low.height = vh; }
    lg.drawImage(floor, x0, y0, vw, vh, 0, 0, vw, vh);
    const ox = MX - x0, oy = MY - y0, p = { ...painter(lg, ox, oy), ox, oy };
    const seen = (x, y) => x + ox > -80 && x + ox < vw + 80 && y + oy > -60 && y + oy < vh + 60;

    const atDesk = new Map();
    const manager = office.layout.slots[0], boss = { ...seatOf(manager, 0), look: MANAGER_LOOK, dir: "down", frame: 0, state: "seated", phase: 1, desk: 0, slot: manager, boss: true };
    people = [...crew.workers, boss];
    const moving = [];
    for (const w of people) {
      if (w.state !== "leaving") { const s = seatOf(w.slot, w.desk); atDesk.set(`${px(s.x)},${px(s.y)}`, w); }
      if (seen(px(w.x), px(w.y))) moving.push({ y: w.y + 0.05, w });
    }
    moving.sort((a, b) => a.y - b.y);
    let next = 0;
    const peopleUpTo = (y) => {
      for (; next < moving.length && moving[next].y <= y; next++) {
        const { w } = moving[next];
        drawPerson(p, w, w.boss ? "#3a3f58" : rooms.get(w.slug).color, time, frozen);
      }
    };
    for (const t of things) {
      peopleUpTo(t.y);
      if (!seen(t.x, t.at)) continue;
      drawStamp(lg, t.name, t.x + ox, t.at + oy, t.color);
      const w = t.name === "desk" && atDesk.get(`${t.x},${t.at}`);
      if (!w) continue;
      const here = w.state === "seated";
      drawStamp(lg, "laptop", t.x + ox, t.at + oy, here ? "on" : "off");
      if (here) {                                                               // typing hands
        const k = frozen ? 0 : Math.floor(time * 8 + w.phase) % 2, look = sprite(w.look, "#000000", "down", 0);
        lg.drawImage(look, 6, 27, 2, 2, t.x + ox - 11, t.at + oy - 3 - k, 3, 3);
        lg.drawImage(look, 6, 27, 2, 2, t.x + ox + 8, t.at + oy - 4 + k, 3, 3);
      }
    }
    peopleUpTo(Infinity);

    // (2) and (3)
    const n = Math.min(MAX_SCALE, Math.ceil(scale * dpr - 0.01));
    let src = low;
    if (n > 1) {
      if (mid.width !== vw * n || mid.height !== vh * n) { mid.width = vw * n; mid.height = vh * n; }
      mg.imageSmoothingEnabled = false; mg.drawImage(low, 0, 0, vw * n, vh * n);
      src = mid;
    }
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, width, height);
    g.imageSmoothingEnabled = true; g.imageSmoothingQuality = "high";
    g.drawImage(src, left + x0 * scale, top + y0 * scale, vw * scale, vh * scale);
    drawSigns();
    for (const w of crew.workers) drawMark(w, urgency.get(w.key), frozen ? 0 : time);
  }

  // ---------- signs and marks, in screen pixels ----------
  const toX = (artX) => left + (artX + MX) * scale, toY = (artY) => top + (artY + MY) * scale;

  function fitted(text, max) {
    if (g.measureText(text).width <= max) return text;
    const chars = [...text];
    while (chars.length > 1 && g.measureText(chars.join("") + "…").width > max) chars.pop();
    return chars.join("") + "…";
  }
  function drawSigns() {
    signs = [];
    g.textAlign = "center"; g.textBaseline = "middle";
    const size = Math.max(10, Math.min(22, 9 * scale));
    g.font = `600 ${size}px ${FONT}`;
    for (const s of office.layout.slots) {
      const room = rooms.get(s.slug), { labels } = office;
      const count = room ? (s.overflow ? ` · ${s.desks} +${s.overflow}` : room.waiting ? ` · ${room.waiting}` : "") : "";
      const max = 180 * scale - size * 1.4 - g.measureText(count).width;
      const text = fitted(room ? room.name : s.kind === "manager" ? labels.manager : labels.plot, max) + count;
      const w = g.measureText(text).width + size * 1.4, h = size * 1.75;
      const x = toX(px(s.x) + 96), y = toY(px(s.y) - (s.row ? 37 : 25));
      g.fillStyle = s.kind === "plot" ? "#48516d" : shade(room ? room.color : "#b5485d", 0.6);
      g.beginPath(); g.roundRect(x - w / 2, y - h / 2, w, h, size * 0.45); g.fill();
      g.fillStyle = "#fff"; g.fillText(text, x, y);
      signs.push({ x: x - w / 2, y: y - h / 2, w, h, slot: s });
    }
  }
  function drawMark(w, urgency, time) {
    const x = toX(px(w.x)), k = Math.max(0.75, Math.min(2, scale / 1.5));
    let y = toY(px(w.y) - 42) - 7 * k;
    if (w.key === selected) {
      g.fillStyle = "#ffd24a"; g.beginPath(); g.moveTo(x - 6 * k, y - 24 * k); g.lineTo(x + 6 * k, y - 24 * k); g.lineTo(x, y - 16 * k); g.fill();
    }
    const plate = (color) => { g.fillStyle = color; g.beginPath(); g.roundRect(x - 9 * k, y - 10 * k, 18 * k, 18 * k, 5 * k); g.fill(); };
    const line = (...pts) => { g.beginPath(); pts.forEach(([a, b], i) => g[i ? "lineTo" : "moveTo"](x + a * k, y + b * k)); g.stroke(); };
    g.lineWidth = 2.2 * k; g.lineCap = "round"; g.strokeStyle = "#fff";
    const tick = () => { plate("#23935a"); line([-4, -1], [-1, 2], [4, -5]); };
    if (w.state === "leaving") {
      if (w.mark === "done") tick();
      return;
    }
    if (w.state !== "seated" || !urgency) return;
    if (urgency === "done") return tick();
    y += Math.sin(time * 3 + w.phase) * 1.5;
    if (urgency === "over") { plate("#cf3f36"); line([0, -6], [0, 0]); line([0, 4], [0, 4.1]); }
    else {
      plate("#f2b632"); g.strokeStyle = "#33240a"; g.lineWidth = 1.6 * k;
      g.beginPath(); g.arc(x, y - k, 5.5 * k, 0, 7); g.stroke(); line([0, -4], [0, -1], [2.4, -1]);
    }
  }

  return {
    setOffice(next) { office = next; build(); },
    setSelected(key) { selected = key; },
    draw,
    fit() { zoom = 1; panX = panY = 0; },
    zoom(factor, clientX, clientY) {
      if (!floor) return;
      const box = canvas.getBoundingClientRect(), fitScale = Math.min(width / floor.width, height / floor.height);
      const before = zoom;
      zoom = Math.max(1, Math.min(Math.max(1, MAX_SCALE / fitScale), zoom * factor));
      const dx = (clientX ?? box.left + width / 2) - box.left - width / 2, dy = (clientY ?? box.top + height / 2) - box.top - height / 2;
      panX = dx - (dx - panX) * zoom / before; panY = dy - (dy - panY) * zoom / before;
    },
    pan(dx, dy) { panX += dx; panY += dy; },
    hit(clientX, clientY) {
      if (!office) return null;
      const box = canvas.getBoundingClientRect(), x = clientX - box.left, y = clientY - box.top;
      const ax = (x - left) / scale - MX, ay = (y - top) / scale - MY;          // art pixels
      const person = people.filter((w) => Math.abs(ax - px(w.x)) <= 13 && ay >= px(w.y) - 38 && ay <= px(w.y) + 14).sort((a, b) => b.y - a.y)[0];
      if (person) return person.boss ? { kind: "manager" } : { kind: "worker", key: person.key };
      const sign = signs.find((s) => x >= s.x && x <= s.x + s.w && y >= s.y && y <= s.y + s.h);
      const slot = sign ? sign.slot : office.layout.slots.find((s) => s.kind !== "room" && ax >= px(s.x) && ax <= px(s.x) + 192 && ay >= px(s.y) && ay <= px(s.y + s.depth));
      if (!slot) return null;
      return slot.kind === "room" ? { kind: "sign", slug: slot.slug } : { kind: slot.kind };
    },
  };
}
