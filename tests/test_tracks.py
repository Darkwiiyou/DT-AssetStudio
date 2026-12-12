"""Regress both crawler bands against Trax's measured pitch line and the native mesh."""
import copy
import json
from math import cos, pi, sin
from pathlib import Path
import struct
import subprocess
import tempfile
import tomllib
import unittest

from support import MECHANICAL, TOOL
from assembly import CATALOG,read,resolve
from export import export_resolved
from frames import axis_angle,length,mv,rotation,sub
from tracks import loop_point


def arcpoint(distance):
    """Independent reference path for the original 2.93 m track with 0.51 m returns."""
    straight,r=2.93,.51
    s=distance % (2*(straight+pi*r))
    if s<straight:return -straight/2+s,1.11
    s-=straight
    if s<pi*r:return straight/2+r*sin(s/r),.60+r*cos(s/r)
    s-=pi*r
    if s<straight:return straight/2-s,.09
    s-=straight
    return -straight/2-r*sin(s/r),.60-r*cos(s/r)


class CrawlerRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.document=read(MECHANICAL/"examples/tracks.assembly.json")
        cls.rest=resolve(cls.document)

    @staticmethod
    def shapes(result):
        return {p["id"]:p for p in result["asset"]["parts"]}

    def test_pins_follow_trax_at_seam_and_returns(self):
        metrics=self.rest["metrics"]["left"]
        loop=metrics["perimeter_m"]
        for i in range(-257,258):
            station=i*loop/128
            y,z=loop_point(station,2.93,.51)
            original_z,original_y=arcpoint(station)
            self.assertAlmostEqual(y+.60,original_y,places=11)
            self.assertAlmostEqual(z,original_z,places=11)
        self.assertLess(metrics["max_chord_slack_m"],.002)
        self.assertEqual(metrics["shoe_count"],40)
        self.assertEqual(self.rest["diagnostics"],[])

    def test_forward_reverse_index_and_pivot(self):
        rest=self.shapes(self.rest)
        # One pitch drives left forward / right backward. At a complete revolution
        # all shoes return to their original transforms even with reversed travel.
        for delta in (-40,-1,1,40):
            moved=resolve(self.document,{"left_travel":.5+delta/80,"right_travel":.5-delta/80})
            parts=self.shapes(moved)
            for side,d in [("left",delta),("right",-delta)]:
                for i in range(40):
                    ref=rest[f"{side}_shoe_{(i+d)%40:03}"]
                    got=parts[f"{side}_shoe_{i:03}"]
                    self.assertLess(length(sub(ref["position"],got["position"])),1e-8)
                    self.assertLess(length(sub(mv(rotation(ref["rotation"]),(0,0,1)),mv(rotation(got["rotation"]),(0,0,1)))),1e-8)
                    self.assertEqual(got["size"],ref["size"])
                wheel=parts[side+"_sprocket"]
                self.assertLess(length(sub(mv(rotation(wheel["rotation"]),(0,1,0)),
                                           (0,cos(d*2*pi/14),sin(d*2*pi/14)))),1e-8)
            self.assertEqual(moved["diagnostics"],[])
        still=resolve(self.document,{"left_travel":.532})
        self.assertEqual(self.shapes(still)["right_shoe_013"],rest["right_shoe_013"])

    def test_bad_gear_and_standalone_parts(self):
        for changes,message in [({"shoe_count":80},"sprocket tooth spacing"),
                                ({"roller_radius":.25},"lower rollers"),
                                ({"idler_radius":.51},"idler running radius")]:
            doc=copy.deepcopy(self.document)
            doc["instances"][0]["overrides"]=changes
            issues=resolve(doc)["diagnostics"]
            self.assertTrue(any(message in d["message"] for d in issues),issues)
        for template,prefix,boxes in [("track-roller@1","roller",12),("track-shoe@1","shoe",1)]:
            doc=read(MECHANICAL/CATALOG[template]["example"])
            self.assertEqual([i["template"] for i in doc["instances"]],[template])
            result=resolve(doc)
            self.assertFalse(result["diagnostics"])
            self.assertEqual(result["metrics"][prefix]["contact_boxes"],boxes)
            self.assertTrue(any(s["id"].startswith(prefix+"_") for s in result["sockets"]))
            with tempfile.TemporaryDirectory() as temp:
                manifest=export_resolved(result,Path(temp),TOOL)
                config=tomllib.loads((Path(temp)/"machine.toml").read_text())
                bounds=config["body"][0]["box"]
                self.assertEqual(len(bounds),boxes)
                self.assertTrue(all(min(b["half"])>=.01 for b in bounds))
                if prefix=="roller":
                    for b in bounds:
                        # The nearest face of each native sector remains
                        # outside the actual cylindrical axle opening.
                        radial=(b["at"][1]**2+b["at"][2]**2)**.5-b["half"][1]
                        self.assertGreater(radial,CATALOG[template]["defaults"]["bore_radius"])
                else:
                    plate=bounds[0]
                    pitch=result["metrics"][prefix]["pitch_m"]
                    self.assertLess(plate["at"][2]+plate["half"][2],pitch/2-.013)

    def test_compiled_native_geometry_and_reusable_nodes(self):
        tool=TOOL
        with tempfile.TemporaryDirectory() as scratch:
            root=Path(scratch)
            path=root/"preview.json"
            path.write_text(json.dumps(self.rest["asset"]))
            report=json.loads(subprocess.check_output([tool,"check",path],text=True))
            self.assertEqual(report["parts"],164)
            self.assertEqual(report["box_colliders"],4)
            self.assertLess(report["triangles"],32768)
            manifest=export_resolved(self.rest,root/"native",tool)
            data=(root/"native/machine.mesh").read_bytes()
            magic,version,count,node_prims,nv,ni=struct.unpack_from("<4s5I",data)
            self.assertEqual((magic,version),(b"DIGM",2))
            self.assertEqual(node_prims,len(manifest["parts"]))
            node=struct.Struct("<32si7f")
            frames={}
            for i in range(count):
                raw,parent,x,y,z,*quat=node.unpack_from(data,24+i*node.size)
                frames[raw.rstrip(b"\0").decode()]=(parent,(x,y,z),quat)
            shapes=self.shapes(self.rest)
            for prefix in ("left","right"):
                animation=manifest["metrics"][prefix]["animation"]
                self.assertEqual(len(animation["shoes"]),40)
                self.assertEqual(len(animation["wheels"]),11)
                for element in animation["shoes"]+animation["wheels"]:
                    part=element["part"]
                    name=manifest["parts"][part]["node"]
                    self.assertLess(length(sub(frames[name][1],shapes[part]["position"])),1e-6)
            # The originals use .09 m as the lower pin pitch line. The grousers
            # should actually reach the pictured ground in the compiled vertices.
            start=24+node.size*count+20*node_prims
            min_y=10.
            from export import rotate
            for part in animation["shoes"]:
                info=manifest["parts"][part["part"]]
                _,p,q=frames[info["node"]]
                for i in range(info["first_vertex"],info["first_vertex"]+info["vertex_count"]):
                    coords=struct.unpack_from("<3f",data,start+28*i)
                    min_y=min(min_y,p[1]+rotate(q,coords)[1])
            self.assertLess(abs(min_y),.002)


if __name__=="__main__":
    unittest.main()
