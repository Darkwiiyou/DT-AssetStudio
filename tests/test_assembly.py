"""Portable resolver and native preview acceptance checks. Run with python test_assembly.py."""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from support import MECHANICAL, TOOL
import assembly as a
from frames import X,Y,Z,ZERO,angles,mm,mv,rotation


def cylinder():
    doc=a.starter()
    doc["instances"].append(dict(id="lift",template="pinned-cylinder@1",mounts=dict(base="base_pin",rod="rod_pin")))
    return doc


def equipment(kind):
    return a.read((MECHANICAL/"examples")/(kind+".assembly.json"))


class Resolver(unittest.TestCase):
    def test_cylinder_motion_and_immutable_lengths(self):
        doc=cylinder();rest=a.resolve(doc)
        self.assertFalse(a.sweep(doc,19)["failed_poses"])
        end=a.resolve(doc,{"extend":1})
        for p,q in zip(rest["asset"]["parts"],end["asset"]["parts"]):self.assertEqual(p["size"],q["size"])
        self.assertAlmostEqual(end["metrics"]["lift"]["overlap"],.15)
        self.assertAlmostEqual(end["joints"][0]["value"],.4)
        self.assertEqual(set(rest["joints"][1]["tube_parts"]),{"lift_tube","lift_gland","lift_base_eye"})
        doc["instances"][0]["overrides"]={"stroke":.36}
        report=a.sweep(doc,11)
        self.assertTrue(report["failed_poses"])
        self.assertIn("40.00 mm",str(report["first_failures"]))

    def test_detach_preserves_pose_after_catalog_change(self):
        doc=cylinder()
        source=copy.deepcopy(doc)
        a.detach(doc,"lift")
        self.assertNotIn("template",doc["instances"][0])
        doc["instances"][0]["part_overrides"]={"gland":{"material":"cab_navy"}}
        expected=a.resolve(doc,{"extend":.55})
        spec=a.CATALOG.pop("pinned-cylinder@1")
        try:
            self.assertEqual(a.resolve(doc,{"extend":.55}),expected)
            with self.assertRaises(ValueError):a.resolve(source)
        finally:a.CATALOG["pinned-cylinder@1"]=spec
        self.assertEqual(next(x for x in expected["asset"]["parts"] if x["id"]=="lift_gland")["material"],"cab_navy")

    def test_hitch_position_articulation_and_named_clearance(self):
        doc=equipment("hitch")
        self.assertFalse(a.sweep(doc,13)["failed_poses"])
        doc["instances"][0]["overrides"]={"max_yaw":29}
        self.assertEqual(a.sweep(doc,13)["failed_poses"],2)
        doc["bodies"][1]["position"]=[0,.01,0]
        self.assertIn("10.00 mm",str(a.resolve(doc,{"steer":.5})["diagnostics"]))
        doc["clearances"]=[{"parts":["rig_pin","rig_eye"],"margin":.001}]
        self.assertIn("box separation",str(a.resolve(doc)["diagnostics"]))

    def test_roller_width_and_native_segmentation(self):
        doc=equipment("drum-carrier")
        out=a.resolve(doc);self.assertFalse(out["diagnostics"])
        roller=out["metrics"]["rig"]
        self.assertEqual(roller["uncovered_width"],0)
        self.assertTrue(all(s["width"]<=2 for s in roller["wheel_segments"]))
        doc["instances"][0]["overrides"]={"center_width":1}
        self.assertIn("uncompacted",str(a.resolve(doc)["diagnostics"]))

    def test_hopper_gate_delivery_and_capacity(self):
        doc=equipment("hopper-conveyor")
        self.assertFalse(a.sweep(doc)["failed_poses"])
        report=a.resolve(doc,{"open":1})["metrics"]["rig"]
        self.assertAlmostEqual(report["capacity_kg"],report["usable_m3"]*2400)
        self.assertEqual(report["gate_opening"],.22)
        doc["sockets"][-1]["position"][0]=1
        self.assertIn("discharge misses",str(a.resolve(doc)["diagnostics"]))

    def test_make_reusable_preset_through_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"rig.json"
            doc=cylinder()
            doc["instances"][0]["overrides"]={"stroke":.46}
            a.write(source,doc)
            tool=[sys.executable,Path(a.__file__)]
            subprocess.run([*tool,"preset",source,"lift","shop-lift@1","--out",source],check=True)
            subprocess.run([*tool,"insert",source,"lift_b","shop-lift@1","--mount","base=base_pin",
                            "--mount","rod=rod_pin","--out",source],check=True)
            preset=a.read(source)
            self.assertIn("shop-lift@1",a.inspect(preset)["templates"])
            self.assertEqual(a.inspect(preset)["instance_details"]["lift_b"]["parameters"]["stroke"],.46)
            self.assertEqual(a.resolve(preset)["metrics"]["lift"],a.resolve(preset)["metrics"]["lift_b"])
            self.assertNotIn("shop-lift@1",a.CATALOG)

    def test_preset_transfer_between_projects_and_conflicts(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp);source=folder/"donor.json";target=folder/"different.json";bundle=folder/"lift.part.json"
            original=cylinder()
            original["instances"][0]["overrides"]={"gland_diameter":.2}
            original["instances"][0]["part_overrides"]={"gland":{"material":"cab_navy"}}
            a.write(source,original);a.write(target,a.starter("second project"))
            tool=[sys.executable,Path(a.__file__)]
            def cli(*args):return subprocess.run([*tool,*args],capture_output=True,text=True)
            self.assertEqual(cli("preset",source,"lift","calibrated@1","--out",source).returncode,0)
            self.assertEqual(cli("export-preset",source,"calibrated@1","--out",bundle).returncode,0)
            self.assertEqual(cli("import-preset",target,bundle,"--out",target).returncode,0)
            after=target.read_bytes()
            self.assertEqual(cli("import-preset",target,bundle,"--out",target).returncode,0)
            self.assertEqual(target.read_bytes(),after)
            self.assertEqual(cli("insert",target,"second","calibrated@1","--mount","base=base_pin","--mount","rod=rod_pin","--out",target).returncode,0)
            applied=a.read(target)
            self.assertEqual(a.inspect(applied)["instance_details"]["second"]["parameters"]["gland_diameter"],.2)
            self.assertEqual(a.indexed(a.resolve(applied)["asset"]["parts"])["second_gland"]["material"],"cab_navy")
            before=target.read_bytes();changed=a.read(bundle);changed["definition"]["defaults"]["gland_diameter"]=.22
            a.write(bundle,changed)
            conflict=cli("import-preset",target,bundle,"--out",target)
            self.assertNotEqual(conflict.returncode,0);self.assertIn("conflicting definition",conflict.stderr)
            self.assertEqual(target.read_bytes(),before)
            del changed["definition"]["defaults"]["gland_diameter"];a.write(bundle,changed)
            self.assertNotEqual(cli("import-preset",target,bundle,"--out",target).returncode,0)
            self.assertEqual(target.read_bytes(),before)

    def test_derived_ports_chaining_control_and_cycles(self):
        spec={"kind":"port-fixture","revision":1,"mounts":["eye"],"defaults":{"distance":1},
              "controls":{"offset":"socket offset"}}
        def generator(ctx,p):
            mount,=ctx.sockets("eye")
            x=p["distance"]+ctx.control("offset",0)
            port=ctx.port("out",mount,(x,0,0))
            return {"endpoint":port["world"]}

        doc=dict(format=a.FORMAT,id="test",bodies=[dict(id="b",position=[3,1,2],rotation=[0,90,0])],
                 sockets=[dict(id="anchor",body="b",position=[1,2,3],rotation=[0,0,90])],
                 instances=[dict(id="slave",template="port-fixture@1",mounts={"eye":"master_out"}),
                            dict(id="master",template="port-fixture@1",mounts={"eye":"anchor"},controls={"offset":"travel"})])
        with patch.dict(a.CATALOG,{"port-fixture@1":spec}),patch.dict(a.GENERATORS,{"port-fixture":generator}):
            posed=a.resolve(doc,{"travel":.8})
            sockets=a.indexed(posed["sockets"])
            self.assertEqual(sockets["master_out"]["body"],"b")
            for x,y in zip(sockets["master_out"]["position"],[1,3.8,3]):self.assertAlmostEqual(x,y)
            for x,y in zip(sockets["slave_out"]["world"],[6,5.8,1]):self.assertAlmostEqual(x,y)
            self.assertEqual(a.inspect(doc)["sockets"],["anchor","master_out","slave_out"])
            doc["instances"][1]["mounts"]["eye"]="slave_out"
            with self.assertRaisesRegex(ValueError,"cyclic port dependency"):a.resolve(doc)

    def test_bad_optional_pack_preserves_other_mechanisms(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            a.write(root/"catalog.json",{"hitch@1":a.CATALOG["hitch@1"]})
            (root/"glazing.py").touch()
            (root/"catalogs").mkdir()
            (root/"catalogs/glazing.json").write_text("{}")
            with patch.object(a.importlib,"import_module",side_effect=SyntaxError("broken line 3")):
                catalog,kernels,errors=a.load_catalog(root)
            self.assertIn("hitch@1",catalog)
            self.assertIn("hitch",kernels)
            self.assertEqual(errors,{"glazing.py":"broken line 3"})

    def test_search_and_typed_presets(self):
        self.assertFalse(a.PACK_ERRORS,a.PACK_ERRORS)
        matches=a.search_catalog(a.CATALOG,"hydraulic cylinder","hydraulics")["templates"]
        self.assertIn("pinned-cylinder@1",matches)
        rules=dict(count=dict(type="integer",minimum=0,maximum=10),enabled=dict(type="boolean"),
                   hand=dict(type="string",enum=["left","right"]),offset=dict(type="number",minimum=-1))
        values=dict(count=0,enabled=False,hand="right",offset=-.75)
        a.validate_values(values,rules)
        for key,val in [("count",True),("count",2.2),("enabled",0),("hand","other"),("offset",-2)]:
            with self.assertRaises(ValueError):a.validate_values(dict(values,**{key:val}),rules)
        for key,spec in a.CATALOG.items():a.validate_preset(key,spec)
        # Presets from the first tool release predate display metadata and units.
        source=cylinder()
        exported=a.export_preset(source,"pinned-cylinder@1")
        for key in ("title","description","family","mount_roles","parameters","example"):
            exported["definition"].pop(key,None)
        self.assertEqual(a.import_preset(source,exported),source)

    def test_invalid_assemblies(self):
        doc=cylinder();doc["bodies"][0]["parent"]="slide"
        with self.assertRaisesRegex(ValueError,"cycle"):a.resolve(doc)
        doc=cylinder();doc["instances"][0]["mounts"]["base"]="missing"
        with self.assertRaisesRegex(ValueError,"missing"):a.resolve(doc)
        doc=cylinder()
        with self.assertRaises(ValueError):a.resolve(doc,{"unknown":.5})
        with self.assertRaises(ValueError):a.resolve(doc,{"extend":1.1})
        doc["instances"][0]["template"]="pinned-cylinder@999"
        with self.assertRaisesRegex(ValueError,"revision"):a.resolve(doc)

    def test_xyz_and_native_parser(self):
        for euler in [(25,90,15),(-5,-90,32),(40,21,-23)]:
            m=rotation(euler);roundtrip=rotation(angles(m))
            for x,y in zip(m,roundtrip):
                for a0,b0 in zip(x,y):self.assertAlmostEqual(a0,b0,6)
        tool=TOOL
        if not tool.exists():self.skipTest("built native editor unavailable")
        with tempfile.TemporaryDirectory() as tmp:
            for doc in [cylinder()]+[equipment(k) for k in ["hitch","drum-carrier","hopper-conveyor"]]:
                path=Path(tmp)/"preview.json";a.write(path,a.resolve(doc)["asset"])
                result=subprocess.run([tool,"check",path],capture_output=True,text=True)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)


if __name__=="__main__":unittest.main(verbosity=2)
