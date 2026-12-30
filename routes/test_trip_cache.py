from unittest.mock import patch
from urllib.parse import urlsplit

from django.core.cache import cache
from django.test import TestCase
from rest_framework.renderers import JSONRenderer

from routes.models import FuelStation
from routes.services.optimizer import optimize
from routes.services.routing import RoutingError
from routes.services.trip_cache import revision
from routes.services.verification import VerifiedTrip


class TripCacheTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.service = self.enterContext(patch("routes.api.verified_trip"))
        route = {
            "distance_miles": 97,
            "duration_s": 6000.599999999,
            "geometry": {"type": "LineString", "coordinates": [[-87, 41], [-87, 43]]},
            "attribution": "test",
        }
        self.service.return_value = VerifiedTrip(route, optimize([], 97), 97, 0)
        self.station = FuelStation.objects.create(
            opis_id=1,
            name="Test",
            address="Road",
            city="Test",
            state="IL",
            sample_count=1,
            price_per_gallon=3,
        )

    def post(self, **options):
        return self.client.post(
            "/api/v1/routes/optimize/",
            {"start": "Chicago, IL", "finish": "Milwaukee, WI", **options},
            content_type="application/json",
        )

    def test_hit(self):
        first = self.post()
        self.assertEqual(first["X-Plan-Cache"], "MISS")
        with self.assertNumQueries(1):
            second = self.post(initial_gallons=50)
        self.assertEqual(second["X-Plan-Cache"], "HIT")
        self.assertEqual(first.json()["summary"], second.json()["summary"])
        self.assertEqual(second.json()["summary"]["driving_seconds"], 6000.6)
        self.assertEqual(self.service.call_count, 1)

    def test_new_snapshot(self):
        first = self.post().json()
        second = self.post(start="Chicago, Illinois").json()
        self.assertNotEqual(first["map_url"], second["map_url"])
        self.assertContains(
            self.client.get(urlsplit(second["map_url"]).path), "Chicago, Illinois"
        )
        self.assertEqual(self.service.call_count, 1)

    def test_update(self):
        self.post()
        FuelStation.objects.update(price_per_gallon=4)
        response = self.post()
        self.assertEqual(response["X-Plan-Cache"], "MISS")
        self.assertEqual(response.json()["summary"]["estimated_fuel_cost_usd"], "38.80")

    def test_bulk_coordinates(self):
        old = revision()
        self.station.latitude = 40
        self.station.longitude = -88
        FuelStation.objects.bulk_update([self.station], ["latitude", "longitude"])
        self.assertNotEqual(old, revision())

    def test_delete(self):
        old = revision()
        self.station.delete()
        self.assertNotEqual(old, revision())

    def test_inputs(self):
        self.post()
        self.post(initial_price=3)
        self.post(initial_gallons=25)
        self.post(start="Milwaukee, WI", finish="Chicago, IL")
        self.assertEqual(self.service.call_count, 4)

    def test_error_not_cached(self):
        self.service.side_effect = RoutingError("Timeout", 504)
        self.assertEqual(self.post().status_code, 504)
        self.service.side_effect = None
        self.assertEqual(self.post()["X-Plan-Cache"], "MISS")

    def test_median_reused(self):
        self.post()
        with self.assertNumQueries(1):
            self.post(initial_gallons=30)

    def test_cached_unicode_and_escaping(self):
        self.service.return_value.route["attribution"] = (
            '© "Sample" </script><script>bad()</script>'
        )
        first = self.post()
        second = self.post()
        self.assertEqual(second.json()["attribution"], first.json()["attribution"])
        self.assertIn("©", second.json()["attribution"])
        self.assertIn("charset=utf-8", second["Content-Type"])
        page = self.client.get(urlsplit(second.json()["map_url"]).path)
        self.assertNotContains(page, "<script>bad()</script>")

    def test_cached_geometry_is_not_rendered_again(self):
        first = self.post()
        with patch.object(
            JSONRenderer, "render", wraps=JSONRenderer().render
        ) as render:
            again = self.post()
        self.assertEqual(render.call_count, 1)
        self.assertEqual(set(render.call_args.args[0]), {"map_url", "map_ttl_seconds"})
        self.assertEqual(first.json()["geometry"], again.json()["geometry"])
        self.assertEqual(again["X-Plan-Cache"], "HIT")
