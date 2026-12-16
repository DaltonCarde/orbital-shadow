"""Offline tests for the map (no network): strip outlines, world tracks, the demo bundle, and safe embedding."""
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from orbital_shadow import catalogue, geo, regions, webmap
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
            cls.bundle = webmap.from_snapshot(cls.snap)
        cls.data = cls.bundle["regions"]["baltic"]

    def test_upcoming_radar_passes_say_whether_esa_plans_a_picture(self):
        upcoming = [p for r in self.bundle["regions"].values() for p in r["passes"] if p["when"] == "next"]
        planned = [p for p in upcoming if p["status"] in ("planned", "unplanned")]
        self.assertTrue(planned)
        self.assertTrue(all(p["sat"].startswith("SENTINEL-1") and p["planned"] <= p["in_strip"] for p in planned))
        self.assertTrue(any(p["status"] == "planned" and p["planned"] > 0 for p in planned))
        self.assertFalse(self.data["ahead"])  # the snapshot keeps no courses, so no ship was moved ahead

    def test_bundle_holds_world_and_every_demo_region(self):
        self.assertEqual(set(self.bundle["regions"]), set(webmap.DEMO_REGIONS))
        self.assertEqual(self.bundle["start"], "baltic")
        self.assertIn("Demo", self.bundle["notice"])
        self.assertEqual({p["key"] for p in self.bundle["presets"]}, set(regions.REGIONS))
        tampa = self.bundle["regions"]["tampa-gulf"]["ships"]
        self.assertTrue(any(s[6] == "plane" for s in tampa) and any(s[6] == "buoy" for s in tampa))

    def test_demo_has_real_pictures_and_upcoming_strips(self):
        statuses = {p["status"] for p in self.data["passes"]}
        self.assertIn("imaged", statuses)
        self.assertTrue(any(p["when"] == "next" for p in self.data["passes"]))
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
        for region in self.snap["regions"].values():
            for family, rows in region["catalogue"].items():
                self.assertTrue(catalogue.products(family, rows, SATELLITES))
        self.assertEqual({r["OBJECT_NAME"] for r in self.snap["orbits"]}, set(SATELLITES))

    def test_write_demo_map_offline(self):
        with tempfile.TemporaryDirectory() as tmp, NO_NETWORK:
            out = webmap.write_map(data_dir=Path(tmp), demo=True)
            html = out.read_text(encoding="utf-8")
        self.assertEqual(out.name, "demo_map.html")
        self.assertNotIn("/*DATA*/null", html)
        self.assertNotIn("/*LAND*/null", html)
        self.assertNotIn("/*STYLE*/", html)
        self.assertNotIn("/*APP*/", html)
        self.assertIn("function showWorld", html)  # the scripts are inside: the page is one offline file


class Commercial(unittest.TestCase):
    def test_reach_strips_are_upcoming_potential_and_never_counted(self):
        snap = json.loads((webmap.WEB_DIR / webmap.SNAPSHOT_FILE).read_text(encoding="utf-8"))
        now = catalogue.parse_time(snap["now"])
        baltic = snap["regions"]["baltic"]
        ships = [{"mmsi": n, "lat": lat, "lon": lon, "sog": sog, "time": 0} for n, lat, lon, sog, *_ in baltic["targets"]]
        fake = {**next(r for r in snap["orbits"] if r["OBJECT_NAME"] == "SENTINEL-1C"), "OBJECT_NAME": "ICEYE-TEST"}
        with NO_NETWORK, mock.patch("sys.stderr"):
            plain = webmap.build(ships, snap["orbits"], baltic["catalogue"], now)
            data = webmap.build(ships, snap["orbits"], baltic["catalogue"], now, commercial_records=[fake])
        reach = [p for p in data["passes"] if p["sat"] == "ICEYE-TEST"]
        self.assertTrue(reach)
        self.assertEqual({(p["kind"], p["status"], p["when"]) for p in reach}, {("reach", "reach", "next")})
        self.assertTrue(all("pictures" not in p for p in reach))
        self.assertEqual(data["passes"][:len(plain["passes"])], plain["passes"])  # the free passes are unchanged
        self.assertEqual([s[4] for s in data["ships"]], [s[4] for s in plain["ships"]])  # no picture claimed
        first = len(plain["passes"])
        self.assertTrue(any(n >= first for s in data["ships"] for n in s[5]))  # ships know which reach strips cover them


class World(unittest.TestCase):
    def test_tracks_follow_the_satellite(self):
        snap = json.loads((webmap.WEB_DIR / webmap.SNAPSHOT_FILE).read_text(encoding="utf-8"))
        now = catalogue.parse_time(snap["now"])
        world = webmap.world_tracks(snap["orbits"], now)
        self.assertEqual(len(world["sats"]), len(SATELLITES))
        self.assertEqual(world["t0"], f"{now - timedelta(hours=1):%Y-%m-%dT%H:%M:%SZ}")
        steps = (webmap.WORLD_BEFORE_S + webmap.WORLD_AFTER_S) // webmap.WORLD_STEP_S + 1
        s1 = next(s for s in world["sats"] if s["name"] == "SENTINEL-1C")
        self.assertEqual(len(s1["track"]), steps)
        self.assertEqual((s1["kind"], s1["side"]), ("radar", "right"))
        for (lat0, lon0), (lat1, lon1) in zip(s1["track"], s1["track"][1:]):
            km = geo.km_between(geo.unit(lat0, lon0), geo.unit(lat1, lon1))
            self.assertTrue(350 < km < 500, km)  # about 7.5 km/s on the ground: a minute is ~440 km

    def test_no_orbits_is_an_error(self):
        with self.assertRaises(ValueError):
            webmap.world_tracks([], NOON)


class History(unittest.TestCase):
    """Ship log replay and AIS silences on the map: a ship we logged before and after a radar picture."""

    def test_replayed_positions_and_silences(self):
        snap = json.loads((webmap.WEB_DIR / webmap.SNAPSHOT_FILE).read_text(encoding="utf-8"))
        now = catalogue.parse_time(snap["now"])
        baltic = snap["regions"]["baltic"]
        with NO_NETWORK, mock.patch("sys.stderr"):
            plain = webmap.from_snapshot(snap)["regions"]["baltic"]
        p = next(p for p in plain["passes"] if p["kind"] == "radar" and p.get("pictures"))
        pic = p["pictures"][0]["outline"]
        lat, lon = sum(x[0] for x in pic) / len(pic), sum(x[1] for x in pic) / len(pic)
        t = catalogue.parse_time(p["t"]).timestamp()
        # moving ship: logged 10 min before and after the picture, then every 10 min, 0.1 degree further east
        # (its position now is 8 degrees east, about 450 km: only the log knows it was under the picture)
        mover = {"mmsi": 1, "lat": lat, "lon": lon + 8, "sog": 6.0, "time": now.timestamp()}
        # quiet ship: last heard 3 h before the picture, while we checked every 10 min until now
        quiet = {"mmsi": 2, "lat": lat, "lon": lon, "sog": 0.0, "time": now.timestamp()}
        polls = [t - 3 * 3600 + k * 600 for k in range(int((now.timestamp() - t + 3 * 3600) // 600) + 1)]
        known = {1: [(t - 600, lat, lon - 0.05), (t + 600, lat, lon + 0.05)] + [(x, lat, lon + 0.1) for x in polls if x > t + 600],
                 2: [(t - 3 * 3600, lat, lon)]}
        with NO_NETWORK, mock.patch("sys.stderr"):
            data = webmap.build([mover, quiet], snap["orbits"], baltic["catalogue"], now, history=(known, polls))
        n = next(n for n, x in enumerate(data["passes"])  # pass times shift a little with where the ships are
                 if x["sat"] == p["sat"] and abs(catalogue.parse_time(x["t"]).timestamp() - t) < 300)
        extra = {s[0]: s[8] for s in data["ships"]}
        self.assertIn(n, next(s for s in data["ships"] if s[0] == 1)[4])  # counted inside the picture it was under
        self.assertAlmostEqual(extra[1]["at"][n][1], lon, delta=0.02)  # between the two fixes, not its latest spot
        trail = extra[1]["track"]
        self.assertLessEqual(len(trail), webmap.TRAIL_POINTS)
        gaps = [a[0] - b[0] for a, b in zip(trail, trail[1:])]  # minutes between trail points
        self.assertLessEqual(max(gaps), 3 * min(gaps) + 20)  # spread along the whole track, no big jump at the end
        self.assertEqual(extra[1]["track"][-1][1:], [round(lat, 4), round(lon + 0.1, 4)])  # ends at the latest fix
        self.assertNotIn("gaps", extra[1])
        gap = extra[2]["gaps"][0]
        self.assertIsNone(gap[1])  # still silent at the last check
        self.assertIn(n, gap[2])  # the radar picture covered it during the silence


class Embedding(unittest.TestCase):
    def test_data_cannot_close_the_script_tag(self):
        html = webmap.render({"name": "</script><script>alert(1)</script>"}, [], "/*DATA*/null /*LAND*/null")
        self.assertNotIn("</script>", html)

    def test_template_markers_are_required(self):
        with self.assertRaises(ValueError):
            webmap.render({}, [], "no markers here")


if __name__ == "__main__":
    unittest.main()
