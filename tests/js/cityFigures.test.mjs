// The figures an edition adds to its cities (web/js/ui/cityFigures.js).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// format.js reads the edition's manifest while it loads: answer its requests from the files.
globalThis.location = new URL("http://localhost/?country=il");
globalThis.fetch = async (url) => new Response(readFileSync(new URL(String(url).split("?")[0])));
const { cityFigures, higherIsGood } = await import("../../web/js/ui/cityFigures.js");

const figure = (key, group, more) => ({ key, group, label: key, format: "number", period: "2022", better: null, nation: null, ...more });
const nation = { city_figures: { groups: { work: "Work", homes: "Homes" }, figures: [
  figure("worked", "work", { format: "pct", nation: 0.662, better: "high" }), figure("size", "homes", { format: "decimal" }), figure("rent", "homes")] } };

test("a city shows the figures it has, by group, and no others", () => {
  const groups = cityFigures({ city_figures: { worked: 0.65, size: 3 } }, nation);
  assert.deepEqual(groups.map((g) => [g.title, g.rows.map((r) => [r.key, r.fmt(r.value), r.nation])]),
    [["Work", [["worked", "65.0%", 0.662]]], ["Homes", [["size", "3.0", null]]]]);
  assert.equal(higherIsGood(groups[0].rows[0]), true);
  assert.equal(higherIsGood(groups[1].rows[0]), null);
});

test("a group without figures is left out, and so is an edition without any", () => {
  assert.deepEqual(cityFigures({ city_figures: { rent: 0 } }, nation).map((g) => g.title), ["Homes"]);
  assert.deepEqual(cityFigures({}, nation), []);
  assert.deepEqual(cityFigures({ city_figures: { rent: 1 } }, {}), []);
});
