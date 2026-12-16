"""Offline tests for regions and coordinate mode: boxes, command-line checks, targets and coastline cutting."""
import argparse
import unittest
from unittest import mock

from orbital_shadow import regions, webmap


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
        with mock.patch("orbital_shadow.fetch.ships", return_value=["ship"]) as ships:
            self.assertEqual(regions.targets(regions.REGIONS["baltic"]), ["ship"])
            ships.assert_called_once_with(regions.REGIONS["baltic"].box)
            [point] = regions.targets(regions.REGIONS["panama"])
        self.assertEqual((point["kind"], point["lat"], point["lon"]), ("point", 8.75, -79.5))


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
