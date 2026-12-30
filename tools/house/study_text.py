"""The answer of a study (tools/house/studies.py) as it is printed: in words, for whoever reads it first, or whole as JSON."""

import json
import re

from . import solve, studies

MORE = ("All of it, with every part and case, the numbers that were used and the method: --json. "
        'What the words mean: docs/spec-studies.md "The answer".')
ALIKE = "In all states alike, to 1%, in every run and case"
NONE = "No share that is counted goes above 1 in these runs. That says little: only bending and buckling are counted, on assumed numbers."


def _three(row):
    return "".join(f"{row[end]:g}".rjust(10) for end in ("low", "best", "high"))


def _said(orders, count):
    """The orders of the states in a figure, in a line."""
    return "; ".join(f"{row['order']} in {'all' if row['runs'] == count else str(row['runs']) + ' of'} {count} runs" + (
        f" (with {', '.join(f'{label} {end}' for label, end in row['when'].items())})" if row.get("when") else "") for row in orders)


def text(a):
    """What stands in the way of an answer, what goes past a limit, how the states compare and in what, and what is left out."""
    out = [f"{a['name'] or a['study']}: the study {a['study']} of {a['house']['name'] or a['house']['id']}", a["use"]]
    found = {s: {row["figure"]: row for row in state["figures"]} for s, state in a["states"].items() if state["figures"] is not None}
    wide, count = max(map(len, a["states"])), a["runs"]["count"]

    def part(title, lines):
        if lines:
            out.extend(["", title, *lines])

    part("NO FIGURES, so these states are not compared:", [f"  {s}: {why}" for s, state in a["states"].items() if state["figures"] is None
                                                           for why in state["no_figures_because"]])
    part("May carry a part though no link says so, and counts for nothing until its `on` or `ties` names it:",
         [f"  {s}: {eid} at {', '.join(held)}" for s, some in a["touches_without_a_link"].items() for eid, held in some.items()])
    part("The lowest beam or floor, in metres:", [
        f"  {s}: {c['lowest']}, {c['above_the_ground']:g} above the ground, {c['above_the_water']:g} above the deepest water"
        for s, c in a.get("above_the_water", {}).items() if c])
    if found:
        part("Past an assumed limit:", [f"  {line}" for line in a.get("past_a_limit", [NONE])])
    part("Warnings:", [f"  {line}" for line in a.get("warnings", [])])
    ranked = {row["figure"]: row for row in a["ranking"]}
    names = list(dict.fromkeys(figure for some in found.values() for figure in some if not studies._single(figure)))
    lines = []
    for figure in (figure for figure in names if figure in ranked):
        lines.append(f"{figure}, {found[next(iter(found))][figure]['unit']}: {_said(ranked[figure]['orders'], count)}")
        lines += [f"    {s.ljust(wide)}{_three(row)}  {', '.join(filter(None, (row.get('element'), row.get('case'))))}".rstrip()
                  for s, some in found.items() for row in [some[figure]]]
        for case, orders in ranked[figure].get("by_case", {}).items():
            best = ", ".join(f"{s} {three[1]:g}" for s, three in a["by_case"][figure][case].items())
            lines.append(f"  but in the case {case}: {_said(orders, count)}; at best {best}")
    runs = f"The runs: {a['runs']['how']}."
    if len(found) > 1:
        part(f"How the states compare: low, best and high over {count} runs, each state in its worst case; the smallest first, `=` for "
             "less than 1% apart.", [f"{runs} {a['runs']['counts']}.", *lines])
        part("Part by part, the largest bending stress as a share of the assumed limit, where the states differ (at best):", [
            f"  {figure.removeprefix(studies.BENDING.format(''))}: {_said(ranked[figure]['orders'], count)}; "
            + ", ".join(f"{s} {some[figure]['best']:g}" for s, some in found.items()) for figure in ranked if studies._single(figure)])
    for s, some in found.items():
        rest = [f"  {figure}: {' / '.join(f'{row[end]:g}' for end in ('low', 'best', 'high'))} {row['unit']}"
                + f" ({', '.join(filter(None, (row.get('element'), row.get('case'))))})" * bool(row["high"])
                for figure, row in some.items() if figure in names and figure not in ranked]
        if len(found) == 1:
            part(f"The figures of {s}: low / best / high over {count} runs, in the worst case.", [runs, *rest])
        elif all(figure in other for other in found.values() for figure in names if figure not in ranked):
            part(f"{ALIKE} (low / best / high):", rest)
            break
        else:
            part(f"{s}, where the states do not differ or not all have the figure (low / best / high):", rest)
    part("Room under the braces, in metres:", [
        f"  {s}: between {' and '.join(gap['between'])}: {gap['width_m']:g} wide, {gap['least_height_m']:g} high at the lowest, "
        f"{gap['walkable_width_m']:g} to walk upright ({', '.join(gap['braces'])})"
        for s, gaps in a.get("gaps_with_braces", {}).items() for gap in gaps])
    part("Measure first: what each assumption alone changes between its ends, as a share of the figure at best.", [
        f"  {row['of']}: " + "; ".join([*(f"{figure} is 0 at best and not at an end" for figure in row.get("appears", [])),
                                         *(f"{figure} {share:.0%}" for figure, share in row.items() if isinstance(share, float) and share)])
        for row in a.get("measure_first", [])])
    part("Not covered:", [f"  - {line}" for line in a["not_covered"]])
    return "\n".join([*out, "", MORE]) + "\n"


def render(house_dir, kinds, sealed, sid, members=False, verify=False, whole=False):
    """(What is printed, why that is no answer or None): the text, or with `whole` or `members` JSON. A state without figures is none."""
    made = studies.build(house_dir, kinds, sealed, sid, solve.opensees() if verify else None, members)
    none = [f"{s} has no figures: {'; '.join(state['no_figures_because'])}"
            for s, state in made["states"].items() if state["no_figures_because"]]
    if not (whole or members):
        return text(made), "\n".join(none) or None
    printed = json.dumps(made, indent=None if members else 2, sort_keys=False, ensure_ascii=True, allow_nan=False) + "\n"
    return re.sub(r"\[\s+([-\d.e]+),\s+([-\d.e]+),\s+([-\d.e]+)\s+\]", r"[\1, \2, \3]", printed), "\n".join(none) or None
