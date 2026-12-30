# Outputs

What the tools make of the spec of a house ([spec-format.md](spec-format.md)): drawings, models, tables.

| Command | Gives |
| --- | --- |
| `make export` | the whole plain spec as JSON on stdout |
| `make quantities TABLE=rooms` | one CSV table on stdout ([which](#quantities)) |
| `make plan [LEVEL=lv-1]` | one level as an SVG floor plan on stdout |
| `make dxf [LEVEL=lv-1]` | the same level as a CAD drawing (DXF) on stdout |
| `make gltf [OUT=file.glb]` | a 3D model, in `build/` when `OUT` is left out |
| `make ifc [OUT=file.ifc]` | a building model for architects' programs, likewise |

They have this in common:

- Each takes `HOUSE=<id>` and `STATE=<id>`, a [future state](spec-format.md#future-states), and refuses a spec that fails its
  checks. `LEVEL` may be left out when there is one level.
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

They are shown, never enforced; a state that needs one to hold says so in its [checks](spec-format.md#checks-of-a-state).

| Of a | Derived |
| --- | --- |
| room with an `outline` | `area`, less its holes; `volume`, when it has [ceilings](spec-format.md#ceilings) |
| wall with a `path` | `length`, along its arcs |
| door that says how it hangs | `opens` ([doors](spec-format.md#doors)) |
| stair | `rise`, `going` ([stairs](spec-format.md#stairs)) |
| roof | `pitch`, `ridge`, `area` ([roofs](spec-format.md#roofs)) |
| slab with an `outline` | `area`, less its holes, and with a `thickness` its `volume` ([slabs](spec-format.md#slabs)) |
| post | `length`, `free` ([supports](spec-format.md#supports)) |
| beam with a `path` | `length`, `clear_span`, `overhang` |
| brace with a `path` and `heights` | `length`, `angle`, `clear_height` |
| ceiling | `pitch`, `lowest`, `highest`, `area` ([ceilings](spec-format.md#ceilings)) |
| pipe with a `length` and a `fall` | `slope` ([water](spec-format.md#water)) |
| circuit or panel | `load`, `capacity`, `utilisation` ([panels](spec-format.md#panels)) |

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
- `braces`: `ties` lists what they are fastened to; `clear_height_m` is the room under the middle ([from where](spec-format.md#supports)).

Text that a spreadsheet could run as a formula (it starts with `=`, `+`, `-` or `@`, full-width ones too, a tab or a line break)
gets a `'` in front, and a line break becomes a space.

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
