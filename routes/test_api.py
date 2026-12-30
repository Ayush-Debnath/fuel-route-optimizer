from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase

from routes.models import FuelStation
from routes.services.optimizer import CoverageError, optimize
from routes.services.routing import RoutingError
from routes.services.spatial import Candidate
from routes.services.verification import VerifiedTrip

URL = "/api/v1/routes/optimize/"
PAIR = {"start": "Chicago, IL", "finish": "Dallas, TX"}


class ApiTests(TestCase):
    def setUp(self):
        self.service = self.enterContext(patch("routes.api.verified_trip"))
        self.station = FuelStation.objects.create(
            opis_id=1,
            name="Test",
            address="Road",
            state="MO",
            city="Rolla",
            sample_count=1,
            latitude=37,
            longitude=-92,
            price_per_gallon=Decimal("3.25"),
        )
        self.route = {
            "distance_miles": 800,
            "duration_s": 60000,
            "geometry": {
                "type": "LineString",
                "coordinates": [[-87, 41], [-92, 37], [-96, 32]],
            },
            "snap_miles": [0.01],
            "attribution": "test",
        }
        plan = optimize([Candidate(self.station, 400, 0)], 800)
        self.service.return_value = VerifiedTrip(self.route, plan, 799, plan.spent)

    def post(self, **options):
        return self.client.post(
            URL, {**PAIR, **options}, content_type="application/json"
        )

    def test_success(self):
        data = self.post().json()
        self.assertEqual(data["summary"]["total_spent_usd"], "97.50")
        self.assertEqual(data["summary"]["estimated_fuel_cost_usd"], "260.00")
        self.assertEqual(data["summary"]["initial_price_source"], "station_median")
        self.assertEqual(data["fuel_stops"][0]["buy_gallons"], 30)
        self.assertEqual(data["geometry"], self.route["geometry"])

    def test_short(self):
        self.service.return_value = VerifiedTrip(
            dict(self.route, distance_miles=100), optimize([], 100), 100, 0
        )
        data = self.post(initial_price="3.50").json()
        self.assertEqual(data["summary"]["total_spent_usd"], "0.00")
        self.assertEqual(data["summary"]["estimated_fuel_cost_usd"], "35.00")
        self.assertEqual(data["fuel_stops"], [])

    def test_coordinates(self):
        self.assertEqual(self.post(start=[-87.63, 41.88]).status_code, 200)

    def test_invalid_city(self):
        self.assertEqual(self.post(start="Toronto, ON").status_code, 400)
        self.service.assert_not_called()

    def test_same(self):
        self.assertEqual(self.post(finish="Chicago, Illinois").status_code, 400)

    def test_invalid_fuel(self):
        self.assertEqual(self.post(initial_gallons=51).status_code, 400)

    def test_bad_price(self):
        self.assertEqual(self.post(initial_price=0).status_code, 400)

    def test_unknown(self):
        self.assertEqual(self.post(mpg=30).status_code, 400)

    def test_coverage(self):
        self.service.side_effect = CoverageError("No coverage")
        self.assertEqual(self.post().status_code, 422)

    def test_timeout(self):
        self.service.side_effect = RoutingError("Timeout", 504)
        self.assertEqual(self.post().status_code, 504)

    def test_method(self):
        self.assertEqual(self.client.get(URL).status_code, 405)

    def test_media(self):
        self.assertEqual(
            self.client.post(URL, "test", content_type="text/plain").status_code, 415
        )
