"""Elections of the Romania edition: the 9 June 2024 local and European Parliament elections, by UAT. Called from
pipeline/romania.py; docs/ROMANIA.md gives the rules.

The figures are the Permanent Electoral Authority's (AEP) final reports, as published on prezenta.roaep.ro. That site
refuses automated clients, so they are read from Code for Romania's public copy of its files
(github.com/code4romania/romanian-elections-data, pinned to one commit). Every row carries the UAT's SIRUTA code, the
join key; Bucharest's six sectors are summed into Bucharest.

* Mayors: the winner of each UAT's mayoral race (the general mayor for Bucharest) and the party on the ballot. A tie
  (decided later by a repeat vote that is not in the files) is left null and named.
* Turnout: voters ÷ voters on the precinct's lists (AEP's own definition). In the European election anyone could vote
  anywhere on a supplementary list, so university towns and resorts can pass 100 %.
* European Parliament: each list's share of the valid votes cast in the UAT. PSD and PNL ran on one list, so they have
  one share. The national totals (abroad included) are checked against the official result before anything is written.
"""

from __future__ import annotations

import csv
import re
from collections import Counter, defaultdict

COMMIT = "c0b58853e6fd661763c325d9c3037f2177c20a75"
REPO = f"https://raw.githubusercontent.com/code4romania/romanian-elections-data/{COMMIT}/csv/pv"
COUNTIES = ("ab ag ar b bc bh bn br bt bv bz cj cl cs ct cv db dj gj gl gr hd hr if il is mh mm ms nt ot ph sb sj sm "
            "sv tl tm tr vl vn vs").split()
DIR = "elections"
FILES = {
    **{f"{DIR}/p_{c}.csv": f"{REPO}/LCL-20240609/pv_final_cnty_p_{c}.csv" for c in COUNTIES},
    f"{DIR}/pg_b.csv": f"{REPO}/LCL-20240609/pv_final_cnty_pcj_b.csv",
    **{f"{DIR}/eup_{c}.csv": f"{REPO}/EUP-20240609/pv_final_cnty_eup_{c}.csv" for c in COUNTIES + ["sr"]},
}
BUCHAREST, SECTORS = "179132", {"179141", "179150", "179169", "179178", "179187", "179196"}
DATE = "9 June 2024"

# The official result (BEC), abroad included: the build stops unless the files add up to it exactly.
EUP_OFFICIAL = {"electorate": 18_025_329, "invalid": 488_551, "ALIANȚA ELECTORALĂ PSD PNL": 4_341_686,
                "ALIANȚA AUR": 1_334_905, "ALIANȚA DREAPTA UNITĂ USR - PMP - FORȚA DREPTEI": 778_901,
                "UNIUNEA DEMOCRATĂ MAGHIARĂ DIN ROMÂNIA": 579_180, "PARTIDUL S.O.S. ROMÂNIA": 450_040,
                "ȘTEFĂNUȚĂ NICOLAE-BOGDĂNEL": 275_796}  # 3.08% of 8,942,626 valid votes, as the EP's results page has it
# (lens id, list on the ballot, name, colour ramp)
EUP_LISTS = [
    ("eu_psd_pnl", "ALIANȚA ELECTORALĂ PSD PNL", "PSD–PNL", ["#f7efe6", "#f0c9a0", "#e39a5c", "#c8622e", "#8e3416"]),
    ("eu_aur", "ALIANȚA AUR", "AUR", ["#f6f1e0", "#ead79a", "#d4b04f", "#a8821f", "#6b510c"]),
    ("eu_adu", "ALIANȚA DREAPTA UNITĂ USR - PMP - FORȚA DREPTEI", "United Right (USR–PMP–FD)",
     ["#eef4f8", "#bcd8ea", "#7fb4d8", "#3f86bd", "#1a4f80"]),
    ("eu_udmr", "UNIUNEA DEMOCRATĂ MAGHIARĂ DIN ROMÂNIA", "UDMR", ["#eef6ee", "#bfe0bf", "#7fbf86", "#3c8f4f", "#15552a"]),
    ("eu_sos", "PARTIDUL S.O.S. ROMÂNIA", "S.O.S. România", ["#f6eef3", "#e2bfd4", "#c787ae", "#9a4a80", "#5e1f4d"]),
    ("eu_stefanuta", "ȘTEFĂNUȚĂ NICOLAE-BOGDĂNEL", "Nicolae Ștefănuță (independent)",
     ["#f3f0f8", "#d6cdea", "#ab9bd2", "#7660ad", "#432f78"]),
]
# Mayors' parties: (category id, name, colour, ballot names). Anything else is "other".
MAYOR_PARTIES = [
    ("psd", "PSD", "#d23b2f", {"PARTIDUL SOCIAL DEMOCRAT"}),
    ("pnl", "PNL", "#e8c33a", {"PARTIDUL NAȚIONAL LIBERAL"}),
    ("psd_pnl", "PSD–PNL alliance", "#e07b2f", {"ALIANȚA ELECTORALĂ PSD PNL"}),
    ("udmr", "UDMR", "#2f8a4c", {"UNIUNEA DEMOCRATĂ MAGHIARĂ DIN ROMÂNIA"}),
    ("aur", "AUR", "#8a6a1c", {"ALIANȚA PENTRU UNIREA ROMÂNILOR"}),
    ("usr", "USR and its alliances", "#2f8fd0", None),  # any ballot name holding "USR" without PNL
    ("independent", "Independent", "#9a9a9a", set()),
    ("other", "Other parties", "#8a5fb0", None),
]
# A ballot column: "SURNAME GIVEN-NAMES-PARTY-voturi", or "SURNAME GIVEN-NAMES-voturi" for an independent. Party names
# start with one of these words; given names never do.
PARTY_START = re.compile(r"-((?:PARTIDUL|PARTIDA|ALIAN[ȚŢ]A|UNIUNEA|ASOCIA[ȚŢ]IA|FORUMUL|COMUNITATEA|LIGA|"
                         r"ORGANIZA[ȚŢ]IA|FEDERA[ȚŢ]IA|BLOCUL|MI[ȘŞ]CAREA|CONVEN[ȚŢ]IA|FOR[ȚŢ]A|PRO ROM)\b.*)$")


def register_inputs(source):
    source("aep_2024", "AEP final reports: local and European Parliament elections of 9 June 2024",
           "Autoritatea Electorală Permanentă (AEP), via Code for Romania", "https://prezenta.roaep.ro/",
           "AEP public data; Code for Romania's copy under MPL-2.0", DATE,
           ["Mayors' parties", "Turnout", "European Parliament vote by list"],
           "The final reports (procese-verbale) of the 2024 local elections, one row per UAT (mayors; Bucharest's "
           "general mayor by precinct), and of the European Parliament election, one row per precinct with the "
           "UAT's SIRUTA code. Read from Code for Romania's public copy of prezenta.roaep.ro, which refuses automated "
           f"clients (commit {COMMIT[:7]}); the national totals match the official result vote for vote.", FILES)


def _rows(path):
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def _int(v):
    return int(v) if v not in (None, "") else 0


def _ballot(column):
    head = column.removesuffix("-voturi")
    m = PARTY_START.search(head)
    return (head[:m.start()], m.group(1)) if m else (head, None)


def party_category(party):
    if party is None:
        return "independent"
    for cid, _, _, names in MAYOR_PARTIES:
        if names and party in names:
            return cid
    if "USR" in party and "PNL" not in party:
        return "usr"
    return "other"


def mayors(source_dir):
    """{siruta: (name, party or None, category, votes, valid, voters, registered)}; ties: {siruta: name of UAT}."""
    out, ties = {}, {}
    for c in COUNTIES:
        for r in _rows(source_dir / DIR / f"p_{c}.csv"):
            if r["uat_siruta"] in SECTORS:
                continue  # sector mayors: Bucharest is one UAT, led by the general mayor
            votes = {k: _int(v) for k, v in r.items() if k.endswith("-voturi") and v not in (None, "")}
            out[r["uat_siruta"]] = _winner(votes, r, ties)
    general = defaultdict(int)
    voters = registered = valid = 0
    for r in _rows(source_dir / DIR / "pg_b.csv"):
        if r["report_type_code"] != "PG_SV":
            continue
        for k, v in r.items():
            if k.endswith("-voturi") and v not in (None, ""):
                general[k] += _int(v)
        voters, registered, valid = voters + _int(r["b"]), registered + _int(r["a"]), valid + _int(r["c"])
    out[BUCHAREST] = _winner(general, {"b": voters, "a": registered, "c": valid, "uat_name": "BUCUREȘTI"}, ties)
    return out, ties


def _winner(votes, r, ties):
    ranked = sorted(votes.items(), key=lambda kv: -kv[1])
    if not ranked:
        raise ValueError(f"no mayoral votes for {r.get('uat_name')}")
    if len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
        ties[r.get("uat_siruta", BUCHAREST)] = r.get("uat_name")
        return None
    name, party = _ballot(ranked[0][0])
    # Local reports: a voters on the lists, b voters, c valid votes, d invalid.
    return (name.strip(), party, party_category(party), ranked[0][1], _int(r["c"]), _int(r["b"]), _int(r["a"]))


def european(source_dir):
    """{siruta: {"registered", "voters", "valid", list: votes}} for the UATs, after checking the national totals."""
    by_uat = defaultdict(Counter)
    national = Counter()
    for c in COUNTIES + ["sr"]:
        for r in _rows(source_dir / DIR / f"eup_{c}.csv"):
            # European reports: a voters on the lists, b voters, e valid votes, f invalid.
            row = Counter({"registered": _int(r["a"]), "voters": _int(r["b"]), "valid": _int(r["e"]),
                           "invalid": _int(r["f"])})
            for k, v in r.items():
                if k.endswith("-voturi") and v not in (None, ""):
                    row[k.removesuffix("-voturi")] += _int(v)
            national.update(row)
            if c != "sr":
                siruta = BUCHAREST if r["uat_siruta"] in SECTORS else r["uat_siruta"]
                by_uat[siruta].update(row)
    got = {"electorate": national["registered"], "invalid": national["invalid"],
           **{k: national[k] for k in EUP_OFFICIAL if k not in ("electorate", "invalid")}}
    if got != EUP_OFFICIAL:
        raise ValueError(f"European Parliament totals differ from the official result: {got} vs {EUP_OFFICIAL}")
    return dict(by_uat)


def build(source_dir, props):
    """Per-UAT values (props order) for the lenses and the UAT table, and the notes for the log."""
    won, ties = mayors(source_dir)
    eup = european(source_dir)
    sirutas = [p["siruta"] for p in props]
    missing = [s for s in sirutas if s not in won and s not in ties] + [s for s in sirutas if s not in eup]
    if missing:
        raise ValueError(f"UATs missing from the election files: {missing[:20]}")
    extra = (set(won) | set(ties) | set(eup)) - set(sirutas)
    if extra:
        raise ValueError(f"election rows for unknown SIRUTA codes: {sorted(extra)[:20]}")
    cats = [c[0] for c in MAYOR_PARTIES]
    out = {"mayor": [], "mayor_party": [], "mayor_category": [], "turnout_local": [], "turnout_eu": [],
           **{lid: [] for lid, *_ in EUP_LISTS}}
    for s in sirutas:
        w = won.get(s)
        out["mayor"].append(w[0].title() if w else None)
        out["mayor_party"].append((w[1] or "Independent") if w else None)
        out["mayor_category"].append(cats.index(w[2]) if w else None)
        out["turnout_local"].append(round(w[5] / w[6], 4) if w and w[6] else None)
        e = eup[s]
        out["turnout_eu"].append(round(e["voters"] / e["registered"], 4) if e["registered"] else None)
        for lid, ballot, *_ in EUP_LISTS:
            out[lid].append(round(e[ballot] / e["valid"], 4) if e["valid"] else None)
    counts = Counter(out["mayor_category"])
    notes = [f"mayors: {', '.join(f'{MAYOR_PARTIES[k][1]} {n}' for k, n in sorted(counts.items(), key=lambda kv: -kv[1]) if k is not None)}"
             f"; ties left blank: {sorted(ties.values())}"]
    return out, ties, notes
