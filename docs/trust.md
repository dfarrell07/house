# Changing who can read the data

Green checks are not enough for the files that decide who can read the sealed data. A pull request that changes one of them
passes the **Trust approval** check only with an owner's signature, made with a hardware key that takes a touch.

Protected: `houses/*/sealed/*.recipients`, `policy.toml`, `trust/`, `.github/`, `tools/house/trust.py`,
`tools/foundation/seal.py`, `.claude/`, `foundation.mk`.

## Owner: once

1. Add your hardware SSH public key to `trust/approvers` as `<name> <type> <key>` (the first two fields of the `.pub` file).
2. Commit and push it on a branch. The check is red, because the main branch lists no approver yet: merge it yourself.
3. On GitHub, under Settings, Branches, add **Trust approval** to the required checks of `main`. Until you do, the check reports
   but does not block.

## Owner: each protected change

1. Check out the pull request's branch (it must be up to date with `main`) and run `make approve-trust KEY=~/.ssh/<key>`.
2. Read the diff it prints, then touch the key.
3. Commit `trust/approval.sig` and push. Any later edit to a protected file needs a new signature.

Run it only on a branch whose `Makefile` you trust; `python3 -I tools/house/trust.py sign --key ...` skips the Makefile.

## Limits

- It stops mistakes and an agent acting alone. Someone who can change the repository's settings can remove the requirement.
- Another workflow could publish a check with the same name. `.github/` is protected, so adding one is itself a change that
  needs the signature, but read a pull request that touches workflows.
- It guards the repository. On each computer `make approve` still has to accept new keys before anything is sealed to them.
