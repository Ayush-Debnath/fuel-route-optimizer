from time import perf_counter

from django.core.management.base import BaseCommand, CommandError

from routes.services.optimizer import UNIT, gallons, optimize
from routes.services.routing import RoutingError, get_route
from routes.services.spatial import find_candidates


class Command(BaseCommand):
    help = "Estimate minimum fuel purchases using projected station detours."

    def add_arguments(self, parser):
        parser.add_argument("start")
        parser.add_argument("finish")
        parser.add_argument("--radius", type=float, default=2)
        parser.add_argument("--initial-gallons", type=float, default=50)
        parser.add_argument("--initial-price", type=float)

    def handle(self, *args, **options):
        try:
            route = get_route(options["start"], options["finish"])
            sites = find_candidates(route, options["radius"])
            before = perf_counter()
            plan = optimize(sites, route["distance_miles"], options["initial_gallons"])
            elapsed = (perf_counter() - before) * 1000
            price = options["initial_price"]
            if price is not None:
                value = plan.consumed_cost(price)
        except (ValueError, RoutingError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(
            f"Base {route['distance_miles']:.2f} mi | {len(sites)} candidates | {len(plan.stops)} stops | optimizer {elapsed:.2f} ms"
        )
        self.stdout.write("Estimated offsets only. Road access remains unverified.")
        for stop in plan.stops:
            s = stop.candidate.station
            self.stdout.write(
                f"{s.pk} {s.name}, {s.city}, {s.state} | leg {stop.leg / UNIT:.3f} mi | arrive {gallons(stop.arrival):.3f} gal | buy {gallons(stop.purchase):.3f} gal @ ${s.price_per_gallon:.4f} | depart {gallons(stop.departure):.3f} gal | ${stop.amount:.2f}"
            )
        self.stdout.write(
            f"Final leg {plan.final_leg / UNIT:.3f} mi | remaining {gallons(plan.remaining):.3f} gal | consumed {plan.consumed_gallons:.3f} gal | purchases ${plan.spent}"
        )
        if price is not None:
            self.stdout.write(
                f"Estimated trip fuel cost ${value} assuming starting fuel @ ${price}/gal"
            )
        self.stdout.write(route["attribution"])
