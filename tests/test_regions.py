"""Offline tests for regions and coordinate mode: boxes, command-line checks, targets and coastline cutting."""
import argparse
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from orbital_shadow import fetch, regions, webmap

STATIONS = """<?xml version="1.0" encoding="utf-8"?><stations count="3">
  <station id="42013" lat="27.173" lon="-82.924" name="C10 - WFS Central Buoy" type="buoy" met="y"/>
  <station id="13001" lat="12" lon="-23" name="NE Extension" type="buoy"/>
  <station id="BAD01" lat="" lon="-82.9" name="no position" type="fixed"/>
</stations>"""
AIRCRAFT = {"now": 1797443000000, "ac": [
    {"hex": "a41412", "flight": "DAL578  ", "lat": 27.0, "lon": -83.0, "gs": 426.3, "seen_pos": 2.0},
    {"hex": "abc123", "lat": 40.0, "lon": -83.0},  # outside the box
    {"hex": "def456", "flight": "NOPOS"},  # no position
]}
TAMPA = regions.REGIONS["tampa-gulf"]


def parse(*argv):
    parser = argparse.ArgumentParser()
    regions.add_arguments(parser)
    with mock.patch.object(parser, "error", side_effect=SystemExit):
        return regions.from_args(parser, parser.parse_args(argv))


class Regions(unittest.TestCase):
    def test_box_around_a_point_is_about_150_km_each_way(self):
        lat0, lat1, lon0, lon1 = regions.around(60.0, 25.0).box
        self.assertAlmostEqual(lat1 - lat0, 2 * 150 / 111.32, places=2)
        self.assertAlmostEqual(lon1 - lon0, 2 * (lat1 - lat0), delta=0.01)  # at 60 N a degree of longitude is half as long
        self.assertEqual(regions.centre(regions.around(60.0, 25.0)), (60.0, 25.0))

    def test_points_the_map_cannot_handle_are_refused(self):
        for lat, lon in ((85, 0), (0, 181), (10, 179.5)):
            with self.assertRaises(ValueError):
                regions.around(lat, lon)

    def test_command_line(self):
        self.assertEqual(parse().name, "baltic")
        self.assertEqual(parse("--region", "panama").name, "panama")
        self.assertEqual(parse("--lat", "27.6", "--lon", "-82.8").name, "custom")
        for bad in (["--lat", "27.6"], ["--region", "panama", "--lat", "1", "--lon", "2"], ["--lat", "89", "--lon", "0"]):
            with self.assertRaises(SystemExit):
                parse(*bad)

    def test_presets_are_sane_boxes(self):
        for r in regions.REGIONS.values():
            lat0, lat1, lon0, lon1 = r.box
            self.assertTrue(-80 <= lat0 < lat1 <= 80 and -180 <= lon0 < lon1 <= 180, r.name)

    def test_targets(self):
        with mock.patch("orbital_shadow.fetch.ships", return_value=["ship"]) as ships, \
                mock.patch("orbital_shadow.fetch.stations", return_value=[]):
            self.assertEqual(regions.targets(regions.REGIONS["baltic"], planes=True), ["ship"])  # no aircraft asked
            ships.assert_called_once_with(regions.REGIONS["baltic"].box)
            [point] = regions.targets(regions.REGIONS["panama"])
        self.assertEqual((point["kind"], point["lat"], point["lon"]), ("point", 8.75, -79.5))

    def test_stations_replace_the_centre_and_aircraft_failures_are_survived(self):
        buoy = {"mmsi": "42013", "kind": "buoy"}
        with mock.patch("orbital_shadow.fetch.stations", return_value=[buoy]), \
                mock.patch("orbital_shadow.fetch.aircraft", side_effect=fetch.RateLimited("429")), \
                mock.patch("sys.stderr"):
            self.assertEqual(regions.targets(TAMPA, planes=True), [buoy])


class Feeds(unittest.TestCase):
    def test_stations_inside_the_box(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch("orbital_shadow.fetch._get_text", return_value=STATIONS) as get:
            found = fetch.stations(TAMPA.box, cache_dir=Path(tmp))
            fetch.stations(TAMPA.box, cache_dir=Path(tmp))  # second ask: from the saved copy
        get.assert_called_once()
        self.assertEqual([(s["mmsi"], s["kind"]) for s in found], [("42013", "buoy")])
        self.assertIn("WFS Central Buoy", found[0]["name"])

    def test_unreadable_station_list(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch("orbital_shadow.fetch._get_text", return_value="<html"):
            with self.assertRaises(ValueError):
                fetch.stations(TAMPA.box, cache_dir=Path(tmp))

    def test_saved_station_list_is_used_when_noaa_is_down(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch("orbital_shadow.fetch._get_text", return_value=STATIONS):
                fetch.stations(TAMPA.box, cache_dir=Path(tmp))
            old = time.time() - 2 * fetch.STATIONS_MAX_AGE_S
            os.utime(Path(tmp) / "ndbc_stations.xml", (old, old))
            with mock.patch("orbital_shadow.fetch._get_text", side_effect=OSError("down")), mock.patch("sys.stderr"):
                self.assertEqual(len(fetch.stations(TAMPA.box, cache_dir=Path(tmp))), 1)

    def test_adsb_failure_is_not_retried_for_an_hour(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch("orbital_shadow.fetch.get_json", side_effect=fetch.RateLimited("429")) as get:
                for _ in range(3):
                    with self.assertRaises(fetch.RateLimited):
                        fetch.aircraft(TAMPA.box, cache_dir=Path(tmp))
            get.assert_called_once()
            old = time.time() - fetch.ADSB_RETRY_S - 1
            os.utime(Path(tmp) / "adsb.failed", (old, old))
            with mock.patch("orbital_shadow.fetch.get_json", return_value=AIRCRAFT):
                self.assertEqual(len(fetch.aircraft(TAMPA.box, cache_dir=Path(tmp))), 1)
            self.assertFalse((Path(tmp) / "adsb.failed").exists())

    def test_aircraft_request_rounds_the_centre(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch("orbital_shadow.fetch.get_json", return_value=AIRCRAFT) as get:
            fetch.aircraft((27.123, 28.456, -83.321, -82.012), cache_dir=Path(tmp))
        lat, lon = get.call_args.args[0].split("/point/")[1].split("/")[:2]
        self.assertEqual((lat, lon), ("27.800", "-82.700"))

    def test_aircraft_inside_the_box(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch("orbital_shadow.fetch.get_json", return_value=AIRCRAFT) as get:
            found = fetch.aircraft(TAMPA.box, cache_dir=Path(tmp))
        radius = int(get.call_args.args[0].rsplit("/", 1)[1])
        self.assertTrue(0 < radius <= fetch.MAX_RADIUS_NM)
        self.assertEqual(len(found), 1)
        self.assertEqual((found[0]["name"], found[0]["kind"], found[0]["sog"]), ("DAL578", "plane", 426.3))
        self.assertAlmostEqual(found[0]["time"], 1797443000 - 2.0)

    def test_aircraft_are_drawn_but_never_counted(self):
        snap = json.loads((webmap.WEB_DIR / webmap.SNAPSHOT_FILE).read_text(encoding="utf-8"))
        snap["regions"] = {"baltic": snap["regions"]["baltic"]}
        plain = webmap.from_snapshot(snap)["regions"]["baltic"]
        # an aircraft over every ship: any leak would change a picture, strip or ESA-plan count
        planes = [{"mmsi": f"a{n}", "lat": lat, "lon": lon, "sog": 430.0, "time": 0, "kind": "plane", "name": "DAL578",
                   "cog": 90.0} for n, lat, lon, *_ in snap["regions"]["baltic"]["targets"]]
        with mock.patch("orbital_shadow.webmap.build", wraps=webmap.build) as build:
            webmap.from_snapshot(snap)
        args, kwargs = build.call_args
        with_planes = webmap.build(args[0] + planes, *args[1:], **kwargs)
        self.assertTrue(any(p.get("planned") for p in plain["passes"]))  # ESA plans are part of what is compared
        for key in ("passes", "box", "ahead"):
            self.assertEqual(with_planes[key], plain[key], key)
        self.assertEqual(with_planes["ships"][-1][3:], [430.0, [], [], "plane", "DAL578", None])


class Coastline(unittest.TestCase):
    def test_clip_keeps_only_the_part_inside(self):
        square = [[0, 0], [10, 0], [10, 10], [0, 10]]  # [lon, lat]
        part = webmap.clip(square, (2, 4, 5, 20))  # lat 2-4, lon 5-20
        self.assertEqual(sorted(map(tuple, part)), [(5, 2), (5, 4), (10, 2), (10, 4)])
        self.assertEqual(webmap.clip(square, (20, 30, 20, 30)), [])

    def test_region_coastlines(self):
        baltic = webmap.land_for(regions.REGIONS["baltic"])
        channel = webmap.land_for(regions.REGIONS["english-channel"])
        self.assertGreater(len(baltic), 100)  # the sharp 1:10m file
        self.assertTrue(channel and len(channel) < len(baltic))
        lat0, lat1, lon0, lon1 = regions.REGIONS["english-channel"].box
        points = [p for ring in channel for p in ring]
        self.assertTrue(all(lon0 - 25 <= lon <= lon1 + 25 and lat0 - 15 <= lat <= lat1 + 15 for lon, lat in points))
        self.assertTrue(any(-1 < lon < 1 and 51 < lat < 52 for lon, lat in points))  # southern England is there


if __name__ == "__main__":
    unittest.main()
