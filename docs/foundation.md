# How the house repository is designed, and why

Goal: one design for the owners' project repositories (health first, house second), written to be public, worked on mostly by
agents and shared by two owners. Not a goal: a framework.

This file holds the reasons. The rules agents act on are in [AGENTS.md](../AGENTS.md), what owners do in
[owners-guide.md](owners-guide.md), how to write a spec in [spec-format.md](spec-format.md), dated choices in
[decisions.md](decisions.md) and what is still open in [owner-decisions.md](owner-decisions.md).

## 1. The pattern

A project repository is five things, always in the same places:

| Part | Where | Rule |
| --- | --- | --- |
| Agent contract | `AGENTS.md` (`CLAUDE.md` is one line: `@AGENTS.md`) | what an agent acts on, nothing else; the rest is linked |
| Decisions | `docs/decisions.md` | knowledge lives in git, never in agent memory; handoffs are per session and not tracked |
| Policy | `policy.toml` | one file says what may be tracked, what is sealed and which hosts agents may reach; the hooks, the guard and CI all read it |
| Engine | `tools/foundation/`, `.githooks/` | hooks, sealing, guard, scans: the same code in every repository |
| Data | plain tracked files, sealed `*.age` bundles, ignored working copies | the tiers of section 4 |

What this is built on, learned in the health and laptop-setup repositories:

- **Assume the repository is public.** Visibility is not a control. What is private is in a sealed bundle or the password manager;
  plain private data in a repository is an incident, whatever its setting.
- **Hooks prevent accidents; they are not a sandbox.** Matching command words cost the most rounds of fixes there, so the guard
  stays small: it blocks by tool and path, and the network by default. An agent may run in bypass mode, so nothing here claims
  more.
- **Agents need neither touch nor sudo.** Every action is split into an agent's part and an owner's part. A prompt that an agent
  causes is a bug, because it freezes an unattended session. A permission mode is never committed.
- **Writers compare and swap, they do not lock.** A save that meets another one stops with nothing lost: `make seal` and the
  change sets of a future state both work so.
- **Copied configuration drifts.** What repositories share is owned by the template, with a check. Hashes are kept only where an
  attack on the file matters (the engine), since they conflict on every merge.
- **Git author names prove nothing.** Trust starts at the keys that each computer approved, after the owners compared
  fingerprints.
- **A crash must not corrupt git.** `make install` sets `core.fsync` to `committed`.

## 2. The template

The shared parts come from a copier template, `dfarrell07/repo-foundation`, vendored into each repository: a hook must not fetch
code at commit time. `foundation.manifest` lists the files, and `make drift` checks them. They change only through the template
([keys-runbook.md](keys-runbook.md), "Update the foundation"), never here. The project owns `policy.toml`, `Makefile`, `AGENTS.md`
and `tools/house/`.

## 3. Layout

```text
houses/<id>/
  house.yml            id, uuid, name, schema_version
  retired.yml          ids that may never be used again
  spec/                the as-built spec: plain, tracked, any *.yml
  states/              future states and their change sets
  studies/             how states compare under assumed loads
  sealed/              <bundle>.age, <bundle>.recipients (public keys) and <bundle>.sealed-to
  unlocked/            working copies of an unlocked bundle, ignored by git
fixtures/example/      a fictional house of the same shape
schemas/kinds.toml     the closed schema
tools/house/           checks, commands and exports
build/                 generated files, ignored by git
```

Nothing outside `houses/<id>/` names a house. The id is a working label, never an address or a place name; no tool can check that.
Each bundle has its own recipients, with no default for the repository, so nothing is opened by accident. Original photos, scans
and manuals live outside the checkout. A house for another audience gets a repository of its own, since the plain files of one
repository are one leak.

## 4. Data tiers and encryption

| Tier | Holds | Where | Who can read |
| --- | --- | --- | --- |
| T0 public | schema, tools, decisions, and of a real house what its owners accept ([owner-decisions.md](owner-decisions.md) 1) | plain files | everyone |
| T1 sealed for agents (planned) | only what an agent needs, agreed by both owners | `sealed/agent.age` | the agent key and the owners' YubiKeys |
| T2 sealed for people | address, parcel and account numbers, alarm and door codes, contacts, insurance | `sealed/human.age` | the owners' YubiKeys and the offline recovery key |
| T2, its own bundle | the inventory, so that finding a cable does not decrypt the codes (needs template v0.5.5 or later) | `sealed/inventory.age` | as `human.age`; never agents |
| none | logins, the agent key; never the recovery key | the password manager | people; agents only through `agent-cred` |

**Why the layout is plain.** Diffs that can be reviewed are the point of a written spec. Address, georeference (latitude,
longitude, true north, height above sea level, the lot outline) and what guards the house (alarms, cameras, safes, locks) are
never plain. No output carries a georeference. The checks behind this read the names of kinds and fields, never values: see "The
gate is a backstop" in [AGENTS.md](../AGENTS.md). A sealed element may refer to plain ones, but only the inventory checks that
today.

**Why age.** No cryptography of our own: `age` with `age-plugin-yubikey` and one line per key, so keys come and go one at a time.
Sealing needs no secret; opening needs a YubiKey, its PIN and a touch.

**Keys are planned for loss.** Each owner is to have a primary and a spare YubiKey ([owner-decisions.md](owner-decisions.md) 5b).
One recovery key, made offline, is printed with its passphrase kept apart; it is in no password manager, so a breach of one cannot
open `human.age`. `agent.age` has no recovery key, because it can be made again from `human.age`. A key that is lost still opens
the old ciphertext in git, so losing one means changing the secrets it could read, not only sealing again. Each computer keeps the
list of keys it approved outside the repository, and `unlock` and `seal` refuse any other. The tracked `.sealed-to` file only
catches a swapped key or stale ciphertext: whoever can write the repository can rewrite it. Before the first `make add-yubikey` an
owner looks at the key with `ykman piv info`: the plugin replaces a default management key itself, but cannot work with a custom
one that is not protected by the PIN. The steps are in [keys-runbook.md](keys-runbook.md).

**Agents see T0 only.** They never unlock and never enroll a key. `make unlock B=human` refuses under an agent session, while an
agent program runs, or when it cannot tell; agents run as the same user, so this prevents accidents and is no isolation.
`.claude/settings.json` denies them the unlocked files too, so the agent bundle has no working path yet. If it gets one, a person
unlocks it, and revoking an agent means dropping its key, sealing again and changing every secret the bundle held.

## 5. The spec

YAML text files, sizes with their unit, stable ids, checked against a closed schema. [spec-format.md](spec-format.md) says how to
write one; this is why it is so.

- **Text, not a model file.** It can be compared line by line and edited by hand. IFC, FreeCAD, Revit or SketchUp files, a
  database and meshes were rejected as the thing people edit; IFC, DXF and glTF are generated from the spec, never edited.
- **Units in the value.** `width: 0.91 m` survives being copied, and `36 in` stays `36 in`, so an imperial building loses nothing.
  A unit for the whole file gets lost on copy, and a unit in the key (`width_mm`) forbids mixing. A field has one dimension, and
  arithmetic is in exact fractions.
- **Strict YAML.** Only `true` and `false` are booleans, and dates and `1:30` stay text. Aliases, tags, repeated keys and keys
  that are not text are refused, so nothing hides from the scan for sealed words.
- **A closed schema.** An unknown field is an error with the closest valid name, since a misspelled field that is ignored is worse
  than none. `schemas/kinds.toml` is read by a small checker of our own and is checked itself first. A change to what a valid file
  looks like raises `schema_version`.
- **Stable ids.** `rm-kitchen` can be read in a diff; a UUID cannot. The name of a thing may change, its id never does, so
  references, change sets and the GlobalIds in an IFC file (UUIDv5 of the house's `uuid` and the id) hold.
- **Two-dimensional, with heights.** A frame per level, walls as centrelines with a thickness, openings by their offset along a
  wall, rooms as outlines: enough for drawings and solid models without storing a mesh.
- **Systems as graphs.** Circuits and pipes name what feeds them, so what a valve shuts off and what a change touches can be
  worked out.
- **Facts only.** Nothing is guessed, a missing size stays missing, and a check refuses what cannot be true. Structure, load and
  building codes are for a professional, never claimed.
- **Futures are change sets.** Each operation records what it expects to find, so it fails instead of overwriting. A git branch
  per future cannot be compared with many others, a full copy drifts, and a patch by path breaks when files move.

## 6. How work gets in

`make gate` is the same locally and in CI, which pins its actions and packages by hash. A change to code or policy gets a panel of
independent reviewers, who see code, tests and the fictional house, never a real one; their findings are leads to verify. What may
be merged by whom is in [AGENTS.md](../AGENTS.md) and [trust.md](trust.md).
