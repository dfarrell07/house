# Where a study's wind and water come from

The sources of the numbers that a [study](spec-studies.md) takes for a `wind` and for `water`, what it simplifies, and what it does not
cover: for whoever checks a study, or changes `tools/house/wind.py` or `tools/house/flood.py`. Writing a study needs none of it.

## Wind

What `.venv/bin/python -m tools.house wind` prints, part by part, is in [outputs.md](outputs.md#wind).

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
