from unittest.mock import patch

import requests
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from routes.services.locations import resolve
from routes.services.routing import RoutingError, get_route

A = "Chicago, IL"
B = "Dallas, TX"


@override_settings(ORS_API_KEY="test-key")
class RoutingTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.post = self.enterContext(patch("routes.services.routing.requests.post"))
        self.response = self.post.return_value
        self.response.status_code = 200
        self.response.json.return_value = {
            "features": [
                {
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[-87, 41], [-96, 32]],
                    },
                    "properties": {"summary": {"distance": 1609344, "duration": 60000}},
                }
            ]
        }

    def test_city_lookup(self):
        self.assertEqual(resolve(A), resolve(" chicago, Illinois "))
        self.assertEqual(resolve("NYC, NY"), resolve("New York, NY"))

    def test_us_point(self):
        self.assertEqual(resolve([-87.63, 41.88]), (-87.63, 41.88))

    def test_invalid_locations(self):
        for value in (
            "Toronto, ON",
            "Springfield",
            [41, -87],
            [-79.383, 43.653],
            [True, 42],
            [float("nan"), 0],
            None,
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                get_route(value, B)
        self.post.assert_not_called()

    def test_same_place(self):
        with self.assertRaises(ValueError):
            get_route(A, A)
        self.post.assert_not_called()

    def test_cache_and_miles(self):
        first = get_route(A, B)
        self.assertAlmostEqual(first["distance_miles"], 1000)
        self.assertEqual(first, get_route("Chicago, Illinois", B))
        self.post.assert_called_once()
        self.assertEqual(
            self.post.call_args.kwargs["json"]["coordinates"][0], list(resolve(A))
        )
        self.assertNotIn("test-key", self.post.call_args.args[0])

    def test_direction(self):
        get_route(A, B)
        get_route(B, A)
        self.assertEqual(self.post.call_count, 2)

    @override_settings(ORS_API_KEY="")
    def test_key_required(self):
        with self.assertRaises(RoutingError):
            get_route(A, B)
        self.post.assert_not_called()

    def test_timeout(self):
        self.post.side_effect = requests.Timeout
        with self.assertRaises(RoutingError) as exc:
            get_route(A, B)
        self.assertEqual(exc.exception.status, 504)

    def test_provider_errors_not_cached(self):
        for status, expected in [
            (401, 503),
            (403, 503),
            (429, 503),
            (404, 422),
            (500, 502),
        ]:
            self.response.status_code = status
            with self.assertRaises(RoutingError) as exc:
                get_route(A, B)
            self.assertEqual(exc.exception.status, expected)
        self.assertEqual(self.post.call_count, 5)

    def test_corrupt_geometry(self):
        self.response.json.return_value["features"][0]["geometry"]["coordinates"] = [
            [1, 2]
        ]
        with self.assertRaises(RoutingError):
            get_route(A, B)
