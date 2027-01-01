# Studies

A study asks how states of a house compare under the same loads when much is only guessed: does a third post help, and does it help
whatever the wood is like? The answer is an estimate to discuss with a structural engineer, never proof that a support is safe, strong
enough or may be taken away. This is `fixtures/example/studies/deck-post.yml`, with invented numbers:

```yaml
schema_version: 1
name: Third deck post
states: [as-built, deck-post]
assumptions:
  - {name: stiffness, materials: [treated pine], low: 6 GPa, best: 8 GPa, high: 11 GPa, source: guess}
  - {name: bending_limit, materials: [treated pine], low: 8 MPa, best: 12 MPa, high: 16 MPa, source: guess}
  - {name: joint_stiffness, low: 1 kN/mm, best: 5 kN/mm, high: 10 kN/mm, source: guess}
  - {name: fixed_depth, low: 1 m, high: 2 m, source: guess}   # the deck stands on footings, so nothing uses it yet
loads:
  - {kind: down, on: slab-deck, low: 0.5 kPa, best: 2 kPa, high: 4 kPa, source: "guess: the boards alone, up to a deck full of people"}
  - {kind: push, on: slab-deck, toward: [0 deg, 90 deg, 180 deg, 270 deg], low: 1 kN, high: 3 kN, source: "guess: people who lean and sway"}
stiff_floors:
  - {on: slab-deck, source: "guess: boards screwed to every joist"}
```

One file for each, `studies/<slug>.yml`, which `make check` reads. It is as public as the rest: write no address, no flood level or height
above the sea, not which way is north, and no name of a real storm, whose path would tell.

- `states` are [future states](spec-states.md), or `as-built`.
- Every number is a range from `low` to `high` with a `source`: a stamp on the wood, a book, an engineer, or `guess`. `best` is
  optional. Write the same number twice for one that is known. Nothing has a default: a state that needs an assumption the file
  does not give gets no figures.
- Its units, beside those of the [spec](spec-format.md#units): `Pa`, `kPa`, `MPa`, `GPa`, `psi` and `psf`; `N`, `kN` and `lbf`; `kN/m`,
  `kN/mm` and `lbf/in`; `kg/m3` and `lb/ft3`; `m/s`, `km/h` and `mph`.

The assumptions:

- `stiffness` and `bending_limit` are of the wood or the steel, for the `materials` listed, as `material` has them in the spec.
- `joint_stiffness` is the force that shifts the two parts of a bolted joint a certain way against each other: of a brace at its
  `ties`, and of a part fastened `beside` its support. A part that rests on another does not slide on it in the model.
- `fixed_depth` is how far below the ground a pile is held as if cast in, which stands for the soil. A pile known to end above that depth
  gets no figures; one whose `base` nobody gave is taken as reaching it, and `warnings` names it.
- `density` goes with a [weight](#weight), `scour` with [water](#water-around-the-piles).

The loads:

- `down` is so much on each square metre of a slab (`kPa`, `psf`), or a force in all (`kN`, `lbf`) on a slab, a wall or a roof. `up` is
  the same the other way. A `push` is a force in all, at half the height of what it is `on`, `toward` each direction in turn: 0 deg to
  the right on the plan, 90 deg down the page.
- What a load is `on` must rest, by way of its `on`, on posts and beams alone.
- Two loads of a kind on the same element each need a `name`, such as `boards` and `people`, or a push from the left and a larger one from
  the right.
- All loads act together, but for pushes toward different directions. Where some never do, as a storm and a party, give them a `case`: a
  name, or a list such as `[party, storm]`. Loads with a name in common act together. One without a `case` acts in every case, as what
  always lies there should, and those without are also solved by themselves. A name spelled in two ways makes two cases: look at `cases`
  in the answer. They are not the load combinations of a building code, which multiply each load by a factor of its own: that is for the
  engineer.
- `stiff_floors` keep the places where their beams rest together, as a sheet of plywood would. Without one, each beam gets its share of
  a push and hands on none, so that braces under one side of the house help the other side too little. Which braces look best may hang on
  this, so make a study with and one without: a load `down` of 0 kN on the floor keeps it in the second.

## Weight

The same deck by its own weight, with people on it or with a storm under it:

```yaml
assumptions:
  - {name: density, materials: [treated pine], low: 450 kg/m3, high: 700 kg/m3, source: "guess: dry wood"}
  - {name: density, of: [slab-deck], low: 450 kg/m3, high: 700 kg/m3, source: "guess: boards of the same wood"}
loads:
  - {kind: weight}
  - {kind: down, on: slab-deck, case: party, low: 0 kPa, high: 4 kPa, source: "guess: people"}
  - {kind: up, on: slab-deck, case: storm, low: 0.5 kPa, high: 1.5 kPa, source: "guess: wind under the boards"}
```

- `kind: weight` is that of the posts, beams and braces in the model, and of the slabs, walls and roofs that come down on them, by their
  area less holes and openings, a roof's along its slope. It acts in every case and has no other field. Without it the pulls on the
  supports come out too large, and `warnings` says so.
- Give one `density` for each `material` of a part or of a layer, a layer of studs and air counted as one, or else `of` a slab, wall or
  roof for all of its `thickness`: so for a roof, which has no layers in the spec, and a wall that nobody has looked into.
- A state in which such a part has no density or no known size, has layers that leave some of its thickness open, or also rests on
  something outside the model gets no figures, since the comparison would be unfair. `warnings` names a slab, wall or roof that seems to
  lie on the model but has no `on`, and so is not counted.
- Windows, doors, stairs, ceilings, water in the wood, furniture, people and snow are loads `down` of their own. Count nothing twice: no
  load `down` for the boards as well, nor the joists in a layer of the floor when they are beams in the spec.

## Wind

One line is the wind on a house on posts or piles, for a study of how to brace it:

```yaml
loads:
  - {kind: weight}
  - {kind: wind, low: 45 m/s, high: 60 m/s, terrain: sea, source: "guess: a hurricane"}
```

- The speed is a 3 second gust 10 m above open flat ground; that of a forecast or a hurricane category is a mean of a minute, and lower.
  `terrain` is what the wind comes over: `sea`, `open` or `suburban`.
- It blows toward eight ways, each solved by itself: the four that the house faces, `wind toward 0 deg` in `cases`, and its diagonals,
  `wind toward 45 deg`, which bend square piles both ways at once and can change what bracing comes out best. `toward` names some of the
  eight instead; the four square ones alone take less time.
- The forces are worked out from each state's own outer walls, roofs, raised floors, posts and braces, so that a brace brings its own. As
  with a weight, only what is linked to what other loads or the `stiff_floors` are on counts, so name the raised floor there.
- Its coefficients are two ranges of their own: `wind_sideways`, from the least to the most push for all walls, posts, braces and the
  slopes that the wind blows up, and `wind_lift`, from the least to the most lift for all other roofs and the undersides of all floors.
- Of an outside surface that has no figures, the wind is not counted. A porch roof or a wall that stops below its roof keeps the
  pressures outside it, and what is left out (the wind under the roof, above the wall) only adds to them: its figures are a lower bound.
  Where all states lack the same, `warnings` names it. A state that lacks what another does not gets no figures, for it would
  seem better than it is: `no_figures_because` says what to measure or to link. So it is with one that takes out an outer wall,
  or two that face each other.

A storm that goes by turns the wind: one line for each step says how fast it blows then and which way. Every step is a `case` of its own,
since two winds, or two waters, that go the same way in one case would add up and are refused. When the eye itself passes over, the wind
comes back from the other side: `45 deg`, then `225 deg`. One speed for each step will do, which keeps the
[number of ranges](#how-it-is-worked-out) low.

```yaml
loads:
  - {kind: weight}
  - {kind: wind, name: first, case: first, toward: [45 deg], low: 40 m/s, high: 40 m/s, terrain: sea, source: "guess: before it"}
  - {kind: wind, name: worst, case: worst, toward: [90 deg], low: 55 m/s, high: 55 m/s, terrain: sea, source: "guess: beside the eye"}
  - {kind: wind, name: last, case: last, toward: [135 deg], low: 45 m/s, high: 45 m/s, terrain: sea, source: "guess: behind it"}
```

What it leaves out, such as what tears off at the edges, and where its numbers come from is in [study-methods.md](study-methods.md#wind),
with a command that prints the force on each part; [Storms](study-methods.md#storms) estimates wind directions and turning from historical
storm tracks at any given coordinates.

## Water around the piles

One more line is a flood that runs under a house on open piles or posts. Braces low between the piles stand in it, and catch it:

```yaml
loads:
  - {kind: weight}
  - {kind: wind, case: storm, low: 45 m/s, high: 60 m/s, terrain: sea, source: "guess: a hurricane"}
  - {kind: water, case: storm, low: 0.5 m, high: 1.5 m, waves: breaking, toward: [0 deg, 90 deg, 180 deg, 270 deg], source: "guess: a surge"}
```

- The numbers are how deep the still water is above the lowest `ground` beside a post of the house in the first state; its surface is
  level. `waves` are `breaking` or `none`.
- It goes `toward` the ways that you list, and acts together with a wind or a push that goes the same way: `cases` names them. List the
  diagonals too, or the wind along these comes without water. For a house askew on the plan these are not 0 and 90 deg; `warnings` tells
  which ways of the wind have no water.
- Where there are piles it needs one more assumption, `scour`: how far the water washes out the ground around them, from 0 m if you like.
  The piles are then held at `fixed_depth` below that, in every case. FEMA's rule of thumb is twice as deep as a pile is wide (corner to
  corner), but some of its authors advise three to four times, and more where the whole beach goes.
- Its speed is a range of its own, `water_speed`, from the least to the most that goes with the depth; what a breaking wave does to a post
  goes with it from the least to the most that the sources ask. Older guides ask for twice the most speed near the shore, and what floats
  is left out, such as a log that hits a pile: read [study-methods.md](study-methods.md#water-around-the-piles) before you trust braces
  that stand low in the water.
- Look at `above_the_water` in the answer first: the lowest beam or floor of each state (a beam in the ground is left out), how high it is
  above that ground, and how high above the deepest water, with its waves if they break. `warnings` says when that is less than 0.3 m. A
  state in which water gets there has no figures: water that hits the house itself is far worse than anything counted here.

## The answer

```text
.venv/bin/python -m tools.house study --house example --study deck-post
```

It prints a short text, and with `--json` the whole answer, whose keys are named here. A figure that is 0 in every state is left out, and
that of a part when it repeats that of its kind. In this order:

- `NO FIGURES` (`no_figures_because`): a state that could not be worked out, and why. Something is `missing` or in `doubts` in its
  [frame](study-methods.md#frame), other than the `base` of a pile; or a small push, a twist or a load down would move it far: then nothing
  holds it, and the part that goes farthest is named, with a floor that would hold it if it were in `stiff_floors`. The exit status is 1 and
  stderr says it too, so that half an answer is not taken for a whole one.
- What may carry a part though no link says so (`touches_without_a_link`): a post or a girder put right under a beam whose `on` does not
  name it carries nothing of that beam, and seems to be of no use. If it does carry it, add it to that `on`; a brace names what it is
  fastened to in its own `ties`. If it only passes by, leave it. In `--json`, for each state, by part:

```text
"touches_without_a_link": {"as-built": {}, "deck-post": {"post-deck-3": ["beam-deck"]}}
```

- The figures of all states side by side (`figures`): at `best`, or the middle where none is given, then the least and the most of all
  runs. A share with `!` is past its limit at `best` already. [What each means](#the-figures) is below.
- Where the states differ (`ranking`): the smallest at `best` first. No run has a `<` the other way round; a comma stands where the
  assumptions decide, or nothing does.
- What goes past an assumed limit (`past_a_limit`), in bending or in buckling, at `best` and in any run. The model lets such a part carry
  on, so the other figures of that state count on it.
- The bending of the piles and posts and the sway case by case, at `best`, the worst case first and none of less than half the worst.
  Look at these too: in the figures and the ranking each state is in its own worst case, and braces along the house do nothing for a wind
  across it, which may sway it most. In `--json`, `by_case` has the low, best and high number of every state in every case, but for the
  figures of single parts.
- `warnings`, what you may not have meant.
- In a study with water, the lowest beam or floor (`above_the_water`).
- The room under the braces (`gaps_with_braces`): every gap between two neighbouring posts with a brace in it, how wide it is, the
  `least_height_m` anywhere on the way (near 0 where a brace starts at the ground), and the `walkable_width_m`, the widest stretch with
  2 m to walk upright under braces and beams. Adjoining slabs of the same form, top elevation and thickness count as one deck.
  Measure from the top of a continuous deck when there is less than 2 m beneath it. A floor that clears the walker’s head stays
  overhead where a local step reduces the clearance. If a suspended slab starts or ends in the gap and could be either a step or an
  overhead floor, `no_figures_because` names the slab and says the way onto it is not known. Walls, stairs and what is stored there
  are not looked at. A brace up to 0.3 m beside the posts is in their gap. The text gives the worst measured gap in each state and
  names each gap or brace without figures and why.
- What to measure first (`measure_first`): how much each assumption alone changes the sway, the bending of the piles and posts and the pull
  where a part only rests, in the state where that is most. 0.7 means 70% of what the figure is at `best`. One that brings up a figure
  that is 0 at `best` comes first (`appears`). The loads are not in it, nor any size: how thick the piles are and where the braces go count
  as exact, and [this table](measuring-supports.md#what-matters-most) says how much that matters.
- What is not covered (`not_covered`).

In `--json` alone are how it is worked out (`method`), the numbers as they were used (`assumptions`, `loads`), the figures of every part,
where each is largest, and those that say why a figure is what it is: the weight of all parts, the sum of the loads sideways, the push of
the water on all posts and on all braces, and the push along a post. `not_connected` lists the posts, beams and braces that no `on` or
`ties` leads to from what the loads and the stiff floors are on; the ground and the footings link nothing. Such a part may be unfinished,
as a lamp post of an unknown material, unless it is within 30 cm of what is linked, on the plan, or nobody knows where it is: somebody may
have forgotten a link.

### The figures

```text
{"figure": "largest bending stress in beam-deck", "unit": "share of the assumed limit",
 "low": 0.0153, "best": 0.0829, "high": 0.255, "element": "beam-deck", "case": "down and push toward 0 deg"}
```

Each is for one place, the worst, and not the sum: a beam rests on each of its posts, and along a wall about every half metre.

- The largest movement sideways and down is that of the posts and beams, not of the braces, which sag and slip in their bolts where the
  house does not move. Each stiff floor has its own, for the most may be that of a porch beam. Past half a metre the sums hold no longer,
  and `warnings` says in how many runs: take it as far too much, not as a number.
- The largest bending stress, for each kind of part and each element, is a share of `bending_limit`: above 1 the assumed load goes past the
  assumed limit.
- The largest pull and the largest sideways force where a part only rests say how hard something must be held down or kept from sliding
  there: the model holds it, and the house may not. Where a part is fastened `beside` its support, such as a ledger on a wall, the sideways
  force is what its bolts must take beside the weight that hangs on them, which no figure gives.
- The largest push along a brace is also a share of what buckles it between two places where it meets other parts, which is an upper bound:
  a bowed board gives way sooner. Two diagonals that are bolted where they cross hold up to four times as much while the other one pulls,
  as in a wind, so let one tie the other, or a short brace, the block between them, tie both. Where both are pushed, as under a weight
  alone, the bolt holds neither, and the figure then reads up to four times too low. Try any other slender diagonal as `pulls_only`,
  which counts for nothing when pushed.
- The largest push along a post is a share of what buckles it with its top free to sway. Where braces hold the top both ways it carries
  four to eight times as much; a stiff floor alone does not hold it, for all its posts sway together. `ranking` leaves this figure out,
  since by it a house without braces would look best. A post that stands loose on a footing has braces alone to keep it upright.

### How it is worked out

- One range at a time is taken to its ends, then all low and all high. With up to twelve ranges, those of a wind and of water counted, it
  is also every combination of their ends, unless that takes too long; otherwise only those that are likely the worst and the mildest.
  Then the ends of a figure may lie further out than it says, and the states may come in another order in a combination that was not tried.
  `runs` tells which it was.
- `--verify` solves the first run and the two at the ends with OpenSees too, and refuses if the two differ by more than 0.1%. It needs
  `.venv/bin/pip install openseespy==3.8.0.0`, once.
- `--members` gives each part at the `best` numbers instead, for a 3D viewer: `parts` with their two ends in metres (z up, as in the
  frame), and for each of `cases` how far each end `moved`, its stress from `bending` and `along` the part in Pa, and which rods are
  `slack`.
