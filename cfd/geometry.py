"""Triangles for the mesher from the glTF that tools.house writes, turned so that the wind blows along +x. x, y, z up, metres."""

import json
import math
import struct
from pathlib import Path

PATCHES = {"walls": "walls", "roofs": "roof", "slabs": "floor", "posts": "posts"}


def triangles(glb):
    """(patch, node name, three points) for each triangle of a .glb of `tools.house.gltf`."""
    size = struct.unpack_from("<I", glb, 12)[0]
    doc, data = json.loads(glb[20:20 + size]), glb[28 + size:]

    def read(index):
        accessor = doc["accessors"][index]
        view = doc["bufferViews"][accessor["bufferView"]]
        start = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
        return [struct.unpack_from("<3f", data, start + view.get("byteStride", 12) * n) for n in range(accessor["count"])]

    def walk(index, origin):
        node = doc["nodes"][index]
        at = [a + b for a, b in zip(origin, node.get("translation", (0, 0, 0)), strict=True)]
        kind = node.get("extras", {}).get("kind")
        if "mesh" in node and kind in PATCHES:
            for part in doc["meshes"][node["mesh"]]["primitives"]:
                points = [[p + q for p, q in zip(point, at, strict=True)] for point in read(part["attributes"]["POSITION"])]
                if "indices" in part:
                    raise ValueError("indexed meshes are not read")
                for n in range(0, len(points), 3):
                    yield PATCHES[kind], node.get("name", ""), [(x, -y, h) for x, h, y in points[n:n + 3]]
        for child in node.get("children", []):
            yield from walk(child, at)

    for root in doc["scenes"][0]["nodes"]:
        yield from walk(root, (0, 0, 0))


def turn(point, toward, centre):
    """A wind `toward` so many degrees on the plan (90 down the page) becomes one along +x, about `centre`."""
    c, s = math.cos(math.radians(toward)), math.sin(math.radians(toward))
    x, y = point[0] - centre[0], point[1] - centre[1]
    return (x * c - y * s, x * s + y * c, point[2])


def stl(patches):
    """One ASCII STL with a solid for each patch: name -> triangles."""
    out = []
    for name, faces in patches.items():
        out.append(f"solid {name}")
        for face in faces:
            out.append("facet normal 0 0 0\nouter loop")
            out += [f"vertex {x:.5f} {y:.5f} {z:.5f}" for x, y, z in face]
            out.append("endloop\nendfacet")
        out.append(f"endsolid {name}")
    return "\n".join(out) + "\n"


def bounds(patches):
    points = [p for faces in patches.values() for face in faces for p in face]
    return [min(axis) for axis in zip(*points, strict=True)], [max(axis) for axis in zip(*points, strict=True)]


def cube(side):
    """The twelve triangles of a cube that stands on the ground, centred on the origin."""
    h = side / 2
    p = [(x, y, z) for x in (-h, h) for y in (-h, h) for z in (0.0, side)]
    quads = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (1, 5, 7, 3), (0, 2, 6, 4))
    return {"cube": [[p[q[i]] for i in three] for q in quads for three in ((0, 1, 2), (0, 2, 3))]}


def stilt(toward, house=Path(__file__).parent / "stilt"):
    """(patches turned to the wind, centre) of the invented house; the ground is at z = 0 and the neighbours are one patch."""
    from tools.house import gltf, spec

    root = Path(__file__).parents[1]
    kinds = spec.load_kinds(root / "schemas" / "kinds.toml")
    found = [f for f in triangles(gltf.render(house, kinds)) if "footing" not in f[1]]  # they are in the ground
    mine = [p for _, name, face in found if "west" not in name and "north" not in name and "east" not in name for p in face]
    low = min(p[2] for _, _, face in found for p in face)
    centre = [(min(a) + max(a)) / 2 for a in list(zip(*mine, strict=True))[:2]]
    patches = {}
    for patch, name, face in found:
        own = not any(side in name for side in ("west", "north", "east"))
        patches.setdefault(patch if own else "neighbours", []).append([turn((x, y, z - low), toward, centre) for x, y, z in face])
    return patches, centre
