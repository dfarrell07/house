# Measuring what holds the house up

What to read off under a house on posts or pilings, so that ways of bracing it can be compared. The fields are in
[spec-supports.md](spec-supports.md); a size nobody has read stays out, and `make show` lists it as not measured. Look and measure
only: take nothing apart and dig nothing out beside a piling.

Look from outside first. Stay out if the house leans, a support is broken, cracked across or rotted, or there is standing water or a
loose wire. Tell someone before you go under. Long cracks along the grain are common; photograph them.

## What matters most

On an invented house on 12 pilings, each unknown was moved between a low and a high guess, one at a time, and the
[frame](study-methods.md#frame) of it solved again in OpenSees, with no braces and with three ways of bracing it. This is how far the sway in
the wind, and the bending of the pilings, moved:

| Unknown, and the guesses | Sway | Bending |
| --- | --- | --- |
| Thickness of the pilings, 10% less or more | 16 to 53% | 21 to 38% |
| How firmly the ground holds them (as if fixed 1 m or 2.2 m down, not 1.5) | 12 to 59% | 2 to 23% |
| How much the bolted joints give, half or double | up to 35% | up to 10% |
| Stiffness of the wood, 6 or 11 GPa, not 8 | 17 to 34% | up to 4% |
| Clear height, 2.45 m or 3 m, not 2.7 | 6 to 24% | 3 to 9% |
| Size of the brace boards, 20% less or more; depth of the beams, 10% | up to 2% | up to 1% |

So measure pilings to the nearest 3 mm (1/8 in). A brace board matters little for the sway, but its thin side decides when it buckles:
3 mm there change that by a fifth, so write down its standard size once you have checked it. Positions, heights and brace ends need 25 mm
(1 in). A part that nobody counted does more harm than any of this: one rod too few moved the sway of that house by a third or more. And
with joints that give a lot, three times as much as assumed or more, knee braces no longer swayed least, so look at every joint. A real
house may differ: try the same on its own numbers. The table says nothing about whether a brace or a bolt would break, or about waves or
washed-out ground.

## With a tape

1. **Where they stand.** Make a sketch from above and number the pilings. Measure from the middle of one to the middle of the next, both
   ways, and both diagonals of the whole field: equal diagonals mean square corners. (`at`)
2. **How thick they are.** Two sides of each square one, with a long caliper, or once round a round one and divide by 3.14: just above
   the ground, where a brace meets it, and at the worst place. Rock the caliper to its smallest reading, measure twice, and let the second
   person not see the first numbers. Write down the smaller size and say so in `notes` where one is worn or tapers. (`width`, `depth`,
   `shape`)
3. **Heights.** Stretch one level line under the house, with a laser or a water level. From it measure to the house floor, at a
   door or a stair, since heights in the spec count from there; then to the top of every piling, the top and the underside of the
   beams, and the ground at every piling. (`top`, `ground`)
4. **Beams.** What lies on what, where each one ends, its thickness and its height, single or doubled, and where two pieces meet.
   (`beams`, `on`)
5. **Joists.** Their thickness and height, how far from the middle of one to the next, how many, which way they run. (`spacing`, `count`)
   Once written, `make show` says how many of the row rest on fewer than two places, and so do the `doubts` of the
   [frame](study-methods.md#frame): there a wrong count or a beam that nobody wrote down shows.
6. **Braces.** For each, which pilings it joins, how far the middle of each end is from the piling beside it and how high, its
   thickness and width, and whether it is a board, a rod or a cable. (`path`, `heights`, `width`, `depth`, `ties`, `pulls_only`)
7. **Porch and deck posts.** The same as for pilings, and what they stand on: a footing, a slab or the ground.
8. **Lean and lost wood.** Hold a 1.2 m (4 ft) level against two sides of each piling and note how far it leans and which way. Measure
   every notch, every splice, and any old soil line above today's ground. Note the metal straps from piling to beam and from beam to
   joist: there, missing, or rusted through. (`notes`)

## With a camera

- Every joint, close, with a tape in the picture: how many bolts, how thick, washers, rust, wood split or worn round the hole, a gap
  between the two parts. No field holds this yet, so put it in `notes` and add the photo as `media`. A pencil line drawn across brace and
  piling shows after a storm whether the joint slipped. Take no bolt out.
- The foot of every piling at the ground, and any place that is soft, hollow, chewed or dark. An awl that sinks in easily means rot; one that
  does not is no proof of sound wood inside.
- Each side of the underside from the same spots, so that a later visit shows what moved.

Photos go under [the evidence rules](spec-format.md#evidence-and-measurements), and nothing that says where the house is goes into plain
files.

## With a scanner or a drone

A phone, a tablet or a rented laser scanner shows what stands where, what leans and what the tape forgot. It gives no thickness: phones
with a laser read posts and pipes 6 to 60 mm wrong in tests, and lose what is thinner than 5 cm, such as a rod. A drone sees the roof,
walls and neighbours, nothing under the floor.

- Tape 18 distances between marks, in every direction and up to the longest. Use 6 to set the scale and keep 12 back. Take positions from
  the scan only if it meets those 12 within 8 mm (root mean square) and none is off by more than 25 mm.
- Work where the pictures stay on your own computer, and take the place out of the files: photos and scans carry it.

## From paper or a professional

- How deep the pilings go, and into what: the pile driver's log, or the permit drawings, which give only the planned depth. A tape
  cannot tell, and no figure may be guessed. (`base`)
- The kind and grade of the wood, from a stamp or a tag on it. (`material`)
- What the ground is and how far a storm can wash it away.
- Whether any of it is strong enough. That is for a structural engineer, who will want all of the above.
