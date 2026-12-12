"""Fit-report and box-budget checks for `AssetTool check` (dev-tree companion to verify.py).

Usage: python check_fit_test.py [AssetTool.exe] [project.json]
Uses temporary geometry. An optional project gets its own fit and budget check.
"""
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

here = Path(__file__).resolve().parents[1]
tool = Path(sys.argv[1]) if len(sys.argv) > 1 else here / "release/AssetTool.exe"

def run(*args, ok=True):
    proc = subprocess.run(list(map(str, args)), capture_output=True, text=True, timeout=45)
    assert (proc.returncode == 0) == ok, (args, proc.stderr)
    return proc.stdout

def check(path):
    return json.loads(run(tool, "check", path))

if len(sys.argv) > 2:
    project = Path(sys.argv[2])
    supplied = json.loads(project.read_text(encoding="utf8"))
    report = check(project)
    assert report["asset"] == supplied["id"] and report["parts"] == len(supplied["parts"])
    assert report["box_budget"] == f"{report['box_colliders']}/32"
    assert [e["part"] for e in report["fit"]] == [
        p["id"] for p in supplied["parts"] if p.get("collision", True)
    ]

with tempfile.TemporaryDirectory() as td:
    t = Path(td)
    test = t / "model.json"
    def put(obj):
        test.write_text(json.dumps(obj), encoding="utf8")

    # Two colliding boxes and one decorative cylinder.
    run(tool, "new", test)
    doc = json.loads(test.read_text())
    base = dict(doc["parts"][0], id="base", size=[2.7, .65, 4.6])
    plate = dict(base, id="plate", size=[5.1, 1.28, .2], rotation=[-9, 0, 0], position=[0, 0, 3])
    trim = dict(base, id="trim", shape="cylinder", segments=8, collision=False)
    doc.update(id="fit_test", parts=[base, plate, trim])
    put(doc)
    report = check(test)
    assert (report["asset"], report["parts"], report["triangles"], report["box_colliders"]) == ("fit_test", 3, 56, 2)
    assert report["box_budget"] == "2/32" and "warnings" not in report
    assert [e["part"] for e in report["fit"]] == ["base", "plate"]
    for entry in report["fit"]:
        assert set(entry) == {"part", "boxes", "under", "over", "volume", "verdict"}
        assert entry["verdict"] == "GOOD" and entry["under"] == 0 and entry["over"] == 0
        for box in entry["boxes"]:
            assert set(box) == {"under", "over", "volume", "verdict"} and box["verdict"] == "GOOD"
    # Plate pitched -9 degrees about X, divided by the volume of its world bounds.
    c9, s9 = math.cos(math.radians(9)), math.sin(math.radians(9))
    bulk = 5.1 * 2 * (.64 * c9 + .1 * s9) * 2 * (.64 * s9 + .1 * c9)
    assert abs(report["fit"][1]["volume"] - 1.3056 / bulk) < 1e-9

    # --- fitted rails: base box + wedge tip with two fitted slabs ---
    a = dict(base, rotation=[0, 90, 0])
    b = dict(a, id="tip", parent="base", position=[0, 0, 2], shape="wedge", rotation=[0, 0, 0])
    fitted = [dict(center=[0, 0, z], half=[.3, .04, .05]) for z in (-.5, .5)]
    fitted[1]["rot"] = [0, 2 ** -.5, 0, 2 ** -.5]
    rails = dict(b, collision_boxes=fitted)
    put(dict(doc, parts=[a, rails]))
    report = check(test)
    assert report["box_colliders"] == 3 and report["box_budget"] == "3/32" and "warnings" not in report
    assert [e["part"] for e in report["fit"]] == ["base", "tip"]
    base, tip = report["fit"]
    # base: rotated box, boxes coincide with the posed corners -> exact fit
    assert base["under"] == 0 and base["over"] == 0 and base["verdict"] == "GOOD"
    assert abs(base["volume"] - 1) < 1e-9
    # tip: neither slab contains a wedge corner (under 1.0). The wedge is
    # 2.7 x .65 x 4.6 hung 2 m along +X off the rotated base, so its posed
    # vertices sit at x in {-0.3, 4.3}, y in {+/-.325}, z in {+/-.1.35}.
    # Slab 0 keeps its .3 half extent along world Z (parent Ry90 only rotates
    # its position); its worst corner (1.55, +/-.04, +/-.3) sits
    # sqrt(1.85^2 + .285^2 + 1.05^2) from the nearest posed vertex. Slab 1 adds
    # a local Ry90, so its .3 extent lies along X and its worst corner
    # (2.2, +/-.04, +/-.05) sits sqrt(2.1^2 + .365^2 + 1.3^2) away.
    assert abs(tip["under"] - 1) < 1e-12
    assert abs(tip["volume"] - .0011891490152359715) < 1e-15
    assert tip["verdict"] == "BAD"  # under > .20 regardless of corner span
    worst0 = math.sqrt(1.85 ** 2 + .285 ** 2 + 1.05 ** 2)
    worst1 = math.sqrt(2.1 ** 2 + .365 ** 2 + 1.3 ** 2)
    assert abs(tip["over"] - worst1) < 1e-9
    assert [box["verdict"] for box in tip["boxes"]] == ["ROUGH", "ROUGH"]
    assert abs(tip["boxes"][0]["over"] - worst0) < 1e-9
    assert abs(tip["boxes"][1]["over"] - worst1) < 1e-9
    assert all(abs(box["volume"] - .0005945745076179857) < 1e-15 for box in tip["boxes"])
    # collision:false keeps the part out of both boxes and the fit report
    put(dict(doc, parts=[a, dict(rails, collision=False)]))
    report = check(test)
    assert report["box_colliders"] == 1 and [e["part"] for e in report["fit"]] == ["base"]
    # export payload schema is untouched by the fit report
    put(dict(doc, parts=[a, rails]))
    run(tool, "export", test, t / "out")
    boxes = json.loads((t / "out/fit_test.collision.json").read_text())
    assert len(boxes) == 3 and all(set(box) == {"part", "center", "half", "rot"} for box in boxes)
    assert [p["part"] for p in boxes[1:]] == ["tip"] * 2
    assert all(abs(p["center"][0] - x) < 1e-6 for p, x in zip(boxes[1:], (1.5, 2.5)))
    assert (t / "out/fit_test.mesh").read_bytes()[:4] == b"DIGM"

    # --- budget boundary: 32 boxes silent, 33 boxes warned ---
    def row(n):
        return [dict(a, id=f"p{i}", position=[i * 2.0, 0, 0]) for i in range(n)]
    put(dict(doc, parts=row(32)))
    report = check(test)
    assert report["box_colliders"] == 32 and report["box_budget"] == "32/32" and "warnings" not in report
    put(dict(doc, parts=row(33)))
    report = check(test)
    assert report["box_colliders"] == 33 and report["box_budget"] == "33/32"
    assert len(report["warnings"]) == 1 and "33" in report["warnings"][0] and "32" in report["warnings"][0]

    # --- invalid inputs fail exactly as before ---
    for invalid in ([], [dict(fitted[0], half=[1, 0, 1])], [dict(fitted[0], rot=[1, 1, 1, 1])]):
        put(dict(doc, parts=[a, dict(rails, collision_boxes=invalid)]))
        run(tool, "check", test, ok=False)
    for bad in [dict(b, id="base"), dict(b, parent="missing"), dict(b, size=[0, 1, 1]),
                dict(b, shape="cylinder", segments=6.5),
                dict(b, shape="mesh", vertices=[[0, 0, 0]] * 3, triangles=[[0, 1, 3]])]:
        put(dict(doc, parts=[a, bad]))
        run(tool, "check", test, ok=False)

print(f"PASS: fit report, box budget and unchanged check/export behaviour ({tool})")