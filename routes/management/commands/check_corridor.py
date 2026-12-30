from time import perf_counter

from django.core.management.base import BaseCommand, CommandError

from routes.services.routing import RoutingError, get_route
from routes.services.spatial import find_candidates, largest_gap


class Command(BaseCommand):
    help = "Inspect projected station coverage on a truck route."

    def add_arguments(self, parser):
        parser.add_argument("start")
        parser.add_argument("finish")
        parser.add_argument("--radius", type=float, default=2.0)

    def handle(self, *args, **options):
        try:
            route = get_route(options["start"], options["finish"])
            before = perf_counter()
            candidates = find_candidates(route, options["radius"])
        except (ValueError, RoutingError) as exc:
            raise CommandError(str(exc)) from exc
        elapsed = (perf_counter() - before) * 1000
        total = route["distance_miles"]
        gap, start, end = largest_gap(candidates, total)
        self.stdout.write(
            f"{total:.2f} mi | radius {options['radius']:g} mi | {len(candidates)} candidates | matching {elapsed:.1f} ms"
        )
        self.stdout.write(
            f"Largest projected gap {gap:.2f} mi ({start:.2f} to {end:.2f})"
        )
        if gap > 500:
            self.stdout.write(self.style.WARNING("Coverage gap exceeds 500 miles."))
        self.stdout.write("First and last candidates, excluding road access checks")
        for i, c in enumerate(candidates):
            if 3 <= i < len(candidates) - 3:
                continue
            s = c.station
            self.stdout.write(
                f"mile {c.mile:.2f} | offset {c.offset_miles:.2f} mi | ${s.price_per_gallon:.3f}/gal | {s.pk} {s.name}, {s.city}, {s.state}"
            )
        self.stdout.write(route["attribution"])
