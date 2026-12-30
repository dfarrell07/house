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
| `.venv/bin/python -m tools.house study --house <id> --study <name>` | how states compare under assumed loads: a [study](spec-studies.md) |
| `.venv/bin/python -m tools.house wind --house <id> --speed "50 m/s" --terrain sea` | what a study makes of a [wind](#wind) on a house on posts |

They have this in common:

- Each takes `HOUSE=<id>` and `STATE=<id>`, a [future state](spec-states.md) (`frame` has no `make` target yet: it
  takes `--house` and `--state`; a study names its states itself), and refuses a spec that fails its checks. `LEVEL` may be left out
  when there is one level.
- To keep what goes to stdout: `mkdir -p build && make plan HOUSE=example > build/plan.svg`. Git ignores `build/`.
- Sealed kinds and the inventory never appear, and nothing unmeasured is invented.
- The same spec gives the same bytes, with no date or path in them, so a diff shows only real changes.
- `OUT` has the suffix shown and replaces only a file of its own format. It is never written through a link, and in the checkout
  only under `build/`.

## Export

`elements` lists the plain elements by kind, each size as `{"text", "si", "unit"}`: as written, and in SI (angles in degrees, flow
in m3/s). `derived` holds the [derived values](#derived-values) by element id, each `{"si", "unit"}`; a ratio has the unit `"1"`.
`si` is null for a number beyond float range.

## Derived values

They are shown, never enforced; a state that needs one to hold says so in its [checks](spec-states.md#checks-of-a-state).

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
lacks a size, with where it is and the fields, room by room and wall by wall. Nothing is printed when all is there.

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
id stay). A room always keeps its name, clear of stairs and furniture where it can be.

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
- `ROOMS`: outlines and holes as written, usually along the middle of the walls. `TEXT`: the names, each room with its net area;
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
  out). With `outline` or `shape: round`, only desks, tables and lamps have parts and the rest is the shape filled. `hand` is not
  modelled.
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
  half the wall) it is blocks as in the 3D model. Walls that meet overlap here, each with its whole outline.
- A wall with `up_to` is that outline cut off along the underside of its roof. Where the roof is not over all of it, or lower than its
  `height`, it is the outline up to `height` with blocks on top. It has a `Height` only when it is as high all along.
- Each opening is a void in its wall, filled by a door or a window with its rough size as overall size; a passage stays a void. A
  door and a window have no shape of their own, because their frame and leaf are not measured. `hinge` and `swing` give the way a
  door opens. A void has its full width even so near a bend that the wall beyond the bend is in the way; the other outputs leave
  that wall whole.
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

To solve it: give each material a stiffness, and each `joint` a stiff link from `to_node` to `node`, with a hinge or a spring at the end
that stands for the fastening; where the `offset` is 0, tie the two nodes to each other. Hold the frame at the `supports`; for a pile
also let the soil along it give. Then add the loads. Solve it for a range of what is not known, not once, and with a second program too.
A [study](spec-studies.md) does all this, except that the soil along a pile does not give: it holds the pile as if cast in, at a depth that
the study assumes.

## Wind

What a [study](spec-studies.md#wind) with a `wind` in it works out for a house on posts or piles, printed to check it by: for each of the
four ways the sideways force, the lift and the tipping of the whole house, then each outer wall, roof, raised floor, post and brace with
its force, its coefficient and the table that this comes from. An estimate to discuss with a structural engineer, never proof that a
support is safe.

```text
.venv/bin/python -m tools.house wind --house example --speed "45 m/s" "60 m/s" --terrain sea
```

- `--speed` is one 3 second gust 10 m above open flat ground, or the lowest and the highest; `--terrain` is what the wind comes over:
  `sea`, `open` or `suburban`. `--state` is a future state. None of it is a compass bearing, a place or a height of the site.
- Ways are named by where the wind blows to on the plan: 0 deg to the right, 90 deg down the page. They are square to the longest outer
  wall, and heights count from the lowest `ground` beside a post. In a study both are those of its first state, here those of the house as
  built, so that states differ by their wind alone. The tipping is about the middle of the outer walls, above 0 when it lifts the side
  that the wind comes from.
- A range goes over the speeds and the coefficients, with those that a study takes together (`wind_sideways` and `wind_lift`) taken
  together here too. A wall along the wind gets no force and no line.
- A raised floor is open below where beams carry it to posts with the `ground` beside them and no room of a lower level is under it. One
  on walls or on another floor is inside. Clear of the ground by less than a third of the height of the house, its numbers shrink in
  proportion, down to 0 on the ground.
- `INCOMPLETE` names what has no figures, or too few, and why: a roof steeper than 30 deg or without its `eaves`, one that reaches more
  than 1 m past the rooms under it, as over a porch, or covers a part of a room only, a gable end above the `height` of a wall that has no
  `up_to`, a side or two without a wall, by the walls that face each other and by how wide the rooms of the level are, a house without a roof, a floor with a room under a part of it, a post without
  a `ground`. An open deck is no lack: its posts and braces count, its boards do not.

Where the numbers come from. Those marked as read at a second place were not checked in the standard itself:

- The pressure is 0.613 K V2 in Pa for V in m/s, as in ASCE 7-16 with its factors for direction and hills at 1. K is the gust pressure at
  the top of the house over that 10 m above open flat ground, by EN 1991-1-4:2005 (Eurocode 1, wind actions) 4.3 to 4.5, read at
  <https://structuraldynamics.ulb.be/DOS/en.1991.1.4.2005.pdf>, as if its peak were a 3 s gust.
- A 3 s gust over open ground is 1.03 to 1.12 times the 1-minute mean over open water of a hurricane category: table 1 of
  <https://www3.nd.edu/~nathaz/journals/(2007)RelationbetweenSaffir-SimpsonHurricaneScaleWindSpeeds.pdf>.
- Walls: that Eurocode, table 7.1, for the whole windward and leeward face by height over depth along the wind. By 7.2.2(3) the two
  together take 0.85 of their sum, for the two are not at their worst at one time. That is the least here, and the whole sum the most.
- Roofs away from their edges: tables 7.2 (flat, zones H and I), 7.3a and b (shed) and 7.4a and b (gable, zones H, I and J), between
  the rows of 5, 15 and 30 deg. Table 7.4a was read in worked examples only:
  <https://skyciv.com/docs/tech-notes/loading/en-1991-1-4-wind-load-calculation-example/> and
  <https://structuralbasics.com/how-to-calculate-the-wind-load-of-a-pitched-roof/>.
- Under a floor: from -1.10, the mean measured under a floor 2.15 to 5.2 m up in the wind that is worst for it (Abdelfatah et al.,
  Engineering Structures 257 (2022), table 5, <https://par.nsf.gov/servlets/purl/10394294>), to the +0.8 of AS/NZS 1170.2, which that
  paper quotes as +0.8 and -0.6. The -1.10 goes with the gust at the floor and so reads high with that at the roof. That both shrink
  below a third of the height is clause 5.4.1 of AS/NZS 1170.2 for its own two numbers, read only as quoted at
  <https://www.eng-tips.com/threads/wind-load-underside-of-elevated-buildings-bs-en-1991-1-4.515613>; for the -1.10 it is a guess.
- Posts and braces: 2.0 for sharp-edged sections (that Eurocode, 7.7, note 1); for a round one from 0.7 to 2.0, a guess.
- In the US an engineer will use ASCE 7-22, whose section 27.3.1.1 is for elevated buildings within limits of shape and otherwise has the
  house counted as closed below. Nothing here follows it. Its changes in short:
  <https://www.floridabuilding.org/fbc/thecode/2023_Code_Development/2023_Code_Resources/ASCE-7-22_Wind_Loads_Fact_Sheet.pdf>

What it simplifies:

- One pressure for the whole house, that of the gust at its highest point. For posts and braces under the floor of a house of one storey
  that is a fifth (`suburban`) to a half (`open`) too much.
- A wall at an angle counts by what the wind sees of it, front or back, and a roof plane by the quarter that it faces, one at 45 deg as
  front or back. Every wing is taken as if it stood alone, and no post or brace in the lee of another: nothing shelters or funnels.
- A hip roof counts as a gable roof of its pitch, and each `shed` as a roof that stands alone, also where it is one plane of a larger
  roof. A post or a brace is as wide as its wider side.
- A slope that the wind blows up goes from its least to its most push together with the walls, all other roofs and the floors from their
  least to their most lift. So it is pressed while the one behind it is sucked at, but not sucked at while the walls get the most.
- The tipping reads low: a roof or a floor has one number all over, though its windward edge is sucked at hardest.

What it does not cover:

- A wind along a diagonal of the house. It loads the piles at one corner more than any wind square to it, and bends square piles both ways
  at once: by about a third more in a trial on an invented house without braces, with two winds square to it at 0.75 each, as in ASCE 7.
- The edges and corners of walls, roofs and raised floors, where suction is several times stronger on a small area and tears off
  cladding first (for floors: Kim et al., Engineering Structures 221 (2020), <https://par.nsf.gov/servlets/purl/10206042>).
- The underside of eaves, porch roofs and decks, the edge of the floor, railings, stairs, beams and joists.
- The force across the wind, which pulls the two sides of a house apart, the pressure inside, which lifts the roof as much as it presses on
  the floor, slopes of the ground that speed the wind up, and gusts that shake the house.
- What the wind throws, and whether anything is strong enough.

## Water around the piles

What a [study](spec-studies.md#water-around-the-piles) with `water` in it counts. An estimate to discuss with a structural engineer, never
proof that a support is safe. With d the depth of the still water in metres, g 9.81 m/s2 and salt water of 1025 kg/m3 (64 lb/ft3):

- The speed is from d in a second to half of sqrt(g d), or to d in a second where that is more. The half is from the supplement of 2023
  to the US standard for loads, ASCE 7-22. FEMA 55 and P-550 have the whole sqrt(g d) as their upper bound and ask for it near the shore:
  that is twice the speed and four times the push of the current, so braces low in the water would catch four times what is shown.
- The current pushes on what is under water with 1/2 Cd rho V2 A, A as wide as the wider side and as long as the water sees it (P-550,
  3.5). Cd is 2.0, or 1.2 for what is round. The sources have these for piles; that they do for a brace is a guess.
- A breaking wave is 0.78 d high, by the depth beside each post, and hits it with 1/2 Cdb rho g D H2 at the height of the still water
  (P-550, 3.4.1). Cdb is 1.75 for a round post, and 2.25 for a square one, with D 1.4 times its width: cornerwise it is so wide.
- All posts are hit at once, and there the wave takes the place of the current. So has it FEMA 55 of 2000 for its V zone, table 11.6.
  Its edition of 2011, table 8-5, has the wave on the front row alone and the current on the others, which is less; the supplement adds
  the current to the wave, by these numbers about a quarter more on a post.
- 0.7 of the height of the wave is above the still water, so that crests reach 1.55 d (P-550, chapter 3). The current pushes on braces up to
  there: a guess, for no source has braces. The foot, 0.3 m, that a beam should be above the crests is that of the US code for houses:
  <https://www.fema.gov/sites/default/files/2020-07/i_code_summary_flood_changes_2015.pdf>.
- Scour is twice the diameter of a pile, or the diagonal of a square one, in FEMA 55, and 3 to 4 times in the advice of P-550, 3.7.

Where these were read:

- FEMA 55 of 2000, chapter 11, in a reprint: <https://pdhonline.com/courses/s194/vol2_ch11%20r.pdf>. Its example, a square pile of 8 in in
  4.6 ft of water, gives 12.2 ft/s, 909 lb of current and 625 lb of wave. The edition of 2011, volume II, chapter 8, has the 1.4 and gives
  868 lb of wave for the same pile:
  <https://www.cedengineering.com/userfiles/S05-013%20-%20Coastal%20Construction%20-%20Determining%20Site-Specific%20Loads%20-%20US.pdf>.
  The formulas here give these numbers at that speed.
- FEMA P-550: <https://www.fema.gov/sites/default/files/documents/fema_p550-recommended-residential-construction-coastal-areas.pdf>.
- The supplement could not be read itself, only what is said of it:
  <https://www.structuremag.org/article/major-changes-to-asce-7-22-flood-loads/> and
  <https://iccsafe.org/wp-content/uploads/is_stm/2023_02_28_ASCE-7-22-Ch5-Flood-Loads-proposed-changes-Dr-Cox.pdf>.

What it does not cover:

- Water that reaches the beams or the floor, on walls below them, whether or not these are made to break away, and on stairs and tanks.
- What floats: a log that hits a pile or a brace, and what catches on braces and dams the water up. The sources are far apart on a log of
  1000 lb: 758 lb (3.4 kN) at 12.2 ft/s in the example of FEMA 55 of 2000, some 75 kN at 4 m/s by P-550, 3.6. The supplement asks for no
  such load on a house for one or two families, which is no proof that none comes.
- The blow of a wave that breaks on a brace: it gets the push of the current alone.
- Sand that the storm takes from the whole beach. The water keeps its height, so it is deeper there by as much, and the piles are freer.
  Added to `scour` alone it leaves the waves too small; added to the depth too it also lifts the surface, which reads high.
  Also soil that yields or turns liquid, and a footing that is washed out.
- The lift of the water on what is in it, posts in the lee of others, and whether anything is strong enough.
