"""Draft an editable asset from local reference images using a vision model."""
import argparse
import base64
import json
import mimetypes
from pathlib import Path
import subprocess
import tempfile
from urllib.parse import urlparse
from urllib.request import Request, urlopen

HERE=Path(__file__).resolve().parent
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("image",type=Path,nargs="+")
    p.add_argument("--brief",required=True)
    p.add_argument("--model",required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--endpoint",default="http://127.0.0.1:1234/v1/chat/completions")
    tool=HERE/"AssetTool.exe"
    p.add_argument("--tool",type=Path,default=tool if tool.is_file() else HERE/"release/AssetTool.exe")
    args=p.parse_args()
    if args.out.exists(): p.error("Choose a new output filename.")
    url=urlparse(args.endpoint)
    if url.scheme not in ("http","https") or url.hostname not in ("127.0.0.1","localhost","::1"):
        p.error("Use a local vision endpoint.")
    if len(args.image)>4: p.error("Use up to four views.")
    instruction=(HERE/"AUTHORING.md").read_text(encoding="utf8")
    schema=(HERE/"asset.schema.json").read_text(encoding="utf8")
    content=[{"type":"text","text":args.brief}]
    for path in args.image:
        mime=mimetypes.guess_type(path.name)[0]
        if mime not in ("image/jpeg","image/png","image/webp") or path.stat().st_size>12*1024*1024:
            p.error("Use PNG, JPEG or WebP, up to 12 MiB per image.")
        data=base64.b64encode(path.read_bytes()).decode("ascii")
        content.append({"type":"image_url","image_url":{"url":f"data:{mime};base64,{data}"}})
    messages=[{"role":"system","content":"Produce only a JSON object matching this schema. "+instruction+"\n"+schema},{"role":"user","content":content}]
    for attempt in range(2):
        query=json.dumps({"model":args.model,"messages":messages,"temperature":.2,"stream":False}).encode()
        with urlopen(Request(args.endpoint,data=query,headers={"Content-Type":"application/json"}),timeout=300) as response:
            result=json.load(response)["choices"][0]["message"]["content"].strip()
        try:
            if result.startswith("```"): result=result.split("\n",1)[1].rsplit("```",1)[0]
            doc=json.loads(result)
            with tempfile.TemporaryDirectory() as temp:
                check=Path(temp)/"draft.json";check.write_text(json.dumps(doc),encoding="utf8")
                run=subprocess.run([str(args.tool.resolve()),"check",str(check)],capture_output=True,text=True)
                if run.returncode: raise ValueError(run.stderr.strip())
            with args.out.open("x",encoding="utf8") as f: json.dump(doc,f,indent=2);f.write("\n")
            print(run.stdout.strip());return
        except (ValueError,IndexError) as error:
            if attempt: raise SystemExit(f"Draft validation failed: {error}")
            messages.extend([{"role":"assistant","content":result},{"role":"user","content":"Correct this validation error and return the whole JSON: "+str(error)}])
if __name__=="__main__": main()
