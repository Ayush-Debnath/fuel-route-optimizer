"""Match a local AllThePlaces snapshot without transmitting shipment or price data."""

import csv
import re
from collections import defaultdict
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Count

from routes.models import FuelStation

SOURCE = Path(__file__).resolve().parents[2] / "reference" / "stations.csv"
BRANDS = "loves pilot flyingj one9 circlek kwiktrip kwikstar ta petro allsups caseys sheetz speedway maverik rutters 7eleven".split()


def norm(value):
    return re.sub("[^a-z0-9]", "", value.lower())


def key(name, city, state):
    numbers = re.findall(r"#\s*(\d+)\b", name)
    if "#" not in name and norm(name) in {
        "ta" + norm(city),
        "ta" + norm(city) + "travelcenter",
    }:
        return "ta", None, norm(city), state
    if len(numbers) != 1:
        return None
    label = norm(name.split("#")[0])
    for brand in BRANDS:
        if label.startswith(brand):
            if brand in ("ta", "petro") and not re.match(r"^(TA|PETRO)\b", name, re.I):
                continue
            return brand, int(numbers[0]), norm(city), state
    return None


def read_index(path):
    index = defaultdict(set)
    with path.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            point = float(row["latitude"]), float(row["longitude"])
            if not (24 <= point[0] <= 50 and -125 <= point[1] <= -66):
                raise CommandError("Invalid reference point")
            index[row["brand"], int(row["ref"]), norm(row["city"]), row["state"]].add(
                point
            )
            if row["brand"] == "ta":
                index["ta", None, norm(row["city"]), row["state"]].add(point)
    return index


class Command(BaseCommand):
    help = (
        "Populate empty coordinates from unique station identifiers or TA site names."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply", action="store_true", help="Persist matches. Default is preview."
        )

    @transaction.atomic
    def handle(self, *args, **options):
        index = read_index(SOURCE)
        changes = []
        matched = ambiguous = disagree = 0
        states = set()
        for site in FuelStation.objects.all():
            points = index.get(key(site.name, site.city, site.state))
            if not points:
                continue
            if len(points) != 1:
                ambiguous += 1
                continue
            point = next(iter(points))
            matched += 1
            states.add(site.state)
            if site.latitude is not None or site.longitude is not None:
                disagree += point != (site.latitude, site.longitude)
                continue
            site.latitude, site.longitude = point
            changes.append(site)
        if options["apply"]:
            FuelStation.objects.bulk_update(
                changes, ["latitude", "longitude"], batch_size=200
            )
        located = FuelStation.objects.filter(
            latitude__isnull=False, longitude__isnull=False
        ).count()
        shared = (
            FuelStation.objects.filter(latitude__isnull=False, longitude__isnull=False)
            .values("latitude", "longitude")
            .annotate(stations=Count("pk"))
            .filter(stations__gt=1)
            .count()
        )
        self.stdout.write(
            f"Matches={matched} states={len(states)} ambiguous={ambiguous} existing_differences={disagree} "
            f"pending={len(changes)} written={len(changes) if options['apply'] else 0} "
            f"shared_points={shared} located={located} unresolved={FuelStation.objects.count() - located}"
        )
