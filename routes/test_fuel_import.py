import csv
from decimal import Decimal
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, transaction
from django.test import TestCase

from routes.models import FuelStation
from routes.services.fuel_data import HEADER


class ImportTests(TestCase):
    row = [105, "Stop", "Exit 144, I-75", "Bridgeport", "MI", 260, "3.269"]

    def load(self, *rows):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "prices.csv"
            with path.open("w", encoding="utf-8-sig", newline="") as stream:
                csv.writer(stream).writerows([HEADER, *rows])
            call_command("import_fuel", file=path, stdout=StringIO())

    def test_median_and_alias(self):
        self.load(self.row, [105, "A Stop", *self.row[2:-1], "3.26900001"])
        station = FuelStation.objects.get()
        self.assertEqual(station.price_per_gallon, Decimal("3.269000005"))
        self.assertEqual(station.name, "A Stop")
        self.assertEqual(station.sample_count, 2)

    def test_canada_excluded(self):
        self.load(self.row, [106, "Station", "Main", "Toronto", "ON", 1, 3])
        self.assertEqual(FuelStation.objects.get().pk, 105)

    def test_repeat_is_noop(self):
        self.load(self.row)
        self.load(self.row)
        self.assertEqual(FuelStation.objects.get().sample_count, 1)

    def test_update_preserves_location(self):
        self.load(self.row)
        FuelStation.objects.update(latitude=43.3, longitude=-83.8)
        self.load([*self.row[:-1], "3.49"])
        station = FuelStation.objects.get()
        self.assertEqual((station.latitude, station.longitude), (43.3, -83.8))
        self.assertEqual(station.price_per_gallon, Decimal("3.49"))

    def test_bad_prices_abort_batch(self):
        for price in ["NaN", "0", "-1", "abc", "Inf"]:
            with self.subTest(price=price), self.assertRaises(CommandError):
                self.load(self.row, [106, *self.row[1:-1], price])
        self.assertFalse(FuelStation.objects.exists())

    def test_conflicting_location(self):
        with self.assertRaises(CommandError):
            self.load(self.row, [105, "Stop", "Other", *self.row[3:]])

    def test_relocated_station_requires_review(self):
        self.load(self.row)
        with self.assertRaises(CommandError):
            self.load([105, "Stop", "Other", *self.row[3:]])
        self.assertEqual(FuelStation.objects.get().address, self.row[2])

    def test_incomplete_coordinates(self):
        self.load(self.row)
        with self.assertRaises(IntegrityError), transaction.atomic():
            FuelStation.objects.update(latitude=42)
