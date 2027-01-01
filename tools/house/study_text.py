"""The answer of a study (tools/house/studies.py) as it is printed: in words, for whoever reads it first, or whole as JSON."""

import json
import re

from . import solve, studies

MORE = ("All of it, with the figures of every part and case, the numbers that were used and the method: --json. "
        'What the words mean: docs/spec-studies.md "The answer".')
NONE = "No share that is counted goes above 1 in these runs. That says little: only bending and buckling are counted, on assumed numbers."
# why a figure is what it is, not how good a state is: in --json alone
LEFT = {studies.PRESSED, studies.BUCKLING["post"], studies.WEIGHT, studies.ASIDE, *studies.WATER}


def _cell(row):
    """The best number and the ends, `!` after a share that is past its limit at the best."""
    if not row:
        return "-"
    past = "!" * (row["unit"].startswith("share") and row["best"] > 1)
    return f"{row['best']:g}{past} ({studies.short(row['low'], 2):g}-{studies.short(row['high'], 2):g})"


def _table(head, rows):
    """Lines of cells in columns under the names of the states, and what each line is about before them."""
    first = max((len(about) for about, _ in rows), default=0)
    size = max(len(cell) for cells in (head, *(cells for _, cells in rows)) for cell in cells) + 2
    return [f"  {about.ljust(first)}{''.join(cell.rjust(size) for cell in cells)}" for about, cells in [("", head), *rows]]


def _cases(cases, states):
    """A figure in each case at the best numbers, the worst first: alike ones in one line, and none of less than half the worst."""
    alike = {}
    for case, some in cases.items():
        alike.setdefault(tuple(some[s][1] if s in some else 0.0 for s in states), []).append(case)
    most = max(map(max, alike))
    return [(" / ".join(names), [f"{v:g}" for v in values]) for values, names in sorted(alike.items(), key=lambda one: -max(one[0]))
            if max(values) >= most / 2]


def text(a):
    """What stands in the way of an answer, how the states compare, what goes past a limit, and what is left out."""
    out = [f"{a['name'] or a['study']}: the study {a['study']} of {a['house']['name'] or a['house']['id']}", a["use"]]
    found = {s: {row["figure"]: row for row in state["figures"]} for s, state in a["states"].items() if state["figures"] is not None}
    units = {figure: row["unit"] for some in found.values() for figure, row in some.items()}
    floors = [figure for figure in units if figure.startswith(studies.SWAY.format(""))]
    names = {figure: figure.removeprefix("largest ") for figure in units
             if figure not in LEFT and not studies.of_one_part(figure) and not (floors and figure == studies.SIDEWAYS)}

    cells = {figure: [_cell(some.get(figure)) for some in found.values()] for figure in names}

    def part(title, lines):
        if lines:
            out.extend(["", title, *lines])

    part("NO FIGURES, so these states are not compared:", [f"  {s}: {why}" for s, state in a["states"].items() if state["figures"] is None
                                                           for why in state["no_figures_because"]])
    part("May carry a part though no link says so, and counts for nothing until its `on` or `ties` names it:",
         [f"  {s}: {eid} at {', '.join(held)}" for s, some in a["touches_without_a_link"].items() for eid, held in some.items()])
    if found:
        part(f"The figures, each state in its worst case: at the best numbers (least-most of {a['runs']['count']} runs). A share above 1 "
             "is past its limit, with `!` already at the best numbers.", _table([*found], [
                 (f"{name}, {units[figure].split(' of ')[0]}", cells[figure]) for figure, name in names.items()]))
        part("Where they differ, the smallest first: `<` where no run has it the other way, a comma where the assumptions decide.",
             [f"  {names[row['figure']]}: {row['order']}" for row in a["ranking"]
              if row["figure"] in names and ("<" in row["order"] or len(set(cells[row["figure"]])) > 1)])
        part("Past an assumed limit, while the figures count on it as if it held:", [f"  {line}" for line in a.get("past_a_limit", [NONE])])
        for figure in names if "by_case" in a else ():
            if figure in floors or figure in (studies.BENDING["pile"], studies.BENDING["post"]):
                part(f"Case by case, the worst first, at the best numbers: {names[figure]}, {units[figure]}",
                     _table([*found], _cases(a["by_case"][figure], found)))
    part("Warnings:", [f"  {line}" for line in a.get("warnings", [])])
    part("The lowest beam or floor, in metres:", [
        f"  {s}: {c['lowest']}, {c['above_the_ground']:g} above the ground, {c['above_the_water']:g} above the deepest water"
        for s, c in a.get("above_the_water", {}).items() if c])
    room = []
    for state, gaps in a.get("gaps_with_braces", {}).items():
        measured = [gap for gap in gaps if "no_figures_because" not in gap]
        if measured:
            worst = min(measured, key=lambda gap: (gap["walkable_width_m"], gap["least_height_m"]))
            room.append(f"  {state}: {' to '.join(worst['between'])}, the worst of {len(measured)}: "
                        f"{worst['least_height_m']:g} high at the lowest, "
                        f"{worst['walkable_width_m']:g} of {worst['width_m']:g} to walk upright")
        for gap in gaps:
            if "no_figures_because" in gap:
                where = " to ".join(gap["between"]) if gap["between"] else ", ".join(gap["braces"])
                room.append(f"  {state}: {', '.join(gap['no_figures_because'])} ({where})")
    part("Room under the braces, in metres, in the worst measured gap and why others have no figures:", room)
    part("Measure first: how much of itself a figure changes between the ends of one assumption, from 5% on.", [
        f"  {row['of']}: {', '.join(told)}" for row in a.get("measure_first", [])
        if (told := [*(f"{figure} is 0 at best and not at an end" for figure in row.get("appears", [])),
                     *(f"{names[figure]} {row[figure]:.0%}" for figure in names if row.get(figure, 0) >= 0.05)])])
    part("Not covered:", [f"  - {line}" for line in a["not_covered"]])
    part(f"The runs: {a['runs']['how']}.", [f"Solved with {a['checked_with']} too, to the same."] * bool(a["checked_with"]) + [MORE])
    return "\n".join(out) + "\n"


def render(house_dir, kinds, sealed, sid, members=False, verify=False, whole=False):
    """(What is printed, why that is no answer or None): the text, or with `whole` or `members` JSON. A state without figures is none."""
    made = studies.build(house_dir, kinds, sealed, sid, solve.opensees() if verify else None, members)
    none = [f"{s} has no figures: {'; '.join(state['no_figures_because'])}"
            for s, state in made["states"].items() if state["no_figures_because"]]
    if not (whole or members):
        return text(made), "\n".join(none) or None
    printed = json.dumps(made, indent=None if members else 2, sort_keys=False, ensure_ascii=True, allow_nan=False) + "\n"
    return re.sub(r"\[\s+([-\d.e]+),\s+([-\d.e]+),\s+([-\d.e]+)\s+\]", r"[\1, \2, \3]", printed), "\n".join(none) or None
