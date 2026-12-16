"""What a problem may say about a value."""

import re

SAFE_NAME = re.compile(r"^[a-z][a-z0-9_-]{0,40}$", re.ASCII)  # a key or kind: lowercase, as the schema writes them
SAFE_ID = re.compile(r"^[a-z]+(?:-[a-z0-9]+)+$", re.ASCII)  # an element id: prefix-slug, so a plain word never passes


def shown_value(v):
    """How a problem refers to a value found in a plain file: its kind and length, never the value. Problems reach CI
    logs of a public repository, so a value typed into the wrong field must not be printed."""
    if isinstance(v, str):
        return f"a text of {len(v)} characters"
    if isinstance(v, bool):
        return "a true/false value"
    if isinstance(v, (int, float)):
        return "a number"
    return "a " + {list: "list", dict: "mapping", type(None): "empty value"}.get(type(v), "value")


def shown_name(v):
    """A key or kind (a structural position) is repeated when it is a lowercase name, so the message can point at
    it; anything else is described, not printed."""
    return repr(v) if isinstance(v, str) and SAFE_NAME.fullmatch(v) else shown_value(v)


PREFIXES = set()  # the kind prefixes of the schema being checked (set by spec.validate_house)


def known_prefixes(prefixes):
    PREFIXES.clear()
    PREFIXES.update(prefixes)


def shown_id(v):
    """An element id is repeated only when it has the id shape and starts with a prefix of a kind: a made-up
    prefix with a slug after it (`zz-some-words`) may be anything a person typed, so it is described instead."""
    ok = isinstance(v, str) and len(v) <= 60 and SAFE_ID.fullmatch(v) and v.split("-")[0] in PREFIXES
    return repr(v) if ok else shown_value(v)
