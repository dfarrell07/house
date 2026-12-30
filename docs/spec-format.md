# Spec format

The spec of a house is plain YAML under `houses/<id>/spec/`, checked against the closed schema in
[`schemas/kinds.toml`](../schemas/kinds.toml). That file is the list of all kinds and fields, which of them are required and their
bounds; this page and those it links to say what they mean. The fictional house in `fixtures/example` shows most of them: add
`HOUSE=example` to try a command on it. The reasons for the format are in [foundation.md](foundation.md) section 5.

This page holds what is true of every kind, and all of rooms, walls, openings and furniture. The rest has pages of its own, each to be
read when you write that:

- [spec-shell.md](spec-shell.md): stairs, roofs, slabs and ceilings
- [spec-supports.md](spec-supports.md): posts, beams and braces, what rests on what, and ways to make it stronger
- [spec-panels.md](spec-panels.md): breaker panels and circuits, and what to turn off
- [spec-water.md](spec-water.md): pipes, valves, drains, vents and gas
- [spec-states.md](spec-states.md): plans for later, as changes to the spec
- [spec-studies.md](spec-studies.md): how states compare under assumed loads
- [spec-inventory.md](spec-inventory.md): what is stored where

What the tools make of a spec, from drawings and models to tables, is in [outputs.md](outputs.md).

## A first house

This is a whole house of one room, in one file. Each kind names one above it: a level its building, a room its level, a wall its level
and the rooms it `bounds`, an opening its wall, furniture its room.

```yaml
schema_version: 1
buildings:
  - {id: bld-main, name: House}
levels:
  - {id: lv-1, building: bld-main, name: Ground floor, elevation: 0 m, order: 1}
rooms:
  - id: rm-kitchen
    level: lv-1
    name: Kitchen
    height: 8 ft
    outline: [[0 m, 0 m], [4 m, 0 m], [4 m, 3 m], [0 m, 3 m]]   # corners: x to the right, y down the page
walls:
  - {id: wall-n, level: lv-1, bounds: [rm-kitchen], thickness: 140 mm, height: 8 ft, path: [[0 m, 0 m], [4 m, 0 m]]}   # its middle line
  - {id: wall-e, level: lv-1, bounds: [rm-kitchen], thickness: 140 mm, height: 8 ft, path: [[4 m, 0 m], [4 m, 3 m]]}
  - {id: wall-s, level: lv-1, bounds: [rm-kitchen], thickness: 140 mm, height: 8 ft, path: [[4 m, 3 m], [0 m, 3 m]]}
  - {id: wall-w, level: lv-1, bounds: [rm-kitchen], thickness: 140 mm, height: 8 ft, path: [[0 m, 3 m], [0 m, 0 m]]}
openings:
  - {id: op-window, wall: wall-n, form: window, offset: 1 m, width: 1.2 m, sill: 0.9 m, head: 2.1 m}   # from the start of its path
  - {id: op-door, wall: wall-s, form: door, offset: 0.5 m, width: 0.9 m, head: 2.1 m, hinge: start, swing: right}
furnishings:
  - {id: fur-table, room: rm-kitchen, form: table, at: [2 m, 1.5 m], width: 1.4 m, depth: 0.8 m, height: 75 cm}
```

To try it, copy this repository to a temporary folder. There, delete all in `fixtures/example` but `house.yml`, and put this in
`fixtures/example/spec/house.yml`. `make check` says what is wrong with it, and `mkdir -p build && make plan HOUSE=example >
build/plan.svg` draws it. Every command works on it so, and nothing of it gets into a commit here. A real house starts with
[`make new-house`](#a-new-house).

## Recipe

1. See what exists: `make list [KIND=rooms]`, `make show ID=rm-kitchen`, and `make refs ID=lv-1` for what refers to an id.
   A word that is no id, as in `make show ID=fridge`, gives the ids that hold it or whose name does.
2. `make new KIND=rooms ID=rm-den` appends a stub to the file that already holds that kind, else to `spec/<kind>.yml`. Its
   required fields hold `TODO`, which `make check` refuses until each is filled in.
3. Fill in real values with their units. A missing size: ask the owner, never estimate; leave the field out and say so.
   `.venv/bin/python -m tools.house unmeasured --house <id>` lists what was left out.
4. `make gate`. An error names the file, line and element, and the closest valid name of a misspelled field.

Every YAML file under `spec/` is read. It starts with `schema_version: 1` and may hold several kinds, each a list of elements.
Besides `spec/` the folder of a house holds `house.yml`, `retired.yml`, its [states](spec-states.md) and [studies](spec-studies.md),
and what is `sealed/`. `make check` refuses any other file there, such as notes in Markdown, since no check reads it: what is to be said
of an element goes in its `notes`.
With one real house `HOUSE` may be left out; with two the spec commands need `HOUSE=<id>`.

## Ids

`<prefix>-<slug>`, in lowercase letters, digits and hyphens, unique in the house: `rm-kitchen`, `wall-n-01`, `cir-07`. The prefix
belongs to the kind. An id is never renamed and never used again; text that may change goes in `name`. Never put a street, a place
name or a security device in an id: ids are public even when the element is sealed. `make check` prints a `WARN` line, and refuses
nothing, for an id that names a security device (`dev-alarm`), and for a text that looks like an address, coordinates or a code.
It knows a few shapes only, so no warning does not mean that a text is safe.

To remove an element for good, delete it and list its id in `houses/<id>/retired.yml`. A live element with a retired id is an
error.

```yaml
schema_version: 1
retired:
  - id: dev-oven
    on: 2027-03-01   # optional, a date
    by: cs-kitchen   # optional, for example the change set that removed it
```

## Units

A size is text, `<number> <unit>`, of the dimension its field has: `height: 8 ft`, `breaker: 20 A`, `diameter: 1 1/2 in`. It has one
unit, and only feet and inches go together, as a tape reads them: `6 ft 8 in`, `12 ft 3 1/2 in` (`6'8"`, `6ft 8in` and `1 m 20 cm`
are refused). A decimal has a point (`2.4 m`), and a size at most 24 characters. It stays as written and is converted exactly. A
negative value is refused unless the schema allows one; a minus counts for the whole, so `-1 ft 6 in` is `-18 in`. The units are
`mm`, `cm`, `m`, `in` and `ft`; `m2` and `ft2`; `deg`; `A`; `V`; `W` and `kW`; `L/min` and `gpm`. A [study](spec-studies.md) has
units of its own too.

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

## Furniture

`at` is the centre of the footprint and `rotation` turns it clockwise as drawn, 0 to 360 deg. At 0 the width runs along x and the
front faces the bottom of the page: the user's side of a desk, the seat side of a chair, the foot of a bed, else the side away
from the wall.

- `width`, `depth` and `height` are the piece's own (your tape), else those of its `product`; where both say, they agree within 1
  cm.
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
- Under [ceilings](spec-shell.md#ceilings) its top is held against those over its footprint, less 5 cm all round: an appliance,
  cabinet, desk, shelving, table or wardrobe against the lowest height there, any other form, such as a bed with its headboard at
  the high end, against the highest. So is every piece 10 cm deep or less. A built-in cut to the slope is `form: other`.
- A piece to be demolished may also be left behind by a new outline, hole or height of its room.

A real house says only what `furnishing_detail` allows (`policy.toml`; [owner-decisions.md](owner-decisions.md) 6). Until it is
`full` that is form, size and position: no `name`, `notes`, `finish`, `product`, `device`, `x-` key or product record; ids
`fur-<form>` or `fur-<form>-<number>`; and for a measurement or media record about a piece no `name`, `notes` or `x-` key either,
and an id such as `ms-1` or `med-1`. Only those records are read: comments and the `intent` and `rationale` of a change set are
yours to keep plain.

## Kinds

Every element also takes `name` (text to show), `status` and `notes`. A text with a number sign needs quotes (`'Bedroom #2'`), else
the rest is a comment; a comment has a space after its `#`. A field that points at another element holds its id, which must exist; a
field with `many = true` holds a list. Add a kind or field to `schemas/kinds.toml` first, with its tests; never invent a key.

| Kind | Prefix | What it is |
| --- | --- | --- |
| `buildings` | `bld` | what the levels belong to |
| `levels` | `lv` | a floor at its `elevation`; `order` counts the levels of a building upward |
| [`rooms`](#rooms) | `rm` | a floor area and its `height` |
| [`walls`](#walls) | `wall` | a centreline with a `thickness` and a `height` |
| [`openings`](#openings) | `op` | a [door](#doors), window or passage in a wall |
| [`stairs`](spec-shell.md#stairs) | `st` | a stair from one level to a higher one |
| [`roofs`](spec-shell.md#roofs) | `roof` | the planes over one simple shape |
| [`slabs`](spec-shell.md#slabs) | `slab` | the flat structure of a floor |
| [`posts`](spec-supports.md) | `post` | what stands upright and carries: a post, a pier, a pile |
| [`beams`](spec-supports.md) | `beam` | what lies between supports and carries: a beam, a girder, a row of joists |
| [`braces`](spec-supports.md) | `brace` | what ties posts, beams or walls at a slant: a diagonal, a knee brace, a rod or cable |
| [`ceilings`](spec-shell.md#ceilings) | `ceil` | what hangs over a room, flat or sloped |
| [`furnishings`](#furniture) | `fur` | what stands in a room |
| [`products`](#furniture) | `pd` | an exact model whose published size was looked up |
| `zones` | `zn` | rooms that belong together for a `purpose`: heating, fire, a Home Assistant area (`ha_area`), a work area |
| [`panels`](spec-panels.md) | `pnl` | a breaker panel |
| [`circuits`](spec-panels.md) | `cir` | what one `breaker` of a panel protects |
| [`devices`](spec-panels.md#an-appliance) | `dev` | what draws power: its `load` and `circuit`; [water](spec-water.md) or gas too, if it has a `supply` or `drain` |
| [`equipment`](spec-water.md) | `eq` | what water or gas runs through: its `flow`, `supply` and `drain` |
| [`pipes`](spec-water.md) | `pipe` | a stretch of pipe with one kind of water, or with gas or air |
| [`valves`](spec-water.md) | `vlv` | what shuts a pipe off |
| [`systems`](#systems) | `sys` | what serves one purpose |
| [`media`](#evidence-and-measurements) | `med` | the fingerprint of a photo, scan or document |
| [`measurements`](#evidence-and-measurements) | `ms` | a reading of one size |
| `cameras`, `alarms`, `safes`, `locks` | `cam`, `alm`, `sf`, `lck` | [sealed](#sealed-kinds): what guards the house |
| [`containers`, `items`](spec-inventory.md) | `box`, `it` | [sealed](#sealed-kinds): what is stored where |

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
it stays, name the fridge's new circuit, or leave `circuit` out until there is one. In `schemas/kinds.toml` such a field has
`hangs = true`.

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
  `evidence` (media ids). All readings of the newest date must agree with the adopted value (of furniture, that of its `product`
  when it has none of its own) within their `tol`: else correct the element, or measure again.
- `tol` is how far off the reading may be: of 100 such readings, each measured anew, about 95 would lie within `tol` of the true size.
  It is not the finest mark on the tape, and a worn, tapered or rough piece needs a wider one. Repeats do not show an error that all of
  them share, such as the scale of a scan: hold one length against a tape, and widen every `tol` in proportion to its length.
- `method` is `tape`, `laser` (a laser meter), `caliper`, `level` (a height read from a level line), `photo` (worked out from a photo),
  `scan` (a phone or a scanner), `plan` (a drawing), `label` (what is printed on the thing) or `estimate`. A photo or a scan is for
  lengths and heights, [not for how thick a thing is](measuring-supports.md#with-a-scanner-or-a-drone).
- A height such as the `top` or the `ground` of a post is one size and takes readings. A place (`at`, `path`, `outline`) and the `heights`
  of a brace are several numbers and take none yet: say in `notes` how well they are known.
- Only `make check` uses `tol` yet: a [study](spec-studies.md) takes every size, place and height in the spec as exact.

## Free keys

A key that starts with `x-` is allowed in any element and in `house.yml`, for what the schema does not model (`x-supplier: ...`). It
is not typed, only scanned for sealed words, so it is no place for a private fact. Any other undeclared key is an error. A key made of
a sealed word (`code`, `key`, `address`, `pin`: the list is `sealed_fields` in `policy.toml`), in its singular or its plural, also as in
`x-gateCode` or `x-code2`, is refused, free or declared: name the field for what it is (`lock_ref`, `faces`, `mount_height`, `at`).

## Sealed kinds

A kind with `sealed = true` exists only inside a sealed bundle: a plain file may not hold one, `make new` refuses it, and a plain
element may not refer to one. A sealed element may refer to plain ones. Sealing is the owners' step: say what is needed and let
them run `make unlock` and `make seal` ([owners-guide.md](owners-guide.md)).

## A new house

`make new-house ID=<label> [NAME="Plain words"]` writes `houses/<id>/` with a `house.yml` that has a fresh uuid, a `retired.yml`
and an empty `spec/rooms.yml`: no data and no keys. Until the owners decide what of a real house may be plain
([owner-decisions.md](owner-decisions.md) 1), `make check` refuses anything more in its plain files, whether git tracks them yet or
not. The id is a working label, never an address. Besides `schema_version`, `id`
and `uuid` a `house.yml` holds only a `name`, one to three words of letters, which may be left out, and [free keys](#free-keys).
The owners then add the sealed bundles ([keys-runbook.md](keys-runbook.md)). The key commands (`seal`, `unlock`, `approve`, ...) call
a house `UNIT=<id>`.
