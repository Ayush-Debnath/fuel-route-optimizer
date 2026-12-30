"""Find nearby fuel opportunities along an already validated ORS route."""

from dataclasses import dataclass
from itertools import pairwise
from math import asin, cos, isfinite, radians, sin, sqrt

from shapely import STRtree, linestrings, points

from routes.models import FuelStation

EARTH_MILES = 3958.7613


@dataclass(frozen=True, slots=True)
class Candidate:
    station: FuelStation
    mile: float
    offset_miles: float

    @property
    def estimated_detour_miles(self):
        """Straight-line out and back, ignoring road access and ramps."""
        return 2 * self.offset_miles


def _distance(a, b):
    lon, lat = a
    x, y = b
    h = (
        sin(radians(y - lat) / 2) ** 2
        + cos(radians(lat)) * cos(radians(y)) * sin(radians(x - lon) / 2) ** 2
    )
    return 2 * EARTH_MILES * asin(sqrt(min(h, 1)))


def _project(a, b, point):
    """Project in a local tangent plane, then measure the spherical offset."""
    x, y = point
    scale = cos(radians(y))
    dx, dy = (b[0] - a[0]) * scale, b[1] - a[1]
    dot = (x - a[0]) * scale * dx + (y - a[1]) * dy
    fraction = max(0.0, min(1.0, dot / (dx * dx + dy * dy)))
    nearest = (a[0] + fraction * (b[0] - a[0]), a[1] + fraction * dy)
    return fraction, _distance(point, nearest)


def find_candidates(route, radius_miles=2.0):
    """Return one nearest point per continuous visit to each station corridor."""
    total = route["distance_miles"]
    if not isfinite(radius_miles) or not 0 < radius_miles <= 25:
        raise ValueError("Corridor radius must be positive and at most 25 miles.")
    coords = route["geometry"]["coordinates"]
    segments = [(a, b) for a, b in pairwise(coords) if a != b]
    if not segments or not isfinite(total) or total <= 0:
        raise ValueError("Expected a positive route length.")
    cumulative = [0.0]
    for a, b in segments:
        cumulative.append(cumulative[-1] + _distance(a, b))
    if cumulative[-1] <= 0:
        raise ValueError("Route has no measurable length.")

    # Conservative angular envelope for US latitudes. Only the second
    # stage uses miles to decide membership in the corridor.
    xs, ys = zip(*coords, strict=True)
    latitude = max(abs(min(ys)), abs(max(ys)))
    padding = radius_miles / (68 * max(0.001, cos(radians(min(90, latitude + 1)))))
    stations = FuelStation.objects.filter(
        longitude__range=(min(xs) - padding, max(xs) + padding),
        latitude__range=(min(ys) - padding, max(ys) + padding),
    ).order_by("price_per_gallon", "opis_id")
    # At identical coordinates keep the lowest listed price, then lowest ID.
    sites = {}
    for station in stations:
        sites.setdefault((station.longitude, station.latitude), station)
    if not sites:
        return []

    tree = STRtree(linestrings(segments))
    indices = tree.query(points(list(sites)), predicate="dwithin", distance=padding)
    hits = [[] for _ in sites]
    for site, segment in zip(*indices, strict=True):
        hits[site].append(int(segment))

    results = []
    for (point, station), nearby in zip(sites.items(), hits, strict=True):
        last = -2
        for i in sorted(nearby):
            a, b = segments[i]
            fraction, offset = _project(a, b, point)
            if offset > radius_miles:
                continue
            along = cumulative[i] + fraction * (cumulative[i + 1] - cumulative[i])
            candidate = Candidate(station, total * (along / cumulative[-1]), offset)
            # Adjacent segments can represent distinct passes on a U-turn.
            if i != last + 1 or _distance(a, point) > radius_miles:
                results.append(candidate)
            elif offset < results[-1].offset_miles:
                results[-1] = candidate
            last = i
    return sorted(
        results, key=lambda c: (c.mile, c.station.price_per_gallon, c.station.pk)
    )


def largest_gap(candidates, total_miles):
    """Largest projected gap including both endpoints, excluding detours."""
    marks = [0.0, *(c.mile for c in candidates), total_miles]
    return max((b - a, a, b) for a, b in pairwise(marks))
