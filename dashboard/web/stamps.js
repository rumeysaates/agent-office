// Furniture as small cached pictures. Each stamp is drawn once per color and then copied.
// Coordinates are art pixels; (0, 0) is the point that stands on the floor.
import { makeCanvas } from "./sprites.js";

const INK = "#2a1f2e", PAD = 2;
const cache = new Map();

// [left, top, right, bottom] around the standing point, and the drawing itself.
const STAMPS = {
  desk: [-22, -4, 22, 16, (p) => {
    p.slab(-22, -4, 44, 20, "#b87b4b"); p.rect(-22, -4, 44, 12, "#dba56c"); p.rect(-22, -4, 44, 1, "#eec08a");
    p.rect(-20, 10, 12, 5, "#a0683e"); p.rect(8, 10, 12, 5, "#a0683e"); p.rect(-15, 12, 3, 1, "#ffe0a0"); p.rect(13, 12, 3, 1, "#ffe0a0");
  }],
  laptop: [-9, -9, 9, 3, (p, color) => {
    const on = color === "on";
    p.slab(-8, -9, 16, 10, on ? "#dde5ef" : "#9aa5b8"); p.rect(-8, -9, 16, 1, "#fff");
    p.rect(-1, -5, 2, 2, on ? "#6fd0ff" : "#6b7690"); p.rect(-9, 1, 18, 2, "#8793a8");
  }],
  chair: [-9, -18, 9, -2, (p) => p.slab(-9, -18, 18, 16, "#4a5270")],
  bookcase: [0, -42, 36, 0, (p, color) => {
    p.slab(0, -42, 36, 42, "#8a5a38");
    for (let i = 0; i < 3; i++) {
      p.rect(3, -39 + i * 13, 30, 10, "#5d3a25");
      for (let x = 4, j = i * 3; x < 30; x += j % 4 === 3 ? 6 : 4, j++) {
        const h = 6 + (j * 5) % 4;
        p.rect(x, -29 + i * 13 - h, 3, h, [color, "#e8c15a", "#e6e0d0", "#c9574f", "#5aa38d"][j % 5]);
      }
    }
  }],
  plant: [-10, -30, 10, 1, (p) => {
    p.slab(-5, -9, 10, 9, "#c4683f"); p.rect(-5, -9, 10, 2, "#dd8355");
    p.rect(-9, -22, 7, 9, "#3c8a52"); p.rect(3, -24, 7, 10, "#4aa264"); p.rect(-4, -30, 8, 21, "#2f7444"); p.rect(-2, -28, 3, 14, "#5cb877");
  }],
  lowWall: [0, -10, 72, 2, (p) => { p.slab(0, -10, 72, 12, "#d9c9aa"); p.rect(0, -10, 72, 5, "#fffaf0"); }],
  coffee: [0, -34, 44, 0, (p) => {
    p.slab(0, -18, 44, 18, "#7a5540"); p.rect(0, -18, 44, 5, "#a87a58"); p.slab(5, -34, 14, 17, "#3b4258");
    p.rect(8, -30, 8, 4, "#6fd0ff"); p.rect(10, -22, 4, 3, "#fff");
    for (let k = 0; k < 3; k++) p.rect(25 + k * 6, -22, 4, 4, "#fff");
  }],
  school: [0, -48, 40, 0, (p) => {
    p.slab(0, -48, 40, 24, "#a8784a"); p.rect(2, -46, 36, 20, "#2f5d4d");
    p.rect(5, -42, 14, 1, "#dcebdd"); p.rect(5, -38, 20, 1, "#dcebdd"); p.rect(5, -34, 10, 1, "#dcebdd"); p.rect(26, -42, 8, 8, "#4f8a73");
  }],
  work: [0, -48, 40, 0, (p) => {
    p.slab(2, -34, 20, 34, "#8d97ad"); p.rect(2, -34, 20, 3, "#b3bccd");
    for (let k = 0; k < 3; k++) { p.rect(4, -30 + k * 10, 16, 8, "#a3adc2"); p.rect(10, -27 + k * 10, 4, 1, "#4b5168"); }
    p.slab(27, -47, 12, 12, "#fffdf6"); p.rect(33, -45, 1, 5, "#3b3550"); p.rect(33, -41, 4, 1, "#c8374a");
  }],
  health: [0, -46, 40, 0, (p) => {
    p.slab(2, -46, 20, 20, "#fbfaf5"); p.rect(10, -42, 4, 12, "#d8434f"); p.rect(6, -38, 12, 4, "#d8434f");
    p.slab(26, -5, 14, 5, "#dfe5ee"); p.rect(31, -26, 3, 21, "#a3adc2"); p.slab(27, -33, 11, 8, "#f4f7fb"); p.rect(32, -31, 1, 4, "#d8434f");
  }],
  sports: [0, -24, 42, 0, (p) => {
    p.rect(1, -20, 3, 20, "#4b5168"); p.rect(25, -20, 3, 20, "#4b5168");
    for (const y of [-18, -8]) {
      p.rect(0, y + 5, 29, 2, "#6b7690");
      for (const x of [4, 15]) { p.rect(x, y, 3, 6, "#2f3648"); p.rect(x + 3, y + 2, 4, 2, "#c5ccd8"); p.rect(x + 7, y, 3, 6, "#2f3648"); }
    }
    p.slab(32, -10, 10, 10, "#e8863a"); p.rect(36, -10, 1, 10, "#8c4a1c"); p.rect(32, -6, 10, 1, "#8c4a1c");
  }],
  living: [-2, -24, 46, 0, (p) => {
    p.slab(0, -24, 44, 12, "#2f7d55"); p.slab(0, -13, 44, 11, "#4bb07c"); p.rect(21, -13, 1, 11, "#368a5f");
    p.rect(-2, -18, 5, 16, "#3a9466"); p.rect(41, -18, 5, 16, "#3a9466"); p.rect(6, -20, 9, 8, "#ffd56a");
  }],
  lab: [0, -38, 40, 0, (p) => {
    p.slab(0, -20, 40, 20, "#b9bfd0"); p.rect(0, -20, 40, 4, "#e1e5ee");
    p.rect(5, -31, 6, 11, "#8fd3e8"); p.rect(5, -26, 6, 6, "#5cc08a"); p.rect(15, -28, 8, 8, "#f1b7d8"); p.rect(17, -33, 4, 5, "#e6eef5");
    p.rect(29, -36, 3, 16, "#4b5168"); p.rect(27, -38, 8, 4, "#4b5168"); p.rect(26, -23, 9, 3, "#4b5168");
  }],
  workshop: [0, -44, 40, 0, (p) => {
    p.slab(6, -8, 26, 8, "#5b647c"); p.slab(13, -36, 12, 28, "#f4efe2"); p.rect(21, -36, 4, 28, "#d4cdbd");
    p.rect(15, -40, 8, 4, "#e2703a"); p.rect(17, -44, 4, 4, "#e2703a"); p.rect(16, -30, 6, 6, "#5aa9d6");
    p.rect(9, -16, 4, 9, "#e2703a"); p.rect(25, -16, 4, 9, "#b9532a");
  }],
  plain: [0, -40, 34, 0, (p) => {
    p.slab(3, -40, 28, 16, "#5c4433"); p.rect(5, -38, 24, 12, "#8fd3e8"); p.rect(5, -31, 24, 5, "#5cb877");
  }],
  manager: [0, -48, 42, 0, (p) => {
    p.slab(0, -48, 42, 24, "#5c4433"); p.rect(2, -46, 38, 20, "#fbf6ea");
    [[5, "#4f7fd9"], [9, "#e2703a"], [7, "#8a63c9"], [13, "#3f9d6b"], [15, "#b5485d"]].forEach(([h, c], k) => p.rect(6 + k * 7, -29 - h, 4, h, c));
  }],
};

export function painter(g, ox = 0, oy = 0) {
  const rect = (x, y, w, h, c) => { g.fillStyle = c; g.fillRect(ox + x, oy + y, w, h); };
  return { rect, slab: (x, y, w, h, c) => { rect(x - 1, y - 1, w + 2, h + 2, INK); rect(x, y, w, h, c); } };
}

export function drawStamp(g, name, x, y, color = "") {
  const key = name + color, [left, top, right, bottom, paint] = STAMPS[name];
  let c = cache.get(key);
  if (!c) {
    c = makeCanvas(right - left + 2 * PAD, bottom - top + 2 * PAD);
    paint(painter(c.getContext("2d"), PAD - left, PAD - top), color);
    cache.set(key, c);
  }
  g.drawImage(c, Math.round(x) + left - PAD, Math.round(y) + top - PAD);
}
