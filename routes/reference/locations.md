# Offline location lookup

US Census Bureau public data, 50 states and DC. No city geocoding calls.

- [2024 Gazetteer, places](https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2024_Gazetteer/2024_Gaz_place_national.zip). places.json.gz holds place names without legal suffixes, USPS state codes, internal longitude and latitude. Internal points approximate a city, not an address or a fuel station.
- [2023 cartographic state boundaries, 1:500,000](https://www2.census.gov/geo/tiger/GENZ2023/shp/cb_2023_us_state_500k.zip). states.wkt.json.gz holds state names and WKT, six decimal places. Generalized boundaries can misclassify coastal or border points.

Use City, ST or a numeric [longitude, latitude] pair. Street addresses are unsupported. The check applies to endpoints, not the entire path. Connectivity depends on the provider. Station coverage is limited to the contiguous US.

Set ORS_API_KEY in the local .env. Run uv run --locked python manage.py check_route "Chicago, IL" "Dallas, TX". Directions use the openrouteservice driving-hgv profile with default truck settings. No vehicle-specific clearance guarantee. The local cache lasts one hour per Django process. Concurrent cold requests may each call the provider. Show the returned attribution with the route.
