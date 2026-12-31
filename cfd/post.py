"""Pressure coefficients, forces, error metrics and pictures from the legacy VTK surfaces of a run."""

import math

# Fixed before any result was seen: hit rate as in VDI 3783 part 9 (there for wind speeds), with these allowances for Cp.
RELATIVE, ABSOLUTE, PASS = 0.25, 0.10, 0.66
INDEPENDENT = 0.05  # the most that Cp at a tap may change from the medium to the full mesh


def vtk(text):
    """(points, faces, p of each face) of a legacy ASCII VTK surface."""
    words = text.split()

    def take(start, count):
        return words[start:start + count]

    at = words.index("POINTS")
    count = int(words[at + 1])
    flat = [float(w) for w in take(at + 3, 3 * count)]
    points = [tuple(flat[n:n + 3]) for n in range(0, len(flat), 3)]
    at = words.index("POLYGONS")
    faces, i = [], at + 3
    for _ in range(int(words[at + 1])):
        size = int(words[i])
        faces.append([int(w) for w in take(i + 1, size)])
        i += size + 1
    data = words.index("CELL_DATA")
    at = next(n for n in range(data, len(words) - 3) if words[n] == "p" and words[n + 1] == "1")
    return points, faces, [float(w) for w in take(at + 4, len(faces))]


def cells(surface, q):
    """(corners, middle, area vector out of the building, Cp) of each face. p is kinematic; `q` is half the speed squared."""
    points, faces, pressure = surface
    out = []
    for face, p in zip(faces, pressure, strict=True):
        corners = [points[n] for n in face]
        middle = tuple(sum(axis) / len(corners) for axis in zip(*corners, strict=True))
        area = [0.0, 0.0, 0.0]
        for a, b in zip(corners, corners[1:] + corners[:1], strict=True):
            for i in range(3):
                j, k = (i + 1) % 3, (i + 2) % 3
                area[i] += (a[j] * b[k] - a[k] * b[j]) / 2
        # the patch faces of OpenFOAM point out of the air, so into the building
        out.append((corners, middle, tuple(-v for v in area), p / q))
    return out


def force(faces, keep=lambda normal: True):
    """The force (x, y, up) for each unit of velocity pressure: -Cp times the outward area."""
    total = [0.0, 0.0, 0.0]
    for _, _, area, cp in faces:
        size = math.hypot(*area)
        if size and keep([v / size for v in area]):
            total = [t - cp * v for t, v in zip(total, area, strict=True)]
    return total


def centreline(faces, side):
    """(s, Cp) over a cube along its middle: s 0 to 1 up the windward face, 1 to 2 over the roof, 2 to 3 down the lee."""
    found = []
    for corners, (x, _, z), area, cp in faces:
        if not min(c[1] for c in corners) - 1e-6 <= 0 <= max(c[1] for c in corners) + 1e-6:
            continue
        size = math.hypot(*area) or 1.0
        if area[2] / size > 0.9:
            found.append((1 + (x / side + 0.5), cp))
        elif abs(area[0] / size) > 0.9:
            found.append((z / side if area[0] < 0 else 3 - z / side, cp))
    return sorted(found)


def at(line, s):
    """Cp at `s` along a sorted (s, Cp) line."""
    if s <= line[0][0]:
        return line[0][1]
    for (a, u), (b, v) in zip(line, line[1:], strict=False):
        if s <= b:
            return u + (v - u) * (s - a) / ((b - a) or 1.0)
    return line[-1][1]


def metrics(measured, computed):
    """Hit rate, FAC2 (same sign and within a factor of two), mean and root mean square error."""
    pairs = list(zip(measured, computed, strict=True))
    n = len(pairs)
    return {"n": n,
            "hit_rate": sum(abs(c - m) <= max(RELATIVE * abs(m), ABSOLUTE) for m, c in pairs) / n,
            "fac2": sum(m * c > 0 and 0.5 <= c / m <= 2 for m, c in pairs) / n,
            "mean_error": sum(c - m for m, c in pairs) / n,
            "rmse": math.sqrt(sum((c - m) ** 2 for m, c in pairs) / n)}


def svg(faces, view):
    """The faces from above and one side, painted far to near, blue for suction and red for push."""
    c, s = math.cos(math.radians(view)), math.sin(math.radians(view))
    drawn = []
    for corners, _, _, cp in faces:
        flat = [(x * c - y * s, (x * s + y * c) * 0.5 - z * 0.87, (x * s + y * c) * 0.87 + z * 0.5) for x, y, z in corners]
        drawn.append((sum(p[2] for p in flat) / len(flat), flat, max(-1.0, min(1.0, cp))))
    xs, ys = ([p[i] for _, flat, _ in drawn for p in flat] for i in (0, 1))
    box = f"{min(xs) - 1} {min(ys) - 3} {max(xs) - min(xs) + 2} {max(ys) - min(ys) + 4}"
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{box}">',
           f'<text x="{min(xs)}" y="{min(ys) - 1}" font-size="1">mean Cp: blue -1, white 0, red +1</text>']
    for _, flat, cp in sorted(drawn, key=lambda d: d[0]):
        fade = round(255 * (1 - abs(cp)))
        colour = f"rgb(255,{fade},{fade})" if cp > 0 else f"rgb({fade},{fade},255)"
        out.append(f'<polygon fill="{colour}" points="' + " ".join(f"{x:.2f},{y:.2f}" for x, y, _ in flat) + '"/>')
    return "\n".join([*out, "</svg>"]) + "\n"
