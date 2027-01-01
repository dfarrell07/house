# Owners' guide

For the two people who own this repository. Agents read [AGENTS.md](../AGENTS.md); you do not need it. The design and the
reasons are in [foundation.md](foundation.md); you do not need that either to get started. Words in bold are explained in the
glossary at the end.

## What this is

A written description of the house: rooms, levels, walls, circuits, equipment, with sizes and a stable name (an "id") for
every item. It is kept as plain text files so every change can be read, compared and undone. Private details are kept
locked in encrypted files that only your YubiKeys can open. An assistant (an AI agent) can add and tidy the plain part, and
check its own work; it never opens the locked part.

## What is public and what is locked

This repository is public: anyone on the internet can read every plain file and every old version of it, forever. Locking is
done by encryption, not by hiding the repository. The checks and a review by other agents catch most
slips, but neither is a guarantee, so the habit below matters.

| What | Where | Who can read it |
| --- | --- | --- |
| Rooms, levels, walls, sizes, circuits, equipment; the tools; these documents | plain files in the repository | everyone |
| A small set of things an assistant may be told (planned; not used yet, see [owner-decisions.md](owner-decisions.md) 5) | locked file `agent.age` | people with a key; assistants cannot unlock it today |
| Address, coordinates, door and alarm codes, cameras, safes, contacts, anything private | locked file `human.age` | you two, with your own YubiKeys and a recovery key |
| Passwords and the assistant's key itself | your password manager, not this repository | you |

If in doubt, it is private: do not type it into a plain file, a commit message or a pull request. Tell the assistant *that* you
have something private, not what it is, and it will tell you which command locks it away.

## Starting from a fresh Mac

Do this once. Skip what you already have.

1. Open Terminal (press Command and Space, type Terminal, press Return). Commands below are typed there, one line at a time.
2. `xcode-select --install` and accept the pop-up. It installs git and make. Wait until it says it is done.
3. Install Homebrew from <https://brew.sh> (copy the one line shown there into Terminal). Follow the "Next steps" it prints.
4. `brew install python age age-plugin-yubikey gh`.
5. Close Terminal and open a new window, so it finds what you just installed. Check with `python3 --version`: it must say 3.12 or
   higher.
6. Make a free GitHub account at <https://github.com> if you have none, and tell the other owner your user name. Then
   `gh auth login` and answer the questions (choose HTTPS and "Login with a web browser").
7. `gh repo clone dfarrell07/house` and `cd house`. This copies the repository to your computer.

## First five minutes

1. `make install` sets everything up. If it stops with a message about Python, redo steps 4 and 5 above.
2. `make help` lists what you can do. Targets marked "(owner)" are yours, not the assistant's.
3. `make gate` runs every check. When one fails, the last line starts with `make: ***`. Run it before you commit anything.

If a command fails, read its last few lines first. Before sharing errors from `make install` or `make gate`, check paths and
messages for private facts. `make check` masks listed words, but the list may be incomplete and other commands may print
them. Never paste anything you saw after `make unlock`.

## Daily use with an assistant

Ask in plain words: "add a room called den on the ground floor, 3.2 m by 4 m, ceiling 2.4 m". The assistant looks up what exists
(`make list`, `make show`), adds the item, fills in sizes with their units, runs `make gate` and offers the change as a pull
request for you to read.

It can: edit plain files, run `make gate`, `make list`, `make show`, `make refs`, `make new`, and open pull requests.
It cannot: unlock or change locked files, enroll YubiKeys, create or remove keys, or read your password manager.
Those commands are blocked for it on purpose.

When something locked is needed (for example "which circuit feeds the alarm?"), the assistant tells you the command and what it
is for. You run it yourself at your computer, with no assistant running, and you decide what goes where. Do not read a private
fact out to the assistant: what you type in a session is stored in its logs on your computer and with its provider. If you did,
tell the other owner and see "After a leak" below.

If the assistant is unsure of a size, it should ask you, not guess.

## Reading or changing the private part

Needs your YubiKey (a PIN and a touch). Keys are set up once with [keys-runbook.md](keys-runbook.md). Then each time:

1. Close every assistant session (Claude, Codex and the like). `make unlock` refuses while one is running; if it says so, close
   it and try again.
2. Once per computer: `mkdir -p ~/.config/house` and `age-plugin-yubikey --identity > ~/.config/house/identity-human.txt`
   (this is a public handle, not a secret).
3. `make approve UNIT=first` the first time, and whenever the keys change. It prints a fingerprint for each key: read them out
   to the other owner and continue only if they match.
4. `make unlock UNIT=first B=human`, enter the PIN, touch the key. The private files appear in `houses/first/unlocked/human/`.
5. Edit them. Then `make seal UNIT=first B=human` (locks them again into the `.age` file) and `make lock UNIT=first B=human`
   (removes the open copy).
6. Commit the changed `.age` file (and its `.sealed-to` file) and open a pull request. Never commit anything from `unlocked/`.

If `make seal` says the file changed since you unlocked, the other owner saved first: see "Two owners edit" in the runbook.

## Your private-word list

Some facts must never appear even by accident: your names, the street, the city, a nickname for the house. On each computer,
run `make words-init`, then add one word or phrase per line to the file it names. The file stays on that computer and is never
committed. From then on a commit is refused when a file, a file name or a commit message holds one of the words, and
`make words-check` checks each saved version of a changed file, including phrases that span lines written in different
commits. Even if a file name contains invalid UTF-8, the file is still checked. It reports where, never the word.
GitHub has no copy of the list, so it protects only a computer where you filled it in.
`make check` also masks listed words in file paths when validation or warning collection fails.

## Reviewing a pull request from the other owner

Most pull requests are plain spec changes. Open the pull request on GitHub, then the "Files changed" tab, and look for:

- Does each change match what was asked? Are the sizes believable (a 2.4 m ceiling, not 24 m)?
- Is any private fact in a file, a name, a commit message or the description? (Addresses, codes, coordinates, names of people.)
- Is the check "All Checks Pass" green?

These change only with an owner's approval, never an agent's. The repository owner's alone is enough; the other owner's counts for
a change the repository owner sent:

- the lists of keys and the rules: `*.recipients`, `policy.toml`, `trust/`, `tools/foundation/`, `tools/house/trust.py`, `.claude/`,
  `.github/`, `.githooks/`, `Makefile`, `foundation.mk`, `foundation.manifest`, `AGENTS.md` and what else [trust.md](trust.md) protects;
- any locked file (`.age`) you did not expect.

A change to who can read the data also needs a signature from your hardware key: see [trust.md](trust.md).

For those, ask the sender "why?" and compare the key fingerprints out loud (`make approve` prints them) before you approve. A
name on a commit proves nothing.

## If a key is lost or someone leaves

Lost or stolen YubiKey: do not panic, the spare and the recovery key still open everything. Follow
[keys-runbook.md](keys-runbook.md), "A key is lost or retired", soon: the lost key can still open old copies in the history, so
anything it protected (codes) should be changed. When an owner leaves, the same steps remove their keys, and anything they
could read should be treated as known to them.

Once a year, do the [restore drill](restore-drill.md) together: a backup you have never restored is not a backup.

## After a leak

If a private fact reached a plain file, a commit, a pull request, an issue or a chat with an assistant, treat it as published:
change the real thing (the code, the lock) first, then follow [security.md](security.md) and tell the other owner. Deleting the
file does not remove it from the history. It happens; the point is to act quickly and calmly.

## Where to go next

| I want to | Read |
| --- | --- |
| Set up keys for the first time | [keys-runbook.md](keys-runbook.md) |
| Add or change items in the spec | [spec-format.md](spec-format.md) |
| See what is still undecided | [owner-decisions.md](owner-decisions.md) |
| Know what the checks and the guard do | [security.md](security.md), [guard.md](guard.md) |

## Glossary

- **Pull request**: a proposed change you read and approve on GitHub before it counts.
- **Commit**: one saved step of change, with a message; the history is the list of commits.
- **Files changed**: the tab of a pull request that shows each changed line, old against new.
- **make** and **target**: `make` runs a named job from the repository; the name after it (`make gate`) is the target.
- **Gate**: the `make gate` job, which runs all the checks.
- **Recipients**: the list of keys a locked file is locked to; only those keys can open it.
- **Fingerprint**: a short code made from a key, read aloud to confirm both of you see the same key.
- **YubiKey**: the small hardware key that opens the locked files (PIN and touch).
- **Sealed / locked**: encrypted so only the recipients can read it.
