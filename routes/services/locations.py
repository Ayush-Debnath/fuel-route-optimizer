"""Resolve city/state names and longitude/latitude pairs locally."""

import gzip
import json
import math
import unicodedata
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

import shapely

ROOT = Path(__file__).resolve().parents[1] / "reference"


def normalize(text):
    return "".join(
        c for c in unicodedata.normalize("NFKD", text.casefold()) if c.isalnum()
    )


@lru_cache(maxsize=1)
def directory():
    with gzip.open(ROOT / "states.wkt.json.gz", "rt", encoding="utf8") as f:
        states = json.load(f)
    codes = {
        normalize(label): code
        for code, (name, _) in states.items()
        for label in (code, name)
    }
    with gzip.open(ROOT / "places.json.gz", "rt", encoding="utf8") as f:
        places = json.load(f)
    entries = defaultdict(set)
    for name, state, x, y in places:
        entries[normalize(name), state].add((x, y))
    for alias, state, canonical in [
        ("Lexington", "KY", "Lexington-Fayette"),
        ("Louisville", "KY", "Louisville/Jefferson County"),
        ("Nashville", "TN", "Nashville-Davidson"),
        ("NYC", "NY", "New York"),
    ]:
        entries[normalize(alias), state].update(entries[normalize(canonical), state])
    return codes, dict(entries), states


@lru_cache(maxsize=1)
def boundaries():
    polygons = shapely.from_wkt([item[1] for item in directory()[2].values()])
    shapely.prepare(polygons)
    return polygons


def resolve(location):
    """Accept City, ST or a GeoJSON pair [longitude, latitude]."""
    if isinstance(location, str):
        if len(location) > 160 or "," not in location:
            raise ValueError("Use City, ST or [longitude, latitude].")
        city, state = location.rsplit(",", 1)
        codes, places, _ = directory()
        matches = places.get((normalize(city), codes.get(normalize(state))), set())
        if len(matches) != 1:
            raise ValueError("Unknown or ambiguous US city. Provide exact coordinates.")
        return next(iter(matches))
    if not isinstance(location, (tuple, list)) or len(location) != 2:
        raise ValueError("Expected a longitude and latitude pair.")
    x, y = location
    if (
        not all(
            type(v) in (float, int) and -180 <= v <= 180 and math.isfinite(v)
            for v in (x, y)
        )
        or not -90 <= y <= 90
    ):
        raise ValueError("Invalid longitude or latitude.")
    if not shapely.intersects_xy(boundaries(), x, y).any():
        raise ValueError("Coordinates must lie in a US state or DC.")
    return float(x), float(y)
