"""Reprice the fixed itinerary against routed distances, retaining all waypoints."""

from dataclasses import dataclass, replace
from decimal import Decimal

from routes.services.optimizer import (
    TANK,
    UNIT,
    CoverageError,
    Plan,
    Stop,
    _units,
    optimize,
)
from routes.services.routing import get_route
from routes.services.spatial import find_candidates


@dataclass(frozen=True, slots=True)
class VerifiedTrip:
    route: dict
    plan: Plan
    base_miles: float
    projected_spent: Decimal


def recalculate(projected, miles):
    """Buy to the next cheaper stop or destination, capped by tank capacity."""
    sites = [s.candidate for s in projected.stops]
    if len(miles) != len(sites) + 1:
        raise ValueError("Expected one leg per waypoint plus the final leg.")
    legs = [_units(d) for d in miles]
    fuel = projected.initial
    stops = []
    position = 0
    for i, leg in enumerate(legs):
        if leg > fuel:
            raise CoverageError(
                f"Routed leg {i + 1} requires {leg / UNIT:.4f} miles but only {fuel / UNIT:.4f} miles are available."
            )
        fuel -= leg
        position += leg
        if i == len(sites):
            break
        target = 0
        for j in range(i + 1, len(legs)):
            target += legs[j]
            if (
                target >= TANK
                or j == len(sites)
                or sites[j].station.price_per_gallon < sites[i].station.price_per_gallon
            ):
                break
        buy = max(0, min(TANK, target) - fuel)
        waypoint = replace(sites[i], mile=position / UNIT, offset_miles=0)
        stops.append(Stop(waypoint, leg, fuel, buy))
        fuel += buy
    return Plan(tuple(stops), legs[-1], fuel, projected.initial)


def verified_trip(start, finish, initial_gallons=50, radius_miles=2):
    base = get_route(start, finish)
    distance = base["distance_miles"]
    sites = (
        [] if distance <= initial_gallons * 10 else find_candidates(base, radius_miles)
    )
    estimate = optimize(sites, distance, initial_gallons)
    if not estimate.stops:
        return VerifiedTrip(base, estimate, distance, estimate.spent)
    via = [
        (s.candidate.station.longitude, s.candidate.station.latitude)
        for s in estimate.stops
    ]
    route = get_route(start, finish, via=via)
    plan = recalculate(estimate, route["legs_miles"])
    return VerifiedTrip(route, plan, distance, estimate.spent)
