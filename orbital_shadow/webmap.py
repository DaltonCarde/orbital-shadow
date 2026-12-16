"""Build one offline HTML map of ships, picture strips and the outlines of real pictures.

    python -m orbital_shadow.webmap              data/map.html from live data (ships now, last 48 h, next 24 h)
    python -m orbital_shadow.webmap --region panama           data/map-panama.html
    python -m orbital_shadow.webmap --lat 27.6 --lon -82.8    data/map-custom.html, around any point
    python -m orbital_shadow.webmap --regions tampa-gulf,english-channel   bundle more regions in one page
    python -m orbital_shadow.webmap --demo       data/demo_map.html from the saved snapshot (no internet)
    python -m orbital_shadow.webmap --snapshot   maintainers: refresh web/demo_snapshot.json from live data

Every page also has a World view: each satellite's ground track for the next 24 h, worked out here and moved
by the viewer's clock, and passes predicted over any point typed in. The page itself needs no server, map tiles
or outside scripts. Only the quicklook pictures and the catalogue links reach the internet, and only when opened.
"""
import argparse
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from orbital_shadow import __version__, catalogue, fetch, geo, passes, regions, report, shiplog
from orbital_shadow.satellites import COMMERCIAL_NAMES, REACH, SATELLITES

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
MAP_FILE, DEMO_FILE, SNAPSHOT_FILE = "map.html", "demo_map.html", "demo_snapshot.json"
PAGE_PARTS = {"/*STYLE*/": ("style.css",), "/*APP*/": ("app.js", "world.js", "main.js")}  # joined into one file
DEMO_REGIONS = tuple(regions.REGIONS)  # every preset, so the demo checks real pictures everywhere
WORLD_BEFORE_S, WORLD_AFTER_S, WORLD_STEP_S = 3600, 24 * 3600, 60  # world tracks: an hour back, a day ahead
TRAIL_POINTS = 40  # most points kept of a ship's logged track on the map
PAST_HOURS, NEXT_HOURS = 48, 24
STRIP_HALF_S, STRIP_STEP_S = 360, 20  # draw each strip 6 min either side of the pass: ~2600 km, past the map's edges
SHOWN_KINDS = ("GRD", "L1C", "L2", "DAY", "NIGHT", "BOTH", "-")  # one file per picture piece is enough to draw; the others share its outline
LAND_MARGIN_KM = 1500  # coastline drawn this far past the region, so zooming out still shows land
DEMO_NOTICE = ("Demo: a saved snapshot from {when} UTC. Real ship positions and tracks (Digitraffic, CC BY 4.0) "
               "with made-up ship numbers, real NOAA stations and aircraft (adsb.lol, ODbL), real orbits and real "
               "ESA, USGS and NASA pictures.")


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
          commercial_records=(), history=None, plans=None):
    """Everything the page draws for one region, as plain lists and dicts. `ids` replaces MMSIs.
    `commercial_records` (orbits of ICEYE, Capella, Umbra) add upcoming reach strips: potential coverage only.
    `history` is shiplog.tracks() of the ship log: past pictures are then checked where each ship really was.
    `plans` is report.radar_plans(): upcoming Sentinel-1 passes then say whether ESA plans a picture."""
    known, poll_times = history or ({}, [])
    where = (lambda ship, t: shiplog.position_at(known.get(ship["mmsi"]), t.timestamp())) if known else None
    sat_math = {name: passes.subpoint_of(s) for name, s in passes.load(orbit_records, SATELLITES).items()}
    # Aircraft fly about 15 km a minute: where one is now says nothing about a pass hours away, so they are
    # drawn for context (under a strip overhead now, say) but never counted.
    still = [s for s in ships if s.get("kind") != "plane"]
    past = report.past_checks(still, now, PAST_HOURS, orbit_records, catalogue_records, where)
    upcoming = [p for p in report.all_passes(still, now, NEXT_HOURS, orbit_records, where=report.ahead) if p.ships]
    entries = [pass_entry(p, sat_math, "past", result) for p, result in past]
    for p in upcoming:
        entry = pass_entry(p, sat_math, "next", now=now)
        planned = catalogue.plan_status(p, *(plans or ([], {})), where=report.ahead)
        if planned is not None:
            entry["planned"] = planned
            if entry["status"] == "next":
                entry["status"] = "planned" if planned else "unplanned"
        entries.append(entry)
    if commercial_records:
        reach = {r["OBJECT_NAME"]: REACH for r in commercial_records}
        sat_math.update((n, passes.subpoint_of(s)) for n, s in passes.load(commercial_records, reach).items())
        more = [p for p in report.all_passes(still, now, NEXT_HOURS, commercial_records, reach, where=report.ahead)
                if p.ships]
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
    told = ship_history(ships, known, poll_times, past, now)
    return {
        "built": f"{now:%Y-%m-%d %H:%M} UTC",
        "region": region.title,
        "area": None if region.feed else region.box,  # no ship feed: the map opens on the whole region
        "now": f"{now:%Y-%m-%dT%H:%M:%SZ}",
        "notice": notice,
        "past_hours": PAST_HOURS,
        "next_hours": NEXT_HOURS,
        "box": report.box_around(still),
        "ahead": any(report.ahead(s, now + timedelta(hours=1)) for s in still),  # moving ships counted ahead
        # [id, lat, lon, speed in knots (null = unknown), passes it was in the picture on, passes whose strip
        #  covered it, kind (ship / buoy / plane / point), name (null = none), history (null = none logged:
        #  {"track": [[minutes ago, lat, lon]...], "at": {pass: [lat, lon] at picture time}, "gaps": [[from, to
        #  or null if still silent, [Sentinel-1 passes whose picture covered it]]]})]
        "ships": [[ids[s["mmsi"]], round(s["lat"], 4), round(s["lon"], 4), speed(s),
                   pictured.get(s["mmsi"], []), strip_passes.get(s["mmsi"], []), s.get("kind", "ship"), s.get("name"),
                   told.get(s["mmsi"])]
                  for s in ships],
        "passes": entries,
    }


def iso(t):
    return f"{datetime.fromtimestamp(t, timezone.utc):%Y-%m-%dT%H:%M:%SZ}"


def ship_history(ships, known, poll_times, past, now):
    """What the ship log adds per ship: its recent track, where it was at each past picture, and AIS silences
    (2 h+ with no position while we kept checking) during which a real Sentinel-1 picture covered it."""
    out = {}
    start = now.timestamp() - PAST_HOURS * 3600
    for n, (p, _) in enumerate(past):
        for ship, when, _ in p.ships:
            pos = shiplog.position_at(known.get(ship["mmsi"]), when.timestamp())
            if pos:
                out.setdefault(ship["mmsi"], {}).setdefault("at", {})[n] = list(pos)
    radar = [(n, x) for n, (p, result) in enumerate(past) if p.satellite.startswith("SENTINEL-1") for x in result.pictures]
    for s in ships:
        track = known.get(s["mmsi"])
        if not track:
            continue
        recent = [f for f in track if f[0] >= start]
        if len(recent) > 1:
            keep = recent[:: math.ceil(len(recent) / (TRAIL_POINTS - 1))]  # evenly spread, at most TRAIL_POINTS - 1
            keep += [recent[-1]] if keep[-1] != recent[-1] else []  # always end the trail at the latest fix
            out.setdefault(s["mmsi"], {})["track"] = [[round((now.timestamp() - t) / 60), round(lat, 4), round(lon, 4)]
                                              for t, lat, lon in keep]
        gaps = []
        for a, b in shiplog.silences(track, poll_times):
            t1 = b[0] if b else poll_times[-1]
            if t1 < start:
                continue
            spots = [a] + ([b] if b else [])
            covered = sorted({n for n, x in radar if a[0] <= x.start.timestamp() <= t1
                              and any(catalogue.inside(lat, lon, x.footprint) for _, lat, lon in spots)})
            if covered:
                gaps.append([iso(a[0]), iso(b[0]) if b else None, covered])
        if gaps:
            out.setdefault(s["mmsi"], {})["gaps"] = gaps
    return out


def world_tracks(orbit_records, now):
    """Every watched satellite's ground track, one point a minute from an hour ago to a day ahead."""
    t0 = now - timedelta(seconds=WORLD_BEFORE_S)
    steps = (WORLD_BEFORE_S + WORLD_AFTER_S) // WORLD_STEP_S + 1
    sats = []
    for name, satrec in sorted(passes.load(orbit_records, SATELLITES).items()):
        at, sat = passes.subpoint_of(satrec), SATELLITES[name]
        track = [at(t0 + timedelta(seconds=i * WORLD_STEP_S)) for i in range(steps)]
        sats.append({"name": name, "kind": sat.kind, "near": round(sat.near_km), "far": round(sat.far_km),
                     "side": sat.side, "min_sun": sat.min_sun_deg,
                     "track": [[round(lat, 2), round(lon, 2)] for lat, lon in track]})
    if not sats:
        raise ValueError("no orbits for any watched satellite")
    return {"t0": f"{t0:%Y-%m-%dT%H:%M:%SZ}", "step": WORLD_STEP_S, "sats": sats}


def bundle(region_data, orbit_records, now, start, notice=None):
    """The whole page: the world view plus each region's data, opening on `start`."""
    return {"version": __version__, "built": f"{now:%Y-%m-%d %H:%M} UTC", "now": f"{now:%Y-%m-%dT%H:%M:%SZ}",
            "notice": notice, "start": start, "world": world_tracks(orbit_records, now), "regions": region_data,
            "presets": [{"key": r.name, "title": r.title, "box": r.box} for r in regions.REGIONS.values()]}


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


def page_land(keys, web_dir=WEB_DIR):
    """The world coastline (world view and most regions), plus the sharper Baltic one when it is bundled."""
    land = {"world": json.loads((web_dir / "land_world.json").read_text(encoding="utf-8"))}
    if "baltic" in keys:
        land["baltic"] = land_for(regions.REGIONS["baltic"], web_dir)
    return land


def page_template(web_dir=WEB_DIR):
    """web/template.html with style.css and the scripts put inside it: the map stays one offline file."""
    html = (web_dir / "template.html").read_text(encoding="utf-8")
    for marker, names in PAGE_PARTS.items():
        if html.count(marker) != 1:
            raise ValueError(f"map template must contain {marker} exactly once")
        html = html.replace(marker, "\n".join((web_dir / n).read_text(encoding="utf-8") for n in names))
    return html


def speed(target):
    sog = target["sog"]
    if sog is None or (target.get("kind", "ship") == "ship" and sog >= 102.2):  # AIS 102.3 = not available
        return None
    return round(sog, 1)


def _js(value):
    """JSON that is safe inside a <script> tag: '</script>' in the data can't end the script early."""
    return json.dumps(value, separators=(",", ":")).replace("</", "<\\/").replace("<!--", "<\\!--")


def render(data, land, template):
    """The page: `template` (page_template()) with the data and coastlines put in."""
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


def _catalogue_for(targets, records, now, where=None):
    """The catalogue answers past passes over `targets` need (at their logged spots too, as the map checks
    them there), trimmed to the files the map draws."""
    found = [p for p in report.all_passes(targets, now - timedelta(hours=PAST_HOURS), PAST_HOURS, records, where=where)
             if p.ships]
    raw = report.catalogue_records(report.asked_area(targets, found, where), now, PAST_HOURS,
                                   sorted({catalogue.family_of(p.satellite) for p in found}))
    if None in raw.values():  # a saved snapshot must be complete: try again when every catalogue answers
        raise ValueError("a catalogue didn't answer, so no snapshot was saved")
    keep = {}
    for family, rows in raw.items():
        names = {x.name for x in catalogue.products(family, rows, SATELLITES) if x.kind in SHOWN_KINDS}
        rows = [trim(r) for r in rows if (r.get("Name") or r.get("producer_granule_id") or r.get("id")) in names]
        if rows:
            keep[family] = rows
    return keep


def snapshot(now):
    """Live inputs for the demo, one entry per preset region: the Baltic (ships, with ship numbers replaced, and
    their logged tracks) and the rest (NOAA stations or the centre point, and aircraft, numbered too), with only
    the drawable catalogue files."""
    records = [r for r in fetch.orbits() if r.get("OBJECT_NAME") in SATELLITES]
    out = {"version": __version__, "now": f"{now:%Y-%m-%dT%H:%M:%SZ}", "orbits": records, "regions": {}}
    plans, covered = report.radar_plans()
    lo, hi = now - timedelta(hours=1), now + timedelta(hours=NEXT_HOURS + 1)
    out["plans"] = {"covered": {s: [f"{a:%Y-%m-%dT%H:%M:%SZ}", f"{b:%Y-%m-%dT%H:%M:%SZ}"] for s, (a, b) in covered.items()},
                    "takes": [[x.satellite, f"{x.start:%Y-%m-%dT%H:%M:%SZ}", f"{x.stop:%Y-%m-%dT%H:%M:%SZ}", x.mode,
                               [[round(lon, 3), round(lat, 3)] for lon, lat in x.footprint["coordinates"][0]]]
                              for x in plans if x.stop >= lo and x.start <= hi]}
    for key in DEMO_REGIONS:
        region = regions.REGIONS[key]
        targets = regions.targets(region, planes=True, log=True)
        ids, planes = {}, 0
        for n, s in enumerate(targets, 1):
            planes += s["kind"] == "plane"
            ids[s["mmsi"]] = n if s["kind"] == "ship" else f"A{planes}" if s["kind"] == "plane" else s["mmsi"]
        still = [s for s in targets if s["kind"] != "plane"]
        polls = shiplog.load() if region.feed == "digitraffic" else []
        entry = {"targets": [[ids[s["mmsi"]], round(s["lat"], 4), round(s["lon"], 4), s["sog"], s["kind"], s.get("name")]
                             for s in targets],
                 "catalogue": _catalogue_for(still, records, now, shiplog.replay(polls) if polls else None)}
        if region.feed == "digitraffic":
            known, poll_times = shiplog.tracks(polls)
            since = now.timestamp() - (PAST_HOURS + 1) * 3600
            entry["history"] = {"polls": [t for t in poll_times if t >= since],
                                "tracks": {str(ids[m]): [list(f) for f in track if f[0] >= since]
                                           for m, track in known.items() if m in ids}}
        out["regions"][key] = entry
    return out


def from_snapshot(snap):
    now = catalogue.parse_time(snap["now"])
    saved = snap.get("plans", {"covered": {}, "takes": []})  # snapshots before 0.3 have none
    plans = ([catalogue.Plan(sat, catalogue.parse_time(a), catalogue.parse_time(b), mode,
                             {"type": "Polygon", "coordinates": [ring]}) for sat, a, b, mode, ring in saved["takes"]],
             {s: (catalogue.parse_time(a), catalogue.parse_time(b)) for s, (a, b) in saved["covered"].items()})
    data = {}
    for key, entry in snap["regions"].items():
        targets = [{"mmsi": n, "lat": lat, "lon": lon, "sog": sog, "time": now.timestamp(), "kind": kind, "name": name}
                   for n, lat, lon, sog, kind, name in entry["targets"]]
        history = None
        if "history" in entry:
            tracks = {int(n) if n.isdigit() else n: [tuple(f) for f in fixes] for n, fixes in entry["history"]["tracks"].items()}
            history = (tracks, entry["history"]["polls"])
        data[key] = build(targets, snap["orbits"], entry["catalogue"], now, region=regions.REGIONS[key], history=history,
                          plans=plans)
    return bundle(data, snap["orbits"], now, DEMO_REGIONS[0], DEMO_NOTICE.format(when=f"{now:%Y-%m-%d %H:%M}"))


def map_file(region):
    return MAP_FILE if region.name == "baltic" else f"map-{region.name}.html"


def write_map(data_dir=fetch.DATA_DIR, web_dir=WEB_DIR, demo=False, region=regions.REGIONS["baltic"], commercial=False,
              more=()):
    """Build data_dir/map.html (map-<region>.html elsewhere, demo_map.html from the snapshot); return its path.
    `more` adds other regions to the same page; every page has the world view."""
    if demo:
        data = from_snapshot(json.loads((web_dir / SNAPSHOT_FILE).read_text(encoding="utf-8")))
    else:
        now = datetime.now(timezone.utc)
        orbit_records = fetch.orbits()
        extra = fetch.orbits(names=COMMERCIAL_NAMES) if commercial else ()
        plans = report.radar_plans()
        found = {}
        for r in [region] + [m for m in more if m.name != region.name]:
            targets = regions.targets(r, planes=True, log=True)
            if not targets:
                raise ValueError("Digitraffic sent no ship positions")
            history = shiplog.tracks(shiplog.load()) if r.feed == "digitraffic" else None
            found[r.name] = build(targets, orbit_records, None, now, region=r, commercial_records=extra, history=history,
                                  plans=plans)
        data = bundle(found, orbit_records, now, region.name)
    html = render(data, page_land(data["regions"], web_dir), page_template(web_dir))
    data_dir.mkdir(parents=True, exist_ok=True)
    out = data_dir / (DEMO_FILE if demo else map_file(region))
    tmp = out.with_suffix(".tmp")
    tmp.write_text(html, encoding="utf-8")
    os.replace(tmp, out)  # swap in whole: a page reloading mid-build never sees half a file
    return out


def region_list(parser, text):
    names = list(regions.REGIONS) if text.strip() == "all" else [n.strip() for n in text.split(",") if n.strip()]
    unknown = [n for n in names if n not in regions.REGIONS]
    if unknown:
        parser.error(f"unknown region {', '.join(unknown)}; choose from {', '.join(sorted(regions.REGIONS))}")
    return [regions.REGIONS[n] for n in names]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--demo", action="store_true", help="build data/demo_map.html from the saved snapshot")
    group.add_argument("--snapshot", action="store_true", help="refresh web/demo_snapshot.json from live data")
    group.add_argument("--commercial", action="store_true",
                       help="add reach strips of commercial radar satellites (ICEYE, Capella, Umbra) for the next "
                            "24 h: where they could look, never a confirmed picture")
    parser.add_argument("--regions", default="", metavar="A,B",
                        help="more preset regions to bundle in the same page, comma-separated, or all")
    regions.add_arguments(parser)
    args = parser.parse_args(argv)
    region = regions.from_args(parser, args)
    more = region_list(parser, args.regions)
    if (args.demo or args.snapshot) and (region.name != "baltic" or more):
        parser.error("the demo snapshot has fixed regions; --demo and --snapshot take no region")
    try:
        if args.snapshot:
            path = WEB_DIR / SNAPSHOT_FILE
            path.write_text(json.dumps(snapshot(datetime.now(timezone.utc)), separators=(",", ":")), encoding="utf-8")
            print(f"Snapshot written to {path}")
            return 0
        path = write_map(demo=args.demo, region=region, commercial=args.commercial, more=more)
    except (*fetch.NETWORK_ERRORS, ValueError, KeyError, fetch.RateLimited) as err:
        print(f"Could not build the map: {err}", file=sys.stderr)
        return 2
    print(f"Map written to {path}  (open it in a browser; it needs no server)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
