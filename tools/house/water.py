"""Pipes as graphs: what feeds what, which valve shuts it off, where a drain runs and where it is vented (docs/spec-format.md "Water").

Every pipe names the next one toward the street (`branch_of`), or the device or equipment it comes out of (`source`) or, for a drain,
empties into (`into`). Only contradictions are refused; no plumbing code is checked. The answers are for `show`,
which also reads a spec that fails its checks, so a value of the wrong shape is a missing link here, never a traceback."""

from fractions import Fraction

from . import units
from .links import reach, turned
from .redact import shown_id

FITTED = ("devices", "equipment")  # the kinds with `supply` and `drain`
FALL_SLACK = Fraction(105, 100)  # a vertical pipe falls its whole length, and both are read off a tape


def _target(items, ref, *kinds):
    return ref if isinstance(ref, str) and ref in items and items[ref][0] in kinds else None


def _carries(items, pid):
    found = items[pid][1].get("carries")
    return found if isinstance(found, str) else None


def _network(items, pid):
    own = _carries(items, pid)
    return own if own in ("gas", "drain", "vent") else "water"


def _supply(items, eid):
    """The pipes that `eid` names in its `supply`."""
    listed = items[eid][1].get("supply")
    return [p for p in listed if _target(items, p, "pipes")] if isinstance(listed, list) else []


def _pumped(items, eid):
    """Whether what runs out of the device `eid` is lifted: its own `drain` has a `rise`."""
    kind, data, _ = items[eid]
    drain = _target(items, data.get("drain"), "pipes")
    return kind == "devices" and drain is not None and items[drain][1].get("rise") is not None


def _toward_street(items):
    """For water, gas, drain and vent: id -> the ids next to it toward the street, for every such pipe and all that has a `supply` or
    `drain`. They are apart, since the gas that goes into a heater does not come out of its hot tap. All but gas is water to what it goes
    into: a drain may fill a cistern, and a pipe in a `supply` may be written as the wrong kind."""
    networks = {"water": {}, "gas": {}, "drain": {}, "vent": {}}
    emptied = turned({p: [_target(items, data.get("into"), *FITTED)] for p, (kind, data, _) in items.items() if kind == "pipes"})
    for eid, (kind, data, _) in items.items():
        if kind == "pipes":
            own = _network(items, eid)
            end = data.get("into" if own == "drain" else "source")
            near = _target(items, data.get("branch_of"), "pipes") or _target(items, end, *FITTED)
            networks[own][eid] = [near] if near else []
        elif kind in FITTED:
            ways_in = _supply(items, eid) + emptied.get(eid, [])
            networks["water"][eid] = [p for p in ways_in if _network(items, p) != "gas"]
            networks["gas"][eid] = [p for p in ways_in if _network(items, p) == "gas"]
            drain = _target(items, data.get("drain"), "pipes")
            networks["drain"][eid] = [drain] if drain else []
    return networks


def _origins(supply, start):
    """(where the water or gas of `start` comes in, whether that is said): the ways up that end, at a pipe from outside or where the spec
    stops. Where one only goes round, it could be anywhere in that loop."""
    above = reach(supply, start)
    ends = {e for e in above if not supply.get(e)}
    said = set(reach({**turned({e: supply.get(e, []) for e in above}), "": ends}, ""))
    loops = {e for e in above if e not in said and any(e in reach(supply, up) for up in supply[e])}
    return ends | loops, not loops


def shut_offs(items, supply, pid):
    """The valves that each stop the water or gas to the pipe `pid` on their own, nearest first."""
    origins = _origins(supply, pid)[0]
    at = {p: [] for p in reach(supply, pid) if items[p][0] == "pipes"}
    for vid, (kind, data, _) in sorted(items.items()):
        if kind == "valves" and isinstance(data.get("pipe"), str) and data["pipe"] in at:
            at[data["pipe"]].append(vid)
    return [v for p, valves in at.items() if valves and origins.isdisjoint(reach(supply, pid, p)) for v in valves]


def slope(data, key="fall"):
    """How much a pipe falls (or by `rise` climbs) for each metre of its length, or None when the spec does not say."""
    try:
        length = units.to_si(data["length"], "length")
        return units.to_si(data[key], "length") / length if length > 0 else None
    except (KeyError, units.UnitError):
        return None


def lines(items, eid):
    """What `show` says about the pipes at `eid` (`items` is an index): its valves, what it feeds, where it drains, its vents. For a
    circuit, what can no longer drain without it."""
    kind, data, _ = items[eid]
    if kind not in ("pipes", "valves", "circuits", *FITTED):
        return []
    networks, out = _toward_street(items), []
    supplies, drains = {own: networks[own] for own in ("water", "gas")}, networks["drain"]

    def noted(one, *words):
        words += tuple(s for s in ("new", "demolish") if s == items[one][1].get("status"))
        return one + (f" ({', '.join(words)})" if words else "")

    def valve(vid):
        return noted(vid, *(str(items[vid][1][k]) for k in ("name", "room") if k in items[vid][1]))

    def leg(one):
        what, item, _ = items[one]
        if what != "pipes":
            circuit = _pumped(items, one) and _target(items, item.get("circuit"), "circuits")
            return noted(one, *([f"needs {circuit}"] if circuit else []))
        known = slope(item)
        fall = f"{float(known):.1%}" if known is not None and 0 <= known <= FALL_SLACK else "unknown"
        return noted(one, *([f"slope {fall}"] if item.get("rise") is None else []))

    def upstream(word, links, start):
        back = turned(links)
        if start in links and (kind not in FITTED or start in back):
            out.append(f"{word}: {', '.join(e for e in reach(back, start) if e != eid) or 'nothing'}")

    if kind == "circuits":
        pumps = [e for e, (_, item, _) in items.items() if item.get("circuit") == eid and _pumped(items, e)]
        stuck = reach({**turned(drains), eid: pumps}, eid)[1:]
        return [f"without it nothing runs out of: {', '.join(stuck)}"] if stuck else []
    for own, supply in supplies.items():
        for pid in [p for p in _supply(items, eid) if p in supply[eid]] if kind in FITTED else [eid] if eid in supply else []:
            found = shut_offs(items, supply, pid)
            out.append(f"shut off {pid}{f' ({c})' if (c := _carries(items, pid)) else ''} at: "
                       + (", or ".join(map(valve, found)) or "no valve known")
                       + ("" if _origins(supply, pid)[1] else
                          f"; {own} that goes round reaches it, and the spec does not say where that comes in"))
    start = _target(items, data.get("pipe"), "pipes") if kind == "valves" else eid
    for supply in supplies.values():
        upstream("feeds", supply, start)
    if start in drains and kind != "valves":
        upstream("drains", drains, start)
        way, vents = reach(drains, start), networks["vent"]
        run = [e for e in way if e != eid or kind == "pipes"]
        out += [f"runs out through: {', then '.join(map(leg, run))}"] if run else []
        off = [noted(v, *(f"off {on}" for on in vents[v])) for v in reach({**turned(vents), "": way}, "") if v in vents]
        out += [f"vents on the way out: {', '.join(off)}"] if off else []
    return out


def check(items, err):
    """`branch_of` keeps to one kind of water or to gas, and a vent to drains; hot water has a source; `supply`, `drain` and `into` name
    what can be there; a pipe falls or rises no further than it is long; and water that runs out through a drain comes in somewhere. Loops
    of `branch_of`, `into` and `drain` are reported by the caller."""
    supply = _toward_street(items)["water"]
    back = turned(supply)
    fed = set(reach({**back, "": [e for e in {**supply, **back} if not supply.get(e)]}, ""))  # by a drain `into` it too
    for eid, (kind, item, f) in sorted(items.items()):
        def say(key, why, item=item, f=f):
            err(f, item, key, why)

        if kind == "pipes":
            _pipe(eid, item, items, say)
        elif kind in FITTED:
            for pid in item.get("supply") or []:
                if (wrong := _carries(items, pid)) in ("drain", "vent"):
                    say("supply", f"{eid}.supply: {pid} is a {wrong}: "
                                  f"{'name it in `drain`' if wrong == 'drain' else 'leave it out'}, or correct what it `carries`")
            drain = _target(items, item.get("drain"), "pipes")
            for pid in supply[eid] if drain else []:
                if pid in fed or eid in reach(supply, pid):  # a boiler of a sealed loop may have a drain of its own
                    continue
                loop = _origins(supply, pid)[0]
                fed.update(reach({**back, "": loop}, ""))  # one report for a loop
                if sum(items[e][0] in FITTED for e in loop) == 1:  # it drinks what it gives; a sealed heating loop goes through more
                    say("supply", f"{eid}.supply: the water of {pid} only goes round ({', '.join(sorted(loop)[:8])}), yet {eid} lets it "
                                  "out through its `drain`: correct a `supply`, or add the pipe that feeds the loop")
            wrong = drain and _carries(items, drain)
            if wrong == "vent":
                say("drain", f"{eid}.drain: {drain} is a vent: name the drain it branches off, or correct what it `carries`")
            elif wrong and wrong != "drain":
                what = "gas" if wrong == "gas" else f"{wrong} water"
                say("drain", f"{eid}.drain: {drain} carries {what}: name it in `supply`, or correct what it `carries`")


def _pipe(eid, item, items, say):
    own = _carries(items, eid)
    main = _target(items, item.get("branch_of"), "pipes")
    if own == "drain" and "source" in item:
        say("source", f"{eid}.source: a drain has none: what empties into it names it in `drain`")
    elif own not in (None, "drain") and item.get("into") is not None:
        say("into", f"{eid}.into: only a drain empties into something, and {eid} carries {own}: correct one of them")
    elif None not in (item.get("branch_of"), item.get("into")):
        say("into", f"{eid} has both `branch_of` and `into`: a drain empties into one of them")
    elif "branch_of" in item and "source" in item:
        say("source", f"{eid} has both `branch_of` and `source`: a pipe starts at one of them")
    elif main and own and _carries(items, main) not in (None, own, *(["drain"] if own == "vent" else [])):
        hint = {"hot": "hot water comes out of a heater (`source`)", "vent": "a vent branches off a drain or another vent"}.get(
            own, "correct one of them")
        say("branch_of", f"{eid} carries {own} but {main} carries {_carries(items, main)}: {hint}")
    elif own == "hot" and "branch_of" not in item and "source" not in item and item.get("status") != "demolish":
        say("carries", f"{eid} carries hot water from nowhere: name its heater (`source`) or the hot pipe it is a `branch_of`")
    else:
        for key in ("source", "into"):
            if item.get(key) is not None and not _target(items, item[key], *FITTED):
                say(key, f"{eid}.{key}: {shown_id(item[key])} must be a device or equipment")
    if None not in (item.get("fall"), item.get("rise")):
        say("rise", f"{eid} has both `fall` and `rise`: a drain runs down by itself or is pumped up")
    for key, does in (("fall", "falls"), ("rise", "rises")):
        if (slope(item, key) or 0) > FALL_SLACK:
            say(key, f"{eid} {does} further than its `length`: correct one of them")
