# Wind around an invented house on stilts (CFD)

Steady RANS with OpenFOAM `simpleFoam` and RNG k-epsilon. An estimate to discuss with a structural engineer, never proof.

**State: nothing here is validated.** The cube and one wind direction of the house have run at `smoke` size only, which shows that
the steps fit together and nothing about the numbers. The house mesh at that size fails one `checkMesh` test (skew faces). No
residual is checked automatically. The measured cube values are not in the repository, so `validate` has never passed.

## Run

From the repository's root, with its `.venv` and a running podman machine:

```text
.venv/bin/python -m cfd.run validate --size smoke   # does the chain work
.venv/bin/python -m cfd.run validate --size full    # three meshes of the cube; needs build/cfd/measured.csv for a verdict
.venv/bin/python -m cfd.run house --size smoke --toward 0
.venv/bin/python -m cfd.run house --size full       # eight winds
```

Each command writes its cases under `build/cfd/`, meshes and solves them in the container and reads the results.
`--engine none` writes the cases only. The image is `opencfd/openfoam-default:2406`, which has an arm64 build.

Sizes, all guesses before a first run (background cells; surface cells 0.125 to 0.5 m):

| size | cells after meshing | memory | time for each case |
|---|---|---|---|
| smoke | under 0.2 million | under 1 GB | minutes |
| coarse | about 0.3 million | 1 GB | 10 to 30 min |
| medium | about 0.7 million | 2 GB | 30 to 60 min |
| full | 1 to 2.5 million | 3 to 5 GB | 1 to 3 h, so 8 to 24 h for eight winds |

Disk: under 1 GB for each full case.

## Validation: the 6 m cube of Richards, Hoxey and Short

A cube in the open, wind square to a face, z0 = 0.01 m: the usual test of pressure on a low building. It was measured at full
scale, not in a wind tunnel. Source: Richards, Hoxey and Short, "Wind pressures on a 6 m cube", Journal of Wind Engineering and
Industrial Aerodynamics 89 (2001). This source and z0 are from memory and were not checked.

Write the measured mean Cp on the vertical middle line into `build/cfd/measured.csv`, columns `s,cp`: s from 0 to 1 up the
windward face, 1 to 2 over the roof downwind, 2 to 3 down the leeward face. Cp is over the mean velocity pressure at 6 m.

Fixed before any result, in `post.py`: the mesh test (Cp changes by 0.05 at most from medium to full) and a hit rate of 0.66 or
more, a tap hitting within 25% or 0.10. The form and 0.66 are those of VDI 3783 part 9, which is for wind speeds around
buildings; its use for Cp and the 0.10 are our choice. FAC2 and the errors are printed and do not decide.

It does **not** validate: flow under a raised floor, neighbors, wind at an angle, posts, or peaks. For those, look at the wind
tunnel data of the TPU aerodynamic database (low-rise buildings with neighbors, none raised) and at Abdelfatah et al.,
Engineering Structures 257 (2022), <https://par.nsf.gov/servlets/purl/10394294> (a raised house, no neighbors). Neither was
reachable when this was written. Until a raised case is compared, the figures under the floor are unchecked.

## The house

`cfd/stilt/` is an invented house in the repository's spec format, its floor 2.2 m above the ground on six posts, with three
neighbors. The mesh is made from the glTF of `tools.house`. Each run prints for each wind the force on walls, roof, underside of
the floor and posts (along the wind, across it, upward, in N) beside the least and most of `tools/house/wind.py`, and writes
`cp.csv` with every face and two pictures, `cp-30.svg` and `cp-210.svg`. The wind is the mean of a storm whose 3 s gust is 45 m/s
10 m above open ground; mean Cp times the code's gust pressure makes the force (quasi-steady).

## What steady RANS gets wrong

- It has a mean only: no gusts, no peaks. Cladding and fixings fail at suction peaks at edges and corners, several times the mean.
- Separation on roofs and behind walls is poor: roof suction near the windward edge and the length of the wake are often far off.
- The lee face, a sheltered neighbor and a wind at an angle are weaker than the windward face. RNG k-epsilon does not shed vortices.
- The gap under the floor speeds the flow up; how much depends on the mesh there.
- The inflow profile drifts somewhat before it reaches the house (no tuned wall treatment or source terms).
- Cp is over the pressure at the outlet and the speed of the inflow, neither taken where the house stands: an offset, not measured
  here, that does not cancel on a one-sided face such as the underside of the floor. Before a verdict, take both from an empty domain.
- Posts have one or two cells across them: their forces are rough, and a smoke mesh may lose them or leak through walls. The smoke
  run of the house kept about a third of their surface: do not read its post forces.
