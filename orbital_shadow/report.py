"""Which free satellite pictures will cover the ships (or another area), and when.

    python -m orbital_shadow.report                  next 24 h of passes over the ships
    python -m orbital_shadow.report --hours 12
    python -m orbital_shadow.report --mmsi 230123456  one ship's next pass from each satellite
    python -m orbital_shadow.report --past            last 48 h: was a picture really taken? with links
    python -m orbital_shadow.report --past 24 --mmsi 230123456 --save-previews
    python -m orbital_shadow.report --region strait-of-hormuz      another preset area
    python -m orbital_shadow.report --lat 27.6 --lon -82.8 --past  any point on Earth
"""
import argparse
import math
import statistics
import sys
from datetime import datetime, timedelta, timezone

from orbital_shadow import catalogue, fetch, geo, passes, regions, shiplog
from orbital_shadow.satellites import SATELLITES

NOW_WINDOW_S = 300  # a pass this close to now is "overhead now"
MAX_ORBIT_AGE_DAYS = 5  # older orbit data drifts by tens of km
MAX_PAST_HOURS = 14 * 24
RESULT = {"imaged": "imaged", "missed": "picture taken, ships outside it", "none": "no picture taken",
          "pending": "not in the catalogue yet (too recent)", "unchecked": "not checked (catalogue unreachable)"}
SHIP_RESULT = {**RESULT, "imaged": "in the picture", "missed": "picture taken, ship outside it"}


def all_passes(ships, now, hours, records=None, catalog=SATELLITES, where=None):
    """Passes over the ships from just before `now` for `hours`; orbit records are downloaded unless given.
    `where` (from shiplog.replay) checks each ship where the ship log says it was at the time."""
    records = fetch.orbits() if records is None else records
    for r in records:
        if r.get("OBJECT_NAME") in catalog:
            epoch = datetime.fromisoformat(r["EPOCH"]).replace(tzinfo=timezone.utc)
            if (now - epoch).days > MAX_ORBIT_AGE_DAYS:
                print(f"warning: {r['OBJECT_NAME']} orbit is {(now - epoch).days} days old; passes may be off", file=sys.stderr)
    sats = passes.load(records, catalog)
    missing = sorted(set(catalog) - set(sats))
    if missing:
        print(f"warning: no orbit found for {', '.join(missing)}", file=sys.stderr)
    found = []
    start = now - timedelta(seconds=NOW_WINDOW_S)  # a little early, so one already overhead still shows
    extra = []
    if where:  # the log can place a ship far from where it is now: widen the search to its hourly past spots
        for h in range(math.ceil(hours) + 1):
            spots = (where(s, start + timedelta(hours=h)) for s in ships)
            extra += [geo.unit(*spot) for spot in spots if spot]
    for name, satrec in sats.items():
        found += passes.find_passes(name, catalog[name], passes.subpoint_of(satrec), ships, start, hours, where, extra)
    return sorted(found, key=lambda p: p.time)


AHEAD_MAX_H = 3  # shortcut: straight-line guess, held after 3 h; ships turn and stop, so only trust it short-term


def ahead(ship, when):
    """Where a moving ship will be at `when`, carried along its AIS course and speed for up to AHEAD_MAX_H hours,
    or None (use where it is now) when it is still, or its speed or course is unknown."""
    sog, cog = ship.get("sog"), ship.get("cog")
    if ship.get("kind", "ship") != "ship" or sog is None or cog is None or not 0.5 <= sog < 102.2 or not 0 <= cog < 360:
        return None  # AIS 102.3 kn / 360 degrees = not available; under half a knot is drift, not travel
    hours = min(max(when.timestamp() - ship["time"], 0) / 3600, AHEAD_MAX_H)
    return geo.destination(ship["lat"], ship["lon"], cog, sog * 1.852 * hours)


def radar_plans(names=SATELLITES):
    """ESA's acquisition plans for the Sentinel-1 satellites we watch: ([Plan], {satellite: (from, to)}).
    Empty, with a warning, when ESA can't be reached: upcoming passes then just say "could take a picture"."""
    codes = sorted("s1" + n[-1].lower() for n in names if n.startswith("SENTINEL-1"))
    try:
        plans, covered = [], {}
        for code, text in fetch.acquisition_plans(codes).items():
            start, end, takes = catalogue.read_plan(text)
            covered["SENTINEL-1" + code[-1].upper()] = (start, end)
            plans += takes
        return plans, covered
    except (*fetch.NETWORK_ERRORS, ValueError) as err:
        print(f"warning: no Sentinel-1 acquisition plans from ESA ({err})", file=sys.stderr)
        return [], {}


def box_around(ships):
    """Whole-degree box around the ships, so repeated runs ask the catalogue the same question."""
    lats, lons = [s["lat"] for s in ships], [s["lon"] for s in ships]
    return math.floor(min(lats)), math.floor(max(lats)) + 1, math.floor(min(lons)), math.floor(max(lons)) + 1


def catalogue_records(ships, now, hours, families):
    """Raw catalogue answers about the ships' area for the past `hours`: {family: records}, or {family: None}
    when that catalogue can't be reached, so one outage leaves those passes unchecked instead of stopping."""
    hour = now.replace(minute=0, second=0, microsecond=0)
    start = hour - timedelta(hours=hours + 1)  # whole hours, so the saved answer is reused within the hour
    end = hour + timedelta(hours=1)
    answers = {}
    for family in families:
        try:
            answers[family] = fetch.catalogue(family, box_around(ships), start, end)
        except (*fetch.NETWORK_ERRORS, ValueError, fetch.RateLimited) as err:
            print(f"warning: the {family} catalogue didn't answer ({err}); its passes are marked not checked",
                  file=sys.stderr)
            answers[family] = None
    return answers


def asked_area(ships, found, where=None):
    """The ships, plus where the ship log puts them on each pass: a ship may have been far from where it is now,
    so the catalogue is asked about both."""
    spots = [where(s, when) for p in found for s, when, _ in p.ships] if where else []
    return ships + [{"lat": lat, "lon": lon} for lat, lon in filter(None, spots)]


def past_checks(ships, now, hours, orbit_records=None, records=None, where=None):
    """Past passes over the ships, each with the catalogue's answer: [(pass, Check)].

    Orbits and catalogue answers ({family: records}) are downloaded unless given (the demo map gives them).
    `where` replays ship positions from the ship log (see catalogue.check).
    """
    found = [p for p in all_passes(ships, now - timedelta(hours=hours), hours, orbit_records, where=where) if p.ships]
    families = sorted({catalogue.family_of(p.satellite) for p in found})
    records = catalogue_records(asked_area(ships, found, where), now, hours, families) if records is None else records
    real = [x for f in families for x in catalogue.products(f, records.get(f) or [], SATELLITES)]
    unchecked = {f for f in families if f in records and records[f] is None}
    return [(p, catalogue.Check("unchecked", [], {}) if catalogue.family_of(p.satellite) in unchecked
             else catalogue.check(p, real, now, where)) for p in found]


def print_links(product, save_previews):
    if product is None:
        return
    if product.quicklook:
        print(f"    quicklook: {product.quicklook}")
        if save_previews:
            try:
                path = fetch.save_preview(product.quicklook, fetch.PREVIEW_DIR / product.name.removesuffix(".SAFE"))
                print(f"    saved:     {path}")
            except (*fetch.NETWORK_ERRORS, ValueError) as err:  # one missing preview shouldn't stop the report
                print(f"    not saved: {err}", file=sys.stderr)
    family = catalogue.family_of(product.satellite)
    label = "USGS:     " if family == "LANDSAT" else "Worldview:" if family in ("MODIS", "VIIRS") else "browser:  "
    if product.link:
        print(f"    {label} {product.link}")


def print_past(checks, hours, save_previews):
    print(f"\nPast {hours} h: was a picture really taken? (UTC; checked against the real catalogues)")
    print(f"{'Satellite':16} {'Time (UTC)':17} {'Mode':5} {'In strip':>8} {'In picture':>10}  Result")
    for p, result in checks:
        inside = len(result.in_picture) if result.status in ("imaged", "missed") else "-"
        print(f"{p.satellite:16} {p.time:%Y-%m-%d %H:%M}  {catalogue.modes(result):5} {len(p.ships):>8} "
              f"{inside:>10}  {RESULT[result.status]}")
        print_links(catalogue.best(result), save_previews)
    if not checks:
        print("(no passes covered these ships in this window)")
    counts = {s: sum(r.status == s for _, r in checks) for s in RESULT}
    print(f"\n{counts['imaged']} imaged, {counts['missed']} missed the ships, {counts['none']} with no picture, "
          f"{counts['pending']} not published yet" + (f", {counts['unchecked']} not checked." if counts['unchecked'] else "."))
    print("In strip = predicted; In picture = inside the real picture's outline. Copernicus Browser asks you to")
    print("log in or 'use anonymously' (its cookie terms) before it shows a picture; quicklooks need neither.")


def print_ship_past(checks, ship, hours, save_previews, where=None):
    print_ship_header(ship)
    print(f"Past {hours} h (UTC)")
    print(f"{'Satellite':16} {'Time (UTC)':17} {'Mode':5} {'Position used':19} Result")
    for p, result in checks:
        _, when, _ = p.ships[0]
        used = "interpolated track" if where and where(ship, when) else "latest position"
        print(f"{p.satellite:16} {when:%Y-%m-%d %H:%M}  {catalogue.modes(result):5} {used:19} {SHIP_RESULT[result.status]}")
        print_links(result.in_picture.get(ship["mmsi"]), save_previews)
    if not checks:
        print("(no pass covered this ship in this window)")
    print("Interpolated track = where the ship was at that moment, from the ship log (data/ships.jsonl).")
    print("Latest position = where it is now: reliable if it was anchored or moored, rough if it was moving.")


def print_area(ships, now, region):
    if region.feed is None:
        if ships[0]["kind"] == "point":
            print(f"Area: {region.title}. No keyless ship feed or NOAA station here, so passes are checked at its "
                  f"centre, {ships[0]['lat']:.3f}, {ships[0]['lon']:.3f}")
        else:
            print(f"Area: {region.title}. No keyless ship feed here, so passes are checked at its {len(ships)} "
                  "NOAA buoys and stations (NDBC)")
        return
    ages = [(now.timestamp() - s["time"]) / 60 for s in ships]
    _, radius = passes.area(ships)
    print(f"Ships: {len(ships)} from Digitraffic ({region.title}), positions median {statistics.median(ages):.0f} min old")
    print(f"Area: a {radius:.0f} km circle around them")


def print_passes(found, now, hours, plans=([], {})):
    print(f"\nNext {hours} h of passes (UTC; time = closest to the middle of the area)")
    print(f"{'Satellite':16} {'Time (UTC)':17} {'Kind':8} {'Ships covered':>13}  Notes")
    for p in found:
        notes = []
        if p.dark:
            notes.append(f"{p.dark} with too little sun")
        if abs((p.time - now).total_seconds()) <= NOW_WINDOW_S:
            notes.append("OVERHEAD NOW")
        planned = catalogue.plan_status(p, *plans, where=ahead)
        if planned is not None:
            notes.append(f"ESA plans a picture over {planned}" if planned else "not in ESA's plan")
        kind = SATELLITES[p.satellite].kind
        print(f"{p.satellite:16} {p.time:%Y-%m-%d %H:%M}  {kind:8} {len(p.ships):>13}  {', '.join(notes)}")
    if not found:
        print("(no passes cover these ships in this window)")


def print_ship_header(ship):
    sog = ship["sog"]
    speed = f"{sog} kn" if sog is not None and sog < 102.2 else "unknown"  # AIS 102.3 = not available
    print(f"\nShip {ship['mmsi']} at {ship['lat']:.3f}, {ship['lon']:.3f}, speed {speed}")


def print_ship(found, ship):
    print_ship_header(ship)
    print(f"{'Satellite':16} {'Time (UTC)':17} {'Sideways':>9}")
    seen = set()
    for p in found:
        for _, when, sideways in p.ships:
            if p.satellite not in seen:
                seen.add(p.satellite)
                print(f"{p.satellite:16} {when:%Y-%m-%d %H:%M}  {sideways:>6.0f} km")
    for name in sorted(set(SATELLITES) - seen):
        print(f"{name:16} no pass covers it in this window (cameras need enough sun)")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--hours", type=int, default=24, help="how far ahead to look (1-72)")
    parser.add_argument("--mmsi", type=int, help="show one ship")
    parser.add_argument("--past", type=int, nargs="?", const=48, metavar="HOURS",
                        help="look back instead (default 48 h): was a picture really taken? with links")
    parser.add_argument("--save-previews", action="store_true", help="with --past: save quicklook JPEGs in data/previews")
    regions.add_arguments(parser)
    args = parser.parse_args(argv)
    region = regions.from_args(parser, args)
    if not 1 <= args.hours <= 72:
        parser.error("--hours must be between 1 and 72 (orbit data gets less accurate further out)")
    if args.past is not None and not 1 <= args.past <= MAX_PAST_HOURS:
        parser.error(f"--past must be between 1 and {MAX_PAST_HOURS} hours")
    if args.save_previews and args.past is None:
        parser.error("--save-previews needs --past")
    if args.mmsi is not None and region.feed is None:
        parser.error(f"--mmsi needs a ship feed, and {region.title} has none without a key")
    now = datetime.now(timezone.utc)
    try:
        ships = regions.targets(region, log=True)
        if not ships:
            print("Digitraffic sent no ship positions.", file=sys.stderr)
            return 1
        print_area(ships, now, region)
        if args.mmsi is not None:
            ships = [s for s in ships if s["mmsi"] == args.mmsi]
            if not ships:
                print(f"Ship {args.mmsi} is not in the Digitraffic feed right now.", file=sys.stderr)
                return 1
        if args.past is not None:
            where = shiplog.replay(shiplog.load()) if region.feed == "digitraffic" else None
            checks = past_checks(ships, now, args.past, where=where)
            if args.mmsi is not None:
                print_ship_past(checks, ships[0], args.past, args.save_previews, where)
            else:
                print_past(checks, args.past, args.save_previews)
            return 0
        found = all_passes(ships, now, args.hours, where=ahead)
        plans = radar_plans()
    except (*fetch.NETWORK_ERRORS, ValueError, KeyError, fetch.RateLimited) as err:
        print(f"Could not get data: {err}", file=sys.stderr)
        return 2
    if args.mmsi is not None:
        print_ship(found, ships[0])
    else:
        print_passes(found, now, args.hours, plans)
    print(f"\nMoving ships are carried along their course and speed for up to {AHEAD_MAX_H} h, then held there;"
          " a turn or a stop changes that.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
