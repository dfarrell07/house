# house

Owners start with [docs/owners-guide.md](docs/owners-guide.md); agents read [AGENTS.md](AGENTS.md).

Specifications, planned changes and sealed private data for houses, shared by the two owners and worked on with
agents. Built on the shared project foundation described in [docs/foundation.md](docs/foundation.md).

```text
houses/<id>/house.yml        one directory per house (first is the first)
houses/<id>/spec/            plain, tracked, unit-explicit spec files
houses/<id>/sealed/          age-encrypted bundles (not created yet)
fixtures/example/            fictional house for tests and review panels
schemas/kinds.toml           closed schema: element kinds, prefixes, typed fields
tools/house/                 validator, show/refs/list/new commands; policy.toml says what may be tracked
```

Start: `make install`, then `make gate`.
