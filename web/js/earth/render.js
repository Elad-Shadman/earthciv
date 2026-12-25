// Paints Earth around an edition's own map (docs/EARTH.md). From the bottom up:
//   1. the sea, cartographic graticule, and all countries on Earth (world-outlines.json + ports.json), with subtle
//      hex-grid texture, crisp national borders, and community-map indicators — blitted from a pre-rendered base
//      canvas when zoomed out, and drawn as bbox-culled vector Path2Ds when zoomed in;
//   2. the near lands around each chart, styled identically and blended through the chart's fog;
//   3. the charts (EarthCiv editions): pre-baked fogged mipmaps when zoomed out for 60 fps panning/zooming, and full
//      live render/map.js drawStatic() when zoomed in for a narrower view;
//   4. the page's own map (`own`), drawn over the hexes of its chart that are that map's, through the same fog;
//   5. zoom-adaptive country names (EarthCiv editions + all other countries, collision-checked).
import { drawStatic } from "../render/map.js";
import { LABEL_FONT } from "../world.js";
import { chartFog } from "./fog.js";
import { mapText } from "../app/map-text.js";

const SEA = "#0a2036";
const SEA_MID = "#0d2740";
const FAR_RGB = "74, 99, 124";
const NEAR_FILL = "#203448";
const NEAR_EDGE = "rgba(136, 174, 206, 0.42)";
const DIM_RGB = "13, 26, 43"; // the wash over the other editions' hexes while the page's own map wears a lens
/** css px of hex radius under which a chart is painted from its 1px/hex thumbnail (e.g. minimap). */
export const THUMB_BELOW_RPX = 0.9;
/** css px of hex radius up to which a chart uses its pre-baked fogged mipmap instead of live drawStatic. */
export const MIP_MAX_RPX = 2.8;
/** During active camera motion, hold mipmaps slightly further before invoking heavy live hex draws. */
export const MIP_FAST_RPX = 4.2;
const MIP_RPX = 3.6; // device px per hex radius baked into each chart mipmap
const MAX_MIP_DIM = 1440; // cap offscreen mipmap dimension so memory stays small
/** An edition narrower than this on screen (css px) carries its name, and only its capital's banner. */
export const NAME_UNTIL_PX = 420;
const FAR_PICTURE_PX = 9; // device px to a far hex in the fallback picture of far hexes
const WORLD_BASE_W = 2800; // px width of the pre-rendered all-countries world base canvas
const R_EARTH_KM = 6371.0088;
const RAD = Math.PI / 180;

// Strategy-game world palette matching EarthCiv's ocean/parchment/emerald language.
const WORLD_FILL = {
  none: "#1f3448",
  repo: "#2b4662",
  external: "#1f584f",
  live: "#1f584f",
  merged: "#364f52",
};
const WORLD_STROKE = {
  none: "rgba(128, 166, 200, 0.38)",
  repo: "rgba(154, 192, 228, 0.56)",
  external: "rgba(124, 218, 192, 0.62)",
  live: "rgba(124, 218, 192, 0.62)",
  merged: "rgba(218, 196, 134, 0.52)",
};
const WORLD_DOT = {
  live: { fill: "#43c6a3", ring: "rgba(9, 24, 28, 0.85)" },
  external: { fill: "#e09d4f", ring: "rgba(24, 16, 8, 0.85)" },
  repo: { fill: "#8fb2d9", ring: "rgba(12, 24, 38, 0.85)" },
};

const overlaps = (vp, x, y, w, h) => x < vp.x1 && x + w > vp.x0 && y < vp.y1 && y + h > vp.y0;

function traceRings(path, rings) {
  for (const ring of rings) {
    if (ring.length < 6) continue;
    path.moveTo(ring[0], ring[1]);
    for (let i = 2; i < ring.length; i += 2) path.lineTo(ring[i], ring[i + 1]);
    path.closePath();
  }
}

/** Build a repeatable pointy-top hex-grid tile canvas (pixel spacing `hexR` px) for subtle Civ texture on world land. */
function makeHexPattern(ctx, hexR) {
  const W = Math.sqrt(3) * hexR;
  const H = 3 * hexR;
  const tw = Math.max(4, Math.round(W * 2));
  const th = Math.max(4, Math.round(H));
  const cv = document.createElement("canvas");
  cv.width = tw;
  cv.height = th;
  const g = cv.getContext("2d");
  const w = tw / 2, h = th / 3;
  const r = h;
  const corners = [];
  for (let d = 0; d < 6; d++) {
    const a = (Math.PI / 180) * (60 * d - 30);
    corners.push([Math.cos(a) * (w / Math.sqrt(3)), Math.sin(a) * r]);
  }
  const hexAt = (cx, cy, shade) => {
    g.beginPath();
    g.moveTo(cx + corners[0][0], cy + corners[0][1]);
    for (let d = 1; d < 6; d++) g.lineTo(cx + corners[d][0], cy + corners[d][1]);
    g.closePath();
    if (shade) {
      g.fillStyle = shade;
      g.fill();
    }
    g.stroke();
  };
  g.strokeStyle = "rgba(255, 248, 232, 0.065)";
  g.lineWidth = 0.85;
  const centres = [
    [0, 0, "rgba(255, 255, 255, 0.02)"],
    [w, 0, "rgba(6, 16, 28, 0.06)"],
    [2 * w, 0, "rgba(255, 255, 255, 0.02)"],
    [w * 0.5, th * 0.5, "rgba(6, 16, 28, 0.045)"],
    [w * 1.5, th * 0.5, "rgba(255, 255, 255, 0.025)"],
    [0, th, "rgba(255, 255, 255, 0.02)"],
    [w, th, "rgba(6, 16, 28, 0.06)"],
    [2 * w, th, "rgba(255, 255, 255, 0.02)"],
  ];
  for (const [cx, cy, shade] of centres) hexAt(cx, cy, shade);
  return ctx.createPattern(cv, "repeat");
}

/**
 * The painter: paint(ctx, vp, opts) fills ctx's whole canvas with the view `vp` ({x0, y0, x1, y1} in plane km, `s`
 * css px per km, `dpr`, `cssW`, `cssH`). opts.labels = false leaves out every name (the minimap). opts.own(sx, small)
 * draws the page's own map on a cleared canvas of the same size and view (small: its hexes are under a pixel, a
 * picture of them will do); without it the page's chart is painted like any other. opts.ownSig names the page's own
 * colour state (lens/band) so the pre-baked fogged home mipmap stays cached across pans and zooms. opts.ownMip(sx,
 * mipVp) renders the page's own map at mipmap resolution. opts.fast = true prefers cached mipmaps during camera motion.
 */
export function createPainter(scene) {
  const fogs = new Map(scene.charts.map((chart) => [chart, chartFog(chart)]));
  const scratches = new WeakMap(); // target canvas → a canvas of its size to cut a layer on

  function scratchFor(canvas) {
    let sc = scratches.get(canvas);
    if (!sc) scratches.set(canvas, (sc = document.createElement("canvas")));
    if (sc.width !== canvas.width || sc.height !== canvas.height) {
      sc.width = canvas.width;
      sc.height = canvas.height;
    }
    return sc;
  }

  // A chart in small: one pixel per hex, in the hex's colour (used by minimap and very tiny scales).
  const thumbs = new WeakMap();
  function thumbOf(chart) {
    let cv = thumbs.get(chart);
    if (cv) return cv;
    const { grid, rgb } = chart.w;
    cv = document.createElement("canvas");
    cv.width = grid.cols;
    cv.height = grid.rows;
    const g = cv.getContext("2d");
    const img = g.createImageData(grid.cols, grid.rows);
    for (let i = 0; i < grid.size; i++) {
      const c = rgb[i];
      img.data[i * 4] = c[0];
      img.data[i * 4 + 1] = c[1];
      img.data[i * 4 + 2] = c[2];
      img.data[i * 4 + 3] = 255;
    }
    g.putImageData(img, 0, 0);
    thumbs.set(chart, cv);
    return cv;
  }

  const plane = (ctx, vp) => ctx.setTransform(vp.dpr * vp.s, 0, 0, vp.dpr * vp.s, -vp.x0 * vp.dpr * vp.s, -vp.y0 * vp.dpr * vp.s);
  const pixels = (ctx) => ctx.setTransform(1, 0, 0, 1, 0, 0);

  // Keep what is on `ctx` only where `mask` (a fog mask, covering the plane rectangle of `fog`) is opaque.
  // Optional pixel rect `rect` = [rx0, ry0, rx1, ry1] restricts work when only a small part of the canvas was painted.
  function cut(ctx, vp, fog, mask, rect = null) {
    const k = vp.dpr * vp.s;
    const texel = fog.w / mask.width;
    const W = ctx.canvas.width, H = ctx.canvas.height;
    const rx0 = rect ? Math.max(0, rect[0]) : 0;
    const ry0 = rect ? Math.max(0, rect[1]) : 0;
    const rx1 = rect ? Math.min(W, rect[2]) : W;
    const ry1 = rect ? Math.min(H, rect[3]) : H;
    const vx0 = vp.x0 + rx0 / k, vy0 = vp.y0 + ry0 / k;
    const vx1 = vp.x0 + rx1 / k, vy1 = vp.y0 + ry1 / k;
    const tx0 = Math.max(0, Math.floor((vx0 - fog.x) / texel) - 1), ty0 = Math.max(0, Math.floor((vy0 - fog.y) / texel) - 1);
    const tx1 = Math.min(mask.width, Math.ceil((vx1 - fog.x) / texel) + 1), ty1 = Math.min(mask.height, Math.ceil((vy1 - fog.y) / texel) + 1);
    pixels(ctx);
    if (tx1 <= tx0 || ty1 <= ty0) {
      ctx.clearRect(rx0, ry0, rx1 - rx0, ry1 - ry0);
      return;
    }
    const X0 = (fog.x + tx0 * texel - vp.x0) * k, Y0 = (fog.y + ty0 * texel - vp.y0) * k;
    const X1 = (fog.x + tx1 * texel - vp.x0) * k, Y1 = (fog.y + ty1 * texel - vp.y0) * k;
    ctx.globalCompositeOperation = "destination-in";
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(mask, tx0, ty0, tx1 - tx0, ty1 - ty0, X0, Y0, X1 - X0, Y1 - Y0);
    ctx.globalCompositeOperation = "source-over";
    if (X0 > rx0) ctx.clearRect(rx0, ry0, X0 - rx0, ry1 - ry0);
    if (X1 < rx1) ctx.clearRect(X1, ry0, rx1 - X1, ry1 - ry0);
    if (Y0 > ry0) ctx.clearRect(rx0, ry0, rx1 - rx0, Y0 - ry0);
    if (Y1 < ry1) ctx.clearRect(rx0, Y1, rx1 - rx0, ry1 - Y1);
  }

  // What a canvas holds loses most of its colour, then sinks towards the sea's: terrain that steps back under a lens.
  function washCanvas(c, dim, rect = null) {
    if (!(dim > 0)) return;
    pixels(c);
    const x = rect ? rect[0] : 0, y = rect ? rect[1] : 0;
    const w = rect ? rect[2] - rect[0] : c.canvas.width;
    const h = rect ? rect[3] - rect[1] : c.canvas.height;
    c.globalCompositeOperation = "saturation";
    c.globalAlpha = Math.min(1, dim * 1.6);
    c.fillStyle = "#808080";
    c.fillRect(x, y, w, h);
    c.globalAlpha = 1;
    c.globalCompositeOperation = "source-atop";
    c.fillStyle = `rgba(${DIM_RGB}, ${dim})`;
    c.fillRect(x, y, w, h);
    c.globalCompositeOperation = "source-over";
  }

  // --- Pre-baked fogged chart mipmaps (LOD tier for world & continental views) -------------------------------------
  // Baking terrain + borders + rivers + fog ONCE per chart turns ~260 ms of per-frame hex rendering + scratch cuts
  // into a single < 0.5 ms drawImage(), with higher anti-aliased quality than sub-pixel live hexes.
  const chartMips = new WeakMap(); // chart → Map<string, canvas> (keyed by dim / ownSig)
  function mipSpec(chart) {
    const k = Math.min(MIP_RPX / chart.w.grid.R, MAX_MIP_DIM / Math.max(chart.width, chart.height));
    return { k, w: Math.max(1, Math.ceil(chart.width * k)), h: Math.max(1, Math.ceil(chart.height * k)) };
  }
  function bakeFogOnMip(g, chart, k) {
    const fog = fogs.get(chart);
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.globalCompositeOperation = "destination-in";
    g.imageSmoothingEnabled = true;
    g.imageSmoothingQuality = "high";
    g.drawImage(fog.hex, (fog.x - chart.x) * k, (fog.y - chart.y) * k, fog.w * k, fog.h * k);
    g.globalCompositeOperation = "source-over";
  }
  function getChartMip(chart, dim = 0, ownMip = null, ownSig = "") {
    let bucket = chartMips.get(chart);
    if (!bucket) chartMips.set(chart, (bucket = new Map()));
    const dimKey = dim > 0 ? dim.toFixed(2) : "0";
    const key = ownMip ? `own|${ownSig}|${dimKey}` : `chart|${dimKey}`;
    const cached = bucket.get(key);
    if (cached) return cached;
    // Keep cache bounded (e.g. if visitor toggles many lenses).
    if (bucket.size > 4) bucket.clear();
    const { k, w, h } = mipSpec(chart);
    const cv = document.createElement("canvas");
    cv.width = w;
    cv.height = h;
    const g = cv.getContext("2d");
    const mipVp = { x0: 0, y0: 0, x1: chart.width, y1: chart.height, s: k, dpr: 1, cssW: w, cssH: h };
    if (!ownMip || chart.src) {
      drawStatic(g, mipVp, chart.w, { lens: null, showResources: false, edgeFog: false, labels: false });
      if (dim > 0) washCanvas(g, dim);
    }
    if (ownMip) ownMip(g, { x0: chart.x, y0: chart.y, x1: chart.x + chart.width, y1: chart.y + chart.height, s: k, dpr: 1, cssW: w, cssH: h });
    bakeFogOnMip(g, chart, k);
    bucket.set(key, cv);
    return cv;
  }

  // --- Pre-built Path2Ds for all world countries & chart near outlines ---------------------------------------------
  const worldPaths = new WeakMap(); // country → Path2D (in plane km)
  function pathOfCountry(c) {
    let p = worldPaths.get(c);
    if (!p) {
      p = new Path2D();
      traceRings(p, c.rings);
      worldPaths.set(c, p);
    }
    return p;
  }

  const nearCaches = new WeakMap(); // chart → [{id, status, box, path}] + Map<id, Path2D>
  function nearCacheOf(chart) {
    let cache = nearCaches.get(chart);
    if (cache) return cache;
    const statusByIso = scene.world?.statusByIso;
    const byId = new Map();
    const items = chart.near.map((piece) => {
      const p = new Path2D();
      traceRings(p, [piece.pts]);
      let group = byId.get(piece.id);
      if (!group) byId.set(piece.id, (group = new Path2D()));
      traceRings(group, [piece.pts]);
      return { id: piece.id, status: statusByIso?.get(piece.id) || "none", box: piece.box, path: p };
    });
    // Also record an approximate label centroid for near-only countries like GL.
    const nearCentres = new Map();
    for (const piece of chart.near) {
      const b = piece.box;
      const area = (b[2] - b[0]) * (b[3] - b[1]);
      const prev = nearCentres.get(piece.id);
      if (!prev || area > prev.area) nearCentres.set(piece.id, { area, x: (b[0] + b[2]) / 2, y: (b[1] + b[3]) / 2, box: b });
    }
    cache = { items, byId, nearCentres };
    nearCaches.set(chart, cache);
    return cache;
  }

  /** The fog of the page's own chart, whose near lands the other charts' yield to. */
  const homeFog = scene.home?.near.length ? fogs.get(scene.home) : null;

  // --- Pre-rendered World Base Layer (all 239 countries + hex texture + borders + blended near outlines) -----------
  let worldBase = null;
  const worldBaseK = WORLD_BASE_W / scene.plane.width;

  function drawGraticule(ctx, vp) {
    if (scene.plane.lat_ts == null || scene.plane.x0 == null || scene.plane.y0 == null) return;
    const kx = R_EARTH_KM * Math.cos(scene.plane.lat_ts * RAD);
    const toX = (lon) => kx * (lon * RAD) - scene.plane.x0;
    const toY = (lat) => -R_EARTH_KM * (lat * RAD) - scene.plane.y0;
    const yTop = Math.max(0, toY(84)), yBot = Math.min(scene.plane.height, toY(-60));
    const xLeft = Math.max(0, toX(-180)), xRight = Math.min(scene.plane.width, toX(180));
    plane(ctx, vp);
    ctx.strokeStyle = "rgba(136, 182, 224, 0.065)";
    ctx.lineWidth = 0.85 / vp.s;
    ctx.beginPath();
    for (let lon = -180; lon <= 180; lon += 30) {
      const x = toX(lon);
      if (x < vp.x0 - 20 || x > vp.x1 + 20) continue;
      ctx.moveTo(x, yTop);
      ctx.lineTo(x, yBot);
    }
    for (let lat = -60; lat <= 80; lat += 30) {
      if (lat === 0) continue;
      const y = toY(lat);
      if (y < vp.y0 - 20 || y > vp.y1 + 20) continue;
      ctx.moveTo(xLeft, y);
      ctx.lineTo(xRight, y);
    }
    ctx.stroke();
    // Subtle equator line
    const yEq = toY(0);
    if (yEq >= vp.y0 - 20 && yEq <= vp.y1 + 20) {
      ctx.strokeStyle = "rgba(156, 200, 236, 0.11)";
      ctx.lineWidth = 1 / vp.s;
      ctx.beginPath();
      ctx.moveTo(xLeft, yEq);
      ctx.lineTo(xRight, yEq);
      ctx.stroke();
    }
  }

  function worldBaseOf() {
    if (worldBase || !scene.world) return worldBase;
    const k = worldBaseK;
    const W = Math.ceil(scene.plane.width * k);
    const H = Math.ceil(scene.plane.height * k);
    const cv = document.createElement("canvas");
    cv.width = W;
    cv.height = H;
    const g = cv.getContext("2d");

    // 1. Ocean backdrop + subtle graticule.
    const grad = g.createLinearGradient(0, 0, 0, H);
    grad.addColorStop(0, SEA);
    grad.addColorStop(0.5, SEA_MID);
    grad.addColorStop(1, SEA);
    g.fillStyle = grad;
    g.fillRect(0, 0, W, H);
    drawGraticule(g, { x0: 0, y0: 0, x1: scene.plane.width, y1: scene.plane.height, s: k, dpr: 1, cssW: W, cssH: H });

    // 2. Render all equirectangular countries onto a temporary layer so chart.near fog can punch out cleanly.
    const landCv = document.createElement("canvas");
    landCv.width = W;
    landCv.height = H;
    const lg = landCv.getContext("2d");
    lg.setTransform(k, 0, 0, k, 0, 0);
    const skip = scene.world.skipOnPlane;
    const allLand = new Path2D();
    for (const c of scene.world.countries) {
      if (skip?.has(c.id)) continue;
      const p = pathOfCountry(c);
      lg.fillStyle = WORLD_FILL[c.status] || WORLD_FILL.none;
      lg.fill(p);
      traceRings(allLand, c.rings);
    }
    // Subtle Civ hex-tile pattern across all land (zero runtime cost once baked!).
    const hexPat = makeHexPattern(lg, 95 * k);
    if (hexPat) {
      lg.save();
      lg.clip(allLand);
      lg.setTransform(1, 0, 0, 1, 0, 0);
      lg.fillStyle = hexPat;
      lg.fillRect(0, 0, W, H);
      lg.restore();
    }
    // Crisp country borders (drawn on top of hex texture).
    lg.setTransform(k, 0, 0, k, 0, 0);
    lg.lineJoin = "round";
    for (const c of scene.world.countries) {
      if (skip?.has(c.id)) continue;
      lg.strokeStyle = WORLD_STROKE[c.status] || WORLD_STROKE.none;
      lg.lineWidth = (c.status === "none" ? 0.75 : 1.0) / k;
      lg.stroke(pathOfCountry(c));
    }
    // Punch out each chart's near-fog zone so equirectangular land smoothly yields to chart-projected near lands.
    lg.setTransform(1, 0, 0, 1, 0, 0);
    lg.globalCompositeOperation = "destination-out";
    lg.imageSmoothingEnabled = true;
    lg.imageSmoothingQuality = "high";
    for (const chart of scene.charts) {
      const fog = fogs.get(chart);
      lg.drawImage(fog.near, fog.x * k, fog.y * k, fog.w * k, fog.h * k);
    }
    lg.globalCompositeOperation = "source-over";
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.drawImage(landCv, 0, 0);

    // 3. Draw each chart's near outlines in the exact same styled palette + hex texture, cut by fog.near. Two charts
    // place the same land a little apart, so the others' outlines yield to those of the page's own chart.
    for (const chart of scene.charts) {
      if (!chart.near.length) continue;
      const fog = fogs.get(chart);
      const nc = nearCacheOf(chart);
      lg.setTransform(1, 0, 0, 1, 0, 0);
      lg.clearRect(0, 0, W, H);
      lg.setTransform(k, 0, 0, k, 0, 0);
      const nearAll = new Path2D();
      for (const item of nc.items) {
        lg.fillStyle = WORLD_FILL[item.status] || NEAR_FILL;
        lg.fill(item.path);
        nearAll.addPath(item.path);
      }
      if (hexPat) {
        lg.save();
        lg.clip(nearAll);
        lg.setTransform(1, 0, 0, 1, 0, 0);
        lg.fillStyle = hexPat;
        lg.fillRect(0, 0, W, H);
        lg.restore();
      }
      lg.setTransform(k, 0, 0, k, 0, 0);
      lg.lineJoin = "round";
      for (const item of nc.items) {
        lg.strokeStyle = WORLD_STROKE[item.status] || NEAR_EDGE;
        lg.lineWidth = (item.status === "none" ? 0.75 : 1.0) / k;
        lg.stroke(item.path);
      }
      lg.setTransform(1, 0, 0, 1, 0, 0);
      lg.globalCompositeOperation = "destination-in";
      lg.imageSmoothingEnabled = true;
      lg.imageSmoothingQuality = "high";
      lg.drawImage(fog.near, fog.x * k, fog.y * k, fog.w * k, fog.h * k);
      if (chart !== scene.home && homeFog) {
        lg.globalCompositeOperation = "destination-out";
        lg.drawImage(homeFog.near, homeFog.x * k, homeFog.y * k, homeFog.w * k, homeFog.h * k);
      }
      lg.globalCompositeOperation = "source-over";
      g.drawImage(landCv, 0, 0);
    }

    // 4. Subtle beacons for countries with community maps (non-editions), clear of chart hexes.
    g.setTransform(1, 0, 0, 1, 0, 0);
    for (const c of scene.world.countries) {
      if (skip?.has(c.id) || c.status === "none" || c.status === "merged") continue;
      if (scene.editionById.has(c.id.toLowerCase())) continue;
      const pal = WORLD_DOT[c.status];
      if (!pal) continue;
      const sx = c.cx * k, sy = c.cy * k;
      if (sx < 0 || sy < 0 || sx > W || sy > H) continue;
      const r = c.status === "repo" ? 2.1 : 2.5;
      g.beginPath();
      g.arc(sx, sy, r + 1.2, 0, Math.PI * 2);
      g.fillStyle = pal.ring;
      g.fill();
      g.beginPath();
      g.arc(sx, sy, r, 0, Math.PI * 2);
      g.fillStyle = pal.fill;
      g.fill();
    }

    worldBase = { cv, k };
    return worldBase;
  }

  // Vector world rendering when zoomed in closely beyond worldBase's resolution (only ~5-25 countries in view).
  const vectorHexPats = new Map();
  function vectorHexPat(ctx, s) {
    const pxR = Math.max(8, Math.min(28, Math.round(70 * s / 4) * 4));
    let pat = vectorHexPats.get(pxR);
    if (!pat) vectorHexPats.set(pxR, (pat = makeHexPattern(ctx, pxR)));
    return pat;
  }

  /** Takes a chart's near lands' zone out of the layer `sx`, as strongly as its fog shows them. */
  function punchNear(sx, vp, fog) {
    const k = vp.dpr * vp.s;
    const texel = fog.w / fog.near.width;
    const tx0 = Math.max(0, Math.floor((vp.x0 - fog.x) / texel) - 1), ty0 = Math.max(0, Math.floor((vp.y0 - fog.y) / texel) - 1);
    const tx1 = Math.min(fog.near.width, Math.ceil((vp.x1 - fog.x) / texel) + 1), ty1 = Math.min(fog.near.height, Math.ceil((vp.y1 - fog.y) / texel) + 1);
    if (tx1 <= tx0 || ty1 <= ty0) return;
    const X0 = (fog.x + tx0 * texel - vp.x0) * k, Y0 = (fog.y + ty0 * texel - vp.y0) * k;
    const X1 = (fog.x + tx1 * texel - vp.x0) * k, Y1 = (fog.y + ty1 * texel - vp.y0) * k;
    pixels(sx);
    sx.globalCompositeOperation = "destination-out";
    sx.imageSmoothingEnabled = true;
    sx.imageSmoothingQuality = "high";
    sx.drawImage(fog.near, tx0, ty0, tx1 - tx0, ty1 - ty0, X0, Y0, X1 - X0, Y1 - Y0);
    sx.globalCompositeOperation = "source-over";
  }

  function paintWorldVector(ctx, vp, scratch, sx) {
    pixels(ctx);
    ctx.fillStyle = SEA;
    ctx.fillRect(0, 0, ctx.canvas.width, ctx.canvas.height);
    drawGraticule(ctx, vp);
    const skip = scene.world.skipOnPlane;
    const overlappingFogs = [];
    for (const chart of scene.charts) {
      const fog = fogs.get(chart);
      if (chart.near.length && overlaps(vp, fog.x, fog.y, fog.w, fog.h)) overlappingFogs.push({ chart, fog });
    }
    const visibleCountries = [];
    for (const c of scene.world.countries) {
      if (skip?.has(c.id)) continue;
      const b = c.box;
      if (b[0] > vp.x1 || b[2] < vp.x0 || b[1] > vp.y1 || b[3] < vp.y0) continue;
      visibleCountries.push(c);
    }
    const drawCountries = (target) => {
      plane(target, vp);
      const visPath = new Path2D();
      for (const c of visibleCountries) {
        const p = pathOfCountry(c);
        target.fillStyle = WORLD_FILL[c.status] || WORLD_FILL.none;
        target.fill(p);
        visPath.addPath(p);
      }
      const pat = vectorHexPat(target, vp.s * vp.dpr);
      if (pat) {
        target.save();
        target.clip(visPath);
        pixels(target);
        target.fillStyle = pat;
        target.fillRect(0, 0, target.canvas.width, target.canvas.height);
        target.restore();
      }
      plane(target, vp);
      target.lineJoin = "round";
      for (const c of visibleCountries) {
        target.strokeStyle = WORLD_STROKE[c.status] || WORLD_STROKE.none;
        target.lineWidth = (c.status === "none" ? 0.9 : 1.2) / vp.s;
        target.stroke(pathOfCountry(c));
      }
    };
    if (visibleCountries.length) {
      if (overlappingFogs.length) {
        // Punch out chart.near fog zones so equirectangular land never doubles with chart-projected near outlines
        // (e.g. Alaska or Mexico next to North America's Albers/LCC chart).
        pixels(sx);
        sx.globalCompositeOperation = "source-over";
        sx.clearRect(0, 0, scratch.width, scratch.height);
        drawCountries(sx);
        for (const { fog } of overlappingFogs) punchNear(sx, vp, fog);
        pixels(ctx);
        ctx.drawImage(scratch, 0, 0);
      } else {
        drawCountries(ctx);
      }
    }
    // Paint any overlapping chart.near outlines cut by fog.near, the others' yielding to the page's own chart's.
    for (const { chart, fog } of overlappingFogs) {
      const nc = nearCacheOf(chart);
      let any = false;
      pixels(sx);
      sx.globalCompositeOperation = "source-over";
      sx.clearRect(0, 0, scratch.width, scratch.height);
      plane(sx, vp);
      const nearAll = new Path2D();
      for (const item of nc.items) {
        const b = item.box;
        if (b[0] > vp.x1 || b[2] < vp.x0 || b[1] > vp.y1 || b[3] < vp.y0) continue;
        sx.fillStyle = WORLD_FILL[item.status] || NEAR_FILL;
        sx.fill(item.path);
        nearAll.addPath(item.path);
        any = true;
      }
      if (!any) continue;
      const pat = vectorHexPat(sx, vp.s * vp.dpr);
      if (pat) {
        sx.save();
        sx.clip(nearAll);
        pixels(sx);
        sx.fillStyle = pat;
        sx.fillRect(0, 0, scratch.width, scratch.height);
        sx.restore();
      }
      plane(sx, vp);
      sx.lineJoin = "round";
      for (const item of nc.items) {
        const b = item.box;
        if (b[0] > vp.x1 || b[2] < vp.x0 || b[1] > vp.y1 || b[3] < vp.y0) continue;
        sx.strokeStyle = WORLD_STROKE[item.status] || NEAR_EDGE;
        sx.lineWidth = (item.status === "none" ? 0.9 : 1.2) / vp.s;
        sx.stroke(item.path);
      }
      cut(sx, vp, fog, fog.near);
      if (chart !== scene.home && homeFog) punchNear(sx, vp, homeFog);
      pixels(ctx);
      ctx.drawImage(scratch, 0, 0);
    }
    // Subtle beacons for mapped countries visible in the zoomed-in view.
    ctx.setTransform(vp.dpr, 0, 0, vp.dpr, 0, 0);
    for (const c of visibleCountries) {
      if (c.status === "none" || c.status === "merged" || scene.editionById.has(c.id.toLowerCase())) continue;
      const pal = WORLD_DOT[c.status];
      if (!pal) continue;
      const mx = (c.cx - vp.x0) * vp.s, my = (c.cy - vp.y0) * vp.s;
      if (mx < -10 || my < -10 || mx > vp.cssW + 10 || my > vp.cssH + 10) continue;
      const r = c.status === "repo" ? 2.4 : 2.8;
      ctx.beginPath();
      ctx.arc(mx, my + 12, r + 1.4, 0, Math.PI * 2);
      ctx.fillStyle = pal.ring;
      ctx.fill();
      ctx.beginPath();
      ctx.arc(mx, my + 12, r, 0, Math.PI * 2);
      ctx.fillStyle = pal.fill;
      ctx.fill();
    }
  }

  // --- Fallback far-hex rendering when scene.world is absent (synthetic unit tests) --------------------------------
  function farPaths(r0, r1, c0, c1) {
    const { grid, at, strength } = scene.far;
    const paths = [];
    const K = grid.corners.map(([x, y]) => [x * 0.93, y * 0.93]);
    for (let r = r0; r <= r1; r++) {
      for (let c = c0; c <= c1; c++) {
        const cell = r * grid.cols + c;
        const k = at.get(cell);
        if (k == null) continue;
        const p = (paths[strength[k]] ??= new Path2D());
        const x = grid.cx(cell), y = grid.cy(cell);
        p.moveTo(x + K[0][0], y + K[0][1]);
        for (let d = 1; d < 6; d++) p.lineTo(x + K[d][0], y + K[d][1]);
        p.closePath();
      }
    }
    return paths;
  }
  function fillFar(ctx, paths) {
    paths.forEach((p, level) => {
      ctx.fillStyle = `rgba(${FAR_RGB}, ${(0.12 + 0.62 * (level / 9)).toFixed(3)})`;
      ctx.fill(p);
    });
  }
  let farPicture = null;
  function farPictureOf() {
    if (farPicture) return farPicture;
    const { grid } = scene.far;
    const k = FAR_PICTURE_PX / grid.W;
    const cv = document.createElement("canvas");
    cv.width = Math.ceil(scene.plane.width * k);
    cv.height = Math.ceil(scene.plane.height * k);
    const g = cv.getContext("2d");
    g.setTransform(k, 0, 0, k, 0, 0);
    fillFar(g, farPaths(0, grid.rows - 1, 0, grid.cols - 1));
    farPicture = { cv, k };
    return farPicture;
  }
  function paintFar(ctx, vp) {
    const { grid } = scene.far;
    plane(ctx, vp);
    if (vp.s * vp.dpr <= FAR_PICTURE_PX / grid.W) {
      const { cv } = farPictureOf();
      ctx.imageSmoothingEnabled = true;
      ctx.imageSmoothingQuality = "high";
      ctx.drawImage(cv, 0, 0, scene.plane.width, scene.plane.height);
      return;
    }
    const { r0, r1, c0, c1 } = grid.range(vp.x0, vp.y0, vp.x1, vp.y1);
    fillFar(ctx, farPaths(r0, r1, c0, c1));
  }
  function paintNearFallback(ctx, vp, chart) {
    const nc = nearCacheOf(chart);
    let any = false;
    plane(ctx, vp);
    ctx.fillStyle = NEAR_FILL;
    ctx.strokeStyle = NEAR_EDGE;
    ctx.lineJoin = "round";
    ctx.lineWidth = 1 / vp.s;
    for (const item of nc.items) {
      const b = item.box;
      if (b[0] > vp.x1 || b[2] < vp.x0 || b[1] > vp.y1 || b[3] < vp.y0) continue;
      ctx.fill(item.path);
      ctx.stroke(item.path);
      any = true;
    }
    return any;
  }

  // --- Zoom-adaptive labels: editions + all other countries, collision-checked -------------------------------------
  const labelWidthCache = new Map();
  function measureLabel(ctx, font, text, gap = 0) {
    const key = `${font}|${gap}|${text}`;
    let w = labelWidthCache.get(key);
    if (w == null) {
      ctx.font = font;
      w = ctx.measureText(text).width + gap * Math.max(0, text.length - 1);
      if (labelWidthCache.size > 1500) labelWidthCache.clear();
      labelWidthCache.set(key, w);
    }
    return w;
  }
  function boxesOverlap(a, b) {
    return a.x0 < b.x1 && a.x1 > b.x0 && a.y0 < b.y1 && a.y1 > b.y0;
  }

  function paintNames(ctx, vp, strength = null) {
    ctx.setTransform(vp.dpr, 0, 0, vp.dpr, 0, 0);
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.lineJoin = "round";
    const placed = [];
    const spaced = "letterSpacing" in ctx;

    // 1. EarthCiv edition names (always highest priority).
    for (const ed of scene.editions) {
      const { text, px, gap, alpha: shown } = nameStyle(ed, vp.s);
      const alpha = shown * (strength ? strength(ed) : 1);
      if (alpha < 0.03) continue;
      const sx = (ed.centre[0] - vp.x0) * vp.s, sy = (ed.centre[1] - vp.y0) * vp.s;
      if (sx < -300 || sy < -60 || sx > vp.cssW + 300 || sy > vp.cssH + 60) continue;
      const font = `bold ${px.toFixed(1)}px ${LABEL_FONT}`;
      const w = measureLabel(ctx, font, text, gap);
      placed.push({ x0: sx - w / 2 - 8, y0: sy - px * 0.7 - 4, x1: sx + w / 2 + 8, y1: sy + px * 0.7 + 4 });
      ctx.font = font;
      if (spaced) ctx.letterSpacing = `${gap.toFixed(1)}px`;
      ctx.lineWidth = Math.max(2.5, px * 0.16);
      ctx.strokeStyle = `rgba(14, 12, 8, ${0.68 * alpha})`;
      ctx.fillStyle = `rgba(255, 244, 214, ${0.96 * alpha})`;
      ctx.strokeText(text, sx + (spaced ? gap / 2 : 0), sy);
      ctx.fillText(text, sx + (spaced ? gap / 2 : 0), sy);
      if (spaced) ctx.letterSpacing = "0px";
    }

    // 2. All other countries on Earth (progressive density as you zoom in, zero overlap).
    if (!scene.world) return;
    const editionIsos = new Set(scene.editions.map((e) => e.id.toUpperCase()));
    const skip = scene.world.skipOnPlane;
    // Also collect Greenland's chart.near label position if skipped on equirectangular plane.
    const extras = [];
    if (skip?.has("GL")) {
      for (const chart of scene.charts) {
        const gl = nearCacheOf(chart).nearCentres.get("GL");
        if (gl) {
          extras.push({
            id: "GL", short: "Greenland", status: scene.world.statusByIso.get("GL") || "none",
            cx: gl.x, cy: gl.y, mbox: gl.box,
          });
          break;
        }
      }
    }
    const candidates = extras.length ? [...extras, ...scene.world.byLabelPriority] : scene.world.byLabelPriority;
    for (const c of candidates) {
      if (editionIsos.has(c.id)) continue;
      if (skip?.has(c.id) && !extras.includes(c)) continue;
      const b = c.mbox;
      const sw = (b[2] - b[0]) * vp.s, sh = (b[3] - b[1]) * vp.s;
      const span = Math.max(sw, sh);
      const mapped = c.status !== "none";
      const minSpan = mapped ? (vp.s > 0.08 ? 16 : 24) : (vp.s > 0.08 ? 22 : 34);
      if (span < minSpan) continue;
      const sx = (c.cx - vp.x0) * vp.s, sy = (c.cy - vp.y0) * vp.s;
      if (sx < -80 || sy < -30 || sx > vp.cssW + 80 || sy > vp.cssH + 30) continue;
      // Don't label a country on top of an edition's own opaque hexes.
      if (scene.charts.some((ch) => fogs.get(ch).strength(c.cx, c.cy, "hex") > 0.5)) continue;

      const px = Math.max(9.5, Math.min(13.5, 8.2 + Math.log2(Math.max(1, span / 18)) * 1.55));
      const text = mapText(c.short);
      const font = `600 ${px.toFixed(1)}px ${LABEL_FONT}`;
      const w = measureLabel(ctx, font, text, 0);
      const padX = 6, padY = 4;
      const box = { x0: sx - w / 2 - padX, y0: sy - px * 0.65 - padY, x1: sx + w / 2 + padX, y1: sy + px * 0.65 + padY };
      if (placed.some((p) => boxesOverlap(p, box))) continue;
      placed.push(box);

      const alpha = Math.min(1, (span - minSpan + 10) / 22);
      ctx.font = font;
      ctx.lineWidth = Math.max(2.2, px * 0.24);
      ctx.strokeStyle = `rgba(7, 17, 29, ${(0.84 * alpha).toFixed(3)})`;
      ctx.fillStyle = mapped
        ? `rgba(218, 244, 236, ${(0.92 * alpha).toFixed(3)})`
        : `rgba(186, 210, 232, ${(0.76 * alpha).toFixed(3)})`;
      ctx.strokeText(text, sx, sy);
      ctx.fillText(text, sx, sy);
    }
  }

  function chartClipRect(chart, vp, W, H) {
    const k = vp.dpr * vp.s;
    const x0 = Math.max(0, Math.floor((chart.x - vp.x0) * k) - 2);
    const y0 = Math.max(0, Math.floor((chart.y - vp.y0) * k) - 2);
    const x1 = Math.min(W, Math.ceil((chart.x + chart.width - vp.x0) * k) + 2);
    const y1 = Math.min(H, Math.ceil((chart.y + chart.height - vp.y0) * k) + 2);
    return x1 > x0 && y1 > y0 ? [x0, y0, x1, y1] : null;
  }

  function paint(ctx, vp, {
    labels = true, names = labels, nameStrength = null, own = null, ownMip = null, ownSig = "",
    dim = 0, fast = false, timings = null,
  } = {}) {
    let mark = timings ? performance.now() : 0;
    const lap = (name) => {
      if (!timings) return;
      const t = performance.now();
      timings[name] = (timings[name] || 0) + t - mark;
      mark = t;
    };
    pixels(ctx);
    ctx.globalCompositeOperation = "source-over";
    ctx.globalAlpha = 1;
    const W = ctx.canvas.width, H = ctx.canvas.height;
    const mine = own ? scene.home : null;
    const mipLimit = fast ? MIP_FAST_RPX : MIP_MAX_RPX;

    // Deep inside a chart, where its hexes show at full strength over the whole view, draw straight onto ctx
    // with zero scratch canvas and zero fog-mask cutting.
    const inside = scene.charts.find((chart) => fogs.get(chart).solid(vp.x0, vp.y0, vp.x1, vp.y1) && chart.w.grid.R * vp.s > mipLimit);
    if (inside) {
      if (inside !== mine || mine.src) {
        drawStatic(ctx, { ...vp, x0: vp.x0 - inside.x, y0: vp.y0 - inside.y, x1: vp.x1 - inside.x, y1: vp.y1 - inside.y }, inside.w, {
          lens: null, showResources: false, edgeFog: false, labels,
        });
        washCanvas(ctx, dim);
        lap(`hexes:${inside.id}`);
      } else {
        ctx.fillStyle = SEA;
        ctx.fillRect(0, 0, W, H);
      }
      if (inside === mine) {
        own(ctx, false);
        lap("own");
      }
      if (names) paintNames(ctx, vp, nameStrength);
      pixels(ctx);
      return;
    }

    // 1. Ocean + all 239 countries (pre-rendered worldBase blit when zoomed out, live vector Path2Ds when zoomed in).
    if (scene.world) {
      if (vp.s * vp.dpr <= worldBaseK * 1.15 || fast) {
        ctx.fillStyle = SEA;
        ctx.fillRect(0, 0, W, H);
        const { cv } = worldBaseOf();
        plane(ctx, vp);
        ctx.imageSmoothingEnabled = true;
        ctx.imageSmoothingQuality = "high";
        ctx.drawImage(cv, 0, 0, scene.plane.width, scene.plane.height);
        lap("world");
      } else {
        const scratch = scratchFor(ctx.canvas);
        const sx = scratch.getContext("2d");
        paintWorldVector(ctx, vp, scratch, sx);
        lap("world");
      }
    } else {
      ctx.fillStyle = SEA;
      ctx.fillRect(0, 0, W, H);
      paintFar(ctx, vp);
      lap("far");
      for (const chart of scene.charts) {
        const fog = fogs.get(chart);
        if (!chart.near.length || !overlaps(vp, fog.x, fog.y, fog.w, fog.h)) continue;
        const scratch = scratchFor(ctx.canvas);
        const sx = scratch.getContext("2d");
        pixels(sx);
        sx.globalCompositeOperation = "source-over";
        sx.clearRect(0, 0, W, H);
        if (!paintNearFallback(sx, vp, chart)) continue;
        lap("near");
        cut(sx, vp, fog, fog.near);
        if (chart !== scene.home && homeFog) punchNear(sx, vp, homeFog);
        lap("cut");
        pixels(ctx);
        ctx.drawImage(scratch, 0, 0);
        lap("layer");
      }
    }

    // 2. Charts (EarthCiv editions): pre-baked fogged mipmap when zoomed out, live drawStatic when zoomed in.
    let scratch = null, sx = null;
    const ensureScratch = () => {
      if (!scratch) {
        scratch = scratchFor(ctx.canvas);
        sx = scratch.getContext("2d");
      }
    };
    for (const chart of scene.charts) {
      if (!overlaps(vp, chart.x, chart.y, chart.width, chart.height)) continue;
      const { grid } = chart.w;
      const rpx = grid.R * vp.s;
      const small = rpx < THUMB_BELOW_RPX;

      // Fast pre-baked fogged mipmap path: zero scratch canvas, zero per-frame destination-in!
      if (rpx <= mipLimit && (!own || chart !== mine || ownMip)) {
        const mip = chart === mine && ownMip
          ? getChartMip(chart, dim, ownMip, ownSig)
          : getChartMip(chart, dim);
        plane(ctx, vp);
        ctx.imageSmoothingEnabled = true;
        ctx.imageSmoothingQuality = "high";
        ctx.drawImage(mip, chart.x, chart.y, chart.width, chart.height);
        lap(`mip:${chart.id}`);
        continue;
      }

      // Live zoomed-in path (or minimap without ownMip): combine chart + own onto ONE scratch pass so fog.hex is
      // cut and composited only ONCE instead of twice!
      const rect = chartClipRect(chart, vp, W, H);
      if (!rect) continue;
      const [rx0, ry0, rx1, ry1] = rect;
      const rw = rx1 - rx0, rh = ry1 - ry0;
      ensureScratch();
      pixels(sx);
      sx.globalCompositeOperation = "source-over";
      sx.globalAlpha = 1;
      sx.clearRect(rx0, ry0, rw, rh);
      if (chart !== mine || mine.src) {
        if (small) {
          plane(sx, vp);
          sx.imageSmoothingEnabled = true;
          drawThumb(sx, chart, thumbOf(chart));
        } else {
          sx.save();
          pixels(sx);
          sx.beginPath();
          sx.rect(rx0, ry0, rw, rh);
          sx.clip();
          drawStatic(sx, { ...vp, x0: vp.x0 - chart.x, y0: vp.y0 - chart.y, x1: vp.x1 - chart.x, y1: vp.y1 - chart.y }, chart.w, {
            lens: null, showResources: false, edgeFog: false, labels,
          });
          sx.restore();
        }
        washCanvas(sx, dim, rect);
        lap(`hexes:${chart.id}`);
      }
      if (chart === mine) {
        sx.save();
        pixels(sx);
        sx.beginPath();
        sx.rect(rx0, ry0, rw, rh);
        sx.clip();
        own(sx, small);
        sx.restore();
        lap("own");
      }
      cut(sx, vp, fogs.get(chart), fogs.get(chart).hex, rect);
      lap("cut");
      pixels(ctx);
      ctx.drawImage(scratch, rx0, ry0, rw, rh, rx0, ry0, rw, rh);
      lap("layer");
    }
    if (names) paintNames(ctx, vp, nameStrength);
    pixels(ctx);
    lap("names");
  }

  return {
    paint, fogs, plane, drawThumb, pathOfCountry, nearCacheOf,
    strength: (chart, x, y, layer) => fogs.get(chart).strength(x, y, layer),
  };
}

/**
 * How an edition's name is set across its land at `s` css px per km (paintNames): the text, its size and letter
 * spacing in css px, and how much of it shows (0…1), from full while the edition is under NAME_UNTIL_PX - 90 px wide
 * to nothing 260 px wider.
 */
export function nameStyle(ed, s) {
  const wide = (ed.box[2] - ed.box[0]) * s;
  const text = mapText(ed.name).toUpperCase();
  const px = Math.max(10, Math.min(30, (wide * 0.92) / (text.length * 1.08)));
  return { text, px, gap: px * 0.22, alpha: 1 - Math.min(1, Math.max(0, (wide - NAME_UNTIL_PX + 90) / 260)) };
}

/**
 * A picture of a lattice, a pixel to a hex, drawn where the hexes are (ctx in plane km). Odd rows sit half a hex to
 * the right: the picture is set a quarter of a hex over, between the two.
 */
export function drawThumb(ctx, chart, picture, dx = 0, dy = 0) {
  const { grid } = chart.w;
  ctx.drawImage(picture, chart.x + dx - grid.W / 4, chart.y + dy - grid.H / 2, picture.width * grid.W, picture.height * grid.H);
}
