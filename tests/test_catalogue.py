"""Offline tests for Phase 2 (no network): reading catalogue answers, matching passes, outlines, caching.

The samples in tests/samples are small cuts of real answers from the Copernicus catalogue, Earth Search and
NASA CMR (cmr.json also has a made-up duplicate, a box-shaped Aqua file and an unwatched Suomi NPP file).
"""
import io
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from urllib.parse import unquote

from orbital_shadow import catalogue, fetch, report, validate
from orbital_shadow.passes import Pass
from orbital_shadow.satellites import SATELLITES

SAMPLES = Path(__file__).parent / "samples"
S1_TIME = datetime(2026, 12, 15, 16, 28, 40, tzinfo=timezone.utc)  # the sample radar slice, 16:28:29-16:28:54
SQUARE = {"type": "Polygon", "coordinates": [[[10, 50], [20, 50], [20, 60], [10, 60], [10, 50]]]}


def sample(name, family):
    return catalogue.products(family, json.loads((SAMPLES / f"{name}.json").read_text()), SATELLITES)


def ship(mmsi, lat, lon):
    return {"mmsi": mmsi, "lat": lat, "lon": lon, "sog": 0.0, "time": 0}


def radar_pass(*ships, when=S1_TIME, satellite="SENTINEL-1D"):
    return Pass(satellite, when, [(s, when, 400.0) for s in ships], 0)


class Reading(unittest.TestCase):
    def test_radar_files_become_one_picture(self):
        found = sample("sentinel1", "SENTINEL-1")
        self.assertEqual(sorted(p.kind for p in found), ["GRD", "OCN", "RAW", "SLC"])  # the _COG copy is dropped
        self.assertEqual({(p.satellite, p.group, p.mode) for p in found}, {("SENTINEL-1D", "00B6B5", "IW")})
        self.assertEqual(len(catalogue.pictures(found)), 1)
        grd = next(p for p in found if p.kind == "GRD")
        self.assertTrue(grd.quicklook.endswith("/$value"))
        self.assertIn("datasetId=S1_CDAS_IW_VVVH", grd.link)  # dual-pol VV+VH, as Copernicus Browser names it
        self.assertIn("fromTime=2026-12-15T16:27:29.000Z", grd.link)

    def test_camera_tiles_become_one_picture(self):
        found = sample("sentinel2", "SENTINEL-2")
        self.assertEqual(len(found), 3)
        self.assertEqual(list(catalogue.pictures(found)), [("SENTINEL-2B", "20261215T100329")])
        self.assertEqual({p.kind for p in found}, {"L1C", "L2A"})
        self.assertIn("datasetId=S2_L1C_CDAS", next(p for p in found if p.kind == "L1C").link)

    def test_landsat_gets_a_usgs_link_and_no_quicklook(self):
        (scene,) = sample("landsat", "LANDSAT")
        self.assertEqual((scene.satellite, scene.quicklook), ("LANDSAT 8", None))
        self.assertTrue(scene.link.startswith("https://landsatlook.usgs.gov/"))

    def test_unwatched_satellites_are_left_out(self):
        records = json.loads((SAMPLES / "sentinel1.json").read_text())
        for r in records:
            r["Name"] = "S1A" + r["Name"][3:]  # Sentinel-1A is not watched
        self.assertEqual(catalogue.products("SENTINEL-1", records, SATELLITES), [])

    def test_nasa_files_become_pictures_with_worldview_links(self):
        rows = json.loads((SAMPLES / "cmr.json").read_text())["feed"]["entry"]
        found = catalogue.products("VIIRS", rows, SATELLITES) + catalogue.products("MODIS", rows, SATELLITES)
        self.assertEqual([p.satellite for p in found], ["NOAA 21 (JPSS-2)", "NOAA 21 (JPSS-2)", "AQUA"])  # 1 duplicate, NPP out
        viirs, _, aqua = found
        self.assertEqual(viirs.kind, "NIGHT")
        self.assertTrue(viirs.link.startswith("https://worldview.earthdata.nasa.gov/?v="))
        self.assertIn("&t=2026-12-15-T06:42:00Z&l=VIIRS_NOAA21_CorrectedReflectance_TrueColor", viirs.link)
        self.assertTrue(catalogue.inside(27.5, -83.5, viirs.footprint))  # off Tampa, inside the night swath
        self.assertTrue(catalogue.inside(27.5, -83.5, aqua.footprint))  # box-shaped outline
        self.assertEqual([catalogue.family_of(s) for s in ("AQUA", "NOAA 20 (JPSS-1)", "SENTINEL-2A")],
                         ["MODIS", "VIIRS", "SENTINEL-2"])

    def test_bad_record_is_an_error(self):
        with self.assertRaises(ValueError):
            catalogue.products("SENTINEL-1", [{"Name": "S1D_x"}], SATELLITES)


class Outline(unittest.TestCase):
    def test_point_in_polygon(self):
        self.assertTrue(catalogue.inside(55, 15, SQUARE))
        self.assertFalse(catalogue.inside(55, 25, SQUARE))
        self.assertFalse(catalogue.inside(65, 15, SQUARE))
        multi = {"type": "MultiPolygon", "coordinates": [[[[0, 0], [1, 0], [1, 1], [0, 1]]], SQUARE["coordinates"]]}
        self.assertTrue(catalogue.inside(55, 15, multi))
        self.assertTrue(catalogue.inside(0.5, 0.5, multi))

    def test_real_radar_outline(self):
        grd = next(p for p in sample("sentinel1", "SENTINEL-1") if p.kind == "GRD")
        self.assertTrue(catalogue.inside(58.0, 18.2, grd.footprint))  # middle of the slice
        self.assertFalse(catalogue.inside(55.0, 15.0, grd.footprint))  # Bornholm, well south of it


class Matching(unittest.TestCase):
    FOUND = sample("sentinel1", "SENTINEL-1")
    LATER = S1_TIME + timedelta(days=1)

    def test_ship_inside_the_picture_is_imaged_with_the_grd_quicklook(self):
        result = catalogue.check(radar_pass(ship(1, 58.0, 18.2), ship(2, 55.0, 15.0)), self.FOUND, self.LATER)
        self.assertEqual(result.status, "imaged")
        self.assertEqual(list(result.in_picture), [1])  # ship 2 was in the predicted strip, not the real picture
        self.assertEqual(result.in_picture[1].kind, "GRD")
        self.assertEqual(catalogue.best(result).kind, "GRD")
        self.assertEqual(catalogue.modes(result), "IW")

    def test_picture_taken_but_ships_outside(self):
        result = catalogue.check(radar_pass(ship(2, 55.0, 15.0)), self.FOUND, self.LATER)
        self.assertEqual((result.status, result.in_picture, catalogue.best(result)), ("missed", {}, None))

    def test_other_satellite_or_time_does_not_match(self):
        for p in (radar_pass(ship(1, 58.0, 18.2), satellite="SENTINEL-1C"),
                  radar_pass(ship(1, 58.0, 18.2), when=S1_TIME + timedelta(minutes=100))):  # the next orbit
            self.assertEqual(catalogue.check(p, self.FOUND, self.LATER + timedelta(minutes=100)).status, "none")

    def test_recent_pass_is_not_published_yet(self):
        p = radar_pass(ship(1, 58.0, 18.2))
        self.assertEqual(catalogue.check(p, [], S1_TIME + timedelta(hours=1)).status, "pending")
        self.assertEqual(catalogue.check(p, [], S1_TIME + timedelta(hours=4)).status, "none")
        landsat = radar_pass(ship(1, 58.0, 18.2), satellite="LANDSAT 9")
        self.assertEqual(catalogue.check(landsat, [], S1_TIME + timedelta(days=3)).status, "pending")

    def test_validation_score(self):
        t = S1_TIME
        predicted = [("SENTINEL-1D", t), ("SENTINEL-1C", t + timedelta(hours=1))]
        real = [("SENTINEL-1D", t + timedelta(minutes=2)), ("SENTINEL-1D", t + timedelta(hours=5))]
        self.assertEqual(validate.score(predicted, real), (2, 1, 2, 1))
        # Sentinel-2: a datatake starting 9 min before the pass still counts, one starting 9 min after doesn't
        s2 = [("SENTINEL-2C", t)]
        self.assertEqual(validate.score(s2, [("SENTINEL-2C", t - timedelta(minutes=9))], timedelta(minutes=45)), (1, 1, 1, 1))
        self.assertEqual(validate.score(s2, [("SENTINEL-2C", t + timedelta(minutes=9))], timedelta(minutes=45)), (1, 0, 1, 0))

    def test_box_is_whole_degrees_around_the_ships(self):
        self.assertEqual(report.box_around([ship(1, 59.5, 24.2), ship(2, 60.0, 25.9)]), (59, 61, 24, 26))


class Caching(unittest.TestCase):
    ARGS = ("SENTINEL-1", (59, 61, 24, 26), datetime(2026, 12, 15, tzinfo=timezone.utc),
            datetime(2026, 12, 16, tzinfo=timezone.utc))

    def test_answer_is_saved_and_reused_within_the_hour(self):
        page = {"value": json.loads((SAMPLES / "sentinel1.json").read_text())}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(fetch, "get_json", return_value=page) as get:
            first = fetch.catalogue(*self.ARGS, cache_dir=Path(tmp))
            again = fetch.catalogue(*self.ARGS, cache_dir=Path(tmp))
        self.assertEqual(get.call_count, 1)  # a short page means no more pages, and the second run used the copy
        self.assertEqual(first, again)
        self.assertIn("not contains(Name,'_COG')", unquote(get.call_args.args[0]))

    def test_full_pages_are_followed(self):
        full = {"value": [{}] * fetch.ODATA_PAGE}
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(fetch, "get_json", side_effect=[full, {"value": []}]) as get:
            self.assertEqual(len(fetch.catalogue(*self.ARGS, cache_dir=Path(tmp))), fetch.ODATA_PAGE)
        self.assertEqual(get.call_count, 2)

    def test_landsat_follows_next_link(self):
        page1 = {"features": [{"id": "a"}], "links": [{"rel": "next", "href": "https://x/search", "method": "POST",
                                                     "body": {"next": "token"}}]}
        page2 = {"features": [{"id": "b"}], "links": []}
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(fetch, "get_json", side_effect=[page1, page2]) as get:
            records = fetch.catalogue("LANDSAT", *self.ARGS[1:], cache_dir=Path(tmp))
        self.assertEqual([r["id"] for r in records], ["a", "b"])
        self.assertEqual(get.call_args.kwargs["body"], {"next": "token"})

    def test_nasa_collections_are_asked_one_by_one(self):
        page = json.loads((SAMPLES / "cmr.json").read_text())
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(fetch, "get_json", return_value=page) as get:
            records = fetch.catalogue("VIIRS", *self.ARGS[1:], cache_dir=Path(tmp))
        asked = [unquote(c.args[0]) for c in get.call_args_list]
        self.assertEqual([("short_name=VJ102IMG" in a, "short_name=VJ202IMG" in a) for a in asked], [(True, False), (False, True)])
        self.assertIn("bounding_box=24,59,26,61", asked[0])
        self.assertEqual(len(records), 2 * len(page["feed"]["entry"]))
        full = {"feed": {"entry": [{}] * fetch.CMR_PAGE}}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(fetch, "get_json", return_value=full):
            with self.assertRaises(ValueError):
                fetch.catalogue("MODIS", *self.ARGS[1:], cache_dir=Path(tmp))

    def test_bad_answer_is_an_error_and_not_saved(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(fetch, "get_json", return_value={"oops": 1}):
            with self.assertRaises(ValueError):
                fetch.catalogue(*self.ARGS, cache_dir=Path(tmp))
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_preview_must_be_a_picture(self):
        def answer(body):
            response = mock.MagicMock()
            response.__enter__.return_value = io.BytesIO(body)
            return response

        with tempfile.TemporaryDirectory() as tmp:
            stem = Path(tmp) / "S1D_test"
            with mock.patch("urllib.request.urlopen", return_value=answer(b"<html>sign in</html>")):
                with self.assertRaises(ValueError):
                    fetch.save_preview("https://x", stem)
            with mock.patch("urllib.request.urlopen", return_value=answer(b"\x89PNG rest")):
                self.assertEqual(fetch.save_preview("https://x", stem).name, "S1D_test.png")
            with mock.patch("urllib.request.urlopen", side_effect=AssertionError("downloaded again")):
                self.assertEqual(fetch.save_preview("https://x", stem).name, "S1D_test.png")


if __name__ == "__main__":
    unittest.main()
