"""Studies (docs/spec-studies.md): states of a house under the same loads, over the range of all that nobody measured.

The answer of a study. `build` reads its file (tools/house/study_file.py), makes the frame of each state and lays the loads on it
(tools/house/study_loads.py), solves it (tools/house/solve.py) for the ends of the ranges, and says between what each figure lies and
whether the order of the states changes, on the whole and in each case. A state whose frame is not complete gets no figures.
tools/house/study_text.py puts the answer in words."""

import math
from itertools import product
from pathlib import Path
from typing import NamedTuple

from . import flood, query, solve, spec, states, study_file, study_loads, units, wind
from .study_file import StudyError
from .study_loads import short

STUDY_VERSION = 2  # of the answer
ALL = 12  # up to so many ranges every combination of their ends is tried, where that is not more than WORK
WORK = 2_000_000  # bars times solutions: some minutes
AGREE = 1e-3  # how far the second program may differ
LOST_M = 5  # a state that a load moves farther than this gets no figures; from solve.FAR_M on `warnings` names it
CLOSE_M = 0.3  # a foot above the crests is what the International Residential Code, R322.3.2, asks of the lowest beam

USE = "Under assumed numbers: an estimate to discuss with a structural engineer, never proof that a support is safe."
NOT_COVERED = (
    "soil that yields, and ground that is washed out (scour)",
    "waves, moving water and what floats in it",
    "wind by surface, its suction and uplift, and gusts that shake the house",
    "the strength of fastenings: bolts, nails, straps and hangers",
    "rot and other decay, splits, notches and worn wood",
    "compression, shear, and wood crushed where parts rest on each other: a share counts bending alone, so a post that is only pressed "
    "shows one near 0",
    "what a part that buckles or breaks no longer carries, for the figures count on it as if it held, and weight that pushes a leaning "
    "frame farther over",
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
    "what buckles a brace is Euler's load, pi^2 E I / L^2, about its weaker axis, as if on pins at each place where it meets another "
    "part, L apart. That is an upper bound: a bowed board that is bolted off its axis gives way sooner",
    "what buckles a post is that load with twice its whole length as L, from where it is held to its top, as if cast in there and free "
    "to sway at the top. Braces that hold the top both ways let it carry four to eight times as much, so this figure does not compare "
    "states that are braced otherwise; a stiff floor alone does not hold it, for all its posts sway together. A post that stands loose "
    "on a footing has braces alone to keep it upright",
    "a load down goes to the nearest beam or post that carries the floor, a push to the nearest place where that rests on something",
    "a push acts at half the height of what it is on; how it would tip that over goes into forces up and down on all places where what "
    "carries it rests, and on those of a stiff floor over the same beams, as if the floor there did not bend",
    "whether a small push moves a state far, so that it gets no figures, is judged at the best numbers alone",
    "only what is linked to what the loads and the stiff floors are on is in the model; not_connected names the other parts, and "
    "touches_without_a_link what may hold a part without a link that says so",
)
UNWEIGHED = ("the weight of all but posts, beams, braces, slabs, walls and roofs: windows, doors, stairs, ceilings, fastenings, water in "
             "the wood, furniture and people, and any other load that is not in the study")
WEIGHED = ("the weight of a post, a beam or a brace lies along it, of a pile down to fixed_depth; that of a rod or cable (pulls_only) at "
           "the places where it is fastened; that of a floor, a wall or a roof evenly over what it covers on the plan, though walls would "
           "hand a roof on in lines")
SWAYS = 2  # times its length: what a post buckles over that is held at its foot and free to sway at its top
SWAYING = (", taken as free to sway at its top: where braces hold that both ways, and not a stiff floor alone, it carries four to eight "
           "times as much")
SLENDER = (": if it is bolted to the other of a cross where they meet, tie the two there; else try braces that slender as `pulls_only`")
CROSSED = ", though a brace is tied to it already: try braces that slender as `pulls_only`"
UNBLOWN = ("a wind along a diagonal of the house, which can bend square posts up to half more than those tried, and what a wind does "
           "across its way",
           "the edges and corners of walls, roofs and floors, where a wind sucks hardest; open decks, eaves, stairs, beams and joists; the "
           "pressure inside the house, which lifts the roof as much as it presses on the floor; and gusts that shake the house")
UNTWISTED = "what a wind does across its way, and the twist of one that blows harder on one half of the house than on the other"
CORNERED = ("a wind along a diagonal is that of the two ways beside it at once, each with 0.75 of its force sideways, as the US standard "
            "ASCE 7 takes it, and with all that the one of them that lifts the house more does up and down")
BLOWN = ("the wind has one pressure for the whole house and a coefficient for each outer wall, roof, raised floor, post and brace of a "
         "state (docs/study-methods.md, Wind); wind_sideways takes walls, posts, braces and the slopes that the wind blows up from the "
         "least to the most push together, wind_lift all other roofs and the floors from the least to the most lift",
         "the wind on a wall or a roof acts at its middle: sideways it comes down as a push does, up or down as such a load, and what that "
         "leaves over tips the house; on a post or a brace it lies evenly, on a rod or cable at the places where it is fastened")
UNWADED = ("water on walls below the floor, such as those of a store under the house, and on the beams and the floor: a state in which it "
           "reaches these two gets no figures",
           "what floats in the water, such as a log that hits a pile or a brace, or what catches on the braces and dams the water up",
           "the blow of a wave that breaks on a brace, which gets the current alone",
           "the lift of water under what is in it",
           "soil that yields or turns liquid, sand that goes from the whole beach, and a footing that is washed out")
CALM = "waves, for the study has none (`waves: none`)"
WADED = ("water has one level and one speed for all posts and braces (docs/study-methods.md, Water around the piles): water_speed goes "
         "from the least to the most for its depth, and none stands in the lee of another",
         "a breaking wave hits all posts at once, at the height of the still water, and the current pushes on the braces up to the "
         "crests. What it does to a post goes with water_speed from the least that the sources ask to the most: from a square post as "
         "wide as its side and no current to one as wide as its diagonal with the current too",
         "scour lowers the ground that holds every pile alike, in every case, and fixed_depth counts from there; the water is as deep as "
         "without it")
EVERY = ("every combination of the low and the high ends, and one range at a time with the others at best. In rare cases a figure goes "
         "below its `low` between them: a load on an overhang lifts the span behind it, which bends least under one of middling size")
NOT_EVERY = ("one range at a time at its low and its high end with the others at best, all low, all high, and high loads with low "
             "assumptions but a high fixed_depth, and the reverse. Not every combination was tried: the ends of each figure may lie "
             "further out, and the states may come in another order in a combination that was not tried")
AGAINST = (". The high loads were also tried with the loads down and the weight low, for the pulls, at both ends of fixed_depth, and with "
           "the loads up low")


def _runs(labels, every, against=()):
    """Which end each range is at in every run: all at their best, all low, one at a time, then every combination of low and high or, if not
    `every`, the two that are likely the worst and the mildest and the worst again with each group of `against` low; and all high."""
    best, low, high = (dict.fromkeys(labels, end) for end in ("best", "low", "high"))
    if every:
        more = [dict(zip(labels, picked, strict=True)) for picked in product(("low", "high"), repeat=len(labels))]
    else:
        # a pile held deeper bends more
        helps = {label for label in labels
                 if label.startswith(tuple(study_file.ASSUMED)) and not label.startswith(("fixed_depth", "density", "scour"))}
        worst, mildest = ({label: one if label in helps else other for label in labels}
                          for one, other in (("low", "high"), ("high", "low")))
        more = [worst, mildest, *({**worst, **dict.fromkeys(group, "low")} for group in against)]
    runs = [best, low, *({**best, label: end} for label in labels for end in ("low", "high")), *(run for run in more if run != high), high]
    return list({tuple(run.items()): run for run in runs}.values())


def _solution(run):
    """What a run is solved for: a bending limit needs no new solution."""
    return tuple((label, end) for label, end in run.items() if not label.startswith("bending_limit"))


def _times(share):
    """A share above 1 as two digits, and as four where two would say 1."""
    return f"{share:.2g}" if share >= 1.05 else f"{share:.4g}"


def _warnings(doc, held, results):
    """(What goes past an assumed limit, what else an owner may not have meant or not have seen among the figures)."""
    past, out, rest = [], [], "without a `case`: " if any("case" in row for row in doc["loads"]) else ""
    for name, rows in study_file.together(doc).items():
        kinds = {row["kind"] for row in rows}
        if "weight" not in kinds and (kinds & {"up", "wind", "water"} or "down" not in kinds):
            out.append(f"{f'{name}: ' if name else rest}the weight of the house (`kind: weight`) is not in it, so the pulls it gives are "
                       "too large, unless a load down stands for it")
        blows, flows = ({way for row in rows if row["kind"] == kind for way in study_file.directions(row)} for kind in study_file.OWN)
        if blows and flows and not blows & flows:
            out.append("the wind and the water never go the same way, so that no case has both: give the water ways of the wind (`cases`)")
        elif flows and (dry := sorted(blows - flows)):
            out.append(f"{f'{name}: ' if name else ''}the wind toward {', '.join(f'{way:g}' for way in dry)} deg comes without the water, "
                       "and with it may be the worst: give the water these ways too")
    for eid, high in dict.fromkeys((state.clear["lowest"], state.clear["above_the_water"]) for state in held.values() if state.clear):
        if 0 < high < CLOSE_M:
            waves = " and its waves" * any(row.get("waves") == "breaking" for row in doc["loads"])
            out.append(f"{eid} is only {high:.2f} m above the deepest water{waves}, and the US code for houses asks for "
                       f"{CLOSE_M} m: a little more water than assumed hits the house itself")
    for s, found in results.items():
        for figure in (SIDEWAYS, SAG):
            if far := sum(run[figure][0] > solve.FAR_M for run in found):
                row = _row(figure, [run[figure] for run in found])
                out.append(f"{s}: {row['element']} moves up to {row['high'] / 1e3:.2g} m, and more than {solve.FAR_M} m in {far} of "
                           f"{len(found)} runs: take that as far too much, not as a number, for these sums hold for small movements only")
        braces = {m["of"] for m in held[s].frame["members"] if m["kind"] == "brace"}
        for kind, figure in BUCKLING.items():
            if figure in found[0] and (most := max(run[figure][0] for run in found)) > 1:  # the row is rounded: 1.004 is 1 in it
                row = _row(figure, [run[figure] for run in found])
                tied = any(row["element"] in (x["of"], x["to"]) and {x["of"], x["to"]} <= braces for x in held[s].frame["joints"])
                past.append(f"{s}: {row['element']} is pushed with {row['best']:.2g} times what buckles it at the best numbers and "
                            f"{_times(most)} at most{SWAYING if kind == 'post' else CROSSED if tied else SLENDER}")
        bent = [(_row(figure, column := [run[figure] for run in found]), {"best": column[0][0], "high": max(value for value, _ in column)})
                for figure in filter(of_one_part, found[0])]  # the rows are rounded: 1.004 is 1 in them
        for end, when in (("best", "at the best numbers"), ("high", "in some run")):
            if over := sorted(((row, share[end]) for row, share in bent if share[end] > 1), key=lambda one: -one[1]):
                past.append(f"{s}: {over[0][0]['element']} bends to {_times(over[0][1])} times its limit {when}"
                            + f", and {len(over) - 1} more part{'s' * (len(over) > 2)} past {'theirs' if len(over) > 2 else 'its own'}"
                            * (len(over) > 1))
    if doc.get("stiff_floors") and any(m["kind"] == "brace" for state in held.values() for m in state.frame["members"]):
        out.append(BRACED)
    if deep := sorted({m["element"] for state in held.values() if not state.why for m in state.frame["missing"] if m["field"] == "base"}):
        out.append(f"nobody gave the `base` of {', '.join(deep)}: the figures take every such pile as reaching `fixed_depth` below the "
                   "ground, and below its scour")
    lacks = {f"{eid}: {why}" for state in held.values() if not state.why for eid, why in state.lacks.items()}
    out += [f"the wind on this is not counted in full, in any state: {text}" for text in sorted(lacks)]
    return past, out + [f"{s}: {text}" for s, state in held.items() for text in state.look]


def _said(doc, cornered):
    """`NOT_COVERED` and `METHOD` as they are true of a study, `cornered` if a wind goes along a diagonal in it."""
    kinds = {row["kind"] for row in doc["loads"]}
    left = [line.replace(", its suction and uplift", "") if "up" in kinds else line for line in NOT_COVERED]
    if "wind" in kinds:
        left[2:3] = UNTWISTED if cornered else UNBLOWN[0], UNBLOWN[1]
    breaks = any(row.get("waves") == "breaking" for row in doc["loads"])
    if "water" in kinds:
        left[:2] = UNWADED if breaks else (*UNWADED[:2], CALM, *UNWADED[3:])
    if "weight" in kinds:
        left[-1] = UNWEIGHED
    more = ("weight", [WEIGHED]), ("wind", (*BLOWN, *[CORNERED] * cornered)), ("water", WADED if breaks else WADED[::2])
    return left, [*METHOD, *(line for kind, lines in more if kind in kinds for line in lines)]


BRACED = "which braces come out best may hang on the `stiff_floors`, which hand a push on to all of them: run the study without these too"


SIDEWAYS, SAG, FORCE_IN, PRESSED, PULL, HELD, SLIDE, OFF, WEIGHT, ASIDE, *WATER = (
    "largest sideways movement", "largest movement down", "largest force along a brace", "largest push along a post",
    "largest pull at one place on a support", "largest pull at one place where a part only rests",
    "largest sideways force at one place where a part only rests",
    "largest sideways force at one place where a part is fastened beside its support", "weight of all parts",
    "largest sum of the loads sideways",
    "largest push of the water on all posts", "largest push of the water on all braces")
SWAY = "largest sideways movement of {}"  # a stiff floor
BENDING_IN = "largest bending stress in {}"  # one element
BENDING = {kind: BENDING_IN.format(f"a {kind}") for kind in ("pile", "post", "beam", "brace")}
BUCKLING = {kind: f"largest push along a {kind} against what buckles it" for kind in ("post", "brace")}
UNIT = {SIDEWAYS: ("mm", 1e3), SAG: ("mm", 1e3),
        **dict.fromkeys((FORCE_IN, PRESSED, PULL, HELD, SLIDE, OFF, WEIGHT, ASIDE, *WATER), ("kN", 1e-3)),
        **dict.fromkeys(BUCKLING.values(), ("share of the push that buckles it", 1.0))}
SHARE = "share of the assumed limit"


class _Stress(NamedTuple):
    """What a solution calls a bending stress. Each run makes a figure of it: its share of the limit that is assumed for the material."""

    kind: str
    material: str
    element: str


def of_one_part(figure):
    """Whether a figure is the bending of one part, not of all of a kind."""
    return figure.startswith(BENDING_IN.format("")) and figure not in BENDING.values()


def _more(value, than):
    """Whether a value is the larger one by more than the noise of the last digits, so that of two alike the first is named."""
    return than is None or value > than[0] + 1e-6 * abs(than[0])


def _buckles(model):
    """bar of a post or a brace that may be pushed -> the push that buckles it: a brace between the places where it meets others, a post
    over `SWAYS` times its whole length from where it is held to its top."""
    meets, passed, stretches = {name for link in model.links for name in (link.a, link.b)}, {}, {}
    for bar in model.bars:
        if bar.kind != "beam" and not bar.pulls_only:
            passed[bar.of] = passed.get(bar.of, 0) + (bar.kind == "brace" and bar.a in meets)
            stretches.setdefault((bar.of, bar.line, passed[bar.of]), []).append(bar)
    return {bar.name: math.pi**2 * bar.stiff * min(solve.area(bar.section)[2:])
            / ((1 if bar.kind == "brace" else SWAYS) * math.dist(model.at[bars[0].a], model.at[bars[-1].b])) ** 2
            for bars in stretches.values() for bar in bars}


def _figures(solved, loads):
    """figure or `_Stress` -> (value, element) of one solution."""
    model, moved, forces = solved
    found, buckles = {SIDEWAYS: (0.0, None), SAG: (0.0, None)}, _buckles(model)

    def seen(figure, value, of):
        if _more(value, found.get(figure)):
            found[figure] = value, of

    for bar in model.bars:
        spread = loads.bars.get(bar.name, (0.0, 0.0, 0.0))
        # a brace sags and slips in its bolts, and the house does not
        for x, y, z in solve.reach(bar, model.at, moved, forces[bar.name], spread) if bar.kind != "brace" else ():
            seen(SIDEWAYS, math.hypot(x, y), bar.of)
            seen(SAG, -z, bar.of)
        _, most, along = solve.bend(bar, model.at, forces[bar.name], spread)
        if not bar.pulls_only:
            seen(_Stress(bar.kind, bar.material, bar.of), most, bar.of)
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
            for there, figure in ((link.ends, PULL), (link.rests, HELD)):  # one that is fastened to the ground and rests on it is both
                if there:
                    seen(figure, max(up, 0.0), link.of)
            if link.rests or link.beside:  # a ledger on a wall, which the wind pulls off it
                seen(SLIDE if link.rests else OFF, math.hypot(x, y), link.of)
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
        if isinstance(key, _Stress):
            label = f"bending_limit of {key.material}"
            value, names = value / given[label][run.get(label, "best")], [BENDING_IN.format(key.element), BENDING[key.kind]]
        for name in names:
            if _more(value, out.get(name)):
                out[name] = value, of
    return out


def _measure_first(results, runs, labels, floors):
    """What each assumption alone does between its low and its high end, as a share of the figure at the best numbers, in the state where
    that is most; the one that does most first, and none that does less than 1%. A figure that is 0 at the best numbers in a state has no
    share: `appears` names it where it is not 0 at an end."""
    out = []
    for label in labels:
        low, high = (runs.index({**runs[0], label: end}) for end in ("low", "high"))
        shares, appears = {}, []
        for figure in (SIDEWAYS, *map(SWAY.format, floors), BENDING["pile"], BENDING["post"], HELD):
            moves = [(abs(found[high][figure][0] - found[low][figure][0]), found[0][figure][0])
                     for found in results.values() if figure in found[0]]
            if len(moves) == len(results) and all(best > 0 for _, best in moves):
                shares[figure] = max(move / best for move, best in moves)
            elif any(short(move * _unit(figure)[1]) for move, _ in moves):
                appears.append(figure)
        if (most := math.inf if appears else max(shares.values(), default=0.0)) >= 0.01:
            shares = {figure: short(share, 2, 0.005) for figure, share in shares.items()}
            out.append((-most, label, shares | ({"appears": appears} if appears else {})))
    return [{"of": label, **shares} for _, label, shares in sorted(out, key=lambda row: row[:2])]


def _solve(state, doc, given, run):
    """(case -> (what `solve.settled` gives, the loads), the weight of all parts in N)."""
    out, model = {}, state.model(given, run)
    nodes, bars = weight = state.weight(model, given, run)
    for case, (name, toward) in study_file.cases(doc).items():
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
    """(what `_shares` gives in each run, case -> the same for this case alone, the solution of the first) of one state."""
    state.steady(given, runs[0])
    found, first = {}, None
    for run in runs:
        if _solution(run) in found:
            continue
        solved, weight = _solve(state, doc, given, dict(_solution(run)))
        most, each = {WEIGHT: (weight, None)} if state.weighs else {}, {}
        if second and _solution(run) in map(_solution, (*runs[:2], runs[-1])):
            _verify(solved, second)
        for case, (solution, loads) in solved.items():
            aside = _aside(solution[0], loads) if state.blown or state.bed is not None else {}
            each[case] = {key: (value, (of, case)) for key, (value, of) in (_figures(solution, loads) | aside).items()}
            for key, one in each[case].items():
                if _more(one[0], most.get(key)):
                    most[key] = one
        found[_solution(run)] = most, each
        first = first or solved
    return ([_shares(found[_solution(run)][0], given, run) for run in runs],
            {case: [_shares(found[_solution(run)][1][case], given, run) for run in runs] for case in first}, first)


def _unit(figure):
    return UNIT.get(figure) or (UNIT[SIDEWAYS] if figure.startswith(SWAY.format("")) else (SHARE, 1.0))


def _row(figure, column):
    """The range of a figure over the runs, the first of which is the best."""
    unit, times = _unit(figure)
    least, (best, _), most = min(value for value, _ in column), column[0], column[0]
    for one in column:
        most = one if _more(one[0], most) else most
    low, best, high = (short(value * times) for value in (least, best, most[0]))
    return {"figure": figure, "unit": unit, "low": low, "best": best, "high": high,
            **({key: v for key, v in zip(("element", "case"), most[1], strict=True) if v} if high and most[1] else {})}


def _by_case(alone, left):
    """figure -> case -> state -> its low, best and high number there, but for the figures of single parts and those in `left`."""
    out = {}
    for case in next(iter(alone.values()), {}):
        for s, cases in alone.items():
            for figure in sorted(figure for figure in cases[case][0].keys() - left if not of_one_part(figure)):
                row = _row(figure, [run[figure] for run in cases[case]])
                out.setdefault(figure, {}).setdefault(case, {})[s] = [row[end] for end in ("low", "best", "high")]
    return dict(sorted(out.items()))


def _order(columns):
    """The states in a line, the smallest at the best numbers first, or by the largest run where those are the same: `<` where that is
    smaller by more than 1% and no run is larger by as much than in any that comes later, a comma where the assumptions decide or nothing
    does."""
    size = {s: (runs[0][0], max(runs)[0]) for s, runs in columns.items()}
    names = sorted(columns, key=lambda s: (size[s], s))
    line = names[0]
    for n, s in enumerate(names[1:], 1):
        less, more = size[names[n - 1]], size[s]
        end = 1 if less[0] == more[0] else 0
        apart = more[end] > less[end] * 1.01
        sure = apart and all(one[0] <= two[0] * 1.01 for a in names[:n] for b in names[n:]
                             for one, two in zip(columns[a], columns[b], strict=True))
        line += f"{' <' if sure else ','} {s}"
    return line


def _ranking(results, left):
    """For each figure in which the states differ by more than 1% in some run, their order, each state in its worst case.
    What buckles a post is no figure to compare by: braces push harder on it and hold its top, and only the first is counted."""
    out = []
    for figure in sorted({figure for found in results.values() for figure in found[0]} - left - {BUCKLING["post"]}):
        if all(figure in found[0] for found in results.values()):
            columns = {s: [(short(run[figure][0]),) for run in found] for s, found in results.items()}
            if any(max(run)[0] > min(run)[0] * 1.01 for run in zip(*columns.values(), strict=True)):
                out.append({"figure": figure, "order": _order(columns)})
    return out


def _viewer(solved, given):
    """The bars and, for each case, what they do at their two ends, for a program that draws them."""
    cases, model = {}, next(iter(solved.values()))[0][0]
    for case, ((now, moved, forces), loads) in solved.items():
        cases[case] = rows = []
        for bar in now.bars:
            ends, most, along = solve.bend(bar, model.at, forces[bar.name], loads.bars.get(bar.name, (0.0, 0.0, 0.0)))
            limit = given.get(f"bending_limit of {bar.material}")
            rows.append({"moved": [[round(v, 7) + 0.0 for v in moved[node][:3]] for node in (bar.a, bar.b)],
                         "bending": [short(v, 4, 1.0) for v in ends],
                         "along": [short(v, 4, 1.0) for v in along],
                         "share": None if bar.pulls_only or not limit else short(most / limit["best"], 4),
                         "slack": bar.slack})
    parts = [{"id": bar.name, "of": bar.of, "kind": bar.kind, "from": [round(v, 6) for v in model.at[bar.a]],
              "to": [round(v, 6) for v in model.at[bar.b]]} for bar in model.bars]
    return {"parts": parts, "cases": cases}


def _listed(doc, given, used):
    """The numbers of a study as they were used, in SI."""
    out = {"assumptions": [], "loads": []}
    for label, row in study_file.labels(doc):
        dim = units.parse(row["low"])[2]
        out["loads" if "kind" in row else "assumptions"].append({
            "of": label, "unit": units.DIMENSIONS[dim], **{end: short(v, 6) for end, v in given[label].items()}, "source": row["source"],
            **({"toward": study_file.directions(row)} if "toward" in row else {}),
            **({"case": study_file.case_names(row)} if "case" in row else {}),
            **{key: row[key] for key in study_file.OWN.values() if key in row},
            **({} if label in used else {"used": False})})
    out["assumptions"] += [{"of": label, "unit": "from its least to its most", **given[label], "source": f'docs/study-methods.md "{page}"'}
                           for label, page in ((wind.SIDEWAYS, "Wind"), (wind.LIFT, "Wind"), (flood.RANGE, "Water around the piles"))
                           if label in used]
    return {**out, "stiff_floors": [{"on": row["on"], "source": row["source"]} for row in doc.get("stiff_floors", [])]}


def _on_a_par(held):
    """Where the wind on a part is counted in some states and not in others, refuse those: only where all lack the same are they fair to
    compare."""
    lacks = [state.lacks.items() for state in held.values() if not state.why]
    for state in (state for state in held.values() if not state.why):
        state.why += [f"the wind on this is not counted, and in another state it is: {eid}: {why}"
                      for eid, why in sorted(state.lacks.items()) if not all((eid, why) in others for others in lacks)]


def _wide(doc, given, used):
    """The ranges that the runs go through: label -> what it is, a name of `study_file.ASSUMED`, a kind of load, or, of our own, the label.
    A lift by the wind counts as a load up."""
    kinds = {label: row.get("kind") or row["name"] for label, row in study_file.labels(doc)} | {wind.LIFT: "up"}
    return {label: kinds.get(label, label) for label, ends in given.items() if label in used and ends["low"] != ends["high"]}


def _planned(path, doc, wide, bars, best_alone):
    """(the runs, whether they are every combination, whether some of them try the pulls), or only that at the best numbers; refuses more
    than can be solved with so many `bars` in all states and cases."""
    against = {}
    if any(row["kind"] in ("up", "weight", *study_file.OWN) for row in doc["loads"]):
        # a pile held less deep weighs less, but a push pulls harder at a deeper one
        groups = ("down", "density"), ("down", "density", "fixed_depth"), ("up",)
        against = dict.fromkeys(tuple(label for label, kind in wide.items() if kind in group) for group in groups)
        against.pop((), None)
    for every in (True, False) if len(wide) <= ALL else (False,):
        runs = _runs(wide, every, against)[:1 if best_alone else None]
        if (work := bars * len(set(map(_solution, runs)))) <= WORK:
            return runs, every, bool(against)
    raise StudyError(f"{path}: {work} bars to solve, more than {WORK}: compare fewer states or directions, or give fewer ranges")


def _says_nothing(rows):
    """The figures to leave out of these, state -> figure -> row: one that is 0 in every state, and one of a part that repeats that of its
    kind in each."""
    out = set()
    for figure in {figure for found in rows.values() for figure in found}:
        found = [some for some in rows.values() if figure in some]
        repeats = of_one_part(figure) and all(any({**some[figure], "figure": kind} == some.get(kind) for kind in BENDING.values())
                                              for some in found)
        if repeats or not any(some[figure]["high"] for some in found):
            out.add(figure)
    return out


def build(house_dir, kinds, sealed, sid, second=None, members=False):
    """The answer of a study as a plain dict: the figures and how the states rank in them, or with `members` what each part does in the
    first run. What `_says_nothing` is left out, and so is the ranking of a figure in which the states are alike.
    With `second`, another solver, the first run and the two at the ends are solved by both. The caller has checked spec and states."""
    path = study_file.find(house_dir, sid)
    if found := [p for p in study_file.validate_studies(house_dir, kinds, sealed) if p.startswith(f"{path}:")]:
        raise StudyError("\n".join(found))
    doc = spec.load_yaml(path)
    given = {label: study_file.levels(row) for label, row in study_file.labels(doc)}
    first = query.plain_index(states.derived_house(house_dir, kinds, sealed, doc["states"][0]), kinds)
    (doc, blows), bed = study_loads.blowing(doc, first), study_loads.bed(doc, first)
    ours = [*(wind.RANGES if blows else ()), *([flood.RANGE] if bed is not None else [])]
    given |= dict.fromkeys(ours, {"low": 0.0, "best": 0.5, "high": 1.0})
    held = {s: study_loads.State(house_dir, kinds, sealed, s, doc, given, blows, bed) for s in doc["states"]}
    _on_a_par(held)

    ready = [state for state in held.values() if not state.why]
    used = {*ours, *(label for state in ready for label in state.needs), *(label for label, row in study_file.labels(doc) if "kind" in row)}
    wide, cases = _wide(doc, given, used), study_file.cases(doc)
    runs, every, against = _planned(path, doc, wide, sum(state.bars for state in ready) * len(cases), best_alone=members)
    results, alone, firsts = {}, {}, {}
    for s, state in held.items():
        try:
            if not state.why:
                results[s], alone[s], firsts[s] = _worked_out(state, doc, given, runs, second)
        except solve.Unsolved as e:
            state.why.append(str(e))

    house, floors = spec.load_yaml(Path(house_dir) / "house.yml"), [row["on"] for row in doc.get("stiff_floors", [])]
    head = {"study_version": STUDY_VERSION, "house": {k: house.get(k) for k in ("id", "uuid", "name")}, "study": sid,
            "name": doc.get("name"), "use": USE}
    if bed is not None:
        head["above_the_water"] = {s: state.clear for s, state in held.items()}
    past, said = _warnings(doc, held, results)
    head |= {key: lines for key, lines in (("past_a_limit", past), ("warnings", said)) if lines}
    if results and not members:
        assumed = [label for label, row in study_file.labels(doc) if label in wide and "kind" not in row]
        head["measure_first"] = _measure_first(results, runs, assumed, floors)
    notes = {"touches_without_a_link": {s: state.touching for s, state in held.items()}}
    if any(state.gaps for state in held.values()):
        notes["gaps_with_braces"] = {s: state.gaps for s, state in held.items()}
    not_covered, method = _said(doc, blows is not None and any(wind.diagonal(blows.square, way) for way in blows.ways))
    notes |= {"cases": list(cases), **_listed(doc, given, used), "not_covered": not_covered, "method": method,
              "solved_with": solve.OWN.name, "checked_with": second.name if second and results else None}
    told = {s: state.about | {"no_figures_because": state.why} for s, state in held.items()}
    if members:
        for s in told:
            told[s] |= _viewer(firsts[s], given) if s in firsts else {"parts": [], "cases": {}}
        measured_in = {"from": "m", "to": "m", "moved": "m", "bending": "Pa", "along": "Pa", "share": SHARE}
        return head | {"states": told, "units": measured_in} | notes

    rows = {s: {figure: _row(figure, [run[figure] for run in found]) for figure in sorted(found[0])} for s, found in results.items()}
    left = _says_nothing(rows)
    for s in told:
        told[s]["figures"] = [row for figure, row in rows[s].items() if figure not in left] if s in rows else None
    answer = head | {"ranking": _ranking(results, left) if len(results) > 1 else [], "states": told}
    if len(cases) > 1:
        answer["by_case"] = _by_case(alone, left)
    how = EVERY if every else NOT_EVERY + (AGAINST if against else "")
    answer["runs"] = {"count": len(runs), "how": how, "best": "`best` where the study gives it, else the middle"}
    return answer | notes
