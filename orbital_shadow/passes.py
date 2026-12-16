"""Which satellite pictures cover which ships, and when. Pure math once orbits are loaded."""
from collections import namedtuple
from datetime import timedelta

from sgp4 import omm
from sgp4.api import Satrec, jday

from orbital_shadow.geo import cross, dot, km_between, sun_elevation, teme_to_latlon, unit

COARSE_S = 60  # first look every minute (~450 km of travel) for when a satellite nears the area
SEARCH_S = 10  # then compare ships with every 10th second, and finish at 1 s (~7 km)

Pass = namedtuple("Pass", "satellite time ships dark")  # ships: [(ship, when, sideways_km)]


def load(records, catalog):
    """sgp4 orbit objects for the satellites in catalog, keyed by name."""
    sats = {}
    for record in records:
        if record.get("OBJECT_NAME") in catalog:
            satrec = Satrec()
            try:
                omm.initialize(satrec, record)
            except (KeyError, TypeError, ValueError) as err:
                raise ValueError(f"bad orbit record for {record['OBJECT_NAME']}: {err!r}") from err
            sats[record["OBJECT_NAME"]] = satrec
    return sats


def subpoint_of(satrec):
    """A function: time -> (lat, lon) of the ground point under the satellite."""

    def at(when):
        jd, fr = jday(when.year, when.month, when.day, when.hour, when.minute, when.second + when.microsecond / 1e6)
        err, r, _ = satrec.sgp4(jd, fr)
        if err:
            raise ValueError(f"orbit math failed (sgp4 error {err})")
        return teme_to_latlon(r, when)

    return at


def area(ships, extra=()):
    """Center (unit vector) and radius (km) of a circle around all ships, and any extra unit vectors."""
    vs = [unit(s["lat"], s["lon"]) for s in ships] + list(extra)
    sx, sy, sz = (sum(v[i] for v in vs) for i in range(3))
    norm = (sx * sx + sy * sy + sz * sz) ** 0.5
    center = (sx / norm, sy / norm, sz / norm)
    return center, max(km_between(center, v) for v in vs)


def windows(subpoint, center, reach_km, start, hours):
    """Time spans when the point under the satellite comes within reach_km of center."""
    out, opened, t, end = [], None, start, start + timedelta(hours=hours)
    while t <= end:
        near = km_between(unit(*subpoint(t)), center) <= reach_km
        if near and opened is None:
            opened = max(start, t - timedelta(seconds=COARSE_S))
        elif not near and opened is not None:
            out.append((opened, t))
            opened = None
        t += timedelta(seconds=COARSE_S)
    if opened is not None:
        out.append((opened, end))
    return out


def covers(sat, sideways_km, on_right):
    if sat.side == "both":
        return sideways_km <= sat.far_km
    return on_right == (sat.side == "right") and sat.near_km <= sideways_km <= sat.far_km


def find_passes(name, sat, subpoint, ships, start, hours, where=None, extra=()):
    """Every pass in the next `hours` whose picture strip covers at least one ship.

    `where(ship, when)` gives a ship's logged position at that moment (or None): the ship is then checked where
    it was as the satellite flew over, not where it is now. `extra` (unit vectors) widens the search area to
    cover those logged positions.
    """
    center, radius = area(ships, extra)
    here = area(ships)[0] if extra else center  # a pass's listed time is over the ships as they are now
    ship_vs = [unit(s["lat"], s["lon"]) for s in ships]
    passes = []
    # +450 km is over a minute of travel, so the 60 s first look can't step over a narrow camera strip.
    for t0, t1 in windows(subpoint, center, radius + sat.far_km + 450, start, hours):
        times = [t0 + timedelta(seconds=i) for i in range(int((t1 - t0).total_seconds()) + 1)]
        track = [unit(*subpoint(t)) for t in times]
        if len(track) < 3:
            continue
        def closest(v):
            rough = max(range(0, len(track), SEARCH_S), key=lambda i: dot(track[i], v))
            lo, hi = max(1, rough - SEARCH_S), min(len(track) - 2, rough + SEARCH_S)
            return max(range(lo, hi + 1), key=lambda j: dot(track[j], v))

        covered, dark = [], 0
        for ship, v in zip(ships, ship_vs):
            i, lat, lon = closest(v), ship["lat"], ship["lon"]
            # The closest moment depends on where the ship was then, and that on the moment: two rounds settle it
            # (a ship moves well under 1 km in the few seconds the second round can still shift).
            for _ in range(2 if where else 0):
                then = where(ship, times[i])
                if then is None or km_between(unit(*then), v) < 1:
                    break
                (lat, lon), v = then, unit(*then)
                i = closest(v)
            if i in (1, len(track) - 2):
                continue  # the closest moment lies outside this window (pass cut off by start or end)
            heading = tuple(a - b for a, b in zip(track[i + 1], track[i - 1]))
            on_right = dot(cross(heading, track[i]), v) > 0
            sideways = km_between(track[i], v)
            if not covers(sat, sideways, on_right):
                continue
            if sat.min_sun_deg > -90 and sun_elevation(lat, lon, times[i]) < sat.min_sun_deg:
                dark += 1  # cameras need enough daylight
                continue
            covered.append((ship, times[i], sideways))
        if covered or dark:
            middle = max(range(len(track)), key=lambda j: dot(track[j], here))
            passes.append(Pass(name, times[middle], covered, dark))
    return passes
