"""Which free satellite pictures will cover the ships in the Baltic, and when.

    python -m orbital_shadow.report                  next 24 h of passes over the ships
    python -m orbital_shadow.report --hours 12
    python -m orbital_shadow.report --mmsi 230123456  one ship's next pass from each satellite
"""
import argparse
import statistics
import sys
from datetime import datetime, timedelta, timezone

from orbital_shadow import fetch, passes
from orbital_shadow.satellites import SATELLITES

NOW_WINDOW_S = 300  # a pass this close to now is "overhead now"
MAX_ORBIT_AGE_DAYS = 5  # older orbit data drifts by tens of km


def all_passes(ships, now, hours):
    records = fetch.orbits()
    for r in records:
        if r.get("OBJECT_NAME") in SATELLITES:
            epoch = datetime.fromisoformat(r["EPOCH"]).replace(tzinfo=timezone.utc)
            if (now - epoch).days > MAX_ORBIT_AGE_DAYS:
                print(f"warning: {r['OBJECT_NAME']} orbit is {(now - epoch).days} days old; passes may be off", file=sys.stderr)
    sats = passes.load(records, SATELLITES)
    missing = sorted(set(SATELLITES) - set(sats))
    if missing:
        print(f"warning: no orbit found for {', '.join(missing)}", file=sys.stderr)
    found = []
    start = now - timedelta(seconds=NOW_WINDOW_S)  # a little early, so one already overhead still shows
    for name, satrec in sats.items():
        found += passes.find_passes(name, SATELLITES[name], passes.subpoint_of(satrec), ships, start, hours)
    return sorted(found, key=lambda p: p.time)


def print_area(ships, now):
    ages = [(now.timestamp() - s["time"]) / 60 for s in ships]
    _, radius = passes.area(ships)
    print(f"Ships: {len(ships)} from Digitraffic (Baltic Sea), positions median {statistics.median(ages):.0f} min old")
    print(f"Area: a {radius:.0f} km circle around them")


def print_passes(found, now, hours):
    print(f"\nNext {hours} h of passes (UTC; time = closest to the middle of the area)")
    print(f"{'Satellite':12} {'Time (UTC)':17} {'Kind':8} {'Ships covered':>13}  Notes")
    for p in found:
        notes = []
        if p.dark:
            notes.append(f"{p.dark} with too little sun")
        if abs((p.time - now).total_seconds()) <= NOW_WINDOW_S:
            notes.append("OVERHEAD NOW")
        kind = SATELLITES[p.satellite].kind
        print(f"{p.satellite:12} {p.time:%Y-%m-%d %H:%M}  {kind:8} {len(p.ships):>13}  {', '.join(notes)}")
    if not found:
        print("(no passes cover these ships in this window)")


def print_ship(found, ship):
    sog = ship["sog"]
    speed = f"{sog} kn" if sog is not None and sog < 102.2 else "unknown"  # AIS 102.3 = not available
    print(f"\nShip {ship['mmsi']} at {ship['lat']:.3f}, {ship['lon']:.3f}, speed {speed}")
    print(f"{'Satellite':12} {'Time (UTC)':17} {'Sideways':>9}")
    seen = set()
    for p in found:
        for _, when, sideways in p.ships:
            if p.satellite not in seen:
                seen.add(p.satellite)
                print(f"{p.satellite:12} {when:%Y-%m-%d %H:%M}  {sideways:>6.0f} km")
    for name in sorted(set(SATELLITES) - seen):
        print(f"{name:12} no pass covers it in this window (cameras need enough sun)")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--hours", type=int, default=24, help="how far ahead to look (1-72)")
    parser.add_argument("--mmsi", type=int, help="show one ship")
    args = parser.parse_args(argv)
    if not 1 <= args.hours <= 72:
        parser.error("--hours must be between 1 and 72 (orbit data gets less accurate further out)")
    now = datetime.now(timezone.utc)
    try:
        ships = fetch.ships()
        if not ships:
            print("Digitraffic sent no ship positions.", file=sys.stderr)
            return 1
        print_area(ships, now)
        if args.mmsi is not None:
            ships = [s for s in ships if s["mmsi"] == args.mmsi]
            if not ships:
                print(f"Ship {args.mmsi} is not in the Digitraffic feed right now.", file=sys.stderr)
                return 1
        found = all_passes(ships, now, args.hours)
    except (*fetch.NETWORK_ERRORS, ValueError, KeyError, fetch.RateLimited) as err:
        print(f"Could not get data: {err}", file=sys.stderr)
        return 2
    if args.mmsi is not None:
        print_ship(found, ships[0])
    else:
        print_passes(found, now, args.hours)
    print("\nAssumes each ship stays where it is now; moving ships drift.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
