"""Generate, mesh, solve in a container and post-process:  python -m cfd.run validate|house [--size smoke|coarse|medium|full]"""

import argparse
import csv
import json
import math
import shutil
import subprocess
from pathlib import Path

from cfd import case, geometry, post

IMAGE = "docker.io/opencfd/openfoam-default:2406"  # the tag has an arm64 image
BASHRC = "/usr/lib/openfoam/openfoam2406/etc/bashrc"
OUT = Path("build/cfd")
# the cube of Richards, Hoxey and Short: 6 m in the open at full scale, wind square to a face
SIDE, CUBE_SPEED, CUBE_Z0 = 6.0, 10.0, 0.01
# the invented house: a gust of 45 m/s at 10 m over open ground, the ground of TERRAIN "open" in tools/house/wind.py
GUST, TERRAIN, Z0 = 45.0, "open", 0.05
TOWARD = (0, 45, 90, 135, 180, 225, 270, 315)


def solve(folder, files, engine):
    """Writes a case, runs it unless `engine` is "none", and gives each patch's surface."""
    shutil.rmtree(folder, ignore_errors=True)
    for name, text in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text)
    if engine == "none":
        return None
    subprocess.run([engine, "run", "--rm", "--user", "0", "--entrypoint", "/bin/bash", "-v", f"{folder.resolve()}:/case",
                    "-w", "/case", IMAGE, "-c", f"source {BASHRC}; sh Allrun"], check=True)
    return {path.stem.removeprefix("p_"): post.vtk(path.read_text()) for path in folder.glob("postProcessing/surface/*/*.vtk")}


def validate(size, engine, measured):
    """Cp on the middle line of the cube; with measurements, a verdict."""
    patches = geometry.cube(SIDE)
    meshes = [size] if size != "full" else ["coarse", "medium", "full"]
    taps = [n / 10 for n in range(1, 30) if n % 10]  # s of `post.centreline`, clear of the edges
    found = {}
    for mesh in meshes:
        surfaces = solve(OUT / f"cube-{mesh}", case.files(patches, SIDE, CUBE_SPEED, CUBE_Z0, mesh), engine)
        if surfaces is None:
            continue
        line = post.centreline(post.cells(surfaces["cube"], CUBE_SPEED ** 2 / 2), SIDE)
        found[mesh] = [post.at(line, s) for s in taps]
    if not found:
        return 0
    (OUT / "cube-cp.csv").write_text("s," + ",".join(found) + "\n" + "".join(
        ",".join([f"{s}", *(f"{found[m][n]:.3f}" for m in found)]) + "\n" for n, s in enumerate(taps)))
    passed = True
    if "full" in found:
        change = max(abs(a - b) for a, b in zip(found["medium"], found["full"], strict=True))
        passed = change <= post.INDEPENDENT
        print(f"mesh independence: Cp changes by at most {change:.3f} (limit {post.INDEPENDENT}): {'PASS' if passed else 'FAIL'}")
    if not measured.exists():
        print(f"NOT VALIDATED: no measurements at {measured} (columns s,cp); computed values are in {OUT / 'cube-cp.csv'}")
        return 2
    if "full" not in found:
        print("no verdict below --size full")
        return 2
    with measured.open() as f:
        rows = [(float(row["s"]), float(row["cp"])) for row in csv.DictReader(f)]
    finest = [post.at(line, s) for s, _ in rows]
    result = post.metrics([cp for _, cp in rows], finest)
    passed = passed and result["hit_rate"] >= post.PASS
    print(json.dumps(result), f"\nhit rate at least {post.PASS}, and the mesh test: {'PASS' if passed else 'FAIL'}"
          "\n(Cp is over the outlet pressure and the inflow speed, not those where the body stands: see cfd/README.md)")
    return 0 if passed else 1


def table(toward):
    """The forces of tools.house.wind on the main building at a pressure of 1, at their least and most; its gust pressure and height."""
    from tools.house import query, spec, wind

    kinds = spec.load_kinds(Path(__file__).parents[1] / "schemas" / "kinds.toml")
    elements = query.plain_index(Path(__file__).parent / "stilt", kinds)
    here, _ = wind.parts(elements)["bld-main"]
    (_, _, ground), square = wind.place(elements)["bld-main"]
    blown = wind.blow(here, ground, square, toward)
    out = {}
    for end in (0, 1):
        lifting = wind.stronger(blown, dict.fromkeys(wind.RANGES, end))  # along a diagonal, of one of the two winds beside it
        for n, _, least, most, of in blown:
            x, y, up = (least, most)[end]
            # in the plan's frame y is down the page; turned with the wind, +x is along it
            force = (*geometry.turn((x, -y, 0), toward, (0, 0))[:2], up if of == lifting else 0.0)
            kind = {"wall": "walls", "roof": "roof", "floor": "floor", "bar": "posts"}[here[n]["kind"]]
            total = out.setdefault(kind, [[0.0] * 3, [0.0] * 3])[end]
            total[:] = [t + v for t, v in zip(total, force, strict=True)]
    high = wind.height(here, ground)
    return out, wind.pressure(high, TERRAIN, GUST), high


def house(size, engine, ways):
    """The invented house for each wind: mean Cp, the force on each patch beside that of the code, and a picture."""
    from tools.house import wind

    report = {}
    for toward in ways:
        patches, _ = geometry.stilt(toward)
        mine = [name for name in patches if name != "neighbours"]
        codes, q, high = table(toward)
        # the mean wind at that height in the same storm: the gust pressure of the code over its ratio to the mean one
        speed = math.sqrt(q / wind.HALF_AIR / (1 + 7 / math.log(high / Z0)))
        folder = OUT / f"house-{size}-{toward:03d}"
        surfaces = solve(folder, case.files(patches, high, round(speed, 2), Z0, size), engine)
        if surfaces is None:
            continue
        faces = {name: post.cells(surface, speed ** 2 / 2) for name, surface in surfaces.items()}
        rows = {}
        for name in mine:
            keep = (lambda normal: normal[2] < -0.9) if name == "floor" else (lambda normal: True)
            rows[name] = {"cfd_newtons": [round(v * q) for v in post.force(faces.get(name, []), keep)],
                          "code_newtons_least_most": [[round(v * q) for v in end] for end in codes.get(name, [])]}
        report[toward] = {"gust_pressure_pa": round(q), "forces_along_across_up": rows}
        (folder / "cp.csv").write_text("patch,x,y,z,area,cp\n" + "".join(
            f"{name},{m[0]:.3f},{m[1]:.3f},{m[2]:.3f},{math.hypot(*a):.4f},{cp:.4f}\n"
            for name in faces for _, m, a, cp in faces[name]))
        everything = [face for name in faces for face in faces[name]]
        for view in (30, 210):
            (folder / f"cp-{view}.svg").write_text(post.svg(everything, view))
        print(toward, json.dumps(report[toward]))
    if report:
        (OUT / f"house-{size}.json").write_text(json.dumps(report, indent=1))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("what", choices=("validate", "house"))
    parser.add_argument("--size", default="smoke", choices=case.SIZES)
    parser.add_argument("--engine", default="podman", help='"none" writes the cases and runs nothing')
    parser.add_argument("--toward", type=int, nargs="+", default=TOWARD, help="where the wind goes, degrees on the plan")
    parser.add_argument("--measured", type=Path, default=OUT / "measured.csv")
    args = parser.parse_args(argv)
    OUT.mkdir(parents=True, exist_ok=True)
    if args.what == "validate":
        return validate(args.size, args.engine, args.measured)
    return house(args.size, args.engine, args.toward)


if __name__ == "__main__":
    raise SystemExit(main())
