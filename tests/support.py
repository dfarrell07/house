"""What the test modules share: the example house in a copy that a test may change, and what the checks and commands make of it."""

import contextlib
import io
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.house import __main__ as cli  # noqa: E402
from tools.house import plan, spec  # noqa: E402

KINDS = spec.load_kinds(ROOT / "schemas" / "kinds.toml")
SEALED = {"camera", "address", "latitude", "lat", "zip", "door_code", "true_north", "alarm_code"}
SVG = "{http://www.w3.org/2000/svg}"


def pts(*xy):
    """Exact points."""
    return [(Fraction(x), Fraction(y)) for x, y in xy]


class HouseCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.house = self.tmp / "example"
        shutil.copytree(ROOT / "fixtures" / "example", self.house)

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

    def mark(self, eid, status):
        self.edit("structure.yml", f"  - id: {eid}\n", f"  - id: {eid}\n    status: {status}\n")

    def add(self, kind, text):
        self.edit("structure.yml", f"\n{kind}:\n", f"\n{kind}:\n  - {{{text}}}\n")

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
        return plan.render(self.house, "Example cottage", KINDS, **kw)

    def drawn(self, **kw):
        """(the plan, its elements by id)."""
        root = ET.fromstring(self.svg(**kw))
        return root, {e.get("id"): e for e in root.iter() if e.get("id")}

    def command(self, cmd, **args):
        """(exit code, stdout, stderr) of a command on the house, in a checkout of its own at `self.tmp / "root"`."""
        root = self.tmp / "root"
        shutil.rmtree(root, ignore_errors=True)
        shutil.copytree(self.house, root / "fixtures" / "example")
        shutil.copytree(ROOT / "schemas", root / "schemas")
        shutil.copy(ROOT / "policy.toml", root / "policy.toml")
        given = SimpleNamespace(**{"cmd": cmd, "house": "example", "level": None, "state": None, "out": None, **args})
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            code = cli.run_query(given, root=root)
        return code, out.getvalue(), err.getvalue()
