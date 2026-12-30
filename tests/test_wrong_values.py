"""A wrong value in any field of any kind is one problem that names it: no other check trips over it, and `show` goes on."""

import copy
from collections import defaultdict
from itertools import zip_longest

import yaml
from support import KINDS, SEALED, HouseCase

from tools.house import query, spec

STAIR = {"id": "st-main", "level": "lv-1", "to": "lv-2", "path": [["5 m", "2 m"], ["8 m", "2 m"]], "width": "0.8 m", "risers": 16}
UPPER = {"id": "lv-2", "building": "bld-main", "elevation": "2.8 m", "order": 2}
INSTEAD = {"base": "on", "source": "branch_of", "into": "branch_of"}  # an element has one of the two
HOLDERS = (("buildings", "levels", "rooms", "walls", "products"), ("panels", "slabs", "posts", "beams"))  # what others are held against
SHAPES = {"polygon2": [["0 m", "0 m"], ["8 m", "6 m"], ["8 m", "0 m"], ["0 m", "6 m"]], "polyline2": [["0 m", "0 m"], ["0 m", "0 m"]]}


def wrong(field):
    """Values that do not fit a field of the schema: one that is no text, a text, and more."""
    if field.get("many"):
        return ["odd", [["x"]], *([["zz-none"]] if "ref" in field else [])]
    return [["x"], 7 if field.get("type") == "text" else "odd", *(["1 lbf"] if "dim" in field else []), *([field["max"] + 1] if type(field.get("max")) is int else []),
            *([SHAPES[field["type"]]] if field.get("type") in SHAPES else [])]


class WrongValues(HouseCase):
    def put(self, kind, elements):
        (self.house / "spec" / f"{kind}.yml").write_text(yaml.safe_dump({"schema_version": 1, kind: elements[kind]}))

    def test_each_is_one_problem(self):
        house = defaultdict(list, {"levels": [UPPER], "stairs": [STAIR]})
        for path in [*(self.house / "spec").iterdir()]:
            for kind, items in query.plain(spec.load_yaml(path)).items():
                if kind in KINDS:
                    house[kind] += items
            path.unlink()
        next(item for item in house["furnishings"] if item["id"] == "fur-lamp").pop("on")  # else it follows the desk
        cases = {kind: [(kind, name, value) for name, field in KINDS[kind]["fields"].items() for value in wrong(field)] for kind in house}
        for kind in house:
            self.put(kind, house)
        alone = [[case for kind in kinds for case in cases.pop(kind)] for kinds in HOLDERS]
        for together in zip_longest(*alone, *cases.values()):  # one of these, and one of each kind that nothing else is held against
            elements, told = copy.deepcopy(house), []
            for kind, name, value in filter(None, together):
                item = next((item for item in elements[kind] if name in item), elements[kind][0])
                item.pop(INSTEAD.get(name), None)
                item[name] = value
                told.append((item["id"], name))
                self.put(kind, elements)
            with self.subTest([case for case in together if case]):
                found = [p.split(": ")[1] for p in spec.validate_house(self.house, KINDS, SEALED)]
                self.assertEqual(sorted(p.split("[")[0] for p in found), sorted(".".join(one) for one in told))
                for eid, _ in told:
                    self.assertIn("referenced by", query.show(self.house, KINDS, eid))
            for kind, *_ in filter(None, together):
                self.put(kind, house)
