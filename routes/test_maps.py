from unittest.mock import patch
from urllib.parse import urlsplit

from django.core.cache import cache
from django.test import TestCase

from routes.services.optimizer import optimize
from routes.services.verification import VerifiedTrip


class MapTests(TestCase):
    def setUp(self):
        self.addCleanup(cache.clear)
        self.service = self.enterContext(patch("routes.api.verified_trip"))
        route = {
            "distance_miles": 97,
            "duration_s": 6000,
            "geometry": {"type": "LineString", "coordinates": [[-87, 41], [-87, 43]]},
            "attribution": "test",
        }
        self.service.return_value = VerifiedTrip(route, optimize([], 97), 97, 0)
        self.data = self.client.post(
            "/api/v1/routes/optimize/",
            {"start": "Chicago, IL", "finish": "Milwaukee, WI"},
            content_type="application/json",
        ).json()
        self.path = urlsplit(self.data["map_url"]).path

    def test_render_without_routing(self):
        response = self.client.get(self.path)
        self.assertContains(response, "Starting fuel covers")
        self.assertContains(response, "Chicago, IL")
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(self.service.call_count, 1)

    def test_expired(self):
        cache.clear()
        self.assertContains(self.client.get(self.path), "expired", status_code=404)

    def test_read_only(self):
        self.assertEqual(self.client.post(self.path).status_code, 405)

    def test_snapshot(self):
        self.assertEqual(self.data["map_ttl_seconds"], 3600)
        self.assertNotIn("Chicago", self.path)
        self.assertContains(self.client.get(self.path), "LineString")
