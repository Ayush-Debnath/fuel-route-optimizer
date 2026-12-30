from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase

from routes.management.commands.match_stations import key
from routes.models import FuelStation


class StationMatches(TestCase):
    def setUp(self):
        self.site = FuelStation.objects.create(
            opis_id=135,
            name="LOVES TRAVEL STOP #766",
            city="Atkinson",
            state="IL",
            address="I-80",
            price_per_gallon=3,
            sample_count=1,
        )

    def run_match(self, apply=True):
        call_command("match_stations", apply=apply, stdout=StringIO())
        self.site.refresh_from_db()

    def test_preview_and_apply(self):
        self.run_match(False)
        self.assertIsNone(self.site.latitude)
        self.run_match()
        self.assertAlmostEqual(self.site.latitude, 41.41, delta=0.02)
        self.assertAlmostEqual(self.site.longitude, -90.016, delta=0.02)

    def test_city_mismatch(self):
        FuelStation.objects.update(
            name="LOVES TRAVEL STOP #176", city="Matfield Green", state="KS"
        )
        self.run_match()
        self.assertIsNone(self.site.latitude)

    def test_preserves_existing(self):
        FuelStation.objects.update(latitude=41, longitude=-90)
        self.run_match()
        self.assertEqual(self.site.latitude, 41)

    @patch("routes.management.commands.match_stations.read_index")
    def test_ambiguous(self, read):
        read.return_value = {("loves", 766, "atkinson", "IL"): {(41, -90), (42, -90)}}
        self.run_match()
        self.assertIsNone(self.site.latitude)

    def test_identifier_required(self):
        self.assertIsNone(key("Pilot", "City", "TX"))
        self.assertIsNone(key("Unknown #123", "City", "TX"))
        self.assertEqual(
            key("Flying J #0012", "St. Louis", "MO"), ("flyingj", 12, "stlouis", "MO")
        )

    def test_ta_site_name(self):
        FuelStation.objects.update(
            name="TA WEST GREENWICH", city="West Greenwich", state="RI"
        )
        self.run_match()
        self.assertIsNotNone(self.site.latitude)
        self.assertIsNone(key("TA WEST GREENWICH SOUTH", "West Greenwich", "RI"))

    def test_seven_eleven(self):
        FuelStation.objects.update(
            name="7-ELEVEN #41263", city="Bridgeville", state="DE"
        )
        self.run_match()
        self.assertIsNotNone(self.site.longitude)

    def test_rutters_public_number(self):
        FuelStation.objects.update(name="RUTTERS #53", city="Etters", state="PA")
        self.run_match()
        self.assertIsNotNone(self.site.latitude)

    @patch("routes.management.commands.match_stations.read_index")
    def test_ta_multiple_points(self, read):
        FuelStation.objects.update(name="TA ATKINSON")
        read.return_value = {("ta", None, "atkinson", "IL"): {(41, -90), (42, -90)}}
        self.run_match()
        self.assertIsNone(self.site.latitude)
