"""Offline self-tests (no network). Run: .venv\\Scripts\\python.exe -m unittest discover tests"""
import json
import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from math import cos, sin
from pathlib import Path
from unittest import mock

from orbital_shadow import fetch, geo, passes, report
from orbital_shadow.geo import gmst, sun_elevation, teme_to_latlon
from orbital_shadow.satellites import LANDSAT, S1, S2, SATELLITES, ground_offset_km

NOON = datetime(2026, 3, 20, 12, tzinfo=timezone.utc)
# A real Sentinel-2B orbit record (CelesTrak OMM JSON, public).
S2B = {"OBJECT_NAME": "SENTINEL-2B", "OBJECT_ID": "2017-013A", "EPOCH": "2026-12-15T21:15:37.353600",
       "MEAN_MOTION": 14.30821053, "ECCENTRICITY": 0.0001153, "INCLINATION": 98.568, "RA_OF_ASC_NODE": 62.0696,
       "ARG_OF_PERICENTER": 92.661, "MEAN_ANOMALY": 267.4705, "EPHEMERIS_TYPE": 0, "CLASSIFICATION_TYPE": "U",
       "NORAD_CAT_ID": 42063, "ELEMENT_SET_NO": 999, "REV_AT_EPOCH": 51062, "BSTAR": 3.342058e-05,
       "MEAN_MOTION_DOT": 4.4e-07, "MEAN_MOTION_DDOT": 0}


def ship(mmsi, lat, lon):
    return {"mmsi": mmsi, "lat": lat, "lon": lon, "sog": 0.0, "time": NOON.timestamp()}


def northbound(start):
    """A fake satellite flying straight north along longitude 0 at about 7 km/s, crossing the equator 4 min in."""
    return lambda when: (-15 + 0.063 * (when - start).total_seconds(), 0.0)


class Geometry(unittest.TestCase):
    def test_radar_strip_edges(self):
        self.assertAlmostEqual(S1.near_km, 213, delta=5)  # EW mode's near edge
        self.assertAlmostEqual(S1.far_km, 637, delta=5)
        self.assertAlmostEqual(ground_offset_km(29.1, 693), 342, delta=5)  # IW near edge
        self.assertAlmostEqual(ground_offset_km(0, 693), 0)
        self.assertNotIn("SENTINEL-1A", SATELLITES)  # took no Baltic images in the 30-day check

    def test_ground_point_under_satellite(self):
        g = gmst(NOON)
        lat, lon = teme_to_latlon((7000 * cos(g), 7000 * sin(g), 0), NOON)
        self.assertAlmostEqual(lat, 0, places=6)
        self.assertAlmostEqual(lon, 0, places=6)
        self.assertAlmostEqual(teme_to_latlon((0, 0, 7000), NOON)[0], 90, places=6)

    def test_sun_elevation(self):
        solstice_noon = datetime(2026, 6, 21, 12, tzinfo=timezone.utc)
        self.assertGreater(sun_elevation(23.44, 0, solstice_noon), 88)
        self.assertLess(sun_elevation(23.44, 0, solstice_noon + timedelta(hours=12)), -40)

    def test_real_orbit_loads_and_stays_in_range(self):
        sats = passes.load([S2B, {"OBJECT_NAME": "SOMETHING ELSE"}], SATELLITES)
        self.assertEqual(list(sats), ["SENTINEL-2B"])
        at = passes.subpoint_of(sats["SENTINEL-2B"])
        lats = [at(datetime(2026, 12, 16, tzinfo=timezone.utc) + timedelta(minutes=m))[0] for m in range(0, 101, 5)]
        self.assertLessEqual(max(abs(x) for x in lats), 81.5)  # a 98.6-degree orbit never goes past 81.4
        self.assertGreater(max(lats) - min(lats), 100)  # and it really moves pole to pole


class Coverage(unittest.TestCase):
    SHIPS = [ship(1, 0, 1), ship(2, 0, 4), ship(3, 0, -4), ship(4, 0, 7)]  # 111 km E, 445 km E, 445 km W, 778 km E

    def covered(self, sat, start):
        found = passes.find_passes("TEST", sat, northbound(start), self.SHIPS, start, 0.1)
        return found, {s["mmsi"] for p in found for s, _, _ in p.ships}

    def test_radar_sees_only_its_right_side_strip(self):
        found, mmsis = self.covered(S1, NOON)
        self.assertEqual(mmsis, {2})  # northbound, right = east; 445 km sits inside 342-617 km
        _, when, sideways = found[0].ships[0]
        self.assertAlmostEqual(sideways, 445, delta=5)
        self.assertAlmostEqual((when - NOON).total_seconds(), 15 / 0.063, delta=2)

    def test_optical_strip_is_centered_and_needs_daylight(self):
        self.assertEqual(self.covered(S2, NOON)[1], {1})
        self.assertEqual(self.covered(LANDSAT, NOON)[1], set())  # 111 km is outside Landsat's 92.5 km half-strip
        found, mmsis = self.covered(S2, NOON + timedelta(hours=12))  # midnight
        self.assertEqual(mmsis, set())
        self.assertEqual(found[0].dark, 1)

    def test_radar_works_at_night(self):
        self.assertEqual(self.covered(S1, NOON + timedelta(hours=12))[1], {2})

    def test_pass_already_gone_at_start_is_not_counted(self):
        # The satellite is already 2 degrees north of the ships when we start looking, so their
        # closest moment was before the window; measuring at the edge would wrongly put ship 1 inside.
        track = northbound(NOON - timedelta(seconds=17 / 0.063))
        found = passes.find_passes("TEST", S1, track, self.SHIPS, NOON, 0.1)
        self.assertEqual({s["mmsi"] for p in found for s, _, _ in p.ships}, set())

    def test_logged_position_decides_who_was_under_the_strip(self):
        # Ship 9 is 1500 km away now, but the ship log puts it 445 km east of the path while the satellite flew
        # over, then sailing off east: only the logged position may count, and the log may widen the search.
        sailor = ship(9, 5, 14)
        where = lambda s, when: (0.0, 4.0 + (when - NOON).total_seconds() / 36000) if s["mmsi"] == 9 else None
        start, extra = NOON, [passes.unit(0.0, 4.0)]
        without = passes.find_passes("TEST", S1, northbound(start), [sailor], start, 0.1, extra=extra)
        self.assertEqual([p.ships for p in without if p.ships], [])
        found = passes.find_passes("TEST", S1, northbound(start), [sailor], start, 0.1, where, extra)
        (who, when, sideways), = found[0].ships
        self.assertEqual(who["mmsi"], 9)
        self.assertAlmostEqual(sideways, 445, delta=10)
        self.assertAlmostEqual((when - NOON).total_seconds(), 15 / 0.063, delta=3)

    def test_moving_ship_is_carried_along_its_course_for_a_few_hours(self):
        start = datetime(2026, 12, 16, tzinfo=timezone.utc)
        mover = {"mmsi": 1, "lat": 0.0, "lon": 4.0, "sog": 10.0, "cog": 90.0, "time": start.timestamp(), "kind": "ship"}
        lat, lon = report.ahead(mover, start + timedelta(hours=1))
        self.assertAlmostEqual(lat, 0.0, places=6)
        self.assertAlmostEqual(lon, 4.0 + 18.52 / (geo.EARTH_KM * 3.14159265 / 180), places=3)  # 10 kn = 18.52 km/h
        self.assertEqual(report.ahead(mover, start + timedelta(hours=10)), report.ahead(mover, start + timedelta(hours=3)))
        for unknown in ({"sog": 102.3}, {"cog": 360.0}, {"sog": 0.2}, {"cog": None}, {"kind": "buoy"}):
            self.assertIsNone(report.ahead({**mover, **unknown}, start + timedelta(hours=1)))

    def test_camera_needs_its_minimum_sun(self):
        picky = S2._replace(min_sun_deg=95)  # the sun is never this high
        found, mmsis = self.covered(picky, NOON)
        self.assertEqual((mmsis, found[0].dark), (set(), 1))


class Feeds(unittest.TestCase):
    def test_ships_skips_no_position_and_keeps_fields(self):
        answer = {"features": [
            {"geometry": {"coordinates": [24.9, 60.1]}, "properties": {"mmsi": 1, "sog": 3.2, "cog": 90.5, "timestampExternal": 1000}},
            {"geometry": {"coordinates": [181, 91]}, "properties": {"mmsi": 2, "sog": 0, "timestampExternal": 1000}},
        ]}
        with mock.patch.object(fetch, "get_json", return_value=answer) as get:
            self.assertEqual(fetch.ships(), [{"mmsi": 1, "lat": 60.1, "lon": 24.9, "sog": 3.2, "cog": 90.5, "time": 1.0, "kind": "ship"}])
        self.assertNotIn("@", get.call_args.args[1]["Digitraffic-User"])  # an app name, never a person

    def test_bad_ship_answer_is_an_error(self):
        for answer in ({"oops": 1}, {"features": [{"geometry": None, "properties": {}}]}):
            with mock.patch.object(fetch, "get_json", return_value=answer):
                with self.assertRaises(ValueError):
                    fetch.ships()

    def test_bad_orbit_record_is_an_error(self):
        with self.assertRaises(ValueError):
            passes.load([{"OBJECT_NAME": "SENTINEL-2B"}], SATELLITES)

    def test_fresh_orbits_are_not_downloaded_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in fetch.CELESTRAK_NAMES:
                (Path(tmp) / f"{name}.json").write_text(json.dumps([S2B]))
            with mock.patch.object(fetch, "get_json", side_effect=AssertionError("downloaded")):
                self.assertEqual(len(fetch.orbits(Path(tmp))), len(fetch.CELESTRAK_NAMES))

    def test_failed_refresh_uses_old_copy_without_retrying(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in fetch.CELESTRAK_NAMES:
                path = Path(tmp) / f"{name}.json"
                path.write_text(json.dumps([S2B]))
                old = time.time() - 3 * 3600
                os.utime(path, (old, old))
            with mock.patch.object(fetch, "get_json", side_effect=fetch.RateLimited("429")) as get, \
                    mock.patch("sys.stderr"):
                self.assertEqual(len(fetch.orbits(Path(tmp))), len(fetch.CELESTRAK_NAMES))
                self.assertEqual(get.call_count, 1)  # first failure: nothing more is asked this run
                fetch.orbits(Path(tmp))
                self.assertEqual(get.call_count, 1)  # and the next run waits 2 h before asking again

    def test_bad_coordinates_and_strays_are_skipped(self):
        def rec(mmsi, lon, lat):
            return {"geometry": {"coordinates": [lon, lat]}, "properties": {"mmsi": mmsi, "timestampExternal": 0}}
        answer = {"features": [rec(1, None, 60), rec(2, -70.0, 40.0), rec(3, float("nan"), 60), rec(4, 20.0, 58.0)]}
        with mock.patch.object(fetch, "get_json", return_value=answer):
            self.assertEqual([s["mmsi"] for s in fetch.ships()], [4])

    def test_no_copy_and_failed_download_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(fetch, "get_json", side_effect=ValueError("403")):
            with self.assertRaises(ValueError):
                fetch.orbits(Path(tmp))


if __name__ == "__main__":
    unittest.main()
