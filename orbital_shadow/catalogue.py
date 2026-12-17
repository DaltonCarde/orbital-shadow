"""Was a picture really taken on a pass, and where can you see it? Pure, no network.

Turns raw catalogue records into Products, groups them into pictures, and checks each ship against
each picture's real outline (its footprint) instead of the predicted strip.
"""
import re
import xml.etree.ElementTree as ET
from collections import Counter, namedtuple
from datetime import datetime, timedelta, timezone

# One catalogue file. group: files from the same acquisition (one picture), e.g. a Sentinel-1 datatake.
# kind: GRD/SLC/RAW/OCN (radar), L1C/L2A (Sentinel-2), L2 (Landsat). mode: IW/EW (radar only).
Product = namedtuple("Product", "satellite group start name kind mode footprint quicklook link")
# status: imaged (a ship is inside a picture), missed (pictures taken, ships outside them),
# none (nothing taken), pending (too recent: the catalogue may not have it yet),
# unchecked (set by report.past_checks when the catalogue couldn't be reached).
Check = namedtuple("Check", "status pictures in_picture")  # in_picture: {mmsi: Product holding that ship}
# One datatake ESA plans for a Sentinel-1 satellite: when, which mode, and the ground it will cover.
Plan = namedtuple("Plan", "satellite start stop mode footprint")
KML = "{http://www.opengis.net/kml/2.2}"
PLAN_SLACK = timedelta(seconds=60)  # a ship passed just before or after a datatake's ends still counts

FAMILIES = ("SENTINEL-1", "SENTINEL-2", "LANDSAT", "MODIS", "VIIRS")
# NASA file name start -> satellite, family, NASA Worldview true-colour layer (Worldview needs no login).
CMR = {"MYD": ("AQUA", "MODIS", "MODIS_Aqua_CorrectedReflectance_TrueColor"),
       "VJ1": ("NOAA 20 (JPSS-1)", "VIIRS", "VIIRS_NOAA20_CorrectedReflectance_TrueColor"),
       "VJ2": ("NOAA 21 (JPSS-2)", "VIIRS", "VIIRS_NOAA21_CorrectedReflectance_TrueColor")}
WORLDVIEW = "https://worldview.earthdata.nasa.gov/?v={lon0:.2f},{lat0:.2f},{lon1:.2f},{lat1:.2f}" \
            "&t={start:%Y-%m-%d-T%H:%M:%S}Z&l={layer},Coastlines_15m"
# Passes of one satellite are 100 min apart, so a wide window can't pick up the wrong pass. It reaches far
# back because a Sentinel-2 file carries its datatake's start time: minutes before the Baltic, 9 min before
# Hormuz (2026-12-13), and longer datatakes start earlier still. Half an orbit is the safe limit.
MATCH_BEFORE = timedelta(minutes=45)
MATCH = timedelta(minutes=10)
# How long after a pass its pictures may still be missing. Checked 2026-12-16: Sentinel-1 about 1 h in
# European waters but still missing 3.5 h after a planned take off Florida (ESA promises 24 h outside its
# fast-delivery areas), Sentinel-2 L1C 2-3 h, Landsat Level-2 about 11 days, NOAA-21 VIIRS about 5 h.
PUBLISH_WAIT = {"SENTINEL-1": timedelta(hours=24), "SENTINEL-2": timedelta(hours=12), "LANDSAT": timedelta(days=14),
                "MODIS": timedelta(hours=8), "VIIRS": timedelta(hours=8)}
BROWSER = "https://browser.dataspace.copernicus.eu/?zoom=8&lat={lat:.3f}&lng={lon:.3f}&datasetId={dataset}" \
          "&fromTime={start:%Y-%m-%dT%H:%M:%S}.000Z&toTime={end:%Y-%m-%dT%H:%M:%S}.000Z"
POLARISATION = {"SSV": "VV", "SDV": "VVVH", "SSH": "HH", "SDH": "HHHV"}  # Copernicus Browser layer names
# S1D_IW_GRDH_1SDV_20261214T043125_20261214T043150_005896_00B60C_7513.SAFE: satellite, mode, kind, polarisation, datatake
S1_NAME = re.compile(r"^S1([A-Z])_(\w\w)_(\w{3})\w_\d(S[SD][HV])_\d{8}T\d{6}_\d{8}T\d{6}_\d{6}_([0-9A-F]{6})_")
# S2B_MSIL1C_20261212T095329_N0513_R079_T35VLE_20261212T114416.SAFE: satellite, level, datatake start
S2_NAME = re.compile(r"^S2([A-Z])_MSI(L1C|L2A)_(\d{8}T\d{6})_")


def family_of(satellite):
    wide = next((family for sat, family, _ in CMR.values() if sat == satellite), None)
    return wide or next(f for f in FAMILIES if satellite.startswith(f))


def parse_time(text):
    """An ISO time as UTC; one without a zone (like ESA's plans) is taken as UTC, never as the computer's local time."""
    t = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t.astimezone(timezone.utc)


def centre(footprint):
    ring = footprint["coordinates"][0] if footprint["type"] == "Polygon" else footprint["coordinates"][0][0]
    ring = ring[:-1] if ring[0] == ring[-1] else ring
    return sum(p[1] for p in ring) / len(ring), sum(p[0] for p in ring) / len(ring)


def browser_link(dataset, start, footprint):
    lat, lon = centre(footprint)
    return BROWSER.format(lat=lat, lon=lon, dataset=dataset, start=start - timedelta(minutes=1),
                          end=start + timedelta(minutes=9))  # under the 10 min between Sentinel-2A and 2B


def products(family, records, watched):
    """Products from raw catalogue records, keeping only the satellites in `watched`."""
    out = []
    for r in records:
        try:
            if family in ("MODIS", "VIIRS"):
                name = r["producer_granule_id"]
                if name[:3] not in CMR or CMR[name[:3]][1] != family:
                    continue  # not one of the watched satellites, or another family's file
                satellite, _, layer = CMR[name[:3]]
                start, footprint = parse_time(r["time_start"]), cmr_footprint(r)
                if any(x.satellite == satellite and x.start == start for x in out):
                    continue  # NASA lists some files twice (two processing versions): one is enough
                ring = footprint["coordinates"][0]
                lons, lats = [p[0] for p in ring], [p[1] for p in ring]  # Worldview opens on the whole picture
                link = WORLDVIEW.format(lon0=min(lons), lat0=min(lats), lon1=max(lons), lat1=max(lats), start=start,
                                        layer=layer)
                # kind: DAY or NIGHT (a night true-colour view is dark; the heat bands still see)
                out.append(Product(satellite, name, start, name, (r.get("day_night_flag") or "-").upper(), None,
                                   footprint, None, link))
                continue
            if family == "LANDSAT":
                p = r["properties"]
                satellite = p["platform"].upper().replace("-", " ")  # landsat-8 -> LANDSAT 8
                usgs = next((link["href"] for link in r.get("links", []) if link.get("rel") == "via"), None)
                item = usgs or next(link["href"] for link in r["links"] if link.get("rel") == "self")
                out.append(Product(satellite, r["id"], parse_time(p["datetime"]), r["id"], "L2", None,
                                   r["geometry"], None, item))
                continue
            name, start, footprint = r["Name"], parse_time(r["ContentDate"]["Start"]), r["GeoFootprint"]
            quicklook = next((a["DownloadLink"] for a in r.get("Assets") or [] if a.get("Type") == "QUICKLOOK"), None)
        except (KeyError, TypeError, ValueError, StopIteration) as err:
            raise ValueError(f"catalogue record in an unexpected shape: {err!r}") from err
        if "_COG" in name:
            continue  # a copy of a GRD file in another format
        s1, s2 = S1_NAME.match(name), S2_NAME.match(name)
        if family == "SENTINEL-1" and s1:
            letter, mode, kind, pol, datatake = s1.groups()
            satellite = f"SENTINEL-1{letter}"
            link = browser_link(f"S1_CDAS_{mode}_{POLARISATION[pol]}", start, footprint) if kind == "GRD" else None
            out.append(Product(satellite, datatake, start, name, kind, mode, footprint, quicklook, link))
        elif family == "SENTINEL-2" and s2:
            letter, level, datatake = s2.groups()
            link = browser_link(f"S2_{level}_CDAS", start, footprint)
            out.append(Product(f"SENTINEL-2{letter}", datatake, start, name, level, None, footprint, quicklook, link))
        # Other names (auxiliary files, other missions' formats) are not pictures, so they are left out.
    return [p for p in out if p.satellite in watched]


def cmr_footprint(record):
    """NASA CMR outline ("lat lon lat lon ..." polygon, or "south west north east" box) as a GeoJSON Polygon."""
    if record.get("polygons"):
        v = [float(x) for x in record["polygons"][0][0].split()]
        return {"type": "Polygon", "coordinates": [[[v[i + 1], v[i]] for i in range(0, len(v), 2)]]}
    s, w, n, e = (float(x) for x in record["boxes"][0].split())
    return {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}


def pictures(found):
    """Products grouped into pictures: {(satellite, group): [products]}."""
    out = {}
    for p in found:
        out.setdefault((p.satellite, p.group), []).append(p)
    return out


def inside(lat, lon, footprint):
    """Is (lat, lon) inside a GeoJSON Polygon or MultiPolygon? Counts edge crossings of a ray going east.

    shortcut: holes are ignored and edges are straight lines in lat/lon, fine for picture outlines in
    the Baltic; upgrade if footprints ever cross the 180th meridian or have holes.
    """
    polygons = [footprint["coordinates"]] if footprint["type"] == "Polygon" else footprint["coordinates"]
    for polygon in polygons:
        ring, hit = polygon[0], False
        for a, b in zip(ring, ring[1:] + ring[:1]):
            (x1, y1), (x2, y2) = a[:2], b[:2]
            if (y1 > lat) != (y2 > lat) and lon < x1 + (lat - y1) * (x2 - x1) / (y2 - y1):
                hit = not hit
        if hit:
            return True
    return False


def read_plan(text):
    """ESA's Sentinel-1 acquisition plan (KML) -> (covered from, covered to, [Plan]). Times are UTC.

    A ring that jumps across the 180th meridian gets 360 added to its western longitudes, so plan_status can
    test a point at lon and lon + 360 with the plain lat/lon `inside`. A datatake that can't be read is skipped;
    a file with none readable is an error.
    """
    try:
        root = ET.fromstring(text)
        span = re.match(r"Planned from (\S+) to (\S+)", root.findtext(f"{KML}Document/{KML}name") or "")
        if not span:
            raise ValueError("no 'Planned from ... to ...' name")
        start, end = parse_time(span[1]), parse_time(span[2])
    except (ET.ParseError, ValueError) as err:
        raise ValueError(f"ESA's acquisition plan is not in the expected shape: {err!r}") from err
    plans, marks = [], list(root.iter(f"{KML}Placemark"))
    for mark in marks:
        data = {d.get("name"): d.findtext(f"{KML}value") for d in mark.iter(f"{KML}Data")}
        try:
            ring = [[float(v) for v in xyz.split(",")[:2]] for xyz in mark.findtext(f".//{KML}coordinates").split()]
            if len(ring) < 3:
                raise ValueError("an outline needs at least 3 points")
            if any(abs(a[0] - b[0]) > 180 for a, b in zip(ring, ring[1:])):  # an edge jumps the 180th meridian
                ring = [[x + 360 if x < 0 else x, y] for x, y in ring]
            plans.append(Plan("SENTINEL-" + data["SatelliteId"][1:], parse_time(data["ObservationTimeStart"]),
                              parse_time(data["ObservationTimeStop"]), data["Mode"],
                              {"type": "Polygon", "coordinates": [ring]}))
        except (AttributeError, IndexError, KeyError, TypeError, ValueError):
            continue  # one odd datatake (a point, a missing time) shouldn't throw away the whole plan
    if marks and not plans:
        raise ValueError("ESA's acquisition plan has datatakes, but none could be read")
    return start, end, plans


def plan_status(p, plans, covered, where=None):
    """For a future pass: how many of its ships lie inside a datatake ESA plans for that moment, or None when no
    plan covers the pass time (or it isn't a Sentinel-1 pass). `covered` is {satellite: (from, to)}."""
    window = covered.get(p.satellite)
    if not window or not window[0] <= p.time <= window[1]:
        return None
    mine = [x for x in plans if x.satellite == p.satellite]
    count = 0
    for ship, when, _ in p.ships:
        lat, lon = (where and where(ship, when)) or (ship["lat"], ship["lon"])
        count += any(x.start - PLAN_SLACK <= when <= x.stop + PLAN_SLACK
                     and (inside(lat, lon, x.footprint) or inside(lat, lon + 360, x.footprint)) for x in mine)
    return count


# Which file to show for a ship: one with a quicklook, and radar GRD (the ready-to-view picture) first.
KIND_ORDER = ("GRD", "L1C", "L2A", "L2", "SLC")


def rank(product):
    return product.quicklook is None, KIND_ORDER.index(product.kind) if product.kind in KIND_ORDER else 99


def check(p, found, now, where=None):
    """Was a picture taken on predicted pass `p`, and which of its ships are really inside one?

    `where(ship, when)` gives a ship's position at the moment the satellite passed it (from the ship log), or
    None; without one, or when it says None, the ship's latest position is used.
    """
    times = [when for _, when, _ in p.ships]
    lo, hi = min(times) - MATCH_BEFORE, max(times) + MATCH
    mine = [x for x in found if x.satellite == p.satellite and lo <= x.start <= hi]
    in_picture = {}
    for ship, when, _ in p.ships:
        lat, lon = (where and where(ship, when)) or (ship["lat"], ship["lon"])
        holders = [x for x in mine if inside(lat, lon, x.footprint)]
        if holders:
            in_picture[ship["mmsi"]] = min(holders, key=rank)
    if in_picture:
        status = "imaged"
    elif mine:
        status = "missed"
    elif now - max(times) < PUBLISH_WAIT[family_of(p.satellite)]:
        status = "pending"
    else:
        status = "none"
    return Check(status, mine, in_picture)


def modes(result):
    return "+".join(sorted({x.mode for x in result.pictures if x.mode})) or "-"


def best(result):
    """The product holding the most ships: the one to look at first."""
    if not result.in_picture:
        return None
    counts = Counter(x.name for x in result.in_picture.values())
    return max(result.in_picture.values(), key=lambda x: (counts[x.name], x.link is not None))
