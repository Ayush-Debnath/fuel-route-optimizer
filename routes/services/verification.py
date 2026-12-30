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
    recovered: bool = False


class LegError(CoverageError):
    def __init__(self, index, leg, available):
        self.index = index
        super().__init__(
            f"Routed leg {index + 1} requires {leg / UNIT:.4f} miles with {available / UNIT:.4f} usable."
        )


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
        if leg > fuel - projected.reserve:
            raise LegError(i, leg, fuel - projected.reserve)
        fuel -= leg
        position += leg
        if i == len(sites):
            break
        target = projected.reserve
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
    return Plan(tuple(stops), legs[-1], fuel, projected.initial, projected.reserve)


def verified_trip(
    start,
    finish,
    initial_gallons=50,
    radius_miles=2,
    *,
    reserve_gallons=0,
    stop_penalty_usd=0,
):
    base = get_route(start, finish)
    distance = base["distance_miles"]
    usable = (Decimal(str(initial_gallons)) - Decimal(str(reserve_gallons))) * 10
    sites = (
        [] if Decimal(str(distance)) <= usable else find_candidates(base, radius_miles)
    )
    blocked = None
    for attempt in range(2):
        estimate = optimize(
            sites,
            distance,
            initial_gallons,
            reserve_gallons=reserve_gallons,
            stop_penalty_usd=stop_penalty_usd,
            blocked_leg=blocked,
        )
        if not estimate.stops:
            return VerifiedTrip(base, estimate, distance, estimate.spent)
        visits = [s.candidate for s in estimate.stops]
        via = [(c.station.longitude, c.station.latitude) for c in visits]
        route = get_route(start, finish, via=via)
        try:
            plan = recalculate(estimate, route["legs_miles"])
        except LegError as exc:
            if attempt:
                raise
            # Exclude the failed transition, allowing either station in another pairing.
            chain = [None, *visits, None]
            blocked = (chain[exc.index], chain[exc.index + 1])
            continue
        return VerifiedTrip(route, plan, distance, estimate.spent, bool(attempt))
    raise CoverageError("No verified itinerary.")
