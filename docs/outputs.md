# Outputs

What the tools make of the spec of a house ([spec-format.md](spec-format.md)): drawings, models, tables.

| Command | Gives |
| --- | --- |
| `make export` | the whole plain spec as JSON on stdout |
| `make quantities TABLE=rooms` | one CSV table on stdout ([which](#quantities)) |
| `.venv/bin/python -m tools.house unmeasured --house <id>` | [what nobody has measured yet](#unmeasured), on stdout |
| `make plan [LEVEL=lv-1]` | one level as an SVG floor plan on stdout |
| `make dxf [LEVEL=lv-1]` | the same level as a CAD drawing (DXF) on stdout |
| `make gltf [OUT=file.glb]` | a 3D model, in `build/` when `OUT` is left out |
| `make ifc [OUT=file.ifc]` | a building model for architects' programs, likewise |
| `.venv/bin/python -m tools.house frame --house <id>` | the posts, beams and braces as a [frame](#frame) to work out forces with |
| `.venv/bin/python -m tools.house study --house <id> --study <name>` | how states compare under assumed loads, in words: a [study](spec-studies.md) |
| `.venv/bin/python -m tools.house wind --house <id> --speed "50 m/s" --terrain sea` | what a study makes of a [wind](#wind) on a house on posts |

They have this in common:

- Each takes `HOUSE=<id>` and `STATE=<id>`, a [future state](spec-states.md), and refuses a spec that fails its checks. Those without a
  `make` target take `--house` and `--state` (a study names its states itself). `LEVEL` may be left out when there is one level.
- To keep what goes to stdout: `mkdir -p build && make plan HOUSE=example > build/plan.svg`. Git ignores `build/`.
- Sealed kinds and the inventory never appear, and nothing unmeasured is invented.
- The same spec gives the same bytes, with no date or path in them, so a diff shows only real changes.
- `OUT` has the suffix shown and replaces only a file of its own format. It is never written through a link, and in the checkout
  only under `build/`.

## Export

`elements` lists the plain elements by kind, each size as `{"text", "si", "unit"}`: as written, and in SI (angles in degrees, flow
in m3/s). `derived` holds the [derived values](#derived-values) by element id, each `{"si", "unit"}`; a ratio has the unit `"1"`.

## Derived values

They are shown, never enforced; a state that needs one to hold says so in its [checks](spec-states.md#checks-of-a-state). `make show`
gives those of its element, a length or an area also in feet when a size of that element is written in feet or inches:
`derived: area 12 m2 (129.2 ft2)`.

| Of a | Derived |
| --- | --- |
| room with an `outline` | `area`, less its holes; `volume`, when it has [ceilings](spec-shell.md#ceilings) |
| wall with a `path` | `length`, along its arcs |
| door that says how it hangs | `opens` ([doors](spec-format.md#doors)) |
| stair | `rise`, `going` ([stairs](spec-shell.md#stairs)) |
| roof | `pitch`, `ridge`, `area` ([roofs](spec-shell.md#roofs)) |
| slab with an `outline` | `area`, less its holes, and with a `thickness` its `volume` ([slabs](spec-shell.md#slabs)) |
| post | `length`, `free` ([supports](spec-supports.md)) |
| beam with a `path` | `length`, `clear_span`, `overhang` |
| brace with a `path` and `heights` | `length`, `angle`, `clear_height` |
| ceiling | `pitch`, `lowest`, `highest`, `area` ([ceilings](spec-shell.md#ceilings)) |
| pipe with a `length` and a `fall` | `slope` ([water](spec-water.md)) |
| circuit or panel | `load`, `capacity`, `utilisation` ([panels](spec-panels.md)) |

## Quantities

Rows are sorted by id, `materials` by material, thickness and status. A header names the unit of its column. Each cell is worked
out exactly and rounded once, to three decimals, so a product of two rounded cells may differ in the last digits. A cell is empty
where the spec does not say. `status` is the one in force ([what goes and what comes](spec-format.md#what-goes-and-what-comes)).

- `rooms`: the floor area is that of the outline less its holes, else the stated `area`; the perimeter is that of the outline.
  `volume_m3` is up to the height, or under the room's ceilings: empty when one of them is not measured, or more than a tenth of
  the floor has neither.
- `walls`: `rooms` are those it `bounds`. Areas are of one face, measured on the centreline and up to the roof that the wall rises
  to; corners are not adjusted, and the real faces of a curved wall are a little longer and shorter. An opening to be demolished cuts nothing from a wall that stays, so
  the patch that closes it counts as that wall, and a new one cuts it. A wall that is itself to be demolished has the openings it
  has until then.
- `openings`: `height_m` is head less sill.
- `materials`: one row per material, thickness and status of the wall or slab, so what to buy (`new`), what is there and what is
  stripped out (`demolish`) stay apart. Each layer counts the net area of its wall or slab, so drywall on both sides counts twice,
  with no allowance for waste. `elements` lists the walls and slabs in a total, `elements_without_area` those left out for want of a
  `path`, an `outline` or a measured roof to rise to.
- `roofs`: the derived `pitch`, `ridge` and `area` beside the sizes as written. One roofing square is 100 ft2, or 9.29 m2.
- `slabs`: area and volume are less the holes. A cubic yard of concrete is 0.765 m3.
- `ceilings`: the derived figures; where a soffit lies under another ceiling, both areas count.
- `posts` and `beams`: `on` lists what carries them; `clear_span_m` and `overhang_m` are the longest. Joists written as a row are one
  line, its `length_m` that of one joist and `total_length_m` that of all.
- `braces`: `ties` lists what they are fastened to; `clear_height_m` is the room under the middle ([from where](spec-supports.md)).

Text that a spreadsheet could run as a formula (it starts with `=`, `+`, `-` or `@`, full-width ones too, a tab or a line break)
gets a `'` in front, and a line break becomes a space.

## Unmeasured

The list to take along on a visit, from `.venv/bin/python -m tools.house unmeasured --house <id>`: a line for each element that
lacks a size, with where it is and the fields, room by room and wall by wall. When nothing is missing it says so, on stderr. It
knows only what is written: a window that nobody wrote down is not on the list.

```text
lv-1/post-porch-1	width, depth, ground
lv-1/rm-den	height
lv-1/rm-den/fur-table	height (measured)
lv-1/wall-n-01/op-n-window-2	sill
```

- These are the fields without which the drawings, models and tables leave the element out or stop short: a window without a `sill`
  starts at the floor. For the `pitch` of a roof or a ceiling, the height at its highest does as well, and for a post's `on` its
  `base`.
- [measuring-supports.md](measuring-supports.md) says how to read off posts, beams and braces.
- `(measured)`: a measurement of the element or its `product` has it (`make refs ID=<id>` of either names it). Do not measure it again
  but write it into the element. An `estimate` does not count.
  A reading is of the house as it is: do not write it into what a future state changes.
- Left out is what may rightly be absent (`overhang`, `layers`, the `top` of a slab other than a footing, the `base` of a piece), what
  the `product` of a piece gives, `material` and the `base` of a pile, which no tape tells, what is `new` and so not there to be
  measured, and what has no position on the plan, such as pipes and panels.
- A line stays for a door that hangs on no hinge, a room without a ceiling and a yard: the spec has no word for them.

## Floor plans

Rooms with their names, walls, openings (door, window and passage look different), stairs, furniture and a scale bar; x runs
right and y down the page. Not for construction. An opening at the end of a wall is drawn up to the face of the wall there. A
door that says how it hangs is open at 90 degrees with the quarter circle its leaf passes over. A stair shows every riser, on
both levels it joins, and an arrow the way one walks, with "up" or "down". Holes show the page. A piece of unknown size is a
marker. Roofs, slabs, ceilings, posts, beams and braces are left out.

A name is kept on its piece: turned a quarter or drawn a little smaller when that makes it fit, else left out (the shape and its
id stay). A room always keeps its name, clear of stairs and furniture where it can be. Under it is the area of its outline less
the holes, in ft2 when that is written in feet or inches, else in m2; it is left out where it would be too small to read or run over a
piece, and of a room to be demolished.

A level that holds anything `new` or to be demolished shows it, with a legend:

- `new` is green, a wall or a piece of furniture light inside, and furniture and stairs with a thick outline, to stand out in grey
  too.
- `demolish` is a dashed red outline, not filled, drawn over what takes its place, its name struck through (that of a piece is
  left out where another lies). The stretch of a standing wall that an opening gives back is grey, and a stair has no arrow.

## CAD drawing

The same level in ASCII DXF release 12, the version most CAD programs open, at full size: 1 unit is 1 mm. Release 12 has no field
for the unit, so when a program asks on import, answer millimetres. y runs up, so the drawing looks like the plan and a point
`[x, y]` of the spec is at `(x, -y)`.

- `WALLS`: the outline of each solid stretch of a wall, cut at its openings, with true arcs. Outlines overlap where two walls
  meet, as on the plan. One can cross itself at a bend sharper than 90 degrees, by a curve, at a short return or post, or where
  the wall passes closer to itself than its thickness; all of the wall is still inside it.
- `DOORS`: one line in the gap, and the open leaf with its quarter circle. `WINDOWS`: three lines in the gap. `PASSAGES`: two
  dashed ones.
- `STAIRS`: the outline, a line at every riser and the arrow. `FURNITURE`: footprints; a point when the size is unknown.
- `ROOMS`: outlines and holes as written, usually along the middle of the walls. `TEXT`: the names, each room with its net area, in the units of the plan;
  that of a piece only where it is to be demolished and would run over one that stays.
- `IDS`: the id beside each element. The layer is off and frozen; thaw it and switch it on in the layer list.
- `NEW` (dark green) and `DEMOLISH` (dashed red) hold all of what is new or to be demolished instead of the layers above; only the
  ids stay on `IDS`. With `DEMOLISH` off the drawing is the house as it will be; with `NEW` off it shows what goes, but a new
  opening still leaves its gap. A layer that would be empty is not in the file, and a line under the drawing names those that are.

A text has at most 255 characters, and one outside Unicode's basic plane (an emoji) becomes `?`.

## 3D model

One self-contained glTF 2.0 binary, `build/<house>[_<state>].glb`. Units are metres, Y up, and plan (x, y, height) is (x, height,
y). It is the house as it will stand.

- One node per element, named by its id, so a script can swap in a better model; `extras.kind` is its kind. A level, at its
  `elevation`, holds its rooms (the floor, a face of no thickness, open at the holes), slabs, walls, openings, stairs (origin at
  the first riser), roofs, ceilings and furniture (origin at the centre of the footprint at the underside, front toward +Z).
- An opening has no mesh. Its node is the middle of the sill, +X along the wall; `hinge` and `swing` are in `extras`: `start` is
  its -X end, `left` its -Z side.
- Furniture is a few boxes: a desk or table is a top and legs, shelving is uprights and `shelves` boards (top and bottom when left
  out). With `outline` or `shape: round`, only desks, tables and lamps have parts and the rest is the shape filled.
- A stair is a solid block one riser high for each tread and landing, nothing below them, and the top one lies a riser below the
  upper floor.
- A roof is one node with the material `roof`, a solid or more per plane, cut plumb at its edge; without a `thickness`
  it is a face seen from above only. To look inside, hide the nodes whose `extras.kind` is `roofs`.
- A slab has the material `slab`; without an `outline` or a `thickness` it has no mesh. It is whole, and what is in its way stops
  at its faces: the walls of every level of its building, a stair that comes up where it has no hole, and a second slab that runs into it. The
  floor of a room lies half a millimetre higher on a level where the top of a slab or a wall is level with it, so that the two do
  not flicker. To look into a storey under another, hide what has the material `slab`.
- A post, a beam or a brace has the material `support`, a row of joists is one mesh, and one without all its sizes has none. A
  footing gives way to another slab in its place; posts, beams and braces give way to nothing. A brace has its ends cut square.
- A ceiling is a solid with the material of the walls, or without a `thickness` a face seen from below only, so that a viewer from
  above looks into the room. It is drawn a millimetre low, out of the face of a floor or a roof at the same height. To
  look inside, hide those of `extras.kind` `ceilings` too.
- Without a height a piece is its footprint; without a width and depth, or a known height underneath, an empty node, as is an
  opening on a wall without a `path`. `extras.unmeasured` lists what is missing: with `position` or `base` in it the node sits at
  the level's origin or floor only for want of a place.
- What is marked `demolish`, or is part of something that is, keeps its node so that its id is still found, but has no mesh and
  cuts nothing. `extras.status` is `new` or `demolish` on such nodes and on no others: a script that puts its own window at each
  opening must skip the ones to be demolished.
- Where walls of one level meet, the ground they share is in one of them only, so that no two faces lie on each other: at a T the
  end usually stops at the face of the other wall, at a corner one runs through, and where neither can, one straight cut parts
  them. Together they fill what they would each fill whole; a wall wholly inside others has no mesh.
- A wall with `up_to` ends in the underside of its roof. While the roof is not measured enough for that, `extras.unmeasured` lists
  `up_to` and the wall ends at its `height`. A roof without a `thickness` is drawn a millimetre off the walls that end in it.
- Names, notes and other free text are left out.

## Building model

An IFC4 file (ISO 16739-1:2018), `build/<house>[_<state>].ifc`, for programs that work with walls and rooms rather than meshes
(Revit, ArchiCAD, FreeCAD, Bonsai). Units are metres, z up, and a plan point `[x, y]` is at `(x, -y)`.

- The building, its levels and rooms carry their id as `Name` and their name as `LongName`; everything else has its id as `Tag`.
  GlobalIds derive from the house's `uuid` and the id, so they stay the same in every file and state; a state is the project's
  `Phase`.
- A wall is its plan outline pulled up, with true arcs, its sizes and its `layers` as a material set (the spec does not say which
  side comes first). Where one outline would be wrong (a very sharp bend, a stretch too short for its corners, an arc tighter than
  half the wall) it is blocks as in the 3D model. A corner within 2.5 mm of a straight line is left out. Walls that meet overlap here, each with its whole outline.
- A wall with `up_to` is that outline cut off along the underside of its roof. Where the roof is not over all of it, or lower than its
  `height`, it is the outline up to `height` with blocks on top. It has a `Height` only when it is as high all along.
- Each opening is a void in its wall, filled by a door or a window with its rough size as overall size; a passage stays a void. A
  door and a window have no shape of their own, because their frame and leaf are not measured. `hinge` and `swing` give the way a
  door opens. A void has its full width even so near a bend that the wall beyond the bend is in the way; the 3D model
  leaves that wall whole. Where two openings touch in a curved wall, a program may fail to cut them: leave a mm between them.
- A room is a solid as high as its `height`, or its outline without one, with its net floor area. Under ceilings it goes up to
  them and has its volume, and a `Height` only when it is as high all over; while one of them is not measured it is its outline.
  A ceiling is a covering of its room, a solid or without a `thickness` a sheet, with its area. A stair is its flights and
  landings, a roof the solid of the 3D model with its area, furniture its few boxes.
- A slab is its outline less its holes, as thick as it is (a `BASESLAB` when its form is `ground`, an `IfcFooting` when it is
  `footing`), or that outline alone without a `thickness`, with its area, volume and `layers`. Walls that run into it overlap it
  here.
- A post is an `IfcColumn`, or an `IfcPile` when its form is `pile`, and a beam an `IfcBeam`, a row of joists as one
  (`JOIST`), with its length, volume and material. A brace is an `IfcMember` (`BRACE`) with the same.
- `Status`, in the standard property set of an element, or in a set `House_Common` for a building, level or room, is the status in
  force; a void and the parts of a stair have it too. What is to be demolished is there with its shape, and still cuts its wall:
  filter on `Status`. Hiding an old window leaves its hole; delete the void to close it.
- Left out: coordinates, address and north of the site, notes, products, zones, and circuits, panels, pipes, valves, devices and
  equipment.

## Frame

The posts, beams and braces as straight members between nodes, for a program that works out forces, such as OpenSees or PyNite. It
is a start for comparing ways to brace a house, each written as a future state. It is no result and proves nothing: it holds no
strength or stiffness of the wood, no soil, no loads and no fastenings, because the spec does not. Whoever solves it has to assume or
measure them, and should say which. What comes out is something to discuss with a structural engineer, not a reason to take a brace away.

Units are metres, z up, and a plan point `[x, y]` is at `(x, -y)`, as in the building model. It is the house as it will stand; what
goes is only named, in `demolish`. Every piece keeps its real axis and nodes of its own. Where a beam lies over a post the two axes do
not meet, and a joint says how far they are apart.

- `nodes`: the ends of each piece, where it meets another, and where a post comes out of the ground. No node belongs to two pieces, even
  at one place: two beams that end over one post are each joined to the post, and not to each other. Two buildings may be drawn in frames
  of their own, so each node names its `building`.
- `members`: the stretches between nodes. Those with the same `of` and `line` are one unbroken piece; a row of joists has a `line` for
  each. The `width` of a `section` lies along `across`, its `depth` square to that and to the length: of a beam that is its height, of
  a post the side that `depth` gives in the spec. `pulls_only` is a rod or a cable, which gives way when pushed.
- `joints`: only what the spec links, by `on` or `ties`. `node` on `of` meets `to_node` on `to`, and `offset` leads from the second to
  the first, all 0 where the axes meet. `how` is `rests` for a part that lies over its support and only pushes on it; `beside` for one
  that reaches below the top of it, such as a girder bolted to the side of a pile or a joist in a hanger, and falls without its
  fastening; `tied` for a brace, which pushes and pulls; and null while a height is not known. `fastening` is null: nobody wrote it. A
  `gap` is there when the two do not touch: how far `of` is above `to`, or below it when negative.
- A beam meets what it is on where the two axes pass nearest, or, lying along it for more than about 0.75 m, once for each half metre,
  at most 20 times. A post stands on every beam of a row that is under it. A brace meets a post, a brace or a beam in the same way as a
  beam does, so that its end may stick out past the joint, and of a row every beam within 15 cm. It meets a slab with the end that is
  nearer in height.
- `supports`: where the frame ends, on a slab or a wall (`on`, and its `form`), in the ground (`pile`), or on something the spec does
  not name (both null, and `how` too, as for a pile). `how`, `fastening` and `gap` are as for a joint. `above` is how far the node is
  above the top of what it is on; `carried_by` says what that is on in its turn, and with anything in it, it is no fixed point. Of a
  post also the height of the `ground` beside it, its `base`, and how much of it is `in_ground`. A pile whose `base` nobody knows begins
  at the ground.
- `load_paths`: each slab, wall and roof with what it is `on`, and the `form` of a slab or a roof. They are no members, so what a floor
  or a wall does to hold the house together is not in the model; this only says where their weight comes down, as far as the spec does.
- `missing`: the fields that nobody measured, by element. One with a `link` is an `on` or a `ties` that has no place in the model,
  because one of the two has none; one with a `line` is a beam of a row that rests on nothing. `left_out` lists the elements that are
  not in it for want of a place.
- `doubts`: in words, what may not be held up: beams that rest on fewer than two places, a post that nothing carries, a brace tied at one
  end only. A model with anything in `missing`, `left_out` or `doubts` is not complete.
- `touches_without_a_link`: each post or beam right under a beam to which no `on` links it, not even through others, with all such beams.
  Its top is within 5 cm of the underside, and it is under the beam by more than 1 cm on the plan. There is no joint there, so that it
  carries nothing of the beam: most likely a link was forgotten.

To solve it: give each material a stiffness, and each `joint` a stiff link from `to_node` to `node`, with a hinge or a spring at the end
that stands for the fastening; where the `offset` is 0, tie the two nodes to each other. Hold the frame at the `supports`; for a pile
also let the soil along it give. Then add the loads. Solve it for a range of what is not known, not once, and with a second program too.
A [study](spec-studies.md) does all this, except that the soil along a pile does not give: it holds the pile as if cast in, at a depth that
the study assumes.

## Wind

What a [study](spec-studies.md#wind) with a `wind` in it works out for a house on posts or piles, printed to check it by: for each of the
four ways square to it the sideways force, the lift and the tipping of the whole house, then each outer wall, roof, raised floor, post and
brace with its force, its coefficient and the table that this comes from. An estimate to discuss with a structural engineer, never proof
that a support is safe.

```text
.venv/bin/python -m tools.house wind --house example --speed "45 m/s" "60 m/s" --terrain sea
```

- `--speed` is one 3 second gust 10 m above open flat ground, or the lowest and the highest; `--terrain` is what the wind comes over:
  `sea`, `open` or `suburban`. `--state` is a future state. None of it is a compass bearing, a place or a height of the site.
- Ways are named by where the wind blows to on the plan: 0 deg to the right, 90 deg down the page. They are square to the longest outer
  wall, and heights count from the lowest `ground` beside a post. In a study both are those of its first state, here those of the house as
  built, so that states differ by their wind alone. The tipping is about the middle of the outer walls, above 0 when it lifts the side
  that the wind comes from.
- Along a diagonal a study takes 0.75 of what the two ways beside it have sideways, and the lift of the one that lifts more. That is not
  printed.
- A range goes over the speeds and the coefficients, with those that a study takes together (`wind_sideways` and `wind_lift`) taken
  together here too. A wall along the wind gets no force and no line.
- A raised floor is open below where beams carry it to posts with the `ground` beside them and no room of a lower level is under it. One
  on walls or on another floor is inside. Clear of the ground by less than a third of the height of the house, its numbers shrink in
  proportion, down to 0 on the ground.
- `INCOMPLETE` names what has no figures, or too few, and why: a roof steeper than 30 deg or without its `eaves`, one that reaches more
  than 1 m past the rooms under it, as over a porch, or covers a part of a room only, a gable end above the `height` of a wall that has no
  `up_to`, a side or two without a wall, by the walls that face each other and by how wide the rooms of the level are, a house without a roof, a floor with a room under a part of it, a post without
  a `ground`. An open deck is no lack: its posts and braces count, its boards do not.

Where each number comes from, what it simplifies and what it does not cover: [study-methods.md](study-methods.md#wind).
