"""Put a model file where the user asked for it: through no link, over no other kind of file, and in a checkout only under build/."""

import os
import secrets
from pathlib import Path


class OutputError(ValueError):
    pass


def _inside(root, path):
    """The folder of `path` that is `root` under whatever name (case, `..`, links), or None."""
    return next((p for p in (path, *path.parents) if p.exists() and os.path.samefile(p, root)), None)


def write(root, target, data, suffix, magic, kind):
    """Put a model at `target`: a file of that suffix that replaces only one that starts with `magic`, through no link, and in the
    checkout `root` only under build/."""
    if Path(target).suffix != suffix:
        raise OutputError(f"{target}: the output must end in {suffix}")
    parts = Path(os.getcwd(), target).parts
    real = Path(parts[0])
    for number, part in enumerate(parts[1:], 2):
        if part == "..":
            real = real.parent  # what is walked so far holds no link
            continue
        step = real / part
        if step.is_symlink():
            if number == len(parts) or _inside(root, real):
                raise OutputError(f"{step} is a symlink; refusing to write through it")
            step = step.resolve()  # a link outside the checkout, such as /var on macOS
        real = step
    home = _inside(root, real)
    if home:
        below = real.relative_to(home).parts
        if len(below) < 2 or below[0] != "build":
            raise OutputError(f"{target}: inside the checkout a model is written only under build/")
    if real.exists():
        if real.is_file():
            with real.open("rb") as f:
                start = f.read(len(magic))
        if not real.is_file() or start != magic:
            raise OutputError(f"{target} exists and is not {kind} model; refusing to replace it")
    real.parent.mkdir(parents=True, exist_ok=True)
    temp = real.with_name(f".{real.name}.{secrets.token_hex(4)}.new")
    try:
        with temp.open("xb") as f:  # never through a link that is there, and with the mode of any new file, which mkstemp does not give
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, real)
    finally:
        temp.unlink(missing_ok=True)
