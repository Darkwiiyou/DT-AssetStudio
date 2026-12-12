"""Cab glazing geometry, collider, catalogue, preview and native export regression."""
import collections
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from support import MECHANICAL, TOOL
import assembly
from frames import add, cross, dot, rotation, sub, mv

CAB = MECHANICAL / "examples" / "glazing_cab.assembly.json"


def isolated(key, **overrides):
    return dict(format=assembly.FORMAT, id="cab_bench", bodies=[dict(id="cab")],
                sockets=[dict(id="opening", body="cab")], instances=[
                    dict(id="win", template=key+"@1", mounts=dict(opening="opening"), overrides=overrides)])


def coordinates(part):
    rot = rotation(part["rotation"])
    return [add(part["position"], mv(rot, [v*s for v,s in zip(vert,part["size"])])) for vert in part["vertices"]]


class GlazingTest(unittest.TestCase):
    def test_bend_normals_and_watertight_volume(self):
        result = assembly.resolve(isolated("curved-windshield", width=1.6, angle_deg=80, segments=12,
                                           frame=False, gasket=False, glass_collision=True))
        metrics = result["metrics"]["win"]
        r = .8/math.sin(math.radians(40))
        self.assertAlmostEqual(metrics["centerline_radius_m"],r)
        self.assertAlmostEqual(metrics["crown_m"],r*(1-math.cos(math.radians(40))))
        self.assertLess(metrics["max_chord_error_m"],.003)
        edges = collections.Counter()
        for part in result["asset"]["parts"]:
            self.assertTrue(part["collision"])
            self.assertLess(part["size"][2],.009)  # tight per-facet OBB, no cab-sized bounding slab
            vertices = coordinates(part)
            for face in part["triangles"]:
                a,b,c = (vertices[i] for i in face)
                n = cross(sub(b,a), sub(c,a))
                self.assertGreater(dot(n,n),1e-14)
                front = all(i < 4 for i in face)
                back = all(i >= 4 for i in face)
                if front or back:
                    radial = (a[0],0,a[2]+r)
                    self.assertGreater(dot(n,radial)*(1 if front else -1), 0)
                p = [tuple(round(t,9) for t in vertices[i]) for i in face]
                for ia,ib in ((0,1),(1,2),(2,0)):
                    edges[tuple(sorted((p[ia],p[ib])))] += 1
            # Both physical faces sit exactly on the concentric reference cylinders.
            for i,v in enumerate(vertices):
                expected=r+(.004 if i<4 else -.004)
                self.assertAlmostEqual(math.hypot(v[0],v[2]+r),expected)
        self.assertEqual(set(edges.values()),{2})

    def test_radius_override_and_bad_dimensions(self):
        result = assembly.resolve(isolated("curved-windshield", width=1.6, curve_mode="radius", radius=1.6))
        self.assertAlmostEqual(result["metrics"]["win"]["wrap_deg"],60.)
        with self.assertRaisesRegex(ValueError, "radius must exceed"):
            assembly.resolve(isolated("curved-windshield", width=2., curve_mode="radius", radius=.5))
        with self.assertRaisesRegex(ValueError, "no clear glass"):
            assembly.resolve(isolated("split-window",width=.14,frame_width=.07))

    def test_frames_and_opening(self):
        result = assembly.resolve(isolated("flat-windshield",frame=False,gasket=False,width=1.2,height=.8))
        pane, = result["asset"]["parts"]
        self.assertAlmostEqual(result["metrics"]["win"]["glass_area_m2"],.96)
        self.assertFalse(pane["collision"])
        self.assertEqual(pane["material"],"glass_blue")
        result = assembly.resolve(isolated("split-window",width=1.5,height=.8,frame_collision=True))
        parts = result["asset"]["parts"]
        glass = [p for p in parts if p["material"]=="glass_blue"]
        self.assertEqual(len(glass),2)
        self.assertTrue(any("mullion" in p["id"] for p in parts))
        self.assertTrue(any(p["material"]=="rubber" for p in parts))
        for p in parts:
            self.assertEqual(p["collision"],p not in glass)
        self.assertLess(max(v[0] for v in coordinates(glass[0])),min(v[0] for v in coordinates(glass[1])))

    def test_editor_and_native_compiler(self):
        model = assembly.read(CAB)
        rig = assembly.resolve(model)
        self.assertEqual(rig["diagnostics"],[])
        self.assertEqual(set(p["body"] for p in rig["bindings"]),{"cab"})
        self.assertTrue(all(p["material"] in {"glass_blue","graphite","rubber"} for p in rig["asset"]["parts"]))
        tool = TOOL
        if not tool.exists():
            self.skipTest("native AssetTool binary unavailable")
        with tempfile.TemporaryDirectory() as temp:
            dest=Path(temp)
            preview=dest/"preview.asset.json"
            assembly.write(preview,rig["asset"])
            subprocess.run([tool,"check",preview],check=True,capture_output=True)
            subprocess.run([sys.executable,MECHANICAL.parent/"native"/"export.py",CAB,dest/"native","--asset-tool",tool],
                           check=True,capture_output=True)
            manifest=assembly.read(dest/"native"/"bindings.json")
            body=manifest["bodies"]["cab"]
            colliders={p["part"] for p in body["colliders"]}
            self.assertEqual(colliders,{p["id"] for p in rig["asset"]["parts"] if p["collision"]})


if __name__ == "__main__":
    unittest.main()
