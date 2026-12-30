from decimal import Decimal
from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from routes.models import FuelStation
from routes.services.optimizer import CoverageError, gallons, optimize
from routes.services.routing import METERS_PER_MILE, RoutingError
from routes.services.spatial import Candidate
from routes.services.verification import recalculate, verified_trip


def site(mile, price):
    return Candidate(
        FuelStation(
            opis_id=mile, longitude=-92, latitude=37, price_per_gallon=Decimal(price)
        ),
        mile,
        0,
    )


class FuelTests(SimpleTestCase):
    def setUp(self):
        self.plan = optimize([site(400, 4), site(600, 3)], 900)

    def test_repriced(self):
        p = recalculate(self.plan, [410, 200, 310])
        self.assertEqual(p.spent, 137)
        self.assertEqual(p.remaining, 0)
        self.assertEqual(p.consumed_gallons, 92)

    def test_zero_purchase_waypoint(self):
        p = recalculate(self.plan, [300, 150, 300])
        self.assertEqual(p.stops[0].purchase, 0)
        self.assertEqual(p.spent, 75)

    def test_full_before_expensive(self):
        p = recalculate(optimize([site(300, 3), site(700, 5)], 1100), [310, 395, 410])
        self.assertEqual(gallons(p.stops[0].departure), 50)
        self.assertEqual(p.spent, Decimal("245.5"))

    def test_infeasible(self):
        for legs in ([501, 200, 300], [400, 501, 300], [400, 200, 501]):
            with self.assertRaises(CoverageError):
                recalculate(self.plan, legs)

    def test_leg_count(self):
        with self.assertRaises(ValueError):
            recalculate(self.plan, [400, 500])


def response(miles):
    return {
        "features": [
            {
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[-87, 41], [-92, 37], [-96, 32]],
                },
                "properties": {
                    "summary": {"distance": miles * METERS_PER_MILE, "duration": 6000},
                    "way_points": [0, 1, 2],
                    "segments": [
                        {"distance": 405 * METERS_PER_MILE},
                        {"distance": 400 * METERS_PER_MILE},
                    ],
                },
            }
        ]
    }


@override_settings(ORS_API_KEY="test")
class TripTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.post = self.enterContext(patch("routes.services.routing.requests.post"))
        self.post.return_value.status_code = 200
        self.match = self.enterContext(
            patch(
                "routes.services.verification.find_candidates",
                return_value=[site(400, 3)],
            )
        )
        self.payload = response(805)
        self.post.return_value.json.side_effect = [response(800), self.payload]
        self.args = ("Chicago, IL", "Dallas, TX")

    def test_two_calls_and_cache(self):
        trip = verified_trip(*self.args)
        self.assertEqual(trip.plan.spent, Decimal("91.50"))
        self.assertEqual(trip.projected_spent, 90)
        self.assertEqual(
            self.post.call_args.kwargs["json"]["coordinates"][1], [-92, 37]
        )
        verified_trip(*self.args)
        self.assertEqual(self.post.call_count, 2)

    def test_short(self):
        self.post.return_value.json.side_effect = [response(100)]
        self.assertEqual(verified_trip(*self.args).plan.spent, 0)
        self.match.assert_not_called()
        self.assertEqual(self.post.call_count, 1)

    def test_missing_segments(self):
        del self.payload["features"][0]["properties"]["segments"]
        with self.assertRaises(RoutingError):
            verified_trip(*self.args)

    def test_distance_mismatch(self):
        self.payload["features"][0]["properties"]["segments"][0]["distance"] = 45
        with self.assertRaises(RoutingError):
            verified_trip(*self.args)

    def test_far_snap(self):
        self.payload["features"][0]["geometry"]["coordinates"][1] = [-93, 37]
        with self.assertRaises(RoutingError):
            verified_trip(*self.args)
