"""Moving water around the piles of a raised house, for a study of how to brace it (tools/house/studies.py): how fast it may be, how
high its waves reach, and what it does to each post and brace. Where each number comes from:
docs/study-methods.md "Water around the piles"."""

import math

from .frame import dot, less

RANGE = "water_speed"  # from the least to the most that goes with a depth, and with it what a breaking wave does to a post
G = 9.80665
SALT = 1025.0  # kg/m3
WAVES = "none", "breaking"
BREAKS, OVER = 0.78, 0.7  # the height of a breaking wave for each metre of depth, and how much of it is above the still water
DRAG = {"round": 1.2}, 2.0  # what is round, all else
BREAKING, CORNERWISE = ({"round": 1.75}, 2.25), 1.4  # of its width; what is square counts as up to so many times as wide


def speed(depth, share):
    """In m/s: the depth in a second at the least, and half as fast as a long wave runs over that depth at the most, if that is more."""
    return depth + max(math.sqrt(G * depth) / 2 - depth, 0.0) * share


def crest(depth, waves):
    """How high water so deep reaches above the ground."""
    return depth * (1 + BREAKS * OVER * (waves == "breaking"))


def forces(bars, at, grounds, surface, top, fast, way, most=1.0):
    """(bar, force in N along `way`, its place) of water up to `surface` on each bar of a post or a brace; `grounds` are beside the posts.
    Where breaking waves reach higher, up to `top`, one hits each post at the surface and the current pushes on the braces up to there; it
    does so on the middle of what is in it. `most` goes from 0, where the sources ask least of a post under such a wave, to 1: from a
    square one as wide as its side and no current to one as wide as its diagonal with the current too."""
    lowest = min(grounds.values(), default=-math.inf)  # for a brace; without a post beside it nobody knows, and it is above the ground
    above = {bar.of for bar in bars if at[bar.b][2] > surface}
    for bar in bars:
        if bar.kind == "beam":
            continue
        a, b, (shape, *size) = at[bar.a], at[bar.b], bar.section
        wide, ground, share = max(size), grounds.get(bar.of, lowest), 1.0
        if bar.kind != "brace" and top > surface:
            if max(a[2], ground) <= surface < b[2]:
                high, wider = BREAKS * (surface - ground), 1.0 if shape == "round" else 1 + (CORNERWISE - 1) * most
                yield bar, BREAKING[0].get(shape, BREAKING[1]) / 2 * SALT * G * wide * wider * high**2, (*a[:2], surface)
            if bar.of in above:  # a post that is under the water all over is hit by no wave, and gets all of the current
                share = most
        up = b[2] - a[2]
        reach = top if bar.kind == "brace" else surface
        if reach <= ground:  # water that does not reach the ground beside it is not on it
            continue
        ends = sorted(min(max((z - a[2]) / up, 0.0), 1.0) for z in (ground, reach)) if up else (0.0, float(ground < a[2] < reach))
        if share and ends[1] > ends[0]:
            run, mid = [(ends[1] - ends[0]) * v for v in less(b, a)], sum(ends) / 2
            seen = wide * math.hypot(*less(run, [dot(run, way) * v for v in way]))
            push = share * DRAG[0].get(shape, DRAG[1]) / 2 * SALT * fast**2 * seen
            yield bar, push, [p + (q - p) * mid for p, q in zip(a, b, strict=True)]
