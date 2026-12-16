"""Offline tests for the ship log: saving checks, trimming old ones, replaying tracks and finding AIS silences."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from orbital_shadow import regions, shiplog, webmap

DAY = 86400


def ship(mmsi, t, lat=60.0, lon=20.0):
    return {"mmsi": mmsi, "time": t, "lat": lat, "lon": lon, "sog": 5.0}


class Log(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "ships.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def test_record_keeps_only_new_positions(self):
        shiplog.record([ship(1, 1000), ship(2, 1000)], now=1100, path=self.path)
        poll = shiplog.record([ship(1, 1000), ship(2, 1500)], now=1600, path=self.path)
        self.assertEqual([f[0] for f in poll["fixes"]], [2])  # ship 1 sent nothing new
        known, times = shiplog.tracks(shiplog.load(self.path))
        self.assertEqual(times, [1100, 1600])
        self.assertEqual(known[2], [(1000, 60.0, 20.0), (1500, 60.0, 20.0)])

    def test_old_checks_are_dropped(self):
        shiplog.record([ship(1, 0)], now=0, path=self.path)
        shiplog.record([ship(1, 15 * DAY)], now=15 * DAY, path=self.path)
        self.assertEqual([p["t"] for p in shiplog.load(self.path)], [15 * DAY])

    def test_bad_lines_are_skipped_with_a_warning(self):
        self.path.write_text('{"t": 5, "fixes": []}\nnot json\n{"fixes": []}\n[]\nnull\n{"t": 6, "fixes": [[1, 2]]}\n',
                             encoding="utf-8")
        with mock.patch("sys.stderr") as err:
            self.assertEqual([p["t"] for p in shiplog.load(self.path)], [5])
            shiplog.record([ship(1, 1000)], now=1100, path=self.path)  # a damaged log never stops a run
        self.assertIn("line 2", "".join(str(c) for c in err.write.call_args_list))

    def test_an_empty_feed_answer_is_not_logged(self):
        with self.assertRaises(ValueError):
            shiplog.record([], now=1100, path=self.path)
        self.assertFalse(self.path.exists())

    def test_missing_log_is_empty(self):
        self.assertEqual(shiplog.load(self.path), [])


class Replay(unittest.TestCase):
    TRACK = [(0, 60.0, 20.0), (600, 60.1, 20.2), (5000, 61.0, 21.0)]

    def test_between_two_close_fixes(self):
        self.assertEqual(shiplog.position_at(self.TRACK, 300), (60.05, 20.1))
        self.assertEqual(shiplog.position_at(self.TRACK, 600), (60.1, 20.2))

    def test_no_guess_across_long_gaps_or_outside_the_track(self):
        self.assertIsNone(shiplog.position_at(self.TRACK, 2000))  # fixes 73 min apart: it could have turned
        self.assertIsNone(shiplog.position_at(self.TRACK, -1))
        self.assertIsNone(shiplog.position_at(self.TRACK, 6000))
        self.assertIsNone(shiplog.position_at(None, 10))


class Silence(unittest.TestCase):
    POLLS = list(range(0, 4 * 3600 + 1, 600))  # we checked every 10 min for 4 hours

    def test_a_long_quiet_spell_while_watched(self):
        track = [(0, 60.0, 20.0), (3 * 3600, 60.1, 20.1), (4 * 3600, 60.1, 20.1)]
        self.assertEqual(shiplog.silences(track, self.POLLS), [(track[0], track[1])])

    def test_still_silent_at_the_last_check(self):
        track = [(600, 60.0, 20.0)]
        self.assertEqual(shiplog.silences(track, self.POLLS), [(track[0], None)])

    def test_our_own_gap_is_not_the_ships(self):
        polls = [0, 600, 4 * 3600]  # we stopped checking for over 3 hours
        track = [(0, 60.0, 20.0), (4 * 3600, 60.1, 20.1)]
        self.assertEqual(shiplog.silences(track, polls), [])
        self.assertFalse(shiplog.watched(0, 4 * 3600, polls))

    def test_short_gaps_are_normal(self):
        track = [(t, 60.0, 20.0) for t in range(0, 4 * 3600 + 1, 3600)]
        self.assertEqual(shiplog.silences(track, self.POLLS), [])


class Cli(unittest.TestCase):
    def test_logging_every_few_minutes_survives_a_failed_check_and_stops_on_ctrl_c(self):
        with mock.patch("orbital_shadow.fetch.ships", side_effect=[OSError("down"), [{"mmsi": 1}]]) as ships, \
                mock.patch("orbital_shadow.shiplog.record", return_value={"fixes": [1]}) as record, \
                mock.patch("time.sleep", side_effect=[None, KeyboardInterrupt]) as sleep, \
                mock.patch("sys.stdout"), mock.patch("sys.stderr"):
            self.assertEqual(shiplog.main(["--every", "10"]), 0)
        self.assertEqual((ships.call_count, record.call_count), (2, 1))
        sleep.assert_called_with(600)
        with mock.patch("sys.stderr"), self.assertRaises(SystemExit):
            shiplog.main(["--every", "1"])  # too often for Digitraffic
        with mock.patch("orbital_shadow.fetch.ships", side_effect=KeyboardInterrupt), mock.patch("sys.stdout"):
            self.assertEqual(shiplog.main(["--every", "10"]), 0)  # Ctrl+C mid-request stops cleanly

    def test_regions_option(self):
        with mock.patch("sys.stderr"):
            for argv in (["--regions", "nowhere"], ["--demo", "--regions", "panama"]):
                with self.assertRaises(SystemExit):
                    webmap.main(argv)
        parser = mock.Mock()
        self.assertEqual([r.name for r in webmap.region_list(parser, "all")], list(regions.REGIONS))
        self.assertEqual([r.name for r in webmap.region_list(parser, "panama, baltic")], ["panama", "baltic"])

    def test_page_template_joins_every_part(self):
        html = webmap.page_template()
        self.assertNotIn("/*STYLE*/", html)
        self.assertNotIn("/*APP*/", html)
        self.assertEqual(html.count("/*DATA*/null"), 1)
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("template.html", "style.css", "app.js", "world.js", "main.js"):
                (Path(tmp) / name).write_text("x", encoding="utf-8")
            with self.assertRaises(ValueError):
                webmap.page_template(Path(tmp))


if __name__ == "__main__":
    unittest.main()
