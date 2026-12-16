"""Check the predictions against ESA's real pictures, so anyone can reproduce the README's score.

    python -m orbital_shadow.validate            last 14 days at Helsinki and Bornholm
    python -m orbital_shadow.validate --days 7

For each test point it predicts every Sentinel pass over the last N days, asks the Copernicus catalogue
which pictures really cover the point, and counts how many real pictures were predicted within 3 minutes.
"""
import argparse
import sys
from datetime import datetime, timedelta, timezone

from orbital_shadow import catalogue, fetch, report
from orbital_shadow.satellites import SATELLITES

POINTS = {"Helsinki": (60.16, 24.96), "Bornholm": (55.1, 15.0)}
TOLERANCE = timedelta(minutes=3)
FAMILIES = ("SENTINEL-1", "SENTINEL-2")  # Landsat pictures appear about 11 days late, so it is left out


def score(predicted, real):
    """predicted: [(satellite, time)]; real: [(satellite, time)], one per picture.

    Returns (passes, passes with a real picture, real pictures, real pictures that were predicted).
    """
    def near(a, b):
        return a[0] == b[0] and abs(a[1] - b[1]) <= TOLERANCE

    hit_passes = sum(any(near(p, r) for r in real) for p in predicted)
    hit_real = sum(any(near(r, p) for p in predicted) for r in real)
    return len(predicted), hit_passes, len(real), hit_real


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--days", type=int, default=14, help="how many days back to check (1-14)")
    args = parser.parse_args(argv)
    if not 1 <= args.days <= 14:
        parser.error("--days must be between 1 and 14 (orbit data gets less accurate further back)")
    now = datetime.now(timezone.utc)
    # Pictures this recent may not be published yet, so the check stops a few hours ago.
    end = now.replace(minute=0, second=0, microsecond=0) - catalogue.PUBLISH_WAIT["SENTINEL-1"]
    start = end - timedelta(days=args.days)
    print(f"Predicted passes vs. real pictures, {start:%Y-%m-%d %H:%M} to {end:%Y-%m-%d %H:%M} UTC")
    print(f"{'Point':9} {'Family':11} {'Passes':>6} {'With a picture':>14} {'Real pictures':>13} {'Predicted':>9}")
    missed = 0
    try:
        for place, (lat, lon) in POINTS.items():
            point = {"mmsi": 0, "lat": lat, "lon": lon, "sog": 0.0, "time": now.timestamp()}
            found = report.all_passes([point], start, args.days * 24)
            box = (lat - 0.001, lat + 0.001, lon - 0.001, lon + 0.001)  # about 100 m: the point itself
            for family in FAMILIES:
                predicted = [(p.satellite, p.ships[0][1]) for p in found
                             if p.ships and p.satellite.startswith(family) and start <= p.time <= end]
                found_real = catalogue.products(family, fetch.catalogue(family, box, start, end), SATELLITES)
                real = [(sat, min(x.start for x in group))
                        for (sat, _), group in catalogue.pictures(found_real).items()]
                row = score(predicted, real)
                missed += row[2] - row[3]
                print(f"{place:9} {family:11} {row[0]:>6} {row[1]:>14} {row[2]:>13} {row[3]:>9}")
    except (*fetch.NETWORK_ERRORS, ValueError, KeyError, fetch.RateLimited) as err:
        print(f"Could not get data: {err}", file=sys.stderr)
        return 2
    print("\nPasses with a picture: predicted passes where ESA really took one within 3 minutes.")
    print("Predicted: real pictures that a predicted pass caught within 3 minutes.")
    print("All real pictures predicted." if not missed else f"{missed} real picture(s) were NOT predicted.")
    return 0 if not missed else 1


if __name__ == "__main__":
    sys.exit(main())
