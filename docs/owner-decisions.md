# Open owner decisions

Five decisions only the two owners can make. Until one is filled in, agents keep to the recommended default only where it is
cheap to undo, and never treat a blank as consent. To decide: edit the "Decision" line of that item in a pull request; the other
owner approves it. Then move the result into [decisions.md](decisions.md) with a date.

## 1. Is the real room layout plain-text public?

Context: the repository is public. Rooms, levels and openings are the point of the plain spec (reviewable diffs, generated
plans), but a complete floor plan also tells a stranger where things are in the house.

Options:

- A. Everything geometric plain; only address, georeference and codes sealed.
- B. Rooms, levels and openings plain; security devices (cameras, alarm, safes, locks) and the exact lot geometry sealed.
- C. All of the real house sealed; only the fictional example house is plain.

Recommended default: B. Ids must not name security devices (an id such as `rm-safe-room` or `dev-alarm-panel` is public even
when the element is sealed), and no id or name may hold a street or place name.

Decision:

## 2. Who must approve changes to the trust files

Context: nothing today stops one owner (or one owner's agent) merging a pull request that changes who can read the sealed data,
the policy or the agent guard. Branch protection requires only passing CI. The second owner's GitHub handle is not recorded.

Options:

- A. Add a CODEOWNERS file covering `*.recipients`, `policy.toml`, `tools/`, `.claude/`, `.github/`, `.githooks/`, `foundation.mk`, `foundation.manifest` and `AGENTS.md`, list both owners, and
  turn on "Require review from Code Owners" so the other owner must approve.
- B. Keep CI-only protection and rely on trust.

Recommended default: A, with the rule that an owner never merges a change to these files that the other owner has not approved,
and that agents never merge them. Needs the second owner's GitHub handle, which goes in the decision line.

Decision:

## 3. Recorded consent to a public repository

Context: the repository is public. If the second owner commits or opens pull requests, their name and email go into the
public history. Commits cannot be taken back once pushed; removing them means recreating the history.

Questions to answer in writing:

- Does the second owner consent to the repository being public, and to their name (or a chosen pseudonym) in commits and pull requests?
- What may be public: the plan geometry (decision 1), photos (none by default), names of people (none by default)?

Recommended default: no commits carrying the second owner's name until this is filled in; they may use a GitHub noreply address
or an alias. Consent is theirs to give or withhold at any time; withdrawing it means the owners agree on what to purge.

Decision:

## 4. GitHub email privacy

Context: a commit carries the author's email forever, and merges made on GitHub use the account's email unless privacy is on.

Options:

- A. In GitHub settings, Emails: turn on "Keep my email addresses private" and "Block command line pushes that expose my
  email", and set git's `user.email` to the noreply address.
- B. Do A and also use a separate pseudonymous GitHub account for this repository.
- C. Leave as is.

Recommended default: A for both owners now. B only if either owner wants the repository not to be linkable to them at all
(then it is a decision about the repository's owner account too, which is a larger change). History already pushed keeps the
old address unless it is recreated.

Decision:

## 5. Agent keys and the second owner's YubiKeys

Context: the agent bundle is readable by one shared agent key. With one key, neither owner can revoke the other's agents without
re-sealing for both, and what the key opens sits in both owners' agent logs. Separately, `policy.toml` lists both owners as
needing their own YubiKeys, but it is the second owner's choice whether to hold their own from the start.

Options:

- A. One agent key per owner, both recipients of the agent bundle; either owner can drop the other's key. The second owner holds
  their own primary and spare YubiKeys from the start.
- B. One shared agent key; the second owner joins the human bundle later.
- C. No agent bundle until one owner asks for it.

Recommended default: A. The agent bundle stays empty until both owners agree on each thing put in it. If the second owner does not want a
YubiKey yet, take C for the human bundle's second owner and record the date to revisit.

Decision:
