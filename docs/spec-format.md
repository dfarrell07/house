# Spec format: how to add an element

The spec of a house is plain YAML under `houses/<id>/spec/`, checked against the closed schema in
[`schemas/kinds.toml`](../schemas/kinds.toml). The fictional `fixtures/example` house shows most shapes; use `HOUSE=example` to
try the commands on it (without `HOUSE`, the only real house is used). Design reasons: [foundation.md](foundation.md) section 5.

## A new house

`make new-house ID=<label> [NAME="Plain words"]` writes the empty skeleton (`houses/<id>/house.yml` with a fresh uuid,
`retired.yml`, an empty `spec/rooms.yml`) and nothing else: no data and no keys. The id is a working label, never an address;
the name is plain words. With two houses present, the spec commands need `HOUSE=<id>` and the key commands (`seal`, `unlock`, `approve`, ...) need `UNIT=<id>`. The owners then add the sealed bundles
and recipients themselves ([keys-runbook.md](keys-runbook.md)); agents do not enroll keys.

## Recipe

1. `make list [KIND=rooms]` and `make show ID=rm-kitchen`: see what exists. `make refs ID=lv-1` lists what refers to an id.
2. `make new KIND=rooms ID=rm-den`: appends a stub to the file that already holds that kind (else `spec/<kind>.yml`). Required
   fields hold `TODO`, which makes `make check` fail until each is filled in. Any YAML file under `spec/` is read, so a file may
   hold several kinds.
3. Fill in the fields with real values and units. A missing size: ask the owner, never estimate; leave the field out and say so.
4. `make gate`. Errors name the file, line, element and the closest valid field name.

## Ids

`<prefix>-<slug>`: lowercase letters, digits and hyphens, unique in the house (`rm-kitchen`, `wall-n-01`, `cir-07`,
`eq-sink-kitchen`). The prefix belongs to the kind. An id is never renamed and never reused: the display `name` field
is where text may change. Do not put a street, place name or a security device in an id (ids are public even when the
element is sealed). To remove an element for good, delete it and list its id in `houses/<id>/retired.yml`:

```yaml
schema_version: 1
retired:
  - id: dev-oven
    on: 2027-03-01   # optional
    by: cs-kitchen   # optional
```

A live element with a retired id is an error, and `make new` refuses one. (`by` may name the change set that removed it.)

## Kinds

Every kind also has `name` (display text), `status` (`existing`, `new` or `demolish`) and `notes`. `many = true` means a list.
References are ids of the named prefix; they must exist.

| Kind (file key) | Prefix | Required | Other fields |
| --- | --- | --- | --- |
| `buildings` | `bld` | name | |
| `levels` | `lv` | building, elevation | order (whole number) |
| `rooms` | `rm` | level | height (length), area (area), outline (polygon), holes (polygons, many) |
| `walls` | `wall` | level, thickness, height | bounds (rooms, many), path (polyline), bulges (lengths, many), layers (many: material, thickness) |
| `openings` | `op` | wall, form, offset, width, head | sill; form: door, window or passage; hinge (start, end) and swing (left, right): doors only |
| `stairs` | `st` | level, to (the level it reaches), path (polyline), width, risers (whole number) | flights (whole numbers, many) |
| `roofs` | `roof` | level, form | outline (polygon), low_side (whole number), eaves, ridge, overhang, thickness (lengths), pitch (angle); form: gable, hip, shed or flat |
| `media` | `med` | form, sha256, taken | of (any elements, many); form: photo, scan, manual, invoice, permit, drawing |
| `measurements` | `ms` | of, value, tol, on | method, by, evidence (media, many) |
| `panels` | `pnl` | main (current), voltage | room, spaces (whole number), fed_from (another panel) |
| `circuits` | `cir` | breaker, voltage | panel, poles (1 to 4) |
| `pipes` | `pipe` | carries (cold, hot, drain) | branch_of (another pipe), source (a device or equipment), diameter, material, length, fall (length) |
| `valves` | `vlv` | pipe | room |
| `devices` | `dev` | room | load (power), circuit, supply (pipes, many), drain (a pipe) |
| `equipment` | `eq` | room | flow (flow), supply (pipes, many), drain (a pipe) |
| `zones` | `zn` | rooms, purpose | purpose: hvac, fire, ha_area or work_area |
| `cameras` | `cam` | room | camera_id (text), circuit; sealed kind, see below (`camera_id` only passes because the kind is sealed) |

This table is a snapshot; `schemas/kinds.toml` is the truth. Add a kind or field there first (and its tests), never invent keys in a
spec file.

### What goes and what comes

What is marked `demolish` and what is `new` are never in the house together, so they may take the same place. What is new or stays
(`existing` or unmarked) is measured against the house as it will stand, without what goes; what is to be demolished against the house
until then, without what comes. Something without a `status` takes that of what it is part of (see "Floor plans").

## Plan geometry

Plan shapes are lists of points; a point is `[x, y]`, two lengths with units: `outline: [[0 m, 0 m], [4 m, 0 m], [4 m, 3 m], [0 m, 3 m]]`.
All points on a level share that level's local frame: the origin and axes are your choice (pick a corner of the building, x to
the right on the plan) and say which in the level's `notes`. Never write a latitude, an address or a direction of true north
here: those are sealed words. Three shapes:

- `point2`: one point. `polyline2` (a wall `path`): two or more points, no two equal in a row.
- `polygon2` (a room `outline`): three or more points, listed once each (the outline closes itself), in either direction, not
  crossing or touching itself, not all on one line.
- A room may have `holes`: a list of polygons for what lies inside the outline but is not the room (a stairwell, a chimney, a
  courtyard). Each is a `polygon2`, lies strictly inside the outline, and neither touches nor crosses another hole or sits
  inside one (no islands); at most 32 holes and 500 points in all. A room with holes needs an `outline`. The plan
  draws a hole as empty page, and a piece of furniture may not be centred in one. The glTF model leaves a hole open in the
  floor.
- A room's `area` is optional. When both are written, `area` must match the outline less its holes within 1 % or 0.05 m2,
  whichever is larger; drop `area` to derive it. The exported area is the net one.
- An opening sits on a wall by `offset` (distance along the wall's `path` from its first point) and `width`; `sill` is the height
  of its bottom (0 for a door, left out means 0) and `head` the height of its top. `head` must be above `sill` and not above the
  wall's `height`; with a wall `path`, `offset + width` must not run past the path's length. Walls may bound only rooms of their own level.
- Fields that say the same thing must agree. Two rooms of a level may not overlap by more than 5 % of the smaller or 0.05 m2, whichever is larger
  (cut a closet out of the outline around it, or make it a hole if it touches no edge; a loft is its own level); a wall passes within half its
  thickness and 75 cm of each room it bounds, or inside it; its `layers` add up to no more than its `thickness` (5 mm slack), so studs and the
  insulation between them are one layer. In a building,
  `order` counts the levels upward: the lowest level of a number is not below the lowest of the number before it (wings and half levels may
  share a number). What is marked `demolish` is left out of these, except layers; an opening marked `existing` or `new` may not sit on a wall marked `demolish`, nor
  a piece that stays stand `on` one that goes.

Conventions (decided so every house reads the same; change them with a new decision, not silently):

- A wall `path` is its centreline. Offsets count from the path's first point, so reversing a path moves every opening on it; edit
  the openings with it. A vertex where the path runs straight on is not a bend; a bend within 1 mm of an opening's edge does not
  count as inside it. A path may not cross, touch or fold onto itself, and an opening may not run across a bend (split the wall).
- A wall may curve: `bulges` lists, for each segment of its `path`, how far the middle of the arc bows from the middle of the chord
  (`"0 m"` is straight; positive bows to the left of the direction of travel as drawn on the page, negative to the right; at
  at least 1 mm and at most half the chord, a half circle; at most 8 curved segments). The wall's length, and so an opening's `offset` and `width`, count
  along the arc; the curved path may not cross, touch or fold back on itself; a vertex next to a curved segment is a bend. Derived `length` is
  along the arc. The check is conservative by up to 0.12 % of the radius (a few mm). The plan draws the arc as short straight pieces and puts an opening on it; furniture is checked against that drawn wall. The glTF model builds the wall along the arc, with its openings cut at their offsets along it.
- An opening's `offset` is to its near edge (the edge closer to the path's start); `width` is the rough opening in the wall.
  `sill` and `head` are heights above the level's floor, which is its `elevation`. Openings on one wall may touch but not overlap (one marked `demolish` does not count).
- Limits: at most 500 points per shape, and no coordinate farther than 100 km from the level's origin.

The geometry checks (areas, crossings, touching) use exact fractions of metres, so they do not depend on rounding; only a path's
length for a diagonal wall (compared with a 1 mm slack), the overlap of two rooms and a wall's distance from a room are floats.

## Doors

A door may say how it hangs: `hinge` is the jamb it hangs on, `start` (nearer the first point of the wall's `path`) or `end`, and
`swing` the side of the wall it opens to, `left` or `right` looking along the path as drawn on the page (left is where a positive
bulge bows; on a path running right across the page, left is up). Give both or neither: left out means unknown, and nothing is
drawn or derived. Reversing a path swaps both. A window or a passage has neither.

The export derives `opens` for such a door: how far it turns, in `deg` up to 90, before its leaf (a line from the hinge at the
wall face, as long as the opening is wide; on a curved wall, as the straight line between its jambs) meets the footprint of a
piece of furniture on its level. For a door that stays or is new, a piece to be demolished is not in the way; for one to be
demolished, a new piece is not. Rugs, pieces whose underside is known to be at or above the door's head and pieces of unknown
size are left out, a touch of up to 1 mm does not count, and walls, other doors, handles and the leaf's thickness are not looked
at. It is shown, not enforced: a real door may hit a desk. A state that must not have that says so in its `checks:`.

## Stairs

A stair climbs from `level` (its foot) `to` a higher level, of the same building or another (steps from a garage up into the house).
`path` is the centreline of the walking line, drawn in the foot level's frame: it starts at the first riser and ends at the last one,
the edge of the upper floor. `risers` counts them all, both ends included. Give both levels one frame, or the stair lands in the wrong
place upstairs. An outside stair starts on a level for the ground, which needs no rooms or walls.

```yaml
stairs:
  - id: st-main
    level: lv-1
    to: lv-2
    path: [[0 m, 0 m], [2 m, 0 m], [2 m, 2.2 m]]
    width: 0.8 m
    risers: 17
    flights: [8, 9]   # one count per segment of the path; leave it out for one straight flight
```

- Each segment of the path is a straight flight of equal treads, and each vertex between two segments, on a bend or on a straight run,
  is a landing that runs half the width to either side: a square, for a right angle. The treads are not spread along the whole path,
  because a tread on a bend would be a winder nobody measured; and the risers of each flight are counted, not worked out from its
  length, because that would be a guess.
- `0` in `flights` means no riser between two landings, so they are one: the half landing of a stair that turns back is
  `[[0 m, 0 m], [2 m, 0 m], [2 m, 0.8 m], [0 m, 0.8 m]]` with `flights: [8, 0, 8]`. A longer landing is written the same way.
- A landing shorter than the stair is wide, or flights of different widths, are two stairs that meet at a level of their own at the
  landing's height. Nothing warns of a short landing written as a vertex: it is taken to be as long as the stair is wide, the treads
  beside it give up the difference, and `going` comes out too small.
- The check wants a higher level, counts that add up, and room on the path for the landings and treads (two landings may overlap by
  5 mm, so that a 36 in stair fits flights written as 0.91 m apart). It knows no building code: whether a stair is safe or allowed is
  for a professional.
- Derived, shown and not enforced: `rise` (the climb between the two elevations over `risers`) and `going` (the depth of a tread, the
  shallowest when flights differ, without any nosing), so a state may assert them in its `checks:`.
- Not described: winders, spirals and curved stairs, a stair that passes over itself, open or closed risers, railings and headroom.
  The floor above is opened with a room's `holes`; nothing compares the two.
- The plan draws the outline and every riser on both levels, with an arrow the way one walks and a word on the first steps: "up" from
  the foot, "down" from the top. The glTF model has a solid block one riser high for each tread and landing, nothing below them, and
  the top one lies a riser below the upper floor.

## Roofs

A roof is planes of one pitch over an `outline` on the plan of its `level`, usually the top one. Write one element per simple shape, and
as many as the house needs.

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

- `form` and `outline`: a `gable` has four corners, near enough a rectangle, and its ridge runs midway between the low sides. A `hip`
  rises from every side of an outline that turns the same way at every corner (four sides, or the eight of a turret). A `shed` is one
  plane over any outline, highest where it lies farthest from its low side. A `flat` roof is level; one that falls even a little is a shed.
- `low_side` counts the sides from 1, for a gable and a shed only. Listing the outline from another point moves it.
- `eaves` and `ridge` are heights of the underside above the level's floor, over the low side and the highest part of the outline; from
  outside, take the thickness off. Either `pitch` or `ridge` gives the slope, and both together the eaves. With all three,
  they must agree within 1 degree or 5 cm, and the ridge is used. A pitch of 4 in 12 is 18.4 deg, 6 in 12 26.6, 8 in 12 33.7, 10 in 12 39.8 and 12 in 12 45.
- An `overhang` carries the planes on past the outline, so they end below `eaves`. When it differs from side to side, draw the outline at
  the roof's own edge instead, give `eaves` there and leave `overhang` out.
- An L-shaped house is a roof per wing, and a dormer or a porch one of its own. Roofs may run into each other: nothing trims them. For a
  true valley, a ridge off the middle (a saltbox) or two pitches on one side (a gambrel), write each plane as a shed that ends where
  the next begins.
- `check` refuses only what cannot be: an outline that does not fit its form, a ridge not above the eaves, a pitch on a flat roof, a
  roof wholly below its own floor (as if 1 m thick when nobody measured), an overhang wider than the outline. Leave out what nobody measured. Whether a roof carries its load
  is for a professional.
- Derived, shown and not enforced: `pitch`, `ridge` (as above, without the overhang) and `area`, what a roofer covers: along the slope,
  with the `overhang`, without anything for waste or cut out for a chimney; where two roofs run into each other, both count in full.
  `make show` says the same:

```text
$ make show ID=roof-main HOUSE=example
pitch 30.0 deg (6.9 in 12), underside up to 3.88 m above the floor, 64.7 m2 along the slope
```

- Not described: rafters, gutters, ridge vents, skylights and chimneys through a roof, curved roofs. Walls are as high as their
  `height`, so the triangle of a gable end above them stays open. Nothing compares a roof with the walls or rooms under it.

## Evidence and measurements

The adopted value lives on the element (`thickness: 140 mm`); where it came from lives apart, so a doubtful number can be traced and
re-measured.

- A `media` element is the fingerprint of a photo, scan or document: `sha256` (64 lowercase hex digits of the original file),
  `taken` (a `YYYY-MM-DD` date), `form`, and `of`, the elements it shows. The file itself, its name and its metadata (camera, place,
  time of day) never go in plain spec: originals stay in the owners' private store or a sealed bundle, and the hash lets anyone with
  the file confirm it is the one meant. There is no `path` field on purpose.
- A `measurement` says `of: <element id>.<field>` (a single-quantity field, such as `wall-n-01.thickness`), `value`, `tol` (the
  plus-or-minus, in any unit of the same dimension), `on` (date), optionally `method`, `by` (a role: owner, family, contractor,
  inspector, surveyor or other; never a name) and `evidence` (media ids). `check` compares the newest reading (all readings of the newest date) with the adopted value: it must lie within `tol`,
  else either the element or a newer measurement needs to change. A field with no adopted value is not compared.
- `sha256:` lines are exempt from the advisory "long hex run" warning; any other hex run still warns.

## Panels

A `panels` element (`pnl-`) is a breaker panel: `main` is its main breaker, or for a panel with main lugs only the breaker that
feeds it; `voltage` is its supply (the full 240 V of a US split-phase service, not the 120 V of one leg) and `fed_from` the
panel a subpanel hangs on (these never loop). A circuit names its `panel`. Write a US two-pole circuit as 240 V also when it
feeds two 120 V halves, else its utilisation is doubled. `spaces` is how many single-pole breakers the panel can hold, so a slot
that takes a tandem breaker counts as two; `poles` is how many of those a circuit's breaker takes (1 when left out, 4 for a
European three-phase breaker that switches the neutral too). `check` refuses circuits that take more than `spaces`; a circuit
marked `demolish` is not counted, nor is the breaker that feeds a subpanel, since no circuit describes it.

The export derives a panel's `load` (the devices on its circuits and on those of every panel it feeds), `capacity` (main x
voltage in VA, single phase) and `utilisation`. Capacity uses `main` alone, so a smaller breaker that feeds the panel is not
seen. A balanced three-phase panel or circuit, written with the voltage between its phases (400 V), carries 1.73 times the
`capacity` shown, so its `utilisation` reads that much too high. This is connected load only: every written `load` added up as
if all ran at once, and a device without a `load` or a circuit without a `panel` adds nothing. A device, circuit or subpanel to
be demolished adds nothing to a circuit or panel that stays, so an old oven and the new one are not both counted. It is not a
demand-load calculation. Shown, never enforced: whether a panel is large enough is for a professional to judge.

## Water

Each pipe names the next one toward the street (or the well, or the septic tank): `branch_of` is the pipe that feeds it or, for a
drain, the pipe it empties into. A pipe that comes out of equipment names that instead, as `source`: hot water its heater, softened
water the softener. The first cold pipe and the last drain name neither. A fixture, on `devices` or `equipment`, names the last pipes
that reach it as `supply` and the first that takes its water away as `drain`; so does a heater with its cold pipe.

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

A valve closes its `pipe` and all its branches, so a pipe with a valve partway is two pipes, the second starting at the valve. `diameter`
is the size the pipe is sold by. `fall` is how much lower its street end is, over its `length`.

`make show` answers from there. For a fixture, a heater or a pipe it names every known valve that alone stops the water, nearest
first (through the heater to its cold supply; a valve on one of two ways in does not count). For a heater, a valve or a pipe it lists
all that is fed through it, and for a drain each pipe on the way out with its slope:

```text
$ make show ID=eq-sink-kitchen HOUSE=example
shut off pipe-sink-hot (hot) at: vlv-sink-hot (Hot stop under the sink, rm-kitchen), or vlv-heater, or vlv-main (Main shut-off, rm-kitchen)
runs out through: pipe-sink-drain (slope 2.5%), then pipe-drain-main (slope unknown)
```

It knows only what is written: turn a tap on to test a valve before relying on it. A pressure tank or cistern runs on until it is
empty, and a return pipe without a check valve can feed taps backwards. A valve that is `new` or to be demolished says so. The export derives `slope` (`fall` over `length`,
a ratio) for any pipe that has both, so a state may assert it in its `checks:`. A quarter inch per foot is 0.0208 (2.1%), an eighth
0.0104; what a drain needs depends on its size and the local code, which is for a professional.

`check` refuses only what cannot be: pipes that loop, a branch that carries something else than the pipe it is on, hot water with neither
a `source` nor a hot pipe before it (when it comes from outside the house, write the equipment where it enters), a drain among the
`supply` or a supply as the `drain`, a drain that runs uphill (leave `fall` out for a pumped one), and a `fall` greater than the
`length`, and a fixture with a `drain` fed by water that only goes round, since something must fill that loop. Hot water that circulates
is fine, and so is a sealed heating loop: there `make show` names only the valves that close the pipe wherever the loop is filled.

Not described: vents, traps, pumps on a drain, two pipes that join to feed one, and where pipes run. A valve outside the house has no
`room`; do not say in its name or notes where it is, since that helps a stranger more than you: it belongs in the human bundle.

## Systems and export

A `systems` element (`sys-`) groups what serves one purpose: `domain` (electrical, plumbing, hvac, data), `members` (any plain
element, so a system can hold circuits, devices, equipment or rooms), `serves` (zones) and `parent` (another system of the same
domain; parents never loop). Loads stay on the devices and circuits (`circuit`, `load`); a system does not repeat them.

`make export [HOUSE=h]` (`python3 -m tools.house export`) prints one house as JSON on stdout, only after the spec passes its
checks. It lists plain elements by kind (sealed kinds never appear), each quantity as `{"text", "si", "unit"}` (SI base units;
flow in m3/s), and a `derived` map (each value `{"si", "unit"}`, null beyond float range): room area from its outline, wall path
length, a stair's rise and going, a roof's `pitch`, `ridge` and `area`, how far a door `opens`, a pipe's `slope`, and per circuit the load of its devices, its capacity (breaker x voltage in VA) and the utilisation
(load over capacity, a dimensionless `{"si": ratio, "unit": "1"}`; `si` is null when the capacity is 0); a panel has the same three (see
"Panels"). Utilisation is shown, never enforced: the owner decides what is too much.
The text is sorted, with fixed indent and no timestamps or paths, so two runs are identical and a diff shows only real changes.

## Quantities

`make quantities TABLE=rooms|walls|openings|materials|roofs [HOUSE=h] [STATE=id]` prints one CSV table on stdout, only after the spec
passes its checks (`make -s quantities HOUSE=example TABLE=walls > build/walls.csv`), sorted by id (`materials` by material, thickness and status). Each size is in the unit its
header names, computed from exact values and rounded once to three decimals, so a product of two rounded cells may differ in the
last digits. A cell is empty where the spec does not say. A `status` left out is that of what the element is part of (see "Floor
plans"). Sealed kinds never appear.

- `rooms`: the floor area is the outline less its holes (the stated `area` when there is no outline), the perimeter is the outline's.
- `walls`: `rooms` are the rooms it `bounds`. Areas are of one face, measured on the centreline (along the arc of a curved wall,
  whose two real faces are a little longer and shorter; corners are not adjusted). They are those of the house as it will stand, like
  the 3D model's: an opening to be demolished cuts nothing from a wall that stays, so the patch that closes it counts as that wall, and
  a new one cuts it. A wall that is itself to be demolished has the openings it has until then.
- `openings`: `height_m` is head less sill; a `sill` left out is 0.
- `materials`: one row per material, thickness and `status` of the wall (empty when nothing says), so what to buy (`new`), what is
  there and what is stripped out (`demolish`) stay apart; the patch over an old opening is not a row of its own. Each layer of
  `walls.layers` counts the net area of its wall, so drywall on both sides counts twice, and its volume is that area times its
  thickness, with no allowance for waste. `walls` lists the walls in a total, `walls_without_area` those left out of it for want of a
  `path`.
- `roofs`: the derived `pitch`, `ridge` and `area` of "Roofs" beside the sizes as written. `area_m2` is along the slope with the overhang;
  one roofing square is 100 ft2, or 9.29 m2.

Text that a spreadsheet could run as a formula (it starts with `=`, `+`, `-` or `@`, full-width ones too, a tab or a line break) gets
a `'` in front, and a line break in a text becomes a space.

## Floor plans

`make plan [HOUSE=h] [LEVEL=lv-1] [STATE=id]` prints one level as SVG on stdout, only after the spec passes its checks
(`make -s plan HOUSE=example > build/plan.svg`; `build/` is ignored). `LEVEL` may be left out when there is one level. It draws
room outlines with their names, walls (`path` stroked at `thickness`), openings (door, window and passage look different), stairs, a
scale bar and a "not for construction" note; x runs right and y down the page. A door with `hinge` and `swing` is drawn open at
90 degrees, with the quarter circle its leaf passes over. Roofs are not drawn. Sealed kinds never appear. The output depends only on the spec. A label is
kept on its piece: turned a quarter or drawn a little smaller when that makes it fit, else left out (the shape and its id stay). A
piece with an `outline` is judged by its bounding box. A room always keeps its name, as large as the floor beside a stair well or in
one arm of an L allows, and off stairs and furniture where a step up or down does that.

A level that holds anything marked `new` or `demolish` shows it, with a legend; one that holds neither looks as it always did.

- `new`: green, and a wall or a piece of furniture light inside; furniture and stairs have a thick outline too, to stand out in grey.
- `demolish`: a dashed red outline, not filled, drawn over what takes its place. The stretch of a standing wall that an opening gives
  back is grey, a name is struck through (that of a piece is left out where another lies), and a stair has no arrow.
- An element without a `status` takes that of what it is part of: an opening its wall's, a wall, room, stair or roof its level's (a stair
  the level of its foot), a level its building's. Furniture takes none: that a room goes does not say what happens to the sofa.

## CAD drawing

`make dxf [HOUSE=h] [LEVEL=lv-1] [STATE=id]` (`python3 -m tools.house dxf`) prints the same level as an ASCII DXF, release 12, the
version most CAD programs open (`make -s dxf HOUSE=example > build/plan.dxf`). It is full size: 1 unit is 1 mm. Release 12 has no
field for the unit, so when a program asks on import, answer millimetres. y runs up, so the drawing looks like the plan and a
point `[x, y]` of the spec is at `(x, -y)`.

- `WALLS`: the two faces and ends of each solid stretch of a wall, cut at its openings. A curved wall is made of true arcs. Each
  wall is an outline of its own, so outlines overlap where two walls meet, as the plan draws them. An outline can cross itself at a
  bend sharper than 90 degrees, by a curve, at a bend with less wall beside it than the thickness (a short return, a post between
  two openings), or where the wall passes closer to itself than its thickness; all of the wall is still inside it.
- `DOORS`: one line in the gap and, for a door with `hinge` and `swing`, the leaf open at 90 degrees with a true quarter circle.
  `WINDOWS`: three lines in the gap. `PASSAGES`: two dashed ones. `FURNITURE`: footprints; a point when the size is unknown.
  The name on `TEXT` turns or shrinks to fit the piece as in the plan, but is never left out. Roofs are left out, as in the plan.
- `STAIRS`: the outline, a line at every riser and an arrow the way one walks, on both levels the stair joins; the word "up" or
  "down" is on `TEXT`.
- `ROOMS`: outlines and holes as written in the spec, usually along the middle of the walls. The area on layer `TEXT` is that of
  the outline less its holes. In a narrow room the name, area and id are drawn smaller, or turned a quarter, to stay in it.
- `IDS`: the id beside each element. The layer is off and frozen; thaw it and switch it on in the layer list.
- `NEW` (dark green) and `DEMOLISH` (dashed red): all of what is new or to be demolished, names too, instead of the layers above; only
  the ids stay on `IDS`. The rules are those of the floor plan: a wall that stays is whole where an opening is to be demolished, whose
  outline is on `DEMOLISH`, and cut at a new one. With `DEMOLISH` off the drawing is the house as it will be; with `NEW` off it shows
  what goes, but a new opening still leaves its gap. A layer that would be empty is not in the file; a line under the drawing names
  those that are.

Names go in as text only, at most 255 characters with escapes; a character outside Unicode's basic plane (an emoji) becomes `?`.

## 3D model

`make gltf [HOUSE=h] [STATE=id] [OUT=file.glb]` (`python3 -m tools.house gltf`) writes a glTF 2.0 binary, by default
`build/<house>[_<state>].glb` (git-ignored), only after the spec passes its checks. `OUT` ends in `.glb`, replaces only an
existing glTF file, is never written through a symlinked file or any link inside the checkout, and inside the checkout lies under `build/`. A `.glb` is one self-contained file and
smaller than a `.gltf` with its buffer in a `data:` URI. Units are metres, Y up, and plan (x, y, height) is (x, height, y).

One node per element, named by its id, so a renderer can swap in a better model: a level (at its `elevation`, all levels in one
shared frame) holds its rooms (the floor, a face of no thickness), walls (as the plan draws them, openings cut out), openings
(no mesh: the middle of the sill, +X along the wall; a door's `hinge` and `swing` are in `extras`: `start` is its -X end,
`left` its -Z side), stairs (on the level of the foot, origin at the first riser), roofs and furnishings (origin at the centre of the footprint at the underside,
front toward +Z). A form is a few boxes: a desk or table is a top and legs, shelving is uprights and `shelves` boards (top and
bottom when left out), an unknown one a box. With `outline` or `shape: round`, only desks, tables and lamps have parts and the
rest is the shape filled. `hand` is not modelled. Nothing unmeasured is invented: without a height a piece is its footprint,
without a width and depth, or a known height underneath, an empty node, as is an opening on a wall without a `path`
(`extras.unmeasured`). An unmeasured placement is not a real position: with `position` or `base` listed, the node sits at the
level's origin or floor only for want of one. A desk or table too narrow for legs is its shape filled. Sealed kinds, the inventory,
names, notes and other free text are never written. The same spec gives the same bytes.

Where walls of one level meet, the ground they share is in one of them only, so that no two faces that look the same way lie on each
other: at a T the end stops at the face of the other wall (unless that wall has a point
or a jamb there, or is so thin that the end sticks out behind it), at a corner one wall runs through (as a rule the thicker or higher one, else the first by id), and where
neither can, as at many slanted corners, one straight cut parts them. A higher wall goes on above a lower one. Together they fill what
they would each fill whole; a wall wholly inside others has no mesh.

The model is the house as it will stand. What is marked `demolish`, or is part of something that is (see "Floor plans"), keeps its
node so that its id is still found, but has no mesh and cuts nothing: a wall is whole where its old window was, and cut where the
new one is. `extras.status` is `new` or `demolish` on such nodes, so a script that puts its own window at each opening must skip the
ones to be demolished; no other node has it.

A roof is one node with a material `roof` of its own, cut plumb at its edge; without a `thickness` it is a face seen from above only.
From above it hides the rooms: to look inside, hide the nodes whose `extras.kind` is `roofs` in the viewer, or remove what has the
material `roof`. The gable ends of the walls stay open under it (see "Roofs").

## Building model

`make ifc [HOUSE=h] [STATE=id] [OUT=file.ifc]` (`python3 -m tools.house ifc`) writes an IFC4 file (ISO 16739-1:2018), by default
`build/<house>[_<state>].ifc`, for programs that work with walls and rooms rather than meshes (Revit, ArchiCAD, FreeCAD, Bonsai). The
rules for `OUT` are those of the 3D model. Units are metres, z up, and a plan point `[x, y]` is at `(x, -y)`.

- The building, its levels and rooms carry their id as `Name` and their name as `LongName`; everything else has its id as `Tag`.
  GlobalIds derive from the house's `uuid` and the id, so they stay the same in every export and state; a state is the project's `Phase`.
- A wall is its plan outline pulled up, with true arcs, its sizes and its `layers` as a material set (the spec does not say which side
  comes first). With a very sharp bend, a stretch too short for its corners or an arc tighter than half the wall, one outline would be
  wrong, and the wall is the blocks of the 3D model, uncut. Walls that meet overlap here, each with its whole outline.
- Each opening is a void in its wall, filled by a door or a window with its rough size as overall size; a passage stays a void. A door
  and a window have no shape of their own, because their frame and leaf are not measured. `hinge` and `swing` give the way a door opens.
  A void has its full width even so near a bend that the wall beyond the bend is in the way; there the other exports leave that wall whole.
- A room is a solid as high as its `height`, or its outline without one, with its net floor area. A stair is its flights and landings,
  a roof the solid of the 3D model with its area, furniture its few boxes, and a piece without a height its
  footprint. What has no known size or place has no shape.
- `status`, or that of what an element is part of (see "Floor plans"), is the `Status` of its standard property set, or of a set
  `House_Common` for a building, level or room; a void and the parts of a stair have it too. What is to be demolished is there with its
  shape, and still cuts its wall, until a state removes it: filter on `Status`. Hiding an old window leaves its hole: delete the void
  to close it.

The site has no coordinates, address or north. Sealed kinds, the inventory, notes, products, zones and what belongs to the
systems (circuits, panels, pipes, valves, devices, equipment) are not written. The same spec gives the same bytes.

## Furniture

`furnishings` are what stands in a room; `products` are exact models whose published size was looked up (`source`, `checked`).
The frame is the plan's: x right, y down the page, height up. `at` is the centre of the footprint and `rotation` turns clockwise
as drawn (0 to 360 deg). At 0 the width runs along x and the front faces the bottom of the page: the user's side of a desk, the
seat side of a chair, the foot of a bed, for the rest the side away from the wall. In a 3D export, (x, y, height) becomes glTF
(x, height, y).

A size is the piece's own `width`, `depth` and `height` (your tape, backed by `measurements`), else its product's, and is never
guessed: without a width and depth the plan shows a marker. `shape: round` draws an ellipse; `outline` (points relative to `at`,
before the turn, balanced around 0) replaces the rectangle for an L-shaped desk or a corner sofa. `base` is the height of the
underside; `on` stacks a piece on another in the same room. `device` names the `dev-` or `eq-` element of an appliance, which
keeps its load or flow. The check refuses a centre outside the room and a footprint that crosses a wall face by more than 1 mm;
pieces may overlap each other. A piece may stand where a wall is to be demolished unless it is to be demolished too, and one to be
demolished where a wall is new; that one may also be left behind by a new outline, hole or height of its room. A piece is in the same room as its `device` (leave `device` off a second piece elsewhere, such as an
outdoor unit), and its top is not above the room's `height` (5 cm slack; under a sloped ceiling, write the highest point), unless its underside is within 10 cm of
the ceiling, as a downlight's is. With a `base`, only the piece's own `height` is held against the room: a maker's includes the whole cord of a
hanging lamp.

In a real house the switch `furnishing_detail` (policy.toml, owner decision 6) allows only form, size and position until it is
`full`: no `name`, `notes`, `finish`, `product`, `device`, `x-` key or product record, ids of the form `fur-<form>` or
`fur-<form>-<number>`, and the same for a measurement or media record about a piece (ids `ms-1`, `med-1`). It reads those
records only: comments, the `intent` and `rationale` of a change set and free text elsewhere are yours to keep plain.

## Inventory

What is stored where: `containers` (`box-`, a shelf, drawer or box) and `items` (`it-`). Both are sealed kinds, so a real
house's inventory exists only inside a sealed bundle; `fixtures/example/inventory/inventory.yml` is fiction and the only plain
copy the check allows. `in` names a room, a piece of furniture or a container, so it nests as deep as you like: a shelving unit
is furniture, a shelf is a container with `fixed: true`, a box sits on the shelf. No `in`, or an `in` that no longer exists,
means unplaced; nothing is deleted with its holder. An item has `count` (default 1; 0 is "used up"), `tags`, `length`, `ends`
and `props` (name and value); `out: {to, since}` marks a loan and keeps `in`. Ids are short and random, to write on a box.

```sh
make inv HOUSE=example ARGS="find hdmi"          # with where each one is
make inv HOUSE=example ARGS="ls fur-shelving --tree"
make inv HOUSE=example ARGS="where it-d8p6"
make inv HOUSE=example ARGS="add item 'DisplayPort cable' --in box-k7q3 --count 1 --length '2 m'"
make inv HOUSE=example ARGS="mv it-w4n7 --to box-k7q3"
```

Also `count ID +2`, `lend ID --to WHO`, `return ID`, `rm ID` (the id is kept in `retired`), `ls --unplaced` and `check`.
The inventory of a real house opens once the house has taken a template release with the `inventory` bundle (v0.5.5 or
later); until then the command refuses. Agents never open it (docs/decisions.md).

`--state <id>` (`make inv ARGS="--state kitchen-reno ls --unplaced"`) reads the rooms and furniture of a planned state, so you
see what would lose its place; it changes nothing, and a plan cannot yet move the things themselves. A real house's inventory is
refused while an agent runs, as the codes are. Something in a safe goes in a container you name for it: a sealed spec element
cannot hold inventory. make expands `$` in `ARGS`, so write `$$` for a dollar sign.


## Future states

A future is a set of changes to the as-built spec, never a copy of it. `fixtures/example/states/kitchen-reno` is an example.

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
intent: Widen the passage.
rationale: It is too narrow for the table.
operations:
  - op: set                  # expect and to name the same fields; null means the field is absent
    id: op-i-passage
    expect: {width: 1 m}
    to: {width: 1.8 m}
  - op: remove               # expect is every field of the element, without `id`
    id: eq-sink-kitchen
    expect: {room: rm-kitchen, flow: 8 L/min}
  - op: add
    kind: equipment
    element: {id: eq-sink-kitchen-double, status: new, room: rm-kitchen, flow: 8 L/min}
```

`expect` is compared as written (`36 in` does not match `914.4 mm`), so a change to the as-built spec or an earlier change set
makes the later one fail instead of being silently overwritten. A removed or retired id is never added again. The result is
built in memory (a temporary folder) and must pass the same checks as the as-built spec, so remove or update whatever refers to
a removed element, and remove a measurement that a planned change contradicts. Sealed words and sealed kinds are refused as in
any plain file.

`make check` validates every state of every house. `make state-diff STATE=id` lists the ids added, changed (with field names)
and removed compared with as-built, then what else to look at: one `touched` line per unchanged element that a listed one is
directly tied to, with the reference that ties them.

```text
touched	rm-kitchen	wall-n-01.bounds      # the changed wall-n-01 names this room in `bounds`
touched	op-n-window	wall -> wall-n-01     # this opening's `wall` is the changed wall-n-01
```

A reference counts whether it held before the change, after it or both, so a device moved to another circuit touches the two circuits.
Direct ties only: a changed opening touches its wall, not the room behind it (`make show ID=wall-n-01` goes on from there).
Levels and buildings are left out on both sides, since everything stands in them: a changed level lists none of what is on it but
the stairs that meet it, whose rise it may change.

`make export`, `make plan`, `make dxf`, `make gltf`, `make ifc` and `make quantities` take `STATE=id`; the export then carries `"state"`.
A change set may end with `checks:`, assertions that must hold on the stored fields after its operations (and the earlier ones):

```yaml
checks:
  - {id: cir-08, field: breaker, is: le, value: 20 A}   # is: lt, le, eq, ge or gt
  - {id: eq-sink-kitchen-double, field: status, is: eq, value: new}
```

Quantities compare in SI whatever unit they were written in (`1800 mm` against `1.8 m`) and must have the same dimension; other
values compare as written and only with `eq`. A check on a missing element or field fails, and the message gives ids and field
names only, never the values.

`state.yml` may carry `checks:` too, on the derived values of the finished state (the ones `make export` lists under `derived`):

```yaml
checks:
  - {id: cir-08, derived: utilisation, is: le, value: 0.8}   # a ratio is a plain number
  - {id: rm-kitchen, derived: area, is: ge, value: 12 m2}   # other values carry a unit of the same dimension
  - {id: op-office-door, derived: opens, is: ge, value: 90 deg}   # no furniture in the way
```

They run on the state's result only, after it passes the as-built checks, and compare with a relative tolerance of 1e-9 (absolute 1e-12 near zero). A derived value that has no number, such as a utilisation of a circuit with no capacity, fails its check.
Not built yet: a `move` operation (a `set` of the position does it) and a git tag as base.

## Units

Every dimensional value is text `<number> <unit>` of the field's dimension: `height: 8 ft`, `breaker: 20 A`. The value stays as
written (`36 in` is not converted) and SI is derived. Fractions and mixed numbers (`3 1/2 in`) are accepted. A wrong dimension
(`area: 12 m`) is an error; a negative value needs an explicit `min` in the schema. Known units, by dimension:

- length: `mm`, `cm`, `m`, `in`, `ft`; area: `m2`, `ft2`; volume: `L`, `m3`, `gal`; flow: `L/min`, `gpm`
- current `A`, voltage `V`, power `W`, `kW`, apparent power `VA`, `kVA`
- pressure: `Pa`, `kPa`, `bar`, `psi`; temperature: `K`, `degC`, `degF`; angle `deg`; mass: `kg`, `lb`

## Sealed kinds

A kind with `sealed = true` (today cameras, alarms, safes, locks, containers and items) may exist only inside a sealed bundle. A plain file that holds one is an error, `make
new` refuses it, and a plain element cannot refer to one (a sealed element may refer to plain ones). What goes in a sealed bundle is the owners' step: say
what is needed and let them run `make unlock` and `make seal` (see [owners-guide.md](owners-guide.md)).

## Free keys

A key starting with `x-` is allowed anywhere for notes the schema does not model (`x-supplier: ...`). It is not typed, but it
is scanned for sealed words, and it is never a place for a private fact. Any other undeclared key is an error. Declared field
names that sound private (`code`, `key`, `address`, `pin`, `coordinates`, see `policy.toml [spec] sealed_fields`) are
refused: name the field for what it is (`lock_ref`, `faces`, `mount_height`, `at`).
