# Open owner decisions

Five decisions only the two owners can make. Each section stands alone: read it, pick an option, and write the letter on its
"Decision" line.

How this works:

- Until a decision is filled in, agents change nothing it covers, and never treat a blank as consent. For decision 1 in particular:
  nothing from the real house goes into plain files until it is decided, because a plain commit can never be taken back.
- To decide: edit the "Decision" line in a pull request (letter, date). The other owner approves it, in conversation or on the
  pull request. Then the result moves into [decisions.md](decisions.md) with the date.
- The repository is public; privacy comes only from encryption. "Plain" below means readable by anyone, forever, including old
  versions. "Sealed" means stored only in an encrypted `.age` file that needs a YubiKey to open.
- Decisions 2 and 3 involve a GitHub handle or name that would appear in public files or reviews; those are the only places
  personal details are asked for.

Summary of recommendations: 1 B, 2 A (after 3 is answered), 3 B until answered, 4 A (and decide about the old history), 5 split
into 5a A and 5b A.

## 1. How much of the real house's layout is plain text in the public repository?

**The question.** Plain files are what make the project useful: reviewable changes, generated floor plans, automatic checks that
rooms and openings agree. But a complete plan also tells a stranger where things are in the house. Which parts of the real house
go in plain files, and which only in encrypted ones?

**Where things stand.** The schema (`schemas/kinds.toml`) today seals one kind, `cameras`; `policy.toml` already forbids plain
fields such as address, coordinates, `lot_outline`, alarm and door codes. Alarm panels, safes and locks have no kind of their
own yet: they would be ordinary `devices`, which are plain.

**Options.**

- **A. All geometry plain**, including devices and the lot outline. Changes: loosen `policy.toml` (remove `lot_outline` from the
  forbidden plain fields) and the sealed-cameras rule; this goes against the earlier decision that security-relevant things are
  sealed. Risk: the public repo holds a full plan and where the security devices are.
- **B. Rooms, levels and openings plain; security devices and the exact lot outline sealed.** Closest to today. Changes: add
  sealed kinds for alarm, safe and lock (small schema change; no real data needed); a plain element cannot refer to a sealed one,
  so a few cross-checks run only on a machine where the sealed files are unlocked. Risk: the plan shows the layout, not what
  protects it.
- **C. The real house fully sealed; only the fictional example house is plain.** Changes: the real spec lives only in `.age`
  files; GitHub CI can check only the example; changes to the real plan cannot be reviewed on GitHub. Cost: most work, least
  review. Risk: lowest exposure.

**Recommended default: B.** Whatever you pick, ids must not name security devices (an id such as `rm-safe-room` is public even if
the element is sealed) and no id or name may hold a street or place name.

**Sub-question 1b: file fingerprints.** Photos, manuals, permits and invoices are recorded by a SHA-256 fingerprint of the file.
Anyone who already has the same file (a published manual, a permit copied from a public record) can hash it and confirm it belongs
to this house; a matched permit can tie the repository to a street address. Today every kind of file is plain (the equivalent of
option c). Options: **a.** seal the fingerprints of permits, photos, scans, drawings and manuals for security devices; keep
others plain; **b.** seal all fingerprints; **c.** keep all plain. Changes for a and b: a separate sealed media kind (small
schema change). Recommended: **a**.

**Why now.** Moving something from sealed to plain later is easy; from plain to sealed is not, because the old plain version
stays in history. If unsure about an item, seal it first.

**Decision:**

## 2. Who must approve changes to the files that decide who can read the data?

**The question.** Some files decide who can open the sealed data, what is sealed and what agents may do. Today the only rule is
that CI passes, so one owner (or that owner's agent) could add a reader or loosen a guard, and the other would learn afterwards.
An urgent change (a lost key must be removed) would also be such a change, so name how that works: the other owner approves
quickly, or the owner who holds the key acts and tells the other.

**Options.**

- **A. Require the second owner's review on those files.** Changes:
  - a `.github/CODEOWNERS` file naming both owners for `*.recipients`, `*.sealed-to`, `policy.toml`, `schemas/kinds.toml`,
    `tools/`, `.claude/`, `.github/`, `.githooks/`, `Makefile`, `requirements*`, `.gitattributes`, `foundation.mk`,
    `foundation.manifest`, `AGENTS.md`, `docs/decisions.md` and `docs/owner-decisions.md`;
  - repository settings by the repository owner: require a pull request with one approval, require review from Code Owners,
    dismiss stale approvals, and do not allow bypassing (otherwise the repository owner can merge past it);
  - the second owner added as a collaborator with write access, and their GitHub handle written in the public CODEOWNERS file;
    their reviews are then visible under their account, so this needs decision 3 answered first.
  Cost: a second pair of eyes on each such change; those changes wait if one owner is away.
- **B. Keep CI-only protection and rely on trust.** Changes: nothing. Risk: a mistaken or compromised session can change who has
  access with no second check.

**Recommended default: A**, after decision 3 is answered, with a written rule that an owner never merges a change to these files
that the other has not approved, and that agents never merge them. Until then, each owner tells the other before such a merge.

**Decision:**

## 3. Does the second owner consent to a public repository, and under what name?

**The question.** The repository is public. If the second owner commits, opens pull requests or reviews on GitHub, their account
name (and the email on their commits) become public. Commits cannot be taken back. Deleting the repository or rewriting its
history stops future exposure only: clones, forks and caches that already exist are not recalled, and GitHub keeps pull-request
references until GitHub Support removes them.

**To answer, in writing (the second owner's to answer, revocable at any time).**

1. Do they consent to the repository being public?
2. Which name appears in commits, pull requests and reviews: their real name, a pseudonym, or a GitHub `noreply` address with an
   alias?
3. What may be public: plan geometry (decision 1), photos (none by default), names of people (none by default)?

**Options.**

- **A. Consent given, with a stated name and limits.** Changes: the answers go into decisions.md; the second owner may commit,
  open pull requests and review on GitHub under the stated name.
- **B. No consent yet.** Changes: nothing is committed or reviewed on GitHub under the second owner's account; they decide in
  conversation with the first owner, who makes the commits. Cost: the first owner carries everything, and decision 2 option A
  waits.

If consent is withdrawn later, the owners agree what to purge; understand that this is a history rewrite with the limits above.

**Recommended default: B until answered.**

**Decision:**

## 4. Hide the owners' email addresses in the public history?

**The question.** A commit carries its author's and committer's email permanently. Merges made on github.com use the account's
email unless GitHub's privacy setting is on.

**Where things stand.** This has already happened: the published history holds the first owner's personal email address on most
commits (as committer, from merges made on github.com while privacy was off). The `Signed-off-by` lines already use the noreply
address. So option A below only stops new exposure.

**Options.**

- **A. Turn on GitHub email privacy for both owners.** In GitHub Settings, Emails: tick "Keep my email addresses private" and
  "Block command line pushes that expose my email"; set git's `user.email` to the noreply address on each machine. Cost: five
  minutes each. Limit: history already pushed keeps the old address.
- **B. Do A and also recreate the history without the old address.** Changes: rewrite the repository's commits (about 20 now,
  so cheap today and costlier with each week) and force-push; every clone must be re-cloned. Limit: copies already made, forks and
  GitHub's own caches may keep the old commits.
- **C. Do A and B and use a separate pseudonymous GitHub account for this repository.** Changes: a new account owns the
  repository; the old repository is deleted. Gain: new work is not linked to the owners' accounts, though the old history, if
  anyone has copies, still links it. Cost: the largest.
- **D. Leave as is.** Risk: the address is public, scraped for spam and phishing.

**Recommended default: A now for both owners, and B soon, while the history is short.** C only if either owner wants the
repository not to be linkable to them at all.

**Decision:**

## 5. Agent keys and the second owner's YubiKeys

Two separate choices; answer both.

**Background.** `sealed/agent.age` is an optional small encrypted file holding only what an assistant (an AI agent) would need,
agreed by both owners. There is no working path for agents to use it yet, so under every option below assistants work only
with the plain files today. The agent key is a file (kept in the owners' password manager), not a YubiKey.

**5a. Who holds the agent key?**

- **A. One agent key per owner, both able to open the agent file.** Either owner can remove the other's key, and each
  owner's agents leave their own record. Changes: two agent keys listed as recipients. Cost: two small files to keep safe.
- **B. One shared agent key.** Changes: one recipient. Risk: neither owner can cut off the other's agents without re-encrypting
  for both, and both owners' agents leave one shared record.
- **C. No agent file until one owner asks for it.** Changes: nothing built.

Recommended: **A**; the agent file stays empty until both owners agree on each thing put in it.

**5b. Does the second owner hold their own YubiKeys now?** `policy.toml` lists both owners as each needing a primary and a spare
YubiKey for the human file (`sealed/human.age`).

- **A. Yes, from the start.** Changes: two YubiKeys to buy and enrol (hardware steps are the owners' to do). Cost: two keys to keep
  safe. Both owners can open the human file; one offline recovery key backs both.
- **B. Later.** Changes: until then the second owner cannot open the human file. The checks today require a key for every owner in
  `policy.toml`, so this means removing the second owner from the `[keys]` list (a trust-file change under decision 2) and adding
  them back later. Risk: the first owner alone holds the keys; the offline recovery key is the backstop.

Recommended: **A**. If the second owner does not want a YubiKey yet, take **B** and write down a date to revisit.

**Decision (5a, 5b):**
