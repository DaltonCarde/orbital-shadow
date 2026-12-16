"""Where to look: preset regions, or a box around any point given with --lat/--lon."""
import sys
import time
from collections import namedtuple
from math import cos, radians

from orbital_shadow import fetch, shiplog

# box: lat min, lat max, lon min, lon max. feed: the keyless ship feed for the area, or None.
Region = namedtuple("Region", "name title box feed")

REGIONS = {
    "baltic": Region("baltic", "Baltic Sea", fetch.BALTIC, "digitraffic"),
    "tampa-gulf": Region("tampa-gulf", "Tampa Bay and the eastern Gulf of Mexico", (25.5, 29.5, -85.5, -81.5), None),
    "english-channel": Region("english-channel", "English Channel", (49.0, 51.5, -6.0, 2.5), None),
    "strait-of-hormuz": Region("strait-of-hormuz", "Strait of Hormuz", (24.5, 27.5, 54.5, 58.5), None),
    "panama": Region("panama", "Panama Canal approaches", (7.0, 10.5, -81.0, -78.0), None),
    "south-china-sea": Region("south-china-sea", "South China Sea", (5.0, 23.0, 105.0, 121.0), None),
}
AROUND_KM = 150  # --lat/--lon: a box reaching this far each way
MAX_LAT = 80  # strips and boxes get unreliable near the poles


def around(lat, lon, km=AROUND_KM):
    """A region centred on one point. Raises ValueError for points the maps and boxes can't handle."""
    if not (-MAX_LAT <= lat <= MAX_LAT and -180 <= lon <= 180):
        raise ValueError(f"--lat must be between -{MAX_LAT} and {MAX_LAT}, and --lon between -180 and 180")
    dlat, dlon = km / 111.32, km / (111.32 * cos(radians(lat)))
    if abs(lon) + dlon > 180:
        raise ValueError("that point is too close to the date line (longitude 180); the map can't wrap around it")
    box = (round(lat - dlat, 3), round(lat + dlat, 3), round(lon - dlon, 3), round(lon + dlon, 3))
    return Region("custom", f"{lat:.3f}, {lon:.3f}", box, None)


def add_arguments(parser):
    parser.add_argument("--region", choices=sorted(REGIONS), default="baltic", help="preset area (default baltic)")
    parser.add_argument("--lat", type=float, help="with --lon: look around this point instead of a preset")
    parser.add_argument("--lon", type=float, help="with --lat: look around this point instead of a preset")


def from_args(parser, args):
    """The region the command line asks for; exits with a usage message on bad input."""
    if (args.lat is None) != (args.lon is None):
        parser.error("--lat and --lon go together")
    if args.lat is None:
        return REGIONS[args.region]
    if args.region != "baltic":
        parser.error("use either --region or --lat/--lon, not both")
    try:
        return around(args.lat, args.lon)
    except ValueError as err:
        parser.error(str(err))


def centre(region):
    lat0, lat1, lon0, lon1 = region.box
    return (lat0 + lat1) / 2, (lon0 + lon1) / 2


def targets(region, planes=False, log=False):
    """What the satellites are checked against: live ships where a keyless feed exists; elsewhere NOAA's
    buoys and stations, or the region's centre if it has none. `planes` adds live aircraft outside the Baltic:
    they move too fast for past pictures, so only the map shows them, under the strips to come.
    `log` saves the ships to the history log (data/ships.jsonl), so later runs can replay where they were.
    """
    if region.feed == "digitraffic":
        ships = fetch.ships(region.box)
        if log:
            try:
                shiplog.record(ships)
            except (OSError, ValueError) as err:  # the history is a bonus: today's answer still works without it
                print(f"warning: could not save the ship history ({err})", file=sys.stderr)
        return ships
    found = fetch.stations(region.box)
    if not found:
        lat, lon = centre(region)
        found = [{"mmsi": "centre", "lat": lat, "lon": lon, "sog": None, "time": time.time(), "kind": "point"}]
    if planes:
        try:
            found = found + fetch.aircraft(region.box)
        except (*fetch.NETWORK_ERRORS, ValueError, fetch.RateLimited) as err:  # the map is still useful without them
            print(f"warning: no aircraft from adsb.lol ({err})", file=sys.stderr)
    return found
