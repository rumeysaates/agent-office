// Draws the characters: 24x38 pixels plus a one-pixel dark outline, cached per look and pose.
import { SKIN, HAIR, EYES, CLOTH, HAIRSTYLES, OUTFITS } from "./looks.js";

export const SPRITE_W = 26, SPRITE_H = 40;
const W = 24, H = 38, INK = "#2a1f2e", DARK = "#2a2230";
const cache = new Map();

export function shade(hex, k) {
  return "#" + [1, 3, 5].map((i) =>
    Math.max(0, Math.min(255, Math.round(parseInt(hex.slice(i, i + 2), 16) * k))).toString(16).padStart(2, "0")).join("");
}
export function makeCanvas(w, h) {
  const c = document.createElement("canvas");
  c.width = w; c.height = h;
  return c;
}

// dir: "down" | "up" | "left" | "right"; frame: 0-3 (0 and 2 stand, 1 and 3 step)
export function sprite(look, roomColor, dir, frame) {
  const color = look.outfitColor === null ? roomColor : CLOTH[look.outfitColor];
  const key = [look.hair, look.hairColor, look.eyes, look.outfit, color, look.skin, dir, frame].join();
  let out = cache.get(key);
  if (!out) {
    if (cache.size > 4000) cache.clear();
    out = dir === "left" ? mirrored(sprite(look, roomColor, "right", frame)) : outlined(paint(look, color, dir, frame));
    cache.set(key, out);
  }
  return out;
}

function mirrored(src) {
  const c = makeCanvas(src.width, src.height), g = c.getContext("2d");
  g.translate(src.width, 0); g.scale(-1, 1); g.drawImage(src, 0, 0);
  return c;
}

function outlined(src) {
  const out = makeCanvas(SPRITE_W, SPRITE_H), g = out.getContext("2d");
  const px = src.getContext("2d").getImageData(0, 0, W, H).data;
  const on = (x, y) => x >= 0 && y >= 0 && x < W && y < H && px[(y * W + x) * 4 + 3] > 0;
  g.fillStyle = INK;
  for (let y = -1; y <= H; y++)
    for (let x = -1; x <= W; x++)
      if (!on(x, y) && (on(x + 1, y) || on(x - 1, y) || on(x, y + 1) || on(x, y - 1))) g.fillRect(x + 1, y + 1, 1, 1);
  g.drawImage(src, 1, 1);
  return out;
}

function paint(look, color, dir, frame) {
  const canvas = makeCanvas(W, H), g = canvas.getContext("2d", { willReadFrequently: true });
  const step = frame === 1 ? 1 : frame === 3 ? -1 : 0;
  const lift = 1 - Math.abs(step);                       // the body sinks one pixel on a step
  const raw = (x, y, w, h, c) => { g.fillStyle = c; g.fillRect(x, y, w, h); };
  const p = {
    raw, rect: (x, y, w, h, c) => raw(x, y + lift, w, h, c),
    side: dir === "right", front: dir === "down", back: dir === "up", step, color,
    outfit: OUTFITS[look.outfit], hairstyle: HAIRSTYLES[look.hair],
    skin: SKIN[look.skin], hair: HAIR[look.hairColor], eye: EYES[look.eyes],
  };
  legs(p); torso(p); arms(p); head(p); hair(p); extras(p);
  return canvas;
}

function legs({ raw, side, step, outfit, color }) {
  const pants = { backpack: "#39456b", engineer: color, coat: "#4b5168", headphones: "#5b4a3d",
                  suit: shade(color, 0.8), sweater: "#39456b", tracksuit: shade(color, 0.9) }[outfit];
  const dark = shade(pants, 0.8), shoe = outfit === "suit" ? "#1f1b22" : "#f1ede2";
  if (side) {
    const a = step * 3;
    raw(9 - a, 28, 4, 6, dark); raw(8 - a, 33, 6, 2, shade(shoe, 0.8));
    raw(11 + a, 28, 4, 6, pants); raw(11 + a, 33, 6, 2, shoe);
    if (outfit === "tracksuit") raw(12 + a, 28, 1, 5, "#f4efe2");
  } else {
    raw(8, 28, 4, step > 0 ? 4 : 6, pants); raw(8, step > 0 ? 31 : 33, 4, 2, shoe);
    raw(12, 28, 4, step < 0 ? 4 : 6, dark); raw(12, step < 0 ? 31 : 33, 4, 2, shade(shoe, 0.85));
    if (outfit === "tracksuit") { raw(8, 28, 1, 3, "#f4efe2"); raw(15, 28, 1, 3, "#f4efe2"); }
  }
}

function torso({ rect, side, front, back, outfit, color }) {
  const top = outfit === "coat" ? "#f4f3ee" : color, dark = shade(top, 0.8);
  const red = "#c94f4f", cream = "#f4efe2", x = side ? 8 : 7, w = side ? 9 : 10;
  if (outfit === "backpack" && side) rect(4, 19, 5, 8, red);
  rect(x, 18, w, 10, top);
  rect(side ? 8 : 15, 18, 2, 10, dark);
  rect(x, 27, w, 1, dark);
  if (!side) rect(8, 18, 2, 1, shade(top, 1.14));
  if (outfit === "backpack") {
    if (front) { rect(8, 18, 1, 8, red); rect(15, 18, 1, 8, red); rect(11, 19, 2, 3, "#f5f1e6"); }
    if (back) { rect(7, 18, 10, 9, red); rect(8, 22, 8, 4, "#a83e40"); rect(11, 23, 2, 1, "#ffd56a"); }
  } else if (outfit === "engineer") {
    if (front) { rect(9, 18, 6, 3, cream); rect(9, 18, 1, 4, dark); rect(14, 18, 1, 4, dark); rect(10, 23, 4, 3, dark); }
    rect(x, 26, w, 1, "#7a4a2a");
  } else if (outfit === "coat" && front) {
    rect(10, 18, 4, 9, color); rect(9, 18, 1, 5, "#d6d4cf"); rect(14, 18, 1, 5, "#d6d4cf");
    rect(14, 23, 2, 2, "#cfccc4"); rect(15, 21, 1, 2, "#4f7fd9");
  } else if (outfit === "headphones" && front) {
    rect(9, 22, 6, 1, "#e9f4dc"); rect(9, 24, 6, 1, "#e9f4dc");
  } else if (outfit === "suit" && front) {
    rect(10, 18, 4, 5, "#fbf8ef"); rect(11, 19, 2, 6, "#c8374a");
  } else if (outfit === "sweater") {
    rect(x, 21, w, 1, cream); rect(x, 24, w, 1, cream);
  } else if (outfit === "tracksuit") {
    if (front) { rect(12, 18, 1, 9, cream); rect(9, 18, 6, 1, cream); }
    if (back) rect(9, 21, 6, 2, cream);
  }
}

function arms({ rect, side, step, outfit, color, skin }) {
  const top = outfit === "coat" ? "#f4f3ee" : color, dark = shade(top, 0.8);
  if (side) {
    const x = 11 - step * 2;
    rect(x, 19, 3, 6, dark); rect(x, 25, 3, 2, skin);
    if (outfit === "tracksuit") rect(x + 1, 19, 1, 6, "#f4efe2");
    return;
  }
  const left = Math.max(0, -step), right = Math.max(0, step);
  rect(5, 19 + left, 2, 6, top); rect(5, 25 + left, 2, 2, skin);
  rect(17, 19 + right, 2, 6, dark); rect(17, 25 + right, 2, 2, shade(skin, 0.84));
  if (outfit === "tracksuit") { rect(5, 19 + left, 1, 6, "#f4efe2"); rect(18, 19 + right, 1, 6, "#f4efe2"); }
}

function head({ rect, side, front, skin, eye }) {
  const dx = side ? 1 : 0, dark = shade(skin, 0.84);
  rect(7 + dx, 6, 10, 12, skin); rect(6 + dx, 7, 12, 9, skin);
  if (front) {
    rect(8, 17, 8, 1, dark);
    for (const x of [8, 14]) { rect(x, 11, 2, 3, DARK); rect(x, 12, 2, 2, eye); rect(x, 11, 1, 1, "#fff"); }
    rect(6, 14, 2, 1, "#ee9a86"); rect(16, 14, 2, 1, "#ee9a86"); rect(11, 15, 2, 1, "#a4493f");
  }
  if (side) {
    rect(15, 11, 2, 3, DARK); rect(15, 12, 2, 2, eye); rect(16, 11, 1, 1, "#fff");
    rect(14, 14, 2, 1, "#ee9a86"); rect(18, 13, 1, 1, dark); rect(10, 12, 2, 2, dark);
  }
}

function hair({ rect, side, front, back, hairstyle, hair: c }) {
  const dx = side ? 1 : 0, light = shade(c, 1.35), dark = shade(c, 0.75);
  if (hairstyle === "scarf") {
    rect(6 + dx, 3, 12, 4, c); rect(5 + dx, 5, 3, 14, c);
    if (!side) rect(16, 5, 3, 14, dark);
    rect(7, 17, 10, 4, c); rect(8, 20, 8, 1, dark); rect(8, 3, 5, 1, shade(c, 1.15));
    if (back) rect(6, 4, 12, 15, c);
    if (side) rect(6, 5, 6, 14, c);
    return;
  }
  rect(7 + dx, 3, 10, 1, c); rect(6 + dx, 4, 12, 4, c);
  if (front) { rect(5, 5, 2, 6, c); rect(17, 5, 2, 6, dark); rect(7, 8, 4, 1, c); rect(7, 9, 2, 1, c); rect(14, 8, 3, 1, dark); }
  if (side) { rect(5, 5, 6, 9, c); rect(13, 8, 5, 1, c); rect(5, 12, 4, 3, dark); }
  if (back) { rect(5, 5, 14, 9, c); rect(6, 14, 12, 2, dark); }
  rect(9, 4, 5, 1, light);
  if (hairstyle === "long") {
    if (front) { rect(4, 7, 3, 13, c); rect(17, 7, 3, 13, dark); }
    if (back) rect(5, 8, 14, 13, c);
    if (side) rect(4, 7, 5, 14, c);
  } else if (hairstyle === "bun") {
    const x = side ? 4 : 9, y = side ? 2 : 0;
    rect(x, y, 6, 4, c); rect(x + 1, y, 3, 1, light);
  } else if (hairstyle === "curly") {
    rect(4, 4, 3, 8, c); if (!side) rect(17, 4, 3, 8, dark);
    rect(6, 1, 4, 4, c); rect(11, 0, 5, 4, c); rect(15, 2, 4, 4, dark); rect(7, 2, 2, 1, light); rect(12, 1, 2, 1, light);
  }
}

function extras({ rect, side, front, outfit, hairstyle }) {
  const dx = side ? 1 : 0;
  if (outfit === "engineer") {                                      // hard hat
    const y = "#ffcf3f";
    rect(6 + dx, 1, 12, 5, y); rect(8 + dx, 0, 8, 1, y); rect(5, 6, side ? 16 : 14, 2, shade(y, 0.84)); rect(9 + dx, 1, 2, 4, "#fff0a8");
  } else if (outfit === "coat") {                                   // glasses
    const frame = (x) => { rect(x, 10, 4, 1, "#3b3550"); rect(x, 14, 4, 1, "#3b3550"); rect(x, 10, 1, 5, "#3b3550"); rect(x + 3, 10, 1, 5, "#3b3550"); };
    if (front) { frame(7); frame(13); rect(11, 12, 2, 1, "#3b3550"); }
    if (side) { frame(14); rect(9, 12, 5, 1, "#3b3550"); }
  } else if (outfit === "headphones") {
    const red = "#e7574f", dark = "#b9403d";
    rect(7 + dx, hairstyle === "curly" ? 0 : 1, 10, 2, red);
    if (side) rect(9, 9, 4, 5, red); else { rect(4, 9, 3, 5, red); rect(17, 9, 3, 5, dark); }
  } else if (outfit === "tracksuit" && hairstyle !== "scarf") {      // headband
    rect(6 + dx, 7, 12, 2, "#f4efe2"); rect(6 + dx, 8, 12, 1, "#c94f4f");
  }
}
