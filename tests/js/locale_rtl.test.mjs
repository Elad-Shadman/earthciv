// A right-to-left pack (web/js/app/locale.js): numbers keep their order, and names drawn on the map are translated.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

globalThis.location = new URL("http://localhost/?country=il&lang=he");
const realFetch = globalThis.fetch;
globalThis.fetch = async (u) => {
  const s = String(u).split("?")[0];
  return s.startsWith("file:") ? new Response(readFileSync(new URL(s))) : realFetch(u);
};
const { LANG, RTL, tr } = await import("../../web/js/app/locale.js");
const { mapNumber, mapText } = await import("../../web/js/app/map-text.js");
const ltr = (s) => `\u2066${s}\u2069`;

test("the Israel edition can be read in Hebrew", () => {
  assert.equal(LANG, "he");
  assert.equal(RTL, true);
  assert.equal(tr("Haifa"), "חיפה");
  assert.equal(tr("Population"), "אוכלוסייה");
});

test("signed numbers, ranges and dates are kept left to right", () => {
  assert.equal(tr("+6.0%"), ltr("+6.0%"));
  assert.equal(tr("≤ −28.0%"), `עד ${ltr("−28.0%")}`);
  assert.equal(tr("≈ +3%"), ltr("≈ +3%"));
  assert.equal(tr("2022–2025"), ltr("2022–2025"));
  assert.equal(tr("2026-12-24"), ltr("2026-12-24"));
  assert.equal(tr("×N"), ltr("×N"));
  assert.equal(tr("1,066,526"), "1,066,526");
});

test("compact amounts use Hebrew words", () => {
  const plain = (s) => tr(s).replaceAll("\u00a0", " ");
  assert.equal(plain("₪2.13T"), "2.13 טריליון ₪");
  assert.equal(plain("24K"), "24 אלף");
});

test("text on the map is translated, and mixed text is isolated", () => {
  assert.equal(mapText("Haifa"), "חיפה");
  assert.match(mapText("1949 armistice line (Green Line)"), /^\u2067.*1949.*\u2069$/);
  assert.equal(mapNumber("≈88K"), ltr("≈88K"));
});
