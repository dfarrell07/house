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

Python 3.12+, git and age are required for `make gate`. Owners using YubiKeys also need age-plugin-yubikey.

```sh
make install                               # the environment and the git hooks
make help                                  # every target; "(owner)" marks those that agents never run
make gate                                  # every check: run it before each commit
.venv/bin/python -m unittest discover -s tests -p test_roofs.py   # one test module; `make test` runs them all
make show ID=rm-kitchen HOUSE=example      # one element of the fictional house
mkdir -p build && make plan HOUSE=example > build/plan.svg   # and its floor plan
```

## What to read

| To | Read |
| --- | --- |
| describe a house: start here | [A first house](docs/spec-format.md#a-first-house), then the rest of that page: what every kind shares, rooms, walls, openings, furniture |
| write its stairs, roofs, slabs and ceilings | [docs/spec-shell.md](docs/spec-shell.md) |
| write its posts, beams and braces | [docs/spec-supports.md](docs/spec-supports.md), and [docs/measuring-supports.md](docs/measuring-supports.md) to measure them |
| write its breaker panels, circuits and appliances, and know what to turn off | [docs/spec-panels.md](docs/spec-panels.md) |
| write its pipes, valves, drains and gas, and know what to shut | [docs/spec-water.md](docs/spec-water.md) |
| know what is stored where | [docs/spec-inventory.md](docs/spec-inventory.md) |
| plan changes | [docs/spec-states.md](docs/spec-states.md) |
| compare plans under assumed loads, wind and water | [docs/spec-studies.md](docs/spec-studies.md); to check the numbers, [docs/study-methods.md](docs/study-methods.md) |
| get drawings, models and tables | [docs/outputs.md](docs/outputs.md) |
| know why it is built this way, and what was decided | [docs/foundation.md](docs/foundation.md), [docs/decisions.md](docs/decisions.md) |
| settle what is still open | [docs/owner-decisions.md](docs/owner-decisions.md) |
| know what is protected and how | [docs/security.md](docs/security.md), [docs/guard.md](docs/guard.md), [docs/trust.md](docs/trust.md) |
| handle keys and backups | [docs/keys-runbook.md](docs/keys-runbook.md), [docs/restore-drill.md](docs/restore-drill.md) |
| run an agent on a timer | [docs/runs.md](docs/runs.md) |
