"""Moving water around the piles of a raised house, for a study of how to brace it (tools/house/studies.py): how fast it may be, how
high its waves reach, and what it does to each post and brace. Where each number comes from:
docs/study-methods.md "Water around the piles"."""

import math

from .frame import dot, less

RANGE = "water_speed"  # from the least to the most that goes with a depth
G = 9.80665
SALT = 1025.0  # kg/m3
WAVES = "none", "breaking"
BREAKS, OVER = 0.78, 0.7  # the height of a breaking wave for each metre of depth, and how much of it is above the still water
DRAG = {"round": 1.2}, 2.0  # what is round, all else
BREAKING = {"round": 1.75}, 2.25 * 1.4  # of its width: what is square counts as 1.4 times as wide


def speed(depth, share):
    """In m/s: the depth in a second at the least, and half as fast as a long wave runs over that depth at the most, if that is more."""
    return depth + max(math.sqrt(G * depth) / 2 - depth, 0.0) * share


def crest(depth, waves):
    """How high water so deep reaches above the ground."""
    return depth * (1 + BREAKS * OVER * (waves == "breaking"))


def forces(bars, at, grounds, surface, top, fast, way):
    """(bar, force in N along `way`, its place) of water up to `surface` on each bar of a post or a brace; `grounds` are beside the posts.
    Where breaking waves reach higher, up to `top`, one hits each post at the surface in place of the current, and the current pushes on
    the braces up to there; it does so on the middle of what is in it."""
    for bar in bars:
        a, b, (shape, *size) = at[bar.a], at[bar.b], bar.section
        wide, ground = max(size), grounds.get(bar.of, min(grounds.values()))
        if bar.kind == "beam":
            continue
        if bar.kind != "brace" and top > surface:
            if max(a[2], ground) <= surface < b[2]:
                high = BREAKS * (surface - ground)
                yield bar, BREAKING[0].get(shape, BREAKING[1]) / 2 * SALT * G * wide * high**2, (*a[:2], surface)
            continue
        up = b[2] - a[2]
        ends = sorted(min(max((z - a[2]) / up, 0.0), 1.0) for z in (ground, top)) if up else (0.0, float(ground < a[2] < top))
        if ends[1] > ends[0]:
            run, mid = [(ends[1] - ends[0]) * v for v in less(b, a)], sum(ends) / 2
            seen = wide * math.hypot(*less(run, [dot(run, way) * v for v in way]))
            yield bar, DRAG[0].get(shape, DRAG[1]) / 2 * SALT * fast**2 * seen, [p + (q - p) * mid for p, q in zip(a, b, strict=True)]
