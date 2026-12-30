# Studies

A study asks how states of a house compare under the same loads when much is only guessed: does a third post help, and does it help
whatever the wood is like? The answer is an estimate to discuss with a structural engineer, never proof that a support is safe: it cannot
say whether anything is strong enough or what may be taken away, and its `not_covered` and `method` list what it leaves out and simplifies.
This is `fixtures/example/studies/deck-post.yml`. All its numbers are invented:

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

One file for each, `studies/<slug>.yml`, which `make check` reads. It is as public as the rest: it holds no address and no compass
direction.

- `states` are [future states](spec-states.md), or `as-built`.
- Every number is a range from `low` to `high` with a `source`: a stamp on the wood, a book, an engineer, or `guess`. `best` is
  optional. Write the same number twice for one that is known. Nothing has a default: a state that needs an assumption the file
  does not give gets no figures.
- Its units, beside those of the [spec](spec-format.md#units): `Pa`, `kPa`, `MPa`, `GPa`, `psi` and `psf`; `N`, `kN` and `lbf`; `kN/m`,
  `kN/mm` and `lbf/in`; `kg/m3` and `lb/ft3`; `m/s`, `km/h` and `mph`.
- `stiffness` and `bending_limit` are of the wood or the steel, for the `materials` listed, as `material` has them in the spec.
  `joint_stiffness` is the force that shifts the two parts of a bolted joint a certain way against each other. `fixed_depth` is how far
  below the ground a pile is held as if cast in, which stands for the soil. A pile known to end above that depth gets no figures; one
  whose `base` nobody gave is taken as reaching it, and `warnings` names it.
- A load `down` is so much on each square metre of a slab (`kPa`, `psf`), or a force in all (`kN`, `lbf`) on a slab, a wall or a roof. A
  load `up` is the same the other way: wind that sucks at a roof or gets under a floor. A `push` is a force in all, at half the height of
  what it is `on`, `toward` each direction in turn: 0 deg to the right on the plan, 90 deg down the page. What a load is `on` must rest, by
  way of its `on`, on posts and beams alone. How a push would tip a wall over goes into forces up and down where its beams rest and,
  under a floor in `stiff_floors`, where that floor's do: so a wall linked to the one beam under it counts like one linked to the floor.
- All loads act together, but for pushes toward different directions. Where some never do, as a storm and a party, give them a `case`: a
  name, or a list such as `[party, storm]`. Loads with a name in common act together. One without a `case` acts in every case, as what
  always lies there should, and those without are also solved by themselves, for a day with neither storm nor party. A name spelled in two
  ways makes two cases: look at `cases` in the answer. `warnings` names a case that lacks the weight of the house where something goes up
  or nothing goes down, for its pulls are too large. These cases are not the load combinations of a building code, which multiply each load
  by a factor of its own: that is for the engineer.
- `kind: weight` is the weight of the house's own parts: of the posts, beams and braces in the model along their length, and of the slabs,
  walls and roofs that come down on these, by their area less holes and openings, a roof's along its slope. It acts in every case and
  names nothing else, for its numbers are the assumptions `density`: one for each `material` of a part or of a layer, a layer of studs and
  air counted as one, or else `of` a slab, wall or roof for all of its `thickness`. That is how a roof counts, which has no layers in the
  spec, and a wall that nobody has looked into.
- A state in which such a part has no density or no known size, has layers that leave some of its thickness open, or also rests on
  something outside the model gets no figures, and says which part it is. Without that part the push on the posts would be too small and
  the pull too large, and the comparison with another state unfair. `warnings` names a slab, wall or roof that seems to lie on the model
  but has no `on`, and so is not counted.
- Windows, doors, stairs, ceilings, water in the wood, furniture, people and snow are loads `down` of their own. Count nothing twice: no
  load `down` for the boards as well, nor the joists in a layer of the floor when they are beams in the spec. `warnings` names a floor with
  a layer of the same material as a beam it is on: boards on joists of the same wood are fine.
- Two loads of a kind on the same element each need a `name`, such as `boards` and `people`, or a push from the left and a larger one from
  the right.
- `stiff_floors` keep the places where their beams rest together, as a sheet of plywood would. Without one, each beam gets its share of
  a push and hands on none, so that braces under one side of the house help the other side too little. Which braces look best may hang on
  this, so make a study with and one without: a load `down` of 0 kN on the floor keeps it in the second.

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

## Wind

One line is the wind on a house on posts or piles, for a study of how to brace it. It names no wall and no direction, and goes with
`kind: weight`, for without that the pulls are too large:

```yaml
loads:
  - {kind: weight}
  - {kind: wind, low: 45 m/s, high: 60 m/s, terrain: sea, source: "guess: a hurricane"}
```

- The speed is a 3 second gust 10 m above open flat ground; that of a forecast or a hurricane category is a mean of a minute, and lower.
  `terrain` is what the wind comes over: `sea`, `open` or `suburban`. A `case` goes with it as with any load.
- It blows toward eight ways, each solved by itself: the four that the house faces, `wind toward 0 deg` in `cases`, and its diagonals,
  `wind toward 45 deg`. A diagonal bends square piles both ways at once, which can change what bracing comes out best. `toward` names some
  of the eight instead, on the plan as for a push: the four square ones alone take less time. For each state the forces are worked out from
  the state's own outer walls, roofs, raised floors, posts and braces, so that a brace brings its own: `largest sum of the loads sideways`
  shows how much. A state that takes out an outer wall, or two that face each other, gets no figures, for what the wind does inside such a
  house is not counted.
- Like a weight it is that of the parts linked to what other loads or the `stiff_floors` are on, so name the raised floor there.
- Its coefficients are two more ranges, so that a study has nine others before it no longer tries all combinations. `wind_sideways` goes
  from the least to the most push for all walls, posts, braces and the slopes that the wind blows up, and `wind_lift` from the least to
  the most lift for all other roofs and the undersides of all floors: less lift with more push is tried, and the reverse, but not a roof
  that is sucked up over a floor that is sucked down.
- Of an outside surface that has no figures, such as a porch roof, the wind is not counted. Where all states lack the same, `warnings`
  names it. A state that lacks what another does not gets no figures, for it would seem better than it is: `no_figures_because` says
  what to measure or to link.

A storm that goes by turns the wind: one line for each step says how fast it blows then and which way. Every step is a `case` of its own:
two winds that go the same way in one case would add up, and are refused, as are two waters.
When the eye itself passes over, the wind comes back from the other side: `45 deg`, then `225 deg`. One speed for each step will do, for
with more than twelve ranges a study no longer tries all combinations. The ways are those of the plan: say nowhere in the file which one is
north, and name no real storm, for its path would tell.

```yaml
loads:
  - {kind: weight}
  - {kind: wind, name: first, case: first, toward: [45 deg], low: 40 m/s, high: 40 m/s, terrain: sea, source: "guess: before it"}
  - {kind: wind, name: worst, case: worst, toward: [90 deg], low: 55 m/s, high: 55 m/s, terrain: sea, source: "guess: beside the eye"}
  - {kind: wind, name: last, case: last, toward: [135 deg], low: 45 m/s, high: 45 m/s, terrain: sea, source: "guess: behind it"}
```

It leaves out much that an engineer has to add, such as what tears off at the edges: see where its numbers come from and what they do not
cover in [study-methods.md](study-methods.md#wind), and check them with `.venv/bin/python -m tools.house wind`, which prints the force on
each part.

## Water around the piles

One more line is a flood that runs under a house on open piles or posts. Braces low between the piles stand in it, and catch it:

```yaml
loads:
  - {kind: weight}
  - {kind: wind, case: storm, low: 45 m/s, high: 60 m/s, terrain: sea, source: "guess: a hurricane"}
  - {kind: water, case: storm, low: 0.5 m, high: 1.5 m, waves: breaking, toward: [0 deg, 90 deg, 180 deg, 270 deg], source: "guess: a surge"}
```

- The numbers are how deep the still water is above the ground, not a height above the sea, which would say where the house is: keep
  that, and any flood level of the place, out of the file. It counts from the lowest `ground` beside a post of the house in the first
  state, and is level. `waves` are `breaking` or `none`.
- Look at `above_the_water` first. It gives the lowest beam or floor of each state (a beam in the ground is left out), how high it is
  above that ground, and how high above the deepest water, with its waves if they break; `warnings` says when that is less than 0.3 m. A
  state in which water gets there has no figures, and `no_figures_because` says from which depth on: water that hits the house itself is
  far worse than anything counted here.
- It goes `toward` the ways that you list, and acts together with a wind or a push that goes the same way: `cases` names them. List the
  diagonals too, or the wind along these comes without water. For a house askew on the plan these are not 0 and 90 deg; `warnings` tells
  which ways of the wind have no water.
- A study with water needs one more assumption where there are piles, `scour`: how far the water washes out the ground around them, from
  0 m if you like. The piles are then held at `fixed_depth` below that, in every case, and one known to end above it gets no figures.
  FEMA's rule of thumb is twice as deep as a pile is wide (corner to corner), but some of its authors advise three to four times,
  and more where the whole beach goes.
- Its speed is one more range, `water_speed`, from the least to the most that goes with the depth; what a breaking wave does to a post
  goes with it from the least to the most that the sources ask. Older guides ask for twice the most speed near the shore: see [study-methods.md](study-methods.md#water-around-the-piles) before you trust braces that stand low in the water.
- `largest push of the water on all braces` shows what the braces catch, beside that `on all posts`: with breaking waves up to the crests.
- Below the still water there is no wind, to the nearest piece of up to half a metre. Between that and the crests a brace gets both, which
  reads high.

It leaves out more than it counts, such as a log that hits a pile: see [study-methods.md](study-methods.md#water-around-the-piles).

## The answer

```text
.venv/bin/python -m tools.house study --house example --study deck-post
```

It prints a short text for whoever reads it first, and `--json` the whole answer, whose keys are named here. Neither holds what says
nothing: a figure that is 0 in every state, the figure of a part that repeats that of its kind, the ranking of a figure in which the
states are alike. No line of it says that anything holds. In this order:

- `NO FIGURES` (`no_figures_because` of each state): a state that could not be worked out, and why. The exit status is then 1 and stderr
  says it too, with or without `--json`, so that half an answer is not taken for a whole one.
- What may carry a part though no link says so (`touches_without_a_link`).
- The figures of all states side by side (`figures` of each state): at `best`, or the middle where none is given, then the least and the
  most of all runs. A share with `!` is past its limit at `best` already, not only where all goes badly.
- Where the states differ (`ranking`, by its `order`): the smallest at `best` first. No run has a `<` the other way round; a comma
  stands where the assumptions decide, or nothing does.
- `past_a_limit`: the part that bends the most past its `bending_limit`, at `best` and in any run, how many more do, and the worst post
  and brace that are pushed past what buckles them. The model lets them carry on, so the other figures of that state count on them. Where
  there is none the text says so, and that this is bending and buckling alone, under assumed loads and limits.
- The bending of the piles and posts and the sway case by case, at `best`, the worst case first, those that are alike in one line and none
  of less than half the worst (`by_case` has all).
- `warnings`, what you may not have meant; in a study with water the lowest beam or floor (`above_the_water`); the worst gap under the
  braces (`gaps_with_braces`); what to measure first (`measure_first`), from 5% on; and what is not covered (`not_covered`).

In `--json` alone are how it is worked out (`method`), the numbers as they were used (`assumptions`, `loads`), the figures of every part,
where each is largest, and those that say why a figure is what it is: the weight of all parts, the sum of the loads sideways, the push of
the water and the push along a post. There `orders` of the `ranking` gives each order that the states have in some run, `=` for less than
1% apart, and in how many: `when`, where all combinations were solved, names the ends that go with each, and that is what to measure first.
In how many runs an order holds is no probability: a run is a corner of the ranges, not something that is likely.

In the figures and the ranking each state is in its own worst case, and that may be one in which the states are alike: braces along the
house do nothing for a wind across it, which may sway it most. So look at the cases too. `by_case` has the low, best and high number of
every state in every case, for each figure but those of single parts: `{"largest bending stress in a pile": {"wind toward 45 deg":
{"as-built": [0.42, 0.98, 2.24], "knees": [0.3, 0.73, 1.92]}, ...`.

A post or a girder put right under a beam whose `on` does not name it carries nothing of that beam, so that it seems to be of no use.
For each state `touches_without_a_link` lists all parts that no link brings into the model with what
in it they touch, within the distances that a [link](spec-supports.md) allows, and every post or beam right under a beam without such a
link, even where a brace ties it into the model:

```text
"touches_without_a_link": {"as-built": {}, "deck-post": {"post-deck-3": ["beam-deck"]}}
```

If the first does carry the second, add it to the `on` of the second; a brace names what it is fastened to in its own `ties`. If it only
passes by, leave it. What just lies on a part is not listed, nor what only stands beside a wall, the ground beside a post or a wall
without a `thickness`.

The room under the braces is what each state leaves: every gap between two neighbouring posts with a brace in it, how wide it is, the
`least_height_m` anywhere on the way (near 0 where a brace starts at the ground, whatever the room under its middle), and the
`walkable_width_m`, the widest stretch with 2 m to walk upright under braces and beams. A gap that a state does not list has no brace in
it. It counts posts, beams, braces and the ground; walls, stairs and what is stored there are not looked at. A brace up to 0.3 m beside
the posts is in their gap.

A figure of a state in `--json`:

```text
{"figure": "largest bending stress in beam-deck", "unit": "share of the assumed limit",
 "low": 0.0153, "best": 0.0829, "high": 0.255, "element": "beam-deck", "case": "down and push toward 0 deg"}
```

- With up to twelve ranges all combinations of their ends are solved, unless that takes too long. Otherwise it is one range at a time,
  all low, all high, and the two that are likely the worst and the mildest: high loads with low assumptions, but a high `fixed_depth`, for a
  pile held deeper bends more, and the reverse. With a load up or a weight, high loads are also tried with all that goes
  down low, at both ends of `fixed_depth`, and with all that goes up low. The ends of a figure may then lie further out than it says,
  and the states may come in another order in a combination that was not tried. `runs` tells which it was. In rare cases a figure goes below its `low` between the ends of the ranges: a load on an overhang lifts the
  span behind it, which bends least under one of middling size.
- The figures are the largest movement sideways and down of the posts and beams, not of the braces, which sag and slip in their bolts where
  the house does not move; the largest sideways of each stiff floor, for the most may be that of a porch beam; the largest bending stress
  for each kind of part, braces too, and each element as a share of `bending_limit` (above 1 the assumed load goes past the assumed limit,
  and `past_a_limit` names the worst of these, for it may break while the figures count on it),
  the largest force along a brace, the largest push along a post, the same along a post and a brace as a share of what buckles it, the
  largest pull on a support and, where the study has a weight, that of all parts. The largest pull and the largest sideways force where a
  part only rests say how hard something must be held down or kept from sliding there: the model holds it, and the house may not. The
  largest sideways force where a part is fastened `beside` its support, such as a ledger on a wall, is what its bolts must take beside the
  weight that hangs on them, which no figure gives. Each is for one place, the worst, and not the sum: a beam rests on each of its posts,
  and along a wall about every half metre.
- What buckles a brace is Euler's load, pi^2 E I / L^2, about its weaker axis, with the `stiffness` of the run as E and, as L, what is
  free between two places where it meets other parts, with its ends taken as pinned. That is an upper bound: a bowed board that is bolted
  off its axis gives way sooner. Two diagonals that are bolted where they cross hold up to four times as much while the other one pulls,
  as in a wind, so let one tie the other, or a short brace, the block between them, tie both. Where both are pushed, as under a weight
  alone, the bolt holds neither, and the figure then reads up to four times too low. Try any other slender diagonal as `pulls_only`,
  which counts for nothing when pushed.
- What buckles a post is the same load with twice its whole length as L, from where it is held (a pile at `fixed_depth`) to its top, as
  if it were cast in there and its top free to sway. A brace on one side does not keep it from buckling the other way, so no brace
  shortens L. Where braces hold the top both ways the post carries four to eight times as much; a stiff floor alone does not hold it, for
  all its posts sway together. Braces push harder on a post and hold its top, and only the first is counted, so `ranking` leaves this
  figure out: by it a house without braces would look best. A post that stands loose on a footing has braces alone to keep it upright.
  Past 1 `past_a_limit` names the worst post or brace, for the model lets it carry on.
- `measure_first`, in a study with too many ranges for that, lists the assumptions by how much each alone changes the sway, the bending of
  the piles and posts and the pull where a part only rests: 0.7 means that between its `low` and its `high` the figure changes by 70% of
  what it is at `best`, in the state where that is most. What changes none of them by 1% is left out. The loads, the wind and the water
  are not in it, nor what two ranges do only together. A figure that is 0 at `best` in one of the states has no share: `appears` names it
  where it is not 0 at an end of the range, and such an assumption comes first. It knows the ranges of the
  study only: how thick the piles are and where the braces go counts as exact, for a study does not read the `tol` of
  a [measurement](spec-format.md#evidence-and-measurements) yet, and [this table](measuring-supports.md#what-matters-most) says how much
  that matters.
- A state has no figures for all that is `missing` or in `doubts` in its [frame](study-methods.md#frame), but for the `base` of a pile. A state that a small push, a twist or a load down would move far at the `best` numbers has none either, whatever its
  loads: nothing holds it. It names the part that goes farthest, and a floor that would hold it if it were in `stiff_floors`. One that
  the loads move more than half a metre keeps its figures, and `warnings` says in how many runs: it moves far too much there, and by how
  much these sums cannot say.
- `not_connected` lists the posts, beams and braces that are not in the model, because no `on` or `ties` leads to them from what the loads
  and the stiff floors are on; the ground and the footings link nothing. One that is not finished, such as a lamp post of an unknown
  material, is no reason to refuse then, unless it is within 30 cm of what is linked, on the plan, or nobody knows where it is: somebody may
  have forgotten a link.
- `--verify` solves the first run and the two at the ends with OpenSees too, and refuses if the two differ by more than 0.1%. It needs
  `.venv/bin/pip install openseespy==3.8.0.0`, once. `solved_with` and `checked_with` name the programs and their versions.
- `--members` gives each part at the `best` numbers instead, for a 3D viewer: `parts` with their two ends in metres (z up, as in the
  frame), and for each of `cases` how far each end `moved`, to a ten-thousandth of a millimetre, its stress from `bending` and `along` the
  part in Pa, and which rods are `slack`.
