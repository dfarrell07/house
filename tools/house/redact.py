"""What a problem may say about a value."""

import re

SAFE_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,40}$", re.ASCII)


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
    """An id, kind or key (a structural position) is repeated when it has the shape of a name, so the message can point
    at it; anything else is described, not printed."""
    return repr(v) if isinstance(v, str) and SAFE_NAME.fullmatch(v) else shown_value(v)

