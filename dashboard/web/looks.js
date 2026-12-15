// What a character looks like, as numbers into these palettes. No DOM access.
// The number of choices must match LOOK_SIZES in dashboard/staff.py.

export const SKIN = ["#fbe0c8", "#f6d3b3", "#ecc19a", "#d19a6c", "#a8714b", "#7d5136"];
export const HAIR = ["#33241e", "#7a4a2a", "#d09a48", "#1d1c26", "#a3452f", "#b9b4b0", "#8a6fd0", "#d97fa8", "#4f9aa8"];
export const EYES = ["#3a2a24", "#7a4a24", "#3f8f55", "#3f7fd0", "#7d8798"];
export const CLOTH = ["#4f7fd9", "#e2703a", "#8a63c9", "#3f9d6b", "#c9485b", "#2f9aa8", "#e8b83a", "#d97fa8", "#3a3f58"];
export const HAIRSTYLES = ["short", "long", "bun", "curly", "scarf"];
export const OUTFITS = ["backpack", "engineer", "coat", "headphones", "suit", "sweater", "tracksuit"];

const SCARF = HAIRSTYLES.indexOf("scarf");
const FIRST_SCARF_COLOR = 5;     // HAIR[0..4] are hair colors, the rest suits a scarf better
const THEME_OUTFIT = { school: 0, workshop: 1, lab: 2, health: 2, living: 3, work: 4, plain: 5, sports: 6 };

export const MANAGER_LOOK = { hair: 0, hairColor: 1, eyes: 0, outfit: 4, outfitColor: 8, skin: 1 };

function hash(s) {                // FNV-1a
  let h = 2166136261;
  for (const c of s) { h ^= c.codePointAt(0); h = Math.imul(h, 16777619); }
  h ^= h >>> 15; h = Math.imul(h, 2246822507); h ^= h >>> 13;   // spread similar titles
  return h >>> 0;
}

// The look of a worker nobody edited: always the same for the same task title.
export function autoLook(title, theme) {
  let h = hash(title);
  const pick = (n) => { const v = h % n; h = Math.floor(h / n); return v; };
  const hair = pick(HAIRSTYLES.length);
  return {
    hair,
    hairColor: hair === SCARF ? FIRST_SCARF_COLOR + pick(HAIR.length - FIRST_SCARF_COLOR) : pick(FIRST_SCARF_COLOR),
    eyes: pick(EYES.length), outfit: THEME_OUTFIT[theme] ?? THEME_OUTFIT.plain, outfitColor: null, skin: pick(3),
  };
}

export function randomLook(random = Math.random) {
  const pick = (list) => Math.floor(random() * list.length);
  return { hair: pick(HAIRSTYLES), hairColor: pick(HAIR), eyes: pick(EYES), outfit: pick(OUTFITS),
           outfitColor: pick(CLOTH), skin: pick(SKIN) };
}
