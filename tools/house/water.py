"""Water pipes as a graph: what feeds what, which valve shuts it off, where a drain runs (docs/spec-format.md "Water").

Every pipe names the next one toward the street (`branch_of`), a drain the pipe it empties into, or for supply the device or
equipment it comes out of (`source`). Only contradictions are refused; no plumbing code is checked. The answers are for `show`,
which also reads a spec that fails its checks, so a value of the wrong shape is a missing link here, never a traceback."""

from fractions import Fraction

from . import units
from .redact import shown_id

FITTED = ("devices", "equipment")  # the kinds with `supply` and `drain`
FALL_SLACK = Fraction(105, 100)  # a vertical pipe falls its whole length, and both are read off a tape
KNOWN = {"cold", "hot", "drain"}  # mirrors the `carries` enum of kinds.toml (a test checks it)


def _target(items, ref, *kinds):
    return ref if isinstance(ref, str) and ref in items and items[ref][0] in kinds else None


def _carries(items, pid):
    found = items[pid][1].get("carries")
    return found if isinstance(found, str) and found in KNOWN else None


def _toward_street(items):
    """(supply, drains): id -> the ids next to it toward the street, for every pipe and all that has a `supply` or `drain`."""
    supply, drains = {}, {}
    for eid, (kind, data) in items.items():
        if kind == "pipes":
            near = _target(items, data.get("branch_of"), "pipes") or _target(items, data.get("source"), *FITTED)
            (drains if _carries(items, eid) == "drain" else supply)[eid] = [near] if near else []
        elif kind in FITTED:
            listed = data.get("supply") if isinstance(data.get("supply"), list) else []
            supply[eid] = [p for p in listed if _target(items, p, "pipes")]
            drain = _target(items, data.get("drain"), "pipes")
            drains[eid] = [drain] if drain else []
    return supply, drains


def _reach(links, start, closed=None):
    """`start` and everything the links lead to from it, nearest first, without going through `closed`."""
    queue = [start] if start != closed else []
    seen = {closed, *queue}
    for at in queue:
        for to in links.get(at, []):
            if to not in seen:
                seen.add(to)
                queue.append(to)
    return queue


def _turned(links):
    back = {}
    for eid, near in sorted(links.items()):
        for to in near:
            back.setdefault(to, []).append(eid)
    return back


def _origins(supply, start):
    """(where the water of `start` comes in, whether that is said): the ways up that end, at a pipe from outside or where the spec stops.
    Where one only goes round, it could be anywhere in that loop."""
    above = _reach(supply, start)
    ends = {e for e in above if not supply.get(e)}
    said = set(_reach({**_turned({e: supply.get(e, []) for e in above}), "": ends}, ""))
    loops = {e for e in above if e not in said and any(e in _reach(supply, up) for up in supply[e])}
    return ends | loops, not loops


def shut_offs(items, supply, pid):
    """The valves that each stop the water to the pipe `pid` on their own, nearest first."""
    origins = _origins(supply, pid)[0]
    at = {p: [] for p in _reach(supply, pid) if items[p][0] == "pipes"}
    for vid, (kind, data) in sorted(items.items()):
        if kind == "valves" and isinstance(data.get("pipe"), str) and data["pipe"] in at:
            at[data["pipe"]].append(vid)
    return [v for p, valves in at.items() if valves and origins.isdisjoint(_reach(supply, pid, p)) for v in valves]


def slope(data):
    """How much a pipe falls for each metre of its length, or None when the spec does not say."""
    try:
        length = units.to_si(data["length"], "length")
        return units.to_si(data["fall"], "length") / length if length > 0 else None
    except (KeyError, units.UnitError):
        return None


def lines(items, eid):
    """What `show` says about the water at `eid` (`items`: id -> (kind, data)): its valves, what it feeds, where it drains."""
    kind, data = items[eid]
    if kind not in ("pipes", "valves", *FITTED):
        return []
    supply, drains = _toward_street(items)
    out = []

    def among(links, start):
        rest = [e for e in _reach(links, start) if e != eid]
        return ", ".join(rest) or "nothing"

    def valve(vid):
        about = [str(items[vid][1][k]) for k in ("name", "room") if k in items[vid][1]]
        about += [s for s in ("new", "demolish") if s == items[vid][1].get("status")]
        return vid + (f" ({', '.join(about)})" if about else "")

    def fall(pid):
        known = slope(items[pid][1])
        return f"{pid} (slope {'unknown' if known is None or not 0 <= known <= FALL_SLACK else f'{float(known):.1%}'})"

    start = _target(items, data.get("pipe"), "pipes") if kind == "valves" else eid
    for pid in supply.get(eid, []) if kind in FITTED else [eid] if kind == "pipes" and eid in supply else []:
        found = shut_offs(items, supply, pid)
        out.append(f"shut off {pid}{f' ({c})' if (c := _carries(items, pid)) else ''} at: "
                   + (", or ".join(map(valve, found)) or "no valve known")
                   + ("" if _origins(supply, pid)[1] else
                      "; water that goes round reaches it, and the spec does not say where that comes in"))
    if start in supply and (kind not in FITTED or start in _turned(supply)):
        out.append(f"feeds: {among(_turned(supply), start)}")
    if start in drains and kind != "valves":
        if kind == "pipes":
            out.append(f"drains: {among(_turned(drains), start)}")
        run = [p for p in _reach(drains, start) if items[p][0] == "pipes"]
        out += [f"runs out through: {', then '.join(map(fall, run))}"] if run else []
    return out


def check(elements, err):
    """`branch_of` keeps to one kind of water, hot water has a source, `supply` and `drain` name pipes of their kind, a pipe falls no
    further than it is long, and water that runs out through a drain comes in somewhere. Loops of `branch_of` are reported by the caller."""
    items = {e: (kind, item) for e, (kind, item, _) in elements.items() if isinstance(item, dict)}
    supply = _toward_street(items)[0]
    back = _turned(supply)
    fed = set(_reach({**back, "": [e for e, near in supply.items() if not near]}, ""))
    for eid, (kind, item) in sorted(items.items()):
        def say(key, why, item=item, f=elements[eid][2]):
            err(f, item, key, why)

        if kind == "pipes":
            _pipe(eid, item, items, say)
        elif kind in FITTED:
            for pid in supply[eid]:
                if _carries(items, pid) == "drain":
                    say("supply", f"{eid}.supply: {pid} is a drain: name it in `drain`, or correct what it `carries`")
            drain = _target(items, item.get("drain"), "pipes")
            for pid in supply[eid] if drain else []:
                if pid in fed or pid not in supply or eid in _reach(supply, pid):  # a boiler of a sealed loop may have a drain of its own
                    continue
                loop = _origins(supply, pid)[0]
                fed.update(_reach({**back, "": loop}, ""))  # one report for a loop
                if sum(items[e][0] in FITTED for e in loop) == 1:  # it drinks what it gives; a sealed heating loop goes through more
                    say("supply", f"{eid}.supply: the water of {pid} only goes round ({', '.join(sorted(loop)[:8])}), yet {eid} lets it "
                                  "out through its `drain`: correct a `supply`, or add the pipe that feeds the loop")
            wrong = drain and _carries(items, drain)
            if wrong and wrong != "drain":
                say("drain", f"{eid}.drain: {drain} carries {wrong} water: name it in `supply`, or correct what it `carries`")


def _pipe(eid, item, items, say):
    own = _carries(items, eid)
    main = _target(items, item.get("branch_of"), "pipes")
    if own == "drain" and "source" in item:
        say("source", f"{eid}.source: a drain has none: what empties into it names it in `drain`")
    elif "branch_of" in item and "source" in item:
        say("source", f"{eid} has both `branch_of` and `source`: a pipe starts at one of them")
    elif main and own and _carries(items, main) not in (None, own):
        hint = "hot water comes out of a heater (`source`)" if own == "hot" else "correct one of them"
        say("branch_of", f"{eid} carries {own} but {main} carries {_carries(items, main)}: {hint}")
    elif own == "hot" and "branch_of" not in item and "source" not in item and item.get("status") != "demolish":
        say("carries", f"{eid} carries hot water from nowhere: name its heater (`source`) or the hot pipe it is a `branch_of`")
    elif isinstance(item.get("source"), str) and item["source"] in items and not _target(items, item["source"], *FITTED):
        say("source", f"{eid}.source: {shown_id(item['source'])} must be a device or equipment")
    steep = slope(item)
    if steep is not None and steep > FALL_SLACK:
        say("fall", f"{eid} falls further than its `length`: correct one of them")
