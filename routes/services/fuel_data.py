"""Parse a complete price file before writing anything to the database."""

import csv
from decimal import Decimal, InvalidOperation
from statistics import median

from routes.models import FuelStation

US = set(
    (
        "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO "
        "MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY"
    ).split()
)
CANADA = set("AB BC MB NB NL NS NT NU ON PE QC SK YT".split())
HEADER = [
    "OPIS Truckstop ID",
    "Truckstop Name",
    "Address",
    "City",
    "State",
    "Rack ID",
    "Retail Price",
]


def read_stations(stream):
    reader = csv.reader(stream, strict=True)
    if next(reader, None) != HEADER:
        raise ValueError("Unexpected fuel CSV header")
    groups = {}
    skipped = 0
    for row in reader:
        line = reader.line_num
        if len(row) != len(HEADER):
            raise ValueError(f"Line {line}: expected seven columns")
        raw_id, name, address, city, state, _rack, raw_price = (s.strip() for s in row)
        state = state.upper()
        if state in CANADA:
            skipped += 1
            continue
        if state not in US or not all((name, address, city)):
            raise ValueError(f"Line {line}: invalid station or location")
        try:
            key = int(raw_id)
            price = Decimal(raw_price)
        except (ValueError, InvalidOperation) as exc:
            raise ValueError(f"Line {line}: invalid ID or price") from exc
        if not (
            0 < key <= 2147483647
            and price.is_finite()
            and 0 < price < 1000
            and price.as_tuple().exponent >= -8
        ):
            raise ValueError(f"Line {line}: ID or price outside supported range")
        site = (address, city, state)
        location, names, prices = groups.setdefault(key, (site, set(), []))
        if site != location:
            raise ValueError(f"Line {line}: conflicting location for OPIS {key}")
        names.add(name)
        prices.append(price)
    if not groups:
        raise ValueError("No US stations found")
    stations = []
    conflicts = 0
    for key, ((address, city, state), names, prices) in sorted(groups.items()):
        conflicts += len(set(prices)) > 1
        stations.append(
            FuelStation(
                opis_id=key,
                name=min(names),
                address=address,
                city=city,
                state=state,
                price_per_gallon=median(prices),
                sample_count=len(prices),
            )
        )
    return stations, skipped, conflicts
