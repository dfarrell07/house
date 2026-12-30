# Decisions

Owner choices a future agent should not undo without a new request, oldest first, with their reasons, the results of
[restore drills](restore-drill.md), and leaks ([SECURITY.md](../SECURITY.md)). No progress: what is built is in the other pages, what is still open in
[owner-decisions.md](owner-decisions.md). A decision that a later one replaced is left out, since git keeps the old text.

- 2026-12-15: The repository is public under dfarrell07. Privacy comes from age-sealed bundles and the password manager, never
  from visibility; it was audited and recreated from a clean history before going public. Houses are directories; `first` is a
  working label.
- 2026-12-15: The foundation is a copier template with a vendored engine ([foundation.md](foundation.md) section 2). This repository
  was built by hand as its first instance, and the template was extracted from it and health.
- 2026-12-15: Spec geometry is plain tracked text (YAML, units written in the value, stable ids). Identifying data and
  security-relevant kinds are sealed with age to YubiKey recipients plus an offline recovery recipient.
- 2026-12-15: Python packages are locked by hash, and `.claude/settings.json` denies agents the plaintext paths. None of this stops a
  determined agent ([guard.md](guard.md)).
- 2026-12-15: Each sealed bundle has a recipients file of its own. The human bundle lists a primary for each owner (the two owners each
  hold their own YubiKeys) plus one offline recovery key; the agent bundle holds agent keys only. Steps:
  [keys-runbook.md](keys-runbook.md).
- 2026-12-15: A tracked `<bundle>.sealed-to` holds the hash of the recipients the ciphertext was sealed to, so a key swap is caught and
  re-wrapped. It is a consistency check, not authentication. The unlock stamp binds the ciphertext too.
- 2026-12-15: The scan of a spec refuses explicit YAML tags and keys that are not ASCII, finds sealed words inside compound keys,
  and reads every plain YAML file of a house, whatever the case of its extension. Branch protection requires CI to pass.
- 2026-12-15: Sealing fails closed: `seal` refuses an unmerged `.age`, a run takes a lock per house, writes are atomic, and the
  check for agent programs refuses when it cannot tell, agents started by node included. Approval shows only changed keys, with
  fingerprints. `token`, `secret` and `ssid` are sealed words.
- 2026-12-16: `schemas/kinds.toml` is a closed schema and is validated itself. An unknown field is an error with the closest valid
  name, and so is a reference to what is not there. A reference is a single id unless its field says `many = true`.
- 2026-12-16: A kind may be `sealed = true`: plain files may not hold it and plain elements may not refer to it, while sealed ones may
  refer to plain. The sealed words of `policy.toml` guard undeclared and `x-` keys and the field names of plain kinds. Names such as
  `code_section`, `street_facing`, `pin_height` and `local_coordinates` stay refused: name the field
  [for what it is](spec-format.md#free-keys).
- 2026-12-16: Every kind has a display `name`, separate from the id, which may go stale, and a `status`. An id in `retired.yml` is
  never used again. The kind for fixtures is called `equipment` (prefix `eq`). Angles count in degrees, not radians.
- 2026-12-16: Geometry is lists of lengths in the level's local frame, with exact arithmetic and simple polygons only. An opening is
  placed by its `offset` along its wall. The rotation of a frame and north are sealed.
- 2026-12-16: A reading is an element of its own (`measurements`), and the newest must agree with the adopted value within its
  `tol`. There is no inline `±` syntax: one shape only. Its `by` is a fixed role (owner, family, contractor, inspector, surveyor,
  other), never a name; the list of roles is a reversible choice, to extend in `schemas/kinds.toml`.
- 2026-12-16: One `media` kind, whose `form` says which, not separate ones for photos and documents. Paths, names and metadata stay out
  of the plain spec.
- 2026-12-16: A system only groups its members; loads stay on devices and circuits. `export` prints deterministic JSON of the
  plain spec and refuses one that fails its checks. Derived values, such as the utilisation of a circuit, are shown, not enforced.
- 2026-12-16: Agents never unlock (the agent bundle has no working agent path yet, since unlocked files are denied to agents); a
  sealed fact told in chat goes nowhere; reviewers and side agents get the fixture house only; the gate is described as field-name
  checks plus a value-shape warning, not a classifier.
- 2026-12-16: Private-word screening covers tracked file content, file names and history (`tools/house/words.py`,
  `make words-init|words-check`), on top of the shared scan of commit messages and web requests. The list stays untracked.
- 2026-12-16: A change to who can read the data needs an owner hardware-key signature, checked from the base branch
  ([trust.md](trust.md)). It does not need a second GitHub account, so it works before owner decisions 2 and 3.
- 2026-12-16: The open owner decisions are switches in `policy.toml [decisions]`; `open` is the careful or unchecked state, not an
  answer, and the fictional house runs with the recommended ones. `alarms`, `safes` and `locks` are sealed kinds (decision 1
  option B; sealing more is safe to do early).
- 2026-12-16: `docs/foundation.md` keeps the house design; template mechanics point to `repo-foundation`; tier names follow
  [security.md](security.md) (T0 public, T1 agent bundle, T2 human bundle, password manager outside the tiers).
- 2026-12-16: A future state is ordered change sets, not a copy of the spec. Each operation is compared with the value as written
  before it is applied, and `remove` expects the whole element, so a change that no longer fits fails. The result passes the
  as-built checks.
- 2026-12-16: Agents get no access to the inventory, neither reading nor changing it, everyday items included: `make inv`
  refuses a real house under an agent session and the bundle holds the owners' keys only. A tier agents may open is not
  built; asking for one means an owner loosening a deny rule, so it is the owners' call.
- 2026-12-22: PRs 18 to 22 touched protected paths. The repository owner told the house agent to merge them, so the second owner's
  approval was not obtained; this records it and does not change the rule.
- 2026-12-22: The Trust check runs in `workflow_run` after CI, not in `pull_request_target`, which GitHub has blocked in public
  repositories since 2026-12-02 ([trust.md](trust.md)).
- 2026-12-22: A change set checks fields as written, right after its operations; `state.yml` checks derived values, of the
  finished state. Quantities compare in SI. Messages name ids and fields, never values.
- 2026-12-22: A curved wall is its `path` with `bulges`, one signed length per segment: how far the arc bows from the chord, `0 m` for a
  straight one. Lengths, checks, drawings and models all follow the same arc, drawn in short pieces.
- 2026-12-25: `dxf` is ASCII DXF release 12 in millimetres: it has no field for the unit, but nearly every CAD program opens it.
  `ifc` is IFC4 text written with the standard library, so nothing new is pinned.
- 2026-12-25: Roofs are planes of one pitch over an outline, and their heights are of the underside. Pipes are one `branch_of` tree
  toward the street. Checks refuse contradictions only, never a breach of a building code.
- 2026-12-25: An unmarked element takes the status of its wall, level or building. What stays or is new is measured against the
  house as it will stand, what is to be demolished against the house until then. The glTF is the house as it will stand; the plan,
  DXF (own layers) and IFC (`Status`) show both.
- 2026-12-26: A wall rises only to the roof it names in `up_to`; nothing is guessed from what is above it. In the 3D model a slab
  stays whole and the walls and stairs of its building give way. A stair that lacks a hole in a slab is shown, not refused. A
  ceiling is the underside of a roof over its room, the lower of two counts, and the room's volume and the check on furniture
  follow it.
- 2026-12-26: Agents merge reviewed, green pull requests themselves, `tools/house/`, `schemas/` and most docs included, and the
  Trust approval check no longer asks for a signature there. Keys, sealing, the `Makefile`, the guard, hooks, CI, pins, the policy
  and the trust check stay with the owners ([trust.md](trust.md)). The repository owner decided
  this and told the house agent to merge PRs 48 to 52; the second owner was not asked.
- 2026-12-29: The repository owner's approval alone is enough for a protected change (owner decision 2: B); it no longer waits for
  the second owner. Agents still never approve one. The keys, who can open the sealed data, and decisions 3 and 5 are unchanged.
- 2026-12-30: Studies compare states under loads and assumptions written as ranges with a source. A small solver of our own works them out,
  so that everyone gets the same bytes and CI tests what is used; `--verify` holds it against OpenSees, which is installed by hand. No
  number has a default, a state whose frame is incomplete or that nothing holds gets no figures, and an answer is an estimate to discuss
  with a structural engineer, never proof that a support is safe.
- 2026-12-30: What comes and what goes is said in one way: a future state adds and removes elements, and nothing has a `status`. `new`
  and `demolish` follow from the state, held against the house as built; the checks run on what a state leaves. This replaces the
  decision of 2026-12-25 on an unmarked element.
