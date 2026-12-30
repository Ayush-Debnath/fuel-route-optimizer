# Station reference data

Source: [AllThePlaces](https://github.com/alltheplaces/alltheplaces#license), CC0 data, run 2026-12-12-13-32-53.
Each source column names the GeoJSON file at
https://alltheplaces-data.openaddresses.io/runs/2026-12-12-13-32-53/output/{source}.geojson

This subset keeps US point features inside the contiguous US bounding box with a supported brand, numeric store reference, city and state. Coordinates are latitude then longitude. Store IDs omit leading zeroes and the Casey's fuel suffix. This file contains no assessment prices or OPIS IDs.

Run after import_fuel with python manage.py match_stations --apply. Omit --apply to preview.
For 7-Eleven the store ID comes from the numeric part of the _SHOP reference. For Rutter's it comes from the public store number in the name.
Numbered matches require chain, store number, normalized city and state. For unnumbered TA listings, only names matching TA plus the city with an optional Travel Center suffix qualify, and only when the city and state have a single distinct TA reference point. This is a lower-confidence inference. Ignore ambiguous matches. The shared_points count identifies coordinate pairs with multiple OPIS records. Collapse identical sites before optimizing purchases.
Existing coordinates are never overwritten. A match identifies a candidate point, not a verified truck entrance, detour, current business status or price. Exclude unmatched records from routing.
