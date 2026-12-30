# Stairs, roofs, slabs and ceilings

What every kind shares, such as ids, units and `status`, is in [spec-format.md](spec-format.md).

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
- `holes` are what it leaves open, for a skylight or a chimney, as seen from above. They follow the rules of a
  [room's](spec-format.md#rooms) and may lie across the ridge. A wall that rises to the roof goes on under a hole as if it were
  not there.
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
  wall under it says `up_to` ([walls](spec-format.md#walls)); nothing else compares a roof with what is under it.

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
- `holes` follow the rules of a [room's](spec-format.md#rooms). A well at the edge of the slab is a notch in its outline.
- Write one slab per thickness or height. Slabs may touch or run into each other, stick out over the walls below or end short of
  them.
- `layers` may add up to less than the `thickness`, never to over 5 mm more.
- A footing says its `top` too, since it lies below the floor: `-0.9 m`.
- Joists are a layer here, or, once somebody has looked at them, [beams](spec-supports.md) that the slab is `on`. Then it is the
  boards only.
- Derived: `area`, less the holes, and `volume`. `make show` says both, and names a stair that comes up under the slab where it
  has no hole: a well that somebody forgot, or has not measured yet. Nothing else compares a slab with what is around it, but
  for the links under [supports](spec-supports.md), or says what it can carry: that is for a professional.
- Not described: slabs that slope or change in thickness.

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
- `make check` refuses an outline that does not fit its form or goes more than 75 cm past the room (which face of the wall was
  drawn is no matter), a ceiling above its room's `height` (5 cm slack), `high` not above `height`, and one that comes below the
  floor. A ceiling to be demolished may be left behind by a new outline or height of its room.
- Derived: `pitch`, `lowest`, `highest` and `area`, what a painter covers: along the slope, less the holes; and for its room the
  `volume` under all its ceilings, up to its `height` beside them.
- Nothing compares a ceiling with the roof above it or with doors and windows.
