"""Synthetic-track tests for tools/house/storms.py (no real locations, no real storms)."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from tools.house import __main__ as cli
from tools.house import storms


def _hurdat2_text(tracks):
    """Build a minimal synthetic NOAA HURDAT2 string from `(id, name, rows)` tuples."""
    out = []
    for sid, name, rows in tracks:
        out.append(f"{sid}, {name:>18s}, {len(rows):>6d},")
        for row in rows:
            date, hhmm, status, lat, lon, vmax, pmin, rmw = row
            ns = f"{abs(lat):.1f}{'N' if lat >= 0 else 'S'}"
            ew = f"{abs(lon):.1f}{'E' if lon >= 0 else 'W'}"
            radii = ", ".join(["-999"] * 12)
            tail = f", {rmw:>4d}" if rmw is not None else ""
            out.append(f"{date}, {hhmm},  , {status}, {ns:>5s}, {ew:>6s}, {vmax:>3d}, {pmin:>4d}, {radii}{tail}")
    return "\n".join(out) + "\n"


def _north_track(sid, name, lon, vmax=100, rmw=25):
    """A synthetic hurricane moving straight north at ~5.5 m/s across latitude 20 N."""
    return (sid, name, [
        ("20200901", "0000", "HU", 18.0, lon, vmax, 960, rmw),
        ("20200901", "0600", "HU", 19.0, lon, vmax, 960, rmw),
        ("20200901", "1200", "HU", 20.0, lon, vmax, 960, rmw),
        ("20200901", "1800", "HU", 21.0, lon, vmax, 960, rmw),
        ("20200902", "0000", "HU", 22.0, lon, vmax, 960, rmw),
    ])


class VortexPhysics(unittest.TestCase):
    def test_parse_speed_units_and_errors(self):
        self.assertAlmostEqual(storms.parse_speed("50 kt"), 50 * storms.KT)
        self.assertAlmostEqual(storms.parse_speed("25 m/s"), 25.0)
        self.assertAlmostEqual(storms.parse_speed("50 mph"), 50 * 0.44704)
        self.assertAlmostEqual(storms.parse_speed("72 km/h"), 20.0)
        for bad in ("", "0 kt", "-10 m/s", "50 knots", "fast"):
            with self.assertRaises(storms.StormsError):
                storms.parse_speed(bad)

    def test_nh_stationary_vortex_directions_and_inflow(self):
        # Stationary 50 m/s NH storm at (20 N, -50 E) with RMW = 40 km; check directions at ~1 RMW (0.36 deg)
        # Pure tangential + ~22.6 deg inward inflow:
        #   Site East of center: tangential from S (180), backed ~22.6 deg -> from ~157 deg (SSE)
        #   Site North of center: tangential from E (90), backed ~22.6 deg -> from ~67 deg (ENE)
        #   Site West of center: tangential from N (0), backed ~22.6 deg -> from ~337 deg (NNW)
        #   Site South of center: tangential from W (270), backed ~22.6 deg -> from ~247 deg (WSW)
        cases = [
            (20.0, -49.6, 157.4),
            (20.36, -50.0, 67.4),
            (20.0, -50.4, 337.4),
            (19.64, -50.0, 247.4),
        ]
        for slat, slon, expected in cases:
            spd, wdir = storms.vortex_wind(slat, slon, 20.0, -50.0, 50.0, 0.0, 0.0, observed_rmw_km=40.0)
            self.assertGreater(spd, 45.0)
            self.assertLess(abs(storms.angle_diff(wdir, expected)), 3.0, (slat, slon, wdir, expected))

    def test_sh_vortex_rotates_clockwise_with_inflow(self):
        # Site East of stationary SH storm at (-20, 160): CW tangential blows South (from N = 0),
        # inflow deflects inward (West) -> blows SSW, so wind comes FROM ~NNE (~22.6 deg)
        spd, wdir = storms.vortex_wind(-20.0, 160.4, -20.0, 160.0, 50.0, 0.0, 0.0, observed_rmw_km=40.0)
        self.assertGreater(spd, 45.0)
        self.assertLess(abs(storms.angle_diff(wdir, 22.6)), 3.0, wdir)

    def test_radial_profile_peaks_near_rmw_and_vanishes_at_center(self):
        center_spd, _ = storms.vortex_wind(20.0, -50.0, 20.0, -50.0, 50.0, 0.0, 0.0, observed_rmw_km=40.0)
        rmw_spd, _ = storms.vortex_wind(20.0, -49.62, 20.0, -50.0, 50.0, 0.0, 0.0, observed_rmw_km=40.0)
        far_spd, _ = storms.vortex_wind(20.0, -47.0, 20.0, -50.0, 50.0, 0.0, 0.0, observed_rmw_km=40.0)
        self.assertEqual(center_spd, 0.0)
        self.assertAlmostEqual(rmw_spd, 50.0, delta=0.5)
        self.assertLess(far_spd, 15.0)

    def test_forward_motion_makes_right_side_stronger_in_nh(self):
        # Storm moving northward at 10 m/s: East side (right of track) is stronger than West side (left of track)
        right_spd, _ = storms.vortex_wind(20.0, -49.62, 20.0, -50.0, 50.0, 0.0, 10.0, observed_rmw_km=40.0)
        left_spd, _ = storms.vortex_wind(20.0, -50.38, 20.0, -50.0, 50.0, 0.0, 10.0, observed_rmw_km=40.0)
        self.assertGreater(right_spd - left_spd, 8.0)


class SyntheticTracks(unittest.TestCase):
    def _parse(self, tracks, since=None):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "hurdat2.txt"
            p.write_text(_hurdat2_text(tracks))
            return storms.parse_hurdat2(p, since=since)

    def test_west_vs_east_passage_veers_and_backs(self):
        # Site at (20 N, -50 E). One storm passes ~52 km west (-50.5), one passes ~52 km east (-49.5).
        parsed = self._parse([
            _north_track("AL012020", "WESTPASS", -50.5),
            _north_track("AL022020", "EASTPASS", -49.5),
            _north_track("AL032020", "FARAWAY", -40.0),
        ])
        res = storms.analyze(parsed, 20.0, -50.0, storms.parse_speed("50 kt"))
        self.assertEqual(res["storms_read"], 3)
        self.assertEqual(res["storms_damaging"], 2)

        by_name = {p["name"]: p for p in res["passages"]}
        west, east = by_name["WESTPASS"], by_name["EASTPASS"]

        self.assertEqual(west["track_side"], "right")
        self.assertEqual(west["turn_kind"], "veering")
        self.assertGreater(west["net_turn_deg"], 60.0)
        self.assertGreaterEqual(west["span_hours"], west["damaging_hours"])

        self.assertEqual(east["track_side"], "left")
        self.assertEqual(east["turn_kind"], "backing")
        self.assertLess(east["net_turn_deg"], -60.0)
        self.assertGreater(west["peak_speed_ms"], east["peak_speed_ms"])

        self.assertEqual(res["by_track_side"]["right"]["veering"], 1)
        self.assertEqual(res["by_track_side"]["left"]["backing"], 1)
        self.assertAlmostEqual(sum(res["sector_share"].values()), 1.0, places=3)
        self.assertAlmostEqual(sum(res["peak_share"].values()), 1.0, places=3)

    def test_short_off_hour_segment_does_not_set_storm_motion(self):
        def rows(extra):
            out = [("20200901", f"{h:02d}00", "HU", 17.0 + h / 6.0, -50.5, 100, 970, 30) for h in (0, 6, 12, 18)]
            if extra:
                out[2] = ("20200901", "1200", "HU", 19.0, -50.4, 100, 970, 30)
                out.insert(2, ("20200901", "1150", "HU", 18.97, -50.5, 100, 970, 30))
            return out

        storm = self._parse([("AL042020", "OFFHOUR", rows(True))])[0]
        fastest_east = max(abs(sample[4]) for sample in storms._sample_storm(storm, 20.0, -50.0, 15))
        self.assertLess(fastest_east, 3.0)

    def test_non_tropical_fixes_are_not_counted(self):
        storm_id, name, rows = _north_track("AL052020", "POSTTROP", -50.5)
        rows = [(r[0], r[1], "EX", *r[3:]) for r in rows]
        res = storms.analyze(self._parse([(storm_id, name, rows)]), 20.0, -50.0, storms.parse_speed("50 kt"))
        self.assertEqual(res["storms_damaging"], 0)

    def test_turning_is_not_summed_across_a_time_out_of_range(self):
        def leg(day, lats):
            return [(day, f"{6 * i:02d}00", "HU", lat, -50.5, 100, 970, 30) for i, lat in enumerate(lats)]

        away = [("20200902", "0000", "HU", 20.0, -30.0, 100, 970, 30)]
        once = leg("20200901", (18.0, 20.0, 22.0))
        twice = once + away + leg("20200903", (18.0, 20.0, 22.0))
        one, two = (
            storms.analyze(self._parse([("AL062020", "LOOPER", r)]), 20.0, -50.0, storms.parse_speed("50 kt"))["passages"][0]
            for r in (once, twice)
        )
        self.assertAlmostEqual(two["net_turn_deg"], one["net_turn_deg"], delta=15.0)

    def test_the_side_of_the_track_is_of_the_visit_with_the_peak(self):
        def leg(day, lon, vmax):
            return [(day, f"{6 * i:02d}00", "HU", lat, lon, vmax, 970, 30) for i, lat in enumerate((18.0, 20.0, 22.0))]

        rows = leg("20200901", -50.5, 140) + [("20200902", "0000", "HU", 20.0, -30.0, 100, 970, 30)] + leg("20200903", -49.9, 70)
        passage = storms.analyze(self._parse([("AL072020", "RETURNS", rows)]), 20.0, -50.0, storms.parse_speed("50 kt"))["passages"][0]
        self.assertLess(passage["closest_km"], 20)  # over both visits
        self.assertEqual(passage["track_side"], "right")

    def test_a_lone_non_tropical_fix_is_not_counted(self):
        rows = [("20200901", "0000", "EX", 20.0, -50.4, 100, 970, 30)]
        res = storms.analyze(self._parse([("AL082020", "LONE", rows)]), 20.0, -50.0, storms.parse_speed("50 kt"))
        self.assertEqual(res["storms_damaging"], 0)

    def test_direct_eye_crossing_has_lull_and_flips_direction(self):
        # Storm passes ~3 km west of site: eye dips below 50 kt between front and rear eyewalls
        parsed = self._parse([_north_track("AL012021", "EYEHIT", -50.03, vmax=110, rmw=25)])
        res = storms.analyze(parsed, 20.0, -50.0, storms.parse_speed("50 kt"))
        self.assertEqual(res["storms_damaging"], 1)
        p = res["passages"][0]
        self.assertGreater(p["span_hours"], p["damaging_hours"])
        self.assertGreater(abs(p["net_turn_deg"]), 120.0)

    def test_antimeridian_track_and_20_column_format_and_since_filter(self):
        tracks = [
            ("EP011990", "OLDSTORM", [
                ("19900801", "0000", "HU", 19.0, 179.5, 90, 970, None),
                ("19900801", "0600", "HU", 20.0, -179.5, 90, 970, None),
            ]),
            ("EP022015", "CROSSER", [
                ("20150801", "0000", "HU", 19.0, 179.5, 95, 965, None),
                ("20150801", "0600", "HU", 20.0, 180.0, 95, 965, None),
                ("20150801", "1200", "HU", 21.0, -179.5, 95, 965, None),
            ]),
        ]
        all_s = self._parse(tracks)
        self.assertEqual(len(all_s), 2)
        recent = self._parse(tracks, since=2000)
        self.assertEqual([s["id"] for s in recent], ["EP022015"])
        res = storms.analyze(recent, 20.0, 179.7, storms.parse_speed("50 kt"))
        self.assertEqual(res["storms_damaging"], 1)
        self.assertLess(res["passages"][0]["closest_km"], 40.0)

    def test_malformed_hurdat2_and_bad_coords_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.txt"
            bad.write_text("NOT A HEADER\n")
            with self.assertRaises(storms.StormsError):
                storms.parse_hurdat2(bad)
            short = Path(tmp) / "short.txt"
            short.write_text("AL012020, TEST, 5,\n")
            with self.assertRaises(storms.StormsError):
                storms.parse_hurdat2(short)
        with self.assertRaises(storms.StormsError):
            storms.analyze([], 95.0, 0.0, 25.0)

    def test_cli_text_and_json_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "syn.txt"
            p.write_text(_hurdat2_text([_north_track("AL012020", "SYNONE", -50.5)]))
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                rc = cli.main(["storms", str(p), "--lat", "20.0", "--lon", "-50.0", "--min-speed", "50 kt"])
            self.assertEqual(rc, 0, err.getvalue())
            self.assertIn("Direction (from)", out.getvalue())
            self.assertIn("point right of track", out.getvalue())

            out = io.StringIO()
            with redirect_stdout(out):
                rc = cli.main(["storms", str(p), "--lat", "20.0", "--lon", "-50.0", "--json"])
            self.assertEqual(rc, 0)
            data = json.loads(out.getvalue())
            self.assertEqual(data["storms_damaging"], 1)
            self.assertEqual(data["passages"][0]["turn_kind"], "veering")

            err = io.StringIO()
            with redirect_stderr(err):
                rc = cli.main(["storms", str(p), "--lat", "99.0", "--lon", "-50.0"])
            self.assertEqual(rc, 1)
            self.assertIn("error:", err.getvalue())


if __name__ == "__main__":
    unittest.main()
