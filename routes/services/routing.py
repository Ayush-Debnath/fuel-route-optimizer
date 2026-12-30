"""One directions request per uncached pair. Distances remain in meters."""

import json
import math
from hashlib import sha256

import requests
from django.conf import settings
from django.core.cache import cache

from routes.services.locations import resolve

URL = "https://api.heigit.org/openrouteservice/v2/directions/driving-hgv/geojson"
METERS_PER_MILE = 1609.344


class RoutingError(Exception):
    def __init__(self, message, status=502):
        self.status = status
        super().__init__(message)


def _parse(payload):
    try:
        feature = payload["features"][0]
        geometry = feature["geometry"]
        points = geometry["coordinates"]
        summary = feature["properties"]["summary"]
        distance = summary["distance"]
        duration = summary["duration"]
        if (
            geometry["type"] != "LineString"
            or not isinstance(points, list)
            or len(points) < 2
        ):
            raise ValueError
        if not all(
            type(v) in (float, int) and math.isfinite(v) and v > 0
            for v in (distance, duration)
        ):
            raise ValueError
        for point in points:
            if (
                not isinstance(point, list)
                or len(point) != 2
                or not all(type(v) in (int, float) for v in point)
            ):
                raise ValueError
            if not (-180 <= point[0] <= 180 and -90 <= point[1] <= 90):
                raise ValueError
        if all(pt == points[0] for pt in points):
            raise ValueError
    except (KeyError, IndexError, TypeError, ValueError, OverflowError) as exc:
        raise RoutingError("Malformed directions response.") from exc
    return {
        "distance_m": distance,
        "distance_miles": distance / METERS_PER_MILE,
        "duration_s": duration,
        "geometry": geometry,
        "attribution": "© openrouteservice.org by HeiGIT | Map data © OpenStreetMap contributors",
    }


def get_route(start, finish):
    origin, destination = resolve(start), resolve(finish)
    if origin == destination:
        raise ValueError("Start and finish must differ.")
    body = {
        "coordinates": [list(origin), list(destination)],
        "units": "m",
        "instructions": False,
        "elevation": False,
    }
    token = sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    key = f"route:hgv:v1:{token}"
    cached = cache.get(key)
    if cached is not None:
        return cached
    api_key = getattr(settings, "ORS_API_KEY", "").strip()
    if not api_key:
        raise RoutingError("Set ORS_API_KEY in .env.", 503)
    try:
        response = requests.post(
            URL,
            json=body,
            headers={"Authorization": api_key},
            timeout=(4, 25),
            allow_redirects=False,
        )
    except requests.Timeout:
        raise RoutingError("Directions request timed out.", 504) from None
    except requests.RequestException:
        raise RoutingError("Cannot reach directions provider.") from None
    if response.status_code in (401, 403):
        raise RoutingError("Directions provider rejected the server credentials.", 503)
    if response.status_code == 429:
        raise RoutingError("Routing quota reached. Try again later.", 503)
    if response.status_code in (400, 404, 422):
        raise RoutingError("Provider could not route these endpoints.", 422)
    if response.status_code != 200:
        raise RoutingError(f"Directions provider returned HTTP {response.status_code}.")
    try:
        result = _parse(response.json())
    except ValueError:
        raise RoutingError("Directions provider returned invalid JSON.") from None
    cache.set(key, result, timeout=3600)
    return result
