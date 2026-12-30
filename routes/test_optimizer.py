from decimal import Decimal
from random import Random

from django.test import SimpleTestCase

from routes.models import FuelStation
from routes.services.optimizer import TANK, UNIT, CoverageError, gallons, optimize
from routes.services.spatial import Candidate


def site(mile, price, offset=0):
    return Candidate(
        FuelStation(opis_id=int(mile) + 1, price_per_gallon=Decimal(str(price))),
        mile,
        offset,
    )


def exhaustive(sites, total, initial):
    """Independent forward enumeration in whole gallons for 10-mile inputs."""
    costs = {initial: 0}
    previous = 0
    for c in sites:
        distance = (c.mile - previous) // 10
        detour = c.offset_miles // 10
        after = {}
        for fuel, cost in costs.items():
            left = fuel - distance
            if left < 0:
                continue
            after[left] = min(after.get(left, 100000), cost)
            if left < detour:
                continue
            for departure in range(max(detour, left - detour + 1), 51):
                value = cost + (departure - left + detour) * int(
                    c.station.price_per_gallon
                )
                remain = departure - detour
                after[remain] = min(after.get(remain, 100000), value)
        costs = after
        previous = c.mile
    return min(
        (value for fuel, value in costs.items() if fuel * 10 >= total - previous),
        default=None,
    )


class OptimizerTests(SimpleTestCase):
    def test_short(self):
        plan = optimize([], 120)
        self.assertEqual(plan.spent, 0)
        self.assertEqual(plan.consumed_cost(3), 36)
        self.assertEqual(gallons(plan.remaining), 38)

    def test_exact_range(self):
        self.assertEqual(optimize([], 500).remaining, 0)

    def test_gap(self):
        with self.assertRaises(CoverageError):
            optimize([], 500.001)

    def test_detour_exceeds_range(self):
        with self.assertRaises(CoverageError):
            optimize([site(499, 3, 2)], 800)

    def test_partial_then_cheaper(self):
        plan = optimize([site(400, 4), site(600, 3)], 900)
        self.assertEqual([gallons(s.purchase) for s in plan.stops], [10, 30])
        self.assertEqual(plan.spent, 130)
        self.assertEqual(plan.consumed_cost(3), 280)

    def test_fill_before_expensive(self):
        plan = optimize([site(700, 5), site(300, 3)], 1100)
        self.assertEqual(plan.stops[0].departure, TANK)
        self.assertEqual(plan.spent, 240)

    def test_skip_detour(self):
        plan = optimize([site(350, 3), site(400, 2.999, 2)], 700)
        self.assertEqual(plan.stops[0].candidate.mile, 350)
        self.assertEqual(plan.spent, 60)

    def test_empty_start(self):
        self.assertEqual(optimize([site(0, 4)], 200, 0).spent, 80)

    def test_round_once(self):
        self.assertEqual(optimize([site(500, 3.125)], 510).spent, Decimal("3.13"))

    def test_bad_start(self):
        for initial in (-1, 51, float("nan")):
            with self.assertRaises(ValueError):
                optimize([], 100, initial)

    def test_exhaustive_reference(self):
        rng = Random(42)
        for _ in range(250):
            total = rng.randrange(51, 161) * 10
            initial = rng.randrange(0, 51)
            sites = [
                site(m * 10, rng.randint(2, 6), rng.randrange(3) * 10)
                for m in sorted(rng.sample(range(total // 10), 8))
            ]
            expected = exhaustive(sites, total, initial)
            if expected is None:
                with self.assertRaises(CoverageError):
                    optimize(sites, total, initial)
                continue
            plan = optimize(sites, total, initial)
            self.assertEqual(plan.spent, expected)
            fuel = initial * 10 * UNIT
            position = offset = 0
            for stop in plan.stops:
                c = stop.candidate
                self.assertEqual(
                    stop.leg, (c.mile - position + offset + c.offset_miles) * UNIT
                )
                self.assertEqual(stop.arrival, fuel - stop.leg)
                self.assertGreaterEqual(stop.arrival, 0)
                self.assertLessEqual(stop.departure, TANK)
                fuel = stop.departure
                position, offset = c.mile, c.offset_miles
            self.assertEqual(plan.final_leg, (total - position + offset) * UNIT)
            self.assertEqual(fuel - plan.final_leg, 0)
