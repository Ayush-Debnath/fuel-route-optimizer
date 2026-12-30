# Fuel Route Optimizer

Plan fuel stops for a US truck trip with a **500-mile range**, **10 MPG** and a **50-gallon tank**. A Django REST Framework endpoint returns the driving route, station locations, gallons to purchase, fuel costs and a link to an interactive Leaflet map.

[Postman collection](postman/FuelRoute.postman_collection.json) · [Optimizer](routes/services/optimizer.py) · [Route verification](routes/services/verification.py) · [HTTP benchmark](scripts/benchmark_api.py)

## Example trip

For Chicago to Dallas, the verified itinerary covered 923.64 miles with stops in Rolla, Chouteau and Anna. Starting with a full tank, the driver bought 42.36 gallons for **$139.14**. The full trip consumed 92.36 gallons worth an estimated **$309.09**, including 50 starting gallons valued at the imported station median of $3.399 per gallon.

| Stop | Miles from previous stop | Gallons purchased | Cost |
| --- | ---: | ---: | ---: |
| Rolla, MO | 392.67 | 15.904 | $52.49 |
| Chouteau, OK | 266.37 | 21.957 | $72.25 |
| Anna, TX | 219.57 | 4.503 | $14.40 |
| Dallas, TX | 45.03 | 0 | $0.00 |

These are observed results. Routing updates and changes to the input prices can change the plan.

## Run locally

Use Git, uv, Python 3.13, the supplied assessment CSV and an [openrouteservice](https://openrouteservice.org/) API key with directions access. The project uses Django 6.1.4 and SQLite. The price file and credentials are excluded from Git.

From PowerShell on a fresh checkout, run the following commands. Adjust the CSV source path if needed.

```powershell
git clone https://github.com/Ayush-Debnath/fuel-route-optimizer.git
Set-Location fuel-route-optimizer
uv python install 3.13
uv sync --locked
Copy-Item "$HOME\Downloads\fuel-prices-for-be-assessment.csv" data/
Copy-Item .env.example .env
uv run --locked python -c "import secrets; print(secrets.token_urlsafe(64))"
notepad .env
```

Paste the generated secret and your own provider key into the local file. Use these settings for local development only.

```dotenv
DJANGO_SECRET_KEY=replace_with_generated_secret
DJANGO_DEBUG=True
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1
ORS_API_KEY=replace_with_provider_key
```

Prepare the database and start the server.

```powershell
uv run --locked python manage.py migrate
uv run --locked python manage.py import_fuel
uv run --locked python manage.py match_stations --apply
uv run --locked python manage.py runserver
```

Keep the server running. In a second PowerShell window, request a trip and open the returned map.

```powershell
$base = "http://127.0.0.1:8000/api/v1"
Invoke-RestMethod "$base/health/"
$body = @{start="Chicago, IL"; finish="Dallas, TX"} | ConvertTo-Json
$trip = Invoke-RestMethod "$base/routes/optimize/" -Method Post -ContentType "application/json" -Body $body
$trip.summary
$trip.fuel_stops
Start-Process $trip.map_url
```

### Postman walkthrough

Import [FuelRoute.postman_collection.json](postman/FuelRoute.postman_collection.json) into Postman Desktop. The collection variable `baseUrl` defaults to `http://127.0.0.1:8000`. The provider key stays on the server.

1. Send **01** to check Django, then **02** to plan Chicago to Dallas. Open the response's `map_url` in a browser and select a station card.
2. Send **03** immediately. Look for `X-Plan-Cache: HIT` in the headers.
3. Send **04** for Los Angeles to New York with a reserve and stop penalty. **05** retrieves the latest map HTML. Use a browser for interaction.
4. Run **06–10** for a short trip, coordinates and invalid inputs. Running the full collection in order exercises 10 requests with 24 assertions when successful. Live routing requires internet access and available provider quota.

## API contract

| Method | Path | Result |
| --- | --- | --- |
| GET | `/api/v1/health/` | Service status |
| POST | `/api/v1/routes/optimize/` | JSON itinerary |
| GET | `/api/v1/maps/<uuid>/` | Temporary HTML map |

Send JSON with the following fields. Only the first two are required.

```json
{
  "start": "Los Angeles, CA",
  "finish": "New York, NY",
  "initial_gallons": 50,
  "reserve_gallons": 2,
  "stop_penalty_usd": 5
}
```

| Field | Default | Meaning |
| --- | --- | --- |
| `start`, `finish` | Required | Distinct US locations, each a city and state or a pair such as `[-87.63, 41.88]` in longitude, latitude order |
| `initial_gallons` | 50 | Starting fuel from 0 to 50 gallons |
| `reserve_gallons` | 0 | Protected fuel below 50 gallons and at most the starting fuel. Two gallons leave 480 usable miles from full |
| `initial_price` | Station median | Positive USD per gallon for valuing starting fuel used |
| `stop_penalty_usd` | 0 | Nonnegative planning cost per purchase. Excluded from fuel charges |

The response contains `summary`, ordered `fuel_stops`, `final_leg_miles`, GeoJSON LineString `geometry`, `attribution`, `map_url` and `map_ttl_seconds`. Each stop includes its OPIS ID, address, coordinates, leg distance, arrival fuel, purchase volume, price, cost and departure fuel. Driving time excludes stops and rest breaks.

- **total_spent_usd** sums unrounded purchases and rounds once to cents. Displayed stop costs can differ by a cent in aggregate.
- **estimated_fuel_cost_usd** adds the value of starting fuel consumed, excluding protected reserves. A short trip can have zero purchases and a positive consumption cost. Without a supplied price or imported median the estimate is null.
- **recovered** indicates whether the planner used an alternative after a routed range failure.

Invalid fields return 400. Unsupported methods and media types return 405 and 415. Insufficient coverage or an unroutable trip can return 422. Provider failures can return 502, 503 or 504. An expired map returns 404. Request a new plan to regenerate it.

## How it works

```mermaid
flowchart TD
  A[Validate US locations locally] --> B{Cached itinerary?}
  B -->|Yes| H[Create temporary map link and return JSON]
  B -->|No| C[Get base truck route]
  C --> D[Match stations and optimize purchases]
  D -->|No stops| G[Cache itinerary]
  D -->|Stops| E[Route through selected stations]
  E --> F{Routed legs feasible?}
  F -->|Yes| I[Recalculate fuel on routed legs]
  I --> G
  G --> H
  F -->|First range failure| J[Exclude failed transition and replan once]
  J -->|Alternative found| E
  J -->|No alternative| K[Return 422]
  F -->|Second range failure| K
```

1. [Location resolution](routes/services/locations.py) uses local Census data. The [routing client](routes/services/routing.py) requests a heavy vehicle route from openrouteservice.
2. [Spatial matching](routes/services/spatial.py) filters stations by bounding box and uses a Shapely STRtree to find nearby segments. It projects stations within a two-mile corridor onto route mileage. At identical coordinates the lowest listed price wins.
3. [Dynamic programming](routes/services/optimizer.py) tracks the least expensive way to reach a station with a given fuel balance. For a cheaper next station, buy enough to arrive at reserve. Before a more expensive one, fill the tank. The solver also considers skipping stations and charges estimated out-and-back mileage only for selected stops. It uses integer distance and price units for comparisons.
4. [Verification](routes/services/verification.py) routes through the selected stations, rejects station snaps beyond 0.25 miles and recalculates fuel using routed distances. A range failure allows one alternate sequence. An uncached trip normally takes one directions request without stops or two with stops, with a maximum of three during recovery. Map tiles load separately.

## Coverage and limitations

The supplied file contained 8,151 records. After excluding 620 Canadian rows and consolidating US records by OPIS ID using median prices, 6,626 stations remained. Offline matching located **2,068 stations across 48 states**. The other 4,558 lack usable coordinates and are excluded from route selection. See the [station reference](routes/reference/README.md) and [location sources](routes/reference/locations.md).

Prices are a snapshot. The plan minimizes the modeled cost among matched candidates on a base route. Road detours can differ from geometric estimates, and verification checks a limited number of itineraries. A global minimum across all roads and stations is not guaranteed. A matched road point cannot establish pump access or current station availability. The default zero reserve permits empty arrivals. Use a positive reserve for a margin.

### Observed trade-off on Los Angeles to New York

| Reserve | Stop penalty | Stops | Routed miles | Purchases | Estimated fuel cost |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 0 gal | $0 | 10 | 2,826.14 | $726.09 | $896.04 |
| 2 gal | $0 | 10 | 2,826.14 | $733.23 | $896.38 |
| 0 gal | $5 | 7 | 2,798.78 | $719.75 | $889.70 |
| 2 gal | $5 | 7 | 2,798.67 | $727.60 | $890.75 |

The penalty-only plan cost less at the pump because the selected itinerary involved less routed mileage. This illustrates why estimated detours matter. The combined plan arrived with two gallons remaining.

## Performance and tests

From the repository root, run the benchmark with the server active. Tests use simulated provider responses.

```powershell
uv run --locked python scripts/benchmark_api.py "Chicago, IL" "Dallas, TX"
uv run --locked pytest -q
uv run --locked ruff check config routes scripts manage.py
uv run --locked ruff format --check config routes scripts manage.py
```

Local Windows development server, one initial itinerary miss followed by ten sequential hits per route. Timings measure HTTP responses before client JSON parsing. These figures were recorded during cache development, before the optional reserve and penalty update.

| Trip | First request | Median hit | Slowest hit |
| --- | ---: | ---: | ---: |
| Chicago to Dallas | 3,252.8 ms | 13.3 ms | 14.2 ms |
| Los Angeles to New York | 3,585.0 ms | 17.1 ms | 18.4 ms |
| Seattle to Miami | 3,625.6 ms | 19.0 ms | 20.0 ms |
| Chicago to Milwaukee | 891.5 ms | 11.4 ms | 12.4 ms |

The [plan cache](routes/services/trip_cache.py) stores serialized itineraries for five minutes. SQLite triggers change the station revision on writes. Cached directions and median prices have one-hour lifetimes. Each response issues a fresh map link valid for up to an hour. Local memory is process-specific, so eviction or restart may expire a link earlier. Anyone who can reach the server and has the link can view the trip. The map uses Leaflet and OpenStreetMap tiles.

The local suite passed 96 tests and 12 subtests. It includes 250 randomized comparisons with an independent whole-gallon reference solver, plus API, geospatial, cache and recovery cases.

Routing © openrouteservice.org by HeiGIT · Map data © OpenStreetMap contributors
