import test from "node:test";
import assert from "node:assert/strict";
import { computeLayout, seatOf } from "../../dashboard/web/layout.js";
import { createCrew } from "../../dashboard/web/movement.js";

function rng(seed = 7) { return () => (seed = (seed * 16807) % 2147483647) / 2147483647; }
const office = (...counts) => {
  const rooms = counts.map(([slug, open]) => ({ slug, open }));
  const tasks = rooms.flatMap((r) => Array.from({ length: r.open }, (_, i) => ({ key: `${r.slug}-${i}`, slug: r.slug, look: { n: i } })));
  return { layout: computeLayout(rooms), tasks };
};
const run = (crew, seconds) => { for (let t = 0; t < seconds; t += 0.05) crew.step(0.05); };
const make = (o = {}) => createCrew({ random: rng(), calm: false, breaks: false, ...o });
function allSeated(crew, { layout, tasks }) {
  assert.equal(crew.workers.length, tasks.length);
  const places = new Set();
  for (const w of crew.workers) {
    const s = seatOf(layout.slots.find((x) => x.slug === w.slug), w.desk);
    assert.deepEqual([w.x, w.y, w.state], [s.x, s.y, "seated"], w.key);
    places.add(`${w.x},${w.y}`);
  }
  assert.equal(places.size, tasks.length);
}

test("first view: everybody is at a desk", () => {
  const crew = make(), o = office(["a", 3], ["b", 6]);
  crew.sync(o.tasks, o.layout);
  allSeated(crew, o);
});
test("a new task walks in from the entrance", () => {
  const crew = make(), o = office(["a", 1]), o2 = office(["a", 2]);
  crew.sync(o.tasks, o.layout);
  crew.sync(o2.tasks, o2.layout);
  const w = crew.workers.find((x) => x.key === "a-1");
  assert.equal(w.state, "entering");
  assert.deepEqual([w.x, w.y], [-0.8, o2.layout.blocks[0].laneY]);
  run(crew, 60);
  allSeated(crew, o2);
});
test("done workers walk out with a mark, others without", () => {
  const crew = make(), o = office(["a", 3]), rest = o.tasks.slice(2);
  crew.sync(o.tasks, o.layout);
  crew.depart("a-0", "done");
  crew.sync(rest, o.layout);
  const by = Object.fromEntries(crew.workers.map((w) => [w.key, w]));
  assert.deepEqual([by["a-0"].state, by["a-0"].mark, by["a-1"].state, by["a-1"].mark], ["leaving", "done", "leaving", null]);
  run(crew, 60);
  assert.deepEqual(crew.workers.map((w) => w.key), ["a-2"]);
});
test("a mark is not kept for a later task with the same name", () => {
  const crew = make(), o = office(["a", 1]);
  crew.sync(o.tasks, o.layout);
  crew.depart("a-0", "done");
  crew.sync([], o.layout); run(crew, 60);
  crew.sync(o.tasks, o.layout); crew.sync([], o.layout);
  assert.equal(crew.workers[0].mark, null);
});
test("a task that comes back while its worker is leaving gets one worker", () => {
  const crew = make(), o = office(["a", 2]);
  crew.sync(o.tasks, o.layout); crew.sync(o.tasks.slice(1), o.layout); run(crew, 1);
  crew.sync(o.tasks, o.layout); run(crew, 60);
  allSeated(crew, o);
});
test("a new look does not make anybody walk", () => {
  const crew = make(), o = office(["a", 2]);
  crew.sync(o.tasks, o.layout);
  crew.sync(o.tasks.map((x) => ({ ...x, look: { n: 9 } })), o.layout);
  assert.deepEqual(crew.workers[0].look, { n: 9 });
  allSeated(crew, o);
});
test("calm: no walking at all", () => {
  const crew = make({ calm: true, breaks: true }), o = office(["a", 1]), o2 = office(["a", 3]);
  crew.sync(o.tasks, o.layout); crew.sync(o2.tasks, o2.layout);
  allSeated(crew, o2);
  run(crew, 120);
  allSeated(crew, o2);
  crew.sync(o.tasks, o.layout);
  allSeated(crew, o);
});
test("the office changes while people walk, sit or leave", () => {
  const steps = [office(["a", 4], ["b", 0], ["c", 3], ["d", 5]), office(["a", 4], ["b", 0], ["c", 4], ["d", 7]),
                 office(["a", 11], ["b", 0], ["c", 4], ["d", 7]), office(["a", 11], ["c", 4], ["d", 7]),
                 office(["a", 2], ["c", 4], ["d", 8])];
  for (const pause of [0, 0.4, 1.5, 3, 6, 11]) {
    const crew = make({ breaks: true });
    for (const o of steps) { crew.sync(o.tasks, o.layout); run(crew, pause); }
    crew.setBreaks(false);
    run(crew, 60);
    allSeated(crew, steps.at(-1));
  }
});
test("more than 12 tasks: 12 workers, the next one takes a free desk", () => {
  const crew = make(), o = office(["a", 14]);
  crew.sync(o.tasks, o.layout);
  assert.equal(crew.workers.length, 12);
  const rest = o.tasks.slice(1), l = office(["a", 13]).layout;
  crew.sync(rest, l); run(crew, 60);
  assert.ok(crew.workers.some((w) => w.key === "a-12"));
  assert.equal(crew.workers.length, 12);
});
test("a room loses a desk row: whoever leaves, everybody else has an own desk", () => {
  for (let gone = 0; gone < 5; gone++) {
    const crew = make(), o = office(["a", 5]), tasks = o.tasks.filter((_, i) => i !== gone), layout = office(["a", 4]).layout;
    crew.sync(o.tasks, o.layout);
    crew.sync(tasks, layout);
    run(crew, 60);
    allSeated(crew, { tasks, layout });
  }
});
test("five minutes with 60 people: nobody leaves the rooms, doors and corridors", () => {
  const o = office(...Array.from({ length: 12 }, (_, i) => ["r" + i, 5])), crew = make({ breaks: true });
  crew.sync(o.tasks, o.layout);
  let walked = 0;
  for (let i = 0; i < 6000; i++) {
    crew.step(0.05);
    for (const w of crew.workers) {
      if (w.moving) walked++;
      const inRoom = o.layout.slots.some((s) => s.slug === w.slug && w.x > s.x && w.x < s.x + s.w && w.y >= s.y && w.y <= s.y + s.depth);
      const inCorridor = o.layout.blocks.some((b) => w.y >= b.corridorY && w.y <= b.corridorY + 3.5 && w.x >= -1 && w.x <= b.cols * 8);
      assert.ok(inRoom || inCorridor, `${w.key} at ${w.x},${w.y}`);
    }
  }
  assert.ok(walked > 0);
});
