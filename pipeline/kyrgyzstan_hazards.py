"""Earthquakes of the Kyrgyzstan edition: two lenses in the Hazards group, from the USGS earthquake catalogue (ComCat).

The Tian Shan is one of the most active intracontinental mountain belts: India's push on Asia is still building it.
Its great earthquakes are shallow (under ~30 km), so they are felt hardest near their epicentre: Kemin 1911 (M ~8, on
the northern rim of Issyk-Kul), Chatkal 1946, Suusamyr 1992 (M7.3), Nura 2008 on the Alay border. Both lenses
measure epicentres, not shaking, and say so.

* `quakes`: earthquakes of magnitude 4 or more since 1973 (when the global catalogue becomes complete at M4) whose
  epicentre lies within QUAKE_KM of the hex centre.
* `quake_max`: the largest magnitude since 1900 within MAX_KM of the hex centre.

The Institute of Seismology of the National Academy of Sciences keeps the national catalogue; it is not open data, so
USGS is used.
"""

from __future__ import annotations

import csv

import numpy as np

QUAKES_URL = ("https://earthquake.usgs.gov/fdsnws/event/1/query?format=csv&starttime=1900-01-01&endtime=2026-12-01"
              "&minlatitude=38.0&maxlatitude=44.5&minlongitude=67.8&maxlongitude=81.8&minmagnitude=4&orderby=time-asc")
QUAKES_FILE = "usgs_quakes.csv"
COMPLETE_FROM = 1973
QUAKE_KM = 50
MAX_KM = 100
KG_BOX = (69.2, 39.1, 80.3, 43.3)  # lon/lat box that holds Kyrgyzstan: the great quakes listed in the description
NOTE = (" Epicentres, not shaking: the Tian Shan's earthquakes are shallow and strongest near the epicentre, but a "
        "great one is felt across the country.")


def register_inputs(source):
    source("usgs_quakes", "ANSS Comprehensive Earthquake Catalog (ComCat)", "U.S. Geological Survey",
           "https://earthquake.usgs.gov/earthquakes/search/", "Public domain", "Events 1900 to November 2026",
           ["Earthquake lenses"],
           "Earthquakes of magnitude 4 or more in and around Kyrgyzstan since 1900, with time, epicentre, depth and "
           "magnitude. The national catalogue (Institute of Seismology, National Academy of Sciences) is not open "
           "data.", {QUAKES_FILE: QUAKES_URL})


def events(source_dir):
    with (source_dir / QUAKES_FILE).open(encoding="utf8", newline="") as f:
        return [(int(r["time"][:4]), float(r["longitude"]), float(r["latitude"]), float(r["mag"]), float(r["depth"] or 0),
                 r["time"][:10]) for r in csv.DictReader(f) if r["mag"]]


def lenses(source_dir, grid, xy, owners):
    ev = events(source_dir)
    ex, ey = (np.asarray(v, dtype=float) for v in xy(np.array([e[1] for e in ev]), np.array([e[2] for e in ev])))
    year = np.array([e[0] for e in ev])
    mag = np.array([e[3] for e in ev])
    recent = year >= COMPLETE_FROM
    count, strongest = [], []
    for cell, o in enumerate(owners):
        if o < 0:
            count.append(None)
            strongest.append(None)
            continue
        x, y = grid.center(*grid.col_row(cell))
        d = np.hypot(ex - x, ey - y)
        count.append(int(((d <= QUAKE_KM) & recent).sum()))
        near = mag[d <= MAX_KM]
        strongest.append(round(float(near.max()), 1) if near.size else None)
    w, s, e, n = KG_BOX
    great = sorted((q for q in ev if q[3] >= 6.8 and s <= q[2] <= n and w <= q[1] <= e), key=lambda q: q[5])
    listing = "; ".join(f"{q[5][:4]} M{q[3]:.1f}" for q in great)
    print(f"    earthquakes: {len(ev)} events M4+ since {ev[0][0]}; M6.8+ in the box: {listing}")
    ramp = ["#14161f", "#2e2a4a", "#5b3466", "#93405f", "#cf6a4a", "#f4b860"]
    return [
        {"id": "quakes", "group": "hazards", "name": "Earthquakes", "icon": "l-disasters", "emoji": "🫨",
         "unit": f"quakes M4+ since {COMPLETE_FROM}", "format": "int", "scale": "linear", "higher_is": "bad",
         "source": "usgs_quakes", "ramp": ramp,
         "description": f"Earthquakes of magnitude 4 or more from {COMPLETE_FROM} to November 2026 whose epicentre lies "
                        f"within {QUAKE_KM} km of the hex (USGS catalogue; complete at M4 from {COMPLETE_FROM})." + NOTE,
         "values": count},
        {"id": "quake_max", "group": "hazards", "name": "Strongest earthquake", "icon": "l-disasters", "emoji": "🌋",
         "unit": "magnitude", "format": "float", "scale": "linear", "higher_is": "bad", "source": "usgs_quakes",
         "ramp": ramp,
         "description": f"The largest earthquake since 1900 with its epicentre within {MAX_KM} km of the hex (USGS "
                        "catalogue, moment magnitude where known). Earthquakes of M6.8 or more in and around "
                        f"Kyrgyzstan: {listing}." + NOTE,
         "values": strongest},
    ]
