"""The Hebrew names of places in web/data/il/locale/he.json (docs/EDITIONS.md, "Languages").

CBS's localities file gives each locality and regional council its name in both languages, so these are not translated
by hand. The rest of the pack (`strings`, `patterns`) is written by hand and kept as it is.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from .core.store import atomic_write_text
from .israel_economy import authority_names

PACK = Path(__file__).resolve().parents[1] / "web" / "data" / "il" / "locale" / "he.json"


def tidy(name):
    """CBS's spelling with the marks of printed Hebrew: a maqaf for a hyphen, geresh and gershayim for the quotes."""
    name = re.sub(r"\s*-\s*", "־", name.replace("''", "״").replace('"', "״").replace("'", "׳"))
    return " ".join(name.split())


def write_names(counties, towns):
    """Fill `names` with the local authorities of `counties` (world.json) and the localities other data mentions."""
    hebrew, councils = authority_names()
    names = {}
    for c in counties:
        name = hebrew.get(c["geoid"])
        if not name:
            raise ValueError(f"the localities file has no Hebrew name for {c['name']} ({c['geoid']})")
        # A regional council may share its name with a town (Eshkol, Gezer): the words are the same in Hebrew.
        names[c["name"]] = tidy(name)
    for town in towns:
        names.setdefault(town["name"], tidy(town["hebrew"]))
    pack = json.loads(PACK.read_text(encoding="utf8"))
    pack["names"] = dict(sorted(names.items()))
    atomic_write_text(PACK, json.dumps(pack, ensure_ascii=False, indent=1) + "\n")
