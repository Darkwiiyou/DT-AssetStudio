"""Test the exported solid, not just the presence of profile triangles."""
from collections import Counter
import json
import math
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

from support import TOOL
import assembly
import export
import frames


class Profiles(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.file = self.root/"panel.asset.json"
        subprocess.run([TOOL, "new", self.file, "profile_plate"], check=True)
        self.doc = json.loads(self.file.read_text())
        self.part = self.doc["parts"][0]

    def tool(self, *args):
        return json.loads(subprocess.check_output([TOOL, *args], text=True))

    def solid(self):
        self.file.write_text(json.dumps(self.doc))
        report = self.tool("check", self.file)
        for fit in report["fit"]:
            self.assertEqual(fit["under"], 0)
        self.tool("export", self.file, self.root)
        data = (self.root/"untitled.mesh").read_bytes()
        edges = Counter()
        volume = 0
        for i in range(report["triangles"]):
            a,b,c = [struct.unpack_from("<3f", data, 108+28*(3*i+j)) for j in range(3)]
            edges.update([(a,b), (b,c), (c,a)])
            volume += export.dot(a, export.cross(b,c))/6
        for (a,b), count in edges.items():
            self.assertNotEqual(a,b)
            self.assertEqual((count, edges[b,a]), (1,1), (a,b))
        self.assertGreater(volume, 0)
        return volume, json.loads((self.root/"untitled.collision.json").read_text())

    def test_concave_and_reversed(self):
        self.assertEqual(self.part["shape"], "profile_plate")
        self.solid()
        self.part.update(size=[1,1,.04], outline=[[0,0],[4,0],[4,1],[2,1],
                                                  [2,3],[4,3],[4,4],[0,4]])
        for _ in range(2):
            volume, boxes = self.solid()
            self.assertAlmostEqual(volume, .75*.04)
            for b in boxes:
                self.assertFalse(all(abs(x-c) <= h for x,c,h in
                                     zip((.25,0,0), b["center"], b["half"])))
            self.part["outline"].reverse()
        self.part.update(arc_deg=120, rotation=[25,45,70])
        self.solid()
        self.part.update(shape="bent_plate", collision=False)
        self.assertEqual(self.solid()[1], [])

    def test_curves_and_native(self):
        self.part.update(outline=[[0,0],[1,0],[1,.5,1,1],[.5,1,0,1],[0,.5]])
        for angle in (0,5,100,180):
            self.part["arc_deg"] = angle
            self.solid()
        self.part.update(arc_deg=60, curve_steps=4, segments=5)
        _, boxes = self.solid()
        rig = dict(format=assembly.FORMAT, id="guard", bodies=[dict(id="frame",mass=10)],
                   sockets=[], instances=[], parts=[dict(self.part, body="frame")])
        resolved = assembly.resolve(rig)
        self.assertFalse(resolved["diagnostics"])
        self.assertEqual(assembly.sweep(rig)["failed_poses"], 0)
        manifest = export.export_resolved(resolved, self.root/"native", asset_tool=TOOL)
        native = manifest["bodies"]["frame"]["colliders"]
        self.assertEqual(len(boxes),len(native))
        for local, actual in zip(boxes,native):
            self.assertLess(math.dist(local["center"], actual["at"]), 1e-8)
        self.part["collision_boxes"] = [dict(center=[0,0,0], half=[1,1,1])]
        self.assertEqual(self.solid()[1][0]["half"], [1,1,1])

    def test_notch_clearance_matches_compiler_boxes(self):
        self.part.update(size=[1, 1, .04], outline=[[0, 0], [4, 0], [4, 1], [2, 1],
                                                    [2, 3], [4, 3], [4, 4], [0, 4]])
        self.file.write_text(json.dumps(self.doc))
        self.tool("export", self.file, self.root)
        compiled = json.loads((self.root/"untitled.collision.json").read_text())
        local = frames.profile_boxes(self.part)
        self.assertEqual(len(compiled), len(local))
        for actual, expected in zip(compiled, local):
            self.assertLess(math.dist(actual["center"], expected["center"]), 1e-8)
            self.assertLess(math.dist(actual["half"], expected["half"]), 1e-8)
            self.assertGreater(abs(sum(x*y for x, y in zip(actual["rot"], expected["rot"]))), 1-1e-8)
        notch = dict(shape="box", position=[.25, 0, 0], rotation=[0, 0, 0], size=[.04, .04, .04])
        solid = dict(shape="box", position=[0, -.4, 0], rotation=[0, 0, 0], size=[.04, .04, .04])
        self.assertGreater(frames.projection_gap(self.part, notch), .2)
        self.assertLess(frames.projection_gap(self.part, solid), 0)
        turned = dict(self.part, rotation=[25, 40, 15])
        world = frames.point(frames.local_frame(turned), notch["position"])
        aimed = dict(notch, position=list(world), rotation=turned["rotation"])
        self.assertGreater(frames.projection_gap(turned, aimed), .2)

    def test_compound_crown_and_lean(self):
        self.part.update(shape="bent_plate", size=[1.7, 1.2, .03], arc_deg=14,
                         crown_deg=8, crown_segments=4, segments=6, outline=None)
        self.part.pop("outline", None)
        volume, boxes = self.solid()
        self.assertEqual(len(boxes), 6 * 4)
        self.assertGreater(volume, 0)
        # The crown pulls the middle of the height toward -Z relative to the corners.
        data = (self.root/"untitled.mesh").read_bytes()
        count = json.loads(subprocess.check_output([TOOL, "check", self.file], text=True))["triangles"]
        points = [struct.unpack_from("<3f", data, 108 + 28 * i) for i in range(count * 3)]
        middle = min(points, key=lambda p: abs(p[0]) + abs(p[1]))
        corner = max(points, key=lambda p: abs(p[0]) + abs(p[1]))
        self.assertLess(middle[2], corner[2] - .001)
        self.part.update(shape="profile_plate", size=[1, .4, .02], arc_deg=0,
                         crown_deg=12, lean_deg=8,
                         outline=[[0, 0], [1, 0], [1, .7], [.7, 1], [0, .8]])
        self.solid()
        probe = dict(shape="box", position=[0, 0, 0], rotation=[0, 0, 0], size=[.05, .05, .05])
        self.assertLess(frames.projection_gap(self.part, probe), 0)

    def test_invalid(self):
        for bad in [dict(outline=[]), dict(outline=[[0,0],[1,1],[1,0],[0,1]]),
                    dict(outline=[[0,0],[1,0],[0,1],[0,0]]),
                    dict(outline=[[0,0],[1,0,1],[0,1]]),
                    dict(outline=[[0,0],[1,0,0,"bad"],[0,1]]),
                    dict(outline=[[0,0],[1,0],[2,0]]),
                    dict(outline=[[0,0],[1,0],[.5,0],[0,1]]),
                    dict(arc_deg=3), dict(arc_deg=180,size=[1,1,1]),
                    dict(crown_deg=-1), dict(crown_deg=180, size=[1, .2, .3]),
                    dict(lean_deg=61), dict(crown_deg=20, crown_segments=1),
                    dict(curve_steps=1), dict(curve_steps=6.5), dict(segments=65)]:
            self.file.write_text(json.dumps(dict(self.doc,parts=[dict(self.part,**bad)])))
            proc = subprocess.run([TOOL,"check",self.file],capture_output=True)
            self.assertEqual(proc.returncode, 1, bad)
            self.assertTrue(proc.stderr)


if __name__ == "__main__":
    unittest.main()
