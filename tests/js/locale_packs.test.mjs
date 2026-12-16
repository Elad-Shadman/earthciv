// Every edition's translation packs (docs/EDITIONS.md, "Languages") are well formed: listed languages have a pack,
// every pattern compiles as a whole-string regex, and no translation is empty.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, existsSync } from "node:fs";

const DATA = new URL("../../web/data/", import.meta.url);
const editions = readdirSync(DATA).filter((d) => existsSync(new URL(`${d}/edition.json`, DATA)));

for (const id of editions) {
  const ed = JSON.parse(readFileSync(new URL(`${id}/edition.json`, DATA), "utf8"));
  if (!ed.languages) continue;
  test(`${id}: language packs`, () => {
    for (const lang of ed.languages) {
      if (lang === "en") continue;
      const file = ed.locales?.[lang];
      assert.ok(file, `${lang} has no pack in locales`);
      const pack = JSON.parse(readFileSync(new URL(`${id}/${file}`, DATA), "utf8"));
      for (const [en, out] of Object.entries(pack.strings || {})) assert.ok(String(out).trim(), `empty translation for ${en}`);
      for (const [re, out] of pack.patterns || []) {
        assert.doesNotThrow(() => new RegExp(re, "u"), re);
        assert.ok(re.startsWith("^") && re.endsWith("$"), `pattern not anchored: ${re}`);
        assert.equal(typeof out, "string");
      }
    }
  });
}
