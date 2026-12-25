// Shared building blocks for the city and state panels (both render into #city-panel).
import { LABEL_YEARS, NATION, TERMS, defaults, txt } from "../app/text.js";
import { employedPeriod, employedYear, nationJobs, nationalUnemployment } from "../app/years.js";
import { compact, dollars, esc, gdpPeople, int, money, pct, yieldValue } from "../format.js";
import { icon, glyph } from "./icon.js";

// Industry → a "district" glyph: SVG icons i-<key> from icons.js; these emoji are only the fallback.
export const DISTRICT_ICON = {
  agriculture: "🌾", mining: "⛏️", construction: "🏗️", manufacturing: "🏭", high_tech: "💻", wholesale: "📦", retail: "🛍️",
  transportation: "🚢", utilities: "⚡", information: "📡", finance: "🏦", real_estate: "🏘️", professional: "🔬",
  management: "🏢", admin: "🗂️", education: "🎓", health: "🏥", arts: "🎭", accommodation: "🍽️", other: "🔧",
  public_admin: "🏛️",
};

const panelEl = () => document.getElementById("city-panel");

// Yield tiles; `ranks` (optional) adds "#3 of 49" under each.
export function yieldGrid(nation, yields, ranks = null, rankOf = 0) {
  return nation.yields
    .map((y) => {
      const v = yields?.[y.key];
      const r = ranks?.[y.key];
      const label = y.key === "gold" ? "GDP" : y.label;
      return `<div class="yield-tile" title="${esc(y.label)}${y.key === "gold" ? " (GDP)" : ""}: ${esc(y.description || "")}">
        <div class="ico" style="color:${esc(y.color)}">${glyph(y, 20)}</div>
        <div class="val" style="color:${esc(y.color)}">${yieldValue(y, v)}</div>
        <div class="lbl">${esc(label)}</div>
        ${r ? `<div class="rank" title="Rank among the ${rankOf} mapped ${TERMS.region.many.toLowerCase()} (1 = largest)">#${r} of ${rankOf}</div>` : ""}</div>`;
    })
    .join("");
}

// One "value ▲ US value" row. higherIsGood: true / false / null (neutral). `note` (optional) follows the label in
// smaller type: the Canadian edition's figure years.
export function statRow(ic, fallback, label, v, nv, fmt, higherIsGood, note = "") {
  let cmp = "";
  if (v != null && nv != null && nv !== 0) {
    const ratio = v / nv;
    const cls = Math.abs(ratio - 1) < 0.03 || higherIsGood == null ? "" : (higherIsGood ? ratio >= 1 : ratio <= 1) ? "good" : "bad";
    // Within 3% of the U.S. value reads as level: no arrow, no colour (the colour uses the same band).
    const arrow = Math.abs(ratio - 1) < 0.03 ? "≈" : ratio > 1 ? "▲" : "▼";
    cmp = `<span class="cmp ${cls}">${arrow} ${NATION.vs} ${fmt(nv)}</span>`;
  }
  const text = note ? `<span>${esc(label)} <span class="sl-yr">${esc(note)}</span></span>` : esc(label);
  return `<div class="stat-row"><span class="sl">${icon(ic, fallback, { size: 14 })}${text}</span><span><b>${fmt(v)}</b>${cmp}</span></div>`;
}

defaults({
  "panel.amenities": "Amenities & Housing",
  "panel.employees": "employees",
  "panel.rent": "Median rent / mo",
  "panel.geography": "Geography",
  "panel.growth_source": "population estimates",
});

// An edition that labels years names each figure's (manifest label_years). Census counts describe the census year
// and census incomes the year nation.json gives (income_year); the other years travel with the rows.
const yr = (y) => (LABEL_YEARS && y ? `(${y})` : "");

/** `nation` is nation.json (its census_year and income_year), `n` its national row. */
export function amenities(o, n, nation = {}) {
  const census = nation.census_year ?? null, income = nation.income_year ?? null;
  // Where the main survey publishes no unemployment rate for an area (Canada's Labour Force Survey and its census
  // agglomerations), the census rate stands in, compared with the nation's rate in the same census.
  const jobless = Number.isFinite(o.unemployment) || !Number.isFinite(o.unemployment_census)
    ? statRow("unemployment", "😐", "Unemployment", o.unemployment, nationalUnemployment(n, o), (x) => pct(x), false, yr(o.unemployment_year))
    : statRow("unemployment", "😐", "Unemployment", o.unemployment_census, n.unemployment_census, (x) => pct(x), false, `(${census} Census)`);
  // A figure the edition does not publish at all (no value here and none for the nation) is left out, not shown as "–".
  const row = (...a) => (a[3] == null && a[4] == null ? "" : statRow(...a));
  return `
    ${jobless}
    ${row("l-income", "💵", "Median household income", o.median_income, n.median_income, dollars, true, yr(income))}
    ${row("l-income", "💵", "Median monthly wage", o.median_wage, n.median_wage, dollars, true, yr(nation.wage_year))}
    ${row("l-home", "🏠", "Median home value", o.home_value, n.home_value, dollars, null, yr(census))}
    ${row("l-homeownership", "🔑", txt("panel.rent"), o.median_rent, n.median_rent, dollars, false, yr(census))}
    ${row(null, "⚖️", "Rent ÷ income", o.rent_burden, n.rent_burden, (x) => pct(x), false, yr(census))}`;
}

// Section titles for an edition that labels years, with the years of their figures (workers: years.js employedYear).
// A row whose workers are of its own year (`employed_year`, Romania's towns) is headed with that year.
const rowEmployedYear = (o, nation) => o?.employed_year ?? employedYear(nation);
export const yieldsTitle = (o, nation) => `Yields · ${o?.employed_year != null ? txt("report.employed_period", { year: o.employed_year }) : employedPeriod(nation)}${o.gdp != null && o.gdp_year ? `, GDP ${o.gdp_year}` : ""}`;
export const censusTitle = (title, nation, o = null) => `${title}, ${rowEmployedYear(o, nation)}`;

/** True when a row has its own density or land area (the panels then show them). */
export const hasGeography = (o) => Number.isFinite(o?.density) || Number.isFinite(o?.land_km2);

export function censusGeography(o) {
  return statRow("l-people", "👥", "Residents per km²", o.density, null, (v) => v?.toLocaleString("en-US") ?? "–", null, yr(popYear(o)))
    + statRow("terrain", "🗺️", "Land area (km²)", o.land_km2, null, int, null);
}

// Workforce by industry with location quotients vs. the nation ("specialisation"). limit = max rows (0 = all).
export function industries(o, nation, limit = 0) {
  const base = nationJobs(o, nation.nation);
  const total = o.employed || 1;
  const nTotal = base.employed || 1;
  let rows = Object.entries(o.jobs || {})
    .filter(([, v]) => v > 0)
    .sort((a, b) => b[1] - a[1]);
  if (limit) rows = rows.slice(0, limit);
  if (!rows.length) return `<p class="muted">No industry data.</p>`;
  const maxShare = rows[0][1] / total;
  return rows
    .map(([k, v]) => {
      const share = v / total;
      const nShare = (base.jobs?.[k] || 0) / nTotal;
      const lq = nShare > 0 ? share / nShare : 1;
      const tip = `Share of jobs is ${lq.toFixed(1)}× the national share`;
      const badge = lq >= 1.3 ? `<span class="lq hi" title="${tip}">×${lq.toFixed(1)}</span>`
        : lq <= 0.6 ? `<span class="lq lo" title="${tip}">×${lq.toFixed(1)}</span>` : "";
      return `<div class="ind"><span aria-hidden="true">${icon(`i-${k}`, DISTRICT_ICON[k] || "•")}</span>
        <span>${esc(nation.industries?.[k] || k)}${badge}</span><span class="n">${compact(v)} · ${pct(share, 0)}</span>
        <div class="bar"><i style="width:${(share / maxShare) * 100}%;background:${lq >= 1.3 ? "#9fd76a" : "#c9a45c"}"></i></div></div>`;
    })
    .join("");
}

export const gdpRow = (o) =>
  o.gdp != null
    ? `<div class="stat-row"><span class="sl">${icon("y-gold", "💰", { size: 14 })}GDP${o.gdp_year ? ` (${o.gdp_year})` : ""}</span><span><b>${money(o.gdp)}</b>${
        gdpPeople(o) ? `<span class="cmp">${money(o.gdp / gdpPeople(o))} per person</span>` : ""}</span></div>`
    : "";

// " · ▲ 3.4% since 2021" from growth / growth_years (cities and states), compared with the U.S. in the tooltip.
// Empty when growth is missing (null means "not measured", never zero).
export function growthSpan(o, n = null) {
  if (!Number.isFinite(o?.growth)) return "";
  const yrs = Array.isArray(o.growth_years) && o.growth_years.length === 2 ? o.growth_years : null;
  const p = (g) => `${g >= 0 ? "+" : "−"}${Math.abs(g * 100).toFixed(1)}%`;
  const period = yrs ? `${yrs[0]}–${yrs[1]}` : "the last few years";
  const us = Number.isFinite(n?.growth) ? ` (${NATION.short} ${p(n.growth)})` : "";
  const tip = `Population change ${period}, ${txt("panel.growth_source")}: ${p(o.growth)}${us}`;
  const cls = o.growth >= 0 ? "good" : "bad";
  return ` · <span class="growth ${cls}" title="${esc(tip)}">${o.growth >= 0 ? "▲" : "▼"} ${Math.abs(o.growth * 100).toFixed(1)}%${
    yrs ? ` <span class="since">since ${yrs[0]}</span>` : ""}</span>`;
}

// With labelled years: population is a July 1 estimate, whose year ends growth_years; the employed are counts of
// their own year (years.js employedYear: the census year, or the survey year an edition gives).
function popYear(o) {
  return o?.population_year ?? o?.growth_years?.[1] ?? null; // a census population says its own year
}
// A row's workers are of its own year where it gives one, and may be employees by workplace rather than employed
// residents (`employed_kind: "employees"`, Romania's towns).
export const popLine = (o, extra = "", nation = {}) => {
  const empYear = o.employed_year ?? employedYear(nation);
  const word = o.employed_kind === "employees" ? txt("panel.employees") : "employed";
  return `<div class="cp-pop">${icon("pop", "👥", { size: 16 })} <b>${int(o.population)}</b> people${LABEL_YEARS && popYear(o) ? ` in ${popYear(o)}` : ""} · ${int(o.employed)} ${esc(word)}${LABEL_YEARS && empYear ? ` in ${empYear}` : ""}${extra}</div>`;
};

/**
 * Fill and show the panel.
 * spec: {kind: "city"|"state", stripe, title, sub, headExtra, sections: [{title, html}], foot, onClose, onPedia, wire(panel)}
 */
export function showPanel(spec) {
  const panel = panelEl();
  const kindLabel = spec.kindLabel ?? (spec.kind === "state" ? TERMS.region.one : "City");
  panel.dataset.kind = spec.kind;
  panel.setAttribute("aria-label", `${kindLabel}: ${spec.title}`);
  panel.innerHTML = `
    <div class="sheet-grip" aria-hidden="true"></div>
    <div class="cp-head">
      <div class="stripe" style="background:${spec.stripe}"></div>
      <button class="icon-btn cp-close" aria-label="Close panel (Esc)" title="Close (Esc)">${icon("close", "✕", { size: 13 })}</button>
      <div class="cp-kind">${esc(kindLabel)}</div>
      <h2 class="cp-name">${spec.titleHtml ?? esc(spec.title)}</h2>
      ${spec.sub ? `<div class="cp-full">${spec.sub}</div>` : ""}
      ${spec.headExtra || ""}
    </div>
    ${spec.sections.filter(Boolean).map((s) => `<section class="cp-section"><h3>${s.title}</h3>${s.html}</section>`).join("")}
    <div class="cp-foot">${spec.foot || ""}${spec.onPedia ? ' <a href="#" data-pedia>Almanac ›</a>' : ""}</div>`;
  panel.hidden = false;
  panel.scrollTop = 0;
  panel.classList.remove("dragging-sheet");
  panel.style.transform = "";
  document.body.classList.add("panel-open");
  panel.querySelector(".cp-close").onclick = spec.onClose;
  const pediaLink = panel.querySelector("[data-pedia]");
  if (pediaLink) {
    pediaLink.onclick = (e) => {
      e.preventDefault();
      spec.onPedia?.();
    };
  }
  spec.wire?.(panel);
}

export function hidePanel() {
  const panel = panelEl();
  panel.hidden = true;
  panel.innerHTML = "";
  delete panel.dataset.kind;
  document.body.classList.remove("panel-open");
}

// Bottom-sheet swipe-down to close (mobile). Installed once.
export function installSheetSwipe(onClose) {
  const panel = panelEl();
  let start = null;
  panel.addEventListener("pointerdown", (e) => {
    if (e.pointerType === "mouse" || !matchMedia("(max-width: 700px)").matches) return;
    // Only from the grip/head, or anywhere while the sheet is scrolled to the top.
    const fromHead = e.target.closest(".sheet-grip, .cp-head");
    if (!fromHead && panel.scrollTop > 0) return;
    if (e.target.closest("button, a, input")) return;
    start = { y: e.clientY, id: e.pointerId, dy: 0, head: !!fromHead };
  });
  panel.addEventListener("pointermove", (e) => {
    if (!start || e.pointerId !== start.id) return;
    start.dy = Math.max(0, e.clientY - start.y);
    if (start.dy > 6 && (start.head || panel.scrollTop <= 0)) {
      panel.classList.add("dragging-sheet");
      panel.style.transform = `translateY(${start.dy}px)`;
    }
  });
  const end = (e) => {
    if (!start || e.pointerId !== start.id) return;
    const dy = start.dy;
    start = null;
    panel.classList.remove("dragging-sheet");
    panel.style.transform = "";
    if (dy > 80) onClose();
  };
  panel.addEventListener("pointerup", end);
  panel.addEventListener("pointercancel", end);
}
