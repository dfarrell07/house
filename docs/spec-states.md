# Future states

A future is a set of changes to the as-built spec, never a copy of it. `kitchen-reno` in `fixtures/example/states` is an example.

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
intent: Widen the passage, and shut the water heater off from the kitchen.
rationale: The table does not pass, and nobody can reach the old valve.
operations:
  - op: set                  # expect and to name the same fields; null means the field is absent
    id: op-i-passage
    expect: {width: 1 m}
    to: {width: 1.8 m}
  - op: remove               # expect is every field of the element, without `id`
    id: vlv-heater
    expect: {pipe: pipe-heater-cold}
  - op: add
    kind: valves
    element: {id: vlv-heater-kitchen, pipe: pipe-heater-cold, room: rm-kitchen}
```

`expect` is compared as written (`36 in` does not match `914.4 mm`), so when the as-built spec or an earlier change set has moved
on, the later one fails instead of silently overwriting it. A removed or retired id is never added again. The result must pass the
same checks as the as-built spec, so remove or update whatever refers to a removed element, and remove a measurement that a
planned change contradicts. `make check` tries every state of every house. A move is a `set` of the position; a git tag as base is
not built.

## What comes and what goes

Nothing is marked as new or to be demolished, in the spec or in a state: it follows from the state, held against the house as built.
What the state adds is `new`, what it removes is `demolish`, and all else is there and stays, also what it only changes. A state built on
another is held against the house as built too, so what its base adds and it removes is in neither.

- The checks run on what the state leaves. What goes is no longer there: what replaces it may take its place, and nothing that
  stays may still name it. So a wall goes with its openings, each a `remove` of its own; `make check` lists them.
- `make plan` and `make dxf` with `STATE=id` draw what is new and, as it was, what goes, each [marked](outputs.md#floor-plans). An
  opening that goes is drawn in its wall as built, also when the state moves that wall. What a `set` resizes, moves or gives
  another form is drawn as it will be, and as new; a new name, new layers or another room marks nothing. To show the old one as
  going too, remove it and add the new one under another id.
- The tables, the 3D model and the building model say `new` and `demolish` in the same way ([outputs.md](outputs.md)), with what goes
  as it was. What a `set` changes is there and stays in them.

To look at one element of a state, with what refers to it and its figures there:
`.venv/bin/python -m tools.house show --house example --state kitchen-reno dev-dishwasher`. `refs` and `list` take `--state` too
(`make show`, `make refs` and `make list` do not pass one on yet: they answer for the house as built).

`make state-diff STATE=id` lists the ids added, changed and removed compared with as-built, then what else to look at: one
`touched` line per unchanged element that is directly tied to a listed one, with the reference that ties them.

```text
touched	wall-n-01	op-n-window.wall       # the changed op-n-window names this wall
touched	op-n-window	wall -> wall-n-01      # had the wall changed: this opening's `wall` is wall-n-01
```

A reference counts whether it held before the change, after it or both, so a device moved to another circuit touches both. Direct
ties only: a changed opening touches its wall, not the room behind it. Levels and buildings are left out on both sides, since
everything stands in them, except that a changed level touches the stairs that meet it, whose rise it may change.

Last comes one `derived` line per element whose [derived values](outputs.md#derived-values) differ, near a changed one or not:
`load 700 W -> 1900 W, utilisation 0.0292 -> 0.0792` of a panel. `not worked out` is one for which the spec does not say enough,
or a span of a beam that has lost its support. Those of an added element are in the export and the tables of the state. After them
an `open` line says what is newly in doubt about a [post or a beam](spec-supports.md): it rests on too little, nothing carries it,
it is right under a beam whose `on` leaves it out, or a size is missing. For a brace it names missing sizes only.

A `changed` line gives each field as written before and after, `width 1 m -> 1.8 m`. Of `notes`, `x-` keys and a value of more
than 60 characters, such as an outline, only the field is named.

## Checks of a state

A change set may end with `checks:` on the fields as written, which must hold after its operations and all earlier ones:

```yaml
checks:
  - {id: op-i-passage, field: width, is: ge, value: 70 in}   # is: lt, le, eq, ge or gt
  - {id: vlv-heater-kitchen, field: room, is: eq, value: rm-kitchen}
```

`state.yml` may have `checks:` on the derived values of the finished state:

```yaml
checks:
  - {id: cir-07, derived: utilisation, is: le, value: 0.8}   # a ratio is a plain number
  - {id: rm-kitchen, derived: area, is: ge, value: 12 m2}
  - {id: op-office-door, derived: opens, is: ge, value: 90 deg}   # no furniture in the way
```

Sizes compare in SI, so `1800 mm` equals `1.8 m`, and must have the same dimension; other values compare as written, with `eq`
only. A check on an element, field or derived value that is not there fails. A message gives ids and names, never the values.
