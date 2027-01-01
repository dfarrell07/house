"""What the test modules share: the example house in a copy that a test may change, and what the checks and commands make of it."""

import contextlib
import io
import math
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.foundation import policy
from tools.house import __main__ as cli  # noqa: E402
import yaml  # noqa: E402

from tools.house import plan, query, spec, states  # noqa: E402

KINDS = spec.load_kinds(ROOT / "schemas" / "kinds.toml")
SEALED = {"camera", "address", "latitude", "lat", "zip", "door_code", "true_north", "alarm"}
SVG = "{http://www.w3.org/2000/svg}"


def git(root, *args):
    """Run git in a made-up repository, without the settings of whoever runs the tests."""
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c",
                    "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args], check=True, capture_output=True)


def pts(*xy):
    """Exact points."""
    return [(Fraction(x), Fraction(y)) for x, y in xy]


def points(e, steps=8):
    """The points in mm of a line, polyline, polygon or path of the plan, with `steps` more or less evenly along each arc."""
    if e.get("x1"):
        return [(float(e.get("x1")), float(e.get("y1"))), (float(e.get("x2")), float(e.get("y2")))]
    out = []
    for command, rest in re.findall("([MLA])([^MLAZ]*)", e.get("d") or "M" + e.get("points").replace(" ", " L")):
        x, y = map(float, rest.split()[-1].split(","))
        if command == "A":
            radius, right = float(rest.split(",")[0]), rest.split()[3] == "1"
            (ax, ay), half = out[-1], math.dist(out[-1], (x, y)) / 2
            lean, side = math.sqrt(max(radius**2 - half**2, 0)) / half / 2, 1 if right else -1  # the centre is to the right of the chord
            cx, cy = (ax + x) / 2 - (y - ay) * lean * side, (ay + y) / 2 + (x - ax) * lean * side
            first = math.atan2(ay - cy, ax - cx)
            turn = side * 2 * math.asin(min(half / radius, 1))
            out += [(cx + radius * math.cos(first + turn * k / steps), cy + radius * math.sin(first + turn * k / steps)) for k in range(1, steps)]
        out.append((x, y))
    return out


class HouseCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.house = self.tmp / "example"
        shutil.copytree(ROOT / "fixtures" / "example", self.house)
        self.view = self.house  # what the drawings and models are made of: the house, or a `state` of it

    def edit(self, name, old, new):
        """Replace a text of a spec file, which must be there."""
        p = self.house / "spec" / name
        text = p.read_text()
        self.assertIn(old, text)
        p.write_text(text.replace(old, new))

    @contextlib.contextmanager
    def edited(self, name, old, new):
        """`edit`, undone at the end."""
        p = self.house / "spec" / name
        text = p.read_text()
        self.edit(name, old, new)
        try:
            yield
        finally:
            p.write_text(text)

    def marked(self, new=(), gone=()):
        """The house as a future state that added its elements `new` and removes `gone`, unchecked, which the drawings and models then show."""
        index = query.plain_index(self.house, KINDS)
        after, before = ({e: found for e, found in index.items() if e not in left_out} for left_out in (gone, new))
        self.view = query.View(query.meta(self.house), after, before)
        return self.view

    def state(self, *operations):
        """The future state `t` of the house, checked, which the drawings and models then show. An operation as a state has it, or shorter:
        an id for what goes, (kind, fields of an element) for what comes."""
        index, ops = query.index(self.house), []
        for op in operations:
            if isinstance(op, str):
                op = {"op": "remove", "id": op, "expect": {k: v for k, v in query.plain(index[op][1]).items() if k != "id"}}
            elif isinstance(op, tuple):
                op = {"op": "add", "kind": op[0], "element": yaml.safe_load(f"{{{op[1]}}}")}
            ops.append(op)
        folder = self.house / "states" / "t" / "changes"
        folder.mkdir(parents=True, exist_ok=True)
        (folder.parent / "state.yml").write_text("schema_version: 1\nbase: as-built\nchanges: [cs-t]\n")
        (folder / "cs-t.yml").write_text(yaml.safe_dump({"schema_version": 1, "intent": "A test.", "rationale": "A test.", "operations": ops}))
        self.view = states.derived_house(self.house, KINDS, SEALED, "t")
        return self.view

    def add(self, kind, text):
        self.edit("structure.yml", f"\n{kind}:\n", f"\n{kind}:\n  - {{{text}}}\n")

    def more(self, kind, *items):
        """Elements of a kind in a file of their own, in place of what an earlier call put there."""
        (self.house / "spec" / f"{kind}-more.yml").write_text(f"schema_version: 1\n{kind}:\n" + "".join(f"  - {{{i}}}\n" for i in items))

    def piece(self, form, extra="", at="[2 m, 1.5 m]", room="rm-kitchen"):
        self.edit("structure.yml", "products:", f"  - id: fur-test\n    room: {room}\n    form: {form}\n    at: {at}\n{extra}products:")

    def close(self, got, wanted, delta=1e-5):
        for a, b in zip(got, wanted, strict=True):
            self.assertAlmostEqual(a, b, delta=delta, msg=f"{got} != {wanted}")

    def problems(self, kinds=KINDS):
        return spec.validate_house(self.house, kinds, SEALED)

    def fine(self):
        self.assertEqual(self.problems(), [])

    def has(self, *words):
        """The first problem that names all the words."""
        problems = self.problems()
        found = [p for p in problems if all(w in p for w in words)]
        self.assertTrue(found, f"no problem with {words}: {problems}")
        return found[0]

    def one(self, *words):
        """The only problem there is, which names all the words."""
        found = self.problems()
        self.assertEqual(len(found), 1, found)
        for w in words:
            self.assertIn(w, found[0])
        return found[0]

    def svg(self, **kw):
        return plan.render(self.view, "Example cottage", KINDS, **kw)

    def drawn(self, **kw):
        """(the plan, its elements by id)."""
        root = ET.fromstring(self.svg(**kw))
        return root, {e.get("id"): e for e in root.iter() if e.get("id")}

    def set_layout(self, root, layout):
        rules = root / "policy.toml"
        rules.write_text(re.sub(r'(?m)^layout\s*=.*$', f'layout = "{layout}"', rules.read_text()))
        self.assertEqual(policy.load(rules)["decisions"]["layout"], layout)

    def checkout(self):
        """A checkout with this house as its example, at `self.tmp / "root"`."""
        root = self.tmp / "root"
        shutil.rmtree(root, ignore_errors=True)
        shutil.copytree(self.house, root / "fixtures" / "example")
        shutil.copytree(ROOT / "schemas", root / "schemas")
        # Keep the file rules, but start with undecided switches whatever the owners have chosen.
        rules = (ROOT / "policy.toml").read_text()
        (root / "policy.toml").write_text(re.sub(r"(?ms)^\[decisions\].*?(?=^\[|\Z)", '[decisions]\nlayout = "open"\n\n', rules))
        return root

    def command(self, cmd, root=None, **args):
        """(exit code, stdout, stderr) of a command on the house in `root`, else in a new checkout."""
        given = SimpleNamespace(**{"cmd": cmd, "house": "example", "level": None, "state": None, "out": None, **args})
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            code = cli.run_query(given, root=root or self.checkout())
        return code, out.getvalue(), err.getvalue()
