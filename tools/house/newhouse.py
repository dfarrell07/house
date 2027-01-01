"""`make new-house ID=<slug>`: the empty skeleton of a house that passes `make check`, with no data and no keys.

A house id is a working label, never an address (docs/foundation.md section 3): pick one that names nothing. The sealed
bundles come later, from the owners (docs/keys-runbook.md), because only the people holding the keys can list them.
"""

import re
import shutil
import uuid
from pathlib import Path

import yaml

from tools.foundation import policy, scan

from . import decisions, spec

# No comments: until the owners decide on the layout, a real house holds only the lines that decisions.py lists.
HOUSE_YML = """schema_version: 1
id: {id}
uuid: {uid}
name: '{name}'
"""
RETIRED_YML = "schema_version: 1\nretired: []\n"
SPEC_YML = "schema_version: 1\n"


class NewHouseError(ValueError):
    pass


def create(root, house_id, name=None):
    """Write houses/<id>/ with house.yml, retired.yml and an empty spec/; refuse a bad id or name or an existing house."""
    if not isinstance(house_id, str) or not spec.SLUG.fullmatch(house_id) or not decisions.IDENTITY_LINES.fullmatch(f"id: {house_id}"):
        raise NewHouseError(f"a house id is a lowercase slug (letters, digits, dashes; at most 31), got {house_id!r}")
    label = name if name is not None else " ".join(re.findall("[a-z]+", house_id)[:2]).capitalize() + " house"
    if not decisions.IDENTITY_LINES.fullmatch(f"name: '{label}'"):
        raise NewHouseError("the name is one to three words of plain letters, with single spaces")
    if label == "TODO" or yaml.load(house_id, Loader=spec.Loader) != house_id:  # noqa: S506 - Loader subclasses SafeLoader
        raise NewHouseError("null, true and false as an id and TODO as a name are no text to `make check`: use another word")
    if scan.scan_text(label):
        raise NewHouseError("the name looks like a secret value; use plain words")
    root = Path(root)
    pol = policy.load(root / "policy.toml")
    paths = [f"houses/{house_id}/{rel}" for rel in ("house.yml", "retired.yml", "spec/rooms.yml")]
    if house_id == "sealed" or policy.violations(paths, pol["files"], root):
        raise NewHouseError(f"{house_id!r} is a folder name the file policy refuses: pick another id")
    house = root / "houses" / house_id
    if house.exists() or (root / "fixtures" / house_id).exists():
        raise NewHouseError(f"house {house_id!r} already exists")
    stage = root / "houses" / f".new-{house_id}-{uuid.uuid4().hex[:8]}"  # built aside, so a failed write leaves nothing behind
    try:
        (stage / "spec").mkdir(parents=True)
        (stage / "house.yml").write_text(HOUSE_YML.format(id=house_id, uid=uuid.uuid4(), name=label))
        (stage / "retired.yml").write_text(RETIRED_YML)
        (stage / "spec" / "rooms.yml").write_text(SPEC_YML)
        stage.rename(house)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return house
