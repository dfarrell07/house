"""Value-shape scan: committed plain text whose values look like secrets or personal numbers. Advisory (warnings, never a
failure): it only guesses from shape. Engine code so repo-foundation can take it over unchanged."""

import re
from pathlib import Path

TEXT_SUFFIXES = (".md", ".yml", ".yaml", ".toml", ".txt", ".json")

SHAPES = (
    ("an age secret key", re.compile(r"AGE-SECRET-KEY-", re.I)),
    ("a long base64 run", re.compile(r"(?<![A-Za-z0-9+/=_-])[A-Za-z0-9+/]{40,}={0,2}(?![A-Za-z0-9+/=_-])")),
    ("a long hex run", re.compile(r"(?<![0-9A-Za-z])[0-9a-fA-F]{32,}(?![0-9A-Za-z])")),
    ("a social-security-like number", re.compile(r"(?<![\d-])\d{3}-\d{2}-\d{4}(?![\d-])")),
    ("a phone-like number", re.compile(r"(?<![\w.-])(?:\+?\d{1,2}[ .-])?\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4}(?![\w-])")),
    ("an IBAN-like number", re.compile(r"(?<![A-Za-z0-9])[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,3})?(?![A-Za-z0-9])")),
)


def scan_text(text):
    """The kinds of secret-looking value in `text`, each once, in a fixed order."""
    return [name for name, rx in SHAPES if rx.search(text)]


def scan_files(root, paths):
    """`path: looks like <kind>` lines for the repo-relative text `paths` under `root`."""
    out = []
    for p in paths:
        if not p.lower().endswith(TEXT_SUFFIXES):
            continue
        try:
            text = (Path(root) / p).read_text(errors="replace")
        except OSError:
            continue
        out += [f"{p}: looks like {kind}" for kind in scan_text(text)]
    return out
