import test from "node:test";
import assert from "node:assert/strict";
import { SKIN, HAIR, EYES, CLOTH, OUTFITS, HAIRSTYLES, MANAGER_LOOK, autoLook, randomLook } from "../../dashboard/web/looks.js";

const SIZES = { hair: HAIRSTYLES.length, hairColor: HAIR.length, eyes: EYES.length, outfit: OUTFITS.length,
                outfitColor: CLOTH.length, skin: SKIN.length };
const titles = Array.from({ length: 500 }, (_, i) => `Görev ${i}`);

test("palette sizes match LOOK_SIZES in staff.py", () => {
  assert.deepEqual(SIZES, { hair: 5, hairColor: 9, eyes: 5, outfit: 7, outfitColor: 9, skin: 6 });
});
test("automatic looks are stable and use only the first three skin tones", () => {
  assert.deepEqual(autoLook("Ödev", "school"), autoLook("Ödev", "school"));
  const looks = titles.map((x) => autoLook(x, "lab"));
  assert.deepEqual([...new Set(looks.map((l) => l.skin))].sort(), [0, 1, 2]);
  assert.equal(new Set(looks.map((l) => l.hair)).size, 5);
  assert.ok(looks.every((l) => l.outfitColor === null));
  assert.ok(looks.every((l) => (l.hair === 4) === (l.hairColor >= 5)));
});
test("the theme decides only the outfit", () => {
  const want = { school: 0, workshop: 1, lab: 2, health: 2, living: 3, work: 4, plain: 5, sports: 6 };
  for (const [theme, outfit] of Object.entries(want))
    assert.deepEqual(autoLook("x", theme), { ...autoLook("x", "school"), outfit });
});
test("random looks stay in range and can be anything in range", () => {
  for (const r of [0, 0.5, 0.999999]) {
    const l = randomLook(() => r);
    for (const k of Object.keys(SIZES)) assert.ok(Number.isInteger(l[k]) && l[k] >= 0 && l[k] < SIZES[k], k);
  }
  assert.deepEqual(Object.keys(MANAGER_LOOK).sort(), Object.keys(SIZES).sort());
});
