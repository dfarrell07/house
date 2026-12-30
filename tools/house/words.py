"""Screening for private words: the owners' names, street, city, devices.

The words live only in the untracked `.git/info/scan-words` of each clone (plus the public lists of policy.toml, normally empty).
The shared hooks already check commit messages and web requests against them; this module checks what those miss: the content and
names of tracked files (`make check`, so also the pre-commit hook) and the whole history (`make words-check`). CI has no local list,
so this protects the computer that commits, not the repository. A finding never repeats the word, in the text or in a path."""

import os
import re
import subprocess
import unicodedata
from pathlib import Path

from tools.foundation import scan

HEADER = """\
# Private words to keep out of this public repository, one per line: names, street, city, house nickname, device names.
# This file is untracked and stays on this computer. Lines starting with # are ignored. Matching ignores case and
# accents, and takes a space, a line break and any marks between two words alike. After adding words run: make words-check
"""
PUBLIC_LISTS = "policy.toml"  # its two public word lists are not findings; the rest of it is screened
WORD_ARRAY = re.compile(r"(?m)^(\[(?:scan|identifiers)\][ \t]*\n(?:(?:#.*)?\n)*words[ \t]*=[ \t]*)(\[[^\]]*\])")
# between the words of a phrase: all that is no letter or digit, how links, HTML and code write that, and at most one line break, after
# which the line may start as a comment or a quote, but not as a list item
GAP = r"(?:[^\w\n\0]|_|%[0-9A-F]{2}|&(?:#x?)?\w{2,8};|\\[nrt])*(?:\n(?:[#>/]|[^\S\n])*)?"
# a number written onto the word: a hash or `ed25519` goes on after four digits
LEFT = rf"(?:{scan.WORD_LEFT}|(?<![A-Za-z0-9])[0-9]{{1,4}})"
RIGHT = rf"(?:{scan.WORD_RIGHT}|[0-9]{{1,4}}(?![A-Za-z0-9]))"
# the letters that are no plain letter with a mark to take off
LETTERS = str.maketrans({"\u0142": "l", "\u0141": "L", "\u00f8": "o", "\u00d8": "O", "\u0111": "d", "\u0110": "D", "\u00df": "ss"})
SKIP_SUFFIXES = (".age",)  # ciphertext: a short word would match by chance


class WordsError(ValueError):
    """The list or the repository could not be read; callers treat it as a refusal."""


def _plain(text):
    """The text as it is compared: letters without their accents, which people leave out and file systems store in two ways, and without
    characters that nobody sees, such as a soft hyphen."""
    if text.isascii():
        return text
    parts = unicodedata.normalize("NFKD", text).translate(LETTERS)
    return "".join(c for c in parts if unicodedata.category(c) not in ("Mn", "Cf"))


def patterns(words):
    """One pattern per word, matching whole parts as the commit-message scan does (tools/foundation/scan.py), and also with a short number
    written onto it (`zyxwood2`) and whatever stands between its parts."""
    out = []
    for word in sorted(words, key=len, reverse=True):  # longest first, so masking never leaves half of a phrase
        parts = [re.escape(x) for x in re.split(r"[\W_]+", _plain(word)) if x]
        if parts:
            out.append(re.compile(LEFT + GAP.join(parts) + RIGHT, re.I))
    return out


def mask(text, pats):
    out = before = _plain(text)
    for pattern in pats:
        out = pattern.sub("***", out)
    return text if out == before else out


def hits(text, pats):
    """Line numbers of `text` that hold a word; a phrase that wraps counts where it starts."""
    text = _plain(text)
    out = set()
    for pattern in pats:
        line, seen = 1, 0
        for m in pattern.finditer(text):  # counted on from the match before: from the start, a long file with many would take minutes
            line += text.count("\n", seen, m.start())
            seen = m.start()
            out.add(line)
    return sorted(out)


def screened(path, text):
    """`text` of `path` without the public word arrays, line numbers kept."""
    if path != PUBLIC_LISTS:
        return text
    # only the quoted entries go: a comment inside the array is screened like any other
    return WORD_ARRAY.sub(lambda m: m.group(1) + re.sub(r"\"[^\"\n]*\"|'[^'\n]*'", "\"\"", m.group(2)), text)


def screen_files(content_root, paths, words):
    """Problems for the tracked `paths`, read under `content_root` (the working tree, or an exported copy of the index)."""
    pats = patterns(words)
    if not pats:
        return []
    out = []
    for path in sorted(paths):
        shown = mask(path, pats)
        if hits(path, pats):
            out.append(f"{shown}: the file name holds a private word")
        if path.lower().endswith(SKIP_SUFFIXES):
            continue
        file = Path(content_root) / path
        try:
            if file.is_symlink():
                text = os.readlink(file)
            elif file.is_file():
                text = file.read_bytes().decode("utf-8", errors="replace")
            else:
                continue
        except OSError as e:
            raise WordsError(f"cannot read {shown}: {e.strerror}") from e
        out += [f"{shown}:{n}: a private word" for n in hits(screened(path, text), pats)]
    return out


def _git(root, *args):
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, timeout=120, check=False)
    out, err = (raw.decode("utf-8", errors="replace") for raw in (done.stdout, done.stderr))  # text=True would turn a lone \r into \n
    if done.returncode:
        raise WordsError(f"git {args[0]} failed: {err.strip()[:200]}")
    return out


def screen_history(root, words):
    """Problems for every ref (names, tag messages) and every commit reachable from one: author and committer names, message,
    paths and added lines. Notes are commits, so they are covered too."""
    pats = patterns(words)
    if not pats:
        return []
    out = []
    for ref in _git(root, "for-each-ref", "--format=%(refname)").split("\n")[:-1]:
        tag = _git(root, "for-each-ref", "--format=%(taggername)%0a%(taggeremail)%0a%(contents)", ref)
        if hits(ref, pats) or (ref.startswith("refs/tags/") and hits(tag, pats)):
            out.append(f"{mask(ref, pats)}: the ref name or tag holds a private word")
    for sha in _git(root, "rev-list", "--all", "--reverse").split():
        short = sha[:10]
        if hits(_git(root, "log", "-n1", "--format=%an%x00%ae%x00%cn%x00%ce%x00%B", sha), pats):
            out.append(f"{short}: the author or message holds a private word")
        names = _git(root, "diff-tree", "--root", "-r", "-z", "--no-commit-id", "--name-only", "-m", "--first-parent", sha)
        for path in sorted({p for p in names.split("\0") if p}):
            shown = mask(path, pats)
            if hits(path, pats):
                out.append(f"{short}: {shown}: the file name holds a private word")
            if path.lower().endswith(SKIP_SUFFIXES):
                continue
            if path == PUBLIC_LISTS:
                done = subprocess.run(["git", "-C", str(root), "show", f"{sha}:{path}"], capture_output=True, timeout=120,
                                      check=False)
                if done.returncode == 0 and hits(screened(path, done.stdout.decode("utf-8", errors="replace")), pats):
                    out.append(f"{short}: {shown}: a private word")
                continue
            diff = _git(root, "show", "--format=", "--no-color", "--text", "--no-textconv", "--no-ext-diff", "--no-renames", "-U0", "-m",
                        "--first-parent", sha, "--", f":(literal){path}")
            added, in_hunk = [], False
            for line in diff.split("\n"):  # not splitlines: the rest of a line after a form feed has no "+"
                if line.startswith("@@"):
                    in_hunk = True
                    added.append("\0")  # lines of two hunks are not next to each other, so they hold no phrase together
                elif line.startswith("diff --git "):
                    in_hunk = False
                elif in_hunk and line.startswith("+"):
                    added.append(line[1:])
            if hits("\n".join(added), pats):
                out.append(f"{short}: {shown}: an added line holds a private word")
    return out


def list_path(root):
    common = Path(_git(root, "rev-parse", "--git-common-dir").strip())
    return (common if common.is_absolute() else Path(root) / common) / "info" / "scan-words"


def init(root):
    """Create the empty list (mode 600) unless it exists. Returns (path, created)."""
    path = list_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return path, False
    with os.fdopen(fd, "w") as f:
        f.write(HEADER)
    return path, True
