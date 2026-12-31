"""The frame of a house (tools/house/frame.py) with numbers put in, as bars and links, and what works out how it moves.

Metres, newtons and radians. `assemble` makes the model and `settled` solves it with a `Solver`, whose `solve` is a function (model, loads)
that gives the six movements of every node and the twelve forces at the ends of every bar, in the bar's own directions: `OWN`, which needs
nothing but Python, or `opensees()`, a program of others to hold it against. Bars bend as in the textbook, without shear or buckling, and
movements are taken to be small."""

import atexit
import importlib
import math
import os
from functools import lru_cache, partial
from heapq import heapify, heappop, heappush
from importlib import metadata
from itertools import pairwise, zip_longest
from operator import mul, sub
from typing import Any, NamedTuple

from .frame import dot, less

BAR_M = 0.5  # no bar is longer, so that a sag shows between two joints
FIRM = 1e11, 1e10  # N/m and N m/rad of what does not give: a hundred times a thick pile, and no more, or the digits run out
PLATE = 0, 0, 1, 1, 1, 0  # what holds a stiff floor: it goes and turns in its plane alone
TWIST = 16  # wood is about this much softer in shear than along the grain
SLACK = 1e-8  # what is left of the resistance of a rod that is pushed, along its length; it stays as stiff as it was against bending
FAR_M = 0.5  # a frame that moves farther has nothing that holds it, or is past what sums on small movements can say
AWAY = "{} would move more than {} m, so nothing in the model holds it that way, or far too little"
PUSH_N = 10.0  # on every node, to see whether anything holds the frame
SOFT = 1.0  # N/m at every node then: next to nothing, but what nothing else holds runs away against it instead of having no solution
NOISE = 1e-9, 1e-3  # m (or radians) and N (or N m): less than this is what floats make of nothing
ROUNDS = 30
BARS = 20_000
OPENSEES = "3.8.0.0"


class Unsolved(ValueError):
    """Why a frame gets no figures."""


class NotInstalled(ValueError):
    """OpenSees is not there."""


class Solver(NamedTuple):
    name: str  # and its version
    solve: Any


class Bar(NamedTuple):
    name: str
    of: str
    line: int
    kind: str
    material: str
    pulls_only: bool
    a: str  # its two nodes
    b: str
    section: tuple  # shape, the width along `across`, the depth square to it
    across: tuple
    stiff: float = 0.0
    slack: bool = False


class Link(NamedTuple):
    """Holds node `b` to node `a`, by a rigid arm where they are apart and a spring at `b`; it is alike all round its `axis`."""
    a: str
    b: str
    axis: tuple
    shift: tuple  # N/m along the axis and across it
    turn: tuple  # N m/rad about the axis and across it
    of: str = ""
    ends: bool = False  # the frame ends there, on something that does not move
    rests: bool = False  # `b` lies on it and is not fastened
    beside: bool = False  # `b` hangs beside it on its fastening


class Model(NamedTuple):
    at: dict  # node -> place
    held: dict  # node -> which of its six movements are 0
    bars: list
    links: list


class Loads(NamedTuple):
    nodes: dict  # node -> force and moment
    bars: dict  # name of a bar -> force on each metre of it
    water: dict = {}  # which of the nodes' forces is moving water: "post" or "brace" -> N on all of these


def cross(p, q):
    return p[1] * q[2] - p[2] * q[1], p[2] * q[0] - p[0] * q[2], p[0] * q[1] - p[1] * q[0]


def unit(p):
    long = math.hypot(*p)
    return tuple(v / long for v in p)


def axes(bar, at):
    """The three directions of a bar: along it, the way its depth goes, and across."""
    along = unit(less(at[bar.b], at[bar.a]))
    return along, cross(bar.across, along), bar.across


def grip(bar):
    """The force along a bar for each unit of strain."""
    return bar.stiff * area(bar.section)[0] * (SLACK if bar.slack else 1.0)


def area(section):
    """(area, resistance to twisting, to bending about `across` and about the depth) of a rectangle or an ellipse."""
    shape, wide, deep = section
    small, large = sorted((wide, deep))
    if shape == "round":
        return math.pi * wide * deep / 4, math.pi * (wide * deep) ** 3 / 16 / (wide**2 + deep**2), *(
            math.pi * a * b**3 / 64 for a, b in ((wide, deep), (deep, wide)))
    twist = large * small**3 * (1 / 3 - 0.21 * small / large * (1 - small**4 / large**4 / 12))
    return wide * deep, twist, wide * deep**3 / 12, deep * wide**3 / 12


def needs(frame):
    """The assumptions a frame cannot do without, as (name, material or None)."""
    found = {("stiffness", m["material"]) for m in frame["members"]}
    found |= {("bending_limit", m["material"]) for m in frame["members"] if not m["pulls_only"]}
    found |= {("joint_stiffness", None) for j in frame["joints"] + frame["supports"] if j["how"] in ("tied", "beside")}
    return found | {("fixed_depth", None) for s in frame["supports"] if _driven(s)}


def _driven(support):
    """Whether it is the ground around a pile."""
    return support["on"] is None and support["form"] == "pile"


def _loose(support, paths):
    """Why the place where a frame ends is no fixed point, or None. `paths` is what each slab and wall is on, and its form."""
    todo, known = [support["on"]], {eid: (p["on"], p["form"]) for eid, p in paths.items()}
    if support["on"] is None:
        return None if _driven(support) else f"nothing says what carries {support['of']}"
    for eid in todo:
        on, form = known.get(eid, ((), "part"))
        if form == "part":
            return f"{support['of']} is on {support['on']}, which {eid} carries: the frame does not go on below that"
        if not on and form not in ("ground", "footing") and not eid.startswith("wall-"):  # a wall on nothing begins at the ground
            return f"nothing says what carries {eid}"
        todo += [e for e in on if e not in todo]
    return None if support["how"] else f"how {support['of']} meets {support['on']} is not known: a height is missing"


def _planted(frame, at, depth, scour):
    """The members of the frame with each pile ending `depth` below the ground, whether it is known to go farther down or not. The
    first `scour` of that is washed out."""
    asked = f"the fixed_depth of {depth:.2f} m{f' under {scour:.2f} m of scour' if scour else ''}"
    depth += scour
    members = {m["id"]: m for m in frame["members"]}
    for s in filter(_driven, frame["supports"]):
        eid, foot, ground = s["of"], s["node"], s["ground"]
        end = f"{eid}:held"
        own = [m for m in frame["members"] if m["of"] == eid]
        at[end] = *at[foot][:2], ground - depth
        if s["base"] is None:
            members = {f"{eid}/0": {**own[0], "id": f"{eid}/0", "from": end, "to": foot}, **members}  # from the foot up
            continue
        if s["in_ground"] < depth:
            raise Unsolved(f"{eid} goes {s['in_ground']:.2f} m into the ground, less than {asked}")
        if at[own[0]["to"]][2] <= at[end][2] or any(foot in (j["node"], j["to_node"]) for j in frame["joints"]):
            raise Unsolved(f"something is fastened to {eid} deeper in the ground than {asked}")
        members[own[0]["id"]] = {**own[0], "from": end}
        del at[foot]
    return members.values()


def _bars(members, at, stiffness):
    """Each stretch of the frame, cut where it is longer than `BAR_M`."""
    out = []
    for m in members:
        a, b, s = at[m["from"]], at[m["to"]], m["section"]
        parts = math.ceil(math.dist(a, b) / BAR_M - 1e-9)
        if len(out) + parts > BARS:
            raise Unsolved(f"it has more than {BARS} pieces of {BAR_M} m")
        names = [m["from"], *(f"{m['id']}@{k}" for k in range(1, parts)), m["to"]]
        at |= {name: tuple(p + (q - p) * k / parts for p, q in zip(a, b, strict=True)) for k, name in enumerate(names[1:-1], 1)}
        # square to the bar to the last digit, which the micrometres of the frame are not
        along = unit(less(b, a))
        across = unit(less(s["across"], [v * dot(s["across"], along) for v in along]))
        out += [Bar(m["id"] if parts == 1 else f"{m['id']}.{k}", m["of"], m["line"], m["kind"], m["material"], m["pulls_only"], one, two,
                    (s["shape"], s["width"], s["depth"]), across, stiffness.get(m["material"], 0.0))
                for k, (one, two) in enumerate(pairwise(names), 1)]
    return out


def assemble(frame, stiffness, joint=0.0, depth=0.0, floors=(), scour=0.0):
    """The model of a frame. `stiffness` is by material; `joint` how much a fastening gives, in N/m; `depth` how far below the ground a
    pile is held as if cast in, once `scour` of that ground is washed out; `floors` the nodes that each stiff floor holds together, by
    its id.

    A part that rests on another keeps its place on it, and one beside it, or a brace, gives by its fastening. All may tip there as on a
    pin and none can roll over its own length. A part that rests is held down too, so that `hold` can say where that is asked of it."""
    paths = {p["element"]: p for p in frame["load_paths"]}
    for why in filter(None, (_loose(s, paths) for s in frame["supports"])):
        raise Unsolved(why)
    for x in frame["joints"]:
        if x["how"] is None:
            raise Unsolved(f"how {x['of']} meets {x['to']} is not known: a height is missing")
    at = {n["id"]: (n["x"], n["y"], n["z"]) for n in frame["nodes"]}
    ends = {(m["of"], n): (at[m["from"]], at[m["to"]]) for m in frame["members"] for n in (m["from"], m["to"])}
    bars, held, links = _bars(_planted(frame, at, depth, scour), at, stiffness), {}, []

    def link(x, a, b, last):
        give = joint if x["how"] in ("tied", "beside") else FIRM[0]
        links.append(Link(a, b, unit(less(*ends[x["of"], b][::-1])), (give, give), (FIRM[1], 0.0), x["of"], last, x["how"] == "rests",
                          x["how"] == "beside"))

    for x in frame["joints"]:
        link(x, x["to_node"], x["node"], False)
    for x in frame["supports"]:
        node = f"{x['of']}:held" if _driven(x) else x["node"]
        ground = f"{node}|ground"
        at[ground], held[ground] = at[node], (1,) * 6
        if _driven(x):
            links.append(Link(ground, node, (0.0, 0.0, 1.0), (FIRM[0],) * 2, (FIRM[1],) * 2, x["of"], ends=True))
        else:
            link(x, ground, node, True)
    for floor, nodes in floors:
        if len({at[n][:2] for n in nodes}) < 2:
            raise Unsolved(f"{floor} rests on one place only, so it cannot be taken as stiff")
        plate = f"{floor}|plate"
        at[plate], held[plate] = tuple(sum(at[n][k] for n in nodes) / len(nodes) for k in range(3)), PLATE
        links += [Link(plate, n, (0.0, 0.0, 1.0), (0.0, FIRM[0]), (0.0, 0.0), floor) for n in nodes]
    return Model(at, held, bars, links)


def _square(axis):
    """Two directions square to an axis and to each other."""
    one = unit(cross((0.0, 0.0, 1.0) if abs(axis[2]) < 0.9 else (1.0, 0.0, 0.0), axis))
    return one, cross(axis, one)


def _springs(a, b, there, ways, shift, turn):
    """Six springs between nodes at `a` and `b` that meet `there`, on a rigid arm from each: (stiffness, how far it stretches for each of
    the twelve movements), three that shift along `ways` and three that turn about them."""
    out, (p, q) = [], (less(there, a), less(there, b))
    for way, k in zip(ways, shift, strict=True):
        out.append((k, (*(-v for v in way), *cross(way, p), *way, *cross(q, way))))
    return out + [(k, (0.0, 0.0, 0.0, *(-v for v in way), 0.0, 0.0, 0.0, *way)) for way, k in zip(ways, turn, strict=True)]


def _of_link(link, at):
    (along, side), (roll, tip) = link.shift, link.turn
    return _springs(at[link.a], at[link.b], at[link.b], (link.axis, *_square(link.axis)), (along, side, side), (roll, tip, tip))


def _of_bar(bar, at):
    """A bar bends as if it were stiff but for six springs in its middle."""
    _, twist, deep, wide = area(bar.section)
    a, b = at[bar.a], at[bar.b]
    long, middle = math.dist(a, b), [(p + q) / 2 for p, q in zip(a, b, strict=True)]
    shift = grip(bar), *(12 * bar.stiff * v / long**2 for v in (deep, wide))
    turn = [bar.stiff * v for v in (twist / TWIST, wide, deep)]
    return _springs(a, b, middle, axes(bar, at), [k / long for k in shift], [k / long for k in turn])


@lru_cache(maxsize=10_000)
def _part(part, a, b):
    """The springs of a bar or a link between nodes at `a` and `b`, and their 12 x 12 stiffness where it is not 0, as (row, column, N/m).
    Between two solutions often no more than a rod has changed."""
    springs = (_of_bar if isinstance(part, Bar) else _of_link)(part, {part.a: a, part.b: b})
    stiff = ((i, j, sum(k * (row[i] * row[j]) for k, row in springs)) for i in range(12) for j in range(12))
    return springs, [one for one in stiff if one[2]]


def _held_back(springs, moved):
    """The twelve forces with which they answer twelve movements."""
    pulls = [(k * dot(row, moved), row) for k, row in springs]
    return [sum(pull * row[i] for pull, row in pulls) for i in range(12)]


def _ends(springs, bar, at, moved):
    """The twelve forces at the ends of a bar in its own directions: each spring pulls at both along its own, and one that shifts the bar
    across bends it too, by half its length."""
    long, twelve = math.dist(at[bar.a], at[bar.b]) / 2, (*moved[bar.a], *moved[bar.b])
    along, one, two, twist, first, second = (k * sum(map(mul, row, twelve)) for k, row in springs)
    return [-along, -one, -two, -twist, two * long - first, -one * long - second,
            along, one, two, twist, two * long + first, -one * long + second]


def hold(link, at, moved):
    """The force and the moment with which `b` pulls at its link: up where the link holds it down."""
    return _held_back(_of_link(link, at), [*moved[link.a], *moved[link.b]])[6:]


@lru_cache(maxsize=8)
def _order(rows):
    """In which order to solve for the rows, each given by where it has something or None for what is held: next the one with the fewest
    others, so that few are filled in."""
    rows = [None if row is None else set(row) for row in rows]
    heap, order = [(len(row), i) for i, row in enumerate(rows) if row is not None], []
    heapify(heap)
    while heap:
        size, i = heappop(heap)
        if rows[i] is None or size != len(rows[i]):
            continue
        order.append(i)
        row, rows[i] = rows[i] - {i}, None
        for j in row:
            rows[j] = (rows[j] | row) - {i}
            heappush(heap, (len(rows[j]), j))
    return order, {i: n for n, i in enumerate(order)}


@lru_cache(maxsize=8)
def _factored(at, held, bars, links):
    """The parts of a model with their stiffness taken apart, for any load: (node -> its first row, bar -> its springs, and in the order in
    which they are solved (row, what is left on its diagonal, what it has in the later rows))."""
    at = dict(at)
    first = {name: 6 * n for n, name in enumerate(at)}
    rows = [{} for _ in range(6 * len(at))]
    for name, flags in held:
        rows[first[name]:first[name] + 6] = [None if flag else {} for flag in flags]
    springs = {}
    for part in bars + links:
        springs[part], stiff = _part(part, at[part.a], at[part.b])
        where = [first[name] + k for name in (part.a, part.b) for k in range(6)]
        for i, j, v in stiff:
            if (row := rows[where[i]]) is not None and rows[where[j]] is not None:
                row[where[j]] = row.get(where[j], 0.0) + v
    (order, turn), out = _order(tuple(None if row is None else tuple(row) for row in rows)), []
    for i in order:  # what is before its diagonal only mirrors the rows above
        rows[i] = {j: v for j, v in rows[i].items() if turn[j] >= turn[i]}
    for i in order:
        left = rows[i].pop(i, 0.0)
        if not left > 0:
            raise Unsolved("nothing in the model holds it")
        row = [(j, rows[i][j]) for j in sorted(rows[i], key=turn.get)]
        out.append((i, left, row))
        for n, (j, v) in enumerate(row):
            other, share = rows[j], v / left
            had = other.get
            for m, w in row[n:]:
                other[m] = had(m, 0.0) - share * w
    return first, {bar.name: springs[bar] for bar in bars}, out


def _own(model, loads):
    """The stiffness method, with nothing but Python."""
    at = model.at
    first, springs, order = _factored(tuple(at.items()), tuple(model.held.items()), tuple(model.bars), tuple(model.links))
    load, ends = [0.0] * (6 * len(at)), {}

    def put(name, six):
        for k, v in enumerate(six, first[name]):
            load[k] += v

    for name, six in loads.nodes.items():
        put(name, six)
    for bar in model.bars:
        if bar.name in loads.bars:
            force, long = loads.bars[bar.name], math.dist(at[bar.a], at[bar.b])
            half, turn = [f * long / 2 for f in force], [v * long**2 / 12 for v in cross(axes(bar, at)[0], force)]
            put(bar.a, [*half, *turn]), put(bar.b, [*half, *(-v for v in turn)])
            pressed = _pressed(bar, at, force)
            own, (_, down, side) = [f * long / 2 for f in pressed], [f * long**2 / 12 for f in pressed]
            ends[bar.name] = *own, 0.0, -side, down, *own, 0.0, side, -down
    for i, left, row in order:
        load[i] /= left
        for j, v in row:
            load[j] -= v * load[i]
    moved = [0.0] * len(load)
    for i, left, row in reversed(order):
        moved[i] = load[i] - sum([v * moved[j] for j, v in row]) / left
    six, forces = {name: moved[n:n + 6] for name, n in first.items()}, {}
    for bar in model.bars:
        forces[bar.name] = _ends(springs[bar.name], bar, at, six)
        if bar.name in ends:
            forces[bar.name] = [*map(sub, forces[bar.name], ends[bar.name])]
    return six, forces


OWN = Solver("tools/house/solve.py, version 1", _own)  # the number goes up when it gives other figures


def _pressed(bar, at, force):
    """A force on each metre of a bar in the bar's own directions."""
    return [dot(force, way) for way in axes(bar, at)]


def opensees():
    """OpenSees, in the one version that this was tried with."""
    try:
        if (found := metadata.version("openseespy")) != OPENSEES:
            raise ImportError(f"version {found} is there")
        ops = importlib.import_module("openseespy.opensees")
    except (ImportError, RuntimeError, OSError) as e:  # a wheel for another system fails in its own ways
        raise NotInstalled(f"a study is checked with OpenSees {OPENSEES}, which is not installed here ({e}): "
                           f".venv/bin/pip install openseespy=={OPENSEES}") from e
    ops.logFile(os.devnull, "-noEcho")
    atexit.register(os.dup2, os.open(os.devnull, os.O_WRONLY), 2)  # it says there that it ends, after all else
    return Solver(f"OpenSees {OPENSEES}", partial(_opensees, ops))


def _opensees(ops, model, loads):
    at, held, bars, links = model
    ops.wipe()
    ops.model("basic", "-ndm", 3, "-ndf", 6)
    tag = {name: n for n, name in enumerate(at, 1)}
    for name, place in at.items():
        ops.node(tag[name], *place)
    for name, flags in held.items():
        ops.fix(tag[name], *flags)
    for n, bar in enumerate(bars, 1):
        _, twist, deep, wide = area(bar.section)
        ops.geomTransf("Linear", n, *bar.across)
        size = grip(bar) / bar.stiff
        ops.element("elasticBeamColumn", n, tag[bar.a], tag[bar.b], size, bar.stiff, bar.stiff / TWIST, twist, wide, deep, n)
    springs = {}
    for n, link in enumerate(links, 1):
        start = tag[link.a]
        if at[link.a] != at[link.b]:
            ops.node(len(at) + n, *at[link.b])
            ops.rigidLink("beam", start, len(at) + n)
            start = len(at) + n
        (along, side), (roll, tip) = link.shift, link.turn
        given = {way: k for way, k in enumerate((along, side, side, roll, tip, tip), 1) if k}
        for k in given.values():
            if k not in springs:
                springs[k] = len(springs) + 1
                ops.uniaxialMaterial("Elastic", springs[k], k)
        ops.element("zeroLength", len(bars) + n, start, tag[link.b], "-mat", *map(springs.get, given.values()), "-dir", *given,
                    "-orient", *link.axis, *_square(link.axis)[0])
    ops.timeSeries("Linear", 1)
    ops.pattern("Plain", 1, 1)
    for name, six in loads.nodes.items():
        ops.load(tag[name], *six)
    for n, bar in enumerate(bars, 1):
        if bar.name in loads.bars:
            along, down, side = _pressed(bar, at, loads.bars[bar.name])
            ops.eleLoad("-ele", n, "-type", "-beamUniform", down, side, along)
    ops.constraints("Transformation")
    ops.numberer("RCM")
    ops.system("UmfPack")
    ops.algorithm("Linear")
    ops.integrator("LoadControl", 1.0)
    ops.analysis("Static")
    if ops.analyze(1) != 0:
        raise Unsolved("nothing in the model holds it")
    return {name: ops.nodeDisp(n) for name, n in tag.items()}, {bar.name: ops.eleResponse(n, "localForce") for n, bar in enumerate(bars, 1)}


def farthest(bars, moved):
    """(how far what moves farthest goes along an axis, the part that it is of), of two alike the first."""
    most, part = 0.0, None
    for bar in bars:
        for name in (bar.a, bar.b):
            if (far := max(abs(v) if math.isfinite(v) else math.inf for v in moved[name][:3])) > most * (1 + 1e-6):
                most, part = far, bar.of
    return most, part


def settled(model, loads, solver, far=FAR_M):
    """Solve again until no rod is pushed: (the model with those that are slack, movements, forces at the ends of the bars). All are tight
    at first, not as the last loads left them: with next to nothing in a rod, both may be a state of rest."""
    slack, seen = frozenset(), set()
    while slack not in seen and len(seen) < ROUNDS:
        seen.add(slack)
        now = model._replace(bars=[bar._replace(slack=bar.name in slack) for bar in model.bars])
        moved, forces = solver.solve(now, loads)
        pushed = frozenset(bar.name for bar in now.bars if bar.pulls_only and forces[bar.name][6] < -1e-9 * grip(bar))  # no rounding
        if pushed == slack:  # only now does it say how far it moves: on the way there a rod that has to pull may still be slack
            most, part = farthest(now.bars, moved)
            if most > far or most == math.inf:
                raise Unsolved(AWAY.format(part, far))
            return now, moved, forces
        slack = pushed
    raise Unsolved("its rods go slack and tight in turn, and no state of rest was found")


def steady(model, solver):
    """Refuse a frame that a small push, twist or tip would move far, whatever the loads it is asked about: one that nothing holds may well
    stand under an even load. The push is not even, so that parts that would sway against each other show too; and as it may by chance
    balance a part that is free to tip, a second one goes the way the first has moved it. It names what moves the frame farthest, for one
    that is free in one direction is held in another, and the part that goes farthest then."""
    nodes = dict.fromkeys(name for bar in model.bars if not bar.pulls_only for name in (bar.a, bar.b))
    middle = tuple(sum(model.at[name][k] for name in nodes) / len(nodes) for k in range(3))
    arms = {name: less(model.at[name], middle) for name in nodes}
    long = max(math.hypot(x, y) for x, y, _ in arms.values()) or 1.0
    soft = [Link("still", name, (0.0, 0.0, 1.0), (SOFT, SOFT), (0.0, 0.0)) for name in nodes]
    model, far = model._replace(at=model.at | {"still": middle}, held=model.held | {"still": (1,) * 6}, links=model.links + soft), {}

    for what, (x, y, turn, up) in {
            "push toward 0 deg": (1, 0, 0, 0), "push toward 90 deg": (0, -1, 0, 0), "push toward 180 deg": (-1, 0, 0, 0),
            "push toward 270 deg": (0, 1, 0, 0), "twist": (0, 0, 1, 0), "twist back": (0, 0, -1, 0), "load down": (0, 0, 0, -1)}.items():
        push = {name: (*(PUSH_N * (1 + n * 0.618 % 1) * v for v in (x - turn * r[1] / long, y + turn * r[0] / long, up)), 0.0, 0.0, 0.0)
                for n, (name, r) in enumerate(arms.items())}
        try:
            moved = settled(model, Loads(push, {}), solver, math.inf)[1]
            once = farthest(model.bars, moved)
            push = {name: (*(PUSH_N * v / (once[0] or 1.0) for v in moved[name][:3]), 0.0, 0.0, 0.0) for name in nodes}
            twice = farthest(model.bars, settled(model, Loads(push, {}), solver, math.inf)[1])
        except Unsolved as e:
            raise Unsolved(f"under a small {what}: {e}") from None
        most, part = max(once, twice, key=lambda one: one[0])
        far[what] = float(f"{most:.3g}"), part
    if (one := far[worst := max(far, key=lambda what: far[what][0])])[0] > FAR_M:  # of two alike the first
        raise Unsolved(f"under a small {worst}: {AWAY.format(one[1], FAR_M)}")


def _at(poly, x):
    """A polynomial, its coefficients from the constant up, at x."""
    return sum(c * x**k for k, c in enumerate(poly))


def _slope(poly):
    return [k * c for k, c in enumerate(poly)][1:]


def _zeros(poly, low, high):
    """The places between `low` and `high` where a polynomial of at most the third degree is 0."""
    while poly and poly[-1] == 0.0:
        poly = poly[:-1]
    if len(poly) < 2:
        return []
    cuts, out = [low, *sorted(_zeros(_slope(poly), low, high)), high], []
    for one, two in pairwise(cuts):
        if _at(poly, one) * _at(poly, two) < 0:
            for _ in range(60):
                mid = (one + two) / 2
                one, two = (mid, two) if _at(poly, mid) * _at(poly, one) > 0 else (one, mid)
            out.append((one + two) / 2)
    return out


def bend(bar, at, force, spread=(0.0, 0.0, 0.0)):
    """Stress in Pa: (from bending at the two ends, the largest from bending anywhere on the bar, and along it at the two ends, a pull
    positive). `force` is that at the ends, `spread` the load on each metre. The moments about the two axes are of the second degree and
    may peak in turn, so the largest of the two together is where the stress has no slope: for a rectangle the sum of two absolute values
    is the larger of a sum and a difference, for an ellipse the square of the stress is of the fourth degree."""
    _, down, side = _pressed(bar, at, spread)
    size, _, deep, wide = area(bar.section)
    long, round_ = math.dist(at[bar.a], at[bar.b]), bar.section[0] == "round"
    k = bar.section[2] / 2 / deep, bar.section[1] / 2 / wide
    moments = [-force[5], force[1], down / 2], [-force[4], -force[2], -side / 2]  # at x from the first end, about the depth and across
    slopes = _slope(moments[0]), _slope(moments[1])

    def stress(x):
        one, two = (abs(_at(m, x)) * c for m, c in zip(moments, k, strict=True))
        return math.hypot(one, two) if round_ else one + two

    if round_:
        zero = [0.0] * 4
        for m, d, c in zip(moments, slopes, k, strict=True):
            for i, a in enumerate(m):
                for j, b in enumerate(d):
                    zero[i + j] += c * c * a * b
        peaks = _zeros(zero, 0.0, long)
    else:
        peaks = [x for sign in (1, -1) for x in _zeros([k[0] * a + sign * k[1] * b for a, b in zip(*slopes, strict=True)], 0.0, long)]
    ends = stress(0.0), stress(long)
    return ends, max(*ends, *(stress(x) for x in peaks)), (-force[0] / size, force[6] / size)


def reach(bar, at, moved, force, spread=(0.0, 0.0, 0.0)):
    """The movements of a bar at its ends and wherever it is farthest along one of the three axes, which a bar shorter than `BAR_M`
    has no node at. Between its ends it bends by the moment over its stiffness; the farthest sideways is then the farthest along
    each axis, so a bar that goes both ways at once may be a little farther somewhere between."""
    one, two = (tuple(moved[node][:3]) for node in (bar.a, bar.b))
    _, down, side = _pressed(bar, at, spread)
    _, _, deep, wide = area(bar.section)
    long, ways = math.dist(at[bar.a], at[bar.b]), axes(bar, at)[1:]
    moments = [-force[5], force[1], down / 2], [-force[4], -force[2], -side / 2]  # as in `bend`; the second curves the other way
    lines = [[one[k], (two[k] - one[k]) / long] for k in range(3)]
    for m, stiff, way in zip(moments, (bar.stiff * deep, -bar.stiff * wide), ways, strict=True):
        bent = [0.0, 0.0, *(c / stiff / ((n + 1) * (n + 2)) for n, c in enumerate(m))]
        bent[1] -= _at(bent, long) / long
        for k in range(3):
            lines[k] = [a + way[k] * b for a, b in zip_longest(lines[k], bent, fillvalue=0.0)]
    places = [0.0, *sorted(x for line in lines for x in _zeros(_slope(line), 0.0, long)), long]
    return [tuple(_at(line, x) for line in lines) for x in places]


def apart(one, two):
    """The largest difference between two solutions, (movements, forces) each, as a share of the largest movement, turn, force or moment, or
    of `NOISE` where that is larger, as where a load goes straight into a support and no bar carries anything."""
    out = []
    for first, second, noise in zip(one, two, NOISE, strict=True):
        kinds = [[], []]  # the first three of six are along the axes, the others about them
        for name, row in first.items():
            for n, pair in enumerate(zip(row, second[name], strict=True)):
                kinds[n % 6 // 3].append(pair)
        if not all(math.isfinite(q) for pairs in kinds for _, q in pairs):
            return math.inf
        sizes = [max(abs(p) for p, _ in pairs) for pairs in kinds]
        for size, pairs in zip(sizes, kinds, strict=True):  # moments that are next to nothing beside the forces are noise
            out.append(max(abs(p - q) for p, q in pairs) / max(size, 1e-3 * max(sizes), noise))
    return max(out)
