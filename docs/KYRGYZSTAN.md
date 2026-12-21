# Kyrgyzstan edition (`kg`)

A Kyrgyzstan edition of EarthCiv: the 7 oblasts and the cities of Bishkek and Osh, their 40 rayons and 15 cities
of oblast significance, and 32 towns, on one map of the Tian Shan and the edge of the Fergana valley. Built by
`pipeline/kyrgyzstan.py` (with `kyrgyzstan_nsc.py`, `kyrgyzstan_economy.py`, `kyrgyzstan_resources.py`,
`kyrgyzstan_layers.py`, `kyrgyzstan_hazards.py` and `kyrgyzstan_wikidata.py`) into `web/data/kg/`.

```sh
uv run --group build python -m pipeline.kyrgyzstan     # downloads what is missing, then builds web/data/kg/
uv run --group build python -m pipeline.earth          # after any change to world, cities, nation or the manifest
uv run python -m pipeline serve                        # then open http://127.0.0.1:8765/?country=kg
```

## Data and map methods

| Publisher and dataset | Vintage | Licence | What the map uses |
| --- | --- | --- | --- |
| [Ministry of Emergency Situations, via OCHA (HDX): subnational administrative boundaries (COD-AB)](https://data.humdata.org/dataset/cod-ab-kgz) | Valid from 19 November 2018; reviewed January 2024; file of 18 December 2026 | CC BY-IGO | Oblast and rayon of every hex; areas |
| [National Statistical Committee: Demographic Yearbook 2020–2024](https://stat.gov.kg/ru/publications/demograficheskij-ezhegodnik-kyrgyzskoj-respubliki/) | Published 3 October 2025 | Official statistics, no open licence stated | Population of rayons, cities, towns, oblasts and the nation; growth; births, deaths and marriages by rayon |
| [National Statistical Committee: open data, categories 28, 29, 39, 89, 104, 112, 393, 2397](https://stat.gov.kg/ru/opendata/) | 2024 (GRP, yields, wage); 2025 (population check) | Official statistics, no open licence stated | The five yields, GDP and GRP per person, wages, a check of the yearbook's oblast totals |
| [World Bank: official exchange rate (PA.NUS.FCRF)](https://data.worldbank.org/indicator/PA.NUS.FCRF?locations=KG) | 2015 to latest | CC BY 4.0 | Dollar figures beside som |
| [NOAA NCEI (via ERDDAP): ETOPO1](https://www.ncei.noaa.gov/products/etopo-global-relief-model) | 1 arc-minute | Public domain | Elevation and relief |
| [Impact Observatory, Microsoft and Esri: Sentinel-2 10m Land Use/Land Cover](https://livingatlas.arcgis.com/landcover/) | Latest annual map | CC BY 4.0 | Terrain; forest, farmland, pasture, built-up, bare ground, snow and ice |
| [Natural Earth v5.1.2](https://www.naturalearthdata.com/) | v5.1.2 | Public domain | Neighbouring land, lakes and rivers |
| [OpenStreetMap contributors, via Geofabrik](https://download.geofabrik.de/asia/kyrgyzstan.html) | As downloaded | ODbL 1.0 | Roads, rail, town positions |
| [World Resources Institute: Global Power Plant Database](https://datasets.wri.org/datasets/global-power-plant-database) | v1.3.0 (2021) | CC BY 4.0 | Power plants |
| [OurAirports](https://ourairports.com/data/) | As retrieved | Public domain | Airports |
| [Wikidata](https://www.wikidata.org/) | Query results at build time | CC0 | Plant checks and additions, mines, airport passengers, World Heritage parts, parks, monuments, peaks, lakes |
| [U.S. Geological Survey: ANSS ComCat](https://earthquake.usgs.gov/earthquakes/search/) | 1900 to November 2026 | Public domain | Earthquake lenses |

`web/data/kg/sources.json` lists every file with its URL, retrieval time and SHA-256.

### Reaching the National Statistical Committee

stat.gov.kg does not answer from outside Kyrgyzstan's networks. Every Committee file is read from the Internet
Archive's copy, pinned to one capture by its timestamp in the URL (`https://web.archive.org/web/<stamp>id_/…`), so a
rebuild reads the same bytes. The captures are listed in `kyrgyzstan_nsc.TABLES`, `kyrgyzstan_economy` and
`kyrgyzstan_nsc.YEARBOOK_URL`. To move to newer figures, find a newer capture in the Archive's index
(`https://web.archive.org/cdx/search/cdx?url=stat.gov.kg/ru/opendata/category/<id>/json`) and change the stamp.

The portal states no licence. The edition uses the figures as official statistics with the Committee named as the
source on every panel, as the other editions do with their statistics offices.

### Joins

OCHA's boundaries carry each unit's SOATE code (the state classifier of administrative-territorial units) in
`adm1_srcid` and `adm2_srcid`; it is the key of every file. The Committee's tables name their rows in Russian only.
`kyrgyzstan_nsc` maps each name to its code (`OBLAST_NAMES`, `UNIT_NAMES`, `TOWN_NAMES`) after folding it
(`fold`: lower case, Latin look-alike letters to Cyrillic, no spaces around hyphens). The build stops on a row it
cannot map and on a unit with no row. Names that differ between the two: Kara-Buura rayon is «Айтматовский район»
in the yearbook (renamed in 2021); OCHA's «Ak-Bashy» is At-Bashy.

### Population

All population figures are the resident population at the start of 2023 from yearbook table I.1.7. That is the
last year on the borders the map draws: the 2024 administrative reform moved Bishkek's and Osh's borders and merged
rayons, and table I.1.7.1 (2024, 2025) is on the new borders. Growth is the change from the start of 2021 to the
start of 2023 in the same table.

The build checks that the 55 units add up to the yearbook's oblasts and nation exactly, and that each oblast is
within 0.5% of open-data table 39 for the same year (both on the old borders).

- **Kök-Jangak** is a unit of its own on OCHA's map but is counted inside Suzak rayon in the yearbook. The map takes
  it out: Suzak = Suzak − Kök-Jangak (`COUNTED_INSIDE`).
- **Towns** inside rayons (17) have their own population from the same table. A town whose growth is beyond ±25%
  between the two years had its borders changed (Kerben, Kadamjai) and shows none; Bazar-Korgon has no 2021 figure.

### Towns

`cities.json` has the 32 towns of the yearbook: the 15 cities that are units of the map (Bishkek, Osh, the 13 cities
of oblast significance, Kök-Jangak) and 17 towns of rayon significance. Each banner stands at the town's
OpenStreetMap place node, matched by Russian name (`kyrgyzstan.TOWNS`; OSM names Jalal-Abad's node «Манас» and
spells Tokmok «Токмак» and Bazar-Korgon «Базар-Курган»). The node must lie in its unit (or within 3 km of it).
Kara-Köl is the exception: OCHA's 1.2 km² polygon for the city lies 39 km east of the town, by Ketmen-Töbö, a
settlement the city administers. Its node need only lie in Jalal-Abad oblast (`NODE_ELSEWHERE`).

A town's id is lower-case ASCII, because share pages are routed by it (`/share/kg/city/<id>/`): `kg-` and the SOATE
code without its `KG` for a town that is a unit (`kg-11000000000` is Bishkek), `kg-` and the English name for a town
inside a rayon (`kg-ozgon`).

A city that is a unit owns that unit's hexes; ten of them are smaller than a hex and own only their banner's.
Bishkek and Osh are first-level units, so their economic figures are the Committee's own. The other towns have no
published economic figures.

### Economy and yields

All by oblast and the cities of Bishkek and Osh, for 2024 (the latest year of gross regional product):

| Yield | Figure | Unit |
| --- | --- | --- |
| Food | Gross output of agriculture, forestry and fishing at current prices (category 89) | som |
| Production | Investment in fixed capital (category 104). The open data has no industrial output by oblast. | som |
| Gold | Gross regional product at current prices (category 29); the parts add up to GDP within 0.5% (checked) | som |
| Science | Graduates of higher education (category 393), counted where the university is; none for Osh oblast | graduates |
| Culture | Sales of hotel and restaurant services (category 2397) | som |

GRP per person is GRP ÷ the Committee's per-person GRP (category 28), which gives the average population it divides
by (`gdp_population`). Wages are the average monthly nominal wage of employees (category 112).

**The 2024 figures of four units are on the new borders.** The Committee's 2024 figures for Bishkek, Osh, Chüy and
Osh oblast count the borders after the 2024 reform, which moved the two cities' borders out into the two oblasts. The
map and its population are on the borders before it. `gdp_population` shows the shift:

| Unit | Start of 2023, the map's borders | 2024, the figures' borders |
| --- | ---: | ---: |
| Bishkek | 1,145,000 | 1,308,300 |
| Osh | 361,300 | 468,286 |
| Chüy | 1,068,700 | 964,591 |
| Osh oblast | 1,460,400 | 1,405,799 |

GRP per person divides by the population on the GRP's own borders, so it holds. A unit's figures set beside its
population on the map do not: Bishkek's City View gives it 47% of GDP beside 16% of the people, and on the GDP's
borders it has 18% of the people. The economy, prosperity and explorer caveats, the yields' descriptions and the city
panel's footnote say so. EarthCiv shows the newest year with its label, so the note is kept rather than going back to
2023's figures.

### Terrain

- **Relief** is set by the spread of height inside a hex, not its altitude: nine tenths of Kyrgyzstan is above
  1,000 m, so altitude alone would make the whole country mountains. Under 60 m of spread is flat (valley floors and
  the high plateaus, syrts), 60 m hills, 180 m mountains; a mean of 3,600 m or a sample at 4,600 m with a mountain's
  spread is peaks. On the current build the land hexes split 8% flat, 23% hills, 50% mountains, 19% peaks.
- **Lakes** are Natural Earth's lakes and the land-cover map's water: Issyk-Kul, Song-Köl, Chatyr-Köl, the Toktogul
  reservoir.
- **Enclaves and border slivers** are a neighbour's land. OCHA cuts the Uzbek and Tajik enclaves out of Kyrgyzstan,
  and in places its border runs inside Natural Earth's outline of the country. A sample inside Natural Earth's
  Kyrgyzstan and outside every OCHA oblast is therefore counted as foreign land. Before this rule such samples fell on
  no outline, and 27 hexes where most of them did were drawn as lakes: Shakhimardan, and ridges on the Chinese and
  Tajik borders.
- **Forest** is one class in the land-cover map. A forest hex is drawn deciduous below 1,700 m mean height (walnut
  and juniper woods), mixed to 2,100 m and conifer above (Schrenk's spruce): a rule of thumb, not a measurement.
- **Rangeland** (the summer pastures, jailoo) is drawn as grassland and has its own Pasture lens.

### Lenses

People: population density, change 2021–2023, births, deaths and marriages per 1,000 (yearbook tables II.2.12,
II.2.13, III.3.4, rayon figures). Prosperity: wage and GRP per person, one value per oblast. Hazards: earthquakes M4+
since 1973 within 50 km, and the strongest within 100 km. Land: pasture, farmland, forest, built-up, bare ground,
snow and ice.

Infant mortality by rayon (table II.2.26) is left out: deaths are recorded where the hospital is, so rural rayons
show almost none and Bishkek shows 46.8 per 1,000 births.

### Layers

- **Roads**: OSM `highway=trunk` (international roads) and `primary` (national roads). **Rail**: `railway=rail`
  without a `service` tag.
- **Airports**: OurAirports' Kyrgyz airports with scheduled service, with passengers where Wikidata has a figure.
- **Power plants**: WRI plants of 25 MW or more, each confirmed by a Wikidata station within 10 km, plus Wikidata
  stations of 25 MW or more that WRI lacks. WRI's At-Bashy plant has no Wikidata station nearby and is left out.
- **Wonders**: the three World Heritage properties with parts in Kyrgyzstan, the national parks and nature reserves,
  and the monuments, peaks and lakes with pages on the most Wikimedia sites. A lake or reserve whose point is on the
  water is drawn at the nearest shore hex (Issyk-Kul's reserve point is mid-lake).

## Not on the map

- Figures after the 2024 reform, and rayons as they are now.
- Unemployment by rayon, industrial output by oblast, and any economic figure for rayons or towns.
- Disasters other than earthquakes: no open event database with losses is published.
- City View districts and citizens: there is no workers-by-industry table below the oblast.
