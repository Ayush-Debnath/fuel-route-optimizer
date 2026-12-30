import csv
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from routes.models import FuelStation
from routes.services.fuel_data import read_stations


class Command(BaseCommand):
    help = "Import US prices by OPIS ID. Retain stations absent from the input."

    def add_arguments(self, parser):
        parser.add_argument("--file", type=Path, default=settings.FUEL_DATA_PATH)

    def handle(self, *args, **options):
        try:
            with Path(options["file"]).open(encoding="utf-8-sig", newline="") as stream:
                stations, skipped, conflicts = read_stations(stream)
        except (OSError, ValueError, csv.Error) as exc:
            raise CommandError(str(exc)) from exc
        fields = [
            "name",
            "address",
            "city",
            "state",
            "price_per_gallon",
            "sample_count",
        ]
        new, changed = [], []
        with transaction.atomic():
            existing = FuelStation.objects.in_bulk()
            for station in stations:
                old = existing.get(station.pk)
                if old is None:
                    new.append(station)
                    continue
                if (old.address, old.city, old.state) != (
                    station.address,
                    station.city,
                    station.state,
                ):
                    raise CommandError(
                        f"Location changed for OPIS {station.pk}. Review before import."
                    )
                if any(getattr(old, f) != getattr(station, f) for f in fields):
                    changed.append(station)
            FuelStation.objects.bulk_create(new, batch_size=100)
            FuelStation.objects.bulk_update(changed, fields, batch_size=100)
        count = sum(s.sample_count for s in stations)
        self.stdout.write(
            self.style.SUCCESS(
                f"Rows={count + skipped} Canada={skipped} US={count} stations={len(stations)} "
                f"duplicates={count - len(stations)} conflicting_prices={conflicts} "
                f"created={len(new)} updated={len(changed)} unchanged={len(stations) - len(new) - len(changed)}"
            )
        )
