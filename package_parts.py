"""Package and verify the desktop parts kit, excluding game-side mods and test fixtures."""
import argparse
import json
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from build import runtime_files

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parent
BUILD=HERE/"release"
DEFAULT_DIR=PROJECT/"Releases" if (PROJECT/"Releases").is_dir() and HERE.name=="AssetStudio" else HERE/"dist"


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=DEFAULT_DIR/"AssetStudio-Parts.zip")
    out=parser.parse_args().out.resolve()
    fixed={
        "AssetStudio.exe":BUILD/"AssetStudio.exe", "AssetTool.exe":BUILD/"AssetTool.exe",
        "README.md":HERE/"README.md", "AGENTS.md":HERE/"AGENTS.md",
        "from_reference.py":HERE/"from_reference.py",
        "AUTHORING.md":HERE/"AUTHORING.md", "asset.schema.json":HERE/"asset.schema.json",
        "licenses/nlohmann.txt":HERE/"vendor/nlohmann-LICENSE.txt",
        "licenses/imgui.txt":HERE/"vendor/imgui/LICENSE.txt",
        "licenses/trainer.txt":HERE/"vendor/trainer-LICENSE.txt",
    }
    for name in runtime_files():
        runtime=BUILD/name
        if not runtime.is_file() or runtime.read_bytes()!=(HERE/name).read_bytes():
            raise ValueError(f"Rebuild the desktop before packaging changed file {name}")
        fixed[name.as_posix()]=runtime
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        archive=Path(tmp)/out.name
        with ZipFile(archive,"w",ZIP_DEFLATED) as z:
            for name,src in fixed.items():z.write(src,name)
        extract=Path(tmp)/"extracted"
        with ZipFile(archive) as z:
            if z.testzip():raise ValueError("Damaged ZIP")
            z.extractall(extract)
        subprocess.run([sys.executable,HERE/"tests/verify.py",extract],cwd=extract,check=True)
        cli=[sys.executable,"mechanical/assembly.py"]
        result=subprocess.check_output([*cli,"catalog"],cwd=extract)
        catalog=json.loads(result)
        if catalog["pack_errors"]:raise ValueError(catalog["pack_errors"])
        required={row["example"] for row in catalog["templates"].values()}
        bundled={p.relative_to(extract/"mechanical").as_posix()
                 for p in (extract/"mechanical/examples").rglob("*.json")}
        if bundled-required:raise ValueError(f"Unused catalog examples: {sorted(bundled-required)}")
        for key,row in catalog["templates"].items():
            if not (extract/"mechanical"/row["example"]).is_file():raise ValueError(f"Missing {key} example")
        example="mechanical/examples/rigging-native-chain-anchor.assembly.json"
        subprocess.run([*cli,"sweep",example,"--steps","3"],cwd=extract,check=True)
        for preview in sorted(required):
            subprocess.run([sys.executable,"native/export.py",Path("mechanical")/preview,
                            Path("exports")/Path(preview).stem],cwd=extract,check=True,stdout=subprocess.DEVNULL)
        eyes=tomllib.loads((extract/"exports"/Path(example).stem/"machine.toml").read_text())["recovery"]
        if [(e["body"],e["side"]) for e in eyes]!=[("frame","front"),("ring_body","rear")]:
            raise ValueError("The kit failed to export both native recovery eyes")
        subprocess.run([str(extract/"AssetStudio.exe"),"--assembly-smoke",str(extract/example),
                        str(extract/"smoke.bmp")],cwd=extract,check=True,timeout=40)
        if (extract/"smoke.bmp").stat().st_size<4096:raise ValueError("Empty desktop capture")
        archive.replace(out)
    print(f"{out}: {len(catalog['templates'])} templates verified in extracted desktop kit")


if __name__=="__main__":
    main()
