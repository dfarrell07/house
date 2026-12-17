"""`make new-house ID=<slug>`: the empty skeleton of a house that passes `make check`, with no data and no keys.

A house id is a working label, never an address (docs/foundation.md section 3): pick one that names nothing. The sealed
bundles come later, from the owners (docs/keys-runbook.md), because only the people holding the keys can list them.
"""

import re
import uuid
from pathlib import Path

from . import spec

PLAIN_NAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]| (?! ))*[A-Za-z0-9]|[A-Za-z0-9]", re.ASCII)
HOUSE_YML ="""# {id}: a working label, not an address (docs/foundation.md section 3). Everything that identifies the place lives in
# sealed bundles, never here.
schema_version: 1
id: {id}
uuid: {uid}
name: {name}
"""
RETIRED_YML = """# Ids that were removed and may never be used again (a new object gets a new id; docs/foundation.md section 5).
schema_version: 1
retired: []
"""
SPEC_YML = "schema_version: 1\n"


class NewHouseError(ValueError):
    pass


def create(root, house_id, name=None):
    """Write houses/<id>/ with house.yml, retired.yml and an empty spec/; refuse a bad id or an existing house."""
    if not spec.SLUG.fullmatch(house_id or ""):
        raise NewHouseError(f"a house id is a lowercase slug (letters, digits, dashes), got {house_id!r}")
    label = name if name is not None else house_id.replace("-", " ").capitalize() + " house"
    if not PLAIN_NAME.fullmatch(label):
        raise NewHouseError("the name is plain words: letters, digits, single spaces and dashes")
    root = Path(root)
    house = root / "houses" / house_id
    if house.exists() or (root / "fixtures" / house_id).exists():
        raise NewHouseError(f"house {house_id!r} already exists")
    (house / "spec").mkdir(parents=True)
    (house / "house.yml").write_text(HOUSE_YML.format(id=house_id, uid=uuid.uuid4(), name=label))
    (house / "retired.yml").write_text(RETIRED_YML)
    (house / "spec" / "rooms.yml").write_text(SPEC_YML)
    return house
