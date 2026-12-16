"""The only module that talks to the internet: orbits, ships, buoys, aircraft and image catalogues."""
import gzip
import http.client
import json
import math
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from orbital_shadow.satellites import CELESTRAK_NAMES

CELESTRAK_URL = "https://celestrak.org/NORAD/elements/gp.php?NAME={name}&FORMAT=json"
DIGITRAFFIC_URL = "https://meri.digitraffic.fi/api/ais/v1/locations"
ODATA_URL = "https://catalogue.dataspace.copernicus.eu/odata/v1/Products"
STAC_URL = "https://earth-search.aws.element84.com/v1/search"
CMR_URL = "https://cmr.earthdata.nasa.gov/search/granules.json"
CMR_PAGE = 2000  # CMR's largest page
# NASA CMR collections (Level-1B swaths, made day and night) for each wide-view family: Aqua MODIS 1 km
# (its 250 m file is daytime only); NOAA-20 and NOAA-21 VIIRS 375 m.
CMR_COLLECTIONS = {"MODIS": ("MYD021KM",), "VIIRS": ("VJ102IMG", "VJ202IMG")}
NDBC_URL = "https://www.ndbc.noaa.gov/activestations.xml"
ADSB_URL = "https://api.adsb.lol/v2/point/{lat:.3f}/{lon:.3f}/{radius}"
PLANS_URL = "https://sentinels.copernicus.eu/copernicus/sentinel-1/acquisition-plans"
PLAN_FILE_URL = "https://sentinels.copernicus.eu/documents/d/sentinel/{name}"
APP = "orbital-shadow/0.2"  # Digitraffic asks for an app name here, never a person's name or email
ORBIT_MAX_AGE_S = 2 * 3600  # CelesTrak updates every 2 h and blocks IPs that download more often
DATA_DIR = Path(__file__).resolve().parent.parent / "data"  # same place from any folder
CACHE_DIR = DATA_DIR / "orbits"
CATALOGUE_DIR = DATA_DIR / "catalogue"
PREVIEW_DIR = DATA_DIR / "previews"
TARGET_DIR = DATA_DIR / "targets"
PLAN_DIR = DATA_DIR / "plans"
PLANS_MAX_AGE_S = 12 * 3600  # ESA posts new plans every few days; twice a day catches last-minute changes
PLANS_RETRY_S = 3600  # after a failed request to ESA, leave it alone for an hour and use what is saved
STATIONS_MAX_AGE_S = 24 * 3600  # the station list changes a few times a year
AIRCRAFT_MAX_AGE_S = 300  # adsb.lol has a small daily budget, shared with any other tool on this computer
ADSB_RETRY_S = 3600  # after a failed adsb.lol request, leave it alone for an hour so retries don't spend the budget
MAX_RADIUS_NM = 250  # adsb.lol's limit for /v2/point
CATALOGUE_MAX_AGE_S = 3600  # new pictures appear within hours, so an hour-old answer is fresh enough
ODATA_PAGE = 1000  # the catalogue's largest page; it refuses to skip past 10 000
# Rough Baltic box: positions outside it are treated as bad, so one stray ship can't blow up the search area.
BALTIC = (53.0, 67.0, 9.0, 35.0)  # lat min, lat max, lon min, lon max
NETWORK_ERRORS = (OSError, http.client.HTTPException)  # OSError covers URLError, timeouts and resets


class RateLimited(Exception):
    """The server answered 429: slow down."""


def get_json(url, headers=None, timeout=60, body=None):
    """GET a JSON answer, or POST `body` as JSON when given."""
    headers = {"User-Agent": APP, **(headers or {})}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read()
            if response.headers.get("Content-Encoding") == "gzip":
                body = gzip.decompress(body)
    except urllib.error.HTTPError as err:
        if err.code == 429:
            raise RateLimited(f"{url} says too many requests; wait and try later") from err
        raise
    return json.loads(body)


def older_than(path, seconds):
    return not path.exists() or time.time() - path.stat().st_mtime > seconds


def orbits(cache_dir=CACHE_DIR, names=CELESTRAK_NAMES):
    """Orbit records (CelesTrak OMM JSON) from each name search in `names`, downloaded at most once per 2 h.

    CelesTrak firewalls IPs that keep hitting errors, so after one failed download nothing more is
    asked this run, and a `celestrak.failed` marker stops any run from asking again for 2 h. An older saved
    copy is used meanwhile, with a warning.
    """
    records = []
    cache_dir.mkdir(parents=True, exist_ok=True)
    failed = cache_dir / "celestrak.failed"
    gave_up = not older_than(failed, ORBIT_MAX_AGE_S)
    for name in names:
        path = cache_dir / f"{name}.json"
        if not gave_up and older_than(path, ORBIT_MAX_AGE_S):
            try:
                data = get_json(CELESTRAK_URL.format(name=urllib.parse.quote(name)))
                if not isinstance(data, list) or not data:
                    raise ValueError(f"CelesTrak sent no orbits for {name}")
                tmp = path.with_suffix(".part")
                tmp.write_text(json.dumps(data), encoding="utf-8")
                tmp.replace(path)
                failed.unlink(missing_ok=True)
            except (*NETWORK_ERRORS, ValueError, RateLimited) as err:
                failed.write_text(f"{err}", encoding="utf-8")
                gave_up = True
                if path.exists():
                    print(f"warning: {name} orbits not refreshed ({err}); using the saved copy", file=sys.stderr)
        if not path.exists():
            why = failed.read_text(encoding="utf-8") if failed.exists() else "an earlier download failed"
            raise ValueError(f"no saved orbits for {name} and CelesTrak is not asked again for 2 h ({why})")
        records += json.loads(path.read_text(encoding="utf-8"))
    return records


def ships(box=BALTIC):
    """Live ship positions inside `box` from Digitraffic (CC BY 4.0, Fintraffic), which covers the Baltic."""
    data = get_json(DIGITRAFFIC_URL, {"Digitraffic-User": APP, "Accept-Encoding": "gzip"})
    features = data.get("features") if isinstance(data, dict) else None
    if not isinstance(features, list):
        raise ValueError("Digitraffic answer has no ship list")
    out = []
    for f in features:
        try:
            p = f["properties"]
            mmsi, stamp = p["mmsi"], p["timestampExternal"] / 1000
            lon, lat = (float(x) if x is not None else math.nan for x in f["geometry"]["coordinates"][:2])
        except (KeyError, TypeError, ValueError) as err:
            raise ValueError(f"Digitraffic sent a ship record in an unexpected shape: {err!r}") from err
        # Skips AIS "no position" (91/181), blanks, and strays outside the box (NaN fails every test).
        if box[0] <= lat <= box[1] and box[2] <= lon <= box[3]:
            out.append({"mmsi": mmsi, "lat": lat, "lon": lon, "sog": p.get("sog"), "cog": p.get("cog"), "time": stamp,
                        "kind": "ship"})
    return out


def _cached(path, max_age_s, download):
    """Text saved at path if younger than max_age_s, else download() saved there first (whole, never half)."""
    if older_than(path, max_age_s):
        text = download()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".part")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)
    return path.read_text(encoding="utf-8")


def _get_text(url, encoding="utf-8"):
    request = urllib.request.Request(url, headers={"User-Agent": APP})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read().decode(encoding)


def acquisition_plans(codes, cache_dir=PLAN_DIR):
    """The newest ESA acquisition plan (KML text) for each Sentinel-1 satellite code, e.g. {"s1c": text}.

    The list of plans is asked at most twice a day, and each plan file (a few MB, never changed once posted)
    only once. After a failure ESA is left alone for an hour (`plans.failed`) and the saved copies are used.
    Old plan files are deleted once a newer list names their replacements.
    """
    cache_dir.mkdir(parents=True, exist_ok=True)
    failed = cache_dir / "plans.failed"
    pattern = r"/documents/d/sentinel/(s1[a-z]_mp_user_\d{8}t\d{6}_\d{8}t\d{6})"

    def listing():
        text = _get_text(PLANS_URL)
        if not re.search(pattern, text):  # a redesign or an error page: don't save it over a good list
            raise ValueError("ESA's acquisition plan page lists no plan files")
        return text

    def saved_or_download(path, max_age, download):
        if not older_than(path, max_age):
            return path.read_text(encoding="utf-8")
        if older_than(failed, PLANS_RETRY_S):
            try:
                text = _cached(path, max_age, download)
                failed.unlink(missing_ok=True)
                return text
            except (*NETWORK_ERRORS, ValueError) as err:
                failed.write_text(str(err), encoding="utf-8")
                why = err
        else:
            why = f"it failed less than an hour ago: {failed.read_text(encoding='utf-8')}"
        if not path.exists():
            raise ValueError(f"no saved copy of {path.name} and ESA can't be asked now ({why})")
        print(f"warning: {path.name} not refreshed from ESA ({why}); using the saved copy", file=sys.stderr)
        return path.read_text(encoding="utf-8")

    names = set(re.findall(pattern, saved_or_download(cache_dir / "plans.html", PLANS_MAX_AGE_S, listing)))
    newest = {code: max(n for n in names if n.startswith(code + "_")) for code in codes
              if any(n.startswith(code + "_") for n in names)}  # names sort by start time
    out = {code: saved_or_download(cache_dir / f"{name}.kml", 30 * 86400,
                                   lambda name=name: _get_text(PLAN_FILE_URL.format(name=name), "iso-8859-1"))
           for code, name in newest.items()}
    for old in cache_dir.glob("*.kml"):
        if old.stem not in newest.values():
            old.unlink()
    return out


def stations(box, cache_dir=TARGET_DIR):
    """NOAA NDBC stations (buoys, coastal stations, rigs) inside box, from the public list of active stations."""
    path = cache_dir / "ndbc_stations.xml"
    try:
        text = _cached(path, STATIONS_MAX_AGE_S, lambda: _get_text(NDBC_URL))
    except NETWORK_ERRORS as err:
        if not path.exists():
            raise
        print(f"warning: NOAA's station list not refreshed ({err}); using the saved copy", file=sys.stderr)
        text = path.read_text(encoding="utf-8")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as err:
        raise ValueError(f"NOAA's station list is not readable XML: {err}") from err
    out = []
    for s in root.iter("station"):
        try:
            lat, lon = float(s.get("lat")), float(s.get("lon"))
        except (TypeError, ValueError):
            continue  # a station without a usable position can't be drawn
        if box[0] <= lat <= box[1] and box[2] <= lon <= box[3]:
            out.append({"mmsi": s.get("id"), "lat": lat, "lon": lon, "sog": None, "time": time.time(),
                        "kind": "buoy", "name": f"{s.get('name', '')} ({s.get('type', 'station')})".strip()})
    return out


def aircraft(box, cache_dir=TARGET_DIR):
    """Live aircraft inside box from adsb.lol (open data, ODbL), asked about a circle around the box's centre."""
    lat0, lat1, lon0, lon1 = box
    # the centre goes out to adsb.lol: round it to 0.1 degree (about 11 km), so a typed point is never sent exactly
    lat, lon = round((lat0 + lat1) / 2, 1), round((lon0 + lon1) / 2, 1)
    corner_km = ((lat1 - lat0) / 2 * 111.32) ** 2 + ((lon1 - lon0) / 2 * 111.32 * math.cos(math.radians(lat))) ** 2
    radius = max(1, min(MAX_RADIUS_NM, math.ceil(corner_km ** 0.5 / 1.852) + 5))  # +5 nm covers the rounding (up to ~4.3 nm)
    url = ADSB_URL.format(lat=lat, lon=lon, radius=radius)
    cache_dir.mkdir(parents=True, exist_ok=True)
    for old in cache_dir.glob("aircraft_*.json"):
        if older_than(old, 24 * 3600):
            old.unlink()  # one file per area adds up; a day-old answer is never reused
    path, failed = cache_dir / f"aircraft_{lat:.1f}_{lon:.1f}_{radius}.json", cache_dir / "adsb.failed"
    if older_than(path, AIRCRAFT_MAX_AGE_S) and not older_than(failed, ADSB_RETRY_S):
        raise RateLimited(f"adsb.lol failed less than an hour ago ({failed.read_text(encoding='utf-8')}); "
                          "not asked again yet")
    try:
        data = json.loads(_cached(path, AIRCRAFT_MAX_AGE_S, lambda: json.dumps(get_json(url))))
    except (*NETWORK_ERRORS, ValueError, RateLimited) as err:
        failed.write_text(str(err), encoding="utf-8")
        raise
    failed.unlink(missing_ok=True)
    if not isinstance(data, dict) or not isinstance(data.get("ac"), list):
        raise ValueError("adsb.lol answer has no aircraft list")
    now = data.get("now", time.time() * 1000) / 1000
    out = []
    for a in data["ac"]:
        lat_a, lon_a = a.get("lat"), a.get("lon")
        if isinstance(lat_a, (int, float)) and isinstance(lon_a, (int, float)) and a.get("hex") \
                and box[0] <= lat_a <= box[1] and box[2] <= lon_a <= box[3]:
            out.append({"mmsi": a["hex"], "lat": lat_a, "lon": lon_a, "sog": a.get("gs"),
                        "time": now - (a.get("seen_pos") or 0), "kind": "plane",
                        "name": (a.get("flight") or "").strip() or None})
    return out


def catalogue(family, box, start, end, cache_dir=CATALOGUE_DIR):
    """Raw catalogue records of real pictures of `family` touching `box` (lat min, lat max, lon min, lon max)
    taken between start and end: Copernicus Data Space for Sentinel, Earth Search for Landsat, NASA CMR for
    MODIS and VIIRS.

    Both are free and keyless. The same question is answered from a saved copy for an hour.
    """
    cache_dir.mkdir(parents=True, exist_ok=True)
    for old in cache_dir.glob("*.json"):
        if older_than(old, 24 * 3600):
            old.unlink()  # one file per hour and area adds up; a day-old answer is never reused
    key = "_".join([family.replace(" ", ""), *(f"{x:g}" for x in box), f"{start:%Y%m%dT%H%M}", f"{end:%Y%m%dT%H%M}"])
    path = cache_dir / f"{key}.json"
    if not older_than(path, CATALOGUE_MAX_AGE_S):
        return json.loads(path.read_text(encoding="utf-8"))
    if family in CMR_COLLECTIONS:
        records = [r for name in CMR_COLLECTIONS[family] for r in _cmr(name, box, start, end)]
    elif family == "LANDSAT":
        records = _landsat(box, start, end)
    else:
        records = _sentinel(family, box, start, end)
    tmp = path.with_suffix(".part")
    tmp.write_text(json.dumps(records), encoding="utf-8")
    tmp.replace(path)
    return records


def _sentinel(collection, box, start, end):
    lat0, lat1, lon0, lon1 = box
    ring = f"{lon0} {lat0},{lon1} {lat0},{lon1} {lat1},{lon0} {lat1},{lon0} {lat0}"
    when = "%Y-%m-%dT%H:%M:%S.000Z"
    query = (f"Collection/Name eq '{collection}' and OData.CSC.Intersects(area=geography'SRID=4326;POLYGON(({ring}))')"
             f" and ContentDate/Start gt {start:{when}} and ContentDate/Start lt {end:{when}}"
             " and not contains(Name,'_COG')")  # _COG files are copies of the GRD pictures
    records = []
    for skip in range(0, 10000, ODATA_PAGE):
        params = {"$filter": query, "$expand": "Assets", "$orderby": "ContentDate/Start",
                  "$top": ODATA_PAGE, "$skip": skip}
        page = get_json(f"{ODATA_URL}?{urllib.parse.urlencode(params, quote_via=urllib.parse.quote)}",
                        {"Accept-Encoding": "gzip"})
        if not isinstance(page, dict) or not isinstance(page.get("value"), list):
            raise ValueError("the Copernicus catalogue sent an answer in an unexpected shape")
        records += page["value"]
        if len(page["value"]) < ODATA_PAGE:
            return records
    raise ValueError("over 10 000 catalogue products: ask about a shorter time")


def _landsat(box, start, end):
    lat0, lat1, lon0, lon1 = box
    body = {"collections": ["landsat-c2-l2"], "bbox": [lon0, lat0, lon1, lat1], "limit": 100,
            "datetime": f"{start:%Y-%m-%dT%H:%M:%SZ}/{end:%Y-%m-%dT%H:%M:%SZ}"}
    url, records = STAC_URL, []
    for _ in range(20):  # at most 2000 scenes: far more than any Baltic question needs
        page = get_json(url, {"Accept-Encoding": "gzip"}, body=body)
        if not isinstance(page, dict) or not isinstance(page.get("features"), list):
            raise ValueError("Earth Search sent an answer in an unexpected shape")
        records += page["features"]
        nxt = next((link for link in page.get("links", []) if link.get("rel") == "next"), None)
        if not nxt or not page["features"]:
            return records
        url, body = nxt["href"], nxt.get("body") if nxt.get("method", "GET") == "POST" else None
    raise ValueError("too many Landsat scenes: ask about a shorter time")


def _cmr(short_name, box, start, end):
    lat0, lat1, lon0, lon1 = box
    params = {"short_name": short_name, "bounding_box": f"{lon0},{lat0},{lon1},{lat1}", "page_size": CMR_PAGE,
              "temporal": f"{start:%Y-%m-%dT%H:%M:%SZ},{end:%Y-%m-%dT%H:%M:%SZ}", "sort_key": "start_date"}
    page = get_json(f"{CMR_URL}?{urllib.parse.urlencode(params)}", {"Accept-Encoding": "gzip"})
    entries = page.get("feed", {}).get("entry") if isinstance(page, dict) else None
    if not isinstance(entries, list):
        raise ValueError("NASA CMR sent an answer in an unexpected shape")
    if len(entries) >= CMR_PAGE:
        raise ValueError("over 2000 NASA pictures: ask about a shorter time or a smaller area")
    return entries


def save_preview(url, stem):
    """Download one quicklook (no login needed) to `stem` + .jpg or .png, unless it is already saved."""
    for ext in (".jpg", ".png"):
        if stem.with_name(stem.name + ext).exists():
            return stem.with_name(stem.name + ext)
    request = urllib.request.Request(url, headers={"User-Agent": APP})
    with urllib.request.urlopen(request, timeout=60) as response:
        body = response.read()
    # Served as octet-stream, so the first bytes say what it is: radar quicklooks are PNG, camera ones JPEG.
    ext = ".jpg" if body.startswith(b"\xff\xd8\xff") else ".png" if body.startswith(b"\x89PNG") else None
    if ext is None:
        raise ValueError(f"{url} sent something that is not a JPEG or PNG picture (a sign-in page?)")
    path = stem.with_name(stem.name + ext)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    return path
