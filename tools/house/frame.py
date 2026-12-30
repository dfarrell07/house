"""`python3 -m tools.house frame`: posts, beams and braces as lines between nodes, in JSON for a program that works out forces.

Metres, z up, and a plan point (x, y) is at (x, -y), as in the IFC file. It is the house as it will stand. Each piece keeps its own axis
where it is and nodes of its own, and where the spec links it to another, a joint names a node on both and how far they are apart: nothing
is moved to make lines meet. What nobody measured is null and in `missing`, or its element in `left_out` (docs/outputs.md "Frame")."""

import json
import math
from itertools import pairwise
from operator import mul

from . import geometry, phase, query, supports, units

SCHEMA_VERSION = 1
KIND = {"posts": "post", "beams": "beam", "braces": "brace"}
WELD_M = supports.POINT_M / 2  # nodes nearer than this along one piece are one
STEP_M = 0.5  # a piece that lies along what carries it or what it ties has a joint for each such length
MOST = 20  # but no more than this


class _Line:
    """One straight piece: a post, a brace, or one beam of a row, and where along it the joints are."""

    def __init__(self, name, start, end):
        self.name, self.start, self.end = name, start, end
        self.long, self.stops = math.dist(start, end), []

    def point(self, at):
        return tuple(a + (b - a) * at / self.long for a, b in zip(self.start, self.end, strict=True))

    def nearest(self, p):
        """How far along it is nearest to a point."""
        return min(max(dot(less(p, self.start), less(self.end, self.start)) / self.long, 0.0), self.long)

    def passes(self, other):
        """How far along it is nearest to another line; None where the two run side by side, less than 1 cm out of line."""
        u, v, w = less(self.end, self.start), less(other.end, other.start), less(self.start, other.start)
        a, b, c, d, e = dot(u, u), dot(u, v), dot(v, v), dot(u, w), dot(v, w)
        if (slant := a * c - b * b) < supports.GAP_M**2 * max(a, c):
            return None
        there = (b * min(max((b * e - c * d) / slant, 0.0), 1.0) + e) / c
        return self.nearest(other.point(min(max(there, 0.0), 1.0) * other.long))

    def meets(self, other):
        """How far along it its joints with another line are: where the two pass nearest, or all along where they run side by side."""
        at = self.passes(other)
        return _spread(*sorted(map(self.nearest, (other.start, other.end)))) if at is None else [at]

    def apart(self, other):
        """How far apart the two are there."""
        p = self.point(self.meets(other)[0])
        return math.dist(p, other.point(other.nearest(p)))

    def nodes(self):
        """How far along its nodes are, and which of them each stop is."""
        kept, which = [], {}
        for at in sorted({0.0, self.long, *self.stops}):
            if not kept or at - kept[-1] >= WELD_M:
                kept.append(at)
            which[at] = len(kept) - 1
        kept[-1] = self.long if self.long - kept[-1] < WELD_M else kept[-1]
        return kept, which


def less(p, q):
    return [a - b for a, b in zip(p, q, strict=True)]


def dot(p, q):
    return sum(map(mul, p, q))


def _spread(low, high):
    """Where the joints are on a stretch where two pieces meet: in the middle of it, or spread evenly over a long one."""
    count = min(max(round((high - low) / STEP_M), 1), MOST)
    return [low + (high - low) * (n + 0.5) / count for n in range(count)]


def _beams_meet(eid, to, lines, elements):
    """A beam rests where its axis passes that of what carries it, or along the stretch where it lies on it."""
    for own, number, low, high in supports.crossings(eid, to, elements):
        line, stops = lines[eid][own], _spread(low, high)
        if to in lines and len(stops) == 1 and (at := line.passes(lines[to][number])) is not None:
            stops = [min(max(at, low), high)]
        yield from ((line, at, number) for at in stops)


def _brace_meets(eid, to, lines, elements):
    """A brace is fastened where its axis passes nearest to that of a post, a brace or each beam of a row within reach, or along the stretch
    where they run side by side; at the end next to a slab; and along a wall."""
    line, = lines[eid]
    if to in lines:
        near = [n for n in supports.met(eid, to, elements) if abs(supports.gap(eid, to, elements, n)) <= supports.OFF_M]
        for number in near or [min(range(len(lines[to])), key=lambda n: line.apart(lines[to][n]))]:
            yield from ((line, at, number) for at in line.meets(lines[to][number]))
    elif elements[to][0] == "slabs":
        if (top := supports.top_of(to, elements)) is not None:
            yield line, 0.0 if abs(line.start[2] - top) <= abs(line.end[2] - top) else line.long, 0
    else:
        steep = line.long / math.dist(line.start[:2], line.end[:2])  # a crossing is measured on the plan
        for *_, low, high in supports.crossings(eid, to, elements):
            yield from ((line, at * steep, 0) for at in _spread(low, high))


def _meetings(eid, to, lines, elements):
    """(line of `eid`, how far along it, which line of `to`) wherever an element meets what it is on or tied to; nothing where one of the
    two has no place or goes, or each may be drawn in a frame of its own."""
    if to not in elements or not lines[eid] or lines.get(to) == [] or _building(eid, elements) != _building(to, elements):
        return []
    if elements[eid][0] == "posts":  # with its foot, on every beam of a row that is under it
        return [(lines[eid][0], 0.0, number) for number in (supports.met(eid, to, elements) if to in lines else [0])]
    return list((_beams_meet if elements[eid][0] == "beams" else _brace_meets)(eid, to, lines, elements))


def _building(eid, elements):
    return elements[elements[eid][1]["level"]][1]["building"]


def _size(item, key):
    found = units.size(item, key)
    return None if found is None else round(float(found), 9)


def _section(kind, item, line):
    """The width lies along `across`, the depth square to it and to the length: of a beam that is its height."""
    if kind != "posts":
        dx, dy, _ = less(line.end, line.start)
        across = -dy / math.hypot(dx, dy), dx / math.hypot(dx, dy), 0.0
    else:
        turn = math.radians(geometry.rotation(item))
        across = math.cos(turn), -math.sin(turn), 0.0
    return {"shape": item.get("shape", "rect"), "width": _size(item, "width"),
            "depth": _size(item, "height" if kind == "beams" else "depth"), "across": [round(v, 9) + 0.0 for v in across]}


def _end(eid, to, at, elements):
    """What is known of a place where the frame ends: on a slab, at a wall, in the ground, or, with `on` null, on something not named."""
    kind, item, *_ = elements[eid]
    under = elements[to][1] if to else {}
    top = supports.top_of(to, elements) if to else None
    form = under.get("form") if to else "pile" if item.get("form") == "pile" else None
    found = {"of": eid, "on": to, "form": "wall" if to and elements[to][0] == "walls" else form,
             "above": None if top is None else geometry.micro(at[2] - top), "carried_by": list(under.get("on", []))}
    if kind == "posts":
        ground, base = supports.ground_of(item, elements), at[2] if "on" in item or "base" in item else None
        found |= {"ground": None if ground is None else geometry.micro(ground), "base": None if base is None else geometry.micro(base),
                  "in_ground": None if None in (ground, base) else geometry.micro(max(ground - base, 0.0))}
    return found


def lacks(kind, item, elements):
    """The fields of an element that a model needs and nobody wrote."""
    footed = "on" not in item or any(elements[to][1].get("form") == "footing" for to in item["on"] if to in elements)
    more = ("material", *(["ground"] if kind == "posts" and footed else []))
    return [*supports.unmeasured(kind, item), *(key for key in more if key not in item)]


def _how(eid, to, number, elements):
    """What a brace ties it pushes and pulls; what lies over its support only pushes; what is beside it hangs on its fastening, of which the
    spec says nothing. `gap` is there where the two do not touch in height."""
    if to is None:
        return {"how": None, "fastening": None}
    how = "tied" if elements[eid][0] == "braces" else {True: "rests", False: "beside", None: None}[supports.lies_on(eid, to, elements)]
    gap = supports.gap(eid, to, elements, number)
    return {"how": how, "fastening": None, **({"gap": geometry.micro(gap)} if abs(gap) > supports.GAP_M else {})}


def _doubts(eid, own, elements):
    """What leaves it open whether a piece is held, in words."""
    stops = own[0].stops if own and elements[eid][0] == "braces" else []
    free = stops and max(stops) - min(stops) <= own[0].long / 2 + supports.GAP_M
    return supports.unheld(eid, elements) + (["an end of it is free: all that it is tied to is in one half of it"] if free else [])


def build(house_dir, kinds, state=None):
    """The frame as a plain dict (`render` makes the text); `state` names the future state `house_dir` holds. The caller checks the spec
    first; a link to what is to be demolished is one that is missing."""
    house, every = query.meta(house_dir), query.plain_index(house_dir, kinds)
    gone = {eid for eid, (kind, item, _) in every.items() if kind in supports.LINKS and phase.status(item, every) == "demolish"}
    elements = {eid: found for eid, found in every.items() if eid not in gone}
    lines, missing, joints, ends, linked = {}, [], [], [], set()
    for eid, (kind, item, _) in elements.items():
        if kind in KIND:
            axes = [[(x, -y, z) for x, y, z in axis] for axis in supports.axes(eid, elements)]
            lines[eid] = [_Line(f"{eid}/{n}" if len(axes) > 1 else eid, *axis) for n, axis in enumerate(axes, 1)]
            missing += [{"element": eid, "field": key} for key in lacks(kind, item, elements)]
    for eid, own in lines.items():
        kind, item, _ = elements[eid]
        key, held = supports.LINKS[kind], set()
        for to in item.get(key, []):
            if (to, eid) in linked:  # two braces that name each other are fastened once
                continue
            found = _meetings(eid, to, lines, elements)
            missing += [] if found else [{"element": eid, "field": key, "link": to}]
            linked |= {(eid, to)} if found else set()
            how = {number: _how(eid, to, number, elements) for number in {number for *_, number in found}}
            for line, at, number in found:
                held.add(line)
                line.stops.append(at)
                if to in lines:
                    other = lines[to][number]
                    other.stops.append(there := other.nearest(line.point(at)))
                    joints.append((eid, line, at, to, other, there, how[number]))
                else:
                    ends.append((eid, line, at, to, how[number]))
        missing += [{"element": eid, "field": key, "line": n} for n, line in enumerate(own, 1) if held and line not in held]
        if kind == "posts" and own:
            ends += [] if "on" in item else [(eid, own[0], 0.0, None, _how(eid, None, 0, elements))]
            ground = supports.ground_of(item, elements)
            own[0].stops += [] if ground is None else [min(max(ground - own[0].start[2], 0.0), own[0].long)]
    return {**({"state": state} if state else {}), "frame_version": SCHEMA_VERSION, "units": "m",
            "house": {k: house.get(k) for k in ("id", "uuid", "name")}, **_drawn(lines, joints, ends, elements),
            "load_paths": [{"element": eid, "form": item.get("form"), "on": list(item.get("on", []))}
                           for eid, (kind, item, _) in elements.items() if kind in ("slabs", "walls", "roofs")],
            "missing": missing,
            "doubts": [{"element": eid, "doubt": doubt} for eid, own in lines.items() for doubt in _doubts(eid, own, elements)],
            "left_out": [eid for eid, own in lines.items() if not own],
            "touches_without_a_link": {eid: beams for eid in lines if (beams := supports.unlinked(eid, elements))},
            "demolish": [eid for eid in every if eid in gone and every[eid][0] in KIND]}


def _drawn(lines, joints, ends, elements):
    """The nodes, each of one piece alone, the members between them, the joints and the supports."""
    where, nodes, members, node = {}, [], [], {}
    for eid, own in lines.items():
        kind, item, _ = elements[eid]
        for number, line in enumerate(own, 1):
            stops, which = line.nodes()
            ids = [f"{line.name}:{n}" for n in range(len(stops))]
            node |= {(line, at): ids[n] for at, n in which.items()}
            where |= {name: tuple(map(geometry.micro, line.point(at))) for name, at in zip(ids, stops, strict=True)}
            nodes += [{"id": name, "building": _building(eid, elements), **dict(zip("xyz", where[name], strict=True))} for name in ids]
            alike = {"of": eid, "line": number, "kind": "pile" if item.get("form") == "pile" else KIND[kind],
                     "section": _section(kind, item, line), "material": item.get("material"), "pulls_only": item.get("pulls_only", False)}
            members += [{"id": f"{line.name}/{n}", "from": a, "to": b, **alike} for n, (a, b) in enumerate(pairwise(ids), 1)]
    out = []
    for eid, line, at, to, other, there, how in joints:
        a, b = node[line, at], node[other, there]
        out.append({"of": eid, "node": a, "to": to, "to_node": b, "offset": list(map(geometry.micro, less(where[a], where[b]))), **how})
    return {"nodes": nodes, "members": members, "joints": out,
            "supports": [{"node": node[line, at], **_end(eid, to, line.point(at), elements), **how} for eid, line, at, to, how in ends]}


def render(house_dir, kinds, state=None):
    return json.dumps(build(house_dir, kinds, state), indent=2, sort_keys=True, ensure_ascii=True, allow_nan=False) + "\n"
