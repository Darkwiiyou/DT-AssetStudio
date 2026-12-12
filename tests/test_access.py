"""Regress floor datums, reachable treads, openings and the native export path."""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from support import STUDIO, TOOL
import assembly

EXAMPLE=STUDIO/"mechanical"/"examples"/"access_cab.assembly.json"


class CabAccessTest(unittest.TestCase):
    def setUp(self):
        self.doc=assembly.read(EXAMPLE)
        self.out=assembly.resolve(self.doc)
        self.parts={p["id"]:p for p in self.out["asset"]["parts"]}
        self.ports={s["id"]:s["world"] for s in self.out["sockets"]}
        self.assertFalse(self.out["diagnostics"])

    def test_tread_clearance_and_referenced_landing(self):
        m=self.out["metrics"]["steps"]
        for i in range(m["rungs"]):
            tread=self.parts[f"steps_rung_{i+1}"]
            strip=self.parts[f"steps_grip_{i+1}_2"]
            self.assertAlmostEqual(strip["position"][1]+strip["size"][1]/2,.32+i*.275)
            self.assertAlmostEqual(tread["position"][2]-tread["size"][2]/2,.16)
            self.assertAlmostEqual(tread["size"][0],.42)
            self.assertAlmostEqual(strip["position"][1]-strip["size"][1]/2,
                                   tread["position"][1]+tread["size"][1]/2)
        landing=self.ports["steps_deck_mount"];nose=self.ports["deck_nose"]
        self.assertAlmostEqual(nose[1],landing[1])
        self.assertAlmostEqual(nose[1]-self.ports["steps_top_tread"][1],.275)
        for part in (self.parts["steps_l_hi_pad"],self.parts["deck_l_low_pad"],self.parts["handle_low_pad"]):
            self.assertAlmostEqual(part["position"][2]-part["size"][2]/2,0)
        longer=copy.deepcopy(self.doc)
        longer["instances"][0]["overrides"]={"rungs":5}
        ports={s["id"]:s["world"] for s in assembly.resolve(longer)["sockets"]}
        self.assertAlmostEqual(ports["deck_nose"][1]-nose[1],.55)

    def test_gaps_hand_space_and_rail_limit(self):
        bars=[p for k,p in self.parts.items() if k.startswith("deck_bar_")]
        bars.sort(key=lambda p:p["position"][0])
        for a,b in zip(bars,bars[1:]):
            gap=b["position"][0]-a["position"][0]-(b["size"][0]+a["size"][0])/2
            self.assertGreater(gap,.001)
            self.assertLessEqual(gap,.024)
        grip=self.parts["handle_grip"]
        self.assertAlmostEqual(grip["position"][2]-grip["size"][2]/2,.088)
        self.assertAlmostEqual(grip["size"][1],.54-2*.052)
        self.assertFalse(self.parts["handle_hi_bend"]["collision"])
        invalid=copy.deepcopy(self.doc)
        invalid["instances"][2]["overrides"]={"hand_clearance":.055,"bend_radius":.092}
        with self.assertRaisesRegex(ValueError,"bend must fit"):assembly.resolve(invalid)

    def test_dense_and_shallow_grates(self):
        for width,projection in ((1.8,.9),(.35,.18)):
            doc=copy.deepcopy(self.doc)
            doc["instances"][0]["overrides"]={"rungs":9}
            doc["instances"][1]["overrides"]={"width":width,"projection":projection,"cross_ties":8,
                                              "bar_width":.004,"max_gap":.012}
            rig=assembly.resolve(doc)
            parts=rig["asset"]["parts"]
            boxes=[p for p in parts if p["collision"]]
            self.assertLessEqual(len(boxes)+1,32)  # even with the native registry fixture's stand
            bars=sorted((p for p in boxes if p["id"].startswith("deck_tie_")),key=lambda p:p["position"][2])
            self.assertGreaterEqual(len(bars),2)
            deck_top=rig["metrics"]["steps"]["landing_height_m"]
            for a,b in zip(bars,bars[1:]):
                self.assertAlmostEqual(a["position"][1]+a["size"][1]/2,deck_top)
                self.assertAlmostEqual(a["size"][0],width-2*.026)
                pitch=b["position"][2]-a["position"][2]
                self.assertLessEqual(pitch,.110001)
                self.assertGreaterEqual(pitch-(a["size"][2]+b["size"][2])/2,.011999)
            self.assertFalse(any("deck_bar_" in p["id"] for p in boxes))
            if width==1.8:
                self.assertGreater(rig["metrics"]["deck"]["bearing_bars"],100)
                tool=TOOL
                if tool.exists():
                    with tempfile.TemporaryDirectory() as tmp:
                        path=Path(tmp)/"dense.json"
                        assembly.write(path,doc)
                        subprocess.run([sys.executable,STUDIO/"native"/"export.py",path,Path(tmp)/"native","--asset-tool",tool],
                                       check=True,capture_output=True)
                        native=assembly.read(Path(tmp)/"native"/"bindings.json")["bodies"]["cab"]["colliders"]
                        self.assertEqual(len(native),len(boxes))

    def test_assets_and_native_collision(self):
        tool=TOOL
        if not tool.exists():self.skipTest("AssetTool unavailable")
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"model.json"
            assembly.write(path,self.out["asset"])
            subprocess.run([tool,"check",path],check=True,capture_output=True)
            subprocess.run([sys.executable,STUDIO/"native"/"export.py",EXAMPLE,Path(tmp)/"native","--asset-tool",tool],
                           check=True,capture_output=True)
            manifest=json.loads((Path(tmp)/"native"/"bindings.json").read_text())
            colliders={c["part"] for c in manifest["bodies"]["cab"]["colliders"]}
            self.assertIn("deck_tie_1",colliders)
            self.assertNotIn("deck_bar_1",colliders)
            self.assertLessEqual(len(colliders)+1,32)
            self.assertIn("handle_grip",colliders)
            self.assertNotIn("handle_hi_bend",colliders)
            self.assertNotIn("steps_grip_1_1",colliders)
            self.assertEqual(colliders,{p["id"] for p in self.parts.values() if p["collision"]})


if __name__=="__main__":
    unittest.main()
