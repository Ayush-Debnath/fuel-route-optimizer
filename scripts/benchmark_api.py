"""Run against a local Django server. No external calls beyond the API's normal routing."""

import argparse
import statistics
import time

import requests


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("start")
    parser.add_argument("finish")
    args = parser.parse_args()
    url = "http://127.0.0.1:8000/api/v1/routes/optimize/"
    hits = []
    expected = None
    with requests.Session() as session:
        for i in range(11):
            before = time.perf_counter()
            response = session.post(url, json=vars(args), timeout=(3, 70))
            elapsed = (time.perf_counter() - before) * 1000
            if response.status_code != 200:
                raise SystemExit(f"HTTP {response.status_code} {response.text[:250]}")
            status = response.headers.get("X-Plan-Cache")
            print(f"{i + 1:2} {status} {elapsed:.1f} ms")
            data = response.json()
            link = data.pop("map_url")
            if i and (status != "HIT" or data != expected):
                raise SystemExit("Unexpected miss or changed itinerary.")
            if status == "HIT":
                hits.append(elapsed)
            expected = data
        if len(hits) < 10:
            raise SystemExit("Insufficient cache hits.")
        print(
            f"Hits {len(hits)} | median {statistics.median(hits):.1f} ms | max {max(hits):.1f} ms"
        )
        print(link)


if __name__ == "__main__":
    main()
