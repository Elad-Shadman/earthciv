# Australia edition (`au`)

An Australia edition of EarthCiv, after Andrej Karpathy's [usaciv](https://karpathy.ai/usaciv): the six states and two
mainland territories, their 545 Local Government Areas (LGAs) and 102 cities, drawn as a strategy-game hex map from
public data. Built by `pipeline/australia.py` (with `australia_read.py`, `australia_economy.py`,
`australia_lenses.py`, `australia_resources.py`, `australia_layers.py` and `australia_cityview.py`) into
`web/data/au/`, from the raw files that `pipeline/australia_inputs.py` declares and
[AUSTRALIA_INPUTS.md](AUSTRALIA_INPUTS.md) describes.

Run `uv run python -m pipeline serve` from the project root and open
[the local site](http://127.0.0.1:8765/?country=au).

## Rebuild

```sh
uv run --group build python -m pipeline.australia --offline   # from data/raw/australia/ only (about 20 s)
uv run --group build python -m pipeline.australia              # first download what is missing
```

`data/raw/australia/` is not in this repository: the second command downloads it from the publishers, and the
edition's maker keeps the archive this build used on a `raw-australia` branch of their own repository
([PORTS_PLAN.md](PORTS_PLAN.md), "Restoring raw data"). `--offline` sets `core.fetch.OFFLINE`, so nothing is downloaded. The build is deterministic: the same raw
files give the same JSON.

## Data and map methods

| Publisher and dataset | Vintage | Licence | What the map uses |
| --- | --- | --- | --- |
| [ABS: ASGS Edition 3 digital boundaries](https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs-edition-3) | States and SUA 2021; LGA 2025 | CC BY 4.0 | State or territory and LGA of every hex; city footprints and banners (SUA) |
| [ABS: ASGS allocation files](https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs/edition-3-july-2021-june-2026/access-and-downloads/allocation-files) | 2021 | CC BY 4.0 | SA2 to SUA membership (place-of-work counts for cities) |
| [ABS: Census 2021 General Community Profile DataPacks](https://www.abs.gov.au/census/find-census-data/datapacks) | 10 August 2021 | CC BY 4.0 | Workers by industry (yields), income, rent, age, birthplace, language, education, home ownership, ADF service, unemployment (2021), citizens, Indigenous status and religion (context lenses) |
| [ABS: Census 2021 Working Population Profile DataPacks](https://www.abs.gov.au/census/find-census-data/datapacks) | 10 August 2021 | CC BY 4.0 | City View districts (jobs where people work, ANZSIC subdivisions) and the occupation row |
| [ABS: Regional population (ERP)](https://www.abs.gov.au/statistics/people/population/regional-population/latest-release) | 30 June 2025 (released 2026) | CC BY 4.0 | Population and growth (2021 to 2025) of Australia, states, LGAs and cities |
| [ABS: Australian National Accounts, State Accounts](https://www.abs.gov.au/statistics/economy/national-accounts/australian-national-accounts-state-accounts/latest-release) | 2025-26 | CC BY 4.0 | Gold (GSP, current prices), GSP per person, industry gross value added |
| [ABS: Labour Force, Australia](https://www.abs.gov.au/statistics/labour/employment-and-unemployment/labour-force-australia/latest-release) | 2025 annual average | CC BY 4.0 | Unemployment of Australia and the states |
| [DEWR: Small Area Labour Markets](https://www.dewr.gov.au/employment-research/small-area-labour-markets) | June quarter 2026 | CC BY 4.0 | Unemployment lens and LGA column |
| [ABS: Data by Region](https://www.abs.gov.au/statistics/people/people-and-communities/data-region) | latest year per LGA | CC BY 4.0 | House prices (HOUSES_3), median employee income (INCOME_2, ATO) |
| [NOAA: ETOPO1](https://www.ncei.noaa.gov/products/etopo-global-relief-model) | every 2nd arc-minute | Public domain | Elevation, relief, sea depth |
| [Esri and Impact Observatory: Sentinel-2 10 m land cover](https://livingatlas.arcgis.com/landcover/) | latest annual map | CC BY 4.0 | Terrain, land lenses, states' `land` |
| [Natural Earth v5.1.2](https://www.naturalearthdata.com/) | 1:10m | Public domain | Neighbouring land, lakes, rivers, banner points, roads and rail |
| [Geoscience Australia: Major Power Stations](https://services.ga.gov.au/gis/rest/services/Electricity_Infrastructure/MapServer/1) | as retrieved, 2026 | CC BY 4.0 | Power stations by fuel with capacity |
| [Geoscience Australia: Australian Operating Mines 2025](https://data.gov.au/data/dataset/australian-operating-mines-map-2025) | December 2025 | CC BY 4.0 | Operating mines by commodity group |
| [BITRE: Airport traffic data](https://www.bitre.gov.au/publications/ongoing/airport_traffic_data) | calendar 2025 | CC BY 4.0 | Airports and hub classes (boardings) |
| [BITRE: Australian sea freight 2023-24](https://www.bitre.gov.au/publications/2025/australian-sea-freight-2023-24) | 2023-24 | CC BY 4.0 | Ports (international tonnes, top ten each way) |
| [OurAirports](https://ourairports.com/data/) | as retrieved | Public domain | Airport positions |
| [DCCEEW: CAPAD 2024](https://gis.environment.gov.au/gispubmap/rest/services/ogc_services/CAPAD/MapServer/0) | 30 June 2024 | CC BY 4.0 | National-park wonders (by area) and their footprints |
| [Department of Education: HERDC research income](https://www.education.gov.au/research-block-grants/resources/research-income-time-series) | 2024 | CC BY 4.0 | Research-university wonders |
| [NEMA: DRFA activation history by LGA](https://data.gov.au/data/dataset/drfa-activation-history-by-lga) | September 2017 to 11 August 2026 | CC BY 2.5 AU | Disasters lens, LGA column and the Culture advisor |
| [Wikidata](https://www.wikidata.org/) | as retrieved | CC0 | World Heritage properties (UNESCO's list), campus points, defence bases, port points, visitor counts, oil fields |

`sources.json` (the Almanac's Sources page) lists every file with its URL, SHA-256 and retrieval time from
`data/raw/australia/manifest.json`.

**Map.** GDA94 Australian Albers (EPSG:3577), an equal-area projection, cut into 25 km hexes (103 × 114, 4,758 land
hexes), the U.S. edition's size: Australia is close to the lower 48 in area. The grid covers the mainland, Tasmania and
the near islands (Boigu Island to South East Cape, Steep Point to Cape Byron) plus 200 km. Each hex takes the state and
the LGA holding most of its seven samples; a hex whose samples miss the generalised LGA edge takes the LGA its samples
touch. Jervis Bay Territory is sampled as New South Wales so the coast has no hole; it is listed off the map with the
other territories. Papua New Guinea, Indonesia and Timor-Leste are neighbouring land. Off the map: the Other
Territories (Jervis Bay, Christmas Island, Cocos (Keeling) Islands, Norfolk Island), Lord Howe Island and Macquarie
Island; their people count in Australia's total (the national population is the ABS AUS row).

**Water and land cover.** Water depths and coast classes follow the U.S. world builder. Lakes are Natural Earth's
permanent lakes and reservoirs only: the salt lakes (Eyre, Torrens, Gairdner, Mackay) are dry most years and stay land.
Land cover is sampled on a 4 km lattice inside each hex (about 100 samples). Esri's classes map to the engine's:
trees to "Forest & woodland", crops to cropland, built area to urban (30%+ of samples), bare ground to barren, and
rangeland (grass and scrub alike) to "Rangeland (grass & scrub)", the engine's scrub id, so the interior reads as
rangeland. Grazing land is rangeland in this map, not farmland, so the Farmland lens is crops only.

## Regions, divisions and cities

* **Regions** are the 8 states and territories (ISO 3166-2:AU codes NSW, VIC, QLD, SA, WA, TAS, NT, ACT).
* **Divisions** are Local Government Areas on 2025 boundaries (545 on the map). Reasons: LGAs are the country's
  second level of government (the county analogue), about 550 is the size the plan asks for, and ERP, SALM and DRFA
  all publish on them. SA2s (2,473) would be several per hex in the cities and are not a government. The 2021 Census
  is joined by LGA 2021 code: Merri-bek takes Moreland's figures (renamed); East Arnhem and Groote Archipelago (split in
  2025) both take the old East Arnhem's rates, and its counts are shared by their own 2021 ERP.
* **Cities** are the ABS Significant Urban Areas (SUA 2021) with 10,000 or more residents at 30 June 2025: 102 cities.
  A city of 100,000+ is a "major city", the rest "regional cities". Each banner shows the first-named city (Canberra
  for Canberra - Queanbeyan, Albury for Albury - Wodonga) at a Natural Earth settlement named in the title within 5 km
  of the SUA, else the largest one inside it; every city gets its own hex (five were nudged to a free hex). A city's
  footprint is the land hexes whose centre or four of seven samples fall in the SUA. SUAs are built from SA2s, not
  LGAs, so a city has no `counties` list and nothing is summed over LGAs; `lgas` lists the LGAs it overlaps for
  reference. counties.json `cbsa` names the city holding at least half of an LGA's area.

## Economy

| Figure | Source | Year | Areas |
| --- | --- | --- | --- |
| **Gold** = GSP | ABS State Accounts, Table 1, current prices | 2025-26 (`gdp_year` 2026) | states; Australia = their sum (= GDP, A$2,938.5 bn) |
| GSP per person | GSP ÷ (GSP ÷ the ABS's GSP per capita): the ABS's own average population | 2025-26 | states, Australia |
| GSP by industry | State Accounts tables 2-10, industry gross value added, current prices, 19 ANZSIC divisions plus ownership of dwellings | 2025-26 | states, Australia |
| **Food, Production, Science, Culture** | Census G54, employed people 15+ by industry where they live | 2021 | Australia, states, cities, LGAs |
| Unemployment | Labour Force, original series, average of the 12 months | 2025 | Australia, states |
| Unemployment | DEWR SALM, smoothed (four quarters) | June quarter 2026 | LGAs |
| Unemployment (2021 Census) | Census G43 | 2021 | every area; the only rate for cities |
| Income | Census G02 median total household income, weekly × 52 | 2021 | every area |
| Rent | Census G02 median weekly rent | 2021 | every area |
| House price | Data by Region HOUSES_3, median established house transfer | latest year per LGA | LGAs |

Yields follow the U.S. and Canadian mapping: Food = agriculture, forestry and fishing; Production = manufacturing,
construction and mining; Science = professional, scientific and technical services plus information media and
telecommunications; Culture = arts and recreation services. The **ABS publishes no GDP below the state**, so cities
and LGAs have `gdp: null` (never an estimate) and the Gold report ranks states only. Unemployment has three sources by
geography; each row carries `unemployment_year`, and the national row's `unemployment_by_year` gives Australia's rate
for 2021, 2025 and the SALM window (July 2025 to June 2026, labelled 2026) so every area is compared with the nation
in its own year. Cities have no survey rate (`unemployment: null`) and show their 2021 Census rate, as Canada's
census agglomerations do. Census night, 10 August 2021, fell during the Sydney, Melbourne and Canberra lockdowns:
the census unemployment rate (5.1%) and work-from-home share are higher than usual, and the text pack says so.

## Lenses

25 lenses: Population, Population change, Income, Employee income (ATO), Unemployment (SALM), Home value (house sales),
Rent, Median age, Born abroad, Other languages, Degrees (15+; the ABS table starts at 15), Homeowners, Veterans (first
asked in 2021), Disasters (DRFA activations), Tree cover, Farmland, Built-up, plus the context lenses below. Each hex
shows the LGA holding most of its samples; colours span the 2nd to 98th percentile of hexes, as in the U.S.

## Indigenous status and religion

The 2021 Census publishes Aboriginal and Torres Strait Islander status (G07) and religious affiliation (G14) by LGA.
The edition maps them as context only, under the five rules Malaysia applies to ethnicity and religion
([MALAYSIA.md](MALAYSIA.md#race-and-religion)), checked by `tests/test_australia_edition.py`:

1. **Shares, never head counts**, of residents who answered (both questions allow "not stated"; religion is
   optional), each lens saying so.
2. **One neutral scale**: the same colour ramp on a fixed 0-100% domain for every lens, none marked better or worse.
3. **No largest group, no rankings**: no "largest group" or category lens, no place ranked by a share.
4. **No wonder by community or faith**: wonders come from UNESCO's list, CAPAD areas, research income and visitor
   counts; no rule names a community or a faith.
5. **Nothing else reads them**: yields, cities, states, the nation, counties.json, the City View and the advisors never
   use these figures; `australia_economy.py` and `australia_cityview.py` never open G07 or G14.

## Resources (`resources.json`, states' `energy` and `land`)

| Layer | Rule |
| --- | --- |
| Power stations | Every Geoscience Australia major power station with status Operational, typed by primary fuel and technology (coal, gas, diesel and oil, hydro, pumped storage, wind, solar, bioenergy), valued by generating capacity. A capacity of 0 or blank is unknown (null). |
| Mines | Every GA operating mine (status "Operating mine", December 2025), typed by commodity group (iron ore, coal, gold, copper, zinc-lead, nickel, lithium, bauxite, mineral sands, critical minerals, uranium, industrial minerals). GA publishes no production, so mines carry no value. Mines developing or on care and maintenance are left out. |
| Oil and gas | The nine oil fields Wikidata locates. Not an inventory: the offshore gas fields and LNG plants are missing (see [AUSTRALIA_NEEDS.md](AUSTRALIA_NEEDS.md)). An offshore site goes to the nearest coast hex (12 rings) and says so. |
| State `energy` | MW summed over the mapped stations, as Canada: not the state's total capacity. |
| State `land` | Mean of the hex shares; pasture and shrub are null (no such class), rangeland is `grass`. |

## Map layers

* **Roads and rail**: Natural Earth 1:10m, as Malaysia and Canada (class 0 = scale rank 5 or less).
* **Airports**: every airport with 10,000+ boardings in calendar 2025 (BITRE, domestic and international outbound
  revenue passengers), placed with OurAirports; hub classes by the FAA's shares of national boardings. 75 airports;
  Lord Howe Island is off the map, Norfolk Island off the map and unmatched, Thursday Island unmatched.
* **Ports**: BITRE Australian Sea Freight 2023-24, Table 1.4: the ten ports with the most international exports and
  the ten with the most imports by weight (16 ports, offshore facilities left out). A port in only one list carries
  only that direction and `lower_bound: true`. No national per-port table covers the rest.
* **Wonders** (62): every UNESCO World Heritage property on the map (18; Heard and McDonald Islands, Lord Howe Island
  and Macquarie Island are off it), listed not ranked; the 15 largest national parks in CAPAD 2024, leaving out parks
  that hold a World Heritage point (Australia publishes no national park-visit count, so parks rank by area, the rule
  says so); the 20 universities with the most HERDC research income in 2024, at most two per city; and the most-visited
  places among Wikidata's yearly visitor counts since 2015, one per city (9).
* **Military**: 68 current defence establishments among Wikidata's items (RAAF bases, HMAS shore establishments,
  Army barracks and training areas), all tier "base" (Defence publishes no area or headcount by base). Serving members
  and veterans are 2021 Census G22 counts (residents 15+, by residence). Encampment cities follow the U.S. rule on the
  census share: 14 cities, Townsville, Darwin, Singleton, Medowie and Sale as fortresses. `military.json` `labels`
  words the census military view.
* **Disasters**: NEMA's Disaster Recovery Funding Arrangements activations (378 events since September 2017), in the
  `fema` block shape with Australia's own wording (`label`, `agency`, `callout`, `heading`, `noun`, `id_prefix`). Each
  event counts once per LGA under its main hazard (cyclone, flood, bushfire, storm, other). No damage dollars.
* **Trade**: none. The ABS merchandise trade files are state-to-country and no open regional freight flows were
  fetched, so `trade.json` is not built and the manifest does not list it.

## City View

* **Districts** (`districts.json`, `rule.counts: "workplace"`): the U.S. rule (location quotient 1.25+, specialities at
  3, up to five per city, ranked by jobs above the national norm) on the Working Population Profile's W09: employed
  people counted where they work, by ANZSIC subdivision, summed over each SUA's SA2s. The catalog keeps the engine's
  ten districts in ANZSIC terms (Campus = computer systems design, universities and TAFE, publishing, data services;
  Encampment = Defence, uniformed and civilian; Government plaza = public administration at every level). Canberra,
  the national capital, is named for its Government plaza ("Capital city").
* **Citizens** (`citizens.json`): occupation where people work (W13, ANZSCO sub-major groups mapped onto the U.S.
  categories), age (G04, under 18, 18-34, 35-64, 65+), travel to work on census day (G62), highest post-school
  qualification of people 15+ (G49 with G43), and birthplace (G01).

## Engine changes

Data-driven, as [EDITIONS.md](EDITIONS.md) requires, with the U.S., Canadian and Malaysian views unchanged (harness
diff: identical text and outline):

* `ext/advisors/views/economy.js`: when no city has a GDP figure, no GDP circles or size legend (it threw on an empty
  legend).
* `ext/advisors/views/culture.js`: the FEMA-shaped disasters block takes its wording from optional `fema` fields and
  the manifest's division terms; NOAA columns only with a `noaa` block.
* `ext/advisors/views/military_census.js`: wording from optional `military.json` `labels` and the manifest's region
  terms; land-area legend only when bases have areas.
* `ext/advisors/core/data.js`: `districts.json` `rule.counts: "workplace"`.

## Known gaps

See [AUSTRALIA_NEEDS.md](AUSTRALIA_NEEDS.md) for each input still wanted and where to fetch it: city and LGA GDP,
regional freight flows, per-port throughput beyond the top ten, oil and gas fields and LNG plants, defence
personnel by base, national park visits, and an official list of defence establishments.
