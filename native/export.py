"""Export resolved mechanical assemblies as Dirt Town DIGM-v2 nodes and a format-1 definition fragment."""
import argparse
from contextlib import contextmanager
import os
from collections import defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import tomllib

HERE = Path(__file__).resolve().parent
HEADER = struct.Struct("<4s5I")
NODE = struct.Struct("<32si7f")
PRIMITIVE = struct.Struct("<5I")
VERTEX = struct.Struct("<6f4B")
IDENTITY = (0., 0., 0., 1.)
ZERO = (0., 0., 0.)


def add(a, b):
    return tuple(x + y for x, y in zip(a, b))


def diff(a, b):
    return tuple(x - y for x, y in zip(a, b))


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def cross(a, b):
    x, y, z = a
    i, j, k = b
    return (y*k-z*j, z*i-x*k, x*j-y*i)


def unit(v):
    length = math.sqrt(dot(v, v))
    if length < 1e-10 or not math.isfinite(length):
        raise ValueError("A direction or quaternion has zero or invalid length.")
    return tuple(x / length for x in v)


def inverse(q):
    return (-q[0], -q[1], -q[2], q[3])


def multiply(a, b):
    xyz = add(add([x*b[3] for x in a[:3]], [x*a[3] for x in b[:3]]), cross(a[:3], b[:3]))
    return (*xyz, a[3]*b[3] - dot(a[:3], b[:3]))


def rotate(q, v):
    return multiply(multiply(q, (*v, 0)), inverse(q))[:3]


def orientation(degrees):
    q = IDENTITY
    for i, deg in enumerate(degrees):
        half = math.radians(deg) / 2
        xyz = [0., 0., 0.]
        xyz[i] = math.sin(half)
        q = multiply((*xyz, math.cos(half)), q)
    return unit(q)


def aim_z(axis):
    x, y, z = unit(axis)
    # Select a well-conditioned rotation near the negative Z pole.
    if z < -.99:
        return multiply(unit((y, -x, 0., 1-z)), (1., 0., 0., 0.))
    return unit((-y, x, 0., 1+z))


def toml(value):
    if isinstance(value, dict):
        return "{ " + ", ".join(k + " = " + toml(v) for k, v in value.items()) + " }"
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(toml(v) for v in value) + "]"
    return json.dumps(value, allow_nan=False)


def ordered(records, role):
    result = {}
    for record in records:
        key = record["id"]
        if key in result or not re.fullmatch("[a-z0-9_]{1,31}", key):
            raise ValueError(f"Invalid or duplicate {role} ID: {key!r}")
        result[key] = record
    return result


def find_tool(given):
    studio = HERE.parent
    candidates = [Path(given)] if given else [studio/"AssetTool.exe", studio/"release/AssetTool.exe"]
    for path in candidates:
        if path.is_file():
            return path.resolve()
    raise ValueError("Build AssetTool or supply --asset-tool PATH.")


def compile_part(part, tool, scratch, cache):
    # Center the source geometry before compiling, preserving single precision at distant datums.
    shape = dict(part, id="piece", position=ZERO, rotation=ZERO)
    shape.pop("parent", None)
    key = json.dumps(shape, sort_keys=True)
    if key not in cache:
        source = scratch/"piece.json"
        source.write_text(json.dumps(dict(format="dirtytools.asset/1", id="piece", parts=[shape])), encoding="utf8")
        run = subprocess.run([tool, "export", source, scratch], capture_output=True, text=True)
        if run.returncode:
            raise ValueError(f"{part['id']}: {run.stderr.strip()}")
        data = (scratch/"piece.mesh").read_bytes()
        magic, version, nn, np, nv, ni = HEADER.unpack_from(data)
        start = HEADER.size + NODE.size + PRIMITIVE.size
        split = start + nv*VERTEX.size
        if (magic, version, nn, np) != (b"DIGM", 2, 1, 1) or len(data) != split + ni*4:
            raise ValueError("Unsupported AssetTool mesh compiler layout.")
        boxes = None
        if shape["shape"] in ("bent_plate", "tube_bend", "profile_plate"):
            # Curved size fields are not bounding dimensions. Keep the compiler's
            # local facet boxes (or the author's explicit replacement list).
            facets = scratch/"piece.collision.json"
            if not facets.is_file():
                raise ValueError(
                    f"{part['id']}: AssetTool emitted no facet collision boxes; "
                    "rebuild it with python build.py or pass a current --asset-tool.")
            boxes = json.loads(facets.read_text(encoding="utf8"))
        cache[key] = (data[start:split], data[split:], boxes)
    return cache[key]


def collision_specs(part, q, boxes):
    if boxes is None or "collision_proxy" in part:
        proxy = part.get("collision_proxy", {})
        if boxes is not None and "size" not in proxy:
            raise ValueError(f"{part['id']}: curved collision_proxy requires an explicit size.")
        size = proxy.get("size", part["size"])
        offset = proxy.get("offset", ZERO)
        if set(proxy)-{"size","offset"} or len(size)!=3 or len(offset)!=3:
            raise ValueError(f"{part['id']}: collision_proxy expects three local size and offset coordinates.")
        yield size, offset, part["rotation"]
        return

    try:
        from mechanical import frames
    except ImportError:  # CLI adds the mechanical directory itself to sys.path
        import frames
    for box in boxes:
        world = unit(multiply(q, box["rot"]))
        columns = [rotate(world, axis) for axis in frames.IDENTITY]
        yield [2*h for h in box["half"]], box["center"], frames.angles(tuple(zip(*columns)))


def assign_names(parts, bodies, sockets):
    # Prefer existing geometry names for runtime animations. Resolve collisions across ID namespaces.
    taken = set(parts)
    def allocate(key, kind):
        if key not in taken:
            taken.add(key)
            return key
        salt = 0
        while True:
            tag = sha256(f"{kind}:{key}:{salt}".encode()).hexdigest()[:8]
            name = key[:22] + "_" + tag
            if name not in taken:
                taken.add(name)
                return name
            salt += 1
    return ({key: allocate(key, "body") for key in sorted(bodies)},
            {key: allocate(key, "socket") for key in sorted(sockets)})


def compile_rig(resolved, tool, scratch):
    errors = [d["message"] for d in resolved["diagnostics"] if d["severity"] == "error"]
    if errors:
        raise ValueError("; ".join(errors))
    parts = ordered(resolved["asset"]["parts"], "part")
    bodies = ordered(resolved["bodies"], "body")
    sockets = ordered(resolved["sockets"], "socket")
    owners = {b["part"]: b["body"] for b in resolved["bindings"]}
    if len(owners) != len(resolved["bindings"]) or set(owners) != set(parts) or not set(owners.values()) <= bodies.keys():
        raise ValueError("Each part must be bound once to an exported body.")
    if not parts or len(parts) > 768:
        raise ValueError("A native vehicle must have 1 to 768 geometry parts.")
    names, markers = assign_names(parts, bodies, sockets)
    worlds = {}
    nodes = []
    node_indices = {}
    node_data = bytearray()
    def node(name, parent, pos, quat):
        if name in worlds:
            raise ValueError("Duplicate node: " + name)
        if parent is None:
            xyz, rot, idx = pos, quat, -1
        else:
            parent_pos, parent_q = worlds[parent]
            q = inverse(parent_q)
            xyz, rot, idx = rotate(q, diff(pos, parent_pos)), multiply(q, quat), node_indices[parent]
        node_indices[name] = len(nodes)
        nodes.append(dict(id=name, parent=parent))
        worlds[name] = pos, quat
        node_data.extend(NODE.pack(name.encode("ascii"), idx, *xyz, *unit(rot)))

    native_body = {}
    moving = {j["child"] for j in resolved["joints"] if j["kind"] in ("hinge","slider","slide")}
    def body_node(key, chain=()):
        if key in native_body:
            return
        if key in chain:
            raise ValueError("Cycle in rigid body hierarchy at " + key)
        parent = bodies[key].get("parent")
        # Native rigid bodies share the vehicle rest datum. Fixed groups attach inside their nearest rigid body.
        if parent is not None:
            body_node(parent, (*chain,key))
        fixed = parent is not None and key not in moving
        node(names[key], names[parent] if fixed else None, ZERO, IDENTITY)
        native_body[key] = native_body[parent] if fixed else key
    for key in bodies:
        body_node(key)
    for key, s in sorted(sockets.items()):
        node(markers[key], names[s["body"]], s["world"], aim_z(s["world_axis"]))
    targets = {}
    parents = {}
    for joint in resolved["joints"]:
        if joint["kind"] != "cylinder":
            continue
        base, tip = sockets[joint["base"]], sockets[joint["rod"]]
        if native_body[base["body"]] == native_body[tip["body"]]:
            raise ValueError(f"{joint['id']}: native cylinder halves must be mounted to different physical bodies.")
        aim = aim_z(diff(tip["world"], base["world"]))
        for key, mount, extras in [(joint["tube"], base, "tube_parts"), (joint["piston"], tip, "piston_parts")]:
            if key in targets or key not in parts or owners[key] != mount["body"]:
                raise ValueError(f"Invalid cylinder binding for {key}")
            targets[key] = mount["world"], aim
            for extra in joint.get(extras, []):
                if extra != key:
                    if extra not in parts or extra in parents or owners[extra] != mount["body"]:
                        raise ValueError(f"Invalid cylinder accessory: {extra}")
                    parents[extra] = key

    for key in sorted(parts.keys() - parents.keys()):
        p = parts[key]
        pos, quat = targets.get(key, (p["position"], orientation(p["rotation"])))
        node(key, names[owners[key]], pos, quat)

    groups = defaultdict(list)
    adjustments = []
    cache = {}
    prims = bytearray()
    vertices = bytearray()
    indices = bytearray()
    part_info = {}
    ranges = {}
    for key in sorted(parts, key=lambda k: (parents.get(k, k), k)):
        p = parts[key]
        group = parents.get(key,key)
        raw, ix, local_boxes = compile_part(p, tool, scratch, cache)
        first = len(vertices)//VERTEX.size
        count = len(raw)//VERTEX.size
        span = ranges.setdefault(group, [len(indices)//4, 0, first])
        span[1] += len(ix)//4
        vertex_offset = first - span[2]
        if vertex_offset:
            for (index,) in struct.iter_unpack("<I",ix):
                indices.extend(struct.pack("<I", vertex_offset+index))
        else:
            indices.extend(ix)
        q = orientation(p["rotation"])
        pos, basis = worlds[group]
        # The native cylinder parser requires each half to be a leaf, including its gland and eye geometry.
        if group not in targets:
            vertices.extend(raw)
        else:
            offset = rotate(inverse(basis), diff(p["position"], pos))
            rot = multiply(inverse(basis), q)
            for row in VERTEX.iter_unpack(raw):
                point = add(rotate(rot, row[:3]), offset)
                normal = rotate(rot, row[3:6])
                vertices.extend(VERTEX.pack(*point, *normal, *row[6:]))
        part_info[key] = dict(node=group, body=owners[key], first_vertex=first, vertex_count=count)
        if not p.get("collision", True):
            continue
        for requested, offset, rotation in collision_specs(p, q, local_boxes):
            if any(not math.isfinite(n) for n in (*offset,*requested)) or any(n<=0 or n>40 for n in requested):
                raise ValueError(f"{key}: native collision proxy full extents must lie in (0,40] m.")
            size = [max(.02, n) for n in requested]
            box = dict(at=add(p["position"],rotate(q,offset)), half=[extent/2 for extent in size], rot_deg=rotation)
            if list(requested)!=size:
                adjustments.append(dict(part=key, requested_size=requested, native_size=size, local_offset=offset))
            groups[owners[key]].append(dict(part=key, **box))
    if len(indices)//12 > 32768:
        raise ValueError("Vehicle exceeds the AssetStudio 32,768-triangle budget.")
    for group, span in ranges.items():
        prims.extend(PRIMITIVE.pack(node_indices[group], 10, *span))
    mesh = HEADER.pack(b"DIGM", 2, len(nodes), len(ranges), len(vertices)//VERTEX.size, len(indices)//4)
    mesh += node_data + prims + vertices + indices
    manifest = dict(format="assetstudio.native-bindings/1", asset=resolved["asset"]["id"], nodes=nodes, parts=part_info,
                    bodies={key: dict(bodies[key], node=names[key], native_body=native_body[key], colliders=groups[key]) for key in native_body},
                    sockets={key: dict(s, node=markers[key]) for key,s in sockets.items()},
                    joints=resolved["joints"], metrics=resolved["metrics"], diagnostics=list(resolved["diagnostics"]))
    manifest["collider_adjustments"] = adjustments
    if adjustments:
        manifest["diagnostics"].append(dict(severity="warning",
            message=f"{len(adjustments)} thin collision proxies expanded to the native 20 mm full extent. Inspect bores and moving clearances; split a proxy or author collision_proxy to protect a working face."))
    # Carrier lever names and ram keywords are reserved in vehicle definitions.
    # Namespace every generated axis, including future built-in lever names.
    controls = sorted({j["control"] for j in resolved["joints"] if "control" in j})
    mapped = {key:"axis_"+key for key in controls if len(key)<=26}
    used = set(mapped.values())
    for key in controls:
        if key in mapped:
            continue
        salt = 0
        while True:
            tag = sha256(f"{key}:{salt}".encode()).hexdigest()[:8]
            native = f"axis_{key[:17]}_{tag}"
            if native not in used:
                break
            salt += 1
        mapped[key] = native
        used.add(native)
    manifest["controls"] = mapped
    manifest["chain_anchors"] = []
    identifiers = set()
    for anchor in resolved.get("chain_anchors", []):
        key, socket_id, side = anchor["id"], anchor["socket"], anchor["side"]
        if key in identifiers or socket_id not in sockets or side not in ("front","rear","left","right"):
            raise ValueError(f"{key}: invalid or duplicate chain anchor or missing recovery socket.")
        identifiers.add(key)
        socket = sockets[socket_id]
        # Native bodies and their collision points share the vehicle's rest datum.
        record = dict(id=key, socket=socket_id, body=native_body[socket["body"]], side=side, at=socket["world"])
        if "face" in anchor:
            face=anchor["face"]
            if len(face)!=3:raise ValueError(f"{key}: recovery face must be a local XYZ direction.")
            basis=orientation(socket["world_rotation"]) if "world_rotation" in socket else multiply(
                orientation(bodies[socket["body"]]["world_rotation"]),orientation(socket.get("rotation",ZERO)))
            record["face"] = rotate(basis,unit(face))
        manifest["chain_anchors"].append(record)
    return mesh, manifest


def vehicle_fragment(manifest):
    rows = ["# Format-1 vehicle fragment. Calibrate masses and attach vehicle-specific equipment before spawning."]
    def table(section, values):
        rows.extend(["", section])
        rows.extend(key+" = "+toml(value) for key, value in values.items())
    table("[mesh]", {"file": "machine.mesh"})
    for name, body in manifest["bodies"].items():
        if body["native_body"] != name:
            continue
        members = [b for b in manifest["bodies"].values() if b["native_body"]==name]
        values = dict(name=name, mesh=body["node"])
        if all("mass" in member for member in members):
            total = sum(member["mass"] for member in members)
            if any(not math.isfinite(member["mass"]) or member["mass"]<0 for member in members):
                raise ValueError(f"{name}: invalid body mass.")
            if not 5<=total<=100000:
                raise ValueError(f"{name}: combined mass {total:g} kg is outside the native 5..100000 kg physical body range.")
            values["mass"] = total
            weighted = [0.,0.,0.]
            for member in members:
                center = member.get("center", member.get("center_of_mass", ZERO))
                world = add(member["world"], rotate(orientation(member["world_rotation"]), center))
                weighted = add(weighted, [member["mass"]*v for v in world])
            values["center_of_mass"] = [v/total for v in weighted]
        boxes = [box for member in members for box in member["colliders"]]
        if len(boxes)>32:
            raise ValueError(f"{name}: {len(boxes)} collision boxes exceed the native 32-box rigid-body limit. "
                             "Disable collision on decorative members or replace groups with explicit structural proxies.")
        if boxes:
            values["box"] = [{k: box[k] for k in ("at","half","rot_deg")} for box in boxes]
        table("[[body]]", values)
    for joint in manifest["joints"]:
        kind = joint["kind"]
        if kind == "cylinder":
            table("[[cylinder]]", dict(barrel=joint["tube"], rod=joint["piston"]))
        elif kind in ("hinge", "slide", "slider"):
            child = manifest["bodies"][joint["child"]]
            axis = rotate(orientation(child["world_rotation"]), joint["axis"])
            hinge = kind == "hinge"
            values = dict(name=joint["id"], kind="hinge" if hinge else "slider",
                          parent=manifest["bodies"][joint["parent"]]["native_body"], child=child["native_body"], axis=axis)
            if hinge:
                values["at"] = child["world"]
            suffix = "_deg" if hinge else ""
            offset = joint.get("value", joint["min"])
            values["min"+suffix] = joint["min"] - offset
            values["max"+suffix] = joint["max"] - offset
            table("[[joint]]", values)
            if "ram" in joint:
                ram = joint["ram"]
                actuator = {"lever": ram.get("lever", "script")}
                for field in ("rate_deg", "torque") if hinge else ("rate", "force"):
                    if not isinstance(ram.get(field), (int, float)) or not 0 < ram[field] < math.inf:
                        raise ValueError(f"{joint['id']}: calibrate {field} in joint.ram.")
                    actuator[field] = ram[field]
                table("[joint.ram]", actuator)
    for anchor in manifest["chain_anchors"]:
        table("[[recovery]]", {key:anchor[key] for key in ("body","side","at","face") if key in anchor})
    for control, native in sorted(manifest["controls"].items()):
        table("[[control]]", dict(id=native, name=control.replace("_", " ").title(), kind="axis"))
    return "\n".join(rows) + "\n"


@contextmanager
def export_lock(directory):
    # Lock the destination itself on POSIX and its canonical path on Windows, including across exporter processes.
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateMutexW.argtypes = [ctypes.c_void_p,wintypes.BOOL,wintypes.LPCWSTR]
        kernel.CreateMutexW.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE,wintypes.DWORD]
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.ReleaseMutex.argtypes = kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        key = sha256(os.path.normcase(str(directory.resolve())).encode()).hexdigest()
        lock = kernel.CreateMutexW(None, False, "Local\\AssetStudioExport_"+key)
        if not lock:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if kernel.WaitForSingleObject(lock, 10000) not in (0, 0x80):
                raise OSError("A concurrent export is holding the output directory.")
            try:
                yield
            finally:
                kernel.ReleaseMutex(lock)
        finally:
            kernel.CloseHandle(lock)
    else:
        import fcntl
        fd = os.open(directory, os.O_RDONLY)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)


def publish(output, payloads, asset):
    # The caller holds export_lock throughout ownership checks, replacement and recovery.
    targets = [output/name for name in payloads]
    if any(p.is_symlink() or (p.exists() and not p.is_file()) for p in targets):
        raise ValueError("Export targets must be regular files.")
    if any(p.exists() for p in targets):
        path = output/"bindings.json"
        old = json.loads(path.read_text(encoding="utf8")) if path.exists() else {}
        if old.get("format") != "assetstudio.native-bindings/1" or old.get("asset") != asset:
            raise ValueError(f"Choose a separate export directory; {output} contains other outputs.")
    with tempfile.TemporaryDirectory(dir=output, prefix=".rig-") as temp:
        staged = Path(temp)
        for name, data in payloads.items():
            (staged/name).write_bytes(data)
        previous = []
        installed = []
        try:
            for target in targets:
                if target.exists():
                    prior = staged/(target.name+".previous")
                    target.replace(prior)
                    previous.append((prior, target))
                (staged/target.name).replace(target)
                installed.append(target)
        except OSError:
            for target in reversed(installed):
                target.unlink()
            for prior, target in reversed(previous):
                prior.replace(target)
            raise


def runtime_script(manifest):
    lines = ["-- AssetStudio pose controls. A normalized input of 0 selects the low stop, 1 the high stop.",
             "local function drivePose(joint, axis)",
             "    local lo, hi = machine.joint_range(joint)",
             "    local span = hi - lo",
             "    if span <= 0 then return end",
             "    local target = lo + math.clamp(machine.lever(axis), 0, 1) * span",
             "    local error = (target - machine.joint(joint)) / span",
             "    machine.ram(joint, math.abs(error) < 0.0001 and 0 or math.clamp(error * 8, -1, 1))",
             "end", "", "function step(dt)"]
    active = False
    for joint in manifest["joints"]:
        if "ram" in joint and joint["ram"].get("lever", "script") == "script":
            lines.append(f'    drivePose("{joint["id"]}", "{manifest["controls"][joint["control"]]}")')
            active = True
    return ("\n".join(lines+["end",""]) if active else "-- No script-driven assembly joints.\n"), active


def export_resolved(resolved, output_dir, asset_tool=None, chassis=None):
    with tempfile.TemporaryDirectory(prefix="asset-rig-") as temp:
        mesh, manifest = compile_rig(resolved, find_tool(asset_tool), Path(temp))
    for key, member in manifest["bodies"].items():
        if "mass" not in member:
            manifest["diagnostics"].append(dict(severity="warning",instance=key,message="Calibrate body mass before spawning this mechanism."))
    top = Path(chassis).read_text(encoding="utf-8-sig") if chassis else ""
    config = tomllib.loads(top)
    overlap = set(config) & {"mesh", "joint", "cylinder", "body"}
    if overlap:
        raise ValueError("Chassis duplicates assembly tables: " + ", ".join(sorted(overlap)))
    existing_eyes = config.get("recovery",[])
    if not isinstance(existing_eyes,list):
        raise ValueError("Chassis recovery points must be written as [[recovery]] tables.")
    count=len(existing_eyes)+len(manifest["chain_anchors"])
    if count>16:
        raise ValueError(f"{count} recovery eyes exceed the native 16-point vehicle limit (including chassis eyes).")
    for index,anchor in enumerate(manifest["chain_anchors"],len(existing_eyes)+1):
        anchor["recovery_index"] = index
    control_ids = set(manifest["controls"].values())
    if any(control["id"] in control_ids for control in config.get("control", [])):
        raise ValueError("Chassis duplicates an assembly control.")
    script, active = runtime_script(manifest)
    output = top + "\n" + vehicle_fragment(manifest)
    if active and "script" not in config:
        output += '\n[script]\nfile = "machine.luau"\n'
    if active and "script" in config:
        manifest["diagnostics"].append(dict(severity="warning",message="Integrate the generated pose controls into the chassis step callback."))
    tomllib.loads(output)
    payloads = {"machine.mesh": mesh, "machine.toml": output.encode("utf8"), "machine.luau": script.encode("utf8")}
    manifest["files"] = {name:sha256(data).hexdigest() for name,data in payloads.items()}
    payloads["bindings.json"] = (json.dumps(manifest, indent=2, allow_nan=False) + "\n").encode("utf8")
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    with export_lock(directory):
        publish(directory, payloads, manifest["asset"])
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assembly", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--asset-tool", type=Path)
    parser.add_argument("--chassis", type=Path, help="Calibrated format-1 vehicle tables to combine with the mechanical assembly")
    args = parser.parse_args()
    try:
        sys.path.insert(0, str(HERE.parent/"mechanical"))
        import assembly
        document = json.loads(args.assembly.read_text(encoding="utf-8-sig"))
        resolved = assembly.resolve(document)
        manifest = export_resolved(resolved, args.output, args.asset_tool, args.chassis)
        print(f"Exported {len(manifest['nodes'])} native nodes and {len(manifest['parts'])} geometry parts to {args.output}")
    except (ValueError, KeyError, OSError, ImportError) as exc:
        parser.exit(1, f"Native export failed: {exc}\n")


if __name__ == "__main__":
    main()


