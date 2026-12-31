"""Where the loads of a study come down on the frame of a state (tools/house/frame.py), and what stands in the way of figures: `State`."""

import math
from bisect import bisect
from itertools import accumulate, pairwise
from typing import NamedTuple

from . import flood, frame, gaps, geometry, quantities, query, solve, states, study_file, supports, units, wind
from .frame import dot, less
from .links import reach
from .study_file import StudyError

STRIPS, STEPS = 1000, 12  # a load is laid out in this many strips along the beams, in so many steps each or more
NEAREST = 5_000_000  # but looks at no more than about this many beams in all, a second or two
TURNS = 1e-4  # m2: what a place takes of a moment as a turn, next to what it takes as a force
UNNAMED_M = 0.005  # layers, each rounded by its maker, may add up to this much less than what they make


def short(value, digits=3, least=1e-6):
    """A number without the noise of the last digits, and 0 below `least`, so that the same study gives the same bytes."""
    return 0.0 if abs(value) < least else float(f"{value:.{digits}g}")


class Blowing(NamedTuple):
    """The winds of a study, for all of its states."""

    building: str
    ground: float  # the elevation from which the height of the house counts
    square: float  # a way square to its walls, in degrees on the plan
    ways: list  # all that a wind of the study goes


class _StiffFloor(NamedTuple):
    id: str
    places: list  # the nodes that it holds together
    beams: set  # that carry it, by way of other beams too


class _Line:
    """One post or one beam of a row in the model: its bars in order, and where it rests; a post takes its load at its top."""

    def __init__(self, bars, model):
        self.bars, nodes = bars, {bars[0].a, *(bar.b for bar in bars)}
        self.beam = bars[0].kind == "beam"
        self.start, self.end = model.at[bars[0].a], model.at[bars[-1].b]
        self.stops = list(accumulate(math.dist(model.at[bar.a], model.at[bar.b]) for bar in bars))
        rests = {k.b for k in model.links if k.of == bars[0].of and k.b in nodes} if self.beam else {bars[-1].b}
        self.rests = sorted(rests, key=lambda n: (math.dist(self.start, model.at[n]), n))
        self.halfway = [math.dist(self.start, model.at[a]) / 2 + math.dist(self.start, model.at[b]) / 2 for a, b in pairwise(self.rests)]


def _over(parting, a, b):
    """(which stretch, its part of 1) of what lies evenly from a to b on a line that is parted there."""
    a, b = sorted((a, b))
    if b - a < 1e-9:
        return [(bisect(parting, a), 1.0)]
    edges = [a, *(at for at in parting if a < at < b), b]
    return [(n, (q - p) / (b - a)) for n, (p, q) in enumerate(pairwise(edges), bisect(parting, a))]


def _laid(rings, lines):
    """Share out what the convex `rings` cover to the nearest line: (line, from where to where along it, share), the shares adding up to 1.
    In narrow strips along the first beam, so that each of a row gets its due."""
    ways = [solve.unit(less(one.end, one.start)) for one in lines if one.beam]
    (x, y, *_), out = ways[0] if ways else (1.0, 0.0), []

    def turned(p):
        return p[0] * x + p[1] * y, p[1] * x - p[0] * y

    rings, spans = [[turned(p) for p in ring] for ring in rings], [(one, turned(one.start), turned(one.end)) for one in lines]
    spans = [(one, s, t, u - s, v - t, (u - s) ** 2 + (v - t) ** 2 if one.beam else 0.0) for one, (s, t), (u, v) in spans]
    (left, low), (right, high) = ([f(p[k] for ring in rings for p in ring) for k in (0, 1)] for f in (min, max))
    steps = max(STEPS, math.ceil((right - left) / solve.BAR_M))
    strips = max(min(STRIPS, NEAREST // (steps * len(lines))), 50)

    def along(span, s, t):
        _, s0, t0, ds, dt, square = span
        return min(max(((s - s0) * ds + (t - t0) * dt) / square, 0.0), 1.0) if square else 0.0

    def far(span, s, t):
        at = along(span, s, t)
        return (span[1] + span[3] * at - s) ** 2 + (span[2] + span[4] * at - t) ** 2

    for t in (low + (high - low) * (k + 0.5) / strips for k in range(strips)):
        for ring in rings:
            sides = zip(ring, [*ring[1:], ring[0]], strict=True)
            cut = [a + (c - a) * (t - b) / (d - b) for (a, b), (c, d) in sides if (b <= t) != (d <= t)]
            start, step = min(cut, default=0.0), (max(cut, default=0.0) - min(cut, default=0.0)) / steps
            for s in (start + step * n for n in range(steps if step else 0)):
                span = min(spans, key=lambda span: far(span, s + step / 2, t))
                out.append((span[0], *(along(span, end, t) * span[0].stops[-1] for end in (s, s + step)), step))
    total = sum(share for *_, share in out)
    return [(one, a, b, share / total) for one, a, b, share in out]


def _add(to, name, force):
    to[name] = tuple(a + b for a, b in zip(to.get(name, (0.0,) * len(force)), force, strict=True))


def _spread(loads, force, on_bars, on_nodes):
    """Add a force to the loads, by the share of it that comes on each metre of a bar and on a node."""
    for name, share in on_bars.items():
        _add(loads.bars, name, [share * f for f in force])
    for name, share in on_nodes.items():
        _add(loads.nodes, name, [*(share * f for f in force), 0.0, 0.0, 0.0])


def _tipped(places, moment):
    """Forces and moments on the `places` (node -> where it is) that come to this moment and to no force: each place gives by how far it is
    from their middle. The little that it takes as a turn is all there is where they are in one line, or only one."""
    middle = [sum(p[k] for p in places.values()) / len(places) for k in range(3)]
    arms = {node: less(p, middle) for node, p in places.items()}
    x, y, z = ([sum((dot(r, r) + TURNS) * (i == k) - r[i] * r[k] for r in arms.values()) for k in range(3)] for i in range(3))
    turn = [dot(moment, solve.cross(*two)) / dot(x, solve.cross(y, z)) for two in ((y, z), (z, x), (x, y))]
    return {node: (*solve.cross(turn, r), *(TURNS * v for v in turn)) for node, r in arms.items()}


def _unfinished(d):
    """(element, what is missing) in a frame. A pile may lack its `base`: how deep the ground holds it is an assumption anyhow."""
    piles = {m["of"] for m in d["members"] if m["kind"] == "pile"}
    return [(m["element"], f"it has no place on {m['link']}" if "link" in m else f"{m['field']} is not measured")
            for m in d["missing"] if m["field"] != "base" or m["element"] not in piles] + [
        (x["element"], x["doubt"]) for x in d["doubts"]] + [(eid, "it has no place") for eid in d["left_out"]]


def _cut(d, lying, elements):
    """(the parts of a frame that links lead to from what the study lies on, short of the ground, the names of the others, and what may hold
    one of the parts though no link says so -> these parts). One that is not finished stays, and stands in the way, where it is so near that
    somebody may have forgotten a link."""
    solid, near = {None, *(p["element"] for p in d["load_paths"] if p["form"] in ("ground", "footing"))}, {}
    parts, down = {m["of"] for m in d["members"]}, {}
    links = [(x["of"], x["to"]) for x in d["joints"]] + [(x["of"], x["on"]) for x in d["supports"]]
    links += [(m["element"], m["link"]) for m in d["missing"] if "link" in m]
    links += [(p["element"], to) for p in d["load_paths"] for to in p["on"]]
    for a, b in links:
        down.setdefault(a, []).append(b)
        if solid.isdisjoint((a, b)):
            near.setdefault(a, []).append(b), near.setdefault(b, []).append(a)
    kept = {eid for start in lying for eid in reach(near, start) if eid in elements}
    kept |= {eid for eid, _ in _unfinished(d) if any(supports.may_meet(eid, to, elements) for to in kept - solid)}
    out = d | {key: [row for row in d[key] if row["of"] in kept] for key in ("members", "joints", "supports")}
    out |= {key: [row for row in d[key] if row["element"] in kept] for key in ("missing", "doubts")}
    ends = {m[key] for m in out["members"] for key in ("from", "to")}
    out |= {"nodes": [n for n in d["nodes"] if n["id"] in ends], "left_out": [eid for eid in d["left_out"] if eid in kept]}
    others, found = {*parts, *(p["element"] for p in d["load_paths"] if elements[p["element"]][0] != "roofs")} - kept, {}
    for part in sorted(kept - solid):
        kind = elements[part][0]
        # the ground and a footing hold a post by its foot, and a brace that is tied to too little is in `doubts`
        for eid in others.difference(solid if kind in ("posts", "braces") else reach(down, part)):
            # what a wall only passes is not listed: it would be every beam beside one
            if supports.may_hold(eid, part, elements) and (kind != "walls" or supports.lies_on(part, eid, elements)):
                found.setdefault(eid, []).append(part)
    for eid, beams in d["touches_without_a_link"].items():
        if held := [beam for beam in beams if not kept.isdisjoint((eid, beam))]:
            found[eid] = {*found.get(eid, []), *held}
    return out, sorted({*parts, *d["left_out"]} - kept), {eid: sorted(held) for eid, held in sorted(found.items())}


def _on_nothing(on, frame_parts, elements):
    """floor, wall or roof whose `on` is empty though it may lie on some of these parts -> this in words."""
    found = {eid: [part for part in frame_parts if supports.may_lie_on(eid, part, elements)] for eid in on if not on[eid]}
    return {eid: f"it has no `on`, and may lie on {', '.join(under)}" for eid, under in found.items() if under}


def _hung(model):
    """rod or cable -> (place where it is fastened -> its share of what lies along it): one that is slack holds nothing there."""
    fastened, out = {name for link in model.links for name in (link.a, link.b)}, {}
    for bar in model.bars:
        if bar.pulls_only:
            out.setdefault(bar.of, set()).update(fastened & {bar.a, bar.b})
    return {rod: dict.fromkeys(sorted(held), 1 / len(held)) for rod, held in out.items()}


class State:
    """One state of the house: its frame, where each load comes down on it, and in `why` what stands in the way of figures."""

    def __init__(self, house_dir, kinds, sealed, sid, doc, given, blows=None, bed=None):
        view, lying = states.derived_house(house_dir, kinds, sealed, sid), _lying(doc)
        whole, elements = frame.build(view, kinds), query.plain_index(view, kinds)
        self.frame, apart, self.touching = _cut(whole, lying, elements)
        self.gaps = gaps.braced(elements, _buildings(doc, elements))
        self.about = {k: whole[k] for k in ("missing", "doubts", "left_out", "demolish")} | {"not_connected": apart}
        self.why = [f"{eid}: {what}" for eid, what in _unfinished(self.frame)]
        self.look = []  # what stands in the way of nothing, but the owner should know
        self.weighs = any(row["kind"] == "weight" for row in doc["loads"])
        self.solids = {}  # floor, wall or roof that weighs on the frame -> (label of its density, m3) of all that it is made of
        self.bed = bed  # the elevation from which the depth of water counts, None without water
        self.grounds = {}  # post in water -> the elevation of the ground beside it
        self.clear = None  # how high the lowest beam or floor is above the ground and the water
        self.needs = set()  # the labels of the assumptions that its figures take
        self.bars = 0  # in its model
        self.rods = {}  # what `_hung` gives
        self.floors = []  # the stiff ones
        self.down, self.push = {}, {}  # what a load is on -> where that comes down and where it pushes: see `_lay`
        self.long = {}  # a part of a rod in the wind -> the share of its length that each of its bars is
        self.high, self.blown, self.lacks = None, {}, {}  # see `_blow`

        # each step begins only while nothing stands in the way, and may add to `why`
        on, parts = {p["element"]: p["on"] for p in self.frame["load_paths"]}, {m["of"] for m in self.frame["members"]}
        carried = [eid for eid in on if not parts.isdisjoint(reach(on, eid))]
        loose = _on_nothing(on, sorted({*parts, *carried}), elements) if (self.weighs or blows) and not self.why else {}
        above = [eid for eid in on if eid not in {*carried, *loose} and not loose.keys().isdisjoint(reach(on, eid))]  # on a loose one
        if self.weighs and not self.why:
            self._weigh(elements, given, on, carried)
            self.look += [f"the weight of {eid} is not counted: {why}" for eid, why in loose.items()]
            self.look += [f"the weight of {eid} is not counted: what it is on comes down on nothing in the frame" for eid in above]
        if bed is not None and not self.why:
            self._wade(elements, doc, given, {m["of"] for m in self.frame["members"] if m["kind"] == "beam"}.union(carried))
        covers = {eid: supports.covers(eid, elements) for eid in sorted(lying | self.solids.keys())}
        rings = {eid: [[(float(x), -float(y)) for x, y in ring] for ring in found] for eid, (found, *_) in covers.items()}
        self.areas = {eid: float(sum(map(geometry.area, found))) for eid, found in rings.items()}
        if not self.why:
            self.needs = self._needed()
        self.why += [f"the study gives no {label}" for label in sorted(self.needs - given.keys())]
        self.why += [f"{eid}: how high it is, which a push needs, is not known"
                     for eid in sorted({row["on"] for row in doc["loads"] if row["kind"] == "push"}) if None in covers[eid][1:]]
        if self.why:
            return
        try:
            model = self.model(given, {})
            self.bars, self.rods = len(model.bars), _hung(model)
            self.floors = [self._stiff(row["on"], model) for row in doc.get("stiff_floors", [])]
            for eid, (_, *heights) in covers.items():
                self._lay(eid, eid, rings[eid], heights, model)
            if blows:
                self._blow(elements, model, blows, {*carried, *parts}, loose)
        except (solve.Unsolved, wind.WindError) as e:
            self.why.append(str(e))

    def _needed(self):
        """The labels of all assumptions that the frame, its weight and the water around it take."""
        found = {name if of is None else f"{name} of {of}" for name, of in solve.needs(self.frame)}
        if self.weighs:
            found |= {label for made_of in self.solids.values() for label, _ in made_of}
            found |= {f"density of {m['material']}" for m in self.frame["members"]}
        if self.bed is not None and "fixed_depth" in found:
            found.add("scour")
        return found

    def _wade(self, elements, doc, given, above):
        """Find the ground beside each post, and refuse water that reaches the lowest of what the posts carry."""
        found = {eid: supports.covers(eid, elements)[1:] for eid in sorted(above)}
        if unknown := [eid for eid, (low, _) in found.items() if low is None and elements[eid][0] in ("beams", "slabs")]:
            self.why += [f"{eid}: how high its underside is, which water needs, is not known" for eid in unknown]
            return
        # a beam or floor that is buried is no part of the house, but one that crosses the ground is in the water from the first
        lows = [(max(low, self.bed), eid) for eid, (low, top) in found.items() if low is not None and (
            low > self.bed or elements[eid][0] in ("beams", "slabs") and top is not None and top > self.bed + geometry.NOISE_M)]
        if not lows:
            self.why.append("how high the lowest beam or floor is, which water needs, is not known")
            return
        low, eid = min(lows)
        depth, waves = max(((given[label]["high"], row["waves"]) for label, row in study_file.labels(doc) if row.get("kind") == "water"),
                           key=lambda one: flood.crest(*one))
        top, high = flood.crest(depth, waves), low - self.bed
        self.clear = {"lowest": eid, "unit": "m", "above_the_ground": short(high, 4), "above_the_water": short(high - top, 4)}
        if top >= high - geometry.NOISE_M:  # as high as the underside, whatever the floats make of the datum
            self.why.append(f"water {depth:.2f} m deep reaches {top:.2f} m above the ground{' with its waves' * (waves == 'breaking')}, "
                            f"and {eid} is only {high:.2f} m above it: it hits the house itself, which is far worse than anything counted "
                            f"here. That begins at a depth of {high / flood.crest(1.0, waves):.2f} m")
        for eid in sorted({m["of"] for m in self.frame["members"] if m["kind"] not in ("beam", "brace")}):
            ground = supports.ground_of(elements[eid][1], elements)  # on a slab on the ground it begins there
            self.grounds[eid] = min(z for *_, z in supports.axes(eid, elements)[0]) if ground is None else ground

    def _blow(self, elements, model, blows, linked, loose):
        """Find what the wind does to the outside of this state from each way, where that comes down on the model as shares of 1, and in
        `lacks` what is outside and not counted in full."""
        here, lacks = wind.parts(elements)[blows.building]
        on = {p["element"]: p["on"] for p in self.frame["load_paths"]}
        aground = {p["element"] for p in self.frame["load_paths"] if p["form"] in ("ground", "footing")}
        self.high = wind.height(here, blows.ground)
        self.blown = {way: wind.blow(here, blows.ground, blows.square, way) for way in blows.ways}
        self.lacks = {part["element"]: loose[part["element"]] for part in here if part["element"] in loose}
        self.lacks |= {eid: why for eid, why in lacks.items() if eid in {*linked, *loose} or elements[eid][0] in ("levels", "buildings")}
        for n, part in enumerate(here):
            eid = part["element"]
            if part["kind"] == "bar":
                if eid in self.rods:
                    self.down[n] = {}, self.rods[eid]
                    lengths = {bar.name: math.dist(model.at[bar.a], model.at[bar.b]) for bar in model.bars if bar.of == eid}
                    self.long[n] = {name: long / sum(lengths.values()) for name, long in lengths.items()}  # what is under water has no wind
                elif eid in linked:
                    low = min(z for *_, z in part["ends"]) - supports.POINT_M  # a post has a node at the ground
                    own = [bar.name for bar in model.bars if bar.of == eid and min(model.at[bar.a][2], model.at[bar.b][2]) > low]
                    self.down[n] = dict.fromkeys(own, 1 / math.dist(*part["ends"])), {}
            elif eid in linked:
                self._lay(n, eid, [[(x, -y) for x, y in part["plan"]]], (part["at"][2],) * 2, model)
            elif any(e not in aground and not on.get(e) for e in reach(on, eid)):  # all on the ground puts nothing on the frame
                self.lacks.setdefault(eid, "what it is on comes down on nothing in the frame, so the figures are a lower bound"
                                      if on.get(eid) else "it has no `on`, so the figures are a lower bound")

    def _weigh(self, elements, given, on, carried):
        """Find what each floor, wall and roof that comes down on a part in the model is made of, as (label of its density, m3), and say
        where one may count twice."""
        areas = quantities.areas(elements)
        for eid in carried:
            item, area = elements[eid][1], areas[eid]
            thick, layers = units.size(item, "thickness"), item.get("layers", [])
            made_of = [(f"density of {layer['material']}", units.size(layer, "thickness")) for layer in layers]
            if None in (area, thick):
                self.why.append(f"{eid}: its {'area' if area is None else 'thickness'}, which its weight needs, is not known")
            elif (own := f"density of {eid}") in given:
                self.solids[eid] = [(own, float(area * thick))]
            elif not made_of or thick - sum(size for _, size in made_of) > UNNAMED_M:  # rounding is of layers, not of a part without
                left = thick - sum(size for _, size in made_of)
                self.why.append(f"{eid}: no layer says what {float(left) * 1000:g} mm of it is, so the study must give the density `of` it")
            else:
                self.solids[eid] = [(label, float(area * size)) for label, size in made_of]
        for eid, made_of in self.solids.items():
            same = {f"density of {m['material']}": m["of"] for m in self.frame["members"] if m["kind"] == "beam" and m["of"] in on[eid]}
            self.look += [f"{eid} has a layer of the same material as {same[label]}, which it is on: if that layer is the beams, they are "
                          f"weighed twice, so give the density `of` {eid} without them" for label in same if label in dict(made_of)]

    def weight(self, model, given, run):
        """The weight of the parts in a run: node -> N, and bar -> N on each metre of it."""
        def of(label):
            return flood.G * given[label][run.get(label, "best")]

        nodes, bars, rods = {}, {}, {}
        for bar in model.bars if self.weighs else ():
            each = of(f"density of {bar.material}") * solve.area(bar.section)[0]
            if bar.pulls_only:
                rods[bar.of] = rods.get(bar.of, 0.0) + each * math.dist(model.at[bar.a], model.at[bar.b])
            else:
                bars[bar.name] = each
        solids = [(sum(of(label) * volume for label, volume in made_of), *self.down[eid]) for eid, made_of in self.solids.items()]
        for size, on_bars, on_nodes in [*solids, *((size, {}, self.rods[rod]) for rod, size in rods.items())]:
            for to, shares in ((bars, on_bars), (nodes, on_nodes)):
                for name, share in shares.items():
                    to[name] = to.get(name, 0.0) + size * share
        return nodes, bars

    def _carriers(self, eid, model):
        """The lines that carry a floor, a wall or a roof, by way of others of these."""
        on, parts = {p["element"]: p["on"] for p in self.frame["load_paths"]}, {}
        for bar in model.bars:
            parts.setdefault(bar.of, {}).setdefault(bar.line, []).append(bar)
        todo, found = [eid], []
        for one in todo:
            if one in parts:
                found += [_Line(bars, model) for bars in parts[one].values()]
            elif on.get(one):
                todo += [to for to in on[one] if to not in todo]
            else:
                raise solve.Unsolved(f"{eid} comes down on {one}, which rests on nothing in the frame")
        return found

    def _lay(self, what, eid, rings, heights, model):
        """Where a load on `what`, this element or a part of it, comes down, as shares of 1: on each metre of a bar or at the top of a post;
        and, when it pushes sideways, at the nearest place where what carries it rests. With these, how far its middle is from where it
        pushes and from where it comes down, and all such places."""
        self.down[what] = bars, tops = {}, {}
        nodes, lines = {}, self._carriers(eid, model)
        laid = _laid(rings, lines) if rings else []
        if not laid:
            raise solve.Unsolved(f"{eid} has no outline to lay a load on")
        for one, a, b, share in laid:
            for n, part in _over(one.stops[:-1], a, b) if one.beam else ():
                bar = one.bars[n]
                bars[bar.name] = bars.get(bar.name, 0.0) + share * part / math.dist(model.at[bar.a], model.at[bar.b])
            if not one.beam:
                tops[one.rests[0]] = tops.get(one.rests[0], 0.0) + share
            for n, part in _over(one.halfway, a, b):
                nodes[one.rests[n]] = nodes.get(one.rests[n], 0.0) + share * part
        if None not in heights:
            pushed = [sum(share * model.at[node][k] for node, share in nodes.items()) for k in range(3)]
            ends = {bar.name: (model.at[bar.a], model.at[bar.b]) for one in lines for bar in one.bars}
            sunk = [sum(share * math.dist(*ends[name]) * (ends[name][0][k] + ends[name][1][k]) / 2 for name, share in bars.items())
                    + sum(share * model.at[node][k] for node, share in tops.items()) for k in range(3)]
            middle = *geometry.middle(rings), sum(heights) / 2
            # a wall on one beam under a stiff floor tips on the places of that floor: on its own, all in one line, it would twist the beam
            wide = [floor.places for floor in self.floors if floor.beams & {one.bars[0].of for one in lines}]
            places = {n for one in lines for n in one.rests}.union(*wide)
            self.push[what] = nodes, (less(middle, pushed), less(middle, sunk)), {n: model.at[n] for n in sorted(places)}

    def _stiff(self, eid, model):
        beams, lines = {m["of"] for m in self.frame["members"] if m["kind"] == "beam"}, self._carriers(eid, model)
        on = {of: [x["to"] for x in self.frame["joints"] if x["of"] == of and x["to"] in beams] for of in beams}
        return _StiffFloor(eid, sorted({n for one in lines for n in one.rests}), {to for one in lines for to in reach(on, one.bars[0].of)})

    def steady(self, given, run):
        """Refuse a state that nothing holds, and name the floors that would hold it if the study took them as stiff."""
        model = self.model(given, run)
        try:
            solve.steady(model, solve.OWN)
        except solve.Unsolved as e:
            parts, taken = {bar.of for bar in model.bars}, {floor.id for floor in self.floors}
            on = {p["element"]: p["on"] for p in self.frame["load_paths"]}
            loose = [p["element"] for p in self.frame["load_paths"]
                     if p["form"] == "floor" and p["element"] not in taken and not parts.isdisjoint(reach(on, p["element"]))]
            try:
                solve.steady(self.model(given, run, [self._stiff(eid, model) for eid in loose]), solve.OWN)
            except solve.Unsolved:
                raise e from None
            raise solve.Unsolved(f"{e}. With {' and '.join(loose)} in `stiff_floors` it is held: list it if its boards or sheets do keep "
                                 "it square") from None

    def model(self, given, run, more=()):
        """The model with the numbers of a run; a range that is not in `run` has one number only."""
        now = {label: given[label][run.get(label, "best")] for label in self.needs}
        by = {label.split(" of ", 1)[1]: v for label, v in now.items() if label.startswith("stiffness of ")}
        floors = [(floor.id, floor.places) for floor in (*self.floors, *more)]
        return solve.assemble(self.frame, by, now.get("joint_stiffness", 0.0), now.get("fixed_depth", 0.0), floors, now.get("scour", 0.0))

    def loads(self, doc, given, run, toward, case=None, weight=({}, {}), model=None):
        """The loads of a run that act in a case, with the pushes, winds and water that go `toward` this direction in degrees."""
        def number(label):
            return given[label][run.get(label, "best")]

        loads, under = solve.Loads({}, {}, dict.fromkeys(("post", "brace"), 0.0) if self.bed is not None else {}), set()
        _spread(loads, (0.0, 0.0, -1.0), weight[1], weight[0])
        acting = [(row, number(label)) for label, row in study_file.labels(doc) if "kind" in row and study_file.acts(row, case)
                  and ("toward" not in row or toward in study_file.directions(row))]
        for row, depth in acting:  # first, for in the water there is no wind
            if row["kind"] == "water":
                under |= self._flow(loads, model, depth, row["waves"], number(flood.RANGE), toward)
        for row, size in acting:
            size *= self.areas[row["on"]] if study_file.dimension(row) is study_file.PRESSURE else 1.0
            if row["kind"] == "push":
                # clockwise as drawn, and the frame has y up
                self._shove(loads, row["on"], size * math.cos(math.radians(toward)), -size * math.sin(math.radians(toward)))
            elif row["kind"] == "wind":
                pressure = wind.pressure(self.high, row["terrain"], size)
                fraction = {which: number(which) for which in wind.RANGES}
                lifting = wind.stronger(self.blown[toward], fraction)  # of the winds beside a diagonal, by the coefficients of this run
                for n, which, least, most, way in self.blown[toward]:
                    x, y, up = (pressure * (a + (b - a) * fraction[which]) for a, b in zip(least, most, strict=True))
                    up = up if way == lifting else 0.0
                    if n in self.push:
                        self._shove(loads, n, x, -y, up)
                    elif n in self.down:
                        on_bars, on_nodes = self.down[n]
                        dry = sum(share for name, share in self.long[n].items() if name not in under) if n in self.long else 1.0
                        wet = {name: share for name, share in on_bars.items() if name not in under}
                        _spread(loads, (x * dry, -y * dry, up * dry), wet, on_nodes)
            elif row["kind"] != "water":
                _spread(loads, (0.0, 0.0, size if row["kind"] == "up" else -size), *self.down[row["on"]])
        return loads

    def _shove(self, loads, what, x, y, up=0.0):
        """Add a force at the middle of `what`, and how it tips that about where it comes down."""
        shares, arms, places = self.push[what]
        _spread(loads, (x, y, 0.0), {}, shares)
        if up:
            _spread(loads, (0.0, 0.0, up), *self.down[what])
        turn = [a + b for a, b in zip(*map(solve.cross, arms, ((x, y, 0.0), (0.0, 0.0, up))), strict=True)]
        for name, six in _tipped(places, turn).items():
            _add(loads.nodes, name, six)

    def _flow(self, loads, model, depth, waves, most, toward):
        """Add what the water does, and give the bars that are in it. What hits between two nodes goes to both, by how near it is."""
        way = math.cos(math.radians(toward)), -math.sin(math.radians(toward)), 0.0
        surface, top = self.bed + depth, self.bed + flood.crest(depth, waves)
        for bar, force, place in flood.forces(model.bars, model.at, self.grounds, surface, top, flood.speed(depth, most), way, most):
            loads.water["brace" if bar.kind == "brace" else "post"] += force
            fastened = sorted(self.rods.get(bar.of, (bar.a, bar.b)), key=lambda name: model.at[name][2])
            a, b = fastened[0], fastened[-1]
            along = less(model.at[b], model.at[a])
            part = dot(less(place, model.at[a]), along) / dot(along, along)
            _spread(loads, [force * v for v in way], {}, {a: 1 - part, b: part})
        return {bar.name for bar in model.bars if (model.at[bar.a][2] + model.at[bar.b][2]) / 2 < surface}


def _lying(doc):
    """The elements that the loads and the stiff floors of a study are on."""
    return {row["on"] for row in [*doc["loads"], *doc.get("stiff_floors", [])] if "on" in row}


def _buildings(doc, elements):
    """The buildings of these."""
    return {elements[elements[eid][1]["level"]][1]["building"] for eid in _lying(doc)}


def blowing(doc, elements):
    """(the study with the ways of every wind written out, its `Blowing` as in the first state, None without a wind). A wind that names
    none goes toward the four that the building faces and its diagonals."""
    if not any(row["kind"] == "wind" for row in doc["loads"]):
        return doc, None
    if len(buildings := _buildings(doc, elements)) > 1:
        raise StudyError(f"a wind blows on one building: make a study for each of {', '.join(sorted(buildings))}")
    if not (place := wind.place(elements).get(*buildings)):
        raise StudyError(f"a wind needs a measured outer wall of {', '.join(buildings)}, and a post with the `ground` beside it")
    (*_, ground), square = place
    able = wind.ways(square)
    every = [f"{way} deg" for way in able]
    loads = [{**row, "toward": every} if row["kind"] == "wind" and not row.get("toward") else row for row in doc["loads"]]
    ways = [way for row in loads if row["kind"] == "wind" for way in study_file.directions(row)]
    if odd := [way for way in ways if way not in able]:
        raise StudyError(f"a wind toward {odd[0]:g} deg: it goes square to the house or along a diagonal, toward "
                         f"{', '.join(f'{way:g}' for way in able)} deg")
    return {**doc, "loads": loads}, Blowing(*buildings, ground, square, sorted({*ways}))


def bed(doc, elements):
    """The lowest ground beside a post, from which the depth of water counts, as it is in the first state; None without water."""
    if not any(row["kind"] == "water" for row in doc["loads"]):
        return None
    here = _buildings(doc, elements)
    if not (grounds := [ground for _, item in query.of(elements, "posts") if elements[item["level"]][1]["building"] in here
                        and (ground := supports.ground_of(item, elements)) is not None]):
        raise StudyError("water needs a post with the `ground` beside it")
    return min(grounds)
