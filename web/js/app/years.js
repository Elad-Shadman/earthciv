// Figures from different years (an edition with label_years; DATA_CONTRACTS.md, "Years on figures"): the year a figure
// is from, and the figures of that same year it may be divided by or compared with, so no ratio or comparison mixes
// two years.
import { defaults, txt } from "./text.js";

defaults({
  "report.employed_period": "{year} Census",
});

/** The year of the employed counts (employed, jobs, the worker yields): nation.json employed_year, else census_year. */
export const employedYear = (nation) => nation?.employed_year ?? nation?.census_year ?? null;

/** That year as the top bar and panels name it: "2021 Census", or the edition's own wording for its survey. */
export const employedPeriod = (nation) => txt("report.employed_period", { year: employedYear(nation) ?? "" });

/**
 * The nation's jobs that a row's are compared with (location quotients): nation.json `area_jobs`, counted the way the
 * row's are, where the row counts employees by workplace (`employed_kind: "employees"`, Romania's towns) and the nation
 * has them; else the nation's own `jobs`. {jobs, employed, year}.
 */
export const nationJobs = (o, n) =>
  o?.employed_kind === "employees" && n?.area_jobs
    ? { jobs: n.area_jobs, employed: n.area_employed, year: n.area_jobs_year ?? null }
    : { jobs: n?.jobs, employed: n?.employed, year: n?.employed_year ?? null };

/**
 * `workplace_jobs` (a city's jobs counted where the work is, beside its employed residents; Israel) in the shape of a
 * row's employed counts, with the nation's to compare them with: [row, nation].
 */
export const asEmployed = (o, nation) => {
  const all = nation?.workplace_jobs;
  return [{ jobs: o.workplace_jobs.industries, employed: o.workplace_jobs.total },
    { industries: all?.labels, nation: { jobs: all?.industries, employed: all?.total } }];
};

/** The residents a row's employed counts are a share of: its population in the counts' year, where the row gives it. */
export const employedBase = (o) => o?.employed_population ?? o?.census_population ?? o?.population ?? null;

/**
 * The national unemployment rate to compare `o`'s with: the nation's rate in the year of `o`'s (national row
 * unemployment_by_year, where areas' rates come from different years), else the nation's own rate.
 */
export const nationalUnemployment = (n, o) => n?.unemployment_by_year?.[o?.unemployment_year] ?? n?.unemployment ?? null;

/** The year of the unemployment rates in `rows` (the first row that has one), else `fallback`. */
export const unemploymentYear = (rows, fallback = null) =>
  (rows || []).find((o) => Number.isFinite(o?.unemployment))?.unemployment_year ?? fallback;
