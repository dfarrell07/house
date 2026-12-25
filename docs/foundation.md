# House and the shared project foundation

<!-- markdownlint-disable MD013 -->

Status: 2026-12-16. This is the design of the house repository (sections 3 to 6) and the reasons for the shared pattern. The
template mechanics (copier, vendored engine, drift check) are documented in the template repository, `dfarrell07/repo-foundation`;
how owners use the repository day to day is in [owners-guide.md](owners-guide.md).

Goal: one design for "project repos" (health first, house second, others later) on GitHub, written to be public (privacy comes from
encryption, never from the repository setting), agent-first and shared by the two owners, so they stop drifting into different designs. Not a goal: a framework.

## 1. The pattern

A project repo is five things, always in the same places:

| Part | Where | Rule |
| --- | --- | --- |
| Agent contract | `AGENTS.md` (`CLAUDE.md` is one line: `@AGENTS.md`) | Short rules; every rule traces to an incident or a decision |
| Decisions | `docs/decisions.md` | Knowledge lives in git, never in agent memory. Handoffs are per session (`agent-handoff`), never tracked; what must outlive a session goes in decisions or the plan |
| Policy | `policy.toml` | One file says what may be tracked, what is sealed, which hosts agents may reach |
| Engine | `tools/foundation/` (Python, vendored; the few third-party packages, PyYAML in safe mode with a 1.2-style bool resolver and a duplicate-key check; schema checks are our own small code, not jsonschema, whose current releases need compiled wheels) | Hooks, seal, guard, lint; the same code in every repo |
| Data | plain tracked files, sealed `*.age` bundles, ignored working copies | tiers in section 4 |

Lessons this is built from (evidence: the health repository and laptop-setup docs):

- **Policy as one data file beats rules scattered in code.** health's `policy.toml` (the owner's other project repository, health) (allow/deny globs, size cap,
  web allowlist, schemas) let the guard, the commit hook and CI share one truth. Keep it.
- **Hooks are the enforcement; the agent contract is the explanation.** health's `docs/security.md` "Limits" says the
  guard "catches accidents, not a determined agent". Design for accidents; do not claim more.
- **Guards by command-word matching cost the most.** Commit history shows many rounds of guard fixes (brace
  expansion, `make` overrides, redirects; "Guard: ..." commits). The foundation guard stays small: block by tool
  class and path policy, deny by default for network (a deliberate change from health's open WebFetch, decision 2026-11-04; house
  lookups get an allowlist), and rely on the agent sandbox rather than parsing shell. Hooks prevent accidents; they are not a
  sandbox, and standing agent sessions can run in bypass mode, so no guard claim here is stronger than "accident prevention".
- **Review rounds found real bugs but also churn.** health's history has "Review round 13" style commits on prose
  skills. Gate: panel on code and policy changes; docs get one editor pass.
- **Concurrent writers need compare-and-swap, not locks.** health decision 2026-11-15/21: `make save` pushes only
  forward, git is the arbiter, a colliding save stops with nothing lost. Reuse as is.
- **Crash-safety.** health decision 2026-11-14: zero-byte loose git objects after a crash broke every run; set
  `core.fsync=committed`. Part of `make install`.
- **Assume the repository is public.** Visibility is not a control: everything tracked in plain text is world-readable, and
  anything private is in a sealed bundle (T1, T2) or the password manager. A repository that holds plain private data is an
  incident whatever its setting (fresh repo, purge, rotate: health `docs/security.md` "Incident" is reusable text).
- **Handoff files rot.** health `docs/handoff.md` and laptop-setup `docs/handoff-*.md` carry dated snapshots; the
  foundation does not track them (see the table).
- **Agent permission modes must not be committed** (laptop-setup global rule); health already omits `defaultMode`.
- **Vendored, hash-pinned tooling over fetch-at-run** (laptop-setup `collections-dist/`, health
  `requirements-dev.txt` with hashes).
- **Copied config drifts.** The AI-trailer strip regex lives in three places and one copy already differs
  (laptop-setup `.githooks/commit-msg`, claude-skills `.githooks/commit-msg`, the global git template); markdownlint
  config is copied three times; commit conventions forked (laptop-setup "Scope: noun phrase" vs claude-skills
  conventional commits). These are the first things the template owns, with a sync-check test.
- **Avoid hash baselines for everything.** `*.sha256` files touch 119 of 978 laptop-setup commits and are a
  merge-conflict magnet (`docs/multi-machine.md` ground rule 1). Use them only where an attack on the file matters
  (the engine); one sanctioned entry point (`make`) matters more than hashing every script.
- **Agents must not need touch or sudo.** Split every action into an agent part and an owner-only part and record the
  latter durably (`docs/todo-here.md`, `docs/owner-todo.md`); a prompt an agent causes is a bug
  (a question dialog freezes an unattended session).
- **Keep the agent file small.** laptop-setup measured 6.3 of 17.5 KB of CLAUDE.md as material no agent acts on
  (`docs/agent-config.md` finding 6). `AGENTS.md` = what an agent acts on; the rest is linked.
- **Vault pain to design around** (laptop-setup `docs/shared-vault.md`): scdaemon holds the card and breaks the age
  plugin silently; newer firmware needs a PIN-protected TDES management key first; two different PINs (FIDO2 vs PIV);
  a removed key still opens old commits. `make check-setup` (health) checks these first.
- **Trust anchor.** health's answer is per-computer approval: each computer keeps the recipients it approved, `make lock`
  refuses a key added elsewhere until it is approved there, and the owners compare a printed fingerprint (`docs/upkeep.md`
  Keys). Another approach verifies signed history instead. Foundation default: health's approval plus fingerprint check,
  protected `main`, and optional signature verification. Git author names prove nothing and are not used.
- **Three age wrappers already exist** (health `seal.py`, laptop-setup `scripts/vault-*.sh`, and one more). The engine's seal module replaces all three over time.

## 2. Foundation shape: template plus vendored engine

The shared parts are a copier template, `dfarrell07/repo-foundation`, whose payload includes the engine vendored into each
repository (`tools/foundation/`, `.githooks/`, workflow, `foundation.mk`, and the shared docs listed in `foundation.manifest`).
Each project owns `policy.toml`, the project rules in `AGENTS.md`, and its own `tools/<project>/`. `make drift` checks the
shared files against `foundation.manifest`; they change only through the template (`copier update`), never by editing them here.
The options considered (shared library, plain template, submodule, monorepo) and the update procedure are in the template's
README. Reasons in one line: hooks must not fetch code at commit time, and copies that never update are how health and
laptop-setup drifted.

## 3. Repository layout (house)

```text
house/
  AGENTS.md  CLAUDE.md  README.md  policy.toml  Makefile
  .copier-answers.yml           # template commit
  .githooks/  .github/workflows/
  .claude/settings.json  foundation.mk  foundation.manifest
  tools/foundation/             # vendored engine (identical across repos; foundation.manifest is the drift check)
  tools/house/                  # project code: validators, exporters
  schemas/                      # kinds.toml: the closed schema of every element kind (versioned by kinds_version)
  docs/                         # owners-guide.md, spec-format.md, foundation.md, decisions.md, security.md, keys-runbook.md, ...
  houses/
    first/                 # one directory per house; ids are slugs, never addresses
      house.yml                 # id, uuid, name, schema_version
      retired.yml               # ids that may never be reused
      spec/                     # as-built spec: plain, tracked, any *.yml (section 5, docs/spec-format.md)
      states/                   # future states and change sets (section 5, docs/spec-format.md)
      sealed/human.age          # identifying and sensitive data (YubiKeys + recovery only)
      sealed/human.recipients   # public age keys for that bundle
      sealed/agent.age          # only what agents need (YubiKeys + the agent key)
      sealed/agent.recipients
      # originals (photos, scans, manuals) live outside the checkout (`$HOUSE_ORIGINALS`), never tracked, denied to agents
```

Multiple houses from day one: nothing outside `houses/<id>/` names a house; each house has its own recipients so a
sealed parts can have different audiences (a bundle's own `.recipients` file; no repo-level default, so nothing is
opened by accident). The plain tier is one leak scope per repository: a house shared with a different audience gets its
own repository from the same template. Tools take `HOUSE=<id>` and default to the only
house present.

## 4. Data tiers and encryption

Tier names are those of [security.md](security.md); the password manager sits outside the repository and has no tier number.

| Tier | Holds | Where | Who/what can read |
| --- | --- | --- | --- |
| T0 public | schemas, tools, geometry and systems of the spec, decisions, change sets | tracked, plaintext, in the public GitHub repo | everyone. Only what you would publish: a real house's plan is plain only when its owners accept that ([owner-decisions.md](owner-decisions.md) 1). Outside review panels get code, schemas and the fixture house only, never `houses/<real-id>/` (an AGENTS.md rule; no tool checks it) |
| T1 sealed for agents (planned; no working agent path yet) | only what an agent needs, agreed by both owners | `sealed/agent.age` | the agent age key, and the owners' YubiKeys |
| T2 sealed for people | address, parcel and account numbers, alarm and door codes, contacts, insurance, photos and scans index | `sealed/human.age` | holders of an enrolled YubiKey, and the offline recovery key |
| T2, its own bundle | the inventory: which containers and items are where (needs template v0.5.5 or later; never open to agents) | `sealed/inventory.age` | the same keys as `human.age`; kept apart so finding a cable does not decrypt the codes |
| manager (no tier) | logins, the manager's own recovery codes, the agent key itself (never the age recovery identity) | password manager (design not final) | humans; agents only through `agent-cred` (the owner's credential helper for agents) |

Why geometry is T0 and not sealed: reviewable text diffs of the spec are the point (change sets, CAD export). Sealed,
never plain: address, georeference (latitude/longitude, true-north angle, elevation above sea level, the lot outline), and
security-relevant kinds (alarm, cameras, safe, valuables, access points and their codes). Slugs must not be place names
(`first` is a working label, and no tool checks it; the rename is cheap before any data exists).
Exporters add georeference only to sealed exports. The scan for sealed-only fields (`policy.toml [spec] sealed_fields`) reads keys only; a value-shape scan warns on
secret-looking values and never fails. The tracked-file policy (health's `[files] allow/deny`) rejects address-like and code-like fields from T0 by schema
(a kind marked `sealed = true` in `schemas/kinds.toml` may not appear in plain files; a plain element cannot refer to one,
a sealed element may refer to plain ones). Only the inventory checks those references today (`make inv ARGS=check`); no tool
cross-checks the other sealed bundles against the plain spec.

**Mechanism: age, no custom crypto.** Same as health: `age` with `age-plugin-yubikey`, one
recipient line per key in a tracked per-bundle `sealed/<bundle>.recipients` file, so keys are added or dropped independently.
Sealing needs no
secret; opening needs a YubiKey (PIN and touch).

**Key management and recovery (designed for loss):**

1. Enrolled recipients: the owner's primary and spare YubiKey, the second owner's primary and spare (their choice whether they
   holds a key; open question, section 8), plus one **recovery recipient**: a plain age identity generated once on
   an offline machine, passphrase-encrypted (`age -p -a`) and printed on paper; the passphrase is memorized or kept apart from it,
   never in the manager. `agent.age` deliberately has no recovery recipient (rebuilt from `human.age`). It is never stored in any
   password-manager
   tier, so a manager breach cannot open `human.age` (the agent key, which sits in the manager, opens only `agent.age`). Keep
   copies in two places away from the house (a bank box, a
   relative), and test a restore yearly, offline. No single lost key locks anyone out.
   PIN and touch are properties of each key's age slot: `make add-yubikey` sets PIN once and touch always explicitly.
   Management key: on firmware 5.7 and later the default PIV management key is AES192 (3DES on older firmware).
   `age-plugin-yubikey` replaces a default management key by itself with a random one stored on the key behind the PIN. A
   custom management key that is NOT PIN-protected is unsupported by the plugin, so before the first `make add-yubikey` the
   owner checks the key's state in Yubico's `ykman` tool (`ykman info`, `ykman piv info`) and does not set a custom,
   unprotected management key. An agent runs none of these commands.
   A recipients file is approved per computer: `make approve` shows only the keys ADDED, CHANGED or REMOVED since the last
   approval on that computer (the first approval shows all), each with a short fingerprint (12 hex characters of the sha256
   of the key line) to compare out loud with the other owner, and asks for `yes`. `unlock` and `seal` refuse until the
   current file is approved. The approval list (`approved.json` in `~/.config/house/`) is outside the repository, and author
   names are never the trust anchor.
   The tracked `<bundle>.sealed-to` sidecar (hashes of the recipients and the ciphertext) is a consistency check that catches
   a swapped key or a stale ciphertext; it is not authentication, since anyone who can write the repository can rewrite it.
2. Add a key: plug in, `make add-yubikey`, `make approve`, `make unlock B=human`, `make seal B=human` (a changed recipients
   file re-wraps the data), `make lock B=human`. Lose one: delete its line and run the same steps. Old ciphertext in git
   history still opens with the lost key, so a lost key also means rotating
   whatever secrets the bundle held (door codes), not only re-sealing.
3. Owner-only steps (enrollment, recovery generation, key removal) are never agent steps; they are written for the first owner as
   `make` targets plus `todo-here` entries.

**Agent access, least privilege and revocable.**

- Default: agents see T0 only, in every checkout and on hosted sessions.
- Agents that need sealed data would run on a records machine where a human unlocked **only `agent.age`** into the ignored
  `houses/<id>/unlocked/agent/`. `human.age` is unlocked only while no agent session runs: `make unlock B=human` refuses when
  `CLAUDECODE` is set, when an agent program (`claude`, `codex`, `agy`, `gemini`, also started through node or npm) shows in
  the process list, or when the process list cannot be read. Agents run as the same user, so this is accident prevention, not
  isolation. Session logs keep plaintext an agent reads (`cleanupPeriodDays` 14 or less).
- The flow, for either bundle: `make approve` (keys changed), `make unlock`, edit, `make seal`, `make lock`. Both owners edit
  the same bundle: `seal` refuses when the `.age` file changed since your unlock, or is unmerged in git, and the runbook says
  what to do by hand. `seal`, `unlock` and `lock` take one lock per house, so two runs cannot interleave.
- Deny rules for `approved.json`, the identity files and `houses/*/unlocked/` are in `.claude/settings.json` (see
  [guard.md](guard.md)); `HOUSE_CONFIG` and `HOUSE_IDENTITY` can move those files elsewhere, so a rule must follow where they
  point. Consequence: an agent cannot read an unlocked agent bundle in this repository, so the agent tier has no working path
  yet; agents never unlock.
- **Agent bundle** (may be empty): only data an agent needs lives in `sealed/agent.age`, readable by an **agent age key**
  that sits in the agent tier (a separate manager project for agents). The key reaches disk,
  environment and session logs when used. Revoke: drop the recipient, re-seal, and rotate every secret `agent.age`
  held (old versions in history stay open to the old key). The agent never holds the YubiKeys' access, and never
  sees `human.age`.
- No agent enrolls hardware or reads the personal password-manager tier; hooks make an accident unlikely, and the agent tier is the
  only manager access an agent has.
- Bundles are single-writer (one records computer, like health's `make save`); no merge of `*.age` is defined.

## 5. Specification model (future CAD, Unreal, versioned futures)

Chosen: **text YAML files, SI units written explicitly, stable ids, validated against a closed schema in `schemas/kinds.toml`**.

- **Format.** One concept per file, YAML (comments allowed, diffs per line, no custom parser). Rejected: IFC/STEP as
  the authored form (open ISO 16739 but poor for diffs and hand edits; it is an *export* target), FreeCAD/Revit/SketchUp
  binaries (opaque to git and to agents), a database (not reviewable), GeoJSON alone (2D, no systems).
- **Units are in the value.** `width: 0.91 m`, `circuit: 20 A`, `flow: 8 L/min`; each schema field declares one
  dimension (length, current, flow) and a validator checks dimension, not just syntax. The value is kept **as written**
  (`36 in` stays `36 in`, so an imperial build loses nothing) and SI is derived; the unit parser is custom code with
  tests. Rejected: bare numbers with a file-level unit (lost on copy). Open alternative, decided before the first
  schema: unit-suffixed keys (`width_mm: 914`); chosen against because mixed units per field are legitimate.
  Files are YAML 1.2 loaded with `safe_load`, with the schema forbidding bare `no`/`on`/sexagesimal-looking scalars.
- **Closed schema.** `schemas/kinds.toml` is the schema (our own small checker, `tools/house/spec.py`; no JSON Schema).
  Each kind has a prefix, `required` fields and typed `fields`: a quantity of one dimension with `min`/`max` (a negative
  value needs an explicit `min`), a reference to a kind prefix, an enum, text, a whole number, or a nested item with its
  own closed schema. Any field may be a list (`many = true`); reference lists are checked element by element and refuse
  duplicates. An undeclared key is an error that names the file, line, element and the closest declared field; free-form
  keys start with `x-` and are still scanned for sealed words. Every kind also has `name` (display text, free to change
  while the id stays), `status` (`existing`, `new`, `demolish`: the phase of the element) and `notes`. `kinds.toml` itself is
  validated first (unique lowercase prefixes, references to real prefixes, typed fields, no field named with a sealed
  word in a plain kind) and carries `kinds_version`; a change that alters what valid files look like bumps
  `schema_version`. Kinds above the level: `buildings` (every level names one), `zones` (rooms grouped for hvac, fire,
  Home Assistant or work areas). `fixtures` is now `equipment` (prefix `eq`), so the name no longer clashes with the
  `fixtures/` test folder.
- **Sealed kinds and the word list.** A kind with `sealed = true` (cameras) lives only in sealed bundles; a plain file
  holding one is an error naming the kind. The sealed-word list of `policy.toml` is a backstop on keys the schema does not
  declare (and on `x-` keys, `house.yml` and other plain YAML); declared fields of plain kinds are checked once, in
  `kinds.toml`, against the same words.
- **Retired ids.** `houses/<id>/retired.yml` lists ids that were removed (`id`, optional `on` and `by`); a live element
  with a retired id is an error, and `new` refuses one.
- **Reading and scaffolding.** `python3 -m tools.house show ID` (the element and what refers to it), `refs ID`, `list [KIND]`
  and `new KIND ID` (a stub whose required fields hold `TODO`, which fails `check` until filled in); `make show|refs|list|new`.
- **Stable ids.** `<kind>-<slug>` (`rm-kitchen`, `wall-n-01`, `cir-07`, `eq-sink-kitchen`), unique per house, never
  reused or changed. Cross-references use ids only. IFC GlobalIds are derived (UUIDv5 of the house's fixed `uuid` in `house.yml` +
  element id, so renaming the slug changes nothing), so
  re-exports and re-imports keep identity. Rejected: UUIDs everywhere (unreadable diffs).
- **Also modelled from the start** (exporters later): levels, slabs, roofs, stairs, ceilings and sloped heights,
  foundations, sill and head heights, door swing and handing, explicit room outlines, materials and appearance
  references.
- **Geometry** is parametric and relative: a local origin, project north and relative elevations per site and per level
  (the transform to real-world coordinates is sealed; `site.yml` in plain `spec/` holds only local frames),
  walls as centerline polylines with thickness and height, openings placed by offset along a wall, rooms by bounding
  walls. Enough for generated plans, IFC and glTF/USD solids without storing meshes. Meshes and scans are originals in `private/`,
  referenced by id and hash.
- **Systems as graphs**: electrical (service, panel, breaker, circuit, device, load in W) and water (supply, valve,
  pipe with diameter and material, fixture, drain, fall) as nodes and edges, so checks are graph checks (built; [spec-format.md](spec-format.md)).
- **Contents** are two levels. Furniture (`furnishings`, with optional `products`) is part of the plain spec: room, position,
  rotation and size, drawn in the plan and checked against walls. What is stored in it (`containers`, `items`) is the sealed
  inventory, where `in` names a room, a piece of furniture or a container ([spec-format.md](spec-format.md)).
- **Exports** (built: JSON, SVG and DXF floor plans, a glTF model, an IFC4 model and CSV quantities; the other formats are not; generated, never edited, git-ignored or in `build/`): IFC4 (ISO 16739-1:2018; 4.3 a later option), written
  as STEP text with the standard library, DXF/SVG plans, glTF and USD for Unreal (its glTF and USD importers; IFC
  only where the engine version supports it, to verify), CSV bills of materials. Exporters live in `tools/house/` and
  are tested on a fixture house.
- **Versioned future states and change sets** (built: `add`, `set`, `remove` on the as-built spec or another state; `move`, a
  git tag as base and `checks:` are not, see [spec-format.md](spec-format.md)). `states/<state-id>/state.yml` names a base (as-built, git tag, or another
  state) and lists change sets in order; `states/.../changes/<cs-id>.yml` holds operations by stable id (`add`, `set`, `remove`,
  `move`), each recording the value it expects so applying fails on a mismatch (compare-and-swap, as in `make save`),
  plus `intent`, `rationale`, and `checks:` it must pass. Applying yields a derived spec, never stored. Git tags
  mark real-world milestones ("as-built 2026-12"). Rejected: a git branch per future (cannot compare many futures
  side by side), a full copy per state (drift), JSON Patch by path (breaks when files move; ids do not).
- **Physical checks** run on the derived spec: structural span and opening rules, clearances and door swings, egress,
  circuit load vs breaker, panel capacity, pipe sizing and fall, plus *implications* (what else a change touches via
  the id graph). Code compliance is flagged as "needs a professional", never claimed.
- Deferred, not blocked: building what is not marked built is out of scope; the layout, id and unit rules are what must not change
  later. A `schema_version` in every file lets migrations be scripted, rewriting change sets and states with it.

## 6. Agent workflow (all repos)

- `AGENTS.md` first, `CLAUDE.md` = `@AGENTS.md`; no `defaultMode` committed.
- Commits: `--signoff`, no AI attribution, no sensitive facts in messages or branch names (health rule 9).
- Gates: `make gate` = lint + tests + policy check, the same in hooks and CI; CI uses SHA-pinned actions and hash-locked dev
  requirements (health `lint.yml`).
- Review: delegate panel (`--diverse 3`) and an opus reviewer on code/policy changes; panels receive structure and code,
  never sealed or private data and never real house geometry (a fixture-only worktree or export, not a path filter); findings are
  leads to verify.
- Branch protection on `main`; merge after panel and green CI; linear history.
- Handoff via `agent-handoff`; durable decisions in `docs/decisions.md` with a date and owner.

## 7. Plan

Done: the design, the house repository with its fixture house and schema, the template and the sealed-bundle engine. Next: health
adopts the template with `copier update` PRs, each gated by health's own checks (coordinate with its sessions first); then the
geometry, measurement and evidence items in [decisions.md](decisions.md).

## 8. Open items for the owner

All in [owner-decisions.md](owner-decisions.md): the room layout tier, trust-file approval, consent to a public repository,
email privacy, agent keys and the second owner's YubiKeys. The recovery recipient is the owner's offline step
([keys-runbook.md](keys-runbook.md)). The agent tier design is not final; section 4 follows it and nothing here depends on its details.
