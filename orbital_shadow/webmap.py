"""Build one offline HTML map of ships, picture strips and the outlines of real pictures.

    python -m orbital_shadow.webmap              data/map.html from live data (ships now, last 48 h, next 24 h)
    python -m orbital_shadow.webmap --region panama           data/map-panama.html
    python -m orbital_shadow.webmap --lat 27.6 --lon -82.8    data/map-custom.html, around any point
    python -m orbital_shadow.webmap --demo       data/demo_map.html from the saved snapshot (no internet)
    python -m orbital_shadow.webmap --snapshot   maintainers: refresh web/demo_snapshot.json from live data

The page itself needs no server, map tiles or outside scripts. Only the quicklook pictures and the
Copernicus Browser links reach the internet, and only when you open them.
"""
import argparse
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from orbital_shadow import catalogue, fetch, geo, passes, regions, report
from orbital_shadow.satellites import COMMERCIAL_NAMES, REACH, SATELLITES

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
MAP_FILE, DEMO_FILE, SNAPSHOT_FILE = "map.html", "demo_map.html", "demo_snapshot.json"
PAST_HOURS, NEXT_HOURS = 48, 24
STRIP_HALF_S, STRIP_STEP_S = 360, 20  # draw each strip 6 min either side of the pass: ~2600 km, past the map's edges
SHOWN_KINDS = ("GRD", "L1C", "L2", "DAY", "NIGHT", "BOTH", "-")  # one file per picture piece is enough to draw; the others share its outline
LAND_MARGIN_KM = 1500  # coastline drawn this far past the region, so zooming out still shows land
DEMO_NOTICE = ("Demo: a saved snapshot from {when} UTC. Real ship positions (Digitraffic, CC BY 4.0) with "
               "made-up ship numbers, real orbits, and real ESA pictures.")


def strip(sat, subpoint, middle):
    """Ground outline of a pass's picture strip as [[lat, lon], ...]: one edge forward, the other back."""
    track = [subpoint(middle + timedelta(seconds=s)) for s in range(-STRIP_HALF_S, STRIP_HALF_S + 1, STRIP_STEP_S)]
    near = -sat.far_km if sat.side == "both" else sat.near_km  # radar strips sit to the right of the path
    edge_a, edge_b = [], []
    for i, (lat, lon) in enumerate(track):
        before, after = track[max(i - 1, 0)], track[min(i + 1, len(track) - 1)]
        right = geo.bearing(*before, *after) + 90
        edge_a.append(geo.destination(lat, lon, right, near))
        edge_b.append(geo.destination(lat, lon, right, sat.far_km))
    return [[round(lat, 3), round(lon, 3)] for lat, lon in edge_a + edge_b[::-1]]


def outline(footprint):
    ring = footprint["coordinates"][0] if footprint["type"] == "Polygon" else footprint["coordinates"][0][0]
    return [[round(p[1], 3), round(p[0], 3)] for p in ring]


def pass_entry(p, sat_math, when, result=None, now=None, catalog=SATELLITES):
    sat = catalog[p.satellite]
    entry = {"sat": p.satellite, "kind": sat.kind, "t": f"{p.time:%Y-%m-%dT%H:%M:%SZ}",
             "when": when, "strip": strip(sat, sat_math[p.satellite], p.time), "in_strip": len(p.ships), "dark": p.dark}
    if result is None:
        # reach = potential coverage only: nobody can check whether a commercial picture was taken
        entry["status"] = ("reach" if sat.kind == "reach" else
                           "overhead" if abs((p.time - now).total_seconds()) <= report.NOW_WINDOW_S else "next")
        return entry
    holders = {}
    for x in result.in_picture.values():
        holders[x.name] = holders.get(x.name, 0) + 1
    shown, seen = [], set()
    for x in sorted(result.pictures, key=lambda x: x.start):
        if (x.kind in SHOWN_KINDS or x.name in holders) and x.name not in seen:
            seen.add(x.name)
            shown.append({"name": x.name, "t": f"{x.start:%Y-%m-%dT%H:%M:%SZ}", "outline": outline(x.footprint),
                          "quicklook": x.quicklook, "link": x.link, "ships": holders.get(x.name, 0)})
    return {**entry, "status": result.status, "mode": catalogue.modes(result),
            "in_picture": len(result.in_picture), "pictures": shown}


def build(ships, orbit_records, catalogue_records, now, notice=None, ids=None, region=regions.REGIONS["baltic"],
          commercial_records=()):
    """Everything the page draws, as plain lists and dicts. `ids` replaces MMSIs (the demo uses made-up ones).
    `commercial_records` (orbits of ICEYE, Capella, Umbra) add upcoming reach strips: potential coverage only."""
    sat_math = {name: passes.subpoint_of(s) for name, s in passes.load(orbit_records, SATELLITES).items()}
    # Aircraft fly about 15 km a minute: where one is now says nothing about a pass hours away, so they are
    # drawn for context (under a strip overhead now, say) but never counted.
    still = [s for s in ships if s.get("kind") != "plane"]
    past = report.past_checks(still, now, PAST_HOURS, orbit_records, catalogue_records)
    upcoming = [p for p in report.all_passes(still, now, NEXT_HOURS, orbit_records) if p.ships]
    entries = [pass_entry(p, sat_math, "past", result) for p, result in past]
    entries += [pass_entry(p, sat_math, "next", now=now) for p in upcoming]
    if commercial_records:
        reach = {r["OBJECT_NAME"]: REACH for r in commercial_records}
        sat_math.update((n, passes.subpoint_of(s)) for n, s in passes.load(commercial_records, reach).items())
        more = [p for p in report.all_passes(still, now, NEXT_HOURS, commercial_records, reach) if p.ships]
        entries += [pass_entry(p, sat_math, "next", now=now, catalog=reach) for p in more]
        upcoming += more
    pictured = {}
    for n, (_, result) in enumerate(past):
        for mmsi in result.in_picture:
            pictured.setdefault(mmsi, []).append(n)
    strip_passes = {}
    for n, p in enumerate([p for p, _ in past] + upcoming):
        for s, _, _ in p.ships:
            strip_passes.setdefault(s["mmsi"], []).append(n)
    ids = ids or {s["mmsi"]: s["mmsi"] for s in ships}
    return {
        "built": f"{now:%Y-%m-%d %H:%M} UTC",
        "region": region.title,
        "area": None if region.feed else region.box,  # no ship feed: the map opens on the whole region
        "now": f"{now:%Y-%m-%dT%H:%M:%SZ}",
        "notice": notice,
        "past_hours": PAST_HOURS,
        "next_hours": NEXT_HOURS,
        "box": report.box_around(still),
        # [id, lat, lon, speed in knots (null = unknown), passes it was in the picture on, passes whose strip
        #  covered it, kind (ship / buoy / plane / point), name (null = none)]
        "ships": [[ids[s["mmsi"]], round(s["lat"], 4), round(s["lon"], 4), speed(s),
                   pictured.get(s["mmsi"], []), strip_passes.get(s["mmsi"], []), s.get("kind", "ship"), s.get("name")]
                  for s in ships],
        "passes": entries,
    }


def clip(ring, box):
    """The part of a [[lon, lat], ...] ring inside box (lat min, lat max, lon min, lon max): Sutherland-Hodgman."""
    lat0, lat1, lon0, lon1 = box

    def cut(a, b, axis, value):
        f = (value - a[axis]) / (b[axis] - a[axis])
        return [round(a[0] + f * (b[0] - a[0]), 2), round(a[1] + f * (b[1] - a[1]), 2)]

    for axis, value, keep in ((0, lon0, 1), (0, lon1, -1), (1, lat0, 1), (1, lat1, -1)):
        inside = [keep * (p[axis] - value) >= 0 for p in ring]
        out = []
        for i, p in enumerate(ring):
            if inside[i] != inside[i - 1]:
                out.append(cut(ring[i - 1], p, axis, value))
            if inside[i]:
                out.append(p)
        ring = out
    return ring


def land_for(region, web_dir=WEB_DIR):
    """Coastline rings: the sharp 1:10m Baltic file, or the 1:50m world file cut to around the region."""
    if region.name == "baltic":
        return json.loads((web_dir / "land.json").read_text(encoding="utf-8"))
    lat0, lat1, lon0, lon1 = region.box
    dlat = LAND_MARGIN_KM / 111.32
    dlon = dlat / max(math.cos(math.radians(max(abs(lat0), abs(lat1)))), 0.2)
    box = (max(lat0 - dlat, -90), min(lat1 + dlat, 90), max(lon0 - dlon, -180), min(lon1 + dlon, 180))
    rings = [clip(r, box) for r in json.loads((web_dir / "land_world.json").read_text(encoding="utf-8"))]
    return [r for r in rings if len(r) >= 3]


def speed(target):
    sog = target["sog"]
    if sog is None or (target.get("kind", "ship") == "ship" and sog >= 102.2):  # AIS 102.3 = not available
        return None
    return round(sog, 1)


def _js(value):
    """JSON that is safe inside a <script> tag: '</script>' in the data can't end the script early."""
    return json.dumps(value, separators=(",", ":")).replace("</", "<\\/").replace("<!--", "<\\!--")


def render(data, land, template):
    for marker in ("/*DATA*/null", "/*LAND*/null"):
        if template.count(marker) != 1:
            raise ValueError(f"map template must contain {marker} exactly once")
    return template.replace("/*LAND*/null", _js(land)).replace("/*DATA*/null", _js(data))


def trim(record):
    """Only the catalogue fields the map reads (the full records carry checksums and storage paths)."""
    if "producer_granule_id" in record:  # NASA CMR
        return {k: record[k] for k in ("producer_granule_id", "time_start", "day_night_flag", "polygons", "boxes")
                if k in record}
    if "Name" not in record:
        return record  # Landsat records are already small
    return {"Name": record["Name"], "ContentDate": {"Start": record["ContentDate"]["Start"]},
            "GeoFootprint": record["GeoFootprint"],
            "Assets": [{"Type": a["Type"], "DownloadLink": a["DownloadLink"]}
                       for a in record.get("Assets") or [] if a.get("Type") == "QUICKLOOK"]}


def snapshot(now):
    """Live inputs for the demo, trimmed: ship numbers replaced, only drawable catalogue files kept."""
    ships = fetch.ships()
    records = [r for r in fetch.orbits() if r.get("OBJECT_NAME") in SATELLITES]
    found = [p for p in report.all_passes(ships, now - timedelta(hours=PAST_HOURS), PAST_HOURS, records) if p.ships]
    raw = report.catalogue_records(ships, now, PAST_HOURS, sorted({catalogue.family_of(p.satellite) for p in found}))
    keep = {}
    for family, rows in raw.items():
        names = {x.name for x in catalogue.products(family, rows, SATELLITES) if x.kind in SHOWN_KINDS}
        keep[family] = [trim(r) for r in rows if (r.get("Name") or r.get("producer_granule_id") or r.get("id")) in names]
    return {"now": f"{now:%Y-%m-%dT%H:%M:%SZ}",
            "ships": [[n, round(s["lat"], 4), round(s["lon"], 4), s["sog"]] for n, s in enumerate(ships, 1)],
            "orbits": records, "catalogue": keep}


def from_snapshot(snap):
    now = catalogue.parse_time(snap["now"])
    ships = [{"mmsi": n, "lat": lat, "lon": lon, "sog": sog, "time": now.timestamp()} for n, lat, lon, sog in snap["ships"]]
    notice = DEMO_NOTICE.format(when=f"{now:%Y-%m-%d %H:%M}")
    return build(ships, snap["orbits"], snap["catalogue"], now, notice=notice)


def map_file(region):
    return MAP_FILE if region.name == "baltic" else f"map-{region.name}.html"


def write_map(data_dir=fetch.DATA_DIR, web_dir=WEB_DIR, demo=False, region=regions.REGIONS["baltic"], commercial=False):
    """Build data_dir/map.html (map-<region>.html elsewhere, demo_map.html from the snapshot); return its path."""
    if demo:
        data = from_snapshot(json.loads((web_dir / SNAPSHOT_FILE).read_text(encoding="utf-8")))
    else:
        now = datetime.now(timezone.utc)
        ships = regions.targets(region, planes=True)
        if not ships:
            raise ValueError("Digitraffic sent no ship positions")
        extra = fetch.orbits(names=COMMERCIAL_NAMES) if commercial else ()
        data = build(ships, fetch.orbits(), None, now, region=region, commercial_records=extra)
    html = render(data, land_for(region, web_dir), (web_dir / "template.html").read_text(encoding="utf-8"))
    data_dir.mkdir(parents=True, exist_ok=True)
    out = data_dir / (DEMO_FILE if demo else map_file(region))
    tmp = out.with_suffix(".tmp")
    tmp.write_text(html, encoding="utf-8")
    os.replace(tmp, out)  # swap in whole: a page reloading mid-build never sees half a file
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--demo", action="store_true", help="build data/demo_map.html from the saved snapshot")
    group.add_argument("--snapshot", action="store_true", help="refresh web/demo_snapshot.json from live data")
    group.add_argument("--commercial", action="store_true",
                       help="add reach strips of commercial radar satellites (ICEYE, Capella, Umbra) for the next "
                            "24 h: where they could look, never a confirmed picture")
    regions.add_arguments(parser)
    args = parser.parse_args(argv)
    region = regions.from_args(parser, args)
    if (args.demo or args.snapshot) and region.name != "baltic":
        parser.error("the demo snapshot is of the Baltic; --demo and --snapshot take no region")
    try:
        if args.snapshot:
            path = WEB_DIR / SNAPSHOT_FILE
            path.write_text(json.dumps(snapshot(datetime.now(timezone.utc)), separators=(",", ":")), encoding="utf-8")
            print(f"Snapshot written to {path}")
            return 0
        path = write_map(demo=args.demo, region=region, commercial=args.commercial)
    except (*fetch.NETWORK_ERRORS, ValueError, KeyError, fetch.RateLimited) as err:
        print(f"Could not build the map: {err}", file=sys.stderr)
        return 2
    print(f"Map written to {path}  (open it in a browser; it needs no server)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
