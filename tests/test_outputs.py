"""What the outputs have in common: the command, a future state, the same bytes each time, nothing from a spec that fails its checks,
nothing private, and a model file that is put only where it may go."""

import contextlib
import io
import os
import subprocess
import sys
from functools import partial
from pathlib import Path
from unittest import mock

from support import KINDS, ROOT, SEALED, HouseCase

from tools.house import __main__ as cli
from tools.house import dxf, export, frame, gltf, ifc, output, plan, quantities, spec, states, unmeasured

OUTPUTS = {  # command -> what it makes of (a house, the kinds, the future state that the house is)
    "export": export.render, "frame": frame.render, "gltf": gltf.render, "ifc": ifc.render,
    "plan": lambda house, kinds, state=None: plan.render(house, "Example cottage", kinds, None, state),
    "dxf": lambda house, kinds, state=None: dxf.render(house, "Example cottage", kinds, None, state),
    "quantities": lambda house, kinds, state=None: quantities.render(house, kinds, "openings"),
    "unmeasured": lambda house, kinds, state=None: unmeasured.render(house, kinds)}
LAYOUT = "../states/kitchen-reno/changes/cs-kitchen-layout.yml"
HASHES = """if True:
    import hashlib, sys
    from pathlib import Path
    from test_outputs import KINDS, OUTPUTS
    for cmd, render in OUTPUTS.items():
        made = render(Path(sys.argv[1]), KINDS)
        print(cmd, hashlib.sha256(made if isinstance(made, bytes) else made.encode()).hexdigest())"""


class Outputs(HouseCase):
    def setUp(self):
        super().setUp()
        # a hole in a floor, and a window that nobody measured in the future state
        self.edit("structure.yml", "    area: 12 m2\n", "    holes: [[[1 m, 1 m], [2 m, 1 m], [2 m, 2 m], [1 m, 2 m]]]\n")
        self.edit(LAYOUT, "to: {width: 1.8 m, sill: 1.05 m}", "to: {width: 1.8 m, sill: null}")

    def made(self, root, cmd, state=None):
        """What a command prints, or puts in its file."""
        code, out, err = self.command(cmd, root, state=state, table="openings")
        self.assertEqual((code, err if cmd != "unmeasured" else ""), (0, ""), cmd)  # it says when its list is empty
        return Path(out.strip()).read_bytes() if cmd in cli.MODELS else out

    def test_a_command_gives_the_house_as_built_or_in_a_future_state(self):
        root, view = self.checkout(), states.derived_house(self.house, KINDS, SEALED, "kitchen-reno")
        for cmd, render in OUTPUTS.items():
            with self.subTest(cmd):
                now, then = render(self.house, KINDS), render(view, KINDS, "kitchen-reno")
                self.assertNotEqual(now, then)
                said = "kitchen-reno" in (then.decode("latin-1") if isinstance(then, bytes) else then)
                self.assertEqual(said, cmd not in ("quantities", "unmeasured"))  # a plan says that it is one
                self.assertEqual([self.made(root, cmd, state) for state in (None, "as-built", "kitchen-reno")], [now, now, then])
                self.assertEqual(self.command(cmd, root, state="nope", table="openings")[:2], (1, ""))

    def test_a_look_at_an_element_may_be_one_into_a_future_state(self):
        with self.edited("systems.yml", "name: Kitchen power", "name: Test kitchen power"):
            root = self.checkout()
        with mock.patch.object(cli, "ROOT", root):
            for cmd, asked, now, then in (("show", "sys-kitchen-power", "- dev-fridge\n", "- dev-fridge\n- dev-dishwasher\n"), ("refs", "pnl-main", "", "cir-08\tpanel\n"),
                                          ("list", "cir", "", "cir-08\tcircuits\t\n")):
                for state, wanted in ((None, now), ("as-built", now), ("kitchen-reno", then)):
                    with self.subTest(cmd, state=state), contextlib.redirect_stdout(io.StringIO()) as out:
                        self.assertEqual(cli.main([cmd, "--house", "example", asked, *(["--state", state] if state else [])]), 0)
                        if cmd == "show":
                            self.assertIn("Test kitchen power", out.getvalue())
                        self.assertIn(wanted, out.getvalue())
                        self.assertEqual(state == "kitchen-reno", then in out.getvalue())
        with self.edited("structure.yml", "offset: 1 m\n    width: 1.2 m", "offset: 9 m\n    width: 1.2 m"):
            root = self.checkout()
        self.assertEqual(self.command("show", root, id="rm-kitchen")[0], 0)
        code, out, err = self.command("show", root, id="rm-kitchen", state="kitchen-reno")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("structure.yml", err)  # what is wrong now, and not what comes of it in the state

    def test_a_look_into_a_future_state_says_what_is_new_and_what_it_removes(self):
        root = self.checkout()
        for cmd, given in (("show", {"id": "dev-fridge"}), ("refs", {"id": "pnl-main"}), ("list", {"kind": "cir"})):
            self.assertIn("the planned state kitchen-reno, not", self.command(cmd, root, state="kitchen-reno", **given)[2])
            self.assertNotIn("planned state", self.command(cmd, root, **given)[2])
        self.assertIn("kitchen-reno (devices, new)\n", self.command("show", root, id="dev-dishwasher", state="kitchen-reno")[1])
        self.assertIn("kitchen-reno (devices)\n", self.command("show", root, id="dev-fridge", state="kitchen-reno")[1])
        for cmd in ("show", "refs"):
            self.assertIn("this state removes eq-sink-kitchen", self.command(cmd, root, id="eq-sink-kitchen", state="kitchen-reno")[2])

    def test_the_options_reach_the_command(self):
        for cmd, (_, own) in cli.OUTPUTS.items():
            given_as = "rooms" if own == "--table" else "x"
            with self.subTest(cmd), mock.patch.object(cli, "run_query", return_value=0) as run:
                self.assertEqual(cli.main([cmd, "--house", "example", "--state", "s", *([own, given_as] if own else [])]), 0)
                given, = run.call_args.args
                self.assertEqual((given.cmd, given.house, given.state), (cmd, "example", "s"))
                self.assertEqual(getattr(given, own[2:]) if own else given_as, given_as)

    def test_the_same_spec_gives_the_same_bytes_in_any_folder_and_any_run(self):
        found = []
        for seed, root in (("1", self.house), ("2", self.checkout() / "fixtures" / "example")):  # the order of a set goes with the seed
            found.append(subprocess.run([sys.executable, "-c", HASHES, str(root)], capture_output=True, text=True, check=True, env={
                **os.environ, "PYTHONHASHSEED": seed, "PYTHONPATH": os.pathsep.join((str(ROOT), str(ROOT / "tests")))}).stdout.splitlines())
        self.assertEqual(len(found[0]), len(OUTPUTS))
        self.assertEqual(*found)

    def test_the_house_as_built_has_nothing_new_and_nothing_that_goes(self):
        for word in (plan.NEW, plan.NEW_FILL, plan.GONE, "legend", "demolish"):
            self.assertNotIn(word, OUTPUTS["plan"](self.house, KINDS))

    def test_a_spec_or_a_state_that_fails_its_checks_gives_nothing(self):
        for name, old, new, state in ((LAYOUT, "width: 1.2 m, sill", "width: 1.3 m, sill", "kitchen-reno"),
                                      ("structure.yml", "offset: 1 m\n    width: 1.2 m", "offset: 9 m\n    width: 1.2 m", None)):
            with self.edited(name, old, new):
                root = self.checkout()
            for cmd in cli.OUTPUTS:
                with self.subTest(cmd, state=state):
                    code, out, err = self.command(cmd, root, state=state, table="openings")
                    self.assertEqual((code, out), (1, ""))
                    self.assertIn("op-n-window", err)
            self.assertFalse((root / "build").exists())

    def test_nothing_private_or_sealed_is_in_it(self):
        stored = spec.load_yaml(self.house / "inventory" / "inventory.yml")
        private = {str(self.tmp), *(item["id"] for kind in ("containers", "items") for item in stored[kind])}
        records = {"Invoice", "Example Furniture", "sha256", "d17955e1-e678-4893-8514-a10b849594e3"}  # an id that others may know
        names = {"Example cottage", "Kitchen window", "Desk"}
        sealed = {**KINDS, "openings": {**KINDS["openings"], "sealed": True}}
        for cmd, render in OUTPUTS.items():
            words = private | (records if cmd in ("gltf", "ifc", "plan", "dxf") else set()) | (names if cmd == "gltf" else set())
            made, less = (x if isinstance(x, bytes) else x.encode() for x in (render(self.house, KINDS), render(self.house, sealed)))
            self.assertEqual([word for word in words if word.encode() in made], [], cmd)
            self.assertNotIn(b"op-n-window", less, cmd)


class Files(HouseCase):
    """Where a model may be put."""

    def setUp(self):
        super().setUp()
        self.root = self.checkout()

    def test_a_model_goes_to_build_or_to_the_named_file(self):
        for cmd, (module, (suffix, _, kind)) in cli.MODELS.items():
            made = module.render(self.house, KINDS)
            for state, name in ((None, f"example{suffix}"), ("kitchen-reno", f"example_kitchen-reno{suffix}")):  # `_` is in no other id
                self.assertEqual(self.command(cmd, self.root, state=state)[:2], (0, f"{self.root / 'build' / name}\n"))
            self.assertEqual((self.root / "build" / f"example{suffix}").read_bytes(), made)
            target = self.tmp / "deep" / f"x{suffix}"
            for mask, mode in ((0o022, 0o644), (0o027, 0o640)):  # and over an older one; who may read it is up to the umask
                self.addCleanup(os.umask, os.umask(mask))
                self.assertEqual(self.command(cmd, self.root, out=str(target))[0], 0)
                self.assertEqual((target.read_bytes(), target.stat().st_mode & 0o777), (made, mode))
            target.write_text("notes")
            code, out, err = self.command(cmd, self.root, out=str(target))
            self.assertEqual((code, out, target.read_text()), (1, "", "notes"))
            self.assertIn(f"not {kind} model", err)

    put = staticmethod(partial(output.write, data=b"glTF new", suffix=".glb", magic=b"glTF", kind="a glTF"))

    def refused(self, target, why):
        with self.assertRaisesRegex(output.OutputError, why, msg=target):
            self.put(self.root, target)
        self.assertEqual([*self.tmp.rglob("*.new")], [])

    def test_only_a_model_is_replaced(self):
        self.refused(self.root / "build" / "house.yml", "must end in .glb")
        (self.tmp / "dir.glb").mkdir()
        self.refused(self.tmp / "dir.glb", "not a glTF")
        (old := self.tmp / "old.glb").write_bytes(b"glTF old")
        self.put(self.root, old)
        self.assertEqual(old.read_bytes(), b"glTF new")

    def test_inside_the_checkout_only_build_is_written(self):
        for out in ("x.glb", "fixtures/example/x.glb", "build/../fixtures/example/x.glb", "build/../x.glb"):
            self.refused(self.root / out, "under build/")
            self.assertFalse((self.root / out).exists(), out)
        for out in ("build/a/x.glb", "build/../../beside.glb"):
            self.put(self.root, self.root / out)
        self.assertTrue((self.root / "build" / "a" / "x.glb").is_file() and (self.tmp / "beside.glb").is_file())
        (self.tmp / "outside").symlink_to(self.root / "fixtures")
        self.refused(self.tmp / "outside" / "x.glb", "under build/")
        if (self.tmp / "ROOT").exists():  # a case-insensitive filesystem: the same folder by another name
            self.refused(self.tmp / "ROOT" / "x.glb", "under build/")

    def test_no_symlink_is_written_through(self):
        for link, target in (("build/example.glb", "fixtures/example/house.yml"), ("build", "fixtures/example"), ("build", "..")):
            root = self.root = self.checkout()
            (root / link).parent.mkdir(exist_ok=True)
            (root / link).symlink_to(root / target)
            self.refused(root / "build" / "example.glb", "symlink")
            self.assertEqual((root / "fixtures" / "example" / "house.yml").read_bytes(), (self.house / "house.yml").read_bytes())
            self.assertEqual([p for p in self.tmp.rglob("*.glb") if not p.is_symlink()], [], link)
        (self.tmp / "real.glb").write_bytes(b"glTF")
        (self.tmp / "link.glb").symlink_to(self.tmp / "real.glb")
        self.refused(self.tmp / "link.glb", "symlink")
