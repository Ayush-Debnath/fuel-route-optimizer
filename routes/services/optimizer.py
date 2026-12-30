"""Minimum purchase cost for ordered stations with optional out-and-back detours.

Fuel is measured in millionths of a mile of range. Prices are nanodollars
per gallon. Integer arithmetic keeps comparisons exact at these resolutions.
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from math import isfinite

from routes.services.spatial import Candidate

UNIT = 1_000_000
MPG = 10
TANK = 500 * UNIT
PRICE = 10**9


class CoverageError(ValueError):
    """No reachable sequence in the supplied station set."""


def _units(miles):
    if not isfinite(miles) or miles < 0:
        raise ValueError("Expected finite nonnegative miles.")
    return int((Decimal(str(miles)) * UNIT).to_integral_value(rounding=ROUND_HALF_UP))


def gallons(units):
    return Decimal(units) / (MPG * UNIT)


@dataclass(frozen=True, slots=True)
class Stop:
    candidate: Candidate
    leg: int
    arrival: int
    purchase: int

    @property
    def departure(self):
        return self.arrival + self.purchase

    @property
    def amount(self):
        return gallons(self.purchase) * self.candidate.station.price_per_gallon


@dataclass(frozen=True, slots=True)
class Plan:
    stops: tuple[Stop, ...]
    final_leg: int
    remaining: int
    initial: int

    @property
    def consumed_gallons(self):
        return gallons(self.final_leg + sum(s.leg for s in self.stops))

    @property
    def spent(self):
        return sum((s.amount for s in self.stops), Decimal(0)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

    def consumed_cost(self, initial_price):
        """FIFO valuation, assuming the supplied price for fuel on board."""
        price = Decimal(str(initial_price))
        if not price.is_finite() or price <= 0:
            raise ValueError("Starting price must be positive.")
        used = min(gallons(self.initial), self.consumed_gallons)
        return (
            used * price + sum((s.amount for s in self.stops), Decimal(0))
        ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass(slots=True)
class _State:
    cost: int
    count: int
    previous: "_State | None"
    stop: Stop | None


def optimize(candidates, total_miles, initial_gallons=50):
    """Minimize unrounded cash spent, breaking ties by number of purchases.

    Between consecutive positive purchases, either depart full or arrive
    empty. Otherwise shift fuel to the cheaper stop until a bound is hit
    or a purchase disappears. Skipping a stop also saves its detour.
    Keep only the cheapest history for each (station, arrival fuel).
    """
    total = _units(total_miles)
    if total <= 0 or not isfinite(initial_gallons) or not 0 <= initial_gallons <= 50:
        raise ValueError("Expected positive distance and 0 to 50 starting gallons.")
    initial = _units(Decimal(str(initial_gallons)) * MPG)
    if total <= initial:
        return Plan((), total, initial - total, initial)
    sites = sorted(candidates, key=lambda c: (c.mile, c.station.pk))
    positions = [_units(c.mile) for c in sites]
    offsets = [_units(c.offset_miles) for c in sites]
    prices = [int(c.station.price_per_gallon * PRICE) for c in sites]
    if any(x > total for x in positions) or any(p <= 0 for p in prices):
        raise ValueError("Invalid station position or price.")
    positions.append(total)
    offsets.append(0)
    prices.append(0)
    states = [{} for _ in positions]
    for i in range(len(sites)):
        fuel = initial - positions[i] - offsets[i]
        if fuel >= 0:
            states[i][fuel] = _State(0, 0, None, None)

    for i, site in enumerate(sites):
        if not states[i]:
            continue
        for j in range(i + 1, len(positions)):
            base = positions[j] - positions[i] + offsets[i]
            if base > TANK:
                break
            leg = base + offsets[j]
            if leg > TANK:
                continue
            target = TANK if prices[i] < prices[j] else leg
            left = target - leg
            best = states[j].get(left)
            for fuel, history in states[i].items():
                buy = target - fuel
                if buy <= 0:
                    continue
                cost = history.cost + buy * prices[i]
                if best and (best.cost, best.count) <= (cost, history.count + 1):
                    continue
                incoming = (
                    positions[i] + offsets[i]
                    if history.stop is None
                    else history.stop.departure - fuel
                )
                best = _State(
                    cost, history.count + 1, history, Stop(site, incoming, fuel, buy)
                )
                states[j][left] = best

    state = states[-1].get(0)
    if state is None:
        raise CoverageError(
            "No feasible fuel plan within the selected corridor and starting range."
        )
    stops = []
    while state.stop is not None:
        stops.append(state.stop)
        state = state.previous
    return Plan(tuple(reversed(stops)), stops[0].departure, 0, initial)
