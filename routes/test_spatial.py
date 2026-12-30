from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase

from routes.models import FuelStation
from routes.services.spatial import find_candidates, largest_gap


def route(*coords, miles=600):
    return {
        "geometry": {"coordinates": coords or [(-100, 40), (-90, 40)]},
        "distance_miles": miles,
        "attribution": "test",
    }


def station(pk, x=-95, y=40, price="3.40"):
    return FuelStation.objects.create(
        opis_id=pk,
        longitude=x,
        latitude=y,
        price_per_gallon=price,
        sample_count=1,
        name="Fuel",
        city="Test",
        state="KS",
        address="Road",
    )


class SpatialTests(TestCase):
    def test_sparse_segment_and_offset(self):
        station(1, y=40.02)
        station(2, y=40.03)
        with self.assertNumQueries(1):
            result = find_candidates(route())
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].station.pk, 1)
        self.assertAlmostEqual(result[0].mile, 300)
        self.assertAlmostEqual(result[0].estimated_detour_miles, 2.76, places=2)

    def test_reverse(self):
        station(1, -98)
        station(2, -92)
        result = find_candidates(route((-90, 40), (-100, 40)))
        self.assertEqual([c.station.pk for c in result], [2, 1])
        self.assertAlmostEqual(result[0].mile, 120)

    def test_duplicate_points_and_joint(self):
        station(1)
        result = find_candidates(route((-100, 40), (-95, 40), (-95, 40), (-90, 40)))
        self.assertEqual(len(result), 1)
        self.assertAlmostEqual(result[0].mile, 300)

    def test_return_visit(self):
        station(1)
        result = find_candidates(route((-100, 40), (-90, 40), (-100, 40)))
        self.assertEqual([c.mile for c in result], [150, 450])

    def test_high_latitude_longitude_scale(self):
        station(1, -95.04, 48)
        result = find_candidates(route((-95, 47), (-95, 49)))
        self.assertAlmostEqual(result[0].offset_miles, 1.85, places=2)

    def test_duplicate_site_price_then_id(self):
        station(1)
        station(3, price="3.20")
        station(2, price="3.20")
        self.assertEqual([c.station.pk for c in find_candidates(route())], [2])

    def test_empty_and_unlocated(self):
        station(1, None, None)
        self.assertEqual(largest_gap(find_candidates(route()), 600), (600, 0, 600))

    def test_endpoint_gaps(self):
        station(1, -91)
        self.assertAlmostEqual(largest_gap(find_candidates(route()), 600)[0], 540)
        reverse = route((-90, 40), (-100, 40))
        self.assertAlmostEqual(largest_gap(find_candidates(reverse), 600)[0], 540)

    def test_invalid_radius(self):
        for value in (0, -1, 26, float("nan")):
            with self.assertRaises(ValueError):
                find_candidates(route(), value)

    def test_zero_length(self):
        with self.assertRaises(ValueError):
            find_candidates(route((-90, 40), (-90, 40)))

    @patch("routes.management.commands.check_corridor.get_route")
    def test_single_route_request(self, get_route):
        get_route.return_value = route()
        output = StringIO()
        call_command("check_corridor", "A", "B", stdout=output)
        get_route.assert_called_once_with("A", "B")
        self.assertIn("exceeds 500", output.getvalue())
