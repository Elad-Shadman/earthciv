# Sri Lanka edition: inputs still missing

The Phase B build (`pipeline/srilanka.py`) ran without these. Each gap is null in the data (never zero) and is said
so in the text pack and [SRILANKA.md](SRILANKA.md). Fetch them locally in a second Phase A round (the cloud sandbox
reaches only GitHub, PyPI and npm), add them to `pipeline/srilanka_inputs.py`, then extend the build.

| What | Why it matters | Candidate source |
| --- | --- | --- |
| Airport traffic for every airport (passengers, cargo) | Only Bandaranaike (2025) and Mattala (2019) have passenger figures (Wikidata); Ratmalana, Jaffna, Batticaloa, Koggala and China Bay show none, and no airport has cargo | AASL Annual Report 2024, https://www.airport.lk/aasl/company_overview/Annual_Report_2024.pdf (fetch with a browser or curl: Python rejects the host's certificate chain); Civil Aviation Authority statistics, https://www.caa.lk/en/statistics |
| Points for power stations of 10 MW or more | 754 MW of the CEB data book is not drawn: Dakunu Janani (24 MW), Mathugama Yatadola (16), Musalpetti (10), Chunnakam I and II (10 each), Mannar 1 (10), Kalawa Aragama (10), Tokyo biomass (10), Colombo waste (10), Iris (Bruthakanda), Anorchi Lanka, Nedunkulam, Vavunathivu, Kebithigollawa and Polonnaruwa solar (10 each) | OpenStreetMap power=plant (Geofabrik Sri Lanka extract, https://download.geofabrik.de/asia/sri-lanka.html); Sustainable Energy Authority project list, https://www.energy.gov.lk |
| Poverty by DS division | Poverty is by district only | DCS Poverty Indicators by DS division, https://www.statistics.gov.lk/Poverty/StaticalInformation/PovertyStatisticsDSDivision |
| Education by district (2024 census) | The City View has no education row | Census 2024 report Table 7.7 (in `census2024/CPH2024_Final_Eng.pdf`, not extracted); Statistical Abstract Table 14.2b (2012, downloaded, not extracted) |
| Household income after 2019 | Income is HIES 2019, before the 2022 crisis | HIES 2024/25 final results when DCS publishes them, https://www.statistics.gov.lk/IncomeAndExpenditure/StaticalInformation |
| Port cargo of Colombo on its own | Colombo is SLPA's all-ports total less the three other ports | SLPA Annual Report port tables for SAGT and CICT tonnage, https://www.slpa.lk/annual-reports |
| Arts, entertainment and recreation workers | The Culture yield counts accommodation and food service instead | LFS microdata or a two-digit ISIC table, https://www.statistics.gov.lk/LabourForce/StaticalInformation |
| Military bases with personnel or land area | `military.json` is not built | Ministry of Defence publications, https://www.defence.lk (no open list found yet) |
| Freight flows between provinces | `trade.json` is not built | None found |
| Disaster records after 2020 | DesInventar is thin after 2010 and ends in 2020 | Disaster Management Centre situation reports, https://www.dmc.gov.lk; EM-DAT (registration), https://www.emdat.be |
| Central Cultural Fund sites' own points | Fine as is (OpenStreetMap), but Kandy's Temple of the Tooth and Dambulla's cave temple have no visitor counts | SLTDA reports after 2023; Central Cultural Fund annual report, https://www.ccf.gov.lk |
