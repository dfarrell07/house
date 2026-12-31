# What a study works with: its frame, its wind and its water

For whoever checks a [study](spec-studies.md), solves its frame with another program, or changes `tools/house/wind.py` or
`tools/house/flood.py`; writing a study needs none of it. All of it is an estimate to discuss with a structural engineer, never proof that
a support is safe.

## Frame

```text
.venv/bin/python -m tools.house frame --house example
```

The posts, beams and braces as straight members between nodes, as JSON, for a program that works out forces, such as OpenSees or PyNite.
It holds no strength or stiffness of the wood, no soil, no loads and no fastenings, because the spec does not: whoever solves it has to
assume or measure them, and should say which.

Units are metres, z up, and a plan point `[x, y]` is at `(x, -y)`. It is the house as it will stand; what a future state (`--state`)
removes is only named, in `demolish`. Every piece keeps its real axis and nodes of its own. Where a beam lies over a post the two axes do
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
  nearer in height, and that slab is where the frame ends: one that beams of the frame carry gives no figures, so tie a knee to the beam.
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
- `touches_without_a_link`: each post or beam right under a beam to which no `on` links it, not even through others, with all such beams:
  its top is within 5 cm of the underside, and it is under the beam by more than 1 cm on the plan. There is no joint there, and most
  likely a link was forgotten.

To solve it: give each material a stiffness, and each `joint` a stiff link from `to_node` to `node`, with a hinge or a spring at the end
that stands for the fastening; where the `offset` is 0, tie the two nodes to each other. Hold the frame at the `supports`; for a pile
also let the soil along it give. Then add the loads. Solve it for a range of what is not known, not once, and with a second program too.
A study does all this, but holds a pile as if cast in at an assumed depth, where the soil does not give.

## Wind

This prints what a study makes of its [wind](spec-studies.md#wind): for each of the four ways square to the house the sideways force, the
lift and the tipping of the whole house, then each outer wall, roof, raised floor, post and brace with its force, its coefficient and the
table that this comes from.

```text
.venv/bin/python -m tools.house wind --house example --speed "45 m/s" "60 m/s" --terrain sea
```

- `--speed` and `--terrain` are those of the study's line: one speed, or the lowest and the highest.
- The ways are square to the longest outer wall, and heights count from the lowest `ground` beside a post. In a study both are those of
  its first state, here those of the house as built, so that states differ by their wind alone. The tipping is about the middle of the
  outer walls, above 0 when it lifts the side that the wind comes from. The diagonals are not printed.
- A range goes over the speeds and the coefficients, `wind_sideways` and `wind_lift` as in a study. A wall along the wind gets no force
  and no line.
- A raised floor is open below where beams carry it to posts with the `ground` beside them and no room of a lower level is under it. One
  on walls or on another floor is inside. Clear of the ground by less than a third of the height of the house, its numbers shrink in
  proportion, down to 0 on the ground.
- `INCOMPLETE` names what has no figures, or too few, and why: a roof steeper than 30 deg or without its `eaves`, one that reaches more
  than 1 m past the rooms under it, as over a porch, or covers a part of a room only, a gable end above the `height` of a wall that has no
  `up_to`, a side or two without a wall, by the walls that face each other and by how wide the rooms of the level are, a house without a
  roof, a floor with a room under a part of it, a post without a `ground`. An open deck is no lack: its posts and braces count, its
  boards do not.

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
- Along a diagonal: 0.75 of the force sideways of both ways beside it at once, as in case 3 of the directional procedure of ASCE 7, read
  only in a paper that uses it (<https://www.mdpi.com/2075-5309/11/8/342>, table 2: 205 kN for 273 kN square to the ridge). It fits a square
  post, for which it makes 1.06 times the force on its side: 1.07 measured
  (<https://am-old.ippt.pan.pl/am/article/download/v70p457/pdf>, tables 1 and 2), and 1.11 in a NIST example for chimneys
  (<https://nvlpubs.nist.gov/nistpubs/Legacy/TN/nbstechnicalnote1415.pdf>, A.19). The Eurocode has no such case: its coefficients are the
  worst of any wind up to 45 deg to either side of a square one (7.2.1).
- The lift along a diagonal is all of that of the way beside it that lifts the house more, a choice of our own, on the careful side of
  their mean: what ASCE 7 asks of roofs there was not read.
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
- The 0.75 may read low. In that paper's wind tunnel a wind at 45 deg pushed as hard square to the ridge as one at 90 deg, on average, but
  all came to about half of what the procedure asks, or less. The lift may too: a house on stilts had the most suction on its roof at 60
  deg, and under its floor at 90 deg (Abdelfatah et al., above).
- The tipping reads low: a roof or a floor has one number all over, though its windward edge is sucked at hardest.

What it does not cover:

- The strip of a raised floor under walls, where a room is drawn to their inner faces: the wind under it is not counted, so the forces
  on the floor read low.
- A twist: a gust that is stronger on one side of the house. ASCE 7 adds cases with 0.75 of the wind set off by 0.15 of the width (0.563 of
  both along a diagonal), read only in what others say of it
  (<https://www.dlubal.com/en/support-and-learning/support/knowledge-base/002021>). Flat-roofed blocks of 61 x 39 m had their largest twist,
  14% of the length, at 30 deg with two thirds of the largest push (<https://core.ac.uk/download/211519206.pdf>, 6 m high). On an invented
  house on twelve piles such cases bent piles without braces 7 to 9% more than the eight ways do, and no pile more where there are braces,
  on all sides or on two alone: a house with braces on one side turns in an even wind already, if its floor is in `stiff_floors`, and that
  is counted.
- The edges and corners of walls, roofs and raised floors, where suction is several times stronger on a small area and tears off
  cladding first (for floors: Kim et al., Engineering Structures 221 (2020), <https://par.nsf.gov/servlets/purl/10206042>).
- The underside of eaves, porch roofs and decks, the edge of the floor, railings, stairs, beams and joists.
- The force across the wind, which pulls the two sides of a house apart, the pressure inside, which lifts the roof as much as it presses on
  the floor, slopes of the ground that speed the wind up, and gusts that shake the house.
- What the wind throws, and whether anything is strong enough.

## Water around the piles

What a study with [`water`](spec-studies.md#water-around-the-piles) counts, with d the depth of the still water in metres, g 9.81 m/s2 and
salt water of 1025 kg/m3 (64 lb/ft3):

- The speed is from d in a second to half of sqrt(g d), or to d in a second where that is more. The half is from the supplement of 2023
  to the US standard for loads, ASCE 7-22. FEMA 55 and P-550 have the whole sqrt(g d) as their upper bound and ask for it near the shore:
  that is twice the speed and four times the push of the current, so braces low in the water would catch four times what is shown.
- The current pushes on what is under water with 1/2 Cd rho V2 A, A as wide as the wider side and as long as the water sees it (P-550,
  3.5). Cd is 2.0, or 1.2 for what is round. The sources have these for piles; that they do for a brace is a guess. Below the still water
  there is no wind, to the nearest piece of up to half a metre; between that and the crests a brace gets both, which reads high.
- A breaking wave is 0.78 d high, by the depth beside each post, and hits it with 1/2 Cdb rho g D H2 at the height of the still water
  (P-550, 3.4.1). Cdb is 1.75 for a round post and 2.25 for a square one.
- The sources differ by about 1.75 on what that does to a square post, so it goes with `water_speed` from their least to their most, as
  one range, though the two do not hang together. The least is FEMA 55 of 2000: D is the side of the post, and the wave takes the place
  of the current. The most has D as 1.4 times the side, the diagonal, as the edition of 2011 and the supplement do, and the current on
  the post as well, which the supplement adds: by these numbers about a quarter more. For a round post only the current differs.
- All posts are hit at once: so has it FEMA 55 of 2000 for its V zone, table 11.6. Its edition of 2011, table 8-5, has the wave on the
  front row alone and the current on the others, which is less.
- A post wholly under water is hit by no wave, and gets all of the current in the least case too.
- 0.7 of the height of the wave is above the still water, so that crests reach 1.55 d (P-550, chapter 3). The current pushes on braces up to
  there: a guess, for no source has braces. The foot, 0.3 m, that a beam should be above the crests is that of the US code for houses:
  <https://www.fema.gov/sites/default/files/2020-07/i_code_summary_flood_changes_2015.pdf>.
- The rules of thumb for `scour` are from FEMA 55 (twice) and P-550, 3.7 (three to four times).

Where these were read:

- FEMA 55 of 2000, chapter 11, in a reprint: <https://pdhonline.com/courses/s194/vol2_ch11%20r.pdf>. Its example, a square pile of 8 in in
  4.6 ft of water, gives 12.2 ft/s, 909 lb of current and 625 lb of wave. The edition of 2011, volume II, chapter 8, has the 1.4 and gives
  868 lb of wave for the same pile:
  <https://www.cedengineering.com/userfiles/S05-013%20-%20Coastal%20Construction%20-%20Determining%20Site-Specific%20Loads%20-%20US.pdf>.
  The formulas here give these numbers at that speed.
- FEMA P-550: <https://www.fema.gov/sites/default/files/documents/fema_p550-recommended-residential-construction-coastal-areas.pdf>.
- The supplement could not be read itself, only what is said of it. That it takes a square pile by its diagonal is from the list of
  symbols of FEMA P-2345, a guide to it:
  <https://www.fema.gov/sites/default/files/documents/fema_p-2345-building-designers-guide-to-calculating-flood-loads.pdf>. The rest:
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

## Storms

To see from historical storm tracks which directions damaging hurricane winds blow from at a point, and how they turn as a storm goes by:

```text
.venv/bin/python -m tools.house storms build/hurdat2.txt --lat 20.0 --lon -50.0 --min-speed "50 kt"
```

- Pass any NOAA NHC HURDAT2 best-track file (keep downloads under `build/`, which is ignored) and the point's coordinates on the command
  line; `--since YEAR` skips earlier seasons and `--json` prints the summary and every passing storm.
- Directions are meteorological: where the wind blows **from**, in degrees clockwise from true north. A study's `toward` in
  [spec-studies.md](spec-studies.md#wind) is 180 deg the other way (plus whatever angle turns the house plan to north).
- `--min-speed` is a 1-minute sustained wind 10 m above open water, matching HURDAT2 (default `50 kt`, about 25.7 m/s). Convert to a 3 s
  gust over open ground before putting a speed into a study, as in [Wind](#wind) above.

The parametric vortex (sampled every 15 minutes along linearly interpolated tracks within 600 km of the point):

- **Radius of maximum wind**: the HURDAT2 `RMW` column when present (2021 onward), otherwise Willoughby, Darling & Rahn (2006, *Mon. Wea. Rev.*
  134, 1102–1120, eq. 7a), `46.4 exp(-0.0155 Vmax + 0.0169 |lat|)` km, clamped to 12–180 km.
- **Radial wind profile**: Holland (1980, *Mon. Wea. Rev.* 108, 1212–1218) gradient-wind profile normalized to the symmetric peak wind
  `Vmax - 0.55 Vt` at the radius of maximum wind, with Coriolis included and shape parameter `B = 1.881 - 0.00557 RMW - 0.01295 |lat|`
  clamped to 0.9–2.2 (Vickery & Wadhera 2008, *J. Appl. Meteor. Climatol.* 47, 2497–2517, eq. 23).
- **Inflow angle**: cross-isobar turning inward toward the center, ramping linearly from 0 deg at the center to 22.6 deg at `RMW`
  (Zhang & Uhlhorn 2012, *Mon. Wea. Rev.* 140, 3587–3605) and 25 deg from `2 RMW` outward (Schwerdt et al. 1979, NOAA Tech. Rep. NWS 23). The ramp
  inside `RMW` is this tool's own choice. The angle was chosen after comparing with weather station records, so those records are not
  an independent check of it, and no accuracy figure is given.
- **Which fixes count**: tropical and subtropical stages (`HU`, `TS`, `TD`, `SS`, `SD`); extratropical, low and wave fixes are
  skipped, and a fix's status holds until the next fix. Storm motion is taken over at least 3 hours, and turning and the side of
  the track over the one unbroken visit that holds the peak wind.
- **Forward-motion asymmetry**: `0.55` of the storm translation vector rotated 20 deg counterclockwise in the Northern Hemisphere
  (clockwise in the Southern; Lin & Chavas 2012, *J. Geophys. Res.* 117, D09116), tapered radially by `2 RMW r / (RMW^2 + r^2)`
  (Jelesnianski 1966, *Mon. Wea. Rev.* 94, 379–394, normalized to 1 at `RMW`).

What it simplifies and leaves out:

- Open-water wind only: land friction slows winds and turns them roughly 5–15 deg further inward near and behind a shoreline.
- Symmetric vortex with a single radius of maximum wind: outer rainbands, concentric eyewalls, dry-air intrusion, and winds after
  extratropical transition are not represented.
- Early HURDAT2 tracks (especially before aircraft reconnaissance in the mid-20th century and satellites from the 1960s) have coarser
  positions and intensities; `--since` lets you compare modern decades against the full archive.
