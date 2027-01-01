"""Breaker panels as a graph: which breaker turns what off, and what is on each (docs/spec-panels.md "Panels").

A device names its circuit, a circuit its panel, and a panel the circuit or the panel that feeds it; a device and a panel may name more that
feeds them. Only contradictions are refused; no electrical code is checked. A field with a problem of its own is None here, in the checks as
in `show`."""

from collections import Counter, defaultdict
from itertools import groupby

from . import units
from .links import reach, turned

FED = {"devices": "circuit", "circuits": "panel", "panels": "fed_from"}  # kind -> the field that names what feeds it
WIRED = ("circuits", "panels")  # what feeds only as long as it is fed; any other thing that feeds a panel makes its own power
NOWHERE = {"devices": "no breaker known",
           "panels": "no breaker known further up; the main breaker of the panel itself leaves the wires that come in live"}
MOST = 200  # the highest slot number, as in tools/house/spec.py
TRACED = {"all": "all traced", "some": "partly traced", "none": "not traced", "spare": "spare"}


def toward_street(items):
    """id -> the one next to it toward the street, in a list, for every device, circuit and panel: its load counts there."""
    return {eid: [near] if (near := data.get(FED[kind])) in items else [] for eid, (kind, data, *_) in items.items() if kind in FED}


def _others(item):
    return item.get("also_fed_by") or []


def _feeds(items, up):
    """circuit or panel id -> all that it feeds, `also_fed_by` included."""
    return turned({e: {*near, *(s for s in _others(items[e][1]) if s in items and items[s][0] in WIRED)} for e, near in up.items()})


def check(elements, err):
    """What feeds a device or a panel, what a circuit says of its slots, its neutral and what is on it, and the spaces of a panel. Loops are
    reported by the caller, except for the backfeeds returned here."""
    known = {e: v for e, v in sorted(elements.items()) if v[0] in FED}
    up, there, taken = toward_street(known), defaultdict(list), Counter()
    on = _feeds(known, up)
    backfeeds = set()
    for eid, (kind, item, f) in known.items():
        for other in _others(item):
            if other in up[eid]:
                err(f, item, "also_fed_by", f"{eid}.also_fed_by names {other}, which `{FED[kind]}` names already")
            elif elements[other][0] in WIRED and eid in reach(up, other):
                backfeeds.add((eid, other))
                err(f, item, "also_fed_by", f"{eid}.also_fed_by: {other} is itself fed by {eid}: name the generator or battery behind it")
        if kind != "circuits":
            continue
        taken[item.get("panel")] += item.get("poles") or len(set(item.get("slots") or [])) or 1
        _slots(eid, item, f, there, err)
        if item.get("traced") == "spare" and (fed := on.get(eid)):
            err(f, item, "traced", f"{eid}.traced is `spare`, so it feeds nothing, but {', '.join(fed[:8])} is on it: correct one")
        if eid in (item.get("shares_neutral") or []):
            err(f, item, "shares_neutral", f"{eid}.shares_neutral names itself: name the other circuit")
    for eid, (kind, item, f) in elements.items():
        if kind != "panels":
            continue
        spaces = item.get("spaces")
        if spaces is None:
            continue
        if spaces < taken[eid]:
            err(f, item, "spaces", f"{eid} has {spaces} spaces but its circuits take {taken[eid]} (a tandem slot counts as two)")
        for cid in on.get(eid, []):
            if (last := max((n for n, _ in _halves(*known[cid][1].get("slots") or [])), default=0)) > spaces:
                err(known[cid][2], known[cid][1], "slots", f"{cid}.slots names slot {last}, but {eid} has {spaces} spaces: correct one, "
                                                           "or leave `spaces` out if its numbers do not begin at 1")
    return backfeeds


def _halves(*slots):
    """The halves of slots: 7 is both, 7a one."""
    return [(int(str(slot).rstrip("ab")), half) for slot in slots for half in (slot[-1] if isinstance(slot, str) else "ab")]


def _slots(eid, item, f, there, err):
    """A breaker takes one slot, or half of one, for each pole, unless only one number is printed for all, and shares it with nothing.
    `there` holds what is in each half so far."""
    slots, poles, panel = item.get("slots") or [], item.get("poles"), item.get("panel")
    halves = _halves(*slots)
    if len(set(halves)) < len(halves):
        err(f, item, "slots", f"{eid}.slots names a slot twice")
    elif poles and len(slots) not in (0, 1, poles):
        err(f, item, "slots", f"{eid}.slots names {len(slots)} but its `poles` is {poles}: name one for each pole, or the only one printed")
    met = [(n, other) for n, half in sorted(set(halves)) for other in there[panel, n, half]]
    if panel and met:
        n, other = met[0]
        err(f, item, "slots", f"{eid} and {other} are both in slot {n} of {panel}: correct one, or name its halves, `{n}a` and `{n}b`")
    for n, half in set(halves):
        there[panel, n, half].append(eid)


def lines(eid, items):
    """What `show` says about the breaker of a device, a circuit or a panel (`items` is an index), and what is in the slots of a panel."""
    kind = items[eid][0]
    up, neutrals, out = toward_street(items), _neutrals(items), []
    on = _feeds(items, up)
    for n, (breaker, root) in enumerate([*_breakers(eid, items, up)] or [(NOWHERE[kind], eid)]):
        out += [f"{'or further up' if n else 'turn off at'}: {breaker}", *_still_live(root, items, up, on, neutrals)]
    out += _directory(eid, items, on, neutrals) if kind == "panels" else []
    return out + (_one_leg(eid, items, neutrals) if kind in WIRED else [])


def _breakers(eid, items, up):
    """Each breaker toward the street that turns `eid` off, nearest first, and the element that is dead with all it feeds when it is off."""
    for at in reach(up, eid):
        kind, item, *_ = items[at]
        if kind == "circuits":
            yield _place(at, items), at
        elif kind == "panels" and "fed_from" in item and not any(items[e][0] == "circuits" for e in up[at]):
            yield _place(up[at][0], items) if up[at] else "an unknown breaker of an unknown panel", at


def _still_live(root, items, up, on, neutrals):
    """What else must be off when `root` is off, and with it all that it feeds as far as is written, and why."""
    dead, too, unknown = set(reach(on, root)), {}, []
    for eid in [e for e in up if _others(items[e][1])]:
        kind, item, *_ = items[eid]
        for other in [*(up[eid] if eid != root else []), *(e for e in _others(item) if e != root)]:
            own = kind == "panels" and (items[other][0] not in WIRED or eid in reach(up, other))  # power that does not come through `root`
            if eid in dead and (own or other not in dead) or own and other in dead:
                too.setdefault(other, f"it also feeds {eid}")
        if kind == "panels" and eid in dead and eid != root and not up[eid]:
            unknown.append(f"  what else feeds {eid} is not known, so it may stay live")
    for eid in sorted({*dead, *too} & neutrals.keys()):
        for other in _sharing(eid, items, neutrals):
            if other not in dead:
                far = len({items[e][1].get("panel") for e in (eid, other)} - {None}) == 2
                too.setdefault(other, f"it shares a neutral with {eid}{', which is on another panel' * far}")
    return [f"  turn off {_place(e, items)} too: {why}" for e, why in too.items()] + unknown


def _where(item):
    slots = sorted(item.get("slots") or [], key=_halves)
    return f"slot{'s' * (len(slots) > 1)} {', '.join(map(str, slots))}" if slots else "unknown slot"


def _panel(eid, items):
    """A panel by id, name and room, for who has yet to find it."""
    return ", ".join([eid, *(items[eid][1][key] for key in ("name", "room") if items[eid][1].get(key))]) if eid else "an unknown panel"


def _place(eid, items):
    kind, item, *_ = items[eid]
    if kind == "panels":
        return f"an unknown breaker of {_panel(eid, items)}"
    about = [f"{_where(item)} of {_panel(item.get('panel'), items)}" if kind == "circuits" else item.get("name"),
             TRACED["none"] if item.get("traced") == "none" else None]
    return f"{eid} ({', '.join(filter(None, about))})" if any(about) else eid


def _neutrals(items):
    """circuit id -> those that it shares a neutral with, whichever of them says so."""
    said = {e: item.get("shares_neutral") or [] for e, (kind, item, *_) in items.items() if kind == "circuits"}
    back = turned(said)
    return {e: said.get(e, []) + back.get(e, []) for e in said if said[e] or e in back}


def _sharing(eid, items, neutrals):
    """The circuits on the neutral of one."""
    return sorted(reach(neutrals, eid)[1:])


def _legs(slots, doubles):
    """(circuit -> its leg, 0 or 1, when all its `slots` are on one; the breaker of 240 V that alone speaks for a panel numbered down each
    side, else None). The `doubles` are the breakers of 240 V."""
    # the legs take turns from row to row, and a breaker of 240 V takes two rows: slots 1 and 3 where 2 is beside 1, as in most panels, but
    # 1 and 2 where 2 is under it. One alone in slots like 1 and 2 may show such a panel, or be a mistake
    far = {e: max(slots[e]) - min(slots[e]) for e in doubles}
    down = [e for e in doubles if far[e] == 1] if 2 not in far.values() else []
    legs = {e: {(n if len(down) > 1 else (n + 1) // 2) % 2 for n in numbers} for e, numbers in slots.items()}
    return {e: min(on) for e, on in legs.items() if len(on) == 1}, down[0] if len(down) == 1 else None


def _one_leg(eid, items, neutrals):
    """What is likely on one of the two legs of a US split-phase panel and should be on both: of a circuit, or of all in a panel."""
    pid = eid if items[eid][0] == "panels" else items[eid][1].get("panel")
    here = {e: item for e, (kind, item, *_) in sorted(items.items())
            if kind == "circuits" and item.get("panel") == pid and item.get("slots")}
    volts = {e: units.size(item, "voltage", "voltage") for e, item in here.items()}
    if not pid or units.size(items[pid][1], "voltage", "voltage") != 240 or 120 not in volts.values():
        return []
    leg, odd = _legs({e: [n for n, _ in _halves(*item["slots"])] for e, item in here.items()}, [e for e in here if volts[e] == 240])
    mine, out = [e for e in here if eid in (e, pid)], []
    for e in mine:
        if volts[e] == 240 and len(here[e]["slots"]) == 2 and (e in leg or e == odd):
            where = "on one leg, which gives no 240 V" if e in leg else "on opposite sides"
            unless = ", unless the panel is numbered down each side" * (e == odd)
            out.append(f"{_where(here[e])} of {e} are likely {where}{unless}: check the numbers")
    if odd:
        # Two slots share a leg under both conventions exactly when they agree modulo four.
        both = {e: {n % 4 for n, _ in _halves(*item["slots"])} for e, item in here.items()}
        leg = {e: min(on) for e, on in both.items() if len(on) == 1}
    why = "are likely on one leg, so that wire carries the current of both, and no breaker guards it: ask an electrician"
    for e in mine:
        if volts[e] == 120 and e in leg:
            out += [f"{e} and {other} share a neutral and {why}" for other in _sharing(e, items, neutrals)
                    if volts.get(other) == 120 and leg.get(other) == leg[e] and (eid == e or e < other)]
    return out


def _directory(pid, items, on, neutrals):
    """A line for each breaker of a panel, by its slot, and the slots and halves of slots of which nothing is written."""
    rows, straight, used = [], [], set()
    for eid in on.get(pid, []):
        kind, item, *_ = items[eid]
        if kind != "circuits":
            straight.append(f"no breaker known: feeds {eid}")
            continue
        slots, poles = item.get("slots") or [], item.get("poles") or 1
        halves = sorted(_halves(*slots))
        used.update(halves)
        size = [str(item.get("breaker") or "unknown size")] + [f"{poles} poles"] * (poles > max(len(slots), 1))
        about = [f"feeds {', '.join(on[eid])}"] if eid in on else []
        about += [TRACED[item["traced"]]] if item.get("traced") else []
        about = about or ["nothing written about what it feeds"]
        about += [f"shares a neutral with {', '.join(sharing)}"] if (sharing := _sharing(eid, items, neutrals)) else []
        named = f"{eid} ({item['name']})" if item.get("name") else eid
        rows.append((halves or [(MOST + 1, "")], eid, f"{_where(item)}: {', '.join([*size, named, *about])}"))
    highest = max((n for n, _ in used), default=0)
    last = min(max(items[pid][1].get("spaces") or 0, highest), MOST)
    left = [(n, [h for h in "ab" if (n, h) not in used]) for n in range(1, last + 1)]
    empty = [n if len(halves) == 2 else f"{n}{halves[0]}" for n, halves in left if halves]
    runs = [[n for _, n in run] for _, run in groupby(enumerate(empty), lambda at: at[1] - at[0] if isinstance(at[1], int) else at[1])]
    spans = ", ".join(f"{run[0]}" if len(run) == 1 else f"{run[0]} to {run[-1]}" for run in runs)
    return [row for *_, row in sorted(rows)] + straight + ([f"nothing written about slot{'s' * (len(empty) > 1)} {spans}"] if spans else [])
