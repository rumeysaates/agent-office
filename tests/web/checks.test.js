import test from "node:test";
import assert from "node:assert/strict";
import { clock, dueChecks, markOf, snoozeUntil } from "../../dashboard/web/checks.js";
import { isHealth } from "../../dashboard/web/panels.js";

const c = (id, time, done = null) => ({ id, time, done });
const ids = (list, now, asleep = new Map()) => dueChecks(list, now, asleep).map((x) => x.id);
const at = (h, m) => new Date(2027, 2, 10, h, m);

test("asks from the set time on, and an item without a time right away", () => {
  const list = [c("a", "09:00"), c("b", null), c("c", "08:00", "08:02")];
  assert.deepEqual(ids(list, at(8, 59)), ["b"]);
  assert.deepEqual(ids(list, at(9, 0)), ["a", "b"]);
  assert.equal(clock(at(8, 5)), "08:05");
});
test("not yet: asks again after 15 minutes; without a time only when the page opens again", () => {
  const timed = c("a", "09:00"), free = c("b", null), now = at(9, 0);
  const asleep = new Map([["a", snoozeUntil(timed, now)], ["b", snoozeUntil(free, now)]]);
  assert.deepEqual(ids([timed, free], at(9, 14), asleep), []);
  assert.deepEqual(ids([timed, free], at(9, 15), asleep), ["a"]);
});
test("the worker of a check waits with a clock from its time on, and has a tick once it is marked", () => {
  assert.equal(markOf(c("a", "09:00"), at(8, 59)), null);
  assert.equal(markOf(c("a", "09:00"), at(9, 0)), "soon");
  assert.equal(markOf(c("a", null), at(0, 0)), "soon");
  assert.equal(markOf(c("a", "09:00", "08:30"), at(8, 59)), "done");
});
test("a medicine check makes its room a health room, whatever its name", () => {
  const room = { theme: "plain", room: "Annem" }, check = { room: "Annem", title: "Parol", medicine: true };
  assert.equal(isHealth(room, [], [check]), true);
  assert.equal(isHealth(room, [], [{ ...check, medicine: false }]), false);
  assert.equal(isHealth(room, [], [{ ...check, medicine: false, title: "Vitamin" }]), true);
  assert.equal(isHealth(room, [], [{ ...check, room: "Okul" }]), false);
});
