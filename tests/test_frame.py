"""The frame: posts, beams and braces as nodes, members, joints and supports, as the spec says and with nothing dropped in silence."""

import json
import math
import random
import time
import unittest
from collections import defaultdict

from support import KINDS
from test_supports import FLOOR, SupportCase

from tools.house import export, frame

KIND = {"posts": ("post", "pile"), "beams": ("beam",), "braces": ("brace",)}


class FrameCase(SupportCase):
    BRACE = {"id": "brace-t", "level": "lv-1", "path": "[[20 m, 0.1 m], [20 m, 3 m]]", "heights": "[-0.9 m, -0.3 m]", "width": "40 mm",
             "depth": "0.1 m", "ties": "[post-a, post-b]"}

    def brace(self, *braces):
        """Braces like `BRACE` but for the fields given, None for one left out."""
        self.more("braces", *(", ".join(f"{k}: {v}" for k, v in {**self.BRACE, **fields}.items() if v is not None) for fields in braces))

    def frame(self, state=None, own=True):
        """The frame of the house, held against the spec: of the elements that a test wrote, unless `own` is false."""
        self.fine()
        d = json.loads(frame.render(self.house, KINDS, state))
        self.at = {n["id"]: (n["x"], n["y"], n["z"]) for n in d["nodes"]}
        self.lines = defaultdict(list)
        for m in d["members"]:
            self.lines[m["of"], m["line"]].append(m)
        self.sound(d)
        if own:
            for key, name in (("members", "of"), ("joints", "of"), ("supports", "of"), ("missing", "element")):
                d[key] = [x for x in d[key] if "deck" not in x[name]]
        return d

    def sound(self, d):
        """What holds for the frame of any house."""
        self.assertEqual(len(self.at), len(d["nodes"]))
        spec, on = export.build(self.house, KINDS), defaultdict(set)
        for (eid, number), members in self.lines.items():
            ends = [m["from"] for m in members] + [members[-1]["to"]]
            self.assertEqual([m["to"] for m in members], ends[1:], eid)
            on[eid].update(ends)
            long = sum(self.apart(m["from"], m["to"]) for m in members)
            self.assertGreater(min(self.apart(m["from"], m["to"]) for m in members), 0.0004, eid)
            self.assertAlmostEqual(long, self.apart(ends[0], ends[-1]), 4, eid)  # straight
            if "length" in spec["derived"][eid]:
                self.assertAlmostEqual(long, spec["derived"][eid]["length"]["si"], 4, eid)
            for m in members:
                self.assertEqual(m["id"], f"{eid}/{number}/{members.index(m) + 1}" if (eid, 2) in self.lines else f"{eid}/{members.index(m) + 1}")
                along = [b - a for a, b in zip(self.at[m["from"]], self.at[m["to"]], strict=True)]
                self.assertAlmostEqual(sum(a * b for a, b in zip(along, m["section"]["across"], strict=True)), 0, 5)
                self.assertAlmostEqual(math.hypot(*m["section"]["across"]), 1, 6)
        for j in d["joints"]:
            self.assertTrue(j["node"] in on[j["of"]] and j["to_node"] in on[j["to"]], j)
            self.close(j["offset"], [a - b for a, b in zip(self.at[j["node"]], self.at[j["to_node"]], strict=True)])
        for s in d["supports"]:
            self.assertIn(s["node"], on[s["of"]])
        self.assertEqual(self.at.keys(), set().union(*on.values()) if on else set(), "a node of no member")
        self.assertEqual(sum(map(len, [{n for m in members for n in (m["from"], m["to"])} for members in self.lines.values()])), len(self.at),
                         "a node of two pieces")
        self.assertEqual(len({(j["node"], j["to_node"]) for j in d["joints"]}), len(d["joints"]), "joined twice")
        told = {(x["of"], x["to"]) for x in d["joints"]} | {(x["of"], x["on"]) for x in d["supports"]}
        told |= {(x["element"], x["link"]) for x in d["missing"] if "link" in x}
        links = {(e["id"], to) for kind in KIND for e in spec["elements"].get(kind, []) if e["id"] not in d["demolish"]
                 for to in e.get("ties" if kind == "braces" else "on", [])}
        told |= {(b, a) for a, b in told if (b, a) in links}  # two braces that name each other are joined once
        self.assertEqual(told - {(s["of"], None) for s in d["supports"]}, links)
        self.assertEqual(sorted([*on, *d["left_out"], *d["demolish"]]), sorted(e["id"] for kind in KIND for e in spec["elements"].get(kind, [])))
        self.assertLessEqual(set(d["left_out"]), {x["element"] for x in d["missing"]})

    def apart(self, a, b):
        return math.dist(self.at[a], self.at[b])

    def places(self, eid, line=1):
        """Where the nodes of a piece are, in order."""
        members = self.lines[eid, line]
        return [self.at[n] for n in [m["from"] for m in members] + [members[-1]["to"]]]


class Example(FrameCase):
    def test_the_deck(self):
        d = self.frame(own=False)
        self.assertEqual((d["missing"], d["doubts"], d["left_out"], d["demolish"], "state" in d), ([], [], [], [], False))
        self.assertEqual(self.places("post-deck-1"), [(5.9, -7.77, z) for z in (-0.9, -0.6, -0.568, -0.388)])  # foot, ground, brace, top
        self.assertEqual(self.places("beam-deck-joists", 2), [(5.95, y, -0.1205) for y in (-5.07, -7.77, -8.07)])
        self.assertEqual([m["section"] for m in self.lines["beam-deck", 1]][0], {"shape": "rect", "width": 0.09, "depth": 0.195, "across": [0, 1, 0]})
        self.assertEqual({(j["of"], j["to"], j["how"], *j["offset"]) for j in d["joints"]}, {
            ("beam-deck", "post-deck-1", "rests", 0, 0, 0.0975), ("beam-deck", "post-deck-2", "rests", 0, 0, 0.0975),
            ("beam-deck-joists", "beam-deck", "rests", 0, 0, 0.17),
            ("brace-deck-1", "post-deck-1", "tied", 0.045, 0, 0), ("brace-deck-1", "beam-deck", "tied", 0, 0, -0.0975),
            ("brace-deck-2", "post-deck-2", "tied", -0.045, 0, 0), ("brace-deck-2", "beam-deck", "tied", 0, 0, -0.0975)})
        self.assertEqual({(j["fastening"], j.get("gap")) for j in d["joints"] + d["supports"]}, {(None, None)})
        self.assertEqual({(s["on"], s["how"]) for s in d["supports"]},  # the joists end at the edge of the ground slab
                         {("slab-ground", "beside"), ("slab-footing-1", "rests"), ("slab-footing-2", "rests")})
        paths = {x["element"]: (x["form"], x["on"]) for x in d["load_paths"]}
        self.assertEqual((paths["slab-deck"], paths["slab-ground"], paths["wall-n-01"][1]), (("floor", ["beam-deck-joists"]), ("ground", []), []))
        self.assertIn("roof-main", paths)
        self.assertEqual([(s["of"], s["on"], s["form"]) for s in d["supports"]], [("beam-deck-joists", "slab-ground", "ground")] * 8 + [
            ("post-deck-1", "slab-footing-1", "footing"), ("post-deck-2", "slab-footing-2", "footing")])
        self.assertEqual({k: d["supports"][-1][k] for k in ("base", "ground", "in_ground", "above", "carried_by")},
                         {"base": -0.9, "ground": -0.6, "in_ground": 0.3, "above": 0, "carried_by": []})

    def test_the_command(self):
        code, out, _ = self.command("frame")
        self.assertEqual((code, out), (0, frame.render(self.house, KINDS)))
        code, out, _ = self.command("frame", state="deck-post")
        d = json.loads(out)
        self.assertEqual((code, d["state"]), (0, "deck-post"))
        self.assertIn("post-deck-3", {j["to"] for j in d["joints"]})
        self.edit("slabs.yml", "on: [post-deck-1, post-deck-2]", "on: [post-deck-1, post-nowhere]")
        code, out, err = self.command("frame")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("beam-deck.on", err)

    def test_the_words_of_the_owner_stay_out(self):
        self.edit("slabs.yml", "    name: Deck beam\n", "    name: Hunter beam\n    notes: hunter\n")
        self.fine()
        self.assertNotIn("unter", frame.render(self.house, KINDS))


class Meeting(FrameCase):
    def test_a_beam_over_posts_on_a_slant(self):
        path = "[[20 m, 0 m], [23 m, 4 m]]"  # 5 m long; the page's y runs down, the frame's up
        self.build(path=path, on="[post-a, post-b]", posts={"a": {"at": "[20.3 m, 0.4 m]", "rotation": "30 deg", "depth": "0.3 m"}, "b": {"at": "[22.4 m, 3.2 m]"}})
        self.frame()
        self.assertEqual(self.places("beam-t"), [(20, 0, -0.1), (20.3, -0.4, -0.1), (22.4, -3.2, -0.1), (23, -4, -0.1)])
        self.close(self.lines["beam-t", 1][0]["section"]["across"], (0.8, 0.6, 0))
        self.close(self.lines["post-a", 1][0]["section"]["across"], (math.cos(math.pi / 6), -0.5, 0))  # clockwise as drawn

    def test_a_beam_beside_its_post(self):
        self.build(path="[[20.15 m, 0 m], [20.15 m, 6 m]]", posts=dict.fromkeys("abc", {"top": "0.1 m"}))  # bolted to the side of it
        d = self.frame()
        self.assertEqual({(*j["offset"], j["how"]) for j in d["joints"]}, {(0.15, 0, 0, "beside")})
        self.assertEqual(self.places("post-b"), [(20, -3, z) for z in (-1, -0.1, 0.1)])

    def test_two_beams_that_end_over_one_post_are_joined_to_it_only(self):
        other = "id: beam-u, level: lv-1, path: [[20 m, 3 m], [20 m, 6 m]], width: 0.1 m, height: 0.2 m, top: 0 m, on: [post-b, post-c]"
        self.build(other, path="[[20 m, 0 m], [20 m, 3 m]]", on="[post-a, post-b]")
        d = self.frame()
        self.assertEqual(self.places("beam-t")[-1], self.places("beam-u")[0])
        self.assertEqual([(j["of"], j["to"]) for j in d["joints"]], [("beam-t", "post-a"), ("beam-t", "post-b"), ("beam-u", "post-b"), ("beam-u", "post-c")])
        self.build(other.replace("post-b, ", ""), path="[[20 m, 0 m], [20 m, 3 m]]", on="[post-a]")  # they butt, and nothing is under it
        d = self.frame()
        self.assertEqual([(j["of"], j["to"]) for j in d["joints"]], [("beam-t", "post-a"), ("beam-u", "post-c")])
        self.assertEqual([x["doubt"] for x in d["doubts"] if "beam" in x["element"]], ["rests on fewer than two places of what it is on"] * 2)

    def test_a_post_stands_on_every_beam_under_it(self):
        self.build(posts={"b": {"on": "[beam-t]", "base": None, "top": "2 m", "at": "[20.05 m, 3 m]", "width": "0.25 m", "depth": "0.25 m"}},
                   on="[post-a, post-c]", spacing="0.1 m", count="3", height="0.3 m")
        joints = [j for j in self.frame()["joints"] if j["of"] == "post-b"]
        self.assertEqual([j["to_node"].split(":")[0] for j in joints], ["beam-t/1", "beam-t/2", "beam-t/3"])
        self.close(sum((j["offset"] for j in joints), []), (0.05, 0, 0.15, -0.05, 0, 0.15, -0.15, 0, 0.15))
        self.assertEqual({j["how"] for j in joints}, {"rests"})
        self.edit("beams-more.yml", "spacing: 0.1 m", "spacing: 1 m")
        self.assertEqual([j["to_node"].split(":")[0] for j in self.frame()["joints"] if j["of"] == "post-b"], ["beam-t/1"])

    def test_a_gap_and_a_row_that_is_partly_held_are_told(self):
        self.build(posts={"b": {"top": "-0.3 m"}}, spacing="0.1 m", count="7")
        d = self.frame()
        self.assertEqual({(j["to"], j.get("gap")) for j in d["joints"]}, {("post-a", None), ("post-b", 0.1), ("post-c", None)})
        self.assertIn({"element": "beam-t", "doubt": "5 of 7 rest on fewer than two places of what it is on"}, d["doubts"])
        self.assertIn({"element": "post-a", "doubt": "nothing says what carries post-a"}, d["doubts"])

    def test_a_row_of_joists_over_two_beams(self):
        beams = [f"id: beam-{n}, level: lv-1, path: [[19 m, {y} m], [23 m, {y} m]], width: 0.1 m, height: 0.2 m, top: 0 m, on: [post-b]"
                 for n, y in (("u", 2.95), ("v", 4))]
        self.build(*beams, path="[[21 m, 5 m], [21 m, 2.8 m]]", spacing="0.5 m", count="3", width="40 mm", top="0.2 m", on="[beam-u, beam-v]")
        self.edit("beams-more.yml", "top: 0 m, on: [post-b]", "top: 0 m")
        d = self.frame()
        self.assertEqual([self.places("beam-t", n)[0][0] for n in (1, 2, 3)], [21, 20.5, 20])  # to the left of its way up the page
        self.assertEqual(len(d["joints"]), 6)
        self.assertEqual([p[0] for p in self.places("beam-u")], [19, 20, 20.5, 21, 23])
        self.build(*beams, path="[[23.5 m, 5 m], [23.5 m, 2.8 m]]", spacing="0.5 m", count="3", width="40 mm", top="0.2 m", on="[beam-u, beam-v]")
        self.edit("beams-more.yml", "top: 0 m, on: [post-b]", "top: 0 m")
        self.assertIn({"element": "beam-t", "field": "on", "line": 1}, self.frame()["missing"])  # it hangs in the air, half a metre past both

    def test_a_joist_in_a_hanger_ends_at_the_face(self):
        self.build("id: beam-u, level: lv-1, path: [[20.05 m, 1 m], [23 m, 1 m]], width: 40 mm, height: 0.1 m, top: 0 m, on: [beam-t]")
        joint, = [j for j in self.frame()["joints"] if j["of"] == "beam-u"]
        self.assertEqual((joint["node"], joint["offset"]), ("beam-u:0", [0.05, 0, 0.05]))

    def test_a_beam_that_lies_on_something_rests_all_along(self):
        self.more("walls", "id: wall-t, level: lv-1, path: [[20 m, 1 m], [20 m, 8 m]], thickness: 0.2 m, height: 1 m, on: [slab-t]")
        self.more("slabs", f"id: slab-t, level: lv-1, form: floor, outline: {FLOOR}, on: [post-a]")
        self.build("id: beam-u, level: lv-1, path: [[20 m, 0 m], [20 m, 2 m]], width: 0.1 m, height: 0.1 m, top: 1.4 m, on: [beam-t]",
                   top="1.2 m", on="[wall-t]", posts={"a": {"top": "0 m"}})
        self.edit("beams-more.yml", "top: 1.4 m", "top: 1.3 m")
        d = self.frame()
        under = [s for s in d["supports"] if s["of"] == "beam-t"]
        self.assertEqual({(s["form"], s["above"], *s["carried_by"]) for s in under}, {("wall", 0.1, "slab-t")})
        self.close([self.at[s["node"]][1] for s in under], [-0.9 - 0.51 * (n + 0.5) for n in range(10)])  # from the end of the wall to its own
        self.assertEqual([self.at[j["node"]][1] for j in d["joints"]], [-0.25, -0.75, -1.25, -1.75])

    def test_posts_on_posts_and_on_a_beam(self):
        self.build(posts={"b": {"on": "[beam-t]", "base": None, "top": "2 m"}}, on="[post-a, post-c]")
        self.more("walls", "id: wall-t, level: lv-1, path: [[21 m, 0 m], [21 m, 6 m]], thickness: 0.2 m, height: 1 m")
        self.edit("posts-more.yml", "\nposts:\n", "\nposts:\n  - {id: post-t, level: lv-1, at: [20 m, 3 m], width: 0.2 m, depth: 0.2 m, top: 3 m, on: [post-b]}\n"
                                                  "  - {id: post-u, level: lv-1, at: [21 m, 3 m], width: 0.2 m, depth: 0.2 m, top: 3 m, on: [wall-t]}\n")
        d = self.frame()
        found = {(j["of"], j["to"]): j for j in d["joints"]}
        self.assertEqual(found["post-b", "beam-t"]["offset"], [0, 0, 0.1])
        self.assertEqual((found["post-t", "post-b"]["offset"], found["post-t", "post-b"]["how"]), ([0, 0, 0], "rests"))
        self.assertIn(("post-u", "wall"), [(s["of"], s["form"]) for s in d["supports"]])


class Ground(FrameCase):
    def test_what_is_known_of_a_pile(self):
        for base, ground, places, told in (("-3 m", "-0.5 m", (-3, -0.5, -0.2), (-3, -0.5, 2.5)), (None, "-0.5 m", (-0.5, -0.2), (None, -0.5, None)),
                                           ("-3 m", None, (-3, -0.2), (-3, None, None)), ("-3 m", "0 m", (-3, -0.2), (-3, 0, 3))):
            with self.subTest(base=base, ground=ground):
                self.build(posts={"b": {"form": "pile", "base": base, "ground": ground}})
                d = self.frame()
                self.assertEqual([z for *_, z in self.places("post-b")], list(places))
                self.assertEqual({m["kind"] for m in self.lines["post-b", 1]}, {"pile"})
                support, = [s for s in d["supports"] if s["of"] == "post-b"]
                self.assertEqual((support["base"], support["ground"], support["in_ground"]), told)
                self.assertEqual((support["on"], support["form"], support["above"]), (None, "pile", None))
                self.assertEqual([x["field"] for x in d["missing"] if x["element"] == "post-b"],
                                 [k for k, v in (("base", base), ("material", None), ("ground", ground)) if v is None])
        self.build(posts={"b": {"form": "pile", "base": None}})
        self.assertEqual(self.frame()["left_out"], ["post-b"])

    def test_a_post_on_something_that_is_not_named(self):
        d = {s["of"]: s for s in (self.build(), self.frame())[1]["supports"]}["post-a"]
        self.assertEqual((d["on"], d["form"], d["base"], d["ground"]), (None, None, -1, None))

    def test_heights_count_from_the_level_and_buildings_are_apart(self):
        self.add("levels", "id: lv-2, building: bld-main, order: 2, elevation: 2.7 m")
        self.build(level="lv-2", top="-2.7 m")
        self.frame()
        self.assertEqual(self.places("beam-t")[0], (20, 0, -0.1))
        self.edit("structure.yml", "buildings:\n", "buildings:\n  - {id: bld-2, name: Shed}\n")
        self.edit("structure.yml", "id: lv-2, building: bld-main", "id: lv-2, building: bld-2")
        d = self.frame()  # nobody says how the two frames lie to each other
        self.assertEqual([x["link"] for x in d["missing"] if "link" in x], ["post-a", "post-b", "post-c"])


class Braces(FrameCase):
    def test_a_cross_between_two_posts(self):
        self.build()
        self.brace({}, {"id": "brace-u", "heights": "[-0.3 m, -0.9 m]", "pulls_only": "true", "shape": "round", "width": "20 mm", "depth": "20 mm"})
        d = self.frame()
        self.assertEqual([z for *_, z in self.places("post-a")], [-1, -0.9, -0.3, -0.2])
        self.assertEqual((len(self.lines["brace-t", 1]), len(self.lines["brace-u", 1])), (1, 1))  # nothing says that they are fastened where they cross
        self.assertEqual([(m["pulls_only"], m["section"]["shape"]) for eid in ("brace-t", "brace-u") for m in self.lines[eid, 1]], [(False, "rect"), (True, "round")])
        self.assertEqual({(tuple(j["offset"]), j["how"]) for j in d["joints"] if "brace" in j["of"]}, {((0, 0, 0), "tied")})

    def test_a_board_on_the_outside_past_three_posts(self):
        self.build()
        self.brace({"path": "[[20.12 m, 0 m], [20.12 m, 6 m]]", "heights": "[-0.9 m, -0.3 m]", "ties": "[post-c, post-a, post-b]"})
        d = self.frame()
        ties = {j["to"]: j for j in d["joints"] if j["of"] == "brace-t"}
        self.assertEqual([ties[f"post-{n}"]["node"] for n in "abc"], ["brace-t:1", "brace-t:2", "brace-t:3"])  # its ends run past by 10 cm
        self.close(ties["post-a"]["offset"], (0.12, 0, 0))
        self.close(ties["post-b"]["offset"], (0.12, 0, 0))

    def test_a_level_brace_beside_a_beam_is_joined_where_the_beam_is(self):
        self.build(path="[[20 m, 0 m], [20 m, 1 m]]", on="[post-a]", height="0.3 m")
        self.brace({"path": "[[20.07 m, 0.2 m], [20.07 m, 6 m]]", "heights": "[-0.1 m, -0.1 m]", "ties": "[beam-t, post-c]"})
        d = self.frame()
        self.close([self.at[j["node"]][1] for j in d["joints"] if j["to"] == "beam-t"], (-0.4, -0.8))  # they run together from 0.2 to 1 m
        self.assertFalse([x for x in d["doubts"] if x["element"] == "brace-t"])

    def test_two_braces_tied_to_each_other_are_joined_once(self):
        self.build()
        self.brace({"ties": "[post-a, post-b, brace-u]"}, {"id": "brace-u", "heights": "[-0.3 m, -0.9 m]", "ties": "[post-a, post-b, brace-t]"})
        joint, = [j for j in self.frame()["joints"] if j["of"][:5] == j["to"][:5] == "brace"]
        self.assertEqual((joint["of"], joint["to"], joint["offset"], joint["node"], joint["to_node"]),
                         ("brace-t", "brace-u", [0, 0, 0], "brace-t:1", "brace-u:1"))

    def test_a_brace_held_at_one_end(self):
        free = {"element": "brace-t", "doubt": "an end of it is free: all that it is tied to is in one half of it"}
        for ties in ("[post-a]", "[post-a, brace-u]", "[post-a, post-b]"):
            with self.subTest(ties):
                self.build()
                self.brace({"ties": ties}, {"id": "brace-u", "heights": "[-0.3 m, -0.9 m]"})
                self.assertEqual(free in self.frame()["doubts"], "post-b" not in ties)

    def test_a_brace_between_two_girders_is_tied_to_both(self):
        self.build(path="[[19.927 m, 0 m], [19.927 m, 6 m]]", width="38 mm", height="0.3 m", spacing="0.146 m", count="2", on="[post-a]")
        self.edit("beams-more.yml", "on: [post-a]", "on: [post-a, post-b, post-c]")
        self.brace({"path": "[[20 m, 3.1 m], [20 m, 3.6 m]]", "heights": "[-0.8 m, -0.4 m]", "ties": "[post-b, beam-t]", "width": "38 mm"})
        ties = [(j["to_node"].split(":")[0], j["offset"][0], j.get("gap")) for j in self.frame()["joints"] if j["of"] == "brace-t"]
        self.assertEqual(ties[1:], [("beam-t/1", 0.073, -0.05), ("beam-t/2", -0.073, -0.05)])

    def test_a_knee_brace_up_to_a_beam_that_runs_with_it(self):
        self.build()
        self.brace({"path": "[[20 m, 3.1 m], [20 m, 3.5 m]]", "heights": "[-0.6 m, -0.2 m]", "ties": "[post-b, beam-t]"})
        ties = {j["to"]: j for j in self.frame()["joints"] if j["of"] == "brace-t"}
        self.assertEqual([(ties[to]["node"], ties[to]["offset"]) for to in ("post-b", "beam-t")],
                         [("brace-t:0", [0, -0.1, 0]), ("brace-t:1", [0, 0, -0.1])])

    def test_a_tie_to_a_row_a_slab_and_a_wall(self):
        self.build("id: beam-j, level: lv-1, path: [[19 m, 2 m], [23 m, 2 m]], width: 40 mm, height: 0.1 m, top: 0.1 m, spacing: 0.5 m, count: 5", posts={"a": {"base": "-0.9 m"}})
        self.more("slabs", f"id: slab-t, level: lv-1, form: ground, top: -0.95 m, outline: {FLOOR}")
        self.more("walls", "id: wall-t, level: lv-1, path: [[22 m, 5 m], [22 m, 8 m]], thickness: 0.1 m, height: 1 m")
        self.brace({"path": "[[22 m, 0.8 m], [22 m, 1.5 m]]", "heights": "[-0.9 m, 0 m]", "ties": "[slab-t, beam-j]"},  # up to the third
                   {"id": "brace-u", "path": "[[19.5 m, 0 m], [19.5 m, 2 m]]", "heights": "[0 m, 0 m]", "ties": "[beam-j]"},  # across all five
                   {"id": "brace-w", "path": "[[22.15 m, 4 m], [22.15 m, 8 m]]", "heights": "[0 m, 3 m]", "ties": "[wall-t]"})
        d = self.frame()
        ties = [(j["of"], self.at[j["to_node"]][1]) for j in d["joints"] if "brace" in j["of"]]
        self.assertEqual(ties, [("brace-t", -1.5), *(("brace-u", y) for y in (-2, -1.5, -1, -0.5, 0))])
        found = [(s["of"], s["form"], *self.at[s["node"]][1:]) for s in d["supports"] if "brace" in s["of"]]
        self.assertEqual(found[0], ("brace-t", "ground", -0.8, -0.9))
        self.assertEqual({one[:2] for one in found[1:]}, {("brace-w", "wall")})
        self.assertTrue(all(-8 <= y <= -4.9 for *_, y, _ in found[1:]))


class Unknown(FrameCase):
    def test_a_missing_size_is_named_and_not_guessed(self):
        self.brace({})
        out = {"beam-t": ("path", "top", "height"), "post-b": ("at", "top"), "brace-t": ("path", "heights")}
        for eid, keys in (("beam-t", ("path", "width", "height", "top", "on")), ("post-b", ("at", "width", "depth", "top", "base")),
                          ("brace-t", ("path", "heights", "width", "depth", "ties"))):
            for key in keys:
                with self.subTest(eid=eid, key=key):
                    self.build(**({key: None} if eid == "beam-t" else {}), posts={"b": {key: None}} if eid == "post-b" else None)
                    self.brace({key: None} if eid == "brace-t" else {})
                    d = self.frame()
                    self.assertIn({"element": eid, "field": "on" if key == "base" else key}, d["missing"])
                    self.assertEqual(d["left_out"], [eid] if key in (*out[eid], "base") else [])
                    if key in ("width", "depth"):
                        self.assertEqual([m["section"][key] for m in self.lines[eid, 1]], [None] * len(self.lines[eid, 1]))
        self.build(spacing="0.4 m")
        self.assertEqual(self.frame()["left_out"], ["beam-t"])  # nobody counted the row

    def test_a_link_to_what_has_no_place_is_named(self):
        self.build(posts={"b": {"at": None}})
        self.assertIn({"element": "beam-t", "field": "on", "link": "post-b"}, self.frame()["missing"])
        self.more("slabs", f"id: slab-t, level: lv-1, form: footing, outline: {FLOOR}")  # nobody knows how deep
        self.build(posts={"b": {"base": None, "on": "[slab-t]"}})
        d = self.frame()
        self.assertEqual(d["left_out"], ["post-b"])
        self.assertIn({"element": "post-b", "field": "on", "link": "slab-t"}, d["missing"])

    def test_what_goes_is_not_in_it(self):
        self.build(on="[post-a, post-c]", posts={"b": {"status": "demolish"}})
        self.brace({"ties": "[post-b]", "status": "demolish"})
        d = self.frame()
        self.assertEqual(d["demolish"], ["brace-t", "post-b"])
        self.assertFalse({x["of"] for x in d["members"]} & {"brace-t", "post-b"})
        self.edit("structure.yml", "    elevation: 0 m\n", "    elevation: 0 m\n    status: demolish\n")
        for name in ("beams", "posts", "braces"):
            (self.house / "spec" / f"{name}-more.yml").unlink()
        d = json.loads(frame.render(self.house, KINDS))
        self.assertEqual((d["nodes"], d["members"], len(d["demolish"])), ([], [], 6))

    def test_a_link_to_what_goes_does_no_harm_when_nobody_checked(self):
        self.build(posts={"a": {"status": "demolish"}, "b": {"on": "[post-a]", "base": None}})
        self.brace({})
        d = json.loads(frame.render(self.house, KINDS))
        self.assertEqual({(x["element"], x["link"]) for x in d["missing"] if "link" in x},
                         {("beam-t", "post-a"), ("beam-t", "post-b"), ("post-b", "post-a"), ("brace-t", "post-a"), ("brace-t", "post-b")})

    def test_any_mix_of_what_is_known(self):
        draw = random.Random(3)
        for _ in range(8):
            some = lambda **fields: ", ".join(f"{k}: {v}" for k, v in fields.items() if k in ("id", "level", "on", "ties") or draw.random() > 0.06)  # noqa: E731
            xs, ys = [20, 23.1, 26], [0, 2.7, 6.2]
            self.more("posts", *(some(id=f"post-{i}{j}", level="lv-1", at=f"[{x} m, {y} m]", width="0.2 m", depth="0.25 m", top="2 m", form="pile",
                                      base="-2 m", ground=f"{draw.choice((-0.4, 0, 0.3))} m", rotation=f"{draw.randrange(90)} deg")
                                 for i, x in enumerate(xs) for j, y in enumerate(ys)))
            self.more("beams", *(some(id=f"beam-g{j}", level="lv-1", path=f"[[{19.8 - draw.random()} m, {y} m], [26 m, {y} m]]", width="0.1 m", height="0.3 m",
                                      top="2.3 m", on=f"[{', '.join(f'post-{i}{j}' for i in range(3))}]") for j, y in enumerate(ys)),
                      some(id="beam-j", level="lv-1", path="[[20.1 m, -0.2 m], [20.1 m, 6.4 m]]", spacing="0.4 m", count=12, width="40 mm", height="0.2 m",
                           top="2.5 m", on="[beam-g0, beam-g1, beam-g2]"))
            self.more("braces", *(some(id=f"brace-{i}{j}{up}", level="lv-1", path=f"[[{xs[i]} m, {ys[j]} m], [{xs[i]} m, {ys[j + 1]} m]]",
                                       heights="[0.2 m, 1.9 m]" if up else "[1.9 m, 0.2 m]", width="40 mm", depth="0.15 m", ties=f"[post-{i}{j}, post-{i}{j + 1}]")
                                  for i in range(3) for j in range(2) for up in (0, 1)))
            if not self.problems():  # a `count` without a `spacing` is refused
                self.frame()


class Speed(FrameCase):
    def test_a_tall_stack_and_rows_across_rows(self):
        self.more("posts", *(f"id: post-{n}, level: lv-1, at: [30 m, 3 m], width: 0.1 m, depth: 0.1 m, top: {2 * n + 2} mm, "
                             + ("base: 0 m" if n == 0 else f"on: [post-{n - 1}]") for n in range(400)))
        row = "level: lv-1, width: 20 mm, height: 0.1 m, spacing: 0.1 m, count: 150"
        self.more("beams", f"id: beam-u, {row}, path: [[20 m, 0 m], [20 m, 16 m]], top: 0 m",
                  f"id: beam-t, {row}, path: [[19.9 m, 15.5 m], [35 m, 15.5 m]], top: 0.1 m, on: [beam-u]")
        self.brace({"path": "[[20 m, 1 m], [34 m, 1 m]]", "heights": "[-0.1 m, -0.1 m]", "ties": "[beam-u, beam-t]"})
        begun = time.monotonic()
        d = frame.build(self.house, KINDS)
        self.assertGreater(len(d["joints"]), 11000)
        self.assertLess(time.monotonic() - begun, 30)


if __name__ == "__main__":
    unittest.main()
