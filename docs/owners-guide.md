# Owners' guide

For the two people who own this repository. Agents read [AGENTS.md](../AGENTS.md); you do not need it. The design and the
reasons are in [foundation.md](foundation.md); you do not need that either to get started.

## What this is

A written description of the house: rooms, levels, walls, circuits, equipment, with sizes and a stable name (an "id") for
every item. It is kept as plain text files so every change can be read, compared and undone. Private details are kept
locked in encrypted files that only your YubiKeys can open. An assistant (an AI agent) can add and tidy the plain part, and
check its own work; it never opens the locked part.

## What is public and what is locked

This repository is public: anyone on the internet can read every plain file and every old version of it, forever. Locking is
done by encryption, not by hiding the repository.

| What | Where | Who can read it |
| --- | --- | --- |
| Rooms, levels, walls, sizes, circuits, equipment; the tools; these documents | plain files in the repository | everyone |
| Things an assistant may be told (kept small, agreed by both of you) | locked file `agent.age` | the assistant's key, and you |
| Address, coordinates, door and alarm codes, cameras, safes, contacts, anything private | locked file `human.age` | you two, with your own YubiKeys and a recovery key |
| Passwords and the assistant's key itself | your password manager, not this repository | you |

If in doubt, it is private: do not type it into a plain file, a commit message or a pull request. Tell the assistant "this is
private" and it will tell you which command locks it away.

## First five minutes

You need Python 3.11 or newer, git and (for the locked part) age. On a Mac: `brew install python@3.12 age age-plugin-yubikey`.

1. Get the repository and go into its folder.
2. `make install` sets everything up (it stops with a clear message if Python is too old).
3. `make help` lists what you can do. Targets marked "(owner)" are yours, not the assistant's.
4. `make gate` runs every check. It should end with `OK`. Run it before you commit anything.

If a command fails, read its last few lines first: they usually say what to do. Ask the other owner or the assistant if not.

## Daily use with an assistant

Ask in plain words: "add a room called den on the ground floor, 3.2 m by 4 m, ceiling 2.4 m". The assistant looks up what exists
(`make list`, `make show`), adds the item, fills in sizes with their units, runs `make gate` and offers the change as a pull
request for you to read.

It can: edit plain files, run `make gate`, `make list`, `make show`, `make refs`, `make new`, and open pull requests.
It cannot: unlock or change locked files, enroll YubiKeys, create or remove keys, or read your password manager.
Those commands are blocked for it on purpose.

When something locked is needed (for example "which circuit feeds the alarm?"), the assistant tells you the `make` command and
what it is for. You run it yourself at your computer, with no assistant running, and you decide what goes where. Do not read a
private fact out to the assistant: what you type or say in a session is stored in its logs on your computer and with its
provider. If you did, tell the other owner and see "After a leak" below.

If the assistant is unsure of a size, it should ask you, not guess.

## Reviewing a pull request from the other owner

Most pull requests are plain spec changes. Open "Files changed" and look for:

- Does each change match what was asked? Are the sizes believable (a 2.4 m ceiling, not 24 m)?
- Is any private fact in a file, a name, a commit message or the description? (Addresses, codes, coordinates, names of people.)
- Did the green check mark appear ("All Checks Pass")?

These must never change unless both of you have agreed in person or on a call, whoever sent them:

- the lists of keys: any file ending in `.recipients`, and `policy.toml`;
- the guard and the rules for agents: `tools/`, `.claude/`, `AGENTS.md`, `.githooks/`, `.github/`;
- any locked file (`.age`) you did not both expect.

For those, ask the sender "why?" and compare the key fingerprint out loud (`make approve` prints it) before you approve. A name
on a commit proves nothing.

## If a key is lost or someone leaves

Lost or stolen YubiKey: do not panic, the spare and the recovery key still open everything. Follow
[keys-runbook.md](keys-runbook.md), "A key is lost or retired", soon: the lost key can still open old copies in the history, so
anything it protected (codes) should be changed. When an owner leaves, the same steps remove their keys, and anything they
could read should be treated as known to them.

Once a year, do the [restore drill](restore-drill.md) together: a backup you have never restored is not a backup.

## After a leak

If a private fact reached a plain file, a commit, a pull request, an issue or a chat with an assistant, treat it as published:
change the real thing (the code, the lock) first, then follow [security.md](security.md) and tell the other owner. Deleting the
file does not remove it from the history.

## Where to go next

| I want to | Read |
| --- | --- |
| Set up keys for the first time | [keys-runbook.md](keys-runbook.md) |
| Add or change items in the spec | [spec-format.md](spec-format.md) |
| See what is still undecided | [owner-decisions.md](owner-decisions.md) |
| Know what the checks and the guard do | [security.md](security.md), [guard.md](guard.md) |
