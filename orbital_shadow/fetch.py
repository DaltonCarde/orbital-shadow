"""The only module that talks to the internet: CelesTrak orbits and Digitraffic ships."""
import gzip
import http.client
import json
import math
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from orbital_shadow.satellites import CELESTRAK_NAMES

CELESTRAK_URL = "https://celestrak.org/NORAD/elements/gp.php?NAME={name}&FORMAT=json"
DIGITRAFFIC_URL = "https://meri.digitraffic.fi/api/ais/v1/locations"
APP = "orbital-shadow/0.1"  # Digitraffic asks for an app name here, never a person's name or email
ORBIT_MAX_AGE_S = 2 * 3600  # CelesTrak updates every 2 h and blocks IPs that download more often
CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "orbits"  # same place from any folder
# Rough Baltic box: positions outside it are treated as bad, so one stray ship can't blow up the search area.
BALTIC = (53.0, 67.0, 9.0, 35.0)  # lat min, lat max, lon min, lon max
NETWORK_ERRORS = (OSError, http.client.HTTPException)  # OSError covers URLError, timeouts and resets


class RateLimited(Exception):
    """The server answered 429: slow down."""


def get_json(url, headers=None, timeout=60):
    request = urllib.request.Request(url, headers={"User-Agent": APP, **(headers or {})})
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


def orbits(cache_dir=CACHE_DIR):
    """Orbit records (CelesTrak OMM JSON) for every watched satellite, downloaded at most once per 2 h.

    CelesTrak firewalls IPs that keep hitting errors, so after one failed download nothing more is
    asked this run, and a `celestrak.failed` marker stops any run from asking again for 2 h. An older saved
    copy is used meanwhile, with a warning.
    """
    records = []
    cache_dir.mkdir(parents=True, exist_ok=True)
    failed = cache_dir / "celestrak.failed"
    gave_up = not older_than(failed, ORBIT_MAX_AGE_S)
    for name in CELESTRAK_NAMES:
        path = cache_dir / f"{name}.json"
        if not gave_up and older_than(path, ORBIT_MAX_AGE_S):
            try:
                data = get_json(CELESTRAK_URL.format(name=name))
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


def ships():
    """Live ship positions in the Baltic from Digitraffic (CC BY 4.0, Fintraffic)."""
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
        # Skips AIS "no position" (91/181), blanks, and strays outside the Baltic (NaN fails every test).
        if BALTIC[0] <= lat <= BALTIC[1] and BALTIC[2] <= lon <= BALTIC[3]:
            out.append({"mmsi": mmsi, "lat": lat, "lon": lon, "sog": p.get("sog"), "time": stamp})
    return out
