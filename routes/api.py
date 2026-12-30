"""Public JSON endpoint for one verified fuel itinerary."""

from decimal import ROUND_HALF_UP, Decimal

from django.core.cache import cache
from django.http import HttpResponse
from rest_framework import serializers
from rest_framework.parsers import JSONParser
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from routes.maps import MAP_TTL, save_map
from routes.services.locations import resolve
from routes.services.optimizer import MPG, TANK, UNIT, CoverageError, gallons
from routes.services.routing import RoutingError
from routes.services.trip_cache import PLAN_TTL, plan_key, revision, station_median
from routes.services.verification import verified_trip


class LocationField(serializers.Field):
    def to_internal_value(self, data):
        try:
            resolve(data)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc
        return data


class TripInput(serializers.Serializer):
    start = LocationField()
    finish = LocationField()
    initial_gallons = serializers.DecimalField(
        max_digits=5, decimal_places=3, min_value=0, max_value=50, default=Decimal(50)
    )
    initial_price = serializers.DecimalField(
        max_digits=8, decimal_places=5, min_value=Decimal("0.00001"), required=False
    )

    reserve_gallons = serializers.DecimalField(
        max_digits=5,
        decimal_places=3,
        min_value=0,
        max_value=Decimal("49.999"),
        default=Decimal(0),
    )
    stop_penalty_usd = serializers.DecimalField(
        max_digits=8, decimal_places=2, min_value=0, default=Decimal(0)
    )

    def validate(self, attrs):
        if attrs["reserve_gallons"] > attrs["initial_gallons"]:
            raise serializers.ValidationError(
                {"reserve_gallons": "Reserve exceeds starting fuel."}
            )
        unknown = set(self.initial_data) - set(self.fields)
        if unknown:
            raise serializers.ValidationError(
                {key: "Unknown field." for key in sorted(unknown)}
            )
        if resolve(attrs["start"]) == resolve(attrs["finish"]):
            raise serializers.ValidationError(
                {"finish": "Start and finish must differ."}
            )
        return attrs


def _waypoint(stop, snap):
    c = stop.candidate
    s = c.station
    return {
        "opis_id": s.pk,
        "name": s.name,
        "address": s.address,
        "city": s.city,
        "state": s.state,
        "coordinates": [s.longitude, s.latitude],
        "snap_miles": round(snap, 4),
        "mile": c.mile,
        "leg_miles": stop.leg / UNIT,
        "price_per_gallon_usd": str(s.price_per_gallon),
        "arrival_gallons": float(gallons(stop.arrival)),
        "buy_gallons": float(gallons(stop.purchase)),
        "departure_gallons": float(gallons(stop.departure)),
        "cost_usd": str(stop.amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
    }


def itinerary(trip, price, version):
    route, plan = trip.route, trip.plan
    source = "user" if price is not None else "station_median"
    if price is None:
        price = station_median(version)
        if price is None:
            source = "unavailable"
    stops = []
    pending = 0
    for i, s in enumerate(plan.stops):
        pending += s.leg
        if s.purchase:
            item = _waypoint(s, route["snap_miles"][i])
            item["leg_miles"] = pending / UNIT
            stops.append(item)
            pending = 0
    return {
        "summary": {
            "distance_miles": round(route["distance_miles"], 6),
            "base_distance_miles": round(trip.base_miles, 6),
            "driving_seconds": round(route["duration_s"], 1),
            "fuel_stops": len(stops),
            "initial_gallons": float(gallons(plan.initial)),
            "purchased_gallons": float(gallons(sum(s.purchase for s in plan.stops))),
            "consumed_gallons": float(plan.consumed_gallons),
            "remaining_gallons": float(gallons(plan.remaining)),
            "total_spent_usd": str(plan.spent),
            "estimated_fuel_cost_usd": str(plan.consumed_cost(price))
            if price
            else None,
            "initial_price_usd": str(price) if price else None,
            "initial_price_source": source,
            "mpg": MPG,
            "range_miles": TANK // UNIT,
            "reserve_gallons": float(gallons(plan.reserve)),
            "recovered": trip.recovered,
        },
        "fuel_stops": stops,
        "final_leg_miles": (plan.final_leg + pending) / UNIT,
        "geometry": route["geometry"],
        "attribution": route["attribution"],
    }


class OptimizeRoute(APIView):
    parser_classes = [JSONParser]
    renderer_classes = [JSONRenderer]

    def post(self, request):
        data = TripInput(data=request.data)
        data.is_valid(raise_exception=True)
        params = data.validated_data
        version = revision()
        key = "json:" + plan_key(params, version)
        result = cache.get(key)
        hit = result is not None
        if not hit:
            try:
                trip = verified_trip(
                    params["start"],
                    params["finish"],
                    params["initial_gallons"],
                    reserve_gallons=params["reserve_gallons"],
                    stop_penalty_usd=params["stop_penalty_usd"],
                )
            except CoverageError as exc:
                return Response(
                    {"code": "insufficient_coverage", "detail": str(exc)}, status=422
                )
            except RoutingError as exc:
                return Response(
                    {"code": "routing_error", "detail": str(exc)}, status=exc.status
                )
            result = itinerary(trip, params.get("initial_price"), version)
            result["summary"]["stop_penalty_usd"] = format(
                params["stop_penalty_usd"], ".2f"
            )
            result = JSONRenderer().render(result)
            cache.set(key, result, timeout=PLAN_TTL)
        url = save_map(request, result, params["start"], params["finish"])
        # Both fragments are serialized JSON objects. Only the link varies per request.
        links = JSONRenderer().render({"map_url": url, "map_ttl_seconds": MAP_TTL})
        body = result[:-1] + b"," + links[1:]
        return HttpResponse(
            body,
            content_type="application/json; charset=utf-8",
            headers={
                "X-Plan-Cache": "HIT" if hit else "MISS",
                "Cache-Control": "private, no-store",
            },
        )
