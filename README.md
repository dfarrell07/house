# house

Specifications, planned changes and sealed private data for houses, shared by two owners and worked on with agents. Everything here
that is not encrypted is public. Owners start with [docs/owners-guide.md](docs/owners-guide.md), agents with [AGENTS.md](AGENTS.md).

```text
houses/<id>/        one directory per house: house.yml, the spec, future states and sealed bundles
fixtures/example/   a fictional house, for tests and to try things on
schemas/kinds.toml  the closed schema: every kind of element and its fields
tools/house/        checks, commands and exports; tools/foundation/ is code shared with other repositories
policy.toml         what may be tracked and what must be sealed
```

You need Python 3.12 or newer and git; the sealed part also needs `brew install age age-plugin-yubikey`.

```sh
make install                               # the environment and the git hooks
make help                                  # every target; "(owner)" marks those that agents never run
make gate                                  # every check: run it before each commit
.venv/bin/python -m unittest discover -s tests -p test_roofs.py   # one test module; `make test` runs them all
make show ID=rm-kitchen HOUSE=example      # one element of the fictional house
mkdir -p build && make plan HOUSE=example > build/plan.svg   # and its floor plan
```

| To | Read |
| --- | --- |
| describe a house: start here | [A first house](docs/spec-format.md#a-first-house), then the rest of that page |
| plan a future state | [docs/spec-states.md](docs/spec-states.md) |
| measure posts, beams and braces under a house | [docs/measuring-supports.md](docs/measuring-supports.md) |
| get drawings, models and tables out of it | [docs/outputs.md](docs/outputs.md) |
| know why it is built this way, and what was decided | [docs/foundation.md](docs/foundation.md), [docs/decisions.md](docs/decisions.md) |
| settle what is still open | [docs/owner-decisions.md](docs/owner-decisions.md) |
| know what is protected and how | [docs/security.md](docs/security.md), [docs/guard.md](docs/guard.md), [docs/trust.md](docs/trust.md) |
| handle keys and backups | [docs/keys-runbook.md](docs/keys-runbook.md), [docs/restore-drill.md](docs/restore-drill.md) |
