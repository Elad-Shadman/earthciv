// Figures an edition adds to its cities beyond the common fields (docs/DATA_CONTRACTS.md, `city_figures`): nation.json
// says what each one is, its period, source and national value; a city's row holds its values. Shown in the city
// panel and the City View, group by group. A figure a city does not have is left out.
import { dollars, int, pct } from "../format.js";

const FORMAT = {
  pct: (v) => pct(v), money: dollars, number: int,
  decimal: (v) => (v == null ? "–" : v.toFixed(1)),
};

/** [{title, rows: [{key, label, period, description, value, nation, better, fmt}]}] of the groups `city` has figures in. */
export function cityFigures(city, nation) {
  const spec = nation?.city_figures, own = city?.city_figures;
  if (!spec || !own) return [];
  return Object.entries(spec.groups).map(([group, title]) => ({
    title,
    rows: spec.figures.filter((f) => f.group === group && own[f.key] != null)
      .map((f) => ({ ...f, value: own[f.key], nation: f.nation ?? null, fmt: FORMAT[f.format] ?? int })),
  })).filter((g) => g.rows.length);
}

/** Whether a rise above the nation's value is good (true), bad (false) or neither (null), as the panels' rows ask it. */
export const higherIsGood = (f) => (f.better === "high" ? true : f.better === "low" ? false : null);
