import test from "node:test";
import assert from "node:assert/strict";
import { STRINGS, pickLang, t, serverText, whenText } from "../../dashboard/web/text.js";

const holes = (s) => (s.match(/\{\w+\}/g) || []).sort().join();

test("both languages have the same keys and placeholders", () => {
  assert.deepEqual(Object.keys(STRINGS.tr).sort(), Object.keys(STRINGS.en).sort());
  for (const k of Object.keys(STRINGS.en)) assert.equal(holes(STRINGS.tr[k]), holes(STRINGS.en[k]), k);
});
test("language: saved choice, then browser, then English", () => {
  assert.equal(pickLang(null, "tr-TR"), "tr");
  assert.equal(pickLang(null, "de"), "en");
  assert.equal(pickLang("en", "tr"), "en");
  assert.equal(pickLang("xx", "tr"), "tr");
});
test("placeholders are filled, also with odd text", () => {
  assert.equal(t("en", "srv_room_exists", { name: "$& <b>" }).includes("$& <b>"), true);
});
test("server messages are translated; unknown codes keep the English text", () => {
  assert.equal(serverText("tr", { text: "x", code: "nope", params: {} }), "x");
  assert.equal(serverText("tr", { text: "x", code: "", params: {} }), "x");
  assert.equal(serverText("tr", { text: "x", code: "title_empty", params: {} }), STRINGS.tr.srv_title_empty);
  assert.match(serverText("tr", { text: "x", code: "priority_estimated", params: { priority: "low" } }), /düşük/);
});
test("deadlines in words", () => {
  assert.equal(whenText("tr", -3), "3 gün gecikti");
  assert.equal(whenText("en", 0), "today");
  assert.equal(whenText("tr", 1), "yarın");
  assert.equal(whenText("tr", 5), "5 gün kaldı");
  assert.equal(whenText("en", null), "no deadline");
  assert.equal(whenText("en", -1), "1 day overdue");
});
