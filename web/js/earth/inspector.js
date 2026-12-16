// In-place panel inspector for Earth (web/js/earth/inspector.js): lets clicks anywhere on Earth — any of the ~239
// countries or any other EarthCiv edition, region, or city — open rich figures, community maps, and zoom-in controls
// right in #city-panel without reloading the page or showing a "Surveying the land…" loading screen.
//
// Figures for each country/edition keep their own source, currency, and year, clearly labelled in the panel so one
// edition's figures are never read as another's.
import { compact, esc, gdpPeople, int, pct, popShort } from "../format.js";
import { rankCountryPorts } from "../ext/ports/makers.js";
import { portKind } from "../ext/ports/worldMap.js";
import { icon } from "../ui/icon.js";
import { showPanel } from "../ui/infoPanel.js";
import { editionIcon, flagEmoji } from "../ui/mapPicker.js";

const REPO_URL = "https://github.com/earthciv/earthciv";

async function getJson(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url.pathname}: HTTP ${r.status}`);
  return r.json();
}

const curMoney = (n, sym = "$") => (n == null || Number.isNaN(n) ? "–" : sym + compact(n));
const curInt = (n, sym = "$") => (n == null || Number.isNaN(n) ? "–" : sym + Math.round(n).toLocaleString("en-US"));

function statLine(ic, fallback, label, value, extra = "") {
  return `<div class="stat-row"><span class="sl">${icon(ic, fallback, { size: 14 })}${esc(label)}</span><span><b>${esc(value)}</b>${extra}</span></div>`;
}

function rankBadge(r, total) {
  return r ? `<span class="cp-rank">#${r} of ${total}</span>` : "";
}

function sortPorts(ports, catalogOrder = null) {
  return rankCountryPorts(ports || [], { catalogOrder });
}

function portActionLabel(p) {
  const k = portKind(p);
  if (k === "live") return { label: `Open ${p.name}`, kind: "Community map · opens here", inside: true };
  if (k === "external") return { label: `Visit ${p.name}`, kind: "Community map · own site", inside: false };
  if (k === "repo") return { label: `View ${p.name} source`, kind: "Source code on GitHub", inside: false };
  return { label: `Open ${p.name}`, kind: "Community map", inside: false };
}

/**
 * Create an inspector bound to `dataUrl` (web/data/). Caches world-rankings.json and any visited edition's JSONs in
 * memory so clicking around the globe is instant.
 */
export function createEarthInspector(dataUrl) {
  let token = 0;
  let rankingsPromise = null;
  let rankTables = null;
  const editionCache = new Map(); // id → Promise<{manifest, nation, states, cities}>

  function loadRankings() {
    if (!rankingsPromise) {
      rankingsPromise = getJson(new URL("world-rankings.json", dataUrl))
        .then((doc) => {
          const tables = new Map();
          const countries = doc?.countries || {};
          for (const m of doc?.measures || []) {
            const rows = [];
            for (const [iso, rec] of Object.entries(countries)) {
              const pair = rec?.[m.key];
              if (Array.isArray(pair) && Number.isFinite(pair[1])) rows.push([iso, pair[1]]);
            }
            rows.sort((a, b) => b[1] - a[1]);
            const byIso = new Map();
            rows.forEach(([iso], i) => byIso.set(iso, i + 1));
            tables.set(m.key, { byIso, total: rows.length });
          }
          rankTables = { doc, tables };
          return rankTables;
        })
        .catch(() => null);
    }
    return rankingsPromise;
  }

  function loadEditionPack(editionId) {
    const id = String(editionId).toLowerCase();
    if (!editionCache.has(id)) {
      const base = new URL(`${id}/`, dataUrl);
      const opt = (name) => getJson(new URL(name, base)).catch(() => null);
      editionCache.set(
        id,
        Promise.all([opt("edition.json"), opt("nation.json"), opt("states.json"), opt("cities.json")])
          .then(([manifest, nation, states, cities]) => ({
            manifest: manifest || { id, name: id.toUpperCase() },
            nation,
            states,
            cities,
          })),
      );
    }
    return editionCache.get(id);
  }

  function buildWorldBankSection(iso, rt) {
    if (!rt) return null;
    const rec = rt.doc?.countries?.[iso];
    if (!rec) return null;
    const rows = [];
    const add = (key, ic, fb, label, fmt) => {
      const pair = rec[key];
      if (!Array.isArray(pair) || !Number.isFinite(pair[1])) return;
      const [yr, val] = pair;
      const tbl = rt.tables.get(key);
      rows.push(statLine(ic, fb, `${label} (${yr})`, fmt(val), rankBadge(tbl?.byIso.get(iso), tbl?.total)));
    };
    add("population", "pop", "👥", "Population", (v) => compact(v));
    add("gdp", "y-gold", "💰", "GDP", (v) => "$" + compact(v));
    add("gdp_pc", "l-income", "💵", "GDP per person", (v) => "$" + Math.round(v).toLocaleString("en-US"));
    add("land", "terrain", "🗺️", "Land area", (v) => `${int(v)} km²`);
    add("life", "l-people", "❤️", "Life expectancy", (v) => `${v.toFixed(1)} yrs`);
    add("internet", null, "🌐", "Internet access", (v) => `${v.toFixed(0)}%`);
    add("exports", null, "🚢", "Exports", (v) => "$" + compact(v));
    if (!rows.length) return null;
    return { title: "World Bank Figures", html: rows.join("") };
  }

  /**
   * Open an in-place panel for ANY non-edition country on Earth (from world-outlines.json + ports.json +
   * world-rankings.json). Zero page reload.
   */
  function openCountry(hit, ctx) {
    const myToken = ++token;
    const iso = String(hit.land.id).toUpperCase();
    const country = hit.country || null;
    const name = country?.name || hit.land.name || iso;
    const continent = country?.continent || "";
    const flag = flagEmoji(iso);
    const ports = sortPorts(country?.ports || [], ctx.catalogOrder).filter((p) => portKind(p) !== "merged");
    const best = ports[0] || null;
    const bestInfo = best ? portActionLabel(best) : null;
    const ed = hit.edition || null; // e.g. Alaska belongs to US edition

    const render = (rt) => {
      if (myToken !== token) return;
      const actions = [];
      if (ed && ed.id !== ctx.currentEditionId && ctx.editionUrl) {
        actions.push(`<a class="cp-act cp-act-primary" href="${esc(ctx.editionUrl(ed.id))}" data-open-edition="${esc(ed.id)}">▶ Open ${esc(ed.name)} edition</a>`);
      } else if (best && bestInfo) {
        if (bestInfo.inside) {
          actions.push(`<button type="button" class="cp-act cp-act-emerald" data-open-port="${esc(best.id)}">▶ ${esc(bestInfo.label)}</button>`);
        } else {
          const href = best.url || (best.repo ? `https://github.com/${encodeURI(best.repo)}` : REPO_URL);
          actions.push(`<a class="cp-act cp-act-emerald" href="${esc(href)}" target="_blank" rel="noopener noreferrer">${esc(bestInfo.label)} ↗</a>`);
        }
      }
      if (ctx.onZoom) {
        actions.push(`<button type="button" class="cp-act" data-zoom>🔍 Zoom in</button>`);
      }
      if (ctx.onOpenAtlas) {
        actions.push(`<button type="button" class="cp-act" data-atlas>🌍 World map</button>`);
      }

      const mapSection = ports.length
        ? {
            title: `Community ${ports.length === 1 ? "Map" : `Maps (${ports.length})`}`,
            html: `<div class="city-list">${ports
              .map((p) => {
                const info = portActionLabel(p);
                const by = p.author ? `by ${p.author} · ` : "";
                if (info.inside) {
                  return `<button type="button" class="cp-map-row" data-open-port="${esc(p.id)}">
                    <span class="cr-name">${esc(p.emblem || flag)} ${esc(p.name)}<span class="cp-map-sub">${esc(by + info.kind)}</span></span>
                    <span class="cr-pop">Open</span><span class="cr-go" aria-hidden="true">›</span></button>`;
                }
                const href = p.url || (p.repo ? `https://github.com/${encodeURI(p.repo)}` : REPO_URL);
                return `<a class="cp-map-row" href="${esc(href)}" target="_blank" rel="noopener noreferrer">
                  <span class="cr-name">${esc(p.emblem || flag)} ${esc(p.name)}<span class="cp-map-sub">${esc(by + info.kind)}</span></span>
                  <span class="cr-pop">Site</span><span class="cr-go" aria-hidden="true">↗</span></a>`;
              })
              .join("")}</div>`,
          }
        : {
            title: "EarthCiv Map",
            html: `<p class="muted">${ed
              ? `This territory lies outside the ${esc(ed.name)} edition's hex grid.`
              : `No EarthCiv edition or community map covers ${esc(name)} yet.`}</p>
              <p class="muted">Anyone can build a country map from public data and list it on EarthCiv — <a href="${REPO_URL}" target="_blank" rel="noopener noreferrer" style="color:var(--gold)">see how on GitHub ↗</a>.</p>`,
          };

      const wbSection = buildWorldBankSection(iso, rt)
        || (rt === undefined ? { title: "World Bank Figures", html: `<p class="muted">Loading figures…</p>` } : null);

      showPanel({
        kind: "country",
        kindLabel: ports.length ? "Country · Mapped" : "Country",
        stripe: ports.length ? "#43c6a3" : "#4f739b",
        title: name,
        titleHtml: `<span aria-hidden="true">${esc(flag)}</span> ${esc(name)}`,
        sub: [continent, iso].filter(Boolean).join(" · "),
        headExtra: `<div class="cp-actions">${actions.join("")}</div>`,
        sections: [mapSection, wbSection],
        foot: `World Bank indicators · ${esc(name)}`,
        onClose: ctx.onClose,
        wire(panel) {
          panel.querySelector("[data-zoom]")?.addEventListener("click", () => ctx.onZoom?.());
          panel.querySelector("[data-atlas]")?.addEventListener("click", () => ctx.onOpenAtlas?.(iso));
          panel.querySelectorAll("[data-open-port]").forEach((btn) => {
            btn.addEventListener("click", () => ctx.onOpenPort?.(btn.dataset.openPort));
          });
        },
      });
    };

    if (rankTables) render(rankTables);
    else {
      render(undefined);
      loadRankings().then((rt) => render(rt));
    }
  }

  /**
   * Open an in-place panel for an EarthCiv edition (country overview, region, or city) without reloading the page.
   * Works for both zoomed-out clicks on the current edition and clicks on any other edition (Canada, Malaysia, etc.).
   */
  function openEdition(hit, ctx) {
    const myToken = ++token;
    const ed = hit.edition;
    const isOwn = ed.id === ctx.currentEditionId;
    const flag = editionIcon(ed);
    const mode = hit.city ? "city" : hit.region ? "region" : "country";
    const title = mode === "city" ? hit.city.name : mode === "region" ? hit.region.name : ed.name;
    const regionTerm = ed.terms?.region?.one || "Region";
    const kindLabel = mode === "city"
      ? `City · ${ed.name}`
      : mode === "region"
        ? `${regionTerm} · ${ed.name}`
        : "EarthCiv Edition";

    const render = (pack) => {
      if (myToken !== token) return;
      const sym = pack?.manifest?.currency?.symbol ?? "$";
      const labelYears = !!pack?.manifest?.label_years;
      const nationMeta = pack?.nation || null;
      const yr = nationMeta?.year || ed.year || "";
      const censusYr = nationMeta?.census_year ?? null;
      const incomeYr = nationMeta?.income_year ?? null;
      const empYr = nationMeta?.employed_year ?? censusYr ?? null;
      const yrTag = (y) => (labelYears && y ? ` (${y})` : "");
      const popLineHtml = (row) => {
        if (row?.population == null) return "";
        const py = row.population_year ?? row.growth_years?.[1] ?? (labelYears ? yr : null);
        const popPart = `<b>${int(row.population)}</b> people${labelYears && py ? ` in ${py}` : ""}`;
        const empPart = row.employed ? ` · ${int(row.employed)} employed${labelYears && empYr ? ` in ${empYr}` : ""}` : "";
        return `<div class="cp-pop">${icon("pop", "👥", { size: 16 })} ${popPart}${empPart}</div>`;
      };
      const nRow = nationMeta?.nation || null;

      const actions = [];
      if (ctx.onZoom) {
        actions.push(`<button type="button" class="cp-act cp-act-primary" data-zoom>🔍 Zoom in</button>`);
      }
      if (!isOwn && ctx.openEditionUrl) {
        const href = ctx.openEditionUrl();
        actions.push(`<a class="cp-act" href="${esc(href)}">▶ Open full ${esc(ed.name)} edition</a>`);
      } else if (isOwn && ctx.onHome) {
        actions.push(`<button type="button" class="cp-act" data-home>🗺️ Center ${esc(ed.name)}</button>`);
      }

      let sub = mode === "city"
        ? [hit.region?.name, ed.name].filter(Boolean).join(", ")
        : mode === "region"
          ? `${regionTerm} of ${ed.the || ed.name}`
          : [isOwn ? "Active edition" : "EarthCiv edition", yr ? `Data ${yr}` : ""].filter(Boolean).join(" · ");
      let popHtml = "";
      const sections = [];

      if (mode === "city") {
        const fullCity = pack?.cities?.find((c) => c.id === hit.city.id) || hit.city;
        if (fullCity.full && fullCity.full !== fullCity.name) sub = `${fullCity.full} · ${ed.name}`;
        popHtml = popLineHtml(fullCity);
        if (pack) {
          const rows = [];
          if (fullCity.gdp != null) {
            const pc = gdpPeople(fullCity) ? ` (${curMoney(fullCity.gdp / gdpPeople(fullCity), sym)}/person)` : "";
            rows.push(statLine("y-gold", "💰", `GDP${fullCity.gdp_year ? ` (${fullCity.gdp_year})` : ""}`, curMoney(fullCity.gdp, sym), `<span class="cp-rank">${esc(pc)}</span>`));
          }
          if (Number.isFinite(fullCity.median_income)) rows.push(statLine("l-income", "💵", `Median household income${yrTag(incomeYr)}`, curInt(fullCity.median_income, sym)));
          if (Number.isFinite(fullCity.home_value)) rows.push(statLine("l-home", "🏠", `Median home value${yrTag(censusYr)}`, curInt(fullCity.home_value, sym)));
          if (Number.isFinite(fullCity.unemployment)) rows.push(statLine("unemployment", "😐", `Unemployment${yrTag(fullCity.unemployment_year)}`, pct(fullCity.unemployment)));
          else if (Number.isFinite(fullCity.unemployment_census)) rows.push(statLine("unemployment", "😐", `Unemployment (${censusYr ? `${censusYr} ` : ""}Census)`, pct(fullCity.unemployment_census)));
          if (rows.length) sections.push({ title: `Economy · ${esc(ed.name)}`, html: rows.join("") });

          if (fullCity.jobs && pack.nation?.industries) {
            const total = fullCity.employed || 1;
            const top = Object.entries(fullCity.jobs).filter(([, v]) => v > 0).sort((a, b) => b[1] - a[1]).slice(0, 6);
            if (top.length) {
              const maxS = top[0][1] / total;
              sections.push({
                title: `Top Industries${labelYears && empYr ? ` (${empYr})` : ""}`,
                html: top.map(([k, v]) => {
                  const share = v / total;
                  return `<div class="ind"><span>•</span><span>${esc(pack.nation.industries[k] || k)}</span><span class="n">${compact(v)} · ${pct(share, 0)}</span><div class="bar"><i style="width:${(share / maxS) * 100}%;background:#c9a45c"></i></div></div>`;
                }).join(""),
              });
            }
          }
        } else {
          sections.push({ title: `Economy · ${esc(ed.name)}`, html: `<p class="muted">Loading ${esc(ed.name)} figures…</p>` });
        }
      } else if (mode === "region") {
        const reg = hit.region;
        const st = pack?.states?.find((s) => (reg.abbr && s.abbr === reg.abbr) || (reg.fips && s.fips === reg.fips) || s.name === reg.name) || null;
        popHtml = popLineHtml(st);
        if (pack && st) {
          const rows = [];
          if (st.gdp != null) {
            const pc = gdpPeople(st) ? ` (${curMoney(st.gdp / gdpPeople(st), sym)}/person)` : "";
            rows.push(statLine("y-gold", "💰", `GDP${st.gdp_year ? ` (${st.gdp_year})` : ""}`, curMoney(st.gdp, sym), `<span class="cp-rank">${esc(pc)}</span>`));
          }
          if (Number.isFinite(st.median_income)) rows.push(statLine("l-income", "💵", `Median household income${yrTag(incomeYr)}`, curInt(st.median_income, sym)));
          if (Number.isFinite(st.home_value)) rows.push(statLine("l-home", "🏠", `Median home value${yrTag(censusYr)}`, curInt(st.home_value, sym)));
          if (Number.isFinite(st.unemployment)) rows.push(statLine("unemployment", "😐", `Unemployment${yrTag(st.unemployment_year)}`, pct(st.unemployment)));
          else if (Number.isFinite(st.unemployment_census)) rows.push(statLine("unemployment", "😐", `Unemployment (${censusYr ? `${censusYr} ` : ""}Census)`, pct(st.unemployment_census)));
          if (rows.length) sections.push({ title: `Figures · ${esc(ed.name)}`, html: rows.join("") });
        } else if (!pack) {
          sections.push({ title: `Figures · ${esc(ed.name)}`, html: `<p class="muted">Loading ${esc(ed.name)} figures…</p>` });
        }
        const regCities = (ed.cities || []).filter((c) => reg.abbr && (c.states || []).includes(reg.abbr))
          .sort((a, b) => (b.population || 0) - (a.population || 0))
          .slice(0, 8);
        if (regCities.length) {
          sections.push({
            title: "Biggest Cities",
            html: `<div class="city-list">${regCities.map((c) => `
              <button type="button" class="city-row" data-ed-city="${esc(c.id)}">
                <span class="cr-name">${c.capital ? "★ " : ""}${esc(c.name)}</span>
                <span class="cr-pop">${popShort(c.population)}</span><span class="cr-go" aria-hidden="true">›</span>
              </button>`).join("")}</div>`,
          });
        }
      } else {
        // Whole edition country overview (zoomed-out click on US, Canada, or Malaysia).
        popHtml = popLineHtml(nRow);
        if (pack && nRow) {
          const rows = [];
          if (nRow.gdp != null) {
            const pc = gdpPeople(nRow) ? ` (${curMoney(nRow.gdp / gdpPeople(nRow), sym)}/person)` : "";
            rows.push(statLine("y-gold", "💰", `GDP${nRow.gdp_year ? ` (${nRow.gdp_year})` : ""}`, curMoney(nRow.gdp, sym), `<span class="cp-rank">${esc(pc)}</span>`));
          }
          if (Number.isFinite(nRow.median_income)) rows.push(statLine("l-income", "💵", `Median household income${yrTag(incomeYr)}`, curInt(nRow.median_income, sym)));
          if (Number.isFinite(nRow.unemployment)) rows.push(statLine("unemployment", "😐", `Unemployment${yrTag(nRow.unemployment_year)}`, pct(nRow.unemployment)));
          if (pack.states?.length) rows.push(statLine("terrain", "🗺️", ed.terms?.region?.many || "Regions", String(pack.states.length)));
          if (pack.cities?.length) rows.push(statLine("city", "🏛️", "Mapped cities", String(pack.cities.length)));
          if (rows.length) sections.push({ title: `National Overview · ${esc(ed.name)}`, html: rows.join("") });
        } else if (!pack) {
          sections.push({ title: `National Overview · ${esc(ed.name)}`, html: `<p class="muted">Loading ${esc(ed.name)} figures…</p>` });
        }
        const cityList = isOwn ? (ctx.ownCities || []) : (ed.cities || []);
        const topCities = cityList.slice().sort((a, b) => (b.population || 0) - (a.population || 0)).slice(0, 8);
        if (topCities.length) {
          sections.push({
            title: "Biggest Cities",
            html: `<div class="city-list">${topCities.map((c) => `
              <button type="button" class="city-row" data-ed-city="${esc(c.id)}">
                <span class="cr-name">${c.capital ? "★ " : ""}${esc(c.name)}</span>
                <span class="cr-pop">${popShort(c.population)}</span><span class="cr-go" aria-hidden="true">›</span>
              </button>`).join("")}</div>`,
          });
        }
      }

      showPanel({
        kind: mode === "country" ? "country" : mode === "region" ? "state" : "city",
        kindLabel,
        stripe: "#d6af5c",
        title,
        titleHtml: `${mode === "country" ? `<span aria-hidden="true">${esc(flag)}</span> ` : ""}${hit.city?.capital ? '<span class="cap" aria-hidden="true">★</span> ' : ""}${esc(title)}`,
        sub,
        headExtra: `${popHtml}<div class="cp-actions">${actions.join("")}</div>`,
        sections,
        foot: `${esc(ed.name)} edition${yr ? ` (${esc(yr)})` : ""} · Zoom in for full hex detail`,
        onClose: ctx.onClose,
        wire(panel) {
          panel.querySelector("[data-zoom]")?.addEventListener("click", () => ctx.onZoom?.());
          panel.querySelector("[data-home]")?.addEventListener("click", () => ctx.onHome?.());
          panel.querySelectorAll("[data-ed-city]").forEach((btn) => {
            btn.addEventListener("click", () => ctx.onPickEditionCity?.(ed, btn.dataset.edCity));
          });
        },
      });
    };

    const cached = editionCache.get(ed.id);
    if (isOwn && ctx.ownPack) {
      render(ctx.ownPack);
      return;
    }
    render(null);
    (cached || loadEditionPack(ed.id)).then((pack) => render(pack));
  }

  return {
    openCountry,
    openEdition,
    cancel() { token++; },
  };
}
