# Sri Lanka edition (`lk`)

A Sri Lanka edition of EarthCiv: the 9 provinces, their 25 districts and 339 Divisional Secretariat (DS) divisions,
and 55 towns (the Municipal and Urban Councils, with the councils around Colombo as one city), on 3 km hexes. Built
by `pipeline/srilanka.py` (with `srilanka_census.py`, `srilanka_cities.py`, `srilanka_economy.py`,
`srilanka_resources.py`, `srilanka_layers.py` and `srilanka_cityview.py`) into `web/data/lk/`, from the cached inputs
of `pipeline/srilanka_inputs.py` (Phase A; [SRILANKA_INPUTS.md](SRILANKA_INPUTS.md) describes every file).

Run `uv run python -m pipeline serve` from the project root and open
[the local site](http://127.0.0.1:8765/?country=lk).

## Rebuild

```sh
# restore the raw data once (docs/PORTS_PLAN.md, "Restoring raw data"); the raw-srilanka branch is in the
# edition's maker's repository, not this one
git fetch <maker's repository> raw-srilanka:refs/remotes/origin/raw-srilanka
mkdir -p /tmp/raw && git --work-tree=/tmp/raw checkout origin/raw-srilanka -- . && git reset -q
cat /tmp/raw/raw.tar.gz.part-* | tar -xz -C data/raw
uv sync --group build
uv run --group build python -m pipeline.srilanka          # about 30 s; nothing is downloaded
```

The build sets `core.fetch.OFFLINE = True` and stops if a declared raw file is missing. It caches the simplified DS
polygons in `data/interim/srilanka/`.

## Data and map methods

| Publisher and dataset | Vintage | Licence | What the map uses |
| --- | --- | --- | --- |
| [OCHA ROAP, from the Survey Department: COD-AB v03](https://data.humdata.org/dataset/cod-ab-lka) | Boundaries of 2022 | CC BY-IGO | Province, district and DS division of every hex; areas |
| [Department of Census and Statistics (DCS): Census of Population and Housing 2024](https://www.statistics.gov.lk/Population/StaticalInformation/CPH2024) | Census 2024, final results | Government publication, used with credit | Population of every DS division; age; MC/UC/PS split (towns); housing and amenities lenses; ethnicity and religion lenses (context only) |
| [DCS: Statistical Abstract 2024 and 2025](https://www.statistics.gov.lk/Publication/Abstract) | Census 2012 tables; 2019 poverty; agriculture | Government publication, used with credit | 2012 population by district (growth); 2012 council populations; poverty 2019; tea, rubber, coconut and paddy districts |
| [DCS: Mid-year population by district](https://www.statistics.gov.lk/Population/StaticalInformation/VitalStatistics) | 2025 (2024-census based, provisional) | Government publication, used with credit | `employed_population`: residents in the year of the labour survey |
| [Central Bank of Sri Lanka: Provincial GDP](https://www.cbsl.gov.lk/en/statistics/economic-indicators/provincial-gdp) | 2024 (provisional), current market prices | CBSL terms, free reuse with credit | Gold: GDP of every province, by agriculture, industry and services |
| [DCS: Labour Force Survey Annual Report 2025](https://www.statistics.gov.lk/LabourForce/StaticalInformation/AnnualReports) | 2025 | Government publication, used with credit | Workers (Food, Production, Science, Culture), jobs by industry, occupation, unemployment |
| [DCS: Household Income and Expenditure Survey 2019](https://www.statistics.gov.lk/IncomeAndExpenditure/StaticalInformation) | HIES 2019 | Government publication, used with credit | Median monthly household income by district and province |
| [NOAA NCEI: ETOPO 2022](https://www.ncei.noaa.gov/products/etopo-global-relief-model) | 15 arc-seconds | Public domain | Elevation, relief and sea depth (about 40 samples per hex) |
| [Impact Observatory, Microsoft and Esri: Sentinel-2 10 m land cover](https://livingatlas.arcgis.com/landcover/) | 2025 | CC BY 4.0 | Terrain colours; tree cover, cropland and built-up lenses; provinces' `land` |
| [Natural Earth v5.1.2](https://www.naturalearthdata.com/) | 1:10m | Public domain | Southern India as neighbouring land; lakes and rivers |
| [OpenStreetMap via HOT Export Tool](https://data.humdata.org/dataset/hotosm_lka_roads) | Export of 2026-11-03 | ODbL 1.0 | Roads and rail; town points of the councils; cultural-site points |
| [Ceylon Electricity Board: Sales and Generation Data Book 2024](https://www.ceb.lk/publication-media/statistical-reports/en) | 2024 | Government publication, used with credit | Power stations and their capacity |
| [World Resources Institute: Global Power Plant Database](https://datasets.wri.org/datasets/global-power-plant-database) | v1.3.0 | CC BY 4.0 | Points of the power stations (by name) |
| [U.S. Geological Survey: Minerals Yearbook, Sri Lanka](https://www.usgs.gov/centers/national-minerals-information-center/asia-and-pacific) | 2024 chapter | Public domain | Mines, quarries and salterns |
| [Sri Lanka Ports Authority: Annual Report 2024](https://www.slpa.lk/annual-reports) | 2024 | Government publication, used with credit | Port cargo and ship arrivals |
| [OurAirports](https://ourairports.com/data/) | As retrieved | Public domain | Airports with scheduled flights |
| [Sri Lanka Tourism Development Authority: Annual Statistical Report 2023](https://www.sltda.gov.lk/en/annual-statistical-report) | 2023 | Government publication, used with credit | Visitors to Central Cultural Fund sites and national parks (wonders) |
| [UNEP-WCMC and IUCN: World Database on Protected Areas](https://www.protectedplanet.net/country/LKA) | As retrieved | WDPA terms (non-commercial, with credit) | The hexes of the national-park wonders (only derived hexes are published) |
| [University Grants Commission: University Statistics 2024](https://www.ugc.ac.lk/en/statistics.html) | 2024 | Government publication, used with credit | University wonders (undergraduates) |
| [UNESCO World Heritage Centre](https://whc.unesco.org/en/statesparties/lk) | As retrieved | CC BY-SA 3.0 IGO | The eight World Heritage wonders |
| [Disaster Management Centre and UNDRR: DesInventar Sri Lanka](https://www.desinventar.net/DesInventar/profiletab.jsp?countrycode=lka) | Records 1974-2020 | Open, used with credit | Disasters by province and year; the Disaster records lens |
| [Wikidata](https://www.wikidata.org/) | As retrieved | CC0 | Points of harbours, universities, some power stations and graphite mines; yearly airport passengers |

`web/data/lk/sources.json` lists every file with its URL, retrieval time and SHA-256, from
`data/raw/srilanka/manifest.json`. DCS, CBSL, SLTDA, SLPA, UGC and CEB publish no open licence: their figures are
public government statistics, used with credit.

**Map.** Lambert azimuthal equal-area centred at 80.7°E 7.9°N. Hexes have a 3 km radius (2,803 land hexes for
about 65,600 km²; the U.S. 25 km hexes would leave about 40). Each hex takes the DS division holding most of its seven
samples, and the province of that division; a hex needs 4 of its 7 samples on land. 60 km of sea surround the island,
with the tip of southern India (Rameswaram, Point Calimere) as neighbouring land. The lagoons and the large tanks
read as lakes where the land-cover map shows water. Eleven small urban DS divisions (Sri Jayawardanapura Kotte,
Dehiwala, Ratmalana, Galle Four Gravets, Rathgama, Jaffna, Koralai Pattu Central, Kattankudy, Eravur Town,
Sainthamaruthu, Karaitivu) are smaller than a hex and own none; their people are counted everywhere else.

**Divisions.** DS divisions rather than districts: the 2024 census publishes population, age, sex, ethnicity,
religion, housing and amenities for every one, and DesInventar records disasters by DS division. Income, poverty,
labour and GDP exist only by district or province, so a DS division shows its district's figure (the lens
descriptions say so). The census splits Kalmunai into Kalmunai and Kalmunai North Sub; COD-AB has one polygon, which
takes both.

**Growth** is census to census, 2012 to 2024, by district: several DS divisions were split or redrawn between the
censuses (Nuwara Eliya, Galle, Jaffna, Batticaloa), but district boundaries did not change. The 2012 figures are the
district rows of Statistical Abstract Table 2.7 (20,359,439 in all). Towns use the councils' own 2012 populations
(Table 2.4), with no growth shown where the change exceeds 30% (a boundary change or an attribution error is more
likely than real growth: Kalutara, Vavuniya, Point Pedro, Haputale, Valvettiturai).

## Cities

A town is a Municipal Council (MC) or Urban Council (UC) area: the local authorities that are legally urban.

* **The list.** The 64 councils of Statistical Abstract Table 2.4 (census 2012) and Polonnaruwa, a municipal council
  in Table 15.1 (2023) that Table 2.4 does not list.
* **Their 2024 population.** The census gives each Grama Niladhari division's residents by kind of local authority,
  with no council names. They are summed per DS division; each division's MC residents go to the nearest municipal
  council of its district and its UC residents to the nearest urban council (distance from the council's town to the
  division's boundary). Where two councils of a kind stand inside one division (Point Pedro and Valvettiturai), the
  division's residents are split by the councils' 2012 sizes. Every MC and UC resident of the census (2,574,112 and
  1,245,091) is in a town. These are attributions, not published counts.
* **Their kind.** A council is an MC when Table 15.1 lists it, or when the division its town stands in has more MC
  than UC residents in 2024: Kalutara, Vavuniya, Puttalam and Trincomalee became municipal councils after 2023.
* **Their place.** The OpenStreetMap place point of the council's town in its district (HOT export); Horana,
  Panadura and Kattankudy, which OpenStreetMap has no point for, sit at the centre of the DS division of the same
  name. Labels use the councils' usual spelling (Table 2.4 prints some names cut short: `Sri Jayawar. Kotte`,
  `Negambo`, `Kanttankudy`); `LABELS` in `srilanka_cities.py` lists the spellings, which carry no figures.
* **Colombo.** One city of eleven councils: Colombo, Dehiwala-Mount Lavinia, Sri Jayawardenepura Kotte, Moratuwa and
  Kaduwela (MCs), Kolonnawa, Maharagama, Kesbewa and Boralesgamuwa (UCs) in Colombo District, and Peliyagoda and
  Wattala-Mabola (UCs) across the Kelani river in Gampaha District. The rule: the contiguous councils around Colombo
  MC. Negombo, Ja-Ela and Katunayake-Seeduwa (Gampaha) and Seethawakapura (Avissawella, 40 km inland) keep their own
  banners. Colombo is the only `capital` (the commercial capital, with Sri Jayawardenepura Kotte, the administrative
  capital, inside it).
* **Footprint.** The hexes of every DS division in which the town holds at least half of the residents, plus its
  banner hex. `counties` lists every division the town draws residents from, `council_parts` how many from each.
* **Metro or not.** `metro` is true for municipal councils (and Colombo), false for urban councils.

## Economy

Built by `pipeline/srilanka_economy.py`. Ethnicity and religion are not used anywhere in this section.

| Yield or figure | Source | Year | Geography |
| --- | --- | --- | --- |
| **Gold** = GDP | CBSL Provincial GDP at current market prices (`PGDP_current_market_price_20250205.xlsx`) | 2024, provisional | province; below it an estimate |
| **Food, Production, Science, Culture** = workers | LFS 2025 Table 13 (district sectors) and Table 15 (province industries) | 2025 | district sectors, province industries; below them estimates |
| Unemployment | LFS 2025 Table 5.3 (districts), 5.6 (provinces), 3.9% (Sri Lanka) | 2025 | district, province |
| Income | HIES 2019 Table 01, median monthly household income (Rs.) | 2019 | district, province, nation |
| Poverty | Statistical Abstract Table 4.6, poverty headcount ratio | 2019 | district |
| Tree cover, cropland, built-up | Esri Sentinel-2 10 m land cover | 2025 | hex |

**Gold is GDP at current market prices in rupees, 2024.** The nine provinces are CBSL's figures and add up to Sri
Lanka's (Rs. 30.1 trillion; `nation.gdp_cbsl` keeps CBSL's own national column, which they match within a rupee).
CBSL's three sectors leave out taxes less subsidies on products, so they add to `gdp_basic`, less than `gdp`. CBSL
publishes nothing below the province, so **districts are estimated**: each provincial sector is shared over the
province's districts by their workers in that sector (LFS 2025 Table 13), and the unallocated taxes by population.
DS divisions and towns take their district's GDP by population (2024 census). Output is counted where it is
produced and workers where they live, so this is a model, said so in the Gold description and the lens.

**Workers.** Citizens are employed persons (LFS 2025): 8,079,040 in all. The survey gives districts three sectors and
provinces 17 industry groups. A district's industry is its sector total shared by its province's mix inside that
sector; a DS division or town takes its district's by population. Food = agriculture, forestry and fishing;
Production = manufacturing, mining and construction (printed with electricity, gas and water); Science =
professional, scientific and technical plus information and communication. **Culture** is accommodation and food
service: the survey prints arts, entertainment and recreation only with real estate and extraterritorial bodies, so
it cannot be counted alone, and hotels and restaurants are the trade that serves visitors (the yield description says
so). `nation.json` `employed_year` is 2025; each area's `employed_population` is its mid-year 2025 population (DCS,
2024-census based), so a share of residents divides figures of one year.

**Unemployment** is the survey's published rate (no counts are published by district); a town spanning districts
takes the population-weighted mean. DCS warns that district rates have wide margins of error.

**Income and poverty** are from 2019, before the 2022 economic crisis, and are not adjusted for inflation since; the
advisor's caveat says so. `nation.json` `income_year` is 2019.

**Lenses added** (Prosperity): Income, Poverty, Unemployment, Farm work (share of workers in agriculture), GDP per
resident (district, log scale). (Land): Tree cover, Cropland, Built-up; the land-cover map reads tea, rubber and
coconut estates as trees, so tree cover is not natural forest.

## People, daily life and hazards lenses

All from the 2024 census by DS division unless noted: Population (density), Population change (district, 2012-2024),
Median age (single years), Aged 65+, Living in towns (share under a Municipal or Urban Council), Piped water (Table
A14: National Water Supply and Drainage Board, local authority, community and private schemes), Grid electricity
(Table A15), Cooking with firewood (Table A13), and Disaster records (DesInventar, 1974-2020, by DS division).

## Ethnicity and religion

The census publishes ethnicity and religion by DS division. Sri Lanka's history makes care matter more, not less.
The edition maps them as context only, under the same five rules as the Malaysian edition, which
`tests/test_srilanka_edition.py` checks:

1. **Shares, never head counts.** Each lens is one census group's share of all residents of the DS division (Tables
   A6 and A7). Every lens states its denominator and says it is not a head count, and a division's shares add up to
   100%.
2. **One neutral scale.** Every ethnicity and religion lens uses the same neutral colour ramp on a fixed 0-100%
   domain, and none is marked better or worse when higher. Groups follow the census's published order: Sinhalese,
   Sri Lanka Tamil, Indian Tamil / Malaiyaha Tamil, Sri Lanka Moor / Muslim, and Other groups (Burgher, Malay, Sri
   Lanka Chetty, Bharatha, Veddha and other, each a small share almost everywhere, shown together); Buddhist, Hindu,
   Islam, Roman Catholic, Other Christian, Other.
3. **No largest group, no rankings.** No lens shows each division's largest group, and no place is ranked by a
   group's share.
4. **No wonder by community or faith.** Wonders come from published lists and published counts (UNESCO, SLTDA
   visitors, UGC undergraduates), and no rule names a community or a faith. UNESCO's list includes the Sacred Cities
   of Anuradhapura and Kandy and the Dambulla cave temple; they are wonders because UNESCO lists them.
5. **Nothing else reads them.** Ethnicity and religion never feed yields, scores, towns, provinces, the nation, the
   City View, names or advisor text. Only `build_lenses` in `pipeline/srilanka.py` reads Tables A6 and A7, through the
   generic census reader; the test checks that no other module mentions them and that no other data file names a
   group.

## Resources (`resources.json`; provinces' `energy` and `land`)

Built by `pipeline/srilanka_resources.py`. Only published rows at published points.

| Layer | Source | Rule |
| --- | --- | --- |
| Power stations | CEB Sales and Generation Data Book 2024 | Every station of 10 MW or more (CEB units grouped into stations by their code: Kelanitissa's four plants are one site, Sapugaskanda A and B one). The point is WRI's or Wikidata's for the same station (`STATIONS` names each record; WRI's Old Laxapana point lies in the sea off Jaffna, a typo, so Wikidata's is used). 3,894 of the book's 4,648 MW are drawn; the stations with no published point are listed in the summary note and in [SRILANKA_NEEDS.md](SRILANKA_NEEDS.md) |
| Mines, quarries, salterns | USGS Minerals Yearbook 2024, Table 2 | Graphite (Bogala, Kahatagaha, Ragedara, Karasnagala), the six gem areas, Eppawala phosphate, Pulmoddai mineral sands, three salterns and Meetiyagoda kaolin, at the OpenStreetMap town or Wikidata mine their location names. Value: annual capacity in tonnes; the gem areas share one 14.5 million carat capacity, so they carry none |
| Plantation and paddy districts | Statistical Abstract 2025 Tables 5.2, 5.4, 5.20 | Districts with 10,000+ ha of tea or rubber, 20,000+ ha of coconut (Economic Census 2013/14) or 40,000+ ha of paddy harvested in Maha 2023/24, one site per crop on a hex near the district's centre |
| Province `energy` | the stations above | MW per type, mapped stations only |
| Province `land` | Esri land cover | Mean of the hex shares |

Not on the map: the stations no open source places, estates themselves (plantation figures are by district), and
the cement, steel and aluminium plants of the USGS table (industry, not extraction).

## Map layers (`infrastructure.json`, `wonders.json`, `disasters.json`)

Built by `pipeline/srilanka_layers.py`.

| Layer | Source | Rule |
| --- | --- | --- |
| Roads | OpenStreetMap (HOT export) | Motorways (the expressways, class 0) and trunk and primary roads (the A roads, class 1), snapped to hex links |
| Rail | OpenStreetMap | Railway lines except yards and sidings; branch and service lines are tier 1 |
| Ports | SLPA Annual Report 2024 | The five port groups by cargo handled in 2024 (metric tonnes). SLPA prints Trincomalee, Hambantota and Galle and the all-ports total (120.2 million tonnes); Colombo is the total less the three, so it includes the small northern ports, which show ship arrivals only. Points: Wikidata's harbours |
| Airports | OurAirports, Wikidata | Every airport with scheduled flights; passengers from Wikidata's yearly figures (Bandaranaike 2025, 10.1 million; Mattala 2019). Boardings are half, an estimate. The AASL annual report could not be fetched, so the other airports show no traffic |
| Wonders: World Heritage | UNESCO open data | All eight properties, at UNESCO's points; the Central Highlands at its first-listed part, Horton Plains. Ordered by name |
| Wonders: cultural sites (`landmark`) | SLTDA 2023 Table 18(b) | The five Central Cultural Fund ticketed sites with the most visitors that are not inside a World Heritage property: Jaffna Fort, Namal Uyana, Ritigala, Buduruwagala, Ibbankatuwa. Points: OpenStreetMap |
| Wonders: national parks | SLTDA 2023 Table 21(a), WDPA | The eight national parks with the most visitors (Yala, Udawalawe, Kaudulla, Wilpattu, Pigeon Island, Minneriya, Hikkaduwa, Kumana). Horton Plains is shown as the Central Highlands. The Elephant Transit Home and Mirissa whale watching are not parks. `cells` are the hexes inside the park's WDPA polygon |
| Wonders: universities (`research_university`) | UGC 2024 Table 3-02 | The eight state universities with the most undergraduates, at most two per town (Moratuwa is the third in Colombo and is left out). Points: Wikidata |
| Disasters | DesInventar Sri Lanka | Records of natural hazards 1974-2020 by province, type and year, in the shape of the Canadian edition's `cdd` block. Epidemics, animal attacks, house fires, accidents and structural failures are left out. A record is a hazard in a place, not an event; recording was dense to 2010 and thin after. No costs are recorded, so cost fields are null |

### Left out, and why

* **`trade.json`**: no open freight flows between provinces were found.
* **`military.json`**: Wikidata lists 35 military sites, but no personnel or land areas are published to check a base
  list against, and an unchecked list would break the "hand-checked and defensible" rule.

## City View (`districts.json`, `citizens.json`)

Built by `pipeline/srilanka_cityview.py`.

**Industry districts**: the U.S. rule (location quotient 1.25+, 1,000 workers or 1%, up to 5 per city) on each
town's estimated workers. Campus (professional, information, education), Commercial hub (finance), Industrial zone
(manufacturing, mining), Entertainment complex (accommodation and food) and Government plaza (public
administration). No Harbor, Aerodrome, Encampment, Theater square or Aqueduct: the survey prints transport as one
group, no defence or aviation workers, arts only with real estate and utilities only with construction. Councils of
one district share its mix, so read a district as the province's industry concentrated here.

**Citizens**: age (the census's single years of age for the DS divisions the council covers, in the share of each
division's residents it holds; children are 0-14) and occupation (LFS 2025 Table 14, ISCO-08 major groups by
province, applied to the town's workers; armed forces and unidentified occupations, under 1%, are left out). Only the
age row is compared with Sri Lanka. Education, commute and place of birth are missing (no table below the nation was
read). Rows are never split by ethnicity or religion.

## Checks

* Population: the DS divisions add up to the census's 21,781,800; provinces and the nation too.
* GDP: the provinces add up to Sri Lanka's GDP in rupees, which equals CBSL's national column; DS divisions add up
  to their province.
* Workers: 8,079,040 employed (LFS 2025 Table 13).
* Coverage: every province has land; the Jaffna peninsula and its islands (Karainagar, Delft, Kayts), Mannar island
  and the east coast districts have hexes.
* `tests/test_srilanka_edition.py` checks these and the five ethnicity and religion rules.
