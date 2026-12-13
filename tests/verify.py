"""Run from source with the extracted AssetStudio parts kit directory as the argument."""
import base64
import json
import math
import os
import struct
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

root=Path(sys.argv[1]).resolve()
tool=root/"AssetTool.exe"

def run(*args,ok=True,env=None):
    proc=subprocess.run(list(map(str,args)),capture_output=True,text=True,env=env,timeout=45)
    assert (proc.returncode==0)==ok,(args,proc.stderr)
    return proc.stdout

with tempfile.TemporaryDirectory() as td:
    bundled=root/"examples/yard_dozer.asset.json"
    report=json.loads(run(tool,"check",bundled))
    assert (report["parts"],report["triangles"],report["box_colliders"])==(48,972,10)
    t=Path(td);test=t/"model.json"
    def put(obj): test.write_text(json.dumps(obj),encoding="utf8")
    run(tool,"new",test);run(tool,"new",test,ok=False)
    doc=json.loads(test.read_text())
    base=doc["parts"][0]
    plate=dict(base,id="plate",size=[5.1,1.28,.2],rotation=[-9,0,0])
    post=dict(base,id="post",shape="cylinder",segments=8,size=[.4,1,.4],position=[0,1.2,0],collision=False)
    doc.update(id="fixture",parts=[plate,post])
    put(doc)
    sample=test.read_text()
    assert json.loads(run(tool,"check",test))["triangles"]==44
    run(tool,"export",test,t/"out");m=(t/"out/fixture.mesh").read_bytes()
    magic,version,nodes,groups,nv,ni=struct.unpack_from("<4s5I",m)
    assert (magic,version,nodes,groups,nv,ni)==(b"DIGM",2,1,1,132,132)
    assert len(m)==108+28*nv+4*ni
    indices=struct.unpack_from(f"<{ni}I",m,108+nv*28);assert list(indices)==list(range(nv))
    boxes=json.loads((t/"out/fixture.collision.json").read_text())
    assert len(boxes)==1 and boxes[0]["part"]=="plate"
    assert abs(boxes[0]["half"][0]*2-5.1)<1e-6
    pts=[struct.unpack_from("<3f",m,108+i*28) for i in range(nv)]
    assert abs(max(v[0] for v in pts)-min(v[0] for v in pts)-5.1)<1e-5
    run(tool,"live",test,env=dict(os.environ,LOCALAPPDATA=str(t)))
    assert (t/"DirtyTools/asset-live.json").read_bytes()==test.read_bytes()
    a=dict(base,id="base",rotation=[0,90,0])
    b=dict(a,id="tip",parent="base",position=[0,0,2],shape="wedge",rotation=[0,0,0])
    doc["parts"]=[a,b];put(doc);run(tool,"export",test,t/"out")
    center=json.loads((t/"out/fixture.collision.json").read_text())[1]["center"]
    assert abs(center[0]-2)<1e-6 and abs(center[2])<1e-6
    fitted = [dict(center=[0, 0, z], half=[.3, .04, .05]) for z in (-.5, .5)]
    fitted[1]["rot"] = [0, 2**-.5, 0, 2**-.5]
    rails = dict(b, collision_boxes=fitted)
    put(dict(doc, parts=[a, rails]))
    run(tool, "export", test, t/"out")
    boxes = json.loads((t/"out/fixture.collision.json").read_text())
    assert len(boxes) == 3 and [p["part"] for p in boxes[1:]] == ["tip"]*2
    assert all(abs(p["center"][0]-x)<1e-6 for p,x in zip(boxes[1:], (1.5,2.5)))
    assert abs(abs(boxes[2]["rot"][1])-1)<1e-6
    put(dict(doc, parts=[a,dict(rails, collision=False)]))
    assert json.loads(run(tool, "check", test))["box_colliders"] == 1
    for invalid in ([], [dict(fitted[0], half=[1,0,1])], [dict(fitted[0], rot=[1,1,1,1])]):
        put(dict(doc, parts=[a,dict(rails, collision_boxes=invalid)]))
        run(tool, "check", test, ok=False)
    for bad in [dict(b,id="base"),dict(b,parent="missing"),dict(b,size=[0,1,1]),dict(b,shape="cylinder",segments=6.5),dict(b,shape="mesh",vertices=[[0,0,0]]*3,triangles=[[0,1,3]])]:
        put(dict(doc,parts=[a,bad]));run(tool,"check",test,ok=False)

    panel = dict(base, id="panel", shape="bent_plate", size=[.6,.4,.02])
    elbow = dict(base, id="elbow", shape="tube_bend", size=[.04,.12,.04])
    put(dict(doc, parts=[panel, elbow]))
    curves = json.loads(run(tool, "check", test))
    assert (curves["triangles"], curves["box_budget"]) == (68 + 164, "14/32")
    assert all(f["under"] == 0 and f["verdict"] == "GOOD" for f in curves["fit"])
    run(tool, "export", test, t/"out")
    boxes = json.loads((t/"out/fixture.collision.json").read_text())
    # Merely enclosing every vertex can hide boxes that cut across the arc.
    for i, box in enumerate(boxes[:8]):
        mid = math.radians(-45 + (i+.5)*90/8)
        assert math.isclose(box["rot"][1], -math.sin(mid/2), abs_tol=1e-10)
        assert math.isclose(box["half"][2], .01*math.cos(math.pi/32), abs_tol=1e-10)
    for i, box in enumerate(boxes[8:]):
        mid = math.radians(-45 + (i+.5)*90/6)
        assert math.isclose(box["rot"][0], math.sin(mid/2), abs_tol=1e-10)
        assert math.isclose(box["half"][1], .14*math.sin(math.pi/24), abs_tol=1e-10)
    mesh = (t/"out/fixture.mesh").read_bytes()
    # Both caps must be normal to the requested endpoint tangents, not the
    # first/last chord (which changes with tessellation).
    for face, sign in [(68+144, -1), (68+145, 1)]:
        normal = struct.unpack_from("<3f", mesh, 108+face*3*28+12)
        assert math.dist(normal, (0, sign*2**-.5, 2**-.5)) < 1e-6

    for angle, n in [(5, 3), (135, 9), (180, 64)]:
        put(dict(doc, parts=[dict(a, collision=False), *[
            dict(p, parent="base", rotation=[31,17,-8], arc_deg=angle, segments=n)
            for p in (panel, elbow)]]))
        report = json.loads(run(tool, "check", test))
        assert report["box_colliders"] == n + max(4, n//2)
        assert all(f["under"] == 0 for f in report["fit"])
        assert bool(report.get("warnings")) == (n == 64)
    put(dict(doc, parts=[dict(panel, collision_boxes=fitted), dict(elbow, collision=False)]))
    assert json.loads(run(tool, "check", test))["box_colliders"] == 2
    for bad in [dict(panel, arc_deg=4), dict(elbow, arc_deg=181), dict(panel, arc_deg="90"),
                dict(panel, size=[.6,.4,.6], arc_deg=180), dict(elbow, size=[.04,.02,.04]),
                dict(panel, segments=2), dict(elbow, segments=65), dict(panel, segments=4.5),
                dict(elbow, segments=2**32+12)]:
        put(dict(doc, parts=[bad]))
        run(tool, "check", test, ok=False)
    example = root/"examples/curved_structures.asset.json"
    report = json.loads(run(tool, "check", example))
    assert (report["parts"], report["box_colliders"]) == (3, 11)
    assert report["fit"][1]["over"] < .002
    run(root/"AssetStudio.exe", "--render", example, t/"curves.bmp", "catalog")
    assert (t/"curves.bmp").stat().st_size > 100000
    test.write_text(sample,encoding="utf8")
    run(root/"AssetStudio.exe","--smoke",test,t/"view.bmp")
    assert (t/"view.bmp").stat().st_size>100000
    revision=json.loads(sample)
    revision["parts"][0]["material"]="primer_red"
    put(revision)
    run(root/"AssetStudio.exe","--render",test,t/"revised.bmp")
    before,after=(t/"view.bmp").read_bytes(),(t/"revised.bmp").read_bytes()
    assert len(before)==len(after) and sum(a!=b for a,b in zip(before,after))>2000
    profiles = root/"examples/profile_plates.asset.json"
    profile_sample = profiles.read_text(encoding="utf8")
    profile_report = json.loads(run(tool, "check", profiles))
    assert "warnings" not in profile_report and len(profile_report["fit"]) == 2
    assert all(f["under"] == 0 for f in profile_report["fit"])
    run(root/"AssetStudio.exe", "--render", profiles, t/"profiles.bmp", "catalog")
    assert (t/"profiles.bmp").stat().st_size > 100000
    requests=[]
    class LocalVisionFixture(BaseHTTPRequestHandler):
        def do_POST(self):
            data=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(data)
            result="{}" if len(requests)==1 else profile_sample
            reply=json.dumps({"choices":[{"message":{"content":result}}]}).encode()
            self.send_response(200);self.end_headers();self.wfile.write(reply)
        def log_message(self,*args): pass
    server=HTTPServer(("127.0.0.1",0),LocalVisionFixture)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        reference=root/"from_reference.py"
        if not reference.is_file():
            reference=Path(__file__).resolve().parents[1]/"from_reference.py"
        image=t/"pixel.png"
        pixel="iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        image.write_bytes(base64.b64decode(pixel))
        status=run(sys.executable,reference,image,"--tool",tool,"--model","fixture",
                   "--brief","Flat notched plate and bent arched guard","--out",t/"draft.json",
                   "--endpoint",f"http://127.0.0.1:{server.server_port}/v1/chat/completions")
        assert len(requests)==2 and requests[0]["messages"][1]["content"][1]["image_url"]["url"]=="data:image/png;base64,"+pixel
        assert json.loads(status)["parts"]==2
        assert "profile_plate" in requests[0]["messages"][0]["content"]
        assert json.loads((t/"draft.json").read_text()) == json.loads(profile_sample)
    finally: server.shutdown();server.server_close()
print("PASS: native desktop frame, DIGM geometry and dimensions, hierarchy, curved structures, collisions, invalid inputs, preview publication and reference protocol retry")
