"""Cache successful plans independently of temporary map links."""

import json
from hashlib import sha256
from statistics import median

from django.core.cache import cache
from django.db import connection

from routes.models import FuelStation
from routes.services.locations import resolve

PLAN_TTL = 300


def revision():
    with connection.cursor() as cursor:
        cursor.execute("SELECT version FROM routes_station_revision WHERE id=1")
        return cursor.fetchone()[0]


def plan_key(params, version):
    price = params.get("initial_price")
    values = [
        str(params["reserve_gallons"].normalize()),
        str(params["stop_penalty_usd"].normalize()),
        resolve(params["start"]),
        resolve(params["finish"]),
        str(params["initial_gallons"].normalize()),
        str(price.normalize()) if price else None,
    ]
    digest = sha256(json.dumps(values).encode()).hexdigest()
    return f"itinerary:v2:{version}:{digest}"


def station_median(version):
    key = f"station-median:v1:{version}"
    price = cache.get(key)
    if price is None:
        prices = list(FuelStation.objects.values_list("price_per_gallon", flat=True))
        if prices:
            price = median(prices)
            cache.set(key, price, timeout=3600)
    return price
