# Changing who can read the data

Green checks are not enough for a change that can affect who reads the sealed data. A pull request that changes a protected file
passes the **Trust approval** check only with an owner's signature, made with a hardware key that takes a touch. A signature made
without the touch (a key created with `no-touch-required`) is refused.

Protected is every file but `README.md` and what is under `docs/`, `fixtures/`, `houses/`, `schemas/`, `tests/` and `tools/house/`:
the sealing code and the guard (`tools/foundation/`), the `Makefile`, which picks the Python that they run with, git hooks, CI,
pinned packages, `policy.toml` and `trust/`. Protected wherever they are: recipients files, `.gitattributes`, agents' instructions
and settings (`AGENTS.md`, `CLAUDE.md`, `.claude/` and the like), symlinks, submodules, names beyond ASCII, this check (`tools/house/trust.py`),
and the documents an owner follows about keys and trust (`NEVER_FREE` there: this file, the owners' guide, the runbook, the open
decisions and the like). `make trust-check` names the protected files of your branch,
but it runs the branch's own `Makefile`: for a verdict, go by the check on GitHub.

## Owner: once

1. Add your hardware SSH public key to `trust/approvers` as `<name> <type> <key>` (the first two fields of the `.pub` file).
   The name is made of a-z, 0-9, `_` and `-`.
2. Commit and push it on a branch. The check is red, because the main branch lists no approver yet: merge it yourself.
3. On GitHub, protect `main`: require the **Trust approval** check with **GitHub Actions** as its source (not "any source"), and
   require branches to be up to date before merging. Until you do, the check reports but does not block.

## Owner: each protected change

1. Switch to an up-to-date `main` and run `git fetch`. Never check out the pull request's branch to sign it: its hooks and its
   copy of the signing tool would run before your touch.
2. Run `make approve-trust HEAD=origin/<branch> KEY=~/.ssh/<key>`. Read the files and the diff it prints, then touch the key.
3. Run the `git push` line it prints. It adds `trust/approval.sig` to the branch as one commit. Any later change to a protected
   file needs a new signature.
4. When another signed pull request merges first, rebasing yours stops at a conflict in `trust/approval.sig`: run `git rebase --skip`
   on that commit, then sign again.

## Limits

- It stops mistakes and an agent acting alone. Someone who can change the repository's settings can remove the requirement, and
  someone with a token that may write commit statuses can post a status under the same name unless the source is pinned.
- The check runs after CI finishes (`workflow_run`, so always the default branch's copy of `trust.yml`) and appears on the pull
  request as a check run named **Trust approval**, a few minutes after the push. A change to `trust.yml` only takes effect once
  it is on the default branch. If **Trust approval** never shows up, CI did not run (renamed, deleted, awaiting approval). It judges
  protected files only, so it is green for a change CI rejects: CI is its own required check.
- A key type of `sk-` is meant for hardware, but the public key alone does not prove it. Add only a key you made yourself.
- The specs' own code is not protected: every commit runs `tools/house/`, it reads an unlocked inventory, and with
  `schemas/kinds.toml` it says what must be sealed. There a review panel and green CI are all that stands between a bad change and
  an owner's computer. Code that runs at a commit can also replace the Python in `.venv`, so it reaches `make seal`, `make unlock`
  and `make approve-trust` too.
- `tests/` is not protected, and `make gate` runs the tests: run it only on code you have read.
- Any workflow can name a job **Trust approval**, and a pull request's own workflow runs as GitHub Actions too. Before merging
  a change under `.github/`, read it in full and treat any `checks: write` in a pull request workflow as hostile, since a later
  run of that name overrides the real one; do not rely on the green check alone. This has not been tried on GitHub.
- It guards the repository. On each computer `make approve` still has to accept new keys before anything is sealed to them.
