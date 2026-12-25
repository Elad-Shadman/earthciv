// The page's language (docs/EDITIONS.md, "Languages"). The interface and the data are written in English; an edition
// may offer other languages in its manifest:
//
//   "languages": ["ro", "en"]                 the first is the default
//   "locales": {"ro": "locale/ro.json"}       one translation pack per language other than English
//
// A pack is data: {"strings": {"English": "Translation"}, "patterns": [["^regex$", "replacement"]], "numbers": {...}}.
// This module translates the page as it is drawn: every text node and the title, placeholder, aria-label and alt
// attributes, through an exact match, then the first pattern that matches the whole string, then piece by piece ("A ·
// B", and "Label: value" when the label is in the pack). In a replacement, $1 is the group as it is (numbers
// localised) and {1} the group translated in turn. Text a pack does not cover stays in
// English and is listed in `window.__l10nMisses`, so a test can find it. Numbers are written the language's way
// (`numbers`: decimal and thousands separators, words for thousands, millions, billions).
//
// `?lang=en` (or the switch the page adds to the top bar) picks a language; the choice is remembered per edition.
// Elements marked translate="no" are left alone, and so are names, unless the pack has them (`names`). So is the world
// map. A pack may also say `"dir": "rtl"` (the page is laid out from right to left) and `"canvas": true` (the names
// and labels drawn on the map are translated too, through `mapText`).
import { EDITION_ID, EDITION_URL, edition } from "./edition.js";
import { loadJSON } from "./edition-index.js";
import { setMapText } from "./map-text.js";

const offered = Array.isArray(edition.languages) && edition.languages.length ? edition.languages : ["en"];
const storeKey = `lang.${EDITION_ID}`;
const fromUrl = typeof location !== "undefined" ? new URLSearchParams(location.search).get("lang") : null;
let stored = null;
try {
  stored = localStorage.getItem(storeKey);
} catch {
  /* storage can be off */
}
/** The language of this page: "en", or one the edition offers. */
export const LANG = [fromUrl, stored, offered[0]].find((l) => l && offered.includes(l)) || "en";
const packFile = LANG !== "en" ? edition.locales?.[LANG] : null;
/** The translation pack, or null when the page is in English. */
export const PACK = packFile ? await loadJSON(new URL(packFile, EDITION_URL)).catch(() => null) : null;

const STRINGS = new Map([...Object.entries(PACK?.names || {}), ...Object.entries(PACK?.strings || {})]);
/** True when the page reads from right to left. */
export const RTL = PACK?.dir === "rtl";
const PATTERNS = (PACK?.patterns || []).map(([re, out]) => [new RegExp(re, "u"), out]);
const NUM = PACK?.numbers || null;
const cache = new Map();
const misses = new Set();
if (typeof window !== "undefined") window.__l10nMisses = misses;

// --- numbers -----------------------------------------------------------------------------------------------------
// Only numbers that stand alone: not part of a word, a version (v5.1.2), a code (nama_10r_3gdp) or a magnitude (M7.7).
const COMPACT = /(?<![\p{L}\p{N}_.,])([€$£₪]|CA\$|RM)?(\d+(?:\.\d+)?)([KMBT])(?![\p{L}\p{N}_])/gu;
const GROUPED = /(?<![\p{L}\p{N}_.,])(\d{1,3}(?:,\d{3})+)(\.\d+)?(?![\p{L}\p{N}_]|[.,]\d)/gu;
const DECIMAL = /(?<![\p{L}\p{N}_.,])(\d+)\.(\d+)(?![\p{L}\p{N}_]|[.,]\d)/gu;

// Between Hebrew words a sign or the dash of a range takes the direction of the words: "+6.0%" would read "6.0%+". An
// isolate (U+2066…U+2069) keeps each such number in one piece, left to right.
const SIGNED = /(?<![\p{L}\p{N}\u2066])(?:\d{4}-\d\d-\d\d|[≈≤≥<>×~#’]?\s?[+−≈≤≥<>×~#’-]\s?[€$£₪]?\d[\d.,]*%?|\d[\d.,]*%?[–-]\d[\d.,]*%?|×N(?!\p{L}))(?![\p{N}])/gu;
const isolate = (s) => (RTL ? s.replace(SIGNED, "\u2066$&\u2069") : s);

/** "19.1M" → "19,1 mil.", "€353B" → "353 mld. €", "7,700,200" → "7.700.200", "1.9%" → "1,9%" (with the pack's words). */
export function localNumbers(s) {
  if (!NUM || !/\d/.test(s)) return isolate(s);
  const dec = NUM.decimal ?? ".", grp = NUM.group ?? ",";
  const fix = (n) => n.replace(/[.,]/g, (c) => (c === "." ? "\u0000" : "\u0001")).replace(/\u0000/g, dec).replace(/\u0001/g, grp);
  // Placeholders keep converted numbers from being converted twice.
  const held = [];
  const hold = (v) => `\u0002${held.push(v) - 1}\u0003`;
  let out = s.replace(COMPACT, (m, cur, n, unit) => {
    const word = NUM.units?.[unit];
    if (!word) return m;
    return hold(`${fix(n)}${NUM.unit_space === false ? "" : " "}${word}${cur ? ` ${cur}` : ""}`);
  });
  out = out.replace(GROUPED, (m) => hold(fix(m)));
  out = out.replace(DECIMAL, (m) => hold(fix(m)));
  return isolate(out.replace(/\u0002(\d+)\u0003/g, (_, i) => held[+i]));
}

// --- strings -----------------------------------------------------------------------------------------------------
/** The text `s` in the page's language: the pack's translation, else `s` with its numbers localised. */
export function tr(s) {
  if (!PACK || s == null) return s;
  const str = String(s);
  if (cache.has(str)) return cache.get(str);
  const lead = str.match(/^\s*/)[0], trail = str.slice(lead.length).match(/\s*$/)[0];
  const core = str.slice(lead.length, str.length - trail.length);
  let out = core ? translateCore(core) : core;
  out = lead + out + trail;
  if (cache.size > 20000) cache.clear();
  cache.set(str, out);
  return out;
}

function translateCore(core) {
  const hit = STRINGS.get(core);
  if (hit != null) return hit;
  for (const [re, rep] of PATTERNS) {
    const m = core.match(re);
    if (!m) continue;
    return rep.replace(/\{(\d+)\}|\$(\d+)/g, (_, t, raw) => {
      const g = m[+(t ?? raw)] ?? "";
      return t != null ? tr(g) : localNumbers(g);
    });
  }
  // Composite labels: "A · B · C" piece by piece, and "Known label: rest" when the label is in the pack.
  if (core.includes(" · ")) return core.split(" · ").map((p) => tr(p)).join(" · ");
  const dot = core.match(/^(·\s+)?(.*?)(\s+·)?$/s); // a piece cut from "A · B" by the markup around it
  if (dot[1] || dot[3]) return `${dot[1] || ""}${tr(dot[2])}${dot[3] || ""}`;
  const colon = core.indexOf(": ");
  if (colon > 0 && STRINGS.has(core.slice(0, colon))) return `${STRINGS.get(core.slice(0, colon))}: ${tr(core.slice(colon + 2))}`;
  if (/\p{L}{2}/u.test(core)) misses.add(core);
  return localNumbers(core);
}

/** A number with a sign before it ("≈88K") for the canvas, which on a right-to-left page would draw the sign last. */
const canvasNumber = (s) => (RTL ? `\u2066${s}\u2069` : s);

/**
 * A name or label for the map's canvas, which the page's observer cannot see: translated when the pack says `canvas`,
 * else as it is. A mixed text ("Line 1949") is isolated, so the canvas orders it the way the language reads.
 */
function canvasText(s) {
  if (!PACK?.canvas || !s) return s;
  const out = tr(s);
  return RTL && /[\d()\p{Script=Latin}]/u.test(out) && /\p{Script=Hebrew}|\p{Script=Arabic}/u.test(out) ? `\u2067${out}\u2069` : out;
}

setMapText(canvasText, canvasNumber);

// --- the page ----------------------------------------------------------------------------------------------------
const ATTRS = ["title", "placeholder", "aria-label", "alt"];
const done = new WeakMap(); // text node → the text we wrote, so our own writes are not translated again
// The world map (#ports-overlay) is EarthCiv's, not the edition's: it stays in English until it has a pack of its own,
// rather than come out half translated.
const skip = (node) => {
  const el = node.nodeType === 1 ? node : node.parentElement;
  return !el || el.closest('[translate="no"], #ports-overlay, script, style, textarea, code');
};
// A key cap is a key ("E", "Esc") unless the pack names it whole ("Click city").
const trKey = (s) => STRINGS.get(s.trim()) ?? s;

function translateText(node) {
  if (done.get(node) === node.data || skip(node)) return;
  const out = node.parentElement.closest("kbd") ? trKey(node.data) : tr(node.data);
  done.set(node, out);
  if (out !== node.data) node.data = out;
}

function translateAttrs(el) {
  if (skip(el)) return;
  for (const a of ATTRS) {
    const v = el.getAttribute(a);
    if (!v) continue;
    const mark = `data-l10n-${a}`;
    if (el.getAttribute(mark) === v) continue;
    const out = tr(v);
    el.setAttribute(mark, out);
    if (out !== v) el.setAttribute(a, out);
  }
}

function walk(root) {
  if (root.nodeType === 3) return translateText(root);
  if (root.nodeType !== 1 && root.nodeType !== 11) return;
  if (root.nodeType === 1) translateAttrs(root);
  const w = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
  for (let n = w.nextNode(); n; n = w.nextNode()) {
    if (n.nodeType === 3) translateText(n);
    else translateAttrs(n);
  }
}

function install() {
  document.documentElement.lang = LANG;
  if (RTL) document.documentElement.dir = "rtl";
  if (document.title) document.title = tr(document.title);
  walk(document.body);
  new MutationObserver((list) => {
    for (const m of list) {
      if (m.type === "characterData") translateText(m.target);
      else if (m.type === "attributes") translateAttrs(m.target);
      else for (const n of m.addedNodes) walk(n);
    }
  }).observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS });
  addSwitch();
}

/**
 * A language switch in the top bar, when the edition offers more than one language. It stands beside the buttons
 * rather than among them, so on a phone it stays in the bar instead of going into the ☰ menu, where someone who does
 * not read the page's language would not look for it.
 */
function addSwitch() {
  if (offered.length < 2) return;
  const bar = document.getElementById("tb-buttons");
  if (!bar || document.getElementById("btn-lang")) return;
  const b = document.createElement("button");
  b.id = "btn-lang";
  b.type = "button";
  b.className = "btn";
  b.setAttribute("translate", "no");
  const next = offered[(offered.indexOf(LANG) + 1) % offered.length];
  const names = edition.language_names || {};
  b.textContent = next.toUpperCase();
  b.title = names[next] || next;
  b.setAttribute("aria-label", names[next] || next);
  b.addEventListener("click", () => {
    try {
      localStorage.setItem(storeKey, next);
    } catch {
      /* storage can be off: the address still carries the choice */
    }
    const url = new URL(location.href);
    url.searchParams.set("lang", next);
    location.href = url.href;
  });
  (document.getElementById("btn-menu") || bar).before(b);
}

if (PACK && typeof document !== "undefined") install();
else if (typeof document !== "undefined" && offered.length > 1) addSwitch();
