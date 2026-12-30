"""Short-lived map snapshots in Django's configured cache."""

import json
from uuid import uuid4

from django.core.cache import cache
from django.http import HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

MAP_TTL = 3600


def save_map(request, result, start, finish):
    token = uuid4()
    cache.set(f"map:{token}", (result, start, finish), timeout=MAP_TTL)
    path = reverse("routes:route-map", kwargs={"token": token})
    return request.build_absolute_uri(path)


@never_cache
@require_safe
def route_map(request, token):
    trip = cache.get(f"map:{token}")
    if trip is None:
        return HttpResponse(
            "Map unavailable or expired. Submit the route again to create a new map.",
            status=404,
            content_type="text/plain",
        )
    if isinstance(trip, tuple):
        payload, start, finish = trip
        trip = json.loads(payload)
        trip.update(start=start, finish=finish)
    response = render(
        request, "routes/map.html", {"trip": trip, "summary": trip["summary"]}
    )
    response["Referrer-Policy"] = "strict-origin"
    return response
