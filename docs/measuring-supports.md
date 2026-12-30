# Measuring what holds the house up

What to read off under a house on posts or pilings, so that ways of bracing it can be compared. The fields are in
[spec-supports.md](spec-supports.md); a size nobody has read stays out, and `make show` lists it as not measured. Look and measure
only: take nothing apart and dig nothing out beside a piling.

Look from outside first. Stay out if the house leans, a support is broken, cracked across or rotted, or there is standing water or a
loose wire. Tell someone before you go under. Long cracks along the grain are common; photograph them.

## What matters most

On an invented house on 12 pilings, each unknown was moved between a low and a high guess, one at a time, and the
[frame](outputs.md#frame) of it solved again in OpenSees, with no braces and with three ways of bracing it. This is how far the sway in
the wind, and the bending of the pilings, moved:

| Unknown, and the guesses | Sway | Bending |
| --- | --- | --- |
| Thickness of the pilings, 10% less or more | 16 to 53% | 21 to 38% |
| How firmly the ground holds them (as if fixed 1 m or 2.2 m down, not 1.5) | 12 to 59% | 2 to 23% |
| How much the bolted joints give, half or double | up to 35% | up to 10% |
| Stiffness of the wood, 6 or 11 GPa, not 8 | 17 to 34% | up to 4% |
| Clear height, 2.45 m or 3 m, not 2.7 | 6 to 24% | 3 to 9% |
| Size of the brace boards, 20% less or more; depth of the beams, 10% | up to 2% | up to 1% |

So measure pilings to the nearest 3 mm (1/8 in), and brace boards only roughly. The best and the worst way to brace that house stayed
the same throughout. A real house may differ, so try the same on its own numbers. The table says nothing about whether a brace or a
bolt would break, or about waves or washed-out ground.

## With a tape

1. **Where they stand.** Make a sketch from above and number the pilings. Measure from the middle of one to the middle of the next, both
   ways, and both diagonals of the whole field: equal diagonals mean square corners. (`at`)
2. **How thick they are.** Two sides of each square one, or once round a round one and divide by 3.14, at the ground and at the top.
   Write down the smaller size and say so in `notes` where one is worn or tapers. (`width`, `depth`, `shape`)
3. **Heights.** Stretch one level line under the house, with a laser or a water level. From it measure to the house floor, at a
   door or a stair, since heights in the spec count from there; then to the top of every piling, the top and the underside of the
   beams, and the ground at every piling. (`top`, `ground`)
4. **Beams.** What lies on what, where each one ends, its thickness and its height, single or doubled, and where two pieces meet.
   (`beams`, `on`)
5. **Joists.** Their thickness and height, how far from the middle of one to the next, how many, which way they run. (`spacing`, `count`)
   Once written, `make show` says how many of the row rest on fewer than two places, and so do the `doubts` of the
   [frame](outputs.md#frame): there a wrong count or a beam that nobody wrote down shows.
6. **Braces.** For each, which pilings it joins, how far the middle of each end is from the piling beside it and how high, its
   thickness and width, and whether it is a board, a rod or a cable. (`path`, `heights`, `width`, `depth`, `ties`, `pulls_only`)
7. **Porch and deck posts.** The same as for pilings, and what they stand on: a footing, a slab or the ground.
8. **Lean and lost wood.** Hold a 1.2 m (4 ft) level against two sides of each piling and note how far it leans and which way. Measure
   every notch, every splice, and any old soil line above today's ground. Note the metal straps from piling to beam and from beam to
   joist: there, missing, or rusted through. (`notes`)

## With a camera

- Every joint, close, with a tape in the picture: how many bolts, how thick, washers, rust, wood split or worn round the hole. No field
  holds this yet, so put it in `notes` and add the photo as `media`.
- The foot of every piling at the ground, and any place that is soft, hollow, chewed or dark. An awl that sinks in easily means rot; one that
  does not is no proof of sound wood inside.
- Each side of the underside from the same spots, so that a later visit shows what moved.

Photos go under [the evidence rules](spec-format.md#evidence-and-measurements), and nothing that says where the house is goes into plain
files.

## From paper or a professional

- How deep the pilings go, and into what: the pile driver's log, or the permit drawings, which give only the planned depth. A tape
  cannot tell, and no figure may be guessed. (`base`)
- The kind and grade of the wood, from a stamp or a tag on it. (`material`)
- What the ground is and how far a storm can wash it away.
- Whether any of it is strong enough. That is for a structural engineer, who will want all of the above.
