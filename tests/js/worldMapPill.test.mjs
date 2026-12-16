// Tests for where the world map puts a picked country's name pill (pillShift in web/js/ext/ports/worldMap.js): beside
// the country's pins, never over them, as close to the label point as it can.
//
//   node --test tests/js/worldMapPill.test.mjs
import test from "node:test";
import assert from "node:assert/strict";

import { pillShift } from "../../web/js/ext/ports/worldMap.js";

// "Italy" at 12.5 px: about 42 × 20.5 px. Pins are drawn up to 5 × 1.35 = 6.75 px across the radius.
const W = 42, H = 20.5, R = 6.75;
const pin = (sx, sy, r = R) => ({ sx, sy, r });

test("a pill whose label point is clear stays on it", () => {
  assert.equal(pillShift(100, 100, W, H, []), 0);
  assert.equal(pillShift(100, 100, W, H, [pin(100, 140), pin(160, 100)]), 0);
});

test("a pin on the label point sends the pill just below it", () => {
  // Clear once the pill's top edge is the pin's radius plus 1.5 px of air below its centre: 6.75 + 1.5 + 10.25 = 18.5.
  const dy = pillShift(100, 100, W, H, [pin(100, 100)]);
  assert.equal(dy, 20);
});

test("with a pin below as well, the pill goes above", () => {
  const dy = pillShift(100, 100, W, H, [pin(100, 100), pin(100, 118)]);
  assert.ok(dy < 0, `expected an upward shift, got ${dy}`);
  assert.equal(dy, -20);
});

test("the nearest clear offset wins", () => {
  // A pin 12 px above the label point: 8 px down clears it (the next 2 px step past 6.5); up would take 32.
  assert.equal(pillShift(100, 100, W, H, [pin(100, 88)]), 8);
});

test("pins beside the pill do not move it", () => {
  // Left and right of the 42 px pill, more than a radius away from its ends.
  assert.equal(pillShift(100, 100, W, H, [pin(100 - 21 - 9, 100), pin(100 + 21 + 9, 100)]), 0);
});

test("the pill stays inside the band it is given", () => {
  // The way down is a phone's bottom sheet: the pill goes up instead.
  assert.equal(pillShift(100, 100, W, H, [pin(100, 100)], { bottom: 115 }), -20);
  // Neither way fits: nothing within reach is clear.
  assert.equal(pillShift(100, 100, W, H, [pin(100, 100)], { top: 85, bottom: 115 }), null);
});

test("a country crowded with pins keeps its pill on the label point (null)", () => {
  const column = [];
  for (let y = 20; y <= 180; y += 12) column.push(pin(100, y));
  assert.equal(pillShift(100, 100, W, H, column), null);
});
