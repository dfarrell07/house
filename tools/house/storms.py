"""Wind speed, direction and turning of passing tropical cyclones at a point from a NOAA HURDAT2 file, using a parametric vortex
(Holland 1980, Willoughby & Rahn 2004, Vickery & Wadhera 2008, Zhang & Uhlhorn 2012, Lin & Chavas 2012, Jelesnianski 1966).
Where each formula comes from: docs/study-methods.md "Storms"."""

import argparse
import datetime as dt
import json
import math
import re
import sys
from statistics import median
from pathlib import Path

USE = "An estimate from a parametric vortex on best-track positions, not a site wind study or building-code design wind."
KT = 0.514444  # m/s per knot
NM_KM = 1.852  # km per nautical mile
R_EARTH = 6371.0  # km
OMEGA = 7.2921e-5  # rad/s, Earth rotation rate
STEP_MIN = 15  # track sampling interval in minutes
MOTION_SPAN = dt.timedelta(hours=3)  # shortest time storm motion is taken over
TROPICAL = {"HU", "TS", "TD", "SS", "SD"}  # HURDAT2 stages the warm-core vortex stands for
SEARCH_KM = 600.0  # ignore track segments further from the point than this
RMW_BOUNDS = (12.0, 180.0)  # km
HOLLAND_B_BOUNDS = (0.9, 2.2)
INFLOW_RMW, INFLOW_OUTER = 22.6, 25.0  # degrees: Zhang & Uhlhorn (2012) at RMW; NWS 23 (Schwerdt et al. 1979) beyond 2*RMW
TRANS_FACTOR, TRANS_ROT_DEG = 0.55, 20.0  # Lin & Chavas (2012): surface background wind vs storm translation (CCW in NH)
TURN_EPS_DEG = 10.0  # net rotation below this is classed as steady
SECTORS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
SPEED_UNITS = {"m/s": 1.0, "kt": KT, "mph": 0.44704, "km/h": 1.0 / 3.6}
_SPEED_RE = re.compile(r"([0-9]+(?:\.[0-9]+)?)\s*(m/s|kt|mph|km/h)")
_HEADER_RE = re.compile(r"^[A-Z]{2}\d{6},")


class StormsError(ValueError):
    pass


def parse_speed(text):
    """Parse a speed such as '50 kt' or '25 m/s' into m/s."""
    m = _SPEED_RE.fullmatch(str(text).strip())
    if not m:
        raise StormsError(f"bad speed {text!r}; write a number and unit (m/s, kt, mph or km/h), such as '50 kt'")
    value = float(m[1]) * SPEED_UNITS[m[2]]
    if value <= 0:
        raise StormsError("speed threshold must be above 0")
    return value


def _parse_coord(text, pos, neg):
    s = text.strip()
    if len(s) < 2 or s[-1] not in (pos, neg):
        raise StormsError(f"bad coordinate in HURDAT2: {text!r}")
    val = float(s[:-1])
    return -val if s[-1] == neg else val


def parse_hurdat2(path, since=None):
    """Read a NOAA HURDAT2 file into a list of dicts `{id, name, year, fixes}`.
    Each fix is `(datetime_utc, status, lat, lon, vmax_ms, pmin_hpa, rmw_km)`."""
    lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    storms, i = [], 0
    while i < len(lines):
        line = lines[i].strip()
        if not line:
            i += 1
            continue
        if not _HEADER_RE.match(line):
            raise StormsError(f"{path}:{i + 1}: expected a HURDAT2 storm header, got {line[:40]!r}")
        hdr = [p.strip() for p in line.split(",")]
        if len(hdr) < 3:
            raise StormsError(f"{path}:{i + 1}: malformed HURDAT2 header")
        sid, name, count = hdr[0], hdr[1], int(hdr[2])
        if i + count >= len(lines):
            raise StormsError(f"{path}:{i + 1}: {sid} declares {count} rows, file ends early")
        year = int(sid[4:8])
        fixes = []
        if since is None or year >= since:
            for j in range(i + 1, i + 1 + count):
                parts = [p.strip() for p in lines[j].split(",")]
                if len(parts) < 8:
                    raise StormsError(f"{path}:{j + 1}: too few columns in HURDAT2 track row")
                t = dt.datetime.strptime(parts[0] + parts[1], "%Y%m%d%H%M").replace(tzinfo=dt.UTC)
                status = parts[3]
                lat = _parse_coord(parts[4], "N", "S")
                lon = _parse_coord(parts[5], "E", "W")
                vmax_kt = int(parts[6])
                pmin = int(parts[7]) if int(parts[7]) > 0 else None
                rmw_nm = int(parts[20]) if len(parts) > 20 and parts[20] and int(parts[20]) > 0 else None
                if vmax_kt > 0 and (not fixes or t > fixes[-1][0]):
                    fixes.append((t, status, lat, lon, vmax_kt * KT, pmin, rmw_nm * NM_KM if rmw_nm else None))
            if fixes:
                storms.append({"id": sid, "name": name, "year": year, "fixes": fixes})
        i += 1 + count
    return storms


def distance_bearing(lat1, lon1, lat2, lon2):
    """Great-circle distance (km) and initial compass bearing (deg CW from true north) from (lat1, lon1) to (lat2, lon2)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    dist = 2.0 * R_EARTH * math.asin(min(1.0, math.sqrt(a)))
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return dist, math.degrees(math.atan2(y, x)) % 360.0


def angle_diff(a, b):
    """Signed angular difference a - b in (-180, 180] degrees (+ is clockwise)."""
    return (a - b + 180.0) % 360.0 - 180.0


def sector(deg):
    """8-point compass sector name for a meteorological bearing in degrees."""
    return SECTORS[int((deg % 360.0 + 22.5) // 45.0) % 8]


def rmw_km(vmax_ms, lat, observed_rmw_km=None):
    """Radius of maximum wind (km): observed HURDAT2 RMW when recorded, else Willoughby, Darling & Rahn (2006, eq. 7a)."""
    r = observed_rmw_km if observed_rmw_km else 46.4 * math.exp(-0.0155 * vmax_ms + 0.0169 * abs(lat))
    return max(RMW_BOUNDS[0], min(RMW_BOUNDS[1], r))


def holland_b(rmw, lat):
    """Holland (1980) profile shape parameter B from Vickery & Wadhera (2008, eq. 23)."""
    return max(HOLLAND_B_BOUNDS[0], min(HOLLAND_B_BOUNDS[1], 1.881 - 0.00557 * rmw - 0.01295 * abs(lat)))


def inflow_angle(r_km, rmw):
    """Cross-isobar surface inflow angle (deg): 0 at center, 22.6 deg at RMW (Zhang & Uhlhorn 2012), 25 deg at >= 2*RMW (NWS 23)."""
    rr = r_km / rmw
    if rr < 1.0:
        return INFLOW_RMW * rr
    return min(INFLOW_OUTER, INFLOW_RMW + (INFLOW_OUTER - INFLOW_RMW) * (rr - 1.0))


def vortex_wind(site_lat, site_lon, center_lat, center_lon, vmax_ms, vt_e, vt_n, observed_rmw_km=None):
    """Estimate 1-minute sustained 10 m open-water wind `(speed_ms, from_deg)` at `(site_lat, site_lon)` from a storm centered at
    `(center_lat, center_lon)` with max wind `vmax_ms` and translation velocity `(vt_e, vt_n)` in m/s (east, north)."""
    r_km, brg = distance_bearing(center_lat, center_lon, site_lat, site_lon)
    if r_km > SEARCH_KM:
        return 0.0, 0.0
    rmw = rmw_km(vmax_ms, center_lat, observed_rmw_km)
    b_val = holland_b(rmw, center_lat)
    hemi = 1.0 if center_lat >= 0.0 else -1.0  # +1 CCW in NH, -1 CW in SH

    # Forward-motion asymmetry: Lin & Chavas (2012) surface factor & rotation, Jelesnianski (1966) radial taper (1 at RMW)
    vt = math.hypot(vt_e, vt_n)
    rot = math.radians(TRANS_ROT_DEG * hemi)
    weight = (2.0 * rmw * r_km) / (rmw * rmw + r_km * r_km) if r_km > 0.0 else 0.0
    tx = weight * TRANS_FACTOR * (vt_e * math.cos(rot) - vt_n * math.sin(rot))
    ty = weight * TRANS_FACTOR * (vt_e * math.sin(rot) + vt_n * math.cos(rot))

    # Symmetric Holland (1980) gradient-wind profile normalized to Vmax_s at RMW
    vmax_s = max(0.0, vmax_ms - TRANS_FACTOR * vt)
    if r_km < 1e-6 or vmax_s <= 0.0:
        vs = 0.0
    else:
        f_cor = 2.0 * OMEGA * math.sin(math.radians(abs(center_lat)))
        x = (rmw / r_km) ** b_val
        term = 0.0 if x > 700.0 else x * math.exp(1.0 - x)
        rmw_m, r_m = rmw * 1000.0, r_km * 1000.0
        c_val = vmax_s * vmax_s + f_cor * rmw_m * vmax_s
        vs = max(0.0, math.sqrt(max(0.0, c_val * term + (0.5 * f_cor * r_m) ** 2)) - 0.5 * f_cor * r_m)

    # Combine tangential + inward radial (inflow) + translation vectors
    a_rad, b_rad = math.radians(inflow_angle(r_km, rmw)), math.radians(brg)
    ur_e, ur_n = math.sin(b_rad), math.cos(b_rad)
    ut_e, ut_n = hemi * (-math.cos(b_rad)), hemi * math.sin(b_rad)
    vx = vs * (math.cos(a_rad) * ut_e - math.sin(a_rad) * ur_e) + tx
    vy = vs * (math.cos(a_rad) * ut_n - math.sin(a_rad) * ur_n) + ty
    speed = math.hypot(vx, vy)
    from_deg = math.degrees(math.atan2(-vx, -vy)) % 360.0 if speed > 1e-9 else 0.0
    return speed, from_deg


def _interp_lon(lon0, lon1, frac):
    dlon = (lon1 - lon0 + 180.0) % 360.0 - 180.0
    return (lon0 + frac * dlon + 180.0) % 360.0 - 180.0


def _sample_storm(storm, site_lat, site_lon, step_min=STEP_MIN):
    """Yield `(t, dist_km, center_lat, center_lon, vt_e, vt_n, speed_ms, from_deg)` on a uniform `step_min` grid near the site."""
    fixes = storm["fixes"]
    if not any(distance_bearing(f[2], f[3], site_lat, site_lon)[0] <= SEARCH_KM + 250.0 for f in fixes):
        return
    if len(fixes) == 1:
        t, status, lat, lon, vmax, _, rmw = fixes[0]
        d, _ = distance_bearing(lat, lon, site_lat, site_lon)
        if d <= SEARCH_KM and status in TROPICAL:
            spd, wdir = vortex_wind(site_lat, site_lon, lat, lon, vmax, 0.0, 0.0, rmw)
            yield (t, d, lat, lon, 0.0, 0.0, spd, wdir)
        return
    step = dt.timedelta(minutes=step_min)
    t_start, t_end = fixes[0][0], fixes[-1][0]
    k, n_segs = 0, len(fixes) - 1
    t = t_start
    while t <= t_end:
        while k < n_segs - 1 and fixes[k + 1][0] < t:
            k += 1
        t0, _, lat0, lon0, v0, _, rmw0 = fixes[k]
        t1, _, lat1, lon1, v1, _, rmw1 = fixes[k + 1]
        if (distance_bearing(lat0, lon0, site_lat, site_lon)[0] <= SEARCH_KM + 250.0
                or distance_bearing(lat1, lon1, site_lat, site_lon)[0] <= SEARCH_KM + 250.0):
            dt_s = (t1 - t0).total_seconds()
            status = fixes[k + 1][1] if t >= t1 else fixes[k][1]
            if dt_s > 0 and status in TROPICAL:
                vt_e, vt_n = _motion(fixes, k)
                f = (t - t0).total_seconds() / dt_s
                lat = lat0 + f * (lat1 - lat0)
                lon = _interp_lon(lon0, lon1, f)
                vmax = v0 + f * (v1 - v0)
                rmw = (rmw0 + f * (rmw1 - rmw0)) if (rmw0 and rmw1) else (rmw0 or rmw1)
                d, _ = distance_bearing(lat, lon, site_lat, site_lon)
                if d <= SEARCH_KM:
                    spd, wdir = vortex_wind(site_lat, site_lon, lat, lon, vmax, vt_e, vt_n, rmw)
                    yield (t, d, lat, lon, vt_e, vt_n, spd, wdir)
        t += step


def _motion(fixes, k):
    """Storm motion `(east, north)` in m/s over segment `k`, widened to at least `MOTION_SPAN`: a fix a few minutes from another
    turns the 0.1 deg rounding of positions into a large false speed."""
    i, j = k, k + 1
    while fixes[j][0] - fixes[i][0] < MOTION_SPAN and (i > 0 or j < len(fixes) - 1):
        if i > 0:
            i -= 1
        else:
            j += 1
    km, bearing = distance_bearing(fixes[i][2], fixes[i][3], fixes[j][2], fixes[j][3])
    speed = km * 1000.0 / (fixes[j][0] - fixes[i][0]).total_seconds()
    return speed * math.sin(math.radians(bearing)), speed * math.cos(math.radians(bearing))


def analyze_storm(storm, site_lat, site_lon, min_speed_ms, step_min=STEP_MIN):
    """Analyze one storm passage at `(site_lat, site_lon)`. Return None if speed never reaches `min_speed_ms`."""
    samples = list(_sample_storm(storm, site_lat, site_lon, step_min))
    hits = [idx for idx, s in enumerate(samples) if s[6] >= min_speed_ms]
    if not hits:
        return None
    step_h = step_min / 60.0
    peak_at = max(range(len(samples)), key=lambda idx: samples[idx][6])
    peak = samples[peak_at]
    # The visit is the unbroken run of samples around the peak: turning is not carried across time out of range or not tropical.
    step = dt.timedelta(minutes=step_min)
    lo = hi = peak_at
    while lo > 0 and samples[lo][0] - samples[lo - 1][0] == step:
        lo -= 1
    while hi < len(samples) - 1 and samples[hi + 1][0] - samples[hi][0] == step:
        hi += 1
    visit = [idx for idx in hits if lo <= idx <= hi]
    first, last = visit[0], visit[-1]
    ca = min(samples, key=lambda s: s[1])
    near = min(samples[lo : hi + 1], key=lambda s: s[1])  # the side is of the visit, as the turning is
    _, brg_c_to_s = distance_bearing(near[2], near[3], site_lat, site_lon)
    heading = math.degrees(math.atan2(near[4], near[5])) % 360.0 if math.hypot(near[4], near[5]) > 1e-6 else 0.0
    track_side = "right" if angle_diff(brg_c_to_s, heading) >= 0.0 else "left"

    # Integrate rotation across every step from first to last damaging wind of the visit (including any eye lull)
    net_turn = sum(angle_diff(samples[idx + 1][7], samples[idx][7]) for idx in range(first, last))
    turn_kind = "veering" if net_turn > TURN_EPS_DEG else "backing" if net_turn < -TURN_EPS_DEG else "steady"
    span_h = (samples[last][0] - samples[first][0]).total_seconds() / 3600.0 + step_h
    sector_hours = {s: 0.0 for s in SECTORS}
    for idx in hits:
        sector_hours[sector(samples[idx][7])] += step_h
    return {
        "id": storm["id"],
        "name": storm["name"],
        "year": storm["year"],
        "closest_km": round(ca[1], 1),
        "track_side": track_side,
        "peak_speed_ms": round(peak[6], 2),
        "peak_dir_deg": round(peak[7], 1),
        "peak_sector": sector(peak[7]),
        "peak_time": peak[0].strftime("%Y-%m-%dT%H:%MZ"),
        "damaging_hours": round(len(hits) * step_h, 2),
        "span_hours": round(span_h, 2),
        "start_dir_deg": round(samples[first][7], 1),
        "end_dir_deg": round(samples[last][7], 1),
        "net_turn_deg": round(net_turn, 1),
        "turn_kind": turn_kind,
        "sector_hours": {k: round(v, 3) for k, v in sector_hours.items() if v > 0},
    }


def _group_turning(passages):
    if not passages:
        return {"storms": 0}
    turns = [p["net_turn_deg"] for p in passages]
    durs = [p["damaging_hours"] for p in passages]
    spans = [p["span_hours"] for p in passages]
    return {
        "storms": len(passages),
        "veering": sum(p["turn_kind"] == "veering" for p in passages),
        "backing": sum(p["turn_kind"] == "backing" for p in passages),
        "steady": sum(p["turn_kind"] == "steady" for p in passages),
        "median_turn_deg": round(median(turns), 1),
        "min_turn_deg": round(min(turns), 1),
        "max_turn_deg": round(max(turns), 1),
        "median_damaging_hours": round(median(durs), 2),
        "median_span_hours": round(median(spans), 2),
    }


def analyze(storms, site_lat, site_lon, min_speed_ms, step_min=STEP_MIN):
    """Run the vortex model over all `storms` at `(site_lat, site_lon)` and summarize direction distributions and turning."""
    if not (-90.0 <= site_lat <= 90.0) or not (-180.0 <= site_lon <= 180.0):
        raise StormsError(f"coordinates out of range: lat={site_lat}, lon={site_lon}")
    if min_speed_ms <= 0:
        raise StormsError("speed threshold must be above 0")
    passages = [p for s in storms if (p := analyze_storm(s, site_lat, site_lon, min_speed_ms, step_min))]
    total_h = sum(p["damaging_hours"] for p in passages)
    sec_h = {s: round(sum(p["sector_hours"].get(s, 0.0) for p in passages), 2) for s in SECTORS}
    peak_n = {s: sum(p["peak_sector"] == s for p in passages) for s in SECTORS}
    years = [s["year"] for s in storms]
    return {
        "lat": site_lat,
        "lon": site_lon,
        "min_speed_ms": round(min_speed_ms, 2),
        "min_speed_kt": round(min_speed_ms / KT, 1),
        "years": [min(years), max(years)] if years else [],
        "storms_read": len(storms),
        "storms_damaging": len(passages),
        "total_damaging_hours": round(total_h, 2),
        "median_damaging_hours": round(median([p["damaging_hours"] for p in passages]), 2) if passages else 0.0,
        "mean_damaging_hours": round(total_h / len(passages), 2) if passages else 0.0,
        "sector_hours": sec_h,
        "sector_share": {s: round(sec_h[s] / total_h, 4) if total_h else 0.0 for s in SECTORS},
        "peak_counts": peak_n,
        "peak_share": {s: round(peak_n[s] / len(passages), 4) if passages else 0.0 for s in SECTORS},
        "by_track_side": {side: _group_turning([p for p in passages if p["track_side"] == side]) for side in ("right", "left")},
        "passages": passages,
    }


def render(result):
    """Render an `analyze` result as plain text."""
    yrs = f"{result['years'][0]}-{result['years'][1]}" if result["years"] else "none"
    lines = [
        USE,
        f"Point: {result['lat']:.3f} deg N, {result['lon']:.3f} deg E; threshold >= {result['min_speed_kt']:.1f} kt "
        f"({result['min_speed_ms']:.1f} m/s, 1-min mean at 10 m).",
        'Directions are meteorological (where wind blows FROM; add 180 deg for toward). Model: docs/study-methods.md "Storms".',
        f"Record: {yrs}, {result['storms_read']} storms read, {result['storms_damaging']} with damaging winds "
        f"({result['total_damaging_hours']:.1f} h total, median {result['median_damaging_hours']:.1f} h, "
        f"mean {result['mean_damaging_hours']:.1f} h per passage).",
    ]
    if not result["storms_damaging"]:
        return "\n".join(lines) + "\n"
    lines += ["", "Direction (from)   Damaging hours    Share    Peak storms    Share"]
    for s in SECTORS:
        lines.append(
            f"  {s:<4s}             {result['sector_hours'][s]:8.1f} h     {result['sector_share'][s] * 100:5.1f}%"
            f"        {result['peak_counts'][s]:4d}       {result['peak_share'][s] * 100:5.1f}%"
        )
    lines += ["", "Turning during damaging winds (+ veering/CW, - backing/CCW):"]
    groups = (
        ("point right of track", result["by_track_side"]["right"]),
        ("point left of track", result["by_track_side"]["left"]),
    )
    for label, g in groups:
        if not g["storms"]:
            lines.append(f"  {label:<22s}  0 storms")
        else:
            lines.append(
                f"  {label:<22s}  n={g['storms']:3d}  veer/back/steady {g['veering']}/{g['backing']}/{g['steady']}  "
                f"median turn {g['median_turn_deg']:+6.1f} deg ({g['min_turn_deg']:+.0f} to {g['max_turn_deg']:+.0f})  "
                f"over {g['median_span_hours']:.1f} h (damaging, all visits, {g['median_damaging_hours']:.1f} h)"
            )
    return "\n".join(lines) + "\n"


def _add_args(parser):
    parser.add_argument("hurdat2", help="path to a NOAA HURDAT2 best-track text file")
    parser.add_argument("--lat", type=float, required=True, help="latitude in degrees north (negative south)")
    parser.add_argument("--lon", type=float, required=True, help="longitude in degrees east (negative west)")
    parser.add_argument("--min-speed", default="50 kt", help="damaging-wind threshold (1-min mean at 10 m), e.g. '50 kt' or '25 m/s'")
    parser.add_argument("--since", type=int, help="ignore storms before this year")
    parser.add_argument("--json", action="store_true", help="print the summary and every passing storm as JSON")
    return parser


def add_parser(sub, run):
    c = sub.add_parser("storms", help="wind directions and turning of passing tropical cyclones at a point from a NOAA HURDAT2 file")
    c.set_defaults(run=run)
    return _add_args(c)


def run(args):
    storms = parse_hurdat2(args.hurdat2, since=args.since)
    result = analyze(storms, args.lat, args.lon, parse_speed(args.min_speed))
    sys.stdout.write(json.dumps(result, indent=2) + "\n" if args.json else render(result))
    return 0


def main(argv=None):
    ap = _add_args(argparse.ArgumentParser(prog="tools.house.storms"))
    try:
        return run(ap.parse_args(argv))
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
