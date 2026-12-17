"""Offline tests for Phase 2 (no network): reading catalogue answers, matching passes, outlines, caching.

The samples in tests/samples are small cuts of real answers from the Copernicus catalogue, Earth Search and
NASA CMR (cmr.json also has a made-up duplicate, a box-shaped Aqua file and an unwatched Suomi NPP file).
"""
import io
import json
import os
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
        self.assertEqual(catalogue.check(p, [], S1_TIME + timedelta(hours=4)).status, "pending")  # ESA: within 24 h
        self.assertEqual(catalogue.check(p, [], S1_TIME + timedelta(hours=25)).status, "none")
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

    def test_unreachable_catalogue_leaves_passes_unchecked(self):
        p = radar_pass(ship(1, 58.0, 18.2))
        with mock.patch("orbital_shadow.report.all_passes", return_value=[p]), \
                mock.patch("orbital_shadow.fetch.catalogue", side_effect=OSError("down")), \
                mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            [(_, result)] = report.past_checks([ship(1, 58.0, 18.2)], self.LATER, 48, orbit_records=[])
        self.assertEqual(result.status, "unchecked")
        self.assertIn("not checked", err.getvalue())

    def test_box_is_whole_degrees_around_the_ships(self):
        self.assertEqual(report.box_around([ship(1, 59.5, 24.2), ship(2, 60.0, 25.9)]), (59, 61, 24, 26))


def plan_kml(*takes, span=("2026-12-15T00:00:00", "2026-12-17T00:00:00")):
    """A small ESA acquisition plan: takes are (satellite id, start, stop, mode, "lon,lat,0 ..." ring)."""
    marks = "".join(f"""<Placemark><ExtendedData>
        <Data name="SatelliteId"><value>{sat}</value></Data><Data name="Mode"><value>{mode}</value></Data>
        <Data name="ObservationTimeStart"><value>{a}</value></Data><Data name="ObservationTimeStop"><value>{b}</value></Data>
        </ExtendedData><LinearRing><coordinates>{ring}</coordinates></LinearRing></Placemark>"""
                    for sat, a, b, mode, ring in takes)
    return (f'<?xml version="1.0" encoding="iso-8859-1"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document>'
            f"<name>Planned from {span[0]} to {span[1]}</name>{marks}</Document></kml>")


class Plans(unittest.TestCase):
    BALTIC = "17,57,0 20,57,0 20,59,0 17,59,0 17,57,0"
    PACIFIC = "179,10,0 -179,10,0 -179,12,0 179,12,0 179,10,0"  # crosses the 180th meridian
    TEXT = plan_kml(("S1D", "2026-12-15T16:28:00", "2026-12-15T16:29:30", "IW", BALTIC),
                    ("S1D", "2026-12-15T20:00:00", "2026-12-15T20:02:00", "EW", PACIFIC))

    def test_plan_file_is_read(self):
        start, end, plans = catalogue.read_plan(self.TEXT)
        self.assertEqual((start.day, end.day, len(plans)), (15, 17, 2))
        self.assertEqual((plans[0].satellite, plans[0].mode, plans[0].start.tzinfo), ("SENTINEL-1D", "IW", timezone.utc))
        self.assertTrue(all(x >= 179 for x, _ in plans[1].footprint["coordinates"][0]))  # unwrapped past 180
        with self.assertRaises(ValueError):
            catalogue.read_plan("<kml")

    def test_ships_inside_a_planned_datatake_are_counted(self):
        start, end, plans = catalogue.read_plan(self.TEXT)
        covered = {"SENTINEL-1D": (start, end)}
        p = radar_pass(ship(1, 58.0, 18.2), ship(2, 55.0, 15.0))
        self.assertEqual(catalogue.plan_status(p, plans, covered), 1)  # ship 2 is outside the planned outline
        later = radar_pass(ship(1, 58.0, 18.2), when=S1_TIME + timedelta(hours=2))
        self.assertEqual(catalogue.plan_status(later, plans, covered), 0)  # the radar is planned off then
        self.assertIsNone(catalogue.plan_status(radar_pass(ship(1, 58.0, 18.2), satellite="SENTINEL-1C"), plans, covered))
        beyond = radar_pass(ship(1, 58.0, 18.2), when=end + timedelta(hours=1))
        self.assertIsNone(catalogue.plan_status(beyond, plans, covered))  # no plan published that far ahead
        pacific = radar_pass(ship(3, 11.0, -179.5), when=datetime(2026, 12, 15, 20, 1, tzinfo=timezone.utc))
        self.assertEqual(catalogue.plan_status(pacific, plans, covered), 1)

    def test_newest_plan_is_downloaded_once(self):
        listing = ('<a href="/documents/d/sentinel/s1d_mp_user_20261209t180643_20261215t195000">old</a>'
                   '<a href="/documents/d/sentinel/s1d_mp_user_20261215t175423_20270104t195100?download=true">new</a>'
                   '<a href="/documents/d/sentinel/s1c_mp_user_20261216t174625_20270107t201300">1C</a>')
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "s1d_mp_user_20261209t180643_20261215t195000.kml").write_text("old plan")
            with mock.patch.object(fetch, "_get_text", side_effect=[listing, self.TEXT]) as get:
                first = fetch.acquisition_plans(["s1d"], cache_dir=Path(tmp))
                again = fetch.acquisition_plans(["s1d"], cache_dir=Path(tmp))
            self.assertEqual(first, again)
            self.assertEqual(get.call_count, 2)  # the list and the newest file, each once
            self.assertTrue(get.call_args.args[0].endswith("s1d_mp_user_20261215t175423_20270104t195100"))
            self.assertEqual([f.name for f in Path(tmp).glob("*.kml")], ["s1d_mp_user_20261215t175423_20270104t195100.kml"])

    def test_odd_datatakes_are_skipped_and_polar_rings_are_left_alone(self):
        polar = "-170,80,0 -90,80,0 0,80,0 90,80,0 170,80,0 170,85,0 0,85,0 -170,85,0 -170,80,0"  # wide, no jump
        text = plan_kml(("S1D", "2026-12-15T16:28:00", "2026-12-15T16:29:30", "EW", polar),
                        ("S1D", "2026-12-15T17:00:00", "2026-12-15T17:01:00", "IW", ""),  # no coordinates
                        ("S1D", "not a time", "2026-12-15T17:01:00", "IW", self.BALTIC))
        _, _, plans = catalogue.read_plan(text)
        self.assertEqual(len(plans), 1)
        self.assertEqual(plans[0].footprint["coordinates"][0][0], [-170.0, 80.0])
        with self.assertRaises(ValueError):  # datatakes, but none readable
            catalogue.read_plan(plan_kml(("S1D", "bad", "bad", "IW", self.BALTIC)))

    def test_a_listing_without_plans_is_not_saved_and_esa_is_left_alone_for_an_hour(self):
        with tempfile.TemporaryDirectory() as tmp:
            saved = Path(tmp) / "s1d_mp_user_20261215t175423_20270104t195100.kml"
            saved.write_text(self.TEXT)
            (Path(tmp) / "plans.html").write_text('<a href="/documents/d/sentinel/s1d_mp_user_20261215t175423_20270104t195100">')
            os.utime(Path(tmp) / "plans.html", (0, 0))  # the saved list is stale
            with mock.patch.object(fetch, "_get_text", return_value="<html>Service unavailable</html>") as get, \
                    mock.patch("sys.stderr", new_callable=io.StringIO) as err:
                first = fetch.acquisition_plans(["s1d"], cache_dir=Path(tmp))
                again = fetch.acquisition_plans(["s1d"], cache_dir=Path(tmp))
            self.assertEqual(get.call_count, 1)  # the second run didn't ask again
            self.assertEqual(first, again)
            self.assertEqual(first["s1d"], self.TEXT)  # the saved plan was kept and used
            self.assertIn("using the saved copy", err.getvalue())
            self.assertTrue(saved.exists())

    def test_plans_are_turned_into_takes_and_windows(self):
        with mock.patch.object(fetch, "acquisition_plans", return_value={"s1d": self.TEXT}) as get:
            plans, covered = report.radar_plans()
        self.assertEqual(get.call_args.args[0], ["s1c", "s1d"])
        self.assertEqual((len(plans), set(covered)), (2, {"SENTINEL-1D"}))

    def test_unreachable_plans_leave_passes_unplanned(self):
        with mock.patch.object(fetch, "acquisition_plans", side_effect=OSError("down")), \
                mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            self.assertEqual(report.radar_plans(), ([], {}))
        self.assertIn("acquisition plans", err.getvalue())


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
