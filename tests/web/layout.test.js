import test from "node:test";
import assert from "node:assert/strict";
import { desksFor, computeLayout, seatOf } from "../../dashboard/web/layout.js";

const rooms = (...open) => open.map((n, i) => ({ slug: "r" + i, open: n }));
const kinds = (l) => l.slots.map((s) => s.kind[0]).join("");

test("desks grow in rows of two from 4 to 12", () => {
  assert.deepEqual([0, 4, 5, 12, 40].map(desksFor), [4, 4, 6, 12, 12]);
  assert.equal(computeLayout(rooms(40)).slots[1].overflow, 28);
  assert.equal(computeLayout(rooms(3)).slots[1].overflow, 0);
});
test("manager first, then rooms, always a free plot", () => {
  assert.equal(kinds(computeLayout([])), "mppppp");
  assert.equal(kinds(computeLayout(rooms(0, 0, 0, 0, 0))), "mrrrrrpp");
  const l = computeLayout(rooms(0, 0, 0, 0, 0, 0, 0));
  assert.equal(l.slots.length, 10);
  assert.equal(l.blocks.length, 2);
});
test("adding a room never moves the others sideways", () => {
  for (let n = 0; n < 30; n++) {
    const a = computeLayout(rooms(...Array(n).fill(1))), b = computeLayout(rooms(...Array(n + 1).fill(1)));
    for (let i = 0; i <= n; i++) assert.deepEqual([a.slots[i].x, a.slots[i].y], [b.slots[i].x, b.slots[i].y]);
  }
});
test("rooms in a row share the depth of the fullest one", () => {
  const l = computeLayout(rooms(0, 12, 0));   // slots 0,2 are the top row; 1,3 the bottom row
  assert.equal(l.slots[2].depth, l.slots[0].depth);
  assert.ok(l.slots[2].depth > l.slots[1].depth);
  assert.equal(l.slots[1].y, l.slots[0].y + l.slots[0].depth + 3.5);
});
test("50 mixed rooms: nothing overlaps, every seat is inside its room", () => {
  const l = computeLayout(rooms(...Array.from({ length: 50 }, (_, i) => (i * 7) % 15)));
  const hit = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.depth && b.y < a.y + a.depth;
  l.slots.forEach((a, i) => {
    l.slots.slice(i + 1).forEach((b) => assert.ok(!hit(a, b)));
    assert.ok(a.x + a.w <= l.width && a.y + a.depth <= l.height);
    for (let d = 0; d < a.desks; d++) {
      const s = seatOf(a, d);
      assert.ok(s.x > a.x && s.x < a.x + a.w && s.y > a.y && s.y + 1.2 < a.y + a.depth);
    }
  });
});
test("doors and lanes lie on the corridor", () => {
  const l = computeLayout(rooms(5, 5));
  for (const s of l.slots) {
    const b = l.blocks[s.block];
    assert.equal(s.laneY, b.laneY);
    assert.equal(s.doorX, s.x + 4);
    assert.ok(s.row === 0 ? s.y + s.depth < s.laneY : s.y > s.laneY);
  }
});
