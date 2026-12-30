"""Studies (docs/spec-studies.md): states of a house under the same loads, over the range of all that nobody measured.

`studies/<slug>.yml` names the states, the assumptions and the loads, each number from low to high with its source. `build` makes the
frame of each state (tools/house/frame.py), solves it (tools/house/solve.py) for the ends of the ranges, and says between what each
figure lies and whether the order of the states changes. A state whose frame is not complete gets no figures."""

import json
import math
from bisect import bisect
from itertools import accumulate, pairwise, product
from pathlib import Path

from . import flood, frame, gaps, geometry, quantities, query, solve, spec, states, supports, units, wind
from .frame import dot, less
from .links import reach
from .redact import shown_id, shown_name

STUDY_VERSION = 1  # of the answer
ASSUMED = {  # name -> the dimension and the ends of what makes sense
    "stiffness": {"dim": "pressure", "min": "10 MPa", "max": "1000 GPa"},
    "bending_limit": {"dim": "pressure", "min": "0.1 MPa", "max": "10 GPa"},
    "joint_stiffness": {"dim": "stiffness", "min": "1 kN/m", "max": "1000 kN/mm"},
    "fixed_depth": {"dim": "length", "min": "1 cm", "max": "30 m"},
    "density": {"dim": "density", "min": "1 kg/m3", "max": "30000 kg/m3"},
    "scour": {"dim": "length", "min": "0 m", "max": "10 m"},
}
BY = {"stiffness": ["materials"], "bending_limit": ["materials"], "density": ["materials", "of"]}  # what else an assumption names, by one
FORCE, PRESSURE = {"dim": "force", "min": "0 kN", "max": "100000 kN"}, {"dim": "pressure", "min": "0 kPa", "max": "1000 kPa"}
SPEED, DEPTH = {"dim": "speed", "min": "1 m/s", "max": "150 m/s"}, {"dim": "length", "min": "1 cm", "max": "9 m"}
OWN = {"wind": "terrain", "water": "waves"}  # what else such a load needs, and no other has
SOLID = ("slabs", "walls", "roofs")
TEXT, RANGE = {"type": "text"}, dict.fromkeys(("low", "high", "best", "source"), {"type": "text"})
SCHEMA = {"required": ["states", "assumptions", "loads"], "fields": {
    "name": TEXT, "notes": TEXT, "states": {"type": "text", "many": True},
    "assumptions": {"many": True, "items": {"required": ["name", "low", "high", "source"], "fields": {
        "name": {"enum": list(ASSUMED)}, "materials": {"type": "text", "many": True}, "of": {"ref": "*", "many": True}, **RANGE}}},
    "loads": {"many": True, "items": {"required": ["kind"], "fields": {
        "name": TEXT, "kind": {"enum": ["down", "up", "push", "weight", "wind", "water"]}, "terrain": {"enum": list(wind.TERRAIN)},
        "waves": {"enum": list(flood.WAVES)},
        "on": {"ref": "*"}, "case": {"type": "text", "many": True}, "toward": {"dim": "angle", "max": "360 deg", "many": True}, **RANGE}}},
    "stiff_floors": {"many": True, "items": {"required": ["on", "source"], "fields": {"on": {"ref": "slab"}, "source": TEXT}}}}}
MOST = {"states": 10, "assumptions": 20, "loads": 20, "stiff_floors": 20, "toward": 36, "case": 20}
ALL = 12  # up to so many ranges every combination of their ends is tried, where that is not more than WORK
WORK = 2_000_000  # bars times solutions: some minutes
STRIPS, STEPS = 1000, 12  # a load is laid out in this many strips along the beams, in so many steps each or more
NEAREST = 5_000_000  # but looks at no more than about this many beams in all, a second or two
TURNS = 1e-4  # m2: what a place takes of a moment as a turn, next to what it takes as a force
AGREE = 1e-3  # how far the second program may differ
LOST_M = 5  # a state that a load moves farther than this gets no figures; from solve.FAR_M on `warnings` names it
CLOSE_M = 0.3  # a foot above the crests is what the International Residential Code, R322.3.2, asks of the lowest beam
UNNAMED_M = 0.005  # layers, each rounded by its maker, may add up to this much less than what they make

USE = "Under assumed numbers: an estimate to discuss with a structural engineer, never proof that a support is safe."
NOT_COVERED = (
    "soil that yields, and ground that is washed out (scour)",
    "waves, moving water and what floats in it",
    "wind by surface, its suction and uplift, and gusts that shake the house",
    "the strength of fastenings: bolts, nails, straps and hangers",
    "rot and other decay, splits, notches and worn wood",
    "compression, shear, and wood crushed where parts rest on each other: a share counts bending alone, so a post that is only pressed "
    "shows one near 0",
    "what a post or a brace that buckles no longer carries, and weight that pushes a leaning frame farther over",
    "what walls and floors do to hold the house together, but for the floors in stiff_floors",
    "the weight of the parts themselves, and any other load that is not in the study",
)
METHOD = (
    "straight bars that bend and stretch in proportion to the load; wood twists as if a sixteenth as stiff as along the grain",
    "every part may tip where it meets another as on a pin, and cannot roll over its own length",
    "joint_stiffness is how a brace and a part beside its support give there; a part that rests on another neither slides nor lifts off: "
    "the sideways force and the pull where a part only rests say how much is asked of that",
    "a pile is held as if cast in at fixed_depth below the ground, and free of the ground above that",
    "a rod or cable (pulls_only) that is pushed counts for nothing",
    "what buckles a post or a brace is Euler's load, pi^2 E I / L^2, about its weaker axis, as if on pins at each place where it meets "
    "another part or is held, L apart. A post whose top can sway buckles at a quarter of that or less",
    "a load down goes to the nearest beam or post that carries the floor, a push to the nearest place where that rests on something",
    "a push acts at half the height of what it is on; how it would tip that over goes into forces up and down on all places where what "
    "carries it rests, as if the floor there did not bend",
    "whether a small push moves a state far, so that it gets no figures, is judged at the best numbers alone",
    "only what is linked to what the loads and the stiff floors are on is in the model; not_connected names the other parts, and "
    "touches_without_a_link those that may hold one in the model",
)
UNWEIGHED = ("the weight of all but posts, beams, braces, slabs, walls and roofs: windows, doors, stairs, ceilings, fastenings, water in "
             "the wood, furniture and people, and any other load that is not in the study")
WEIGHED = ("the weight of a post, a beam or a brace lies along it, of a pile down to fixed_depth; that of a rod or cable (pulls_only) at "
           "the places where it is fastened; that of a floor, a wall or a roof evenly over what it covers on the plan, though walls would "
           "hand a roof on in lines")
UNBLOWN = ("a wind along a diagonal of the house, which can bend square posts about a third more than those tried, and what a wind does "
           "across its way",
           "the edges and corners of walls, roofs and floors, where a wind sucks hardest; open decks, eaves, stairs, beams and joists; and "
           "gusts that shake the house")
BLOWN = ("the wind has one pressure for the whole house and a coefficient for each outer wall, roof, raised floor, post and brace of a "
         "state (docs/study-methods.md, Wind); wind_sideways takes walls, posts, braces and the slopes that the wind blows up from the "
         "least to the most push together, wind_lift all other roofs and the floors from the least to the most lift",
         "the wind on a wall or a roof acts at its middle: sideways it comes down as a push does, up or down as such a load, and what that "
         "leaves over tips the house; on a post or a brace it lies evenly, on a rod or cable at the places where it is fastened")
UNWADED = ("water on walls below the floor, such as those of a store under the house, and on the beams and the floor: a state in which it "
           "reaches these two gets no figures",
           "what floats in the water, such as a log that hits a pile or a brace, or what catches on the braces and dams the water up",
           "the blow of a wave that breaks on a brace, which gets the current alone, and the lift of water under what is in it",
           "soil that yields or turns liquid, sand that goes from the whole beach, and a footing that is washed out")
WADED = ("water has one level and one speed for all posts and braces (docs/study-methods.md, Water around the piles): water_speed goes "
         "from the least to the most for its depth, and none stands in the lee of another",
         "a breaking wave hits all posts at once, at the height of the still water, in place of the current, which pushes on the braces up "
         "to the crests",
         "scour lowers the ground that holds every pile alike, in every case, and fixed_depth counts from there; the water is as deep as "
         "without it")
EVERY = ("every combination of the low and the high ends. In rare cases a figure goes below its `low` between them: a load on an overhang "
         "lifts the span behind it, which bends least under one of middling size")
NOT_EVERY = ("one range at a time at its low and its high end with the others at best, all low, all high, and high loads with low "
             "assumptions but a high fixed_depth, and the reverse. Not every combination was tried: the ends of each figure may lie "
             "further out")
AGAINST = (". The high loads were also tried with the loads down and the weight low, for the pulls, at both ends of fixed_depth, and with "
           "the loads up low")


class StudyError(ValueError):
    pass


def _path(house_dir, sid):
    if not spec.SLUG.fullmatch(sid):
        raise StudyError(f"a study is a plain slug (lowercase letters, digits, hyphens), got {sid!r}")
    path = Path(house_dir) / "studies" / f"{sid}.yml"
    if path.is_symlink() or path.parent.is_symlink():
        raise StudyError(f"{path}: must not be a symlink")
    if not path.is_file():
        raise StudyError(f"no study {sid!r}")
    return path


def _dimension(row):
    """What an entry of `assumptions` or `loads` is measured in: a load down or up is a force in all, or one on each square metre of a
    floor."""
    if "kind" not in row:
        return ASSUMED[row["name"]]
    if row["kind"] in OWN:
        return SPEED if row["kind"] == "wind" else DEPTH
    try:
        pressed = units.parse(row["low"])[2] == "pressure"
    except units.UnitError:
        pressed = False
    return PRESSURE if pressed and row["kind"] != "push" else FORCE


def _range(check, row, label):
    """The numbers of a sound entry: each a quantity of its dimension, `best` between the other two."""
    known, start = [], len(check.problems)
    for key in ("low", "best", "high"):
        if key in row:
            check.quantity(spec.at(check.path, row, key), f"{label}.{key}", row[key], _dimension(row))
            known.append(row[key])
    if len(check.problems) == start and (found := list(map(units.to_si, known))) != sorted(found):
        check.err(spec.at(check.path, row), label, "goes from `low` over `best` to `high`")


def problems(path, kinds, sealed, present):
    """What is wrong with the file of a study. `present` gives the elements of a state by its id, or None where there is no such state."""
    found = []
    doc = spec.document(path, found, sealed)
    if doc is None:
        return found
    chosen = [s for s in doc["states"] if isinstance(s, str)] if isinstance(doc.get("states"), list) else []
    views = {s: present(s) for s in chosen[:MOST["states"]]}
    known = {eid: item for view in views.values() for eid, item in (view or {}).items()}
    check = spec.Check(path, kinds, sealed, known, found)
    for row in _rows(doc, "loads"):
        if isinstance(row.get("case"), str):
            row["case"] = _named(row)
    check.item(doc, SCHEMA, "study", {"schema_version"})
    for n, row in enumerate(_rows(doc, "loads")):
        if row.get("kind") != "weight":
            own = OWN.get(row.get("kind"), "on")
            for key in sorted({own, "low", "high", "source"} - row.keys()):
                check.err(spec.at(path, row), f"study.loads[{n}]", f"missing required field {key!r}")
            for key in sorted(({"on", *OWN.values()} - {own} | ({"toward"} if own == "terrain" else set())) & row.keys()):
                check.err(spec.at(path, row, key), f"study.loads[{n}]", f"{key!r} does not go with this kind of load")
        elif any(key != "kind" and not key.startswith("x-") for key in row):
            check.err(spec.at(path, row), f"study.loads[{n}]", "a weight has nothing else: its numbers are the `density`")
    for where, node in [("study", doc), *((f"loads[{n}]", row) for n, row in enumerate(_rows(doc, "loads")))]:
        found += [f"{spec.at(path, node, key)}: {where}.{key}: more than {most}" for key, most in MOST.items()
                  if isinstance(node.get(key), list) and len(node[key]) > most]
    if found:
        return found
    where = f"{spec.at(path, doc, 'states')}: study.states:"
    found += [f"{where} there is no state {shown_name(s)}" for s, view in views.items() if view is None]
    found += [f"{where} {shown_name(s)} is there twice" for s in sorted({s for s in chosen if chosen.count(s) > 1})]
    for key in ("assumptions", "loads"):
        for n, row in enumerate(doc[key]):
            _entry(check, row, f"{key}[{n}]")
    for n, row in enumerate([*doc["assumptions"], *doc["loads"], *doc.get("stiff_floors", [])]):
        if not row.get("source", "none").strip():
            check.err(spec.at(path, row, "source"), f"entry {n + 1}", "`source` says where the numbers come from; \"guess\" will do")
    laid = [row for row in [*doc["loads"], *doc.get("stiff_floors", [])] if "on" in row]
    if not laid:
        check.err(spec.at(path, doc, "loads"), "study.loads",
                  "a weight, a wind or water is that of the parts that another load or a stiff floor is on and of all that is linked to "
                  "these: name one")
    for row in laid:
        if gone := [s for s, view in views.items() if view is not None and row["on"] not in view]:
            check.err(spec.at(path, row, "on"), "study", f"{shown_id(row['on'])} is not there in {', '.join(map(shown_name, gone))}")
    seen = set()
    for label, row in _labels(doc):
        if label in seen:
            check.err(spec.at(path, row), "study", f"{row['name']} is given twice for the same thing" if "kind" not in row else
                      "there is another such load on the same element: give each a `name` of its own")
        seen.add(label)
    return found


def _rows(doc, key):
    return [row for row in doc[key] if isinstance(row, dict)] if isinstance(doc.get(key), list) else []


def _entry(check, row, label):
    """What the schema cannot say of one assumption or load."""
    where = spec.at(check.path, row)
    _range(check, row, label)
    given, able = [key for key in ("materials", "of") if key in row], BY.get(row.get("name"), [])
    if "kind" not in row and (len(given) != bool(able) or not {*given} <= {*able}):
        check.err(where, label, "`materials` goes with stiffness, bending_limit and density, and lists each `material` as the spec has it; "
                                "a density may have `of` instead")
    if not all(row[key] for key in given):
        check.err(where, label, f"`{given[0]}` is empty")
    if [eid for eid in row.get("of", []) if check.elements[eid][0] not in SOLID]:
        check.err(where, label, "is `of` slabs, walls and roofs; all else has a `material`")
    if "kind" in row:
        if (row["kind"] in ("push", "water")) != bool(row.get("toward")):
            check.err(where, label, f"{'water' if row['kind'] == 'water' else 'a push'} goes `toward` some directions, 0 deg to the right "
                                    "on the plan and 90 deg down it; a load down or up does not")
        elif len(_directions(row)) < len(row.get("toward", [])):
            check.err(where, label, "goes `toward` one direction twice: a thousandth of a degree is no difference")
        if "case" in row and not all(name.strip() for name in row["case"] or [""]):
            check.err(where, label, "`case` is empty: name one or more, or leave it out for a load that acts in every one")
        if row.get("name", "").startswith((*ASSUMED, *wind.RANGES, flood.RANGE)):
            check.err(where, label, "has the `name` of an assumption: give it one of its own")
        if "on" in row and check.elements[row["on"]][0] not in (("slabs",) if _dimension(row) is PRESSURE else SOLID):
            check.err(where, label, "is `on` a slab, a wall or a roof; one for each area, such as 2 kPa, on a slab")


def validate_studies(house_dir, kinds, sealed):
    """Problems of every study of a house (whose spec and states are valid)."""
    base, built = Path(house_dir) / "studies", {}
    if base.is_symlink():
        return [f"{base}: must not be a symlink"]

    def present(sid):
        if sid not in built:
            try:
                built[sid] = states.as_built(house_dir, kinds) if sid == states.AS_BUILT else states.apply(house_dir, kinds, sid)[0]
            except states.StateError:
                built[sid] = None
        return built[sid]

    out = []
    for path in sorted(base.iterdir()) if base.is_dir() else []:
        if path.suffix == ".yml" and spec.SLUG.fullmatch(path.stem) and path.is_file() and not path.is_symlink():
            out += problems(path, kinds, sealed, present)
        elif path.is_symlink() or path.is_dir() or spec.is_yaml(path.name):
            out.append(f"{path}: studies/ holds one <slug>.yml for each study")
    return sorted(out)


def _labels(doc):
    """(label, row) of every range of a study; one for each material or element of an assumption by these."""
    out = []
    for row in doc["assumptions"]:
        out += [(f"{row['name']} of {m}", row) for m in row.get("materials", row.get("of", []))] or [(row["name"], row)]
    return out + [(row.get("name") or (f"{row['kind']} on {row['on']}" if "on" in row else row["kind"]), row)
                  for row in doc["loads"] if row["kind"] != "weight"]


def _levels(row):
    """The low, the high and the best number of a range in SI; without a best one the middle."""
    low, high = (float(units.to_si(row[k])) for k in ("low", "high"))
    return {"low": low, "best": float(units.to_si(row["best"])) if "best" in row else (low + high) / 2, "high": high}


def _runs(labels, every, against=()):
    """Which end each range is at in every run: all at their best, then every combination of low and high or, if not `every`, all low, one
    at a time, the two that are likely the worst and the mildest, the worst again with each group of `against` low, and all high."""
    best, low, high = (dict.fromkeys(labels, end) for end in ("best", "low", "high"))
    if not labels:
        return [best]
    if every:
        return [best, *(dict(zip(labels, picked, strict=True)) for picked in product(("low", "high"), repeat=len(labels)))]
    # a pile held deeper bends more
    helps = {label for label in labels if label.startswith(tuple(ASSUMED)) and not label.startswith(("fixed_depth", "density", "scour"))}
    worst, mildest = ({label: one if label in helps else other for label in labels} for one, other in (("low", "high"), ("high", "low")))
    return [best, low, *({**best, label: end} for label in labels for end in ("low", "high")), worst, mildest,
            *({**worst, **dict.fromkeys(group, "low")} for group in against), high]


def _solution(run):
    """What a run is solved for: a bending limit needs no new solution."""
    return tuple((label, end) for label, end in run.items() if not label.startswith("bending_limit"))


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
    return out, sorted({*parts, *d["left_out"]} - kept), dict(sorted(found.items()))


def _hung(model):
    """rod or cable -> (place where it is fastened -> its share of what lies along it): one that is slack holds nothing there."""
    fastened, out = {name for link in model.links for name in (link.a, link.b)}, {}
    for bar in model.bars:
        if bar.pulls_only:
            out.setdefault(bar.of, set()).update(fastened & {bar.a, bar.b})
    return {rod: dict.fromkeys(sorted(held), 1 / len(held)) for rod, held in out.items()}


class _State:
    """One state of the house: its frame, where each load comes down on it, and in `why` what stands in the way of figures."""

    def __init__(self, house_dir, kinds, sealed, sid, doc, given, blows=None, bed=None):
        lying = {row["on"] for row in [*doc["loads"], *doc.get("stiff_floors", [])] if "on" in row}
        view = states.derived_house(house_dir, kinds, sealed, sid)
        whole, elements = frame.build(view, kinds), query.plain_index(view, kinds)
        self.frame, apart, self.touching = _cut(whole, lying, elements)
        self.gaps = gaps.braced(elements, _buildings(doc, elements))
        self.about = {k: whole[k] for k in ("missing", "doubts", "left_out", "demolish")} | {"not_connected": apart}
        self.why = [f"{eid}: {what}" for eid, what in _unfinished(self.frame)]
        self.weighs, self.solids, self.look = any(row["kind"] == "weight" for row in doc["loads"]), {}, []
        on, parts = {p["element"]: p["on"] for p in self.frame["load_paths"]}, {m["of"] for m in self.frame["members"]}
        carried = [eid for eid in on if not parts.isdisjoint(reach(on, eid))]
        loose = {}
        for eid in on if (self.weighs or blows) and not self.why else ():
            if not on[eid] and (under := [part for part in sorted({*parts, *carried}) if supports.may_lie_on(eid, part, elements)]):
                loose[eid] = f"it has no `on`, and may lie on {', '.join(under)}"
        if self.weighs and not self.why:
            self._weigh(elements, given, on, carried)
            self.look += [f"the weight of {eid} is not counted: {why}" for eid, why in loose.items()]
        self.bed, self.grounds, self.clear = bed, {}, None
        if bed is not None and not self.why:
            self._wade(elements, doc, given, {m["of"] for m in self.frame["members"] if m["kind"] == "beam"}.union(carried))
        lying |= self.solids.keys()
        covers = {eid: supports.covers(eid, elements) for eid in sorted(lying)}
        rings = {eid: [[(float(x), -float(y)) for x, y in ring] for ring in found] for eid, (found, *_) in covers.items()}
        self.areas = {eid: float(sum(map(geometry.area, found))) for eid, found in rings.items()}
        self.down, self.push, self.floors, self.needs = {}, {}, [], set()
        if not self.why:
            self.needs = {name if of is None else f"{name} of {of}" for name, of in solve.needs(self.frame)}
            self.needs |= {label for made_of in self.solids.values() for label, _ in made_of}
            self.needs |= {f"density of {m['material']}" for m in self.frame["members"]} if self.weighs else set()
            self.needs |= {"scour"} if bed is not None and "fixed_depth" in self.needs else set()
        self.why += [f"the study gives no {label}" for label in sorted(self.needs - given.keys())]
        self.why += [f"{eid}: how high it is, which a push needs, is not known"
                     for eid in sorted({row["on"] for row in doc["loads"] if row["kind"] == "push"}) if None in covers[eid][1:]]
        self.bars, self.rods, self.lacks, self.blown = 0, {}, {}, {}
        if not self.why:
            try:
                model = self.model(given, {})
                self.bars, self.rods = len(model.bars), _hung(model)
                for eid in sorted(lying):
                    self._lay(eid, eid, rings[eid], covers[eid][1:], model)
                if blows:
                    self._blow(elements, model, blows, {*carried, *parts}, loose)
                self.floors = [self._stiff(row["on"], model) for row in doc.get("stiff_floors", [])]
            except (solve.Unsolved, wind.WindError) as e:
                self.why.append(str(e))

    def _wade(self, elements, doc, given, above):
        """Find the ground beside each post, and refuse water that reaches the lowest of what the posts carry."""
        lows = [(low, eid) for eid in sorted(above) if (low := supports.covers(eid, elements)[1]) is not None and low > self.bed]
        if not lows:
            self.why.append("how high the lowest beam or floor is, which water needs, is not known")
            return
        low, eid = min(lows)
        depth, waves = max(((given[label]["high"], row["waves"]) for label, row in _labels(doc) if row.get("kind") == "water"),
                           key=lambda one: flood.crest(*one))
        top, high = flood.crest(depth, waves), low - self.bed
        self.clear = {"lowest": eid, "unit": "m", "above_the_ground": _short(high, 4), "above_the_water": _short(high - top, 4)}
        if top >= high:
            self.why.append(f"water {depth:.2f} m deep reaches {top:.2f} m above the ground{' with its waves' * (waves == 'breaking')}, "
                            f"and {eid} is only {high:.2f} m above it: it hits the house itself, which is far worse than anything counted "
                            f"here. That begins at a depth of {high / flood.crest(1.0, waves):.2f} m")
        for eid in sorted({m["of"] for m in self.frame["members"] if m["kind"] not in ("beam", "brace")}):
            ground = supports.ground_of(elements[eid][1], elements)  # on a slab on the ground it begins there
            self.grounds[eid] = min(z for *_, z in supports.axes(eid, elements)[0]) if ground is None else ground

    def _blow(self, elements, model, blows, linked, loose):
        """Find what the wind does to the outside of this state from each way, where that comes down on the model as shares of 1, and in
        `lacks` what is outside and has no figures."""
        building, ground, ways = blows
        here, lacks = wind.parts(elements)[building]
        self.high, self.blown = wind.height(here, ground), {way: wind.forces(here, ground, way) for way in ways}
        self.lacks = {part["element"]: loose[part["element"]] for part in here if part["element"] in loose}
        self.lacks |= {eid: why for eid, why in lacks.items() if eid in {*linked, *loose} or elements[eid][0] in ("levels", "buildings")}
        for n, part in enumerate(here):
            eid = part["element"]
            if part["kind"] == "bar":
                if eid in self.rods:
                    self.down[n] = {}, self.rods[eid]
                elif eid in linked:
                    low = min(z for *_, z in part["ends"]) - supports.POINT_M  # a post has a node at the ground
                    own = [bar.name for bar in model.bars if bar.of == eid and min(model.at[bar.a][2], model.at[bar.b][2]) > low]
                    self.down[n] = dict.fromkeys(own, 1 / math.dist(*part["ends"])), {}
            elif eid in linked:
                self._lay(n, eid, [[(x, -y) for x, y in part["plan"]]], (part["at"][2],) * 2, model)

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
            elif (left := thick - sum(size for _, size in made_of)) > UNNAMED_M:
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
            self.push[what] = nodes, (less(middle, pushed), less(middle, sunk)), {n: model.at[n] for one in lines for n in one.rests}

    def _stiff(self, eid, model):
        """A floor with the places that it holds together."""
        return eid, sorted({n for one in self._carriers(eid, model) for n in one.rests})

    def steady(self, given, run):
        """Refuse a state that nothing holds, and name the floors that would hold it if the study took them as stiff."""
        model = self.model(given, run)
        try:
            solve.steady(model, solve.OWN)
        except solve.Unsolved as e:
            parts, taken = {bar.of for bar in model.bars}, {eid for eid, _ in self.floors}
            on = {p["element"]: p["on"] for p in self.frame["load_paths"]}
            loose = [p["element"] for p in self.frame["load_paths"]
                     if p["form"] == "floor" and p["element"] not in taken and not parts.isdisjoint(reach(on, p["element"]))]
            try:
                solve.steady(self.model(given, run, [self._stiff(eid, model) for eid in loose]), solve.OWN)
            except solve.Unsolved:
                raise e from None
            raise solve.Unsolved(f"{e}. With {' and '.join(loose)} in `stiff_floors` it is held") from None

    def model(self, given, run, more=()):
        """The model with the numbers of a run; a range that is not in `run` has one number only."""
        now = {label: given[label][run.get(label, "best")] for label in self.needs}
        by = {label.split(" of ", 1)[1]: v for label, v in now.items() if label.startswith("stiffness of ")}
        return solve.assemble(self.frame, by, now.get("joint_stiffness", 0.0), now.get("fixed_depth", 0.0), [*self.floors, *more],
                              now.get("scour", 0.0))

    def loads(self, doc, given, run, toward, case=None, weight=({}, {}), model=None):
        """The loads of a run that act in a case, with the pushes, winds and water that go `toward` this direction in degrees."""
        nodes, bars, water, under = {}, {}, dict.fromkeys(("post", "brace"), 0.0) if self.bed is not None else {}, set()

        def put(to, name, *force):
            to[name] = tuple(a + b for a, b in zip(to.get(name, (0.0,) * len(force)), force, strict=True))

        def spread(force, on_bars, on_nodes):
            for name, share in on_bars.items():
                put(bars, name, *(share * f for f in force))
            for name, share in on_nodes.items():
                put(nodes, name, *(share * f for f in force), 0.0, 0.0, 0.0)

        def shove(what, x, y, up=0.0):
            shares, arms, places = self.push[what]
            spread((x, y, 0.0), {}, shares)
            if up:
                spread((0.0, 0.0, up), *self.down[what])
            turn = [a + b for a, b in zip(*map(solve.cross, arms, ((x, y, 0.0), (0.0, 0.0, up))), strict=True)]
            for name, six in _tipped(places, turn).items():
                put(nodes, name, *six)

        for to, sizes, turn in ((nodes, weight[0], (0.0,) * 3), (bars, weight[1], ())):
            for name, size in sizes.items():
                put(to, name, 0.0, 0.0, -size, *turn)

        def wade(depth, waves):
            """What hits between two nodes goes to both, by how near it is."""
            way = math.cos(math.radians(toward)), -math.sin(math.radians(toward)), 0.0
            surface, top = self.bed + depth, self.bed + flood.crest(depth, waves)
            fast = flood.speed(depth, given[flood.RANGE][run.get(flood.RANGE, "best")])
            under.update(bar.name for bar in model.bars if (model.at[bar.a][2] + model.at[bar.b][2]) / 2 < surface)
            for bar, force, place in flood.forces(model.bars, model.at, self.grounds, surface, top, fast, way):
                water["brace" if bar.kind == "brace" else "post"] += force
                fastened = sorted(self.rods.get(bar.of, (bar.a, bar.b)), key=lambda name: model.at[name][2])
                a, b = fastened[0], fastened[-1]
                along = less(model.at[b], model.at[a])
                part = dot(less(place, model.at[a]), along) / dot(along, along)
                spread([force * v for v in way], {}, {a: 1 - part, b: part})

        # water first: under it there is no wind
        for label, row in sorted(_labels(doc), key=lambda one: one[1].get("kind") != "water"):
            if "kind" not in row or not _acts(row, case) or "toward" in row and toward not in _directions(row):
                continue
            size = given[label][run.get(label, "best")] * (self.areas[row["on"]] if _dimension(row) is PRESSURE else 1.0)
            if row["kind"] == "push":
                # clockwise as drawn, and the frame has y up
                shove(row["on"], size * math.cos(math.radians(toward)), -size * math.sin(math.radians(toward)))
            elif row["kind"] == "water":
                wade(size, row["waves"])
            elif row["kind"] == "wind":
                pressure = wind.pressure(self.high, row["terrain"], size)
                for n, (_, _, which, _, (least, most)) in enumerate(self.blown[toward]):
                    x, y, up = (pressure * (a + (b - a) * given[which][run.get(which, "best")]) for a, b in zip(least, most, strict=True))
                    if n in self.push:
                        shove(n, x, -y, up)
                    elif n in self.down:
                        on_bars, on_nodes = self.down[n]
                        spread((x, -y, up), {name: share for name, share in on_bars.items() if name not in under}, on_nodes)
            else:
                spread((0.0, 0.0, size if row["kind"] == "up" else -size), *self.down[row["on"]])
        return solve.Loads(nodes, bars, water)


def _directions(row):
    return sorted({round(float(units.to_si(way)), 3) % 360 for way in row.get("toward", [])})


def _named(row):
    """The names in the `case` of a load: one or a list."""
    return [row["case"]] if isinstance(row.get("case"), str) else row.get("case", [])


def _acts(row, case):
    return "case" not in row or case in _named(row)


def _together(doc):
    """name of a `case`, None for what is there without one of these -> the loads that act in it."""
    names = dict.fromkeys([None, *(name for row in doc["loads"] for name in _named(row))])
    return {name: rows for name in names if (rows := [row for row in doc["loads"] if _acts(row, name)])}


def _cases(doc):
    """What is solved -> (the name of its `case`, the direction of the pushes, wind and water in it, None for the other loads alone)."""
    out = {}
    for name, rows in _together(doc).items():
        still = [kind for kind in ("weight", "down", "up") if any(row["kind"] == kind for row in rows)]
        for way in [*([None] if still else []), *sorted({way for row in rows for way in _directions(row)})]:
            text = " and ".join([*still, *(f"{kind} toward {way:g} deg" for kind in ("push", "wind", "water")
                                           if any(row["kind"] == kind and way in _directions(row) for row in rows))])
            out[f"{name}: {text}" if name else text] = name, way
    return out


def _warnings(doc, held, results):
    """What an owner may not have meant, or not have seen among the figures."""
    broken, out, rest = BENDING.format("a brace"), [], "without a `case`: " if any("case" in row for row in doc["loads"]) else ""
    for name, rows in _together(doc).items():
        kinds = {row["kind"] for row in rows}
        if "weight" not in kinds and (kinds & {"up", "wind", "water"} or rest and "down" not in kinds):
            out.append(f"{f'{name}: ' if name else rest}the weight of the house (`kind: weight`) is not in it, so the pulls it gives are "
                       "too large, unless a load down stands for it")
        if {*OWN} <= kinds and not set.intersection(*({*_directions(row)} for row in rows if row["kind"] in OWN)):
            out.append("the wind and the water never go the same way, so that no case has both: give the water ways of the wind (`cases`)")
    for eid, high in dict.fromkeys((state.clear["lowest"], state.clear["above_the_water"]) for state in held.values() if state.clear):
        if 0 < high < CLOSE_M:
            out.append(f"{eid} is only {high:.2f} m above the deepest water and its waves, and the US code for houses asks for "
                       f"{CLOSE_M} m: a little more water than assumed hits the house itself")
    for s, found in results.items():
        for figure in (SIDEWAYS, SAG):
            if far := sum(run[figure][0] > solve.FAR_M for run in found):
                row = _row(figure, [run[figure] for run in found])
                out.append(f"{s}: {row['element']} moves up to {row['high'] / 1e3:.2g} m, and more than {solve.FAR_M} m in {far} of "
                           f"{len(found)} runs: take that as far too much, not as a number, for these sums hold for small movements only")
        for kind, figure in BUCKLING.items():
            if figure in found[0] and (row := _row(figure, [run[figure] for run in found]))["high"] > 1:
                out.append(f"{s}: {row['element']} is pushed with up to {row['high']:.2g} times what buckles it, and the figures of this "
                           f"state count on it as if it held{': try braces that slender as `pulls_only`' if kind == 'brace' else ''}")
        if WATER[0] in found[0] and (row := _row(broken, [run.get(broken, (0.0, None)) for run in found]))["high"] > 1:
            out.append(f"{s}: {row['element']} bends up to {row['high']:.2g} times the assumed limit, so it would break, and the figures "
                       "of this state count on it as if it held")
    if doc.get("stiff_floors") and any(m["kind"] == "brace" for state in held.values() for m in state.frame["members"]):
        out.append(BRACED)
    lacks = {f"{eid}: {why}" for state in held.values() if not state.why for eid, why in state.lacks.items()}
    out += [f"the wind on this is counted in no state: {text}" for text in sorted(lacks)]
    return out + [f"{s}: {text}" for s, state in held.items() for text in state.look]


def _buildings(doc, elements):
    """Those that the loads and the stiff floors of a study are on."""
    lying = {row["on"] for row in [*doc["loads"], *doc.get("stiff_floors", [])] if "on" in row}
    return {elements[elements[eid][1]["level"]][1]["building"] for eid in lying}


def _blowing(doc, elements):
    """The building that a wind blows on, the ground from which its height counts and the four ways that the building faces, as it is in the
    first state, or None; its ways become the directions of the wind, as those of a push."""
    if not (rows := [row for row in doc["loads"] if row["kind"] == "wind"]):
        return None
    if len(buildings := _buildings(doc, elements)) > 1:
        raise StudyError(f"a wind blows on one building: make a study for each of {', '.join(sorted(buildings))}")
    if not (place := wind.place(elements).get(*buildings)):
        raise StudyError(f"a wind needs a measured outer wall of {', '.join(buildings)}, and a post with the `ground` beside it")
    for row in rows:
        row["toward"] = [f"{place[1] + 90 * n:.3f} deg" for n in range(4)]
    return *buildings, place[0][2], _directions(rows[0])


def _bed(doc, elements):
    """The lowest ground beside a post, from which the depth of water counts, as it is in the first state; None without water."""
    if not any(row["kind"] == "water" for row in doc["loads"]):
        return None
    here = _buildings(doc, elements)
    if not (grounds := [ground for _, item in query.of(elements, "posts") if elements[item["level"]][1]["building"] in here
                        and (ground := supports.ground_of(item, elements)) is not None]):
        raise StudyError("water needs a post with the `ground` beside it")
    return min(grounds)


def _said(doc):
    """`NOT_COVERED` and `METHOD` as they are true of a study."""
    kinds = {row["kind"] for row in doc["loads"]}
    left = [line.replace(", its suction and uplift", "") if "up" in kinds else line for line in NOT_COVERED]
    if "wind" in kinds:
        left[2:3] = UNBLOWN
    if "water" in kinds:
        left[:2] = UNWADED
    if "weight" in kinds:
        left[-1] = UNWEIGHED
    more = ("weight", [WEIGHED]), ("wind", BLOWN), ("water", WADED)
    return left, [*METHOD, *(line for kind, lines in more if kind in kinds for line in lines)]


BRACED = "which braces come out best may hang on the `stiff_floors`, which hand a push on to all of them: run the study without these too"


SIDEWAYS, SAG, FORCE_IN, PRESSED, PULL, HELD, SLIDE, WEIGHT, ASIDE, *WATER = (
    "largest sideways movement", "largest movement down", "largest force along a brace", "largest push along a post",
    "largest pull at one place on a support", "largest pull at one place where a part only rests",
    "largest sideways force at one place where a part only rests", "weight of all parts", "largest sum of the loads sideways",
    "largest push of the water on all posts", "largest push of the water on all braces")
SWAY = "largest sideways movement of {}"  # a stiff floor
BENDING = "largest bending stress in {}"  # an element, or `a` with a kind
BUCKLING = {kind: f"largest push along a {kind} against what buckles it" for kind in ("post", "brace")}
UNIT = {SIDEWAYS: ("mm", 1e3), SAG: ("mm", 1e3),
        **dict.fromkeys((FORCE_IN, PRESSED, PULL, HELD, SLIDE, WEIGHT, ASIDE, *WATER), ("kN", 1e-3)),
        **dict.fromkeys(BUCKLING.values(), ("share of the push that buckles it", 1.0))}
SHARE = "share of the assumed limit"


def _more(value, than):
    """Whether a value is the larger one by more than the noise of the last digits, so that of two alike the first is named."""
    return than is None or value > than[0] + 1e-6 * abs(than[0])


def _buckles(model):
    """bar of a post or a brace that may be pushed -> the push that buckles it between the places where it meets others."""
    meets, passed, stretches = {name for link in model.links for name in (link.a, link.b)}, {}, {}
    for bar in model.bars:
        if bar.kind != "beam" and not bar.pulls_only:
            passed[bar.of] = passed.get(bar.of, 0) + (bar.a in meets)
            stretches.setdefault((bar.of, bar.line, passed[bar.of]), []).append(bar)
    return {bar.name: math.pi**2 * bar.stiff * min(solve.area(bar.section)[2:]) / math.dist(model.at[bars[0].a], model.at[bars[-1].b]) ** 2
            for bars in stretches.values() for bar in bars}


def _figures(solved, loads):
    """figure -> (value, element) of one solution; for the bending it is (kind, material, element) -> (stress, element)."""
    model, moved, forces = solved
    found, buckles = {SIDEWAYS: (0.0, None), SAG: (0.0, None)}, _buckles(model)

    def seen(figure, value, of):
        if _more(value, found.get(figure)):
            found[figure] = value, of

    for bar in model.bars:
        for node in (bar.a, bar.b) if bar.kind != "brace" else ():  # it sags and slips in its bolts, and the house does not
            seen(SIDEWAYS, math.hypot(*moved[node][:2]), bar.of)
            seen(SAG, -moved[node][2], bar.of)
        _, most, along = solve.bend(bar, model.at, forces[bar.name], loads.bars.get(bar.name, (0.0, 0.0, 0.0)))
        if not bar.pulls_only:
            seen((bar.kind, bar.material, bar.of), most, bar.of)
        push = max(0.0, -min(along)) * solve.area(bar.section)[0]
        if bar.kind == "brace":
            seen(FORCE_IN, max(map(abs, along)) * solve.area(bar.section)[0], bar.of)
        elif bar.kind != "beam":
            seen(PRESSED, push, bar.of)
        if bar.name in buckles:
            seen(BUCKLING["brace" if bar.kind == "brace" else "post"], push / buckles[bar.name], bar.of)
    for link in model.links:
        if link.ends or link.rests:
            x, y, up, *_ = solve.hold(link, model.at, moved)
            seen(PULL if link.ends else HELD, max(up, 0.0), link.of)
            if link.rests:
                seen(SLIDE, math.hypot(x, y), link.of)
        elif model.held.get(link.a) == solve.PLATE:
            seen(SWAY.format(link.of), math.hypot(*moved[link.b][:2]), link.of)
    return found


def _aside(model, loads):
    """What all loads come to sideways, for a state with more braces has more wind and water, and the water on its posts and its braces."""
    long = {bar.name: math.dist(model.at[bar.a], model.at[bar.b]) for bar in model.bars}
    return {ASIDE: (math.hypot(*(sum(six[k] for six in loads.nodes.values()) + sum(f[k] * long[name] for name, f in loads.bars.items())
                                 for k in (0, 1))), None),
            **{figure: (push, None) for figure, push in zip(WATER, loads.water.values(), strict=False)}}


def _shares(found, given, run):
    """figure -> (value, (element, case)) in a run, a stress as a share of the limit assumed for its material: the largest in its element
    and in all of its kind."""
    out = {}
    for key, (value, of) in found.items():
        names = [key]
        if not isinstance(key, str):
            kind, material, eid = key
            label = f"bending_limit of {material}"
            value, names = value / given[label][run.get(label, "best")], [BENDING.format(eid), BENDING.format(f"a {kind}")]
        for name in names:
            if _more(value, out.get(name)):
                out[name] = value, of
    return out


def _short(value, digits=3, least=1e-6):
    """A number without the noise of the last digits, and 0 below `least`, so that the same study gives the same bytes."""
    return 0.0 if abs(value) < least else float(f"{value:.{digits}g}")


def _orders(columns, runs, every):
    """How the states rank in a figure, smallest first and `=` for less than 1% apart, and in how many runs; `when` names the ends that all
    runs of an order share, which says something only where every combination was tried."""
    ranked = {}
    for k, run in enumerate(runs):
        alike = []
        for value, sid in sorted((_short(column[k][0]), sid) for sid, column in columns.items()):
            if alike and value <= alike[-1][0] * 1.01:
                alike[-1][1].append(sid)
            else:
                alike.append((value, [sid]))
        ranked.setdefault(" < ".join(" = ".join(sorted(same)) for _, same in alike), []).append(run)
    out = []
    for text, some in sorted(ranked.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        ends = [set(run.items()) for run in some if "best" not in run.values()]
        shared = dict(sorted(set.intersection(*ends))) if every and ends and len(ranked) > 1 else {}
        out.append({"order": text, "runs": len(some), **({"when": shared} if shared else {})})
    return out


def _measure_first(results, runs, labels, floors):
    """What each assumption alone does between its low and its high end, as a share of the figure at the best numbers, in the state where
    that is most; the one that does most first, and none that does less than 1%."""
    out = []
    for label in labels:
        low, high = (runs.index({**runs[0], label: end}) for end in ("low", "high"))
        shares = {figure: max(abs(found[high][figure][0] - found[low][figure][0]) / found[0][figure][0] for found in results.values())
                  for figure in (SIDEWAYS, *map(SWAY.format, floors), BENDING.format("a pile"), BENDING.format("a post"), HELD)
                  if all(found[0].get(figure, (0.0,))[0] > 0 for found in results.values())}
        if (most := max(shares.values(), default=0.0)) >= 0.01:
            out.append((-most, label, {figure: _short(share, 2, 0.005) for figure, share in shares.items()}))
    return [{"of": label, **shares} for _, label, shares in sorted(out, key=lambda row: row[:2])]


def _solve(state, doc, given, run):
    """(case -> (what `solve.settled` gives, the loads), the weight of all parts in N)."""
    out, model = {}, state.model(given, run)
    nodes, bars = weight = state.weight(model, given, run)
    for case, (name, toward) in _cases(doc).items():
        loads = state.loads(doc, given, run, toward, name, weight, model)
        try:
            out[case] = found = solve.settled(model, loads, solve.OWN, math.inf if loads.water else LOST_M), loads
            # a brace that water bends as far as this is what the study is to show; without one of the others nothing stands
            far, part = solve.farthest([bar for bar in model.bars if loads.water and bar.kind != "brace"], found[0][1])
            if far > LOST_M:
                raise solve.Unsolved(solve.AWAY.format(part, LOST_M))
        except solve.Unsolved as e:
            ends = ", ".join(f"{label} at {end}" for label, end in run.items() if end != "best")
            raise solve.Unsolved(f"under {case}{f' with {ends}' if ends else ''}: {e}") from None
    return out, sum(nodes.values()) + sum(bars.get(bar.name, 0.0) * math.dist(model.at[bar.a], model.at[bar.b]) for bar in model.bars)


def _verify(solved, second):
    """Hold solutions against another program, the rods that are slack left out as they were found to be."""
    for case, ((model, moved, forces), loads) in solved.items():
        if (off := solve.apart((moved, forces), second.solve(model, loads))) > AGREE:
            raise StudyError(f"{second.name} differs by {off:.2%} under {case}: use none of these figures")


def _worked_out(state, doc, given, runs, second):
    """(what `_shares` gives in each run, the solution of the first) of one state."""
    state.steady(given, runs[0])
    found, first = {}, None
    for run in runs:
        if _solution(run) in found:
            continue
        solved, weight = _solve(state, doc, given, dict(_solution(run)))
        most = {WEIGHT: (weight, None)} if state.weighs else {}
        if second and _solution(run) in map(_solution, (*runs[:2], runs[-1])):
            _verify(solved, second)
        for case, (solution, loads) in solved.items():
            aside = _aside(solution[0], loads) if state.blown or state.bed is not None else {}
            for key, (value, of) in (_figures(solution, loads) | aside).items():
                if _more(value, most.get(key)):
                    most[key] = value, (of, case)
        found[_solution(run)] = most
        first = first or solved
    return [_shares(found[_solution(run)], given, run) for run in runs], first


def _row(figure, column):
    """The range of a figure over the runs, the first of which is the best."""
    unit, times = UNIT.get(figure) or (UNIT[SIDEWAYS] if figure.startswith(SWAY.format("")) else (SHARE, 1.0))
    least, (best, _), most = min(value for value, _ in column), column[0], column[0]
    for one in column:
        most = one if _more(one[0], most) else most
    low, best, high = (_short(value * times) for value in (least, best, most[0]))
    return {"figure": figure, "unit": unit, "low": low, "best": best, "high": high,
            **({key: v for key, v in zip(("element", "case"), most[1], strict=True) if v} if high and most[1] else {})}


def _viewer(solved, given):
    """The bars and, for each case, what they do at their two ends, for a program that draws them."""
    cases, model = {}, next(iter(solved.values()))[0][0]
    for case, ((now, moved, forces), loads) in solved.items():
        cases[case] = rows = []
        for bar in now.bars:
            ends, most, along = solve.bend(bar, model.at, forces[bar.name], loads.bars.get(bar.name, (0.0, 0.0, 0.0)))
            limit = given.get(f"bending_limit of {bar.material}")
            rows.append({"moved": [[round(v, 7) + 0.0 for v in moved[node][:3]] for node in (bar.a, bar.b)],
                         "bending": [_short(v, 4, 1.0) for v in ends],
                         "along": [_short(v, 4, 1.0) for v in along],
                         "share": None if bar.pulls_only or not limit else _short(most / limit["best"], 4),
                         "slack": bar.slack})
    parts = [{"id": bar.name, "of": bar.of, "kind": bar.kind, "from": [round(v, 6) for v in model.at[bar.a]],
              "to": [round(v, 6) for v in model.at[bar.b]]} for bar in model.bars]
    return {"parts": parts, "cases": cases}


def _listed(doc, given, used):
    """The numbers of a study as they were used, in SI."""
    out = {"assumptions": [], "loads": []}
    for label, row in _labels(doc):
        dim = units.parse(row["low"])[2]
        out["loads" if "kind" in row else "assumptions"].append({
            "of": label, "unit": units.DIMENSIONS[dim], **{end: _short(v, 6) for end, v in given[label].items()}, "source": row["source"],
            **({"toward": _directions(row)} if "toward" in row else {}), **({"case": _named(row)} if "case" in row else {}),
            **{key: row[key] for key in OWN.values() if key in row},
            **({} if label in used else {"used": False})})
    out["assumptions"] += [{"of": label, "unit": "from its least to its most", **given[label], "source": f'docs/study-methods.md "{page}"'}
                           for label, page in ((wind.RANGES[0], "Wind"), (wind.RANGES[1], "Wind"), (flood.RANGE, "Water around the piles"))
                           if label in used]
    return {**out, "stiff_floors": [{"on": row["on"], "source": row["source"]} for row in doc.get("stiff_floors", [])]}


def build(house_dir, kinds, sealed, sid, second=None, members=False):
    """The answer of a study as a plain dict (`render` makes the text): the figures, or with `members` what each part does in the first run.
    With `second`, another solver, the first run and the two at the ends are solved by both. The caller has checked spec and states."""
    path = _path(house_dir, sid)
    if found := [p for p in validate_studies(house_dir, kinds, sealed) if p.startswith(f"{path}:")]:
        raise StudyError("\n".join(found))
    doc = spec.load_yaml(path)
    given = {label: _levels(row) for label, row in _labels(doc)}
    first = query.plain_index(states.derived_house(house_dir, kinds, sealed, doc["states"][0]), kinds)
    blows, bed = _blowing(doc, first), _bed(doc, first)
    ours = [*(wind.RANGES if blows else ()), *([flood.RANGE] if bed is not None else [])]
    given |= dict.fromkeys(ours, {"low": 0.0, "best": 0.5, "high": 1.0})
    held = {s: _State(house_dir, kinds, sealed, s, doc, given, blows, bed) for s in doc["states"]}
    lacks = [state.lacks.items() for state in held.values() if not state.why]
    for state in (state for state in held.values() if not state.why):  # only where all lack the same are they fair to compare
        state.why += [f"the wind on this is not counted, and in another state it is: {eid}: {why}"
                      for eid, why in sorted(state.lacks.items()) if not all((eid, why) in others for others in lacks)]
    used = {label for state in held.values() if not state.why for label in state.needs}.union(ours)
    used |= {label for label, row in _labels(doc) if "kind" in row}
    wide = {label: "up" if label == wind.RANGES[1] else label for label, v in given.items() if label in used and v["low"] != v["high"]}
    wide |= {label: row.get("kind") or row["name"] for label, row in _labels(doc) if label in wide}
    # a pile held less deep weighs less, but a push pulls harder at a deeper one
    groups = ("down", "density"), ("down", "density", "fixed_depth"), ("up",)
    against = dict.fromkeys(tuple(label for label, kind in wide.items() if kind in what)
                            for what in groups if any(row["kind"] in ("up", "weight", *OWN) for row in doc["loads"]))
    against.pop((), None)
    size = sum(state.bars for state in held.values() if not state.why) * len(_cases(doc))
    for every in (True, False) if len(wide) <= ALL else (False,):
        runs = _runs(wide, every, against)[:1 if members else None]
        if (work := size * len(set(map(_solution, runs)))) <= WORK:
            break
    else:
        raise StudyError(f"{path}: {work} bars to solve, more than {WORK}: compare fewer states or directions, or give fewer ranges")
    results, firsts = {}, {}
    for s, state in held.items():
        try:
            if not state.why:
                results[s], firsts[s] = _worked_out(state, doc, given, runs, second)
        except solve.Unsolved as e:
            state.why.append(str(e))
    house = spec.load_yaml(Path(house_dir) / "house.yml")
    out = {"study_version": STUDY_VERSION, "house": {k: house.get(k) for k in ("id", "uuid", "name")}, "study": sid,
           "name": doc.get("name"), "use": USE,
           **({"above_the_water": {s: state.clear for s, state in held.items()}} if bed is not None else {}),
           **({"warnings": said} if (said := _warnings(doc, held, results)) else {}),
           **({"measure_first": _measure_first(results, runs, [one for one, row in _labels(doc) if one in wide and "kind" not in row],
                                               [row["on"] for row in doc.get("stiff_floors", [])])}
              if results and not every and not members else {}),
           "touches_without_a_link": {s: state.touching for s, state in held.items()},
           **({"gaps_with_braces": {s: state.gaps for s, state in held.items()}} if any(state.gaps for state in held.values()) else {}),
           **dict(zip(("not_covered", "method"), _said(doc), strict=True)), "solved_with": solve.OWN.name,
           "checked_with": second.name if second and results else None, **_listed(doc, given, used), "cases": list(_cases(doc)),
           "states": {}}
    for s, state in held.items():
        out["states"][s] = state.about | {"no_figures_because": state.why}
        if members:
            out["states"][s] |= _viewer(firsts[s], given) if s in firsts else {"parts": [], "cases": {}}
        else:
            out["states"][s]["figures"] = [] if s in results else None
    if members:
        return out | {"units": {"from": "m", "to": "m", "moved": "m", "bending": "Pa", "along": "Pa", "share": SHARE}}
    ranking = []
    for figure in sorted({figure for found in results.values() for figure in found[0]}):
        columns = {s: [run[figure] for run in found] for s, found in results.items() if figure in found[0]}
        for s, column in columns.items():
            out["states"][s]["figures"].append(_row(figure, column))
        if len(columns) == len(results) > 1:
            ranking.append({"figure": figure, "orders": _orders(columns, runs, every)})
    how = {"count": len(runs), "how": EVERY if every else NOT_EVERY + (AGAINST if against else ""),
           "best": "`best` where the study gives it, else the middle"}
    return out | {"runs": how, "ranking": ranking}


def render(house_dir, kinds, sealed, sid, members=False, verify=False):
    made = build(house_dir, kinds, sealed, sid, solve.opensees() if verify else None, members)
    return json.dumps(made, indent=None if members else 2, sort_keys=False, ensure_ascii=True, allow_nan=False) + "\n"
