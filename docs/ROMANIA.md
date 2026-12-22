# Romania edition

Romania's 41 counties (județe) and Bucharest, 3,181 UATs (municipii, orașe, comune) and 319 towns on a hex map, built
from public data by `pipeline/romania.py`:

```sh
uv run --group build python -m pipeline.romania          # downloads what is missing, then builds web/data/ro/
uv run --group build python -m unittest tests.test_romania_edition
```

Every input is registered in `sources.json` (the Almanac), with the address it was read from, when, and its sha256.
The tests in `tests/test_romania_edition.py` are facts a person checked by hand against their source; add one whenever
a reviewer finds an error, so it cannot come back.

## Rules that hold everywhere

* **Joins by code, never by name.** UATs by SIRUTA code (ANCPI's `natCode` and Eurostat's LAU code are the SIRUTA
  code, INS TEMPO labels start with it, Wikidata has it as P843), counties by NUTS 3 code. Names are only displayed.
* **Every point is checked against a polygon.** ANCPI, Eurostat and Wikidata must list the same 3,181 UATs, and a
  UAT's county is read two ways (Eurostat's LAU table, Wikidata P131); the build stops on any mismatch. A town's
  banner sits at its seat only when the seat lies inside its UAT.
* **Missing is null, never 0.** Estimates are marked: fields ending in `_estimated`, and ≈ in the text.
* **Romanian sites refuse automated clients** (INS's main site, data.gov.ro, ANRE, ANCPI). TEMPO-Online and
  the census site's tables answer; the rest is read from EU and open sources (Eurostat, JRC, Wikidata) or, for ANCPI's boundaries on data.gov.ro,
  from the Internet Archive's copy. Nothing is scraped past an
  anti-bot check.

## Terms of the sources

* **ANCPI** (UAT boundaries, and through them the counties, the coast and the functional urban areas): OGL-ROU-1.0,
  the Romanian open government licence, which allows any reuse, commercial too, with attribution. The map credits it
  ("Boundaries: ANCPI, OGL-ROU-1.0", in Romanian or English) above the lens dock on every view (`edition.json`
  `map_credit`; `editions.json` repeats it so Earth shows it too). No source of the edition has a non-commercial
  condition: GISCO's boundaries, which have one, are not used.
* **OpenStreetMap** (roads and rail): ODbL, "© OpenStreetMap contributors", shown on the map beside ANCPI's credit.
* **INS and Eurostat**: free reuse with attribution, given in the Almanac and in every lens's source.
* **Wikidata**: CC0. **ETOPO1, Natural Earth, USGS, OurAirports**: public domain. **Esri land cover, JRC and WRI power
  plants**: CC BY 4.0. **Election results**: AEP's public reports, read from Code for Romania's copy (MPL-2.0).
  **UNESCO**: its public list. `sources.json` gives each source's terms.

## Map

| Layer | Source | Rule |
|---|---|---|
| UATs and counties | ANCPI's UATs of 7 July 2016 (data.gov.ro, simplified to 10 m); counties from Eurostat's LAU 2024 table | Each hex belongs to the county and UAT under most of its 7 sample points (centre and six at 0.6 R). The grid's corner is fixed (`ORIGIN_KM`), so redrawn boundaries move no hex. Against INS's land-fund areas (AGR101B, 2014), ANCPI's UAT areas are off by 0.42 % at the median, GISCO's 1:1 million ones by 0.82 %; Mărașu (Insula Mare a Brăilei) is 371 km² in both ANCPI and INS, 198 in GISCO |
| Projection, grid | Lambert azimuthal equal-area centred on 46° N 25° E | Pointy-top hexes of 5 km radius (the US uses 25 km); 746 UATs are too small to own a hex |
| Relief | ETOPO1 (1 arc-minute) | Mean ≥ 1,700 m peaks; mean ≥ 600 m or std ≥ 150 m mountains; mean ≥ 200 m or std ≥ 40 m hills; else plains. About 38 / 38 / 24 % plains / hills / mountains (the textbook thirds are 33 / 36 / 31) |
| Land cover | Esri Sentinel-2 10 m land cover | 19 samples per hex. Trees are one class: drawn deciduous below 800 m mean elevation, mixed to 1,200 m, conifer above (a rule of thumb, not a measurement). Tree cover seen from space is ~37 %; the legal forest fund is 29 % |
| Water, rivers, neighbours | Natural Earth v5.1.2 | The Black Sea by ETOPO depth; lakes and the Delta's open water also from the land-cover map |

## People

* **Population** is the RPL2021 census (resident population on 1 December 2021) per UAT, from INS's own table 1.22
  (`Tabel-1.22.xlsx` on recensamantromania.ro; sha256 `3f866efe…5379f983`). Its UAT rows are read by SIRUTA code (the
  villages indented under each UAT are skipped), and the build stops unless every UAT has a row, every county adds up
  to its own row and Romania to 19,053,815 exactly. Wikidata's copies of these figures, used before, were off for 9
  UATs (Cornu Luncii by 1,154, Ștei by 973) and missing one (Grințieș).
* **Growth** is the population by domicile (INS POP107D) from 1 January 2021 to 1 January 2026. Domicile counts people
  who live abroad, so it is higher than the resident population; the residents ÷ domicile lens shows by how much.

## Economy (`pipeline/romania_economy.py`)

| Figure | Source | Rule |
|---|---|---|
| Jobs by industry (yields) | INS FOM103G, civil employed population by CAEN Rev.3 section and county, 2025 | Food = A; Production = B, C and F; Science = J, K and N; Culture = S. CAEN Rev.3 renamed the section letters: check `SECTIONS` before changing a mapping |
| GDP (Gold) | Eurostat nama_10r_3gdp (NUTS 3, current prices), 2024 | In euros as Eurostat publishes them. INS reports in lei; Eurostat converts at the ECB's annual average (2024: 1 € = 4.9746 lei, `ert_bil_eur_a`). The build checks GDP in lei ÷ GDP in euros against that rate and stops if they differ by more than 0.1 %; the rate is in `nation.json` `exchange_rate` and in every GDP description. Romania's GDP is the sum of its 42 counties (€353,423 M), €210 M (0.06 %) under Eurostat's national total (€353,633 M), which also counts the extra-regio territory (`ROZZZ`: activity that belongs to no county) |
| GDP per person | Eurostat nama_10r_3popgdp (average population), 2024 | Counties and Romania divide GDP by the average population of the GDP's year, the one Eurostat's own `EUR_HAB` figures use (Ilfov 2024: €17,500), not by the 2021 census. Towns have none: theirs is an estimate by where people work, so `gdp_population` is null and they are not ranked by it |
| GDP by industry | Eurostat nama_10r_3gva, NACE A*10, 2024 | Gross value added at basic prices |
| Net wage | INS FOM106H, 2025 | Lei a month, one value per county |
| Unemployment | INS SOM101E and SOM101F, the latest month | Registered unemployed ÷ labour resources, by UAT, summed for counties and the nation. Lower than the ILO survey rate |
| Towns | INS FOM104D (employees by UAT), FOM104I (by county and section) | ≈ the county's mix of sections × the town's share of the county's employees; GDP likewise. Both are flagged estimated. Their location quotients compare employees with Romania's employees (`nation.json` `area_jobs`, 2024), never with the employed population (FOM103G, 2025, which counts farmers too) |

## Resources (`pipeline/romania_resources.py`)

| Layer | Source | Rule |
|---|---|---|
| Power plants | JRC Open Power Plants Database v1.0 (2019) | Units summed by plant; plants of 25 MW or more. Each point is checked against WRI's Global Power Plant Database and Wikidata's power stations: kept when either has a station within 10 km, else moved to WRI's point of the same name when Wikidata confirms it (HPP Stejaru, 306 km; HPP Mărișelu, 117 km), else left out and named in the type's description (three Dobrogea wind farms). Plants closed since 2019 still show; most wind and solar parks are not in the database |
| Mines | Wikidata | Items in Romania that are mines, with their products. Copper is preferred over gold for mixed ores (Roșia Poieni). Quarries, generic labels and points rounded to a tenth of a degree (Ditrău, at 25.0 / 46.0) are left out. Not an inventory |
| Oil and gas fields | Wikidata | Items whose class is an oil or gas field. Not an inventory |
| County `energy` | the plants above | MW by type, mapped plants only |

## Map layers (`pipeline/romania_layers.py`)

| Layer | Source | Rule |
|---|---|---|
| Roads | OpenStreetMap (Geofabrik's daily Romania extract, read with DuckDB's spatial extension) | Class 0: `highway=motorway` (the autostrăzi open to traffic); class 1: `trunk` and `primary` (national roads, expressways). Slip roads, roads under construction and smaller roads are left out |
| Rail | OpenStreetMap | `railway=rail` with `usage=main` (tier 0) or `branch` (tier 1) and no `service` tag: sidings, yards and disused lines are left out |
| Airports | Eurostat avia_paoa, latest year; OurAirports positions by ICAO code | Passengers carried; boardings are departing passengers as reported. Large 5M+, medium 1M+. Airports with no figure for the year (Brașov, Constanța and small ones) are not shown, and the rule says which |
| Ports | Eurostat mar_mg_aa_pwhd | Goods handled; Constanța is Romania's only port in the table. Danube ports have no open port-level figures |
| World Heritage | UNESCO's page for Romania (names, inscription years); Wikidata P757 (points) | All 11 properties, one point each: the property's own point, or its first Romanian component when that point is abroad or missing (the beech forests are a property shared by 18 countries) |
| National parks | Wikidata (national park, Q46169, in Romania) | All 13, at their Wikidata point; the build stops on another count. No visitor counts by park are published, so they are ordered by name |
| Landmarks | Wikidata: class-A codes of the List of Historical Monuments (LMI, P1770) | The 20 class-A monuments with pages on the most Wikimedia sites (a measure of fame abroad, not of value; Bran Castle leads), World Heritage items left out, one wonder a hex and at most two a UAT |

## Earthquakes (`pipeline/romania_hazards.py`)

Two lenses in the Hazards group, from the USGS catalogue (ComCat; INFP's ROMPLUS, the Romanian reference, cannot be
read from here). **Earthquakes**: M4+ epicentres since 1973 (the catalogue is complete at M4 from then) within 50 km of
the hex. **Strongest earthquake**: the largest magnitude since 1900 within 100 km. Both measure epicentres, not
shaking: Vrancea's great earthquakes (1940 M7.7, 1977 M7.5, 1986 M7.2, 1990 M7.0) are 90–150 km deep and are felt far
away; the 1977 one did most of its damage in Bucharest, 160 km from its epicentre.

## City View (`pipeline/romania_cityview.py`)

* **Districts** use the U.S. edition's rule (location quotient ≥ 1.25 against Romania's share of employees, FOM104I;
  at least 1,000 employees or 1 % of the town's; up to 5) on the town's estimated employees by section. Education,
  health and culture are shared among a county's towns by INS staff counts by locality (SCL104D teachers, SAN104B
  medical staff, ART121A/122A/123A cultural staff), so they are the town's own; every other section is the county's
  mix. Hotels and restaurants follow the county mix too, so a mountain resort in an industrial county (Sinaia, in
  Prahova) shows as a factory town. No Harbor, Aerodrome or Encampment: no port, aviation or defence employees by place.
* **Citizens**: only the age row, from POP107D (domicile on 1 January 2026, five-year groups). Education, occupation
  and commuting by town exist only in the 2021 census tables, which cannot be read from here; the panel says so.
* **Population year**: the population is the 2021 census, so every row carries `population_year: 2021` and the
  panels say "Population 2021" (`docs/DATA_CONTRACTS.md`, "Years on figures").

## Functional urban areas (`pipeline/romania_fua.py`)

Eurostat's Urban Audit 2024 (on the 2021 census and commuting data) has 32 functional urban areas in
Romania: a city and the UATs from which at least 15 % of the employed commute to it. Together they hold 11.6 million
people (61 %) in 1,400 UATs.

* **Membership** by code, never by name: a UAT belongs to an area when Eurostat's LAU 2024 table gives it the area's
  FUA code, and to its city when it gives it the city's code. The table is statistics, not a map; the area is drawn
  from ANCPI's UATs. It gives the same 1,400 members as GISCO's Urban Audit polygons did.
* **Towns keep their own figures** (Cluj-Napoca: 286,598 residents); the area is shown beside them: under the town's
  headline in the City View (`urban_area`: residents, UATs, the town's share, change by domicile, employees by
  workplace), as the Urban area column of the UAT table and as the Urban areas lens. Every figure is a sum of member
  UATs, so nothing is estimated.
* Some towns near a big city are outside its area in Eurostat's delineation (Turda by Cluj-Napoca, Mioveni by Pitești);
  the map follows the delineation.

## Elections (`pipeline/romania_elections.py`)

The local and European Parliament elections of 9 June 2024, from AEP's final reports (procese-verbale). AEP's site
(prezenta.roaep.ro) refuses automated clients, so they are read from Code for Romania's public copy of its files
(github.com/code4romania/romanian-elections-data, pinned to one commit). Rows carry the UAT's SIRUTA code; Bucharest's
six sectors are summed into Bucharest.

* **Checked against the official result**: the European totals (abroad included) must equal BEC's vote for vote
  (PSD–PNL 4,341,686; AUR 1,334,905; United Right 778,901; UDMR 579,180; S.O.S. 450,040; Nicolae Ștefănuță 275,796;
  18,025,329 voters on the lists; 488,551 invalid), or the build stops.
* **Mayors** (lens and UAT table): the winner and the party on the ballot; Bucharest's is the general mayor. Two
  communes where the leaders tied (Poșaga, Chețani) are blank: a repeat vote decided, and it is not in the files.
  Later party switches and by-elections (Bucharest, December 2025) are not shown.
* **Turnout** is AEP's: voters ÷ voters on the precincts' lists. The lists hold everyone with their domicile in the
  UAT, including people living abroad, so turnout is low where many have left (Vaslui: 17 % locally, with 131,818 on
  the lists and 63,035 residents). In the European election anyone could vote away from home on a supplementary
  list, so some small villages and resorts pass 100 %.
* **European lists**: the share of the valid votes of every list that won seats: the five party lists and Nicolae
  Ștefănuță, an independent (3.08 %, one seat). PSD and PNL ran on one list, so they have one share.
* The parliamentary election of December 2024 (parties separately) and the 2025 presidential election are not in the
  copy; they need AEP's own files.

## Daily life (`pipeline/romania_social.py`)

INS TEMPO locality tables, joined on SIRUTA and divided by the residents at the 2021 census (the domicile count
includes people who have left, and would flatter places with high emigration). A UAT a table does not list is blank,
never 0. Each table uses its latest year with values for 90 % of the UATs it lists; small yearly flows are averaged
over the last three.

| Lens | Table | Rule |
|---|---|---|
| Births | POP201D | Live births a year per 1,000 residents, by the mother's domicile |
| Natural change | POP201D, POP206D | Births − deaths a year per 1,000 residents; negative in most UATs |
| Migration abroad | POP309E, POP310E | Definitive immigrants − emigrants a year per 1,000: only people who move their domicile, the tip of emigration |
| Tourism | TUR105H | Tourist nights in registered accommodation (ten beds or more), the twelve months of the latest full year, per resident |
| Living space | LOC103B | Living floor area at the end of the year per resident; empty homes count |
| Running water | GOS108A | Household drinking water from the public network, litres a day per resident; blank where there is no network |
| Doctors | SAN104B | Doctors in public, mixed and private units per 1,000 residents, counted where the unit is |

## Advisors

The advisors' texts are in `web/data/ro/text.json` (`advisor.*`, `fields.*`): every blurb promises only what the data
has, and every dashboard ends with its sources and caveats. A chart whose figures Romania does not publish (household
income, home values, rents, poverty, degrees, faith, born abroad) is left out, not drawn empty: the views drop any
numeric column with no value in any row. Other differences:

* **Economy**: towns' location quotients compare against Romania's employees by section (FOM104I, `nation.json`
  `area_jobs`), the base towns are counted on, not the employed population, which includes about 1.5 million people
  farming their own land (that base inflated the quotients: manufacturing's by 11 %).
* **People**: median age by domicile for every UAT (POP107D, 1 January 2026; the Age lens), plotted against
  population change, since no born-abroad figures by UAT can be read.
* **Culture**: World Heritage, the 13 national parks and 20 class-A historical monuments; the earthquake lenses stand in for the disaster records Romania does not publish.
* **Military**: not built (no open list of bases or defence staff by county), and it says so.

## Language

The page opens in Romanian (`locale/ro.json`, see [EDITIONS.md](EDITIONS.md#languages)); the EN button in the top bar
switches to English. Numbers are written the Romanian way (19,1 mil., 353 mld. €, 1,9 %). Place names, codes and the
labels drawn on the map stay as they are.

## Not yet

* The parliamentary elections of 1 December 2024.
* The census's other tables by UAT: only its population (table 1.22) is read.
