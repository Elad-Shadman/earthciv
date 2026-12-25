// The names and numbers drawn on the map's canvas, which the page's translator cannot see. The drawing modules call
// these two; app/locale.js sets what they do when the page is in a language whose pack says `canvas`. This module loads
// nothing, so the drawing modules can be used (and tested) without an edition.
const as = { text: (s) => s, number: (s) => s };

/** A name or label in the page's language. */
export const mapText = (s) => as.text(s);
/** A number with a sign before it ("≈88K"), kept left to right on a right-to-left page. */
export const mapNumber = (s) => as.number(s);
/** For app/locale.js: what mapText and mapNumber do. */
export const setMapText = (text, number) => Object.assign(as, { text, number });
