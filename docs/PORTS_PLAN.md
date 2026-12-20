# Australia (`au`) and Sri Lanka (`lk`) editions: plan and briefs

Goal: two new EarthCiv editions in the spirit of Karpathy's usaciv
(https://x.com/karpathy/status/2125779541952246039): the real country drawn as a 4X strategy map on a hex grid, every
number from public data, converted into strategy-game language (Gold = GDP, districts = real industry
specialisations, citizens = real workforce, wonders by published rules, lenses, City View, advisors, Explorer).
They run on this repository's engine exactly like `us`, `ca` and `my`. Follow `docs/EDITIONS.md` (the one rule: no
`if (id === "au")` in the engine) and `docs/DATA_CONTRACTS.md`. **Malaysia (`pipeline/malaysia*.py`,
`docs/MALAYSIA.md`, `web/data/my/`) is the worked example to copy**, Canada the fuller one.

## Why the work is split in two

Cloud agents can reach only GitHub, PyPI, npm and AWS S3. Every statistics agency is blocked there. So:

- **Phase A (local Mac, per country): fetch.** Write `pipeline/<country>_inputs.py`, which declares every input with
  Malaysia's `source(...)` pattern (id, title, publisher, homepage, licence, vintage, used_for, description,
  {file: url}) and has `download_inputs(force)` calling `core.fetch.download("<source_id>", url, file)`. Run it so
  every raw file lands in `data/raw/australia/` or `data/raw/srilanka/` with its manifest. Write
  `docs/<COUNTRY>_INPUTS.md`: for each file, what it holds, its columns/fields/codes, the geography codes it uses and
  how they join to the boundaries, a few sample rows, the vintage and licence, and known gaps. This doc is the
  only thing the Phase B agent knows about the data, so make it exact.
- **Staging:** the raw folder is pushed to the orphan branch `raw-australia` / `raw-srilanka` as
  `raw.tar.gz.part-*` chunks (each < 90 MB) plus `SHA256SUMS`.
- **Phase B (cloud, per country): build.** Restore the raw folder, then write `pipeline/<country>.py` (+ helper
  modules as Malaysia does) that builds `web/data/<id>/` from the cached files only (run with network access absent;
  `core.fetch.OFFLINE = True` must still work), plus `edition.json`, `text.json`, the `editions.json` entry,
  `docs/<COUNTRY>.md` (sources table + map methods, like `docs/MALAYSIA.md`) and `tests/test_<country>_edition.py`.
  If a needed input is missing, do the best possible build without it (null = "no data", never zero) and list the
  missing input with its URL in `docs/<COUNTRY>_NEEDS.md` so it can be fetched locally in a second round.
- **Phase C (local):** merge, run the browser harness, look at every view, fix, publish.

## Restoring raw data (Phase B)

The `raw-<country>` branches are kept in the repository the editions were built in, not in earthciv/earthciv: ask the
editions' maker for the archive.

```sh
git fetch <maker's repository> raw-<country>:refs/remotes/origin/raw-<country>
mkdir -p /tmp/raw && git --work-tree=/tmp/raw checkout origin/raw-<country> -- . && git reset -q
cat /tmp/raw/raw.tar.gz.part-* | tar -xz -C data/raw   # creates data/raw/<country>/
(cd /tmp/raw && sha256sum -c SHA256SUMS)
```

## Australia (`au`, emblem 🇦🇺, currency AUD)

- Map: lower-48-sized, so 25 km hexes like the U.S. Projection: Albers equal-area for Australia
  (EPSG:3577, GDA94 / Australian Albers). All 8 states and territories including Tasmania; external territories off
  the map (`off_map`). Neighbouring land: PNG, Indonesia, Timor-Leste, New Zealand from Natural Earth.
- Regions: states and territories (terms: State or territory). Divisions: Local Government Areas (LGA 2021/2024,
  ~550) or SA2 if LGA data is thin; pick one and say why. Cities: Significant Urban Areas (SUA) / Greater Capital
  City Statistical Areas; around 80-100 cities with 10,000+ people.
- Key data (choose the actual files): ABS ASGS boundaries; ABS Census 2021 (GCP/TSP DataPacks by LGA/SUA: population,
  income, education, occupation, industry of employment, ancestry, religion, language, dwellings, internet, age); ABS
  Regional Population (ERP 2024/2025 by LGA, growth); ABS Australian National Accounts: State Accounts (GSP by state
  and industry); ABS Labour Force / Small Area Labour Markets (SALM, Jobs and Skills Australia) for unemployment;
  ABS Jobs in Australia / Census place-of-work; relief (ETOPO via ERDDAP like Malaysia, or Copernicus DEM on S3) and
  land cover (Esri Sentinel-2 ImageServer like Malaysia, or Geoscience Australia DEA land cover); Geoscience Australia
  operating mines and mineral deposits (OZMIN / Australian Operating Mines map), GA power stations or the
  Open Electricity / AEMO generator list (with fuel type and capacity); BITRE airport traffic (passengers per airport),
  BITRE/Ports Australia port throughput; Defence bases (Wikidata ok); CAPAD protected areas / national parks with
  visitor numbers where published; universities by research income (HERDC, Department of Education); UNESCO World
  Heritage list; disasters (Australian Disaster Resilience Knowledge Hub, or ICA catastrophe list, or DisasterAssist
  declarations by LGA); BOM climate normals if usable; Natural Earth roads, rails, rivers, lakes; OurAirports.
- Wonders: Sydney Opera House, Great Barrier Reef, Uluru and other World Heritage sites; national parks by visitors;
  universities by research income. Use published rules, as usaciv does.
- Indigenous data: report Aboriginal and Torres Strait Islander population shares as context only, under the same
  rules Malaysia applies to ethnicity (neutral colour scale, no "largest group", feeds no score).

## Sri Lanka (`lk`, emblem 🇱🇰, currency LKR)

- Map: Sri Lanka is ~65,600 km², about 20% of Malaysia, so use about 3 km hexes (aim for 2,000-3,500 land hexes).
  Projection: Lambert azimuthal equal-area centred near 80.7°E 7.9°N. Neighbouring land: southern India.
- Regions: 9 provinces. Divisions: Divisional Secretariat (DS) divisions (~331) where data exists, else the 25
  districts; pick one and say why. Cities: urban councils and municipal councils (Colombo, Dehiwala-Mount Lavinia,
  Moratuwa, Kandy, Galle, Jaffna, Negombo, Kurunegala, Batticaloa, Trincomalee, Anuradhapura, Ratnapura, Badulla,
  Matara...) with Colombo's conurbation treated like a metro.
- Key data: boundaries (OCHA HDX COD-AB for Sri Lanka: provinces, districts, DS divisions; or geoBoundaries); Department
  of Census and Statistics (DCS) Census of Population and Housing 2012, and the 2024 census results as published;
  mid-year population estimates by district; Central Bank of Sri Lanka provincial GDP (Provincial Gross Domestic
  Product by sector); DCS Labour Force Survey (unemployment by district/province, employment by industry); DCS
  Household Income and Expenditure Survey (HIES 2019 or later: income, poverty headcount by district); relief and land
  cover as for Malaysia; WRI Global Power Plant Database / CEB power stations; Wikidata for ports, mines (graphite,
  gems in Ratnapura, ilmenite at Pulmoddai, phosphate at Eppawala), airports; SLTDA tourist arrivals and visitors to
  sites (Sigiriya etc.) where published; Department of Wildlife Conservation national parks; universities (UGC);
  UNESCO World Heritage (8 sites); disasters (DesInventar Sri Lanka from the Disaster Management Centre, or EM-DAT);
  tea, rubber and coconut areas (Department of Census and Statistics agricultural statistics / plantation data);
  Natural Earth / OSM roads and rails (Geofabrik extract is fine locally).
- Ethnicity and religion: same five rules as Malaysia (context only, neutral colours, fixed 0-100% domain, no
  "largest group" lens, nothing else reads them). Sri Lanka's history makes this matter more, not less.
- Spellings: Sri Lankan English, local names as the DCS spells them.

## Rules for every agent

- MIT project; keep `LICENSE`. Credit Karpathy's usaciv and EarthCiv in the README section you add.
- Label every figure with its year. A figure that is not published is null, never zero or invented. Never fabricate
  data; never type numbers from memory into the data. Small hand-made tables (e.g. a wonder list) must cite a source
  per row.
- Do not touch the `us`, `ca` or `my` editions' data. Engine changes only when an edition genuinely needs a feature,
  done data-driven per `docs/EDITIONS.md`, with tests.
- `uv run python -m unittest discover -s tests` must pass before you finish.
- Commit as you go with clear messages. Phase B: work on branch `edition-<id>`, push it, open a draft PR against
  `main` of `thekindofme/auslk-civ`. Never push to `main`, never merge.
- No em dashes in new prose.
