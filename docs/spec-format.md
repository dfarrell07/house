# Spec format: how to add an element

The spec of a house is plain YAML under `houses/<id>/spec/`, checked against the closed schema in
[`schemas/kinds.toml`](../schemas/kinds.toml). The fictional `fixtures/example` house shows most shapes; use `HOUSE=example` to
try the commands on it (without `HOUSE`, the only real house is used). Design reasons: [foundation.md](foundation.md) section 5.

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

A live element with a retired id is an error, and `make new` refuses one.

## Kinds

Every kind also has `name` (display text), `status` (`existing`, `new` or `demolish`) and `notes`. `many = true` means a list.
References are ids of the named prefix; they must exist.

| Kind (file key) | Prefix | Required | Other fields |
| --- | --- | --- | --- |
| `buildings` | `bld` | name | |
| `levels` | `lv` | building, elevation | order (whole number) |
| `rooms` | `rm` | level | height (length), area (area) |
| `walls` | `wall` | level, thickness, height | bounds (rooms, many), layers (many: material, thickness) |
| `circuits` | `cir` | breaker, voltage | |
| `devices` | `dev` | room | load (power), circuit |
| `equipment` | `eq` | room | flow (flow) |
| `zones` | `zn` | rooms, purpose | purpose: hvac, fire, ha_area or work_area |
| `cameras` | `cam` | room | camera_id (text), circuit; sealed kind, see below (`camera_id` only passes because the kind is sealed) |

This table is a snapshot; `schemas/kinds.toml` is the truth. Add a kind or field there first (and its tests), never invent keys in a
spec file.

## Units

Every dimensional value is text `<number> <unit>` of the field's dimension: `height: 8 ft`, `breaker: 20 A`. The value stays as
written (`36 in` is not converted) and SI is derived. Fractions and mixed numbers (`3 1/2 in`) are accepted. A wrong dimension
(`area: 12 m`) is an error; a negative value needs an explicit `min` in the schema. Known units, by dimension:

- length: `mm`, `cm`, `m`, `in`, `ft`; area: `m2`, `ft2`; volume: `L`, `m3`, `gal`; flow: `L/min`, `gpm`
- current `A`, voltage `V`, power `W`, `kW`, apparent power `VA`, `kVA`
- pressure: `Pa`, `kPa`, `bar`, `psi`; temperature: `K`, `degC`, `degF`; angle `deg`; mass: `kg`, `lb`

## Sealed kinds

A kind with `sealed = true` (today `cameras`) may exist only inside a sealed bundle. A plain file that holds one is an error, `make
new` refuses it, and a plain element cannot refer to one (a sealed element may refer to plain ones). What goes in a sealed bundle is the owners' step: say
what is needed and let them run `make unlock` and `make seal` (see [owners-guide.md](owners-guide.md)).

## Free keys

A key starting with `x-` is allowed anywhere for notes the schema does not model (`x-supplier: ...`). It is not typed, but it
is scanned for sealed words, and it is never a place for a private fact. Any other undeclared key is an error. Declared field
names that sound private (`code`, `key`, `address`, `pin`, `coordinates`, see `policy.toml [spec] sealed_fields`) are
refused: name the field for what it is (`lock_ref`, `faces`, `mount_height`, `at`).
