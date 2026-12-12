"""Run from source with the extracted AssetStudio parts kit directory as the argument."""
import base64
import json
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
    test.write_text(sample,encoding="utf8")
    run(root/"AssetStudio.exe","--smoke",test,t/"view.bmp")
    assert (t/"view.bmp").stat().st_size>100000
    revision=json.loads(sample)
    revision["parts"][0]["material"]="primer_red"
    put(revision)
    run(root/"AssetStudio.exe","--render",test,t/"revised.bmp")
    before,after=(t/"view.bmp").read_bytes(),(t/"revised.bmp").read_bytes()
    assert len(before)==len(after) and sum(a!=b for a,b in zip(before,after))>2000
    requests=[]
    class LocalVisionFixture(BaseHTTPRequestHandler):
        def do_POST(self):
            data=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(data)
            result="{}" if len(requests)==1 else sample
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
                   "--brief","5.10 m plate","--out",t/"draft.json",
                   "--endpoint",f"http://127.0.0.1:{server.server_port}/v1/chat/completions")
        assert len(requests)==2 and requests[0]["messages"][1]["content"][1]["image_url"]["url"]=="data:image/png;base64,"+pixel
        assert json.loads(status)["parts"]==2
    finally: server.shutdown();server.server_close()
print("PASS: native desktop frame, DIGM geometry and dimensions, hierarchy, collisions, invalid inputs, preview publication and reference protocol retry")
