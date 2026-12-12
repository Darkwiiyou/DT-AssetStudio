"""Check cutting geometry, hinge travel and game exports for the editable road-maintenance examples."""
import argparse
from copy import deepcopy
import math
from pathlib import Path
import struct
import tempfile
import tomllib

from support import MECHANICAL
import assembly
from export import export_resolved


def verify(kind, temporary):
    name="plows-"+kind
    doc=assembly.read(MECHANICAL/"examples"/(name+".assembly.json"))
    # Nine samples per independent joint include the neutral, scoop, vee and asymmetric positions.
    sweep=assembly.sweep(doc,9)
    assert not sweep["failed_poses"],sweep["first_failures"][:1]
    neutral={key:.5 for key in assembly.control_names(doc)}
    if kind=="straight-plow":
        neutral["blade_ctl"]=0
    if kind=="scarifier":
        neutral["beam_ctl"]=0
    resolved=assembly.resolve(doc,neutral)
    instance=doc["instances"][0]["id"]
    m=resolved["metrics"][instance]
    if kind=="straight-plow":
        assert abs(m["projected_cut_width"]-2.74)<1e-7 and abs(m["edge_height"])<1e-7
        full=assembly.resolve(doc,dict(turntable_ctl=1,blade_ctl=0))["metrics"][instance]
        assert abs(full["projected_cut_width"]-2.74*math.cos(math.radians(30)))<1e-6
        flat=deepcopy(doc);flat["instances"][0]["overrides"]={"curvature":0}
        flat_pose=assembly.resolve(flat,neutral)
        skins=[part for part in flat_pose["asset"]["parts"] if "_skin" in part["id"]]
        assert len(skins)==8 and max(x["position"][2] for x in skins)-min(x["position"][2] for x in skins)<1e-8
        bad=deepcopy(doc);bad["instances"][0]["overrides"]={"max_trip":20}
        assert assembly.resolve(bad,{"blade_ctl":1})["diagnostics"]
    elif kind=="v-plow":
        assert abs(m["projected_cut_width"]-2.79)<1e-7 and m["wing_clearance"]>.003
        left=assembly.resolve(doc,dict(left_ctl=0,right_ctl=.5))["metrics"][instance]
        assert math.dist(left["cutting_ends"][0],m["cutting_ends"][0])>.5
        assert math.dist(left["cutting_ends"][1],m["cutting_ends"][1])<1e-7
        bad=deepcopy(doc);bad["instances"][0]["overrides"]={"root_relief":.02}
        assert assembly.sweep(bad,3)["failed_poses"],"crossing inner faces missed"
    else:
        raised=assembly.resolve(doc,{"beam_ctl":1})["metrics"][instance]
        assert m["minimum_tip_height"]<-.10 and raised["minimum_tip_height"]>.30
        assert len(m["tip_positions"])==5 and abs(m["shank_spacing"]-.304)<1e-6
        bad=deepcopy(doc);bad["instances"][0]["overrides"]={"width":.19}
        try:assembly.resolve(bad)
        except ValueError as exc:assert "overlap" in str(exc)
        else:raise AssertionError("crowded shank sockets passed")
    # Rename the root of the disposable instance so the generic native trailer fixture's axles can mount on it.
    source=deepcopy(doc)
    for body in source["bodies"]:
        if body["id"]=="carrier":body["id"]="base"
        if body.get("parent")=="carrier":body["parent"]="base"
    for socket in source["sockets"]:
        if socket["body"]=="carrier":socket["body"]="base"
    out=temporary/name
    manifest=export_resolved(assembly.resolve(source),out)
    cfg=tomllib.loads((out/"machine.toml").read_text())
    assert len(cfg["body"])==len(doc["bodies"]) and len(cfg["joint"])==len(assembly.control_names(doc))
    assert len(cfg.get("cylinder",[]))==(0 if kind=="scarifier" else 2)
    assert manifest["parts"][instance+("_s0_point" if kind=="scarifier" else "_l_edge" if kind=="v-plow" else "_edge")]["vertex_count"]>=36
    data=(out/"machine.mesh").read_bytes()
    magic,ver,nn,np,nv,ni=struct.unpack_from("<4s5I",data)
    assert (magic,ver,len(data))==(b"DIGM",2,24+64*nn+20*np+28*nv+4*ni)
    print(f"{kind}: {sweep['poses']} swept poses, {len(manifest['parts'])} editable members, {len(cfg['joint'])} mechanical joints.")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    with tempfile.TemporaryDirectory() as scratch:
        for name in ("straight-plow","v-plow","scarifier"):
            verify(name,Path(scratch))
