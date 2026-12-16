"""Offline tests for the map (no network): strip outlines, the demo build, and safe embedding."""
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from orbital_shadow import catalogue, geo, webmap
from orbital_shadow.satellites import S1, S2, SATELLITES

NOON = datetime(2026, 3, 20, 12, tzinfo=timezone.utc)
NO_NETWORK = mock.patch("urllib.request.urlopen", side_effect=AssertionError("the map must not use the internet"))


def northbound(when):
    """A fake satellite flying straight north along longitude 20, at the equator at noon."""
    return 0.063 * (when - NOON).total_seconds(), 20.0


class Geometry(unittest.TestCase):
    def test_bearing_and_destination(self):
        self.assertAlmostEqual(geo.bearing(0, 0, 1, 0), 0, places=6)
        self.assertAlmostEqual(geo.bearing(0, 0, 0, 1), 90, places=6)
        lat, lon = geo.destination(0, 0, 90, 111.19)
        self.assertAlmostEqual(lat, 0, delta=0.01)
        self.assertAlmostEqual(lon, 1, delta=0.01)
        lat, lon = geo.destination(0, 0, 90, -111.19)  # negative distance goes the other way
        self.assertAlmostEqual(lon, -1, delta=0.01)

    def test_radar_strip_sits_right_of_the_path(self):
        outline = webmap.strip(S1, northbound, NOON)
        km_east = [geo.km_between(geo.unit(0, 20), geo.unit(0, lon)) for lat, lon in outline if abs(lat) < 0.05]
        self.assertTrue(all(lon > 20 for _, lon in outline))  # northbound: right = east
        self.assertAlmostEqual(min(km_east), S1.near_km, delta=3)
        self.assertAlmostEqual(max(km_east), S1.far_km, delta=3)

    def test_camera_strip_is_centered(self):
        lons = [lon for lat, lon in webmap.strip(S2, northbound, NOON) if abs(lat) < 0.05]
        self.assertAlmostEqual(min(lons) - 20, -(max(lons) - 20), delta=0.01)


class Demo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snap = json.loads((webmap.WEB_DIR / webmap.SNAPSHOT_FILE).read_text(encoding="utf-8"))
        with NO_NETWORK:
            cls.data = webmap.from_snapshot(cls.snap)

    def test_demo_has_real_pictures_and_upcoming_strips(self):
        statuses = {p["status"] for p in self.data["passes"]}
        self.assertIn("imaged", statuses)
        self.assertTrue(any(p["when"] == "next" for p in self.data["passes"]))
        self.assertIn("Demo", self.data["notice"])
        imaged = next(p for p in self.data["passes"] if p["status"] == "imaged")
        self.assertTrue(imaged["pictures"] and imaged["pictures"][0]["outline"])

    def test_ships_point_at_the_right_passes(self):
        passes = self.data["passes"]
        for ship_id, lat, lon, _, in_pic, in_strip, *_ in self.data["ships"]:
            for n in in_pic:
                self.assertEqual(passes[n]["when"], "past")
                self.assertTrue(any(catalogue.inside(lat, lon, {"type": "Polygon", "coordinates": [[[x, y] for y, x in
                                    pic["outline"]]]}) for pic in passes[n]["pictures"]), ship_id)
            self.assertTrue(set(in_pic) <= set(in_strip))

    def test_demo_uses_made_up_ship_numbers(self):
        self.assertEqual([s[0] for s in self.data["ships"]][:3], [1, 2, 3])

    def test_snapshot_keeps_what_the_catalogue_reader_needs(self):
        for family, rows in self.snap["catalogue"].items():
            self.assertTrue(catalogue.products(family, rows, SATELLITES))
        self.assertEqual({r["OBJECT_NAME"] for r in self.snap["orbits"]}, set(SATELLITES))

    def test_write_demo_map_offline(self):
        with tempfile.TemporaryDirectory() as tmp, NO_NETWORK:
            out = webmap.write_map(data_dir=Path(tmp), demo=True)
            html = out.read_text(encoding="utf-8")
        self.assertEqual(out.name, "demo_map.html")
        self.assertNotIn("/*DATA*/null", html)
        self.assertNotIn("/*LAND*/null", html)


class Commercial(unittest.TestCase):
    def test_reach_strips_are_upcoming_potential_and_never_counted(self):
        snap = json.loads((webmap.WEB_DIR / webmap.SNAPSHOT_FILE).read_text(encoding="utf-8"))
        now = catalogue.parse_time(snap["now"])
        ships = [{"mmsi": n, "lat": lat, "lon": lon, "sog": sog, "time": 0} for n, lat, lon, sog in snap["ships"]]
        fake = {**next(r for r in snap["orbits"] if r["OBJECT_NAME"] == "SENTINEL-1C"), "OBJECT_NAME": "ICEYE-TEST"}
        with NO_NETWORK, mock.patch("sys.stderr"):
            plain = webmap.build(ships, snap["orbits"], snap["catalogue"], now)
            data = webmap.build(ships, snap["orbits"], snap["catalogue"], now, commercial_records=[fake])
        reach = [p for p in data["passes"] if p["sat"] == "ICEYE-TEST"]
        self.assertTrue(reach)
        self.assertEqual({(p["kind"], p["status"], p["when"]) for p in reach}, {("reach", "reach", "next")})
        self.assertTrue(all("pictures" not in p for p in reach))
        self.assertEqual(data["passes"][:len(plain["passes"])], plain["passes"])  # the free passes are unchanged
        self.assertEqual([s[4] for s in data["ships"]], [s[4] for s in plain["ships"]])  # no picture claimed
        first = len(plain["passes"])
        self.assertTrue(any(n >= first for s in data["ships"] for n in s[5]))  # ships know which reach strips cover them


class Embedding(unittest.TestCase):
    def test_data_cannot_close_the_script_tag(self):
        html = webmap.render({"name": "</script><script>alert(1)</script>"}, [], "/*DATA*/null /*LAND*/null")
        self.assertNotIn("</script>", html)

    def test_template_markers_are_required(self):
        with self.assertRaises(ValueError):
            webmap.render({}, [], "no markers here")


if __name__ == "__main__":
    unittest.main()
