# Water

What every kind shares, such as ids, units and `status`, is in [spec-format.md](spec-format.md).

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
- `diameter` is the size the pipe is sold by. `fall` is how much lower its street end is, over its `length`. A pumped drain has a
  `rise` instead: how much higher its far end is.
- Derived: `slope`, `fall` over `length`. A quarter inch per foot is 0.0208 (2.1%), an eighth 0.0104.
- `make check` refuses pipes that loop, a branch that carries something else than the pipe it is on, hot water with neither a
  `source` nor a hot pipe before it (when it comes from outside the house, write the equipment where it enters), a drain among the
  `supply` or a supply as the `drain`, a `fall` greater than the `length`, and a fixture with a `drain` whose water only goes
  round, since something must fill that loop. Hot water that circulates is fine, and so is a sealed heating loop.
- Not described: traps, cleanouts, check and backwater valves, two pipes that join to feed one, and where pipes run.
  Write what you see in `notes`.

`make show` answers from there. For a fixture, a heater or a pipe it names every known valve that alone stops the water, nearest
first (through the heater to its cold supply; a valve on one of two ways in does not count). For a heater, a valve or a pipe it
lists all that is fed through it, for a valve on a drain all that cannot run out while it is closed, and for a drain each pipe on the
way out:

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
  comes out of. Vents that are tied together further up each name the drain they rise from, not the vent they join, or `make show`
  misses the vent of that drain.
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
turn off at: cir-07 (slot 1 of pnl-main, Main panel)
without it nothing runs out of: dev-pan-pump, pipe-pan-drain
```
