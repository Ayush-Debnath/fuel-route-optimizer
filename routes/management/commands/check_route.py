from django.core.management.base import BaseCommand, CommandError

from routes.services.routing import RoutingError, get_route


class Command(BaseCommand):
    help = "Request a truck route twice in this process to demonstrate caching."

    def add_arguments(self, parser):
        parser.add_argument("start")
        parser.add_argument("finish")

    def handle(self, *args, **options):
        from time import perf_counter

        for attempt in (1, 2):
            before = perf_counter()
            try:
                route = get_route(options["start"], options["finish"])
            except (ValueError, RoutingError) as exc:
                raise CommandError(str(exc)) from exc
            self.stdout.write(
                f"Run {attempt}: {route['distance_miles']:.2f} miles, "
                f"{len(route['geometry']['coordinates'])} points, "
                f"{(perf_counter() - before) * 1000:.1f} ms"
            )
        self.stdout.write(route["attribution"])
