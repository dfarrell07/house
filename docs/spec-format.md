# Spec format

The spec of a house is plain YAML under `houses/<id>/spec/`, checked against the closed schema in
[`schemas/kinds.toml`](../schemas/kinds.toml). That file is the list of all kinds and fields, which of them are required and their
bounds; this one says what they mean. The fictional house in `fixtures/example` shows most of them: add `HOUSE=example` to try a
command on it. The reasons for the format are in [foundation.md](foundation.md) section 5.

- Writing: [recipe](#recipe), [ids](#ids), [units](#units), [free keys](#free-keys), [sealed kinds](#sealed-kinds),
  [what goes and what comes](#what-goes-and-what-comes), [a new house](#a-new-house)
- What there is to write: the table of [kinds](#kinds) links to each; [plan geometry](#plan-geometry) is for all that has a place
- Plans for later: [future states](#future-states)

What the tools make of a spec, from drawings and models to tables, is in [outputs.md](outputs.md).

## Recipe

1. See what exists: `make list [KIND=rooms]`, `make show ID=rm-kitchen`, and `make refs ID=lv-1` for what refers to an id.
2. `make new KIND=rooms ID=rm-den` appends a stub to the file that already holds that kind, else to `spec/<kind>.yml`. Its
   required fields hold `TODO`, which `make check` refuses until each is filled in.
3. Fill in real values with their units. A missing size: ask the owner, never estimate; leave the field out and say so.
   `.venv/bin/python -m tools.house unmeasured --house <id>` lists what was left out.
4. `make gate`. An error names the file, line and element, and the closest valid name of a misspelled field.

Every YAML file under `spec/` is read. It starts with `schema_version: 1` and may hold several kinds, each a list of elements.
With one real house `HOUSE` may be left out.

## Ids

`<prefix>-<slug>`, in lowercase letters, digits and hyphens, unique in the house: `rm-kitchen`, `wall-n-01`, `cir-07`. The prefix
belongs to the kind. An id is never renamed and never used again; text that may change goes in `name`. Never put a street, a place
name or a security device in an id: ids are public even when the element is sealed.

To remove an element for good, delete it and list its id in `houses/<id>/retired.yml`. A live element with a retired id is an
error.

```yaml
schema_version: 1
retired:
  - id: dev-oven
    on: 2027-03-01   # optional, a date
    by: cs-kitchen   # optional, for example the change set that removed it
```

## Kinds

Every element also takes `name` (text to show), `status` and `notes`. A field that points at another element holds its id, which
must exist; a field with `many = true` holds a list. Add a kind or field to `schemas/kinds.toml` first, with its tests; never
invent a key.

| Kind | Prefix | What it is |
| --- | --- | --- |
| `buildings` | `bld` | what the levels belong to |
| `levels` | `lv` | a floor at its `elevation`; `order` counts the levels of a building upward |
| [`rooms`](#rooms) | `rm` | a floor area and its `height` |
| [`walls`](#walls) | `wall` | a centreline with a `thickness` and a `height` |
| [`openings`](#openings) | `op` | a [door](#doors), window or passage in a wall |
| [`stairs`](#stairs) | `st` | a stair from one level to a higher one |
| [`roofs`](#roofs) | `roof` | the planes over one simple shape |
| [`slabs`](#slabs) | `slab` | the flat structure of a floor |
| [`posts`](#supports) | `post` | what stands upright and carries: a post, a pier, a pile |
| [`beams`](#supports) | `beam` | what lies between supports and carries: a beam, a girder, a row of joists |
| [`braces`](#supports) | `brace` | what ties posts, beams or walls at a slant: a diagonal, a knee brace, a rod or cable |
| [`ceilings`](#ceilings) | `ceil` | what hangs over a room, flat or sloped |
| [`furnishings`](#furniture) | `fur` | what stands in a room |
| [`products`](#furniture) | `pd` | an exact model whose published size was looked up |
| `zones` | `zn` | rooms that belong together for a `purpose`: heating, fire, a Home Assistant area (`ha_area`), a work area |
| [`panels`](#panels) | `pnl` | a breaker panel |
| [`circuits`](#panels) | `cir` | what one `breaker` of a panel protects |
| [`devices`](#water) | `dev` | what draws power: its `load` and `circuit`; water or gas too, if it has a `supply` or `drain` |
| [`equipment`](#water) | `eq` | what water or gas runs through: its `flow`, `supply` and `drain` |
| [`pipes`](#water) | `pipe` | a stretch of pipe with one kind of water, or with gas or air |
| [`valves`](#water) | `vlv` | what shuts a pipe off |
| [`systems`](#systems) | `sys` | what serves one purpose |
| [`media`](#evidence-and-measurements) | `med` | the fingerprint of a photo, scan or document |
| [`measurements`](#evidence-and-measurements) | `ms` | a reading of one size |
| `cameras`, `alarms`, `safes`, `locks` | `cam`, `alm`, `sf`, `lck` | [sealed](#sealed-kinds): what guards the house |
| [`containers`, `items`](#inventory) | `box`, `it` | [sealed](#sealed-kinds): what is stored where |

## Units

A size is text, `<number> <unit>`, of the dimension its field has: `height: 8 ft`, `breaker: 20 A`, `diameter: 1 1/2 in`. It is one
number and one unit: 6 ft 8 in is `80 in`, and a decimal has a point (`2.4 m`). It stays as written and is converted exactly. A negative value is refused unless the schema allows one. The units are `mm`, `cm`, `m`, `in`
and `ft`; `m2` and `ft2`; `deg`; `A`; `V`; `W` and `kW`; `L/min` and `gpm`.

## Free keys

A key that starts with `x-` is allowed anywhere, for what the schema does not model (`x-supplier: ...`). It is not typed, only
scanned for sealed words, so it is no place for a private fact. Any other undeclared key is an error. A key made of a sealed word
(`code`, `key`, `address`, `pin`: the list is `sealed_fields` in `policy.toml`), in its singular or its plural, is refused, free or
declared: name the field for what it is (`lock_ref`, `faces`, `mount_height`, `at`). Keys are read in YAML only, so a TOML file in the
folder of a house is refused.

## Sealed kinds

A kind with `sealed = true` exists only inside a sealed bundle: a plain file may not hold one, `make new` refuses it, and a plain
element may not refer to one. A sealed element may refer to plain ones. Sealing is the owners' step: say what is needed and let
them run `make unlock` and `make seal` ([owners-guide.md](owners-guide.md)).

## What goes and what comes

`status` is `existing`, `new` or `demolish`; unmarked means it is there and stays. What is `new` and what is marked `demolish` are
never in the house together, so they may take the same place. What stays or is new is measured against the house as it will stand,
without what goes; what is to be demolished against the house until then, without what comes.

An element without a `status` takes that of what it is part of: an opening its wall's; a ceiling its room's; a wall, room, stair,
roof, slab, post, beam or brace its level's (a stair the level of its foot); a level its building's. Furniture takes none: that a room
goes does not say what happens to the sofa.

What stays or is new may not hang on what goes, nor what goes on what is new. That holds for an opening and its `wall`, a piece of
furniture and what it stands `on`, a circuit and its `panel`, a panel and what it is `fed_from`, a device or equipment and its
`circuit`, `supply` and `drain`, a panel or device and what it is `also_fed_by`, a pipe and its `branch_of`, `source` or `into`, a
valve and its `pipe`, a part of the structure and what it is `on`, and a brace and its `ties`. When a circuit goes and the fridge on
it stays, name the fridge's new circuit, or leave `circuit` out until there is one.

## A new house

`make new-house ID=<label> [NAME="Plain words"]` writes `houses/<id>/` with a `house.yml` that has a fresh uuid, a `retired.yml`
and an empty `spec/rooms.yml`: no data and no keys. Until the owners decide what of a real house may be plain
([owner-decisions.md](owner-decisions.md) 1), `make check` refuses anything more in its plain files, whether git tracks them yet or
not. The id is a working label, never an address. Besides `schema_version`, `id`
and `uuid` a `house.yml` holds only a `name`, one to three words of letters, which may be left out, and [free keys](#free-keys).
The owners then add the sealed bundles ([keys-runbook.md](keys-runbook.md)). With two houses the spec commands need `HOUSE=<id>`
and the key commands (`seal`, `unlock`, `approve`, ...) `UNIT=<id>`.

## Plan geometry

A point is `[x, y]`, two lengths with units. The points of a level share its local frame: x to the right and y down the page of
the plan, from an origin of your choice (a corner of the building), which you name in the level's `notes`. Give the levels of a
building one frame. Never write a latitude, an address or the direction of true north: those are sealed.

- `point2` is one point.
- `polyline2` (the `path` of a wall or a stair) is two or more points, no two equal in a row. It may not cross, touch or fold onto
  itself.
- `polygon2` (an `outline`) is three or more points, each listed once, in either direction; it closes itself. It may not cross or
  touch itself, nor lie all on one line.
- A shape has at most 500 points, none more than 100 km from the origin.

The checks refuse what cannot be true, never what is only unwise or against a building code: that is for a professional.

## Rooms

```yaml
rooms:
  - id: rm-kitchen
    level: lv-1
    height: 8 ft
    outline: [[0 m, 0 m], [4 m, 0 m], [4 m, 3 m], [0 m, 3 m]]
```

- `outline` may follow the middle of the walls or their finished faces.
- `holes` are polygons inside the outline that are not the room: a stairwell, a chimney, a courtyard. Each lies strictly inside
  the outline and neither touches, crosses nor holds another; at most 32 holes and 500 points in all.
- `area` is worked out when left out. When written, it must match the outline less its holes within 1 % or 0.05 m2, whichever is
  larger.
- Two rooms of a level may not overlap by more than 5 % of the smaller or 0.05 m2, whichever is larger. Cut a closet out of the
  outline around it, or make it a hole if it touches no edge; a loft is a level of its own.

In a building the lowest level of an `order` may not lie below the lowest of the `order` before it. Wings and half levels may
share a number.

## Walls

- `path` is the centreline and `thickness` lies half to either side.
- `height` is where it ends level. A wall that goes on to a slope above that, such as a gable end, names the roof in `up_to`:
  `{height: 2.4 m, up_to: roof-main}` is as high as the underside of that roof wherever the roof, with its overhang, is over it and
  higher than its `height`. This fits a gable end (`height` is that of the eaves), an inner wall up to a slope and one under a flat
  roof. The roof may be on another level. Under two sheds that meet (a saltbox) write a wall under each, both ending half the
  thickness short of the ridge.
- A wall that stays rises to no roof marked `demolish`, one marked `demolish` to no `new` roof, and none to a roof whose `outline`,
  `eaves` or slope is not known yet. `make check` refuses a roof more than 3 m away from the wall, and one whose underside is
  everywhere more than 1 m below its `height`.
- Two walls of a level with the same `status`, `thickness`, `height` and line, from either end (1 mm slack), are refused as one wall
  entered twice: its materials would count twice.
- `bounds` lists the rooms it bounds, all on its own level. The wall passes within half its thickness and 75 cm of each, or runs
  inside it.
- `layers` (each a `material` and a `thickness`) may add up to less than the wall, never to more (5 mm slack). What shares a
  cavity, such as studs and the insulation between them, is one layer.
- `bulges` makes a wall curve. It has one length per segment of the `path`: how far the middle of the arc bows from the middle of
  the chord, `0 m` for a straight segment, positive to the left of the direction of travel as drawn on the page. It is at least 1
  mm and at most half the chord (a half circle), in at most 8 segments. The wall's length counts along the arc, and the curved
  path may not touch itself either (this check may refuse a gap of a few millimetres).

## Openings

- `offset` is the distance along the wall's `path`, from its first point to the near edge of the opening; `width` is the rough
  opening. Reversing a path moves every opening on it, so edit both together.
- `sill` (0 when left out) and `head` are the heights of its bottom and top above the level's floor. `head` is above `sill` and
  not above the wall's `height`, or the slope at either side when the wall rises to a roof (5 cm slack): of a window with a slanted
  top, write the largest rectangle that fits.
- It ends before the wall does (1 mm slack) and does not run across a bend: split the wall there. A point where the path runs
  straight on is no bend; one beside a curved segment always is.
- Openings of a wall may touch or stand one above the other, not overlap.

## Doors

`hinge` is the jamb a door hangs on, `start` (nearer the first point of the wall's `path`) or `end`. `swing` is the side of the
wall it opens to, `left` or `right` looking along the path as drawn on the page: on a path running to the right, left is up.
Reversing a path swaps both. Give both or neither; left out means unknown, and nothing is drawn or derived. A window or passage
has neither.

The derived `opens` is how far such a door turns, up to 90 deg, before its leaf meets a piece of furniture on its level. The leaf
is a line from the hinge at the wall face, as long as the opening is wide (on a curved wall, straight between its jambs). Left out
are rugs, pieces whose underside is known to be at or above the door's head and pieces of unknown size; a touch of up to 1 mm does
not count. Walls, other doors, handles and the leaf's thickness are not looked at.

## Stairs

A stair climbs from `level`, its foot, `to` a higher level, of the same building or another. `path` is the centreline of the
walking line, drawn in the frame of the foot: from the first riser to the last, which is the edge of the upper floor. `risers`
counts them all, both ends included. An outside stair starts on a level for the ground, which needs no rooms or walls.

```yaml
stairs:
  - id: st-main
    level: lv-1
    to: lv-2
    path: [[0 m, 0 m], [2 m, 0 m], [2 m, 2.2 m]]
    width: 0.8 m
    risers: 17
    flights: [8, 9]   # the risers on each segment of the path; leave it out for one straight flight
```

- Each segment of the path is a straight flight of equal treads. Each point between two segments, on a bend or on a straight run,
  is a landing that runs half the width to either side: a square, at a right angle.
- `0` in `flights` means no riser between two landings, so they are one. The half landing of a stair that turns back is
  `[[0 m, 0 m], [2 m, 0 m], [2 m, 0.8 m], [0 m, 0.8 m]]` with `flights: [8, 0, 8]`, and a longer landing is written the same way.
- A landing shorter than the stair is wide, or flights of different widths, are two stairs that meet at a level of their own.
  Nothing warns of a short landing written as a point: the treads beside it give up the difference, and `going` comes out too
  small.
- The counts add up, and the path has room for the landings and treads (two landings may overlap by 5 mm).
- Derived: `rise`, the climb between the two elevations over `risers`, and `going`, the depth of the shallowest tread without any
  nosing.
- Not described: winders, spirals and curved stairs, a stair that passes over itself, open risers, railings and headroom. The
  floor above is opened with a room's `holes`; nothing compares the two.

## Roofs

A roof is planes of one pitch over an `outline` on the plan of its `level`, usually the top one. Write one element per simple
shape, as many as the house needs.

```yaml
roofs:
  - id: roof-main
    level: lv-2
    form: gable
    outline: [[0 m, 0 m], [9 m, 0 m], [9 m, 6 m], [0 m, 6 m]]   # the outer faces of the walls below
    low_side: 1       # from the first point to the second; the side opposite is low too
    eaves: 2.4 m      # over the low side: usually the top of the wall
    pitch: 35 deg     # or `ridge`, the height at the ridge
    overhang: 0.4 m   # past the outline, all round
    thickness: 0.3 m  # square to the slope, rafters and all
```

- `form` and `outline`: a `gable` has four corners, near enough a rectangle, and its ridge runs midway between the low sides. A
  `hip` rises from every side of an outline that turns the same way at every corner (four sides, or the eight of a turret). A
  `shed` is one plane over any outline, highest where it lies farthest from its low side. A `flat` roof is level; one that falls
  even a little is a shed.
- `low_side`, for a gable and a shed only, counts the sides from 1. Listing the outline from another point moves it.
- `holes` are what it leaves open, for a skylight or a chimney, as seen from above. They follow the rules of a [room's](#rooms) and
  may lie across the ridge. A wall that rises to the roof goes on under a hole as if it were not there.
- `eaves` and `ridge` are heights of the underside above the level's floor, over the low side and over the highest part of the
  outline; from outside, take the thickness off. `pitch` or `ridge` gives the slope, and both together the eaves. With all three
  they must agree within 1 degree or 5 cm, and the ridge is used. A pitch of 4 in 12 is 18.4 deg, 6 in 12 26.6, 8 in 12 33.7, 10
  in 12 39.8 and 12 in 12 45.
- `overhang` carries the planes on past the outline, so they end below `eaves`. When it differs from side to side, draw the
  outline at the roof's own edge, give `eaves` there and leave `overhang` out.
- An L-shaped house is a roof per wing, and a dormer or a porch one of its own. Roofs may run into each other: nothing trims them.
  For a true valley, a ridge off the middle (a saltbox) or two pitches on one side (a gambrel), write each plane as a shed that
  ends where the next begins.
- `make check` refuses an outline that does not fit its form, a ridge not above the eaves, a pitch on a flat roof, a roof wholly
  below its own floor and an overhang wider than the outline. Leave out what nobody measured.
- Derived: `pitch`, `ridge` and `area`, what a roofer covers: along the slope, with the overhang, less the holes, without waste, and
  nothing cut out where two roofs run into each other. `make show ID=roof-main HOUSE=example` ends with
  `pitch 30.0 deg (6.9 in 12), underside up to 3.88 m above the floor, 63.6 m2 along the slope`.
- Not described: rafters, gutters, vents, what fills a hole, curved roofs. The triangle of a gable end stays open unless the
  wall under it says `up_to` ([walls](#walls)); nothing else compares a roof with what is under it.

## Slabs

A slab is the flat structure of a floor: concrete on the ground, joists and boards between two storeys, a deck, a porch.

```yaml
slabs:
  - id: slab-upper
    level: lv-2       # the level whose floor it carries
    form: floor       # carried by walls, beams or posts; `ground` lies on the ground, a `footing` in it under a post or a wall
    outline: [[0 m, 0 m], [9 m, 0 m], [9 m, 6 m], [0 m, 6 m]]     # usually the outer faces of the walls below
    holes: [[[1 m, 1 m], [4 m, 1 m], [4 m, 2 m], [1 m, 2 m]]]     # a stairwell, a chimney
    thickness: 300 mm
    layers:           # as far as they are known
      - {material: floor boards, thickness: 20 mm}
      - {material: joists and insulation, thickness: 240 mm}
```

- `top` is the height of the upper face above the level's floor: 0 when left out, `-0.15 m` for a porch a step down. Rooms, walls
  and furniture stand on the level's floor whatever the slab does, so a sunken garage is better a level of its own.
- `holes` follow the rules of a [room's](#rooms). A well at the edge of the slab is a notch in its outline.
- Write one slab per thickness or height. Slabs may touch or run into each other, stick out over the walls below or end short of
  them.
- `layers` may add up to less than the `thickness`, never to over 5 mm more.
- A footing says its `top` too, since it lies below the floor: `-0.9 m`.
- Joists are a layer here, or, once somebody has looked at them, [beams](#supports) that the slab is `on`. Then it is the boards only.
- Derived: `area`, less the holes, and `volume`. `make show` says both, and names a stair that comes up under the slab where it
  has no hole: a well that somebody forgot, or has not measured yet. Nothing else compares a slab with what is around it, but
  for the links under [supports](#supports), or says what it can carry: that is for a professional.
- Not described: slabs that slope or change in thickness.

## Supports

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
  side, reverse its `path`.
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
0.51 m long, 0.21 m above the ground
comes down through: slab-footing-1
carries: beam-deck, beam-deck-joists, slab-deck
without it beam-deck rests on fewer than two places
braces tied to it: brace-deck-1
```

It ends with what is still to be measured. None of this says that a support or a brace is strong enough or may be taken away, least
of all against wind, water or ground that gives way: that is for a structural engineer. They start from these sizes, and also need
the kind and grade of the wood, its condition, how the parts are fastened, the soil and the loads. For their programs there is the
[frame](outputs.md#frame).

### Ways to make it stronger

Write each way as a [future state](#future-states), such as `deck-post` in the example, which puts a third post under the middle of the
deck's beam. `make state-diff` then says what it adds and which spans change:

```text
$ make state-diff STATE=deck-post HOUSE=example
added	post-deck-3	posts
added	slab-footing-3	slabs
changed	beam-deck	on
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

## Ceilings

A room is as high as its `height` all over, unless a ceiling says what is above it. Then its `height` is that of its highest point,
and its volume follows the ceilings.

```yaml
ceilings:
  - id: ceil-attic
    room: rm-attic
    form: shed        # flat, shed, gable or hip, as for a roof
    low_side: 3       # of the outline, here that of the room: from its third point to its fourth
    height: 1.2 m     # of the underside over the low side, above the level's floor
    pitch: 35 deg     # or `high`, the height of the underside at its highest
    thickness: 12.5 mm   # square to the slope
```

- `form`, `low_side`, and how `height`, `high` and `pitch` go together, are as for a [roof](#roofs) with `eaves`, `ridge` and `pitch`.
  Over an L-shaped room, or for a slope that ends in a flat middle, write one ceiling per plane.
- Without an `outline` it is over all of its room, less the room's `holes`. With one it is over that part: a soffit, or one of two
  slopes. Its own `holes` are what it leaves open, a skylight well or the middle of a tray, and stand in place of the room's.
- Ceilings of a room may lie over each other, as a soffit under the whole: the lower one counts.
- `make check` refuses an outline that does not fit its form or goes more than 75 cm past the room (which face of the wall was drawn is
  no matter), a ceiling above its room's `height` (5 cm slack), `high` not above `height`, and one that comes below the floor. A ceiling to
  be demolished may be left behind by a new outline or height of its room.
- Derived: `pitch`, `lowest`, `highest` and `area`, what a painter covers: along the slope, less the holes; and for its room the
  `volume` under all its ceilings, up to its `height` beside them.
- Nothing compares a ceiling with the roof above it or with doors and windows.

## Furniture

`at` is the centre of the footprint and `rotation` turns it clockwise as drawn, 0 to 360 deg. At 0 the width runs along x and the
front faces the bottom of the page: the user's side of a desk, the seat side of a chair, the foot of a bed, else the side away
from the wall.

- `width`, `depth` and `height` are the piece's own (your tape), else those of its `product`; where both say, they agree within 1
  cm. A size is never guessed.
- `shape: round` makes the footprint an ellipse. `outline`, for an L-shaped desk or a corner sofa, replaces the rectangle: points
  relative to `at`, before the turn, balanced around 0 and as wide and deep as the piece.
- `base` is the height of the underside. `on`, instead of it, stacks a piece on another in the same room, with its centre over
  that one.
- `device` names the `dev-` or `eq-` element of an appliance, in the same room. Leave it off a second piece elsewhere, such as an
  outdoor unit.
- `make check` refuses a centre outside the room or in a hole of it, a footprint that crosses a wall face by more than 1 mm, and a
  top above the room's `height` (5 cm slack). A piece with its underside within 10 cm of the ceiling, as a downlight's is, may
  reach above it, and with a `base` only the piece's own `height` counts, since a maker's includes the whole cord of a hanging
  lamp. Pieces may overlap.
- Under [ceilings](#ceilings) its top is held against those over its footprint, less 5 cm all round: an appliance, cabinet, desk,
  shelving, table or wardrobe against the lowest height there, any other form, such as a bed with its headboard at the high end,
  against the highest. So is every piece 10 cm deep or less. A built-in cut to the slope is `form: other`.
- A piece to be demolished may also be left behind by a new outline, hole or height of its room.

A real house says only what `furnishing_detail` allows (`policy.toml`; [owner-decisions.md](owner-decisions.md) 6). Until it is
`full` that is form, size and position: no `name`, `notes`, `finish`, `product`, `device`, `x-` key or product record; ids
`fur-<form>` or `fur-<form>-<number>`; and for a measurement or media record about a piece no `name`, `notes` or `x-` key either,
and an id such as `ms-1` or `med-1`. Only those records are read: comments and the `intent` and `rationale` of a change set are
yours to keep plain.

## Panels

A panel holds breakers, each breaker is a circuit, and a device names the circuit it is on. A subpanel is fed by a breaker of another
panel: its feeder.

```yaml
panels:
  - {id: pnl-main, main: 100 A, voltage: 240 V, spaces: 20}
  - {id: pnl-shop, name: Workshop, main: 60 A, voltage: 240 V, spaces: 8, fed_from: cir-shop}
circuits:
  - {id: cir-shop, panel: pnl-main, breaker: 60 A, voltage: 240 V, poles: 2, slots: [6, 8]}      # the feeder of the workshop
  - {id: cir-saw, panel: pnl-shop, breaker: 20 A, voltage: 120 V, slots: [1], traced: all}
  - {id: cir-bench, panel: pnl-shop, breaker: 20 A, voltage: 120 V, slots: [3], traced: some, shares_neutral: [cir-saw]}
  - {id: cir-lamps, panel: pnl-shop, breaker: 15 A, voltage: 120 V, slots: [5a], traced: none}      # two small breakers in one slot
  - {id: cir-extra, panel: pnl-shop, breaker: 15 A, voltage: 120 V, slots: [5b], traced: spare}
devices:
  - {id: dev-outlet, room: rm-office, circuit: cir-saw, also_fed_by: [cir-bench]}      # each half on a breaker of its own
```

- `main` is the panel's main breaker, or for a panel with main lugs only the breaker that feeds it. `voltage` is its supply: the
  full 240 V of a US split-phase service, not the 120 V of one leg.
- `fed_from` names the circuit that feeds a subpanel, or only the other panel while nobody has written down that breaker.
- `also_fed_by` lists what else brings power. For a device: more circuits that are live in it, as in a split outlet, or a dishwasher and
  a disposal behind one plate. Its `load` counts on its `circuit` only. For a panel: another circuit or panel, or the generator, battery
  or solar inverter itself, written as a device or equipment and not as the breaker of that panel through which it comes in.
- `spaces` is how many single-pole breakers it can hold, so a slot that takes a tandem breaker counts as two. A circuit names its
  `panel`, and its `poles` is how many spaces its breaker takes: when left out, as many as it has `slots`, else 1; 4 for a European
  three-phase breaker that switches the neutral too.
- `slots` are the numbers printed beside the breaker, two for a US two-pole one. Where only one is printed for a wider breaker, as on
  many European panels, write that one and the `poles`. Half a slot has a letter: the breakers of a tandem are in `[7a]` and `[7b]`,
  those of a quad in `[7a]`, `[7b, 9a]` and `[9b]`.
- `traced` says how much of what the breaker feeds is known: `all`, `some`, `none` (nobody has followed the wires, so a device on it
  comes from the label or from memory) or `spare` (it feeds nothing).
- `shares_neutral` lists other circuits that use the same neutral wire. Say it on one of them; it shows on all, so of three circuits on
  one neutral, one may name both others, or each the next. In an old house one may be on another panel.
- Write a US two-pole circuit as 240 V also when it feeds two 120 V halves, else its utilisation is doubled.
- `make check` refuses circuits that take more than `spaces`, two breakers in one slot at the same time, `slots` that do not match the
  `poles`, a `spare` with something on it, and a panel that in the end feeds itself. It knows no electrical code: whether a breaker
  fits its wire is for an electrician.

`make show` says where to turn off a device, a circuit or a panel, and lists what is in the slots of a panel:

```text
$ make show ID=dev-printer HOUSE=example
turn off at: cir-12 (slot 1 of pnl-office)
  turn off cir-13 (slot 3 of pnl-office, not traced) too: it shares a neutral with cir-12
or further up: cir-office (slots 2, 4 of pnl-main)
```

Below each breaker stands what else must be off when you turn off that one: here `cir-office` turns off both circuits. Each other circuit,
generator or battery that feeds something behind the breaker is named there too.

```text
$ make show ID=pnl-office HOUSE=example
turn off at: cir-office (slots 2, 4 of pnl-main)
slot 1: 15 A, cir-12 (Office outlets), feeds dev-printer, partly traced, shares a neutral with cir-13
slot 3: 15 A, cir-13 (Office lights), not traced, shares a neutral with cir-12
slot 4: 15 A, cir-14, spare
nothing written about slots 2, 5 to 8
```

A field that `make check` refuses is not used: the first line then names it, whichever circuit it is on. The last line counts
from 1 to `spaces`, or to the highest slot written when `spaces` is left out, and names the empty half of a slot, as in `5b`. A panel for
tandem breakers has fewer slots than spaces, so there it may name some that do not exist.

**This does not make a wire safe to touch.** The label of a breaker can be wrong, and so can this list. It knows only what is written:
a second breaker, a borrowed neutral or a generator that nobody wrote down is not in it, and it does not say so. Two circuits that share a
neutral must both be off, since the current of either comes back on that one wire. Turn the breaker off, then test every wire with a
meter that you have just tried on a live one, before you touch anything. When in doubt, call an electrician.

Derived, for a circuit and for a panel: `load`, all the written `load`s of the devices on it, for a panel also on every panel it
feeds; `capacity`, breaker or `main` times `voltage`, in VA; and `utilisation`, load over capacity. This is connected load, as if
everything ran at once, not a demand-load calculation, and a device without a `load` or a circuit without a `panel` adds nothing.
The feeder of a subpanel carries all that is on it, and the panels above count that once. A balanced three-phase panel or circuit
written with the voltage between its phases (400 V) carries 1.73 times the `capacity` shown.

## Water

Each pipe names the next one toward the street (or the well, or the septic tank): `branch_of` is the pipe that feeds it or, for a
drain, the pipe it empties into. A pipe that comes out of equipment names that instead, as `source`: hot water its heater,
softened water the softener. The first cold pipe and the last drain name neither. A fixture, on `devices` or `equipment`, names
the last pipes that reach it as `supply` and the first that takes its water away as `drain`; so does a heater with its cold pipe.

```yaml
pipes:
  - {id: pipe-cold-main, carries: cold, diameter: 3/4 in, material: copper}
  - {id: pipe-hot-main, carries: hot, source: eq-water-heater}
  - {id: pipe-sink-hot, carries: hot, branch_of: pipe-hot-main, diameter: 1/2 in}
  - {id: pipe-drain-main, carries: drain, diameter: 3 in}
  - {id: pipe-sink-drain, carries: drain, branch_of: pipe-drain-main, length: 2 m, fall: 50 mm}
valves:
  - {id: vlv-sink-hot, name: Hot stop under the sink, pipe: pipe-sink-hot, room: rm-kitchen}
```

- A valve closes its `pipe` and all its branches, so a pipe with a valve partway is two pipes, the second starting at the valve. A
  valve outside the house has no `room`; do not say in its name or notes where it is, since that helps a stranger more than you:
  it belongs in the human bundle.
- `diameter` is the size the pipe is sold by. `fall` is how much lower its street end is, over its `length`. A pumped drain has a `rise`
  instead: how much higher its far end is.
- Derived: `slope`, `fall` over `length`. A quarter inch per foot is 0.0208 (2.1%), an eighth 0.0104.
- `make check` refuses pipes that loop, a branch that carries something else than the pipe it is on, hot water with neither a
  `source` nor a hot pipe before it (when it comes from outside the house, write the equipment where it enters), a drain among the
  `supply` or a supply as the `drain`, a `fall` greater than the `length`, and a fixture with a `drain` whose water only goes
  round, since something must fill that loop. Hot water that circulates is fine, and so is a sealed heating loop.
- Not described: traps, two pipes that join to feed one, and where pipes run.

`make show` answers from there. For a fixture, a heater or a pipe it names every known valve that alone stops the water, nearest
first (through the heater to its cold supply; a valve on one of two ways in does not count). For a heater, a valve or a pipe it
lists all that is fed through it, and for a drain each pipe on the way out:

```text
$ make show ID=eq-sink-kitchen HOUSE=example
shut off pipe-sink-hot (hot) at: vlv-sink-hot (Hot stop under the sink, rm-kitchen), or vlv-heater, or vlv-main (Main shut-off, rm-kitchen)
runs out through: pipe-sink-drain (slope 2.5%), then pipe-drain-main (slope unknown)
vents on the way out: pipe-sink-vent (off pipe-sink-drain)
```

It knows only what is written: turn a tap on to test a valve before relying on it. A pressure tank or cistern runs on until it is
empty, and a return pipe without a check valve can feed taps backwards. In a loop it names only the valves that close the pipe
wherever the loop is filled.

Pumps, tanks, vents and gas are written the same way. Here a floor drain runs into a pit, a pump lifts it to the sewer pipe, and that
ends in a septic tank:

```yaml
rooms:
  - {id: rm-yard, level: lv-1, name: Yard}   # equipment needs a room: outside, one without an outline
devices:
  - {id: dev-pit-pump, room: rm-kitchen, circuit: cir-07, drain: pipe-lift}   # `drain` is the pipe it pumps into
equipment:
  - {id: eq-septic, room: rm-yard}
  - {id: eq-gas-heater, room: rm-kitchen, supply: [pipe-cold, pipe-heater-gas]}
pipes:
  - {id: pipe-floor-drain, carries: drain, into: dev-pit-pump}   # `into` instead of `branch_of`
  - {id: pipe-lift, carries: drain, branch_of: pipe-sewer, length: 4 m, rise: 2.4 m}
  - {id: pipe-sewer, carries: drain, into: eq-septic}
  - {id: pipe-floor-vent, carries: vent, branch_of: pipe-floor-drain}
  - {id: pipe-cold, carries: cold}
  - {id: pipe-gas-main, carries: gas}
  - {id: pipe-heater-gas, carries: gas, branch_of: pipe-gas-main}
valves:
  - {id: vlv-heater-gas, pipe: pipe-heater-gas, room: rm-kitchen}
```

- `into` is the device or equipment a drain empties into. When water comes out of that again, as from a rain cistern, the drain is one
  more way in, which no valve on the other pipes stops.
- Write a pump, and what has one built in, as a device with its `circuit`, and give the pipe it pumps into, its `drain`, a `rise`.
  `make show` of anything that drains through it then says which circuit it needs, and of that circuit what cannot drain while it is
  off. Without a `rise` it does not say so, since a waste disposal has a circuit too and drains without it.
- A vent lets air into the drains. Its `branch_of` is the drain or the other vent it branches off, or its `source` the pit or tank it
  comes out of.
- Gas pipes have valves of their own. What burns gas names its gas pipe in `supply`, beside its water pipes, and `make show` gives the
  valves of each apart.
- `make check` refuses an `into` that is not on a drain, stands beside a `branch_of` or names something else than a device or
  equipment, drains that lead back to where they began, a `rise` beside a `fall` or greater than the `length`, a vent off a supply
  pipe, and gas and water in one line. It does not say that a drain needs a vent, or that a gas pipe is safe.

```text
$ make show ID=pipe-pan-drain HOUSE=example
runs out through: pipe-pan-drain (slope unknown), then dev-pan-pump (needs cir-07), then pipe-pan-lift, then pipe-drain-main (slope unknown)
```

```text
$ make show ID=cir-07 HOUSE=example
turn off at: cir-07 (slot 1 of pnl-main)
without it nothing runs out of: dev-pan-pump, pipe-pan-drain
```

## Systems

A system groups what serves one purpose: its `domain`, its `members` (any plain elements), the zones it `serves`, and a `parent`
system of the same domain. Loads stay on the devices and circuits.

## Evidence and measurements

The adopted value lives on the element (`thickness: 140 mm`); where it came from lives apart, so a doubtful number can be traced
and measured again.

- A `media` element is the fingerprint of a photo, scan or document: `sha256` of the original file, `taken` (its date), `form`,
  and `of`, the elements it shows. The file itself, its name and its metadata (camera, place, time of day) never go in plain spec,
  so there is no field for a path. Originals stay in the owners' private store or a sealed bundle, and the hash lets anyone with
  the file confirm it is the one meant.
- A `measurements` element says `of: <element id>.<field>` (a field with one size, such as `wall-n-01.thickness`), `value`, `tol`
  (plus or minus, in any unit of the same dimension) and `on` (its date), and may add `method`, `by` (a role, never a name) and
  `evidence` (media ids). All readings of the newest date must agree with the adopted value (of furniture, that of its `product` when it
  has none of its own) within their `tol`: else correct the element, or measure again.

## Inventory

What is stored where: `containers` (a shelf, drawer or box) and `items`. Both are sealed kinds, so a real house's inventory exists
only inside a sealed bundle; the fictional one in `fixtures/example/inventory/` is the only plain copy allowed. `in` names a room,
a piece of furniture or a container, to any depth: a shelving unit is furniture, a shelf a container with `fixed: true`, and a box
sits on the shelf. Without an `in` that exists a thing is unplaced; nothing is deleted with its holder. An item has a `count` (1
when left out; 0 is used up), `tags`, `length`, `ends` and `props` (name and value). `out` marks a loan and keeps `in`. Ids are
short and random, to write on a box.

```sh
make inv HOUSE=example ARGS="find hdmi"          # with where each one is
make inv HOUSE=example ARGS="ls fur-shelving --tree"
make inv HOUSE=example ARGS="where it-d8p6"
make inv HOUSE=example ARGS="add item 'DisplayPort cable' --in box-k7q3 --count 1 --length '2 m'"
make inv HOUSE=example ARGS="mv it-w4n7 --to box-k7q3"
make inv HOUSE=example ARGS="--state kitchen-reno ls --unplaced"   # what would lose its place in a planned state
```

Also `count ID +2`, `lend ID --to WHO`, `return ID`, `rm ID` (the id is retired) and `check`. make expands `$` in `ARGS`, so write
`$$` for a dollar sign. A state only looks: a plan cannot move the things themselves yet.

A real house's inventory opens once the house has taken a template release with the `inventory` bundle (v0.5.5 or later); until
then the command refuses. It also refuses while an agent runs, and agents never open it ([decisions.md](decisions.md)). Something
in a safe goes in a container you name for it.

## Future states

A future is a set of changes to the as-built spec, never a copy of it. `kitchen-reno` in `fixtures/example/states` is an example.

`states/<state-id>/state.yml` (the id is a slug; `as-built` is reserved):

```yaml
schema_version: 1
name: Kitchen renovation     # optional, as is `notes`
base: as-built               # or another state id
changes: [cs-kitchen-layout, cs-kitchen-fittings]   # applied in this order
```

`states/<state-id>/changes/<cs-id>.yml` (`cs-<slug>`):

```yaml
schema_version: 1
intent: Widen the passage, and shut the water heater off from the kitchen.
rationale: The table does not pass, and nobody can reach the old valve.
operations:
  - op: set                  # expect and to name the same fields; null means the field is absent
    id: op-i-passage
    expect: {width: 1 m}
    to: {width: 1.8 m}
  - op: remove               # expect is every field of the element, without `id`
    id: vlv-heater
    expect: {pipe: pipe-heater-cold}
  - op: add
    kind: valves
    element: {id: vlv-heater-kitchen, status: new, pipe: pipe-heater-cold, room: rm-kitchen}
```

`expect` is compared as written (`36 in` does not match `914.4 mm`), so when the as-built spec or an earlier change set has moved
on, the later one fails instead of silently overwriting it. A removed or retired id is never added again. The result must pass the
same checks as the as-built spec, so remove or update whatever refers to a removed element, and remove a measurement that a
planned change contradicts. `make check` tries every state of every house. A move is a `set` of the position; a git tag as base is
not built.

`make state-diff STATE=id` lists the ids added, changed (with the field names) and removed compared with as-built, then what else
to look at: one `touched` line per unchanged element that is directly tied to a listed one, with the reference that ties them.

```text
touched	wall-n-01	op-n-window.wall       # the changed op-n-window names this wall
touched	op-n-window	wall -> wall-n-01      # had the wall changed: this opening's `wall` is wall-n-01
```

A reference counts whether it held before the change, after it or both, so a device moved to another circuit touches both. Direct
ties only: a changed opening touches its wall, not the room behind it. Levels and buildings are left out on both sides, since
everything stands in them, except that a changed level touches the stairs that meet it, whose rise it may change.

Last comes one `derived` line per element whose [derived values](outputs.md#derived-values) differ, near a changed one or not: `load 700 W
-> 1900 W, utilisation 0.0292 -> 0.0792` of a panel. `not worked out` is one for which the spec does not say enough, or a span of a
beam that has lost its support. Those of an added element are in the export and the tables of the state. After them an `open` line says
what is newly in doubt about a [post or a beam](#supports): it rests on too little, nothing carries it, or a size is
missing. For a brace it names missing sizes only.

### Checks of a state

A change set may end with `checks:` on the fields as written, which must hold after its operations and all earlier ones:

```yaml
checks:
  - {id: op-i-passage, field: width, is: ge, value: 70 in}   # is: lt, le, eq, ge or gt
  - {id: vlv-heater-kitchen, field: status, is: eq, value: new}
```

`state.yml` may have `checks:` on the derived values of the finished state:

```yaml
checks:
  - {id: cir-07, derived: utilisation, is: le, value: 0.8}   # a ratio is a plain number
  - {id: rm-kitchen, derived: area, is: ge, value: 12 m2}
  - {id: op-office-door, derived: opens, is: ge, value: 90 deg}   # no furniture in the way
```

Sizes compare in SI, so `1800 mm` equals `1.8 m`, and must have the same dimension; other values compare as written, with `eq`
only. A check on an element, field or derived value that is not there fails. A message gives ids and names, never the values.
