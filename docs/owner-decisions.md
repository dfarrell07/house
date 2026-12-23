# Open owner decisions

Five decisions only the two owners can make (decisions 1 and 5 each have two parts, 1b and 5a/5b, and a small sixth comes
last). Each section stands alone: read it, pick an option, and write the letter on its "Decision" line.

How this works:

- Until a decision is filled in, agents change nothing it covers, and never treat a blank as consent.
- To decide: edit the "Decision" line in a pull request (letter, date). The other owner approves it, in conversation or on the
  pull request. Then the result moves into [decisions.md](decisions.md) with the date.
- The repository is public; privacy comes only from encryption. "Plain" below means readable by anyone, forever, including old
  versions. "Sealed" means stored only in an encrypted `.age` file that needs an owner's YubiKey to open (or the offline recovery key).
- Each answer is also one line in `policy.toml [decisions]` (5a has no switch; 5b is the `[keys] owners` list). Until a line is
  set, the layout, fingerprint, consent and furniture checks behave like the most careful option, and the review and email
  checks are off. Changing that line needs an owner's hardware-key
  signature ([trust.md](trust.md)); agents never do it.
- Decisions 2 and 3 involve a GitHub handle or name that would appear in public files or reviews; those are the only places
  personal details are asked for.

| # | Decision | Waiting on it | Recommended |
| --- | --- | --- | --- |
| 1 | What of the real house's layout is plain text | every real room, plan and the beach house | B |
| 1b | Whether file fingerprints are plain | photos, permits, manuals in the real spec | a |
| 2 | Who must approve changes to the trust files | a second pair of eyes on access changes | A, after 3 |
| 3 | Whether the second owner is named in a public repository | owner 2's commits and reviews on GitHub | B until answered |
| 4 | Hiding the owners' email addresses | stopping new exposure; cleaning history | A now, B soon |
| 5a / 5b | Agent keys; the second owner's YubiKeys | the agent file; owner 2 opening the human file | A / A |
| 6 | Whether plain files may say what furniture is | nothing; the real house stays at shape and size | size |

## 1. How much of the real house's layout is plain text in the public repository?

**In plain words.** A written plan is only useful if people and tools can read it: reviewable changes, drawn floor plans, checks
that rooms and doors agree. But a complete plan in a public repository also tells a stranger where things are in the house.
The question is which parts of the real house go in readable files and which only in locked ones.

**What it blocks.** Everything about the real house beyond its name. While this is open, `make check` refuses any real-house
file except an identity stub (an id, a name, a random uuid) and empty spec files. So no rooms, levels, walls, openings, floor
plans, 3D models, future states or inventory can be written for the real house, and the planned second house (the beach
house) waits too: a real house with any content fails the check. Agents stop there on purpose; `policy.toml` is not loosened to
get around it.

**What exists today.**

- The fictional house `fixtures/example` runs with the recommended answers, so everything below works and is tested on it:
  rooms, walls, openings, plans, glTF, states, exports.
- The schema already seals cameras, alarms, safes, locks, containers and items (kinds with `sealed = true`): a plain file may
  not hold one, and a plain element may not refer to one.
- `policy.toml` already refuses plain fields such as address, coordinates, `lot_outline`, alarm and door codes. No sealed place
  for a lot outline exists yet.
- The `layout` switch takes `B` or `C`. `A` is not a switch value, because it needs the policy itself loosened.
- Not built: tools that check, draw or export a spec that exists only sealed.

**Options.**

- **A. All geometry plain**, including devices and the lot outline. Changes: remove `lot_outline` and similar from the
  forbidden plain fields, and unseal the security kinds, in the schema and in the inventory rule in `tools/house/decisions.py`; this reverses the 2026-12-15 decision that security-relevant things are
  sealed, and needs a signature. Cost: least work, everything reviewable and drawable. Risk: the public repository holds a full
  plan and where the security devices are. It cannot be undone: old versions stay public.
- **B. Rooms, levels and openings plain; security devices and the exact lot outline sealed.** Changes: set `layout = "B"`
  (one signed line). The sealed kinds are already in the schema. A plain element cannot refer to a sealed one, so sealed
  elements are not checked against the plain ones for now (tooling for that is future work). Ids must not name security
  devices (an id such as `rm-safe-room` is public even if the element is sealed) and no id or name may hold a street or place
  name; the checks already refuse most of that. Cost: small; reviews and plans work on GitHub. Risk: the plan shows the layout,
  not what protects it.
- **C. The real house fully sealed; only the fictional example is plain.** Changes: set `layout = "C"`; the real spec lives
  only in `.age` files. Cost: most work and least review: GitHub CI checks only the example, changes to the real plan cannot be
  reviewed there, and tools to check or draw sealed specs would have to be built first. Risk: lowest exposure.

**Recommendation: B.** It is the closest to what the project already assumes, it keeps review and drawing, and what it
exposes is the layout a visitor would see anyway, not the devices. If either owner is unsure about one item, seal it: moving
something from sealed to plain later is easy, the other way is not.

**Sub-question 1b: file fingerprints.** Photos, manuals, permits and invoices are recorded by a SHA-256 fingerprint of the
file. Anyone who has the same file (a published manual, a permit copied from a public record) can hash it and confirm it
belongs to this house; a matched permit can tie the repository to a street address. The schema today allows every fingerprint in
plain files (option c); the check, while this is open, refuses them all (acts like b).

- **a.** Seal the fingerprints of photos, scans, permits and drawings; manuals and invoices stay plain. Changes: set
  `media_hashes = "a"`. A plain measurement can no longer point at a sealed fingerprint, so the measurement and evidence checks
  change (a modest schema and code change, not yet written). Cost: low.
- **b.** Seal all fingerprints. Same changes as a, a little more sealed data.
- **c.** Keep all plain. Nothing to build; a matched permit can name the address.

Recommended: **a**. While 1b is open the check acts like **b**, so nothing fingerprinted can be committed in plain by accident.

**Decision:**

## 2. Who must approve changes to the files that decide who can read the data?

**In plain words.** Some files decide who can open the sealed data, what is sealed and what agents may do. One owner, or that
owner's agent past its guard, could add a reader or loosen a guard, and the other would learn afterwards. The question is
whether GitHub itself should demand the second owner's review on those files.

**What it blocks.** Nothing else waits on it. Without it, the protection is the hardware-key signature on protected files
([trust.md](trust.md)) plus the rule in AGENTS.md that the other owner approves such a change. The house's pull requests 18 to
22 touched protected paths and were merged without the second owner's review, on the first owner's instruction (recorded in
[decisions.md](decisions.md)); a GitHub rule would have stopped that.

**What exists today.**

- The Trust approval check on pull requests: a protected change passes only with an owner's hardware-key signature. It reports
  but does not block until the owner adds a key to `trust/approvers` and protects `main` (both are the owner's steps, in the
  to-do list).
- `make codeowners A=<handle> B=<handle>` only prints the CODEOWNERS file for option A: GitHub enforces nothing until the
  repository owner sets the ruleset below. The `trust_review` switch makes `make
  check` insist on that file once A is chosen.
- An urgent change (a lost key must be removed) is itself such a change, so decide how that works. With option A and no bypass,
  the other owner must approve it quickly, or the repository owner changes the ruleset for a moment; without A, the owner who
  holds the key acts and tells the other.

**Options.**

- **A. Require the second owner's review on those files.** Changes:
  - a `.github/CODEOWNERS` file naming both owners for `*.recipients`, `*.sealed-to`, `policy.toml`, `schemas/kinds.toml`,
    `tools/`, `trust/`, `.claude/`, `.github/`, `.githooks/`, `Makefile`, `requirements*`, `.gitattributes`, `.gitignore`,
    `foundation.mk`, `foundation.manifest`, `.foundation-managed`, `.copier-answers.yml`, `AGENTS.md`, `CLAUDE.md`,
    `SECURITY.md`, `docs/foundation.md`, `docs/security.md`, `docs/guard.md`, `docs/keys-runbook.md`, `docs/decisions.md`,
    `docs/owner-decisions.md`, `docs/trust.md`, `docs/owners-guide.md` and `docs/restore-drill.md`;
  - repository settings, set by the repository owner: a ruleset that requires review from Code Owners (required approvals
    set to 0, so ordinary changes still merge alone), drops an approval when new commits are pushed and allows no bypass (otherwise the repository
    owner can merge past it);
  - the second owner added as a collaborator with write access, with their GitHub handle in the public CODEOWNERS file; their
    reviews are then visible under their account, so decision 3 must be answered first.

  Cost: a second pair of eyes on each trust-file change; those changes wait if one owner is away.
- **B. Keep the signature and the written rule, and rely on trust.** Changes: nothing. Risk: a mistaken or compromised session
  can change who has access with only the signature as a second check, and that check is not yet switched on.

**Recommendation: A**, after decision 3 is answered, with a written rule that an owner never merges a change to these files
that the other has not approved, and that agents never merge them. Until then each owner tells the other before such a merge.
Do the key and branch-protection steps for the Trust check now whichever you pick: they need no second account.

**Decision:**

## 3. Does the second owner consent to a public repository, and under what name?

**In plain words.** The repository is public. If the second owner commits, opens pull requests or reviews on GitHub, their
account name (and the email on their commits) becomes public. Commits cannot be taken back. Deleting the repository or
rewriting its history stops future exposure only: clones, forks and caches that already exist are not recalled, and GitHub
keeps pull-request references until GitHub Support removes them.

**What it blocks.** Decision 2 option A (it names the second owner's handle in a public file), and any commit, pull request or
review from the second owner's account.

**What exists today.** Only the first owner's account appears in the history. The `consent` switch, while open, behaves like B:
nothing names a second account. The repository was made public on 2026-12-15 on the first owner's decision.

**To answer, in writing (the second owner's to answer, revocable at any time).**

1. Do they consent to the repository being public?
2. Which GitHub account appears on pull requests and reviews (the handle is always shown): their own account or a separate
   pseudonymous one?
3. Which name and email appear in commits: their real name, or a pseudonym with a GitHub `noreply` address (an address that
   hides the real email)?
4. What may be public: plan geometry (decision 1), photo fingerprints (none by default, see 1b), names of people (none by
   default)?

**Options.**

- **A. Consent given, with a stated name and limits.** Changes: the answers go into decisions.md and `consent = "A"`; the
  second owner may commit, open pull requests and review on GitHub under the stated name. Cost: that name is public for good.
- **B. No consent yet.** Changes: nothing. The second owner decides in conversation and the first owner makes the commits.
  Cost: the first owner carries everything, and decision 2 option A waits.

If consent is withdrawn later, the owners agree what to purge, knowing it is a history rewrite with the limits above.

**Recommendation: B until the second owner answers.** It is theirs to give, and B costs only convenience, while A cannot be
reversed.

**Decision:**

## 4. Hide the owners' email addresses in the public history?

**In plain words.** A commit carries its author's and committer's email permanently. Merges made on github.com use the
account's email unless GitHub's privacy setting is on.

**What it blocks.** Nothing; it only grows more costly each week, because each new commit and branch adds to what a later
cleanup would rewrite.

**What exists today.** The exposure has already happened: of the 65 commits on main, 64 carry the first owner's personal email
as author or committer (the author, who wrote it, is the noreply address on most; the committer, who recorded it, is the personal address where a
merge was made on github.com while privacy was off), and the same holds on the other branches and pull-request references. The
`Signed-off-by` lines already use the noreply address. Once `email` is set to `noreply`, `make check` fails on any computer whose git
`user.email` is not a noreply address (a check of the setting, not of old commits); CI has no `user.email`, so it does not speak
there.

**Options.**

- **A. Turn on GitHub email privacy for both owners.** In GitHub Settings, Emails: tick "Keep my email addresses private" and
  "Block command line pushes that expose my email"; set git's `user.email` to the noreply address on each machine; set
  `email = "noreply"`. Cost: five minutes each. Limit: history already pushed keeps the old address.
- **B. Do A, and also recreate the history without the old address.** Changes: rewrite the repository's commits (65 on main,
  24 branches today, so cheap now and costlier each week) and replace the published copy by force; every clone must be re-cloned. It works only if it
  covers every branch, and old pull-request references stay fetchable until GitHub Support purges them (or the repository is
  deleted and recreated). Copies already made keep the old commits.
- **C. Do A and B, and use a separate pseudonymous GitHub account for this repository.** Changes: a new account owns the
  repository; the old repository is deleted. Gain: new work is not linked to the owners' accounts, though copies of the old history
  still are. Cost: the largest.
- **D. Leave as is.** Risk: the address is public, scraped for spam and phishing.

**Recommendation: A now for both owners, then B soon, while the history is short.** C only if either owner wants the repository
not to be linkable to them at all.

**Decision:**

## 5. Agent keys and the second owner's YubiKeys

Two separate choices; answer both.

**In plain words.** `sealed/agent.age` is an optional small encrypted file holding only what an assistant (an AI agent) would
need, agreed by both owners. The agent key that opens it is a file in the owners' password manager, not a YubiKey.

**What it blocks.** 5a: nothing today, since no agent can use the file yet (unlocked files are denied to agents); it decides how
the file will be set up once a path exists. 5b: the second owner opening the human file.

**5a. Who holds the agent key?**

What exists: `make agent-key OUT=<file>` can make a key file for it; the agent bundle is empty; under every option assistants work only with the
plain files.

- **A. One agent key per owner, both able to open the agent file.** Changes: two agent keys listed as recipients. Either owner
  can remove the other's key without creating and sharing a new one (the file is still re-sealed to the remaining key). Cost: two small files to keep safe.
- **B. One shared agent key.** Changes: one recipient. Cost: simpler; risk: neither owner can cut off the other's agents without
  re-encrypting for both.
- **C. No agent file until one owner asks for it.** Changes: nothing built. Cost: none now; the work is deferred.

Recommended: **A**; the agent file stays empty until both owners agree on each thing put in it.

**5b. Does the second owner hold their own YubiKeys now?**

What exists: `policy.toml [keys] owners` lists both owners, each needing a primary YubiKey for the human file
(`sealed/human.age`); the key runbook adds a spare for each and one offline recovery key. The 2026-12-15 entry in decisions.md
says both hold their own, so option B below would amend it. Enrolment is hardware work only the owners can do.

- **A. Yes, from the start.** Changes: two YubiKeys to buy and enrol. Cost: two keys to keep safe. Both owners can open the
  human file, and one offline recovery key backs both.
- **B. Later.** Changes: until then the second owner cannot open the human file. The checks require a key for every owner in
  the list, so this means removing the second owner from `[keys] owners` (a trust-file change under decision 2) and adding them
  back later. Risk: the first owner alone holds the keys; the offline recovery key is the backstop.

Recommended: **A**. If the second owner does not want a YubiKey yet, take **B** and write down a date to revisit.

**Decision (5a, 5b):**

## 6. May plain files say what a piece of furniture is?

**In plain words.** Furniture is drawn from plain data: form, size and position in a room. A name, a finish, a maker and a model
would also say what a room is used for and what is worth taking, and a public commit cannot be taken back.

**What it blocks.** Nothing. The real house simply cannot say more than shape and size until this is answered `full`.

**What exists today.** `furnishing_detail` in `policy.toml [decisions]`. While it is `open` it acts as `size`, which refuses names,
finishes, products, appliance links and descriptive ids for a real house (comments and the prose of a change set are not read).
The fictional example runs with `full`.

**Options.**

- **size.** Form, size and place only. Cost: plans show anonymous boxes. Risk: lowest.
- **full.** Names, finishes and products allowed in plain files. Cost: richer plans. Risk: the public repository says what is in
  each room, for good.

**Recommendation: `size`.** It can be loosened later; plain text cannot be taken back.

**Decision:**
