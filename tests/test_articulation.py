"""Run catalog motion and fit regressions, optionally including the native files."""
import argparse
import copy
import json
import math
from pathlib import Path
import struct
import tempfile
import tomllib

from support import MECHANICAL
from assembly import indexed, read, resolve, sweep
from frames import add, dot, length, mv, rotation, sub

SAMPLES=sorted((MECHANICAL/"examples").glob("articulation-*.assembly.json"))


def error_when(doc, edit, expected):
    modified=copy.deepcopy(doc)
    edit(modified)
    result=sweep(modified,3)
    assert any(expected in d["message"] for failure in result["first_failures"] for d in failure["diagnostics"]), expected


def native_sockets(folder, resolved, exporter):
    data=(folder/"machine.mesh").read_bytes()
    magic,version,count=struct.unpack_from("<4sII",data)
    assert (magic,version)==(b"DIGM",2)
    frames=[];by_name={}
    for i in range(count):
        raw,parent,*values=struct.unpack_from("<32si7f",data,24+i*64)
        name=raw.split(b"\0")[0].decode()
        p,q=values[:3],values[3:]
        if parent>=0:
            origin,basis=frames[parent]
            p=add(origin,exporter.rotate(basis,p));q=exporter.multiply(basis,q)
        frames.append((p,q));by_name[name]=(p,q)
    manifest=json.loads((folder/"bindings.json").read_text())
    for socket in resolved["sockets"]:
        exported=manifest["sockets"][socket["id"]]
        origin,q=by_name[exported["node"]]
        assert math.dist(origin,socket["world"])<1e-6
        assert math.dist(exporter.rotate(q,[0,0,1]),socket["world_axis"])<1e-5
    native=tomllib.loads((folder/"machine.toml").read_text())
    assert len(native["joint"])==sum("motion" in b for b in resolved["bodies"])
    expected=[b["motion"]["kind"] for b in resolved["bodies"] if "motion" in b]
    assert sorted(j["kind"] for j in native["joint"])==sorted("slider" if kind=="slide" else kind for kind in expected)


def check_one(path):
    doc=read(path)
    assert sweep(doc,31)["failed_poses"]==0
    resolved=resolve(doc)
    parts=indexed(resolved["asset"]["parts"])
    ports=indexed(resolved["sockets"])
    kind=doc["instances"][0]["template"].split("@")[0]
    if kind=="actuator-clevis":
        assert ports["unit_mount_pin"]["body"]=="frame"
        assert resolved["metrics"]["unit"]["pin_protrusion"]>.004
        error_when(doc,lambda d:d["instances"][0].update(overrides={"jaw_opening":.06}),"fouls mounting ear")
        error_when(doc,lambda d:d["instances"][0].update(overrides={"pin_length":.10}),"short of full cheek")
    elif kind=="knuckle-hinge":
        assert abs(resolved["metrics"]["unit"]["angle_deg"]+20)<1e-6
        assert parts["unit_center"]["shape"]=="mesh"
        # The end cap laps the shaft end internally; its visible face clears the shaft face.
        outer=parts["unit_cap_a"];pin=parts["unit_pin"]
        separation=math.dist(outer["position"],pin["position"])
        assert math.isclose(separation-pin["size"][1]/2,outer["size"][1]/2)
        error_when(doc,lambda d:d["sockets"][1].update(position=[0,.005,0]),"fouls bore")
        error_when(doc,lambda d:d["instances"][0].update(overrides={"travel_limit_deg":30}),"travel limit")
    elif kind=="grooved-sheave":
        assert math.isclose(math.dist(ports["unit_line_a"]["world"],ports["unit_line_b"]["world"]),.42)
        mid=indexed(resolve(doc,{"rotation":.5})["asset"]["parts"])
        assert math.dist(parts["unit_spoke0"]["position"],mid["unit_spoke0"]["position"])>.10
        assert parts["unit_left_cheek"]==mid["unit_left_cheek"]
        error_when(doc,lambda d:d["sockets"][1].update(position=[.01,0,0]),"cuts a cheek")
    elif kind=="two-pulley-belt":
        loop=parts["unit_loop"];assert loop["shape"]=="mesh" and not loop["collision"]
        assert math.isclose(math.dist(ports["unit_drive_run_a"]["world"],ports["unit_idle_run_a"]["world"]),.95)
        metrics=resolved["metrics"]["unit"]
        assert math.isclose(metrics["pitch_length"],2*.95+2*math.pi*.1645)
        turned=indexed(resolve(doc,{"rotation":.6})["asset"]["parts"])
        assert loop==turned["unit_loop"] and parts["unit_drive_bearing_a"]==turned["unit_drive_bearing_a"]
        assert math.dist(parts["unit_drive_key"]["position"],turned["unit_drive_key"]["position"])>.10
        error_when(doc,lambda d:d["bodies"][2].update(position=[.04,0,.95]),"overhangs")
        error_when(doc,lambda d:d["bodies"][2]["motion"].update(max=50),"pulleys disagree")
        error_when(doc,lambda d:d["bodies"][2].update(position=[0,0,1.02]),"pitch length")


def check_native(path, root):
    import export
    doc=read(path)
    for control in [0.,.75]:
        result=resolve(doc,{doc["bodies"][1]["motion"]["control"]:control})
        folder=root/(path.stem+str(control));export.export_resolved(result,folder);native_sockets(folder,result,export)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native",action="store_true")
    args=parser.parse_args()
    assert len(SAMPLES)==4
    with tempfile.TemporaryDirectory() as temp:
        for path in SAMPLES:
            check_one(path)
            if args.native:check_native(path,Path(temp))
            print("Passed",path.name)
