from decimal import Decimal
from unittest.mock import patch

from django.test import SimpleTestCase

from routes.api import TripInput
from routes.models import FuelStation
from routes.services.optimizer import CoverageError, gallons, optimize
from routes.services.spatial import Candidate
from routes.services.trip_cache import plan_key
from routes.services.verification import recalculate, verified_trip


def site(mile, price):
    return Candidate(
        FuelStation(
            opis_id=mile,
            longitude=-90 - mile / 100,
            latitude=40,
            price_per_gallon=Decimal(price),
        ),
        mile,
        0,
    )


class PreferenceTests(SimpleTestCase):
    def test_reserve_boundary(self):
        self.assertEqual(gallons(optimize([], 480, reserve_gallons=2).remaining), 2)
        with self.assertRaises(CoverageError):
            optimize([], 481, reserve_gallons=2)

    def test_valuation(self):
        p = optimize([site(400, "3")], 800, reserve_gallons=2)
        self.assertEqual(p.spent, 96)
        self.assertEqual(p.consumed_cost(4), 288)
        self.assertEqual(gallons(p.remaining), 2)

    def test_repricing(self):
        p = optimize([site(400, "3"), site(600, "2")], 800, reserve_gallons=2)
        verified = recalculate(p, [402, 201, 200])
        self.assertEqual(gallons(verified.remaining), 2)
        self.assertEqual(gallons(verified.stops[-1].arrival), 2)
        self.assertEqual(verified.consumed_gallons, Decimal("80.3"))

    def test_stop_preference(self):
        sites = [site(400, "3"), site(600, "2.99")]
        self.assertEqual(len(optimize(sites, 800).stops), 2)
        p = optimize(sites, 800, stop_penalty_usd=5)
        self.assertEqual(len(p.stops), 1)
        self.assertEqual(p.spent, 90)

    def test_invalid(self):
        for values in (
            dict(reserve_gallons=50),
            dict(initial_gallons=1, reserve_gallons=2),
            dict(stop_penalty_usd=-1),
        ):
            self.assertFalse(
                TripInput(
                    data=dict(start="Chicago, IL", finish="Dallas, TX", **values)
                ).is_valid()
            )

    def test_separate_keys(self):
        keys = set()
        for values in ({}, dict(reserve_gallons=2), dict(stop_penalty_usd=5)):
            data = TripInput(
                data=dict(start="Chicago, IL", finish="Dallas, TX", **values)
            )
            data.is_valid(raise_exception=True)
            keys.add(plan_key(data.validated_data, "test"))
        self.assertEqual(len(keys), 3)


class RecoveryTests(SimpleTestCase):
    def setUp(self):
        self.route = self.enterContext(patch("routes.services.verification.get_route"))
        self.find = self.enterContext(
            patch("routes.services.verification.find_candidates")
        )
        self.find.return_value = [site(400, "3"), site(450, "4")]
        self.route.side_effect = [
            {"distance_miles": 800},
            {"legs_miles": [400, 501]},
            {"legs_miles": [450, 355]},
        ]

    def test_retry(self):
        trip = verified_trip("A", "B", reserve_gallons=2)
        self.assertTrue(trip.recovered)
        self.assertEqual(trip.plan.stops[0].candidate.station.pk, 450)
        self.assertEqual(self.route.call_count, 3)
        self.assertEqual(gallons(trip.plan.remaining), 2)

    def test_bounded(self):
        self.route.side_effect = [
            {"distance_miles": 800},
            {"legs_miles": [400, 501]},
            {"legs_miles": [501, 355]},
        ]
        with self.assertRaises(CoverageError):
            verified_trip("A", "B")
        self.assertEqual(self.route.call_count, 3)

    def test_no_alternative(self):
        self.find.return_value = [site(400, "3")]
        with self.assertRaises(CoverageError):
            verified_trip("A", "B")
        self.assertEqual(self.route.call_count, 2)
