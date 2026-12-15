import test from "node:test";
import assert from "node:assert/strict";
import { isHealth, isHealthText } from "../../dashboard/web/panels.js";
import { readFileSync } from "node:fs";
import { STRINGS } from "../../dashboard/web/text.js";

test("health rooms are found by theme, and by name whatever the theme", () => {
  for (const r of [{ theme: "health", room: "Fizik tedavi" }, { theme: "plain", room: "SAĞLIK" }, { theme: "plain", room: "Ruh Sağlığı" },
                   { theme: "living", room: "Health & diet" }, { theme: "plain", room: "İlaçlarım" }, { theme: "plain", room: "Beslenme" }])
    assert.equal(isHealth(r), true, r.room);
  for (const r of [{ theme: "school", room: "Okul" }, { theme: "sports", room: "Spor" }, { theme: "plain", room: "Projem" }])
    assert.equal(isHealth(r), false, r.room);
});
test("health words are found in task names, whatever the room is called", () => {
  for (const s of ["Tansiyon ilacımı iç", "İLAÇ", "Vitamin al", "hapını iç", "Doktor randevusu", "Kan tahlili", "Aşı günü", "Diş hekimi", "Reçete yazdır",
                   "B12 iğnesi", "Psikologla görüşme", "MR çektir", "take my pills", "Dentist", "Blood pressure", "flu vaccine", "insulin"])
    assert.equal(isHealthText(s), true, s);
  for (const s of ["Fizik ödevi", "Aşık Veysel sunumu", "Hapishane filmi ödevi", "Koşu", "Şaşırtıcı sonuçlar", "Rapor 1", "Spill the beans", "Araştırma planı", "Başarı listesi", "Smart plan"])
    assert.equal(isHealthText(s), false, s);
});
test("a room with a health task counts as a health room while the task is open", () => {
  const room = { theme: "plain", room: "Annem" }, task = (title, over = {}) => ({ title, room: "Annem", done: false, ...over });
  assert.equal(isHealth(room, [task("Çiçek al")]), false);
  assert.equal(isHealth(room, [task("Çiçek al"), task("Tansiyon ilacı")]), true);
  assert.equal(isHealth(room, [task("Tansiyon ilacı", { room: "Okul" }), task("Tansiyon ilacı", { done: true })]), false);
});
test("the page has an info button, and the info panel opens by itself on every start", () => {
  const read = (f) => readFileSync(new URL("../../dashboard/" + f, import.meta.url), "utf8");
  assert.match(read("index.html"), /<button[^>]*id="info"/);
  assert.match(read("web/main.js"), /if \(first\) panels\.openInfo\(\)/);
  for (const lang of ["tr", "en"]) assert.ok(STRINGS[lang].info && STRINGS[lang].got_it);
});
test("reminders are no medical alarm; the note is not on the main screen", () => {
  for (const word of ["bilgisayar", "telefon"]) assert.ok(STRINGS.tr.health_limit.includes(word), word);
  for (const word of ["computer", "phone"]) assert.ok(STRINGS.en.health_limit.includes(word), word);
  assert.ok(!readFileSync(new URL("../../dashboard/index.html", import.meta.url), "utf8").includes("health"));
});
test("the note says: no advice, only tracking, see a professional, emergency", () => {
  for (const word of ["tavsiyesi vermez", "takip", "sağlık kuruluşuna", "112"]) assert.ok(STRINGS.tr.health_note.includes(word), word);
  for (const word of ["no health advice", "track", "professional", "emergency"]) assert.ok(STRINGS.en.health_note.includes(word), word);
});
