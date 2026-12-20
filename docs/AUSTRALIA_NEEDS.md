# Australia edition: inputs still wanted

The Phase B build (`pipeline/australia.py`) ran from `data/raw/australia/` only. These inputs were missing, so the
edition leaves the figure null (never zero, never invented) or the layer out. Each is a candidate for a second local
fetch round (Phase A); add it to `pipeline/australia_inputs.py`, describe it in [AUSTRALIA_INPUTS.md](AUSTRALIA_INPUTS.md)
and wire it into the build. The candidate addresses were not checked from the cloud sandbox (it reaches only GitHub,
PyPI and npm), so confirm each one locally.

| Missing | Effect now | Candidate source |
| --- | --- | --- |
| GDP (gross regional product) for cities or LGAs | Cities and LGAs have `gdp: null`; the Gold report ranks states only; no GDP circles | The ABS publishes none. Candidates are modelled, not official: state treasury regional estimates (e.g. Queensland Government Statistician's Office, [GRP by region](https://www.qgso.qld.gov.au/statistics/theme/economy/economic-activity/regional)), or the ABS [Australian Industry](https://www.abs.gov.au/statistics/industry/industry-overview/australian-industry/latest-release) value added by state only. Any use must be labelled as an estimate. |
| Regional freight flows (origin-destination) | No `trade.json`, no trade routes | BITRE [Australian aggregate freight forecasts](https://www.bitre.gov.au/publications/2022/australian-aggregate-freight-forecasts-2022-update) and the National Freight Data Hub's [freight OD data](https://www.freightaustralia.gov.au/); check licence and geography (SA4 or state) |
| Throughput of every port | Only BITRE's top ten each way (16 ports) are drawn | State port authority statistics: Queensland TMR [trade statistics for Queensland ports](https://www.tmr.qld.gov.au/business-industry/transport-sectors/ports/trade-statistics-for-queensland-ports), WA Department of Transport [port handbook](https://www.transport.wa.gov.au/imarine/ports-handbook.asp), [Port of Melbourne](https://www.portofmelbourne.com/about-us/trade-statistics/), [NSW Ports](https://www.nswports.com.au/) |
| Oil and gas fields, LNG plants | Only nine Wikidata oil fields; the North West Shelf, Browse, Gippsland and the LNG trains are missing | Geoscience Australia [Australia's Energy Commodity Resources](https://www.ga.gov.au/digital-publication/aecr2024) and the NOPTA [National Electronic Approvals Tracking System](https://neats.nopta.gov.au/) field list; GA [oil and gas infrastructure](https://services.ga.gov.au/gis/rest/services/Oil_Gas_Infrastructure/MapServer) |
| Defence establishments (official list) and personnel by base | Bases are Wikidata's (may include closed establishments without an end date); every base the same tier; no headcount | Department of Defence [estate list](https://www.defence.gov.au/about/locations-property) (no open data found); Defence annual report workforce tables by state |
| National park visits | Parks are ranked by area, not visitors | State agencies publish their own irregularly: NSW NPWS visitation, Parks Victoria, Queensland Parks; Parks Australia for Commonwealth parks (Kakadu, Uluru-Kata Tjuta, Booderee) |
| Air cargo by airport | `cargo_t` null on every airport | BITRE airport traffic workbook, sheet "International Air Freight" (international only; already cached, not yet read) |
| Census 2021 Time Series Profile, merchandise trade | Fetched but not used yet (not in `sources.json`) | Already in `data/raw/australia/` (`census/2021_TSP_*`, `trade/merch_*_2025.csv`): candidates for ten-year change lenses and a state exports panel |
| Census GCP by SA2 | Not needed now (cities use the SUA pack) | ABS DataPacks, `2021_GCP_SA2_for_AUS_short-header.zip` |
| BOM climate normals | No climate lens | Bureau of Meteorology [climate statistics](http://www.bom.gov.au/climate/data/) (gridded normals) |
