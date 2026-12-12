"""Exercise the emitted mesh, collider and cylinder bindings."""
import argparse
import json
import math
from pathlib import Path
import struct
import tempfile
import tomllib

from support import MECHANICAL
import export


def fixture():
    def body(name, world, mass):
        return dict(id=name, world=world, world_rotation=[0,0,0], mass=mass, center=[0,0,0])
    def socket(name, owner, point):
        return dict(id=name, body=owner, world=point, world_axis=[1,0,0])
    def part(name, point, size, angle):
        return dict(id=name, shape="box", size=size, position=point, rotation=[0,0,angle],
                    material="worn_edge", collision=True)
    pieces = [part("base", [0,.55,0], [1,.1,2], 0), part("rod_mount", [.8,1,0], [.1,.2,.3], 31),
              part("hyd_tube", [.23,.65,.2], [.1,.65,.1], -54), part("hyd_rod", [.58,.85,.2], [.06,.56,.06], -54),
              part("hyd_gland", [.49,.74,.2],[.12,.06,.12], -54)]
    joints = [dict(id="lift", kind="hinge", parent="base", child="arm", axis=[0,0,1], control="tilt", min=-10, max=24),
              dict(id="hyd", kind="cylinder", base="base", rod="end_pin", tube="hyd_tube", piston="hyd_rod", tube_parts=["hyd_gland"])]
    return dict(asset=dict(id="native_test", format="dirtytools.asset/1", parts=pieces),
                bodies=[body("base", [0,0,0], 1800), body("arm", [0,.6,0], 800)],
                sockets=[socket("base","base",[0,.55,.2]),socket("end_pin","arm",[.8,1,.2])], joints=joints,
                bindings=[dict(part=p["id"], body=b) for p,b in zip(pieces, ["base","arm","base","arm","base"])],
                diagnostics=[],metrics={})


def inspect(path, resolved):
    # Independent DIGM reader. Compare the actual vertices' bounding-box centers, rest orientation and colors.
    data = (path/"machine.mesh").read_bytes()
    magic,ver,nn,np,nv,ni = struct.unpack_from("<4s5I",data)
    assert (magic,ver) == (b"DIGM",2)
    off = 24
    names = {}
    frames = []
    for i in range(nn):
        raw, parent, *pose = struct.unpack_from("<32si7f",data,off)
        off += 64
        name = raw.split(b"\0",1)[0].decode()
        p, q = pose[:3], pose[3:]
        assert parent < i
        if parent >= 0:
            root, rotation = frames[parent]
            p = export.add(root, export.rotate(rotation,p))
            q = export.multiply(rotation,q)
        frames.append((p,q)); names[name]=i
    prims = [struct.unpack_from("<5I",data,off+20*i) for i in range(np)]
    off += np*20
    assert len(data)==off+nv*28+ni*4
    manifest = json.loads((path/"bindings.json").read_text())
    for part in resolved["asset"]["parts"]:
        key = part["id"]; node = manifest["parts"][key]["node"]
        n,mat,first,count,vbase = next(g for g in prims if g[0]==names[node])
        assert mat==10 and first+count<=ni
        local_ix = struct.unpack_from("<"+"I"*count,data,off+nv*28+first*4)
        world = []
        p,q = frames[n]
        info = manifest["parts"][key]
        for j in local_ix:
            assert vbase+j < nv
            if not info["first_vertex"] <= vbase+j < info["first_vertex"]+info["vertex_count"]:
                continue
            x,y,z,nx,ny,nz,*rgba=struct.unpack_from("<6f4B",data,off+(vbase+j)*28)
            assert abs(math.sqrt(nx*nx+ny*ny+nz*nz)-1)<1e-5 and rgba[-1]==255
            world.append(export.add(p,export.rotate(q,(x,y,z))))
        center = [(min(a)+max(a))/2 for a in zip(*world)]
        assert math.dist(center, part["position"]) < 1e-5, (key,center,part["position"])
    for joint in resolved["joints"]:
        if joint["kind"]=="cylinder":
            for end,component in [("base","tube"),("rod","piston")]:
                position=manifest["sockets"][joint[end]]["world"]
                assert math.dist(frames[names[joint[component]]][0],position)<1e-6
    assert manifest["parts"]["base"]["node"]!=manifest["bodies"]["base"]["node"]!=manifest["sockets"]["base"]["node"]
    fragment = tomllib.loads((path/"machine.toml").read_text())
    assert fragment["cylinder"] == [{"barrel":"hyd_tube","rod":"hyd_rod"}]
    assert sum(len(b["box"]) for b in fragment["body"])==len(resolved["asset"]["parts"])
    return len(names), len(prims)


def check_curves(scratch):
    import assembly
    plate = dict(id="panel", body="frame", shape="bent_plate", size=[.6,.4,.02],
                 material="primer_red", position=[0,0,0], rotation=[0,0,0])
    elbow = dict(plate, id="pipe", shape="tube_bend", size=[.04,.12,.04],
                 position=[1,0,0], rotation=[17,35,12])
    doc = dict(format=assembly.FORMAT, id="curves", bodies=[dict(id="frame", mass=10)],
               sockets=[], instances=[], parts=[plate, elbow])
    resolved = assembly.resolve(doc)
    assert not resolved["diagnostics"] and assembly.sweep(doc)["failed_poses"] == 0
    out = scratch/"curves"
    manifest = export.export_resolved(resolved, out)
    boxes = tomllib.loads((out/"machine.toml").read_text())["body"][0]["box"]
    assert len(boxes) == 8 + 6
    assert len(manifest["collider_adjustments"]) == 8  # plate facets below 20 mm
    assert math.dist(boxes[0]["rot_deg"], [0,39.375,0]) < 1e-8
    q = export.orientation(elbow["rotation"])
    first = export.orientation(boxes[8]["rot_deg"])
    expected = export.multiply(q, export.orientation([-37.5,0,0]))
    assert abs(abs(export.dot(first,expected))-1) < 1e-10
    plate["collision_boxes"] = [dict(center=[0,0,.03], half=[.1,.1,.015])]
    elbow["collision"] = False
    manifest = export.export_resolved(assembly.resolve(doc), out)
    boxes = manifest["bodies"]["frame"]["colliders"]
    assert len(boxes) == 1 and boxes[0]["at"][2] == .03
    plate["collision_proxy"] = dict(size=[.3,.2,.1])
    manifest = export.export_resolved(assembly.resolve(doc), out)
    assert manifest["bodies"]["frame"]["colliders"][0]["half"] == [.15,.1,.05]
    del plate["collision_proxy"], plate["collision_boxes"]

    # The crown projects farther than the nominal wall thickness.
    probe = dict(plate, id="probe", shape="box", size=[.02]*3, position=[0,0,-.065])
    doc.update(parts=[plate,probe], clearances=[dict(parts=["panel","probe"])])
    assert assembly.sweep(doc)["failed_poses"] == 1
    probe["position"][2] = -.15
    assert assembly.sweep(doc)["failed_poses"] == 0


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        scratch=Path(tmp); path=scratch/"export"
        check_curves(scratch)
        resolved=fixture()
        export.export_resolved(resolved,path)
        assert inspect(path,resolved)==(8,4)
        old=(path/"machine.mesh").read_bytes()
        bad=fixture();bad["asset"]["parts"][0]["size"]=[0,0,0]
        try:export.export_resolved(bad,path)
        except ValueError:pass
        else:raise AssertionError("Invalid geometry accepted")
        assert (path/"machine.mesh").read_bytes()==old
        import assembly
        hitch_doc=assembly.read(MECHANICAL/"examples/hitch.assembly.json")
        assert "steer" in assembly.control_names(hitch_doc)
        hitch=export.export_resolved(assembly.resolve(hitch_doc),scratch/"hitch")
        hitch_native=tomllib.loads((scratch/"hitch/machine.toml").read_text())
        assert hitch["controls"]["steer"]=="axis_steer"
        assert hitch_native["control"]==[{"id":"axis_steer","kind":"axis","name":"Steer"}]
        crowded=fixture()
        for i in range(30):
            piece=dict(crowded["asset"]["parts"][0],id=f"extra_{i}")
            crowded["asset"]["parts"].append(piece)
            crowded["bindings"].append(dict(part=piece["id"],body="base"))
        try:export.export_resolved(crowded,path)
        except ValueError as exc:assert "base: 33 collision boxes" in str(exc)
        else:raise AssertionError("Over-budget native collider count passed")
        assert (path/"machine.mesh").read_bytes()==old
        attached=fixture()
        attached["bodies"].append(dict(id="rail",parent="base",world=[.1,.5,.3],world_rotation=[0,20,0],mass=100))
        attached["bindings"][0]["body"]="rail"
        # Stage build 27236198 accepts half extents >= 10 mm. Preserve the original working face
        # when a thin wear bar supplies an explicit local, rear-offset 20 mm proxy.
        skin=attached["asset"]["parts"][0]
        skin["size"][2]=.005
        attached["asset"]["parts"][1]["size"][0]=.013
        skin["collision_proxy"]={"size":[*skin["size"][:2],.02],"offset":[0,0,-.0075]}
        chassis=scratch/"chassis.toml"
        chassis.write_text('name = "Test trailer"\n[[mount]]\nstandard = "drawbar"\nbody = "base"\nat = [0,0,1]\n')
        compound=scratch/"compound"
        manifest=export.export_resolved(attached,compound,chassis=chassis)
        config=tomllib.loads((compound/"machine.toml").read_text())
        assert config["name"]=="Test trailer" and config["mount"][0]["body"]=="base"
        base=next(b for b in config["body"] if b["name"]=="base")
        assert len(config["body"])==2 and base["mass"]==1900 and manifest["bodies"]["rail"]["native_body"]=="base"
        bar=manifest["bodies"]["rail"]["colliders"][0]
        assert abs(bar["at"][2]+bar["half"][2]-.0025)<1e-8
        assert [a["part"] for a in manifest["collider_adjustments"]]==["rod_mount"]
        print("Native bytes passed: five geometry parts, two socket datums, cylinder accessory, thin and rotated colliders, compound mass and chassis merge.")


if __name__=="__main__":
    main()
