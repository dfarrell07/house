# Decisions

Owner choices a future agent should not undo without a new request.

- 2026-12-15: Repository is public under dfarrell07 (privacy comes from age-sealed bundles and the manager, never from visibility; audited and recreated from a clean history before going public); houses are directories, `first` first and only (working label).
- 2026-12-15: Foundation is a copier template with a vendored engine (docs/foundation.md section 2); this repository is the
  first instance, built by hand, and the template is extracted from it and health.
- 2026-12-15: Spec geometry is plain tracked text (YAML, units written in the value, stable ids); identifying data and
  security-relevant kinds are sealed with age to YubiKey recipients plus an offline recovery recipient.
- Pending owner: whether the second owner holds their own YubiKeys from the start; enrolling recipients and the recovery key.
- 2026-12-15: Open: hash-lock requirements-dev.txt (--require-hashes) and a deny rule for plaintext paths once sealed bundles exist. References are single ids.
- 2026-12-15: Sealed bundles use age with a recipients file per bundle; the human bundle lists a primary for each owner (the two owners each hold their own YubiKeys) plus one offline recovery key; the agent bundle holds agent keys only. Steps: docs/keys-runbook.md.
- 2026-12-15: Review of the sealed-bundle code: a tracked `<bundle>.sealed-to` holds the hash of the recipients the ciphertext was sealed to, so a key swap is caught and re-wrapped; the unlock stamp binds the ciphertext too. Open follow-up: an agent deny rule for `unlocked/` and the approval store (needs the agent settings of a records machine); `make unlock-human` and `make lock-down` wrappers.
- 2026-12-15: Second review of the spec scan: explicit YAML tags and non-ASCII keys are refused, sealed words match inside compound keys, every plain YAML in a house is scanned, extension matching ignores case. Branch protection requires CI to pass.
- 2026-12-15: Sealed-bundle fix round: seal refuses on an unmerged `.age`, runs take a per-house lock, writes are atomic, the agent-process check fails closed and covers node-started agents, approval shows only changed keys with fingerprints, and `token`, `secret`, `ssid` are sealed-only field words. The sidecar is a consistency check, not authentication.
