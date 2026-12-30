from time import perf_counter

from django.core.management.base import BaseCommand, CommandError

from routes.services.optimizer import UNIT, gallons
from routes.services.routing import RoutingError
from routes.services.verification import verified_trip


class Command(BaseCommand):
    help = "Check routed fuel legs and purchases for one itinerary."

    def add_arguments(self, parser):
        parser.add_argument("start")
        parser.add_argument("finish")
        parser.add_argument("--initial-gallons", type=float, default=50)
        parser.add_argument("--initial-price", type=float)

    def handle(self, *args, **options):
        before = perf_counter()
        try:
            trip = verified_trip(
                options["start"], options["finish"], options["initial_gallons"]
            )
            plan = trip.plan
            price = options["initial_price"]
            if price is not None:
                value = plan.consumed_cost(price)
        except (RoutingError, ValueError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(
            f"Base {trip.base_miles:.2f} mi | routed {trip.route['distance_miles']:.2f} mi | elapsed {perf_counter() - before:.2f}s"
        )
        for i, s in enumerate(plan.stops):
            station = s.candidate.station
            self.stdout.write(
                f"{station.pk} {station.city}, {station.state} | snap {trip.route['snap_miles'][i]:.3f} mi | leg {s.leg / UNIT:.3f} mi | arrive {gallons(s.arrival):.3f} gal | buy {gallons(s.purchase):.3f} gal | depart {gallons(s.departure):.3f} gal | ${s.amount:.2f}"
            )
        self.stdout.write(
            f"Final leg {plan.final_leg / UNIT:.3f} mi | remaining {gallons(plan.remaining):.3f} gal | consumed {plan.consumed_gallons:.3f} gal"
        )
        self.stdout.write(
            f"Projected purchases ${trip.projected_spent} | routed purchases ${plan.spent}"
        )
        if price is not None:
            self.stdout.write(
                f"Estimated consumed fuel cost ${value} including starting fuel at ${price}/gal"
            )
        self.stdout.write(trip.route["attribution"])
