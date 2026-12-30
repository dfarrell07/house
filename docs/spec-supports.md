# Supports

What every kind shares, such as ids, units and `status`, is in [spec-format.md](spec-format.md).

What holds the house up: `posts`, `beams`, with `on` what each part of the structure rests on, and `braces`. This is a deck beside a
house:

```yaml
slabs:
  - {id: slab-deck, level: lv-1, form: floor, top: -20 mm, thickness: 28 mm, on: [beam-joists],
     outline: [[0 m, 5 m], [2.8 m, 5 m], [2.8 m, 8 m], [0 m, 8 m]]}
  - {id: slab-pad, level: lv-1, form: footing, top: -0.9 m, thickness: 0.3 m,
     outline: [[1.2 m, 7.5 m], [1.6 m, 7.5 m], [1.6 m, 7.9 m], [1.2 m, 7.9 m]]}
beams:
  - id: beam-joists
    level: lv-1
    path: [[0 m, 5 m], [0 m, 8 m]]   # the middle of the first one, from end to end
    spacing: 0.4 m    # with `count`: a row of equal beams, each this far to the left of the one before
    count: 8
    width: 45 mm
    height: 145 mm
    top: -48 mm       # the upper side, above the level's floor
    on: [slab-ground, beam-main]
  - {id: beam-main, level: lv-1, path: [[0 m, 7.7 m], [2.8 m, 7.7 m]], width: 90 mm, height: 195 mm, top: -193 mm,
     on: [post-mid]}
posts:
  - id: post-mid
    level: lv-1
    at: [1.4 m, 7.7 m]
    width: 90 mm      # with `depth`, `shape: round` and `rotation` as for a piece of furniture
    depth: 90 mm
    top: -388 mm
    on: [slab-pad]    # or `base`, the height at which it begins
    ground: -0.6 m    # the surface of the ground beside it
braces:
  - id: brace-mid     # a knee brace from the side of the post up to the beam
    level: lv-1
    path: [[1.445 m, 7.7 m], [1.625 m, 7.7 m]]   # the middle of the piece at its two ends, as seen from above
    heights: [-568 mm, -388 mm]   # of the same two points, in the same order, above the level's floor
    width: 45 mm      # as seen from above
    depth: 45 mm      # the other way, square to its length
    ties: [post-mid, beam-main]
```

- `on` lists what carries an element directly: beams, posts, slabs or walls, for `posts`, `beams`, `slabs`, `walls` and `roofs`. A
  floor on joists on a beam names the joists only. A joist in a hanger is `on` the beam at its end, whose top may be level with
  it.
- `top` counts from the floor of the level, up. From below, take the boards off first: under 20 mm of boards a joist has its `top`
  at `-20 mm`. A crawl space with many readings of its own is better a level.
- `width` and `height` of a beam are what a tape reads, not the size it is sold by (a 2x10 is about 1 1/2 in by 9 1/4 in). Boards
  nailed together are one beam as wide as all of them. A beam is one straight piece: one that is cut and joined over a post is two
  beams.
- A joist that differs from its row, doubled, cut or rotten, is a beam of its own, and the row is split there. `spacing` without a
  `count` is a row nobody has counted yet: only its first beam is known.
- Going along the `path`, left is as drawn on the page: of a path down the page, to the right. When a row comes out on the wrong
  side, reverse its `path`: `make check` refuses a row that lies over nothing it is `on` and turned round would not. Of a part that does,
  past the end of its beam by a rounded `spacing` or over one that nobody wrote down yet, only `make show` tells.
- A post that stands on something you cannot name has a `base` instead of `on`, the height at which it begins. `form: pile` is one
  that goes into the ground: its `base` is its lower end, rarely known and never to be guessed.
- A brace is one straight piece that ties two parts together: a diagonal between two posts, a knee brace from a post to a beam, a
  rod or a cable (`shape: round`, with `width` and `depth` its thickness). Two diagonals make a cross. It carries nothing, so
  nothing is `on` it; `ties` lists the beams, posts, slabs or walls it is fastened to, and other braces: the two of a cross that is
  bolted in the middle name each other. `pulls_only: true` is for one that gives way when pushed: a rod, a cable, a thin board.
- To measure a brace, mark the middle of the piece at each end. Measure where each mark is on the plan, from the post beside it, and
  how high it is. From below, take heights from one level line, such as the underside of the beam, whose height you know. A board on
  the outside of the posts has its `path` there, half its thickness off their faces, not between the middles of the posts.
  For a rod that runs straight down, write its two ends 2 mm apart on the plan.
- `make check` refuses a link to what carries nothing, one that loops back, one to what is more than 5 cm away on the plan (30 cm
  while a width is missing), and one between heights more than 15 cm apart, but for a wall above its footing: walls begin at the
  floor of their level here, and may well go down farther. A smaller gap is a defect worth knowing, so `make show` names it. For
  `ties` it is 15 cm on the plan, room for a clevis, a block or a brace between two girders, and 15 cm up or down from the brace
  where it passes; a brace may be tied to a wall below the floor of the wall's level.
- Derived, for a beam: `length`; `clear_span`, the longest clear stretch between two places it rests on, and `overhang`, the longest
  past the last one. Of a row the worst counts. These two need the place and the width of all it is `on`, and that every beam rests
  on two places, or along half its length. For a post: `length`, and with a `ground` how much of it is `free` above that. For a
  brace: `length`; `angle`, how steep it is in degrees; and `clear_height`, how much room there is under its middle. That is down
  to the highest of the `ground` beside the posts it ties, their feet and the slabs it ties. There is none while the `ground` of one
  of these posts is missing, or where a higher slab that it does not tie lies under its middle, or may, having no `outline`: tie the
  brace to that slab only if it is fastened to it. Its low end leaves less room.
- Not described: how one part is fastened to the next, trusses, sloping beams, notches, rot. Write what you see in `notes`.

`make show` follows the links, and says what becomes of a beam without one of its supports:

```text
$ make show ID=post-deck-1 HOUSE=example
derived: length 0.512 m, free 0.212 m
rests on: slab-footing-1
carries: beam-deck; and through that maybe: beam-deck-joists, slab-deck
without it beam-deck rests on fewer than two places
braces tied to it: brace-deck-1
```

It also names a post or a beam right under a beam whose `on` leaves it out, most likely a link that was forgotten.

The links say what lies right on what. Further up or down it is a maybe: a wall over a row of joists comes down on some of the posts,
and the links do not say on which.

It ends with what is still to be measured. None of this says that a support or a brace is strong enough or may be taken away, least
of all against wind, water or ground that gives way: that is for a structural engineer. They start from these sizes, and also need
the kind and grade of the wood, its condition, how the parts are fastened, the soil and the loads. For their programs there is the
[frame](study-methods.md#frame), and a [study](spec-studies.md) compares states under assumed numbers.

## Ways to make it stronger

Write each way as a [future state](spec-states.md), such as `deck-post` in the example, which puts a third post under the middle of the
deck's beam. `make state-diff` then says what it adds and which spans change:

```text
$ make state-diff STATE=deck-post HOUSE=example
added	post-deck-3	posts
added	slab-footing-3	slabs
changed	beam-deck	on [post-deck-1, post-deck-2] -> [post-deck-1, post-deck-3, post-deck-2]
touched	beam-deck-joists	on -> beam-deck
touched	brace-deck-1	ties -> beam-deck
touched	brace-deck-2	ties -> beam-deck
touched	post-deck-1	beam-deck.on
touched	post-deck-2	beam-deck.on
derived	beam-deck	clear_span 2.01 m -> 0.96 m
```

- Ways that shorten a span: a post under the longest one, or a second beam under the middle of the joists. `make quantities
  TABLE=beams STATE=deck-post` lists every span of one way.
- Ways that leave the spans as they are, so that only `added` and `changed` lines show them: a deeper beam, more joists between the old
  ones (a row of their own), joists doubled, a larger footing.
- A shorter clear span bends and sags less under the same load. How much less, and whether that is enough, these figures do not say.
- A new support moves load: `post-deck-3` needs ground that holds it, and over it the beam now bends the other way. Fitted snugly, it
  takes little of the weight that is there already and mostly shares what comes later. How to fit it is for the engineer.
- A brace keeps posts from leaning and swaying, which no figure here shows. A state with braces taken out, moved or replaced by rods
  gives the engineer something to compare; whether the house can do without them, or what advice for floods and storms asks for, is
  not judged here.
- Put up nothing, and take nothing away, on these figures alone: they are what to discuss with a structural engineer.
