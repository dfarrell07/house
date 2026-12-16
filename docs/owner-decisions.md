# Open owner decisions

Five decisions only the two owners can make. Each section stands alone: read it, pick an option, and write the letter on its
"Decision" line.

How this works:

- Until a decision is filled in, agents keep to the recommended default only where it is cheap to undo, and never treat a blank
  as consent.
- To decide: edit the "Decision" line in a pull request (letter, date, your handle). The other owner approves it. Then the result
  moves into [decisions.md](decisions.md) with the date.
- Nothing here needs real data. The repository is public; privacy comes only from encryption, so every "plain" choice below
  means "readable by anyone on the internet, forever, including old versions".

Summary of recommendations: 1 B, 2 A, 3 no commits under the second owner's name until answered, 4 A, 5 A.

## 1. How much of the real house's layout is plain text in the public repository?

**The question.** The plain spec is what makes the project useful: reviewable diffs, generated floor plans, checks that rooms
and openings agree. But a complete plan also tells a stranger where things are in the house (entrances, which room is where,
where the valuables might be). Which parts of the real house go in plain files, and which stay in encrypted bundles?

**Options.**

- **A. All geometry plain.** Rooms, levels, openings, devices and lot outline are plain. Only the address, georeference and codes
  are sealed. Changes: nothing extra to seal; every tool works on everything. Risk: the public repo holds a full plan plus where
  security devices are.
- **B. Rooms, levels and openings plain; security devices and the exact lot geometry sealed.** Changes: the kinds the schema marks
  `sealed` (cameras, alarm, safes, locks) live only in `sealed/*.age`; plain elements cannot refer to them (a sealed element may
  refer to plain ones), so some cross-checks run only on an unlocked machine. Cost: a little more day-to-day friction. Risk: a
  plan still shows the layout, but not what protects it.
- **C. The real house fully sealed; only the fictional example house is plain.** Changes: the real spec lives entirely in
  `sealed/*.age`; CI can check only the example house; diffs of the real plan cannot be reviewed on GitHub. Cost: the most work
  and the least public review. Risk: lowest exposure.

**Recommended default: B.** Whatever you pick, two rules hold: ids must not name security devices (an id such as `rm-safe-room`
or `dev-alarm-panel` is public even when the element is sealed), and no id or name may hold a street or place name.

**Related sub-question (same decision, answer with the letter).** Photos, manuals, permits and invoices are fingerprinted with a
plain SHA-256 of the file. A stranger who already has the same file (a published manual, a permit copy) can confirm it is in
this house by hashing theirs. Options: **a.** accept this for manuals and similar public documents and seal the fingerprints of
permits and photos; **b.** seal all fingerprints; **c.** accept it for all. Recommended: **a**. Changing later costs a schema
change, and old plain fingerprints stay in history.

**Why now.** Every plain commit is permanent. Moving something from sealed to plain later is easy; moving it from plain to
sealed is not, because the old plain version stays in history. If unsure about an item, seal it first.

**Decision:**

## 2. Who must approve changes to the files that decide who can read the data?

**The question.** Some files decide who can open the sealed data and what agents may do: the recipient lists, `policy.toml`, the
tools, the agent guard in `.claude/`, the CI workflows and the git hooks. Today branch protection requires only passing CI, so
one owner (or one owner's agent) could merge a change that adds a reader or loosens a guard, and the other owner would learn
afterwards.

**Options.**

- **A. Require the second owner's review on those files.** Changes: add a `.github/CODEOWNERS` listing both owners for
  `*.recipients`, `policy.toml`, `tools/`, `.claude/`, `.github/`, `.githooks/`, `foundation.mk`, `foundation.manifest` and
  `AGENTS.md`, and turn on "Require review from Code Owners" in the repository settings. Needs: the second owner's GitHub handle
  (write it on the Decision line) and one settings change by the repository owner. Cost: a second set of eyes on each such
  change; small PRs get slower. Risk: none beyond delay; if one owner is away, trust-file changes wait.
- **B. Keep CI-only protection and rely on trust.** Changes: nothing. Risk: a mistaken or compromised session can change who has
  access with no second check.

**Recommended default: A**, plus a written rule that an owner never merges a change to these files that the other owner has not
approved, and that agents never merge them.

**Decision:**

## 3. Does the second owner consent to a public repository, and under what name?

**The question.** The repository is public. If the second owner commits or opens pull requests, their name and email go into the
public history. Commits cannot be taken back once pushed; removing them means recreating the repository's history and
re-pointing everything that depends on it.

**Questions to answer in writing (the second owner's to answer).**

1. Consent to the repository being public, yes or no, at any time revocable?
2. Which name appears in commits and pull requests: real name, a chosen pseudonym, or GitHub's `noreply` address with an alias?
3. What may be public: plan geometry (decision 1), photos (none by default), names of people (none by default)?

**Options.**

- **A. Consent given, with a stated name and limits.** Changes: the answers go into decisions.md; the second owner's commits may
  start.
- **B. No consent yet.** Changes: nothing is committed under the second owner's name; they review and decide through the
  first owner's PRs and in conversation. Cost: the first owner carries the commits.
- **C. Consent withdrawn later.** Not a choice now, but it must be possible: the owners then agree what to purge, which means a
  history rewrite and new clones.

**Recommended default: B until answered.** No commits carrying the second owner's name; when they are ready they use a GitHub
noreply address or an alias. Consent is theirs to give or withhold at any time.

**Decision:**

## 4. Hide the owners' email addresses in the public history?

**The question.** A commit carries its author's email permanently, and merges made on github.com use the account's email unless
GitHub's privacy setting is on. In a public repository, that address is readable and scraped by anyone.

**Options.**

- **A. Turn on GitHub email privacy for both owners.** Changes: in GitHub Settings, Emails: tick "Keep my email addresses
  private" and "Block command line pushes that expose my email"; set git's `user.email` to the noreply address on each machine
  (one `git config` line). Cost: five minutes each. Limit: history already pushed keeps the old address unless it is recreated.
- **B. Do A and also use a separate pseudonymous GitHub account for this repository.** Changes: a new account as repository
  owner or collaborator; transfer or re-create the repository. Cost: the largest; and the repository's owner account changes.
  Gain: the repository cannot be linked to the owners by account.
- **C. Leave as is.** Risk: addresses in public history; spam and targeted phishing.

**Recommended default: A for both owners now.** B only if either owner wants the repository not linkable to them at all.

**Decision:**

## 5. Agent keys, and whether the second owner holds their own YubiKeys

**The question.** An optional small encrypted bundle (`sealed/agent.age`) would hold only what an assistant needs, agreed by both
owners. Today the design has one shared agent key. With one key, neither owner can cut off the other's agents without
re-encrypting for both, and what the key opens shows up in both owners' agent logs. Separately, `policy.toml` lists both owners
as each needing a primary and a spare YubiKey; whether the second owner holds their own from the start is their choice.

**Options.**

- **A. One agent key per owner, both recipients of the agent bundle.** Either owner can drop the other's key. The second owner
  holds their own primary and spare YubiKeys from the start. Changes: two entries in the agent recipient list; two YubiKeys to
  buy and enrol (hardware steps are the owners' to do). Cost: two keys per owner to keep safe. Risk: lowest.
- **B. One shared agent key; the second owner joins the human bundle later.** Changes: one recipient. Risk: cannot revoke one
  owner's agents separately; the second owner is not covered if the first loses access.
- **C. No agent bundle until one owner asks for it.** Changes: nothing is built; agents see only the plain spec. Cost: assistants
  cannot work with sealed data at all. Risk: lowest exposure.

**Recommended default: A.** The agent bundle stays empty until both owners agree on each thing put in it. If the second owner
does not want a YubiKey yet, take C for the agent bundle, leave the human bundle with the first owner's keys only, and write down
the date to revisit.

**Decision:**
