"""Regression checks against the actual rigging catalog and exported native socket datums."""
import math
import tempfile
import unittest
from pathlib import Path

from support import MECHANICAL
import assembly
from frames import add, length, mv, rotation, sub
from export import export_resolved


def bench(kind):
    return assembly.read(MECHANICAL/"examples"/f"rigging-{kind}.assembly.json")


def sockets(resolved):
    return {s["id"]:s for s in resolved["sockets"]}


def transverse_crossings(part, y, z):
    # Project each triangle onto YZ. A line through a bore should miss every face.
    vertices=[[p[i]*part["size"][i]+part["position"][i] for i in range(3)] for p in part["vertices"]]
    def side(a,b,pt):
        return (b[1]-a[1])*(pt[2]-a[2])-(b[2]-a[2])*(pt[1]-a[1])
    count=0
    for triangle in part["triangles"]:
        a,b,c=[vertices[i] for i in triangle]
        if abs(side(a,b,c))<1e-13:continue
        s=[side(a,b,(0,y,z)),side(b,c,(0,y,z)),side(c,a,(0,y,z))]
        if min(s)>0 or max(s)<0:count+=1
    return count


class Rigging(unittest.TestCase):
    def test_native_chain_points_follow_the_owning_bodies(self):
        doc=bench("native-chain-anchor")
        flat=assembly.resolve(doc,{"fold":0})
        raised=assembly.resolve(doc,{"fold":1})
        expected=[("fixed_eye","lug_eye","front"),("swing_eye","tie_crown","rear")]
        self.assertEqual([(a["id"],a["socket"],a["side"]) for a in flat["chain_anchors"]],expected)
        a,b=sockets(flat),sockets(raised)
        self.assertEqual(a["lug_eye"]["world"],b["lug_eye"]["world"])
        self.assertEqual(a["tie_crown"]["body"],"ring_body")
        self.assertGreater(math.dist(a["tie_crown"]["world"],b["tie_crown"]["world"]),.15)
        self.assertFalse(flat["diagnostics"] or raised["diagnostics"])
        for point in flat["chain_anchors"]:
            self.assertFalse(any(p["id"].startswith(point["id"]+"_") for p in flat["asset"]["parts"]))
        doc["instances"][0]["overrides"]["approach"]="-z"
        self.assertEqual(tuple(assembly.resolve(doc)["chain_anchors"][0]["face"]),(0,0,-1))
        doc["instances"][0]["mounts"]["eye"]="tie_crown"
        with self.assertRaisesRegex(ValueError,"same socket"):
            assembly.resolve(doc)

    def test_padeye_and_pin_bores(self):
        resolved=assembly.resolve(bench("weld-on-padeye"))
        eye=sockets(resolved)["fitting_eye"]
        lug=next(p for p in resolved["asset"]["parts"] if p["id"]=="fitting_lug")
        self.assertEqual(eye["world"],[0,.094,0])
        self.assertEqual(transverse_crossings(lug,.094,.001),0)
        self.assertEqual(transverse_crossings(lug,.105,.03),2)

    def test_receiver_alignment_and_unlock(self):
        doc=bench("receiver-hitch")
        doc["bodies"][1]["motion"]=dict(kind="slide",control="withdraw",axis=[0,0,1],min=0,max=.24)
        locked=assembly.resolve(doc,{"withdraw":0})
        self.assertFalse(locked["diagnostics"])
        for part in locked["asset"]["parts"]:
            if part["id"].endswith(("_wall","_drawbar")):
                self.assertEqual(transverse_crossings(part,.0002,-.077),0)
        self.assertIn("cross bore",str(assembly.resolve(doc,{"withdraw":.1})["diagnostics"]))
        doc["instances"][0]["overrides"]["pin_installed"]=False
        open_=assembly.resolve(doc,{"withdraw":1})
        self.assertFalse(open_["diagnostics"])
        self.assertEqual(open_["metrics"]["fitting"]["insertion"],0)
        self.assertAlmostEqual(sockets(open_)["fitting_coupler"]["world"][2],.37)
        self.assertNotIn("fitting_lock_pin",{p["id"] for p in open_["asset"]["parts"]})
        doc["bodies"][1]["position"]=[.007,0,0]
        self.assertIn("receiver wall",str(assembly.resolve(doc)["diagnostics"]))

    def test_folding_saddle_and_port_frames(self):
        doc=bench("folding-d-ring");r=assembly.resolve(doc,{"fold":.75})
        self.assertFalse(r["diagnostics"])
        crown=sockets(r)["tie_crown"]
        self.assertEqual(crown["body"],"ring_body")
        self.assertAlmostEqual(length(crown["world"]),.145)
        self.assertAlmostEqual(r["metrics"]["tie"]["angle_deg"],63.75)
        self.assertEqual(transverse_crossings(next(p for p in r["asset"]["parts"] if p["id"]=="tie_saddle"),.0002,0),0)
        doc["bodies"][1]["position"]=[0,.006,0]
        self.assertIn("pivot centers",str(assembly.resolve(doc)["diagnostics"]))

    def test_link_lengths_and_closed_span(self):
        doc=bench("chain-span");bottom=None
        for command in (0,.25,.5,.75,1):
            r=assembly.resolve(doc,{"pull":command});metric=r["metrics"]["chain"]
            self.assertFalse(r["diagnostics"]);self.assertLess(metric["endpoint_error"],1e-8)
            self.assertEqual(metric["links"],17)
            with self.subTest(command=command):
                for p in [p for p in r["asset"]["parts"] if p["id"].startswith("chain_link")]:
                    v=[[a*b for a,b in zip(pt,p["size"])] for pt in p["vertices"]]
                    # Opposite tube centers at front-/rear-most samples on a capsule.
                    def center(k):return [sum(v[k*6+j][axis] for j in range(6))/6 for axis in range(3)]
                    self.assertAlmostEqual(math.dist(center(4),center(13)),.072,places=7)
            if bottom is not None:self.assertGreater(metric["lowest_y"],bottom)
            bottom=metric["lowest_y"]
        doc["bodies"][1]["position"][2]+=.3
        self.assertIn("short of the end pin",str(assembly.resolve(doc)["diagnostics"]))

    def test_all_rigging_native_exports(self):
        with tempfile.TemporaryDirectory() as tmp:
            for kind in ("weld-on-padeye","bow-shackle","folding-d-ring","chain-span","receiver-hitch"):
                r=assembly.resolve(bench(kind));out=Path(tmp)/kind
                manifest=export_resolved(r,out)
                for s in r["sockets"]:
                    self.assertIn(s["id"],manifest["sockets"])
                    self.assertEqual(s["world"],manifest["sockets"][s["id"]]["world"])
                self.assertTrue((out/"machine.mesh").stat().st_size>400)


if __name__=="__main__":
    unittest.main(verbosity=2)
