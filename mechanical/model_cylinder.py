"""Use a pinned template inside an existing procedural AssetStudio model.

The containing machine places both mount sockets. The mechanism resolver still
owns the geometry, overlap checks, and rod stroke. The adapter preserves the
part IDs previously used by the native vehicle's animation and collision rig.
"""
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
from .assembly import indexed, read, resolve, parameters


class PinnedCylinder:
    def __init__(self, assembly_path, instance):
        doc = read(Path(assembly_path))
        source = indexed(doc["instances"])[instance]
        self.parameters = parameters(source)
        self.instance = dict(source, id="ram", mounts={"base": "mount_a", "rod": "mount_b"})
        sockets = indexed(doc["sockets"])
        base = sockets[source["mounts"]["base"]]
        rod = sockets[source["mounts"]["rod"]]
        self.base, self.rod = base["position"], rod["position"]
        self.rod_body = indexed(doc["bodies"])[rod["body"]]
        def pin_axis(socket):
            basis = Rotation.from_euler("xyz", socket.get("rotation", (0,0,0)), degrees=True)
            return basis.apply(socket.get("axis", (1,0,0)))
        self.base_axis, self.rod_axis = pin_axis(base), pin_axis(rod)

    def pins(self, mirror, place_base, place_rod):
        sign = -1 if mirror else 1
        def point(p):
            return (p[0]*sign, p[1], p[2])
        return place_base(point(self.base)), place_rod(point(self.rod))

    def append(self, model, name, a, b, barrel_parent, rod_parent, rod_rotation, mirror):
        # Locations have already been solved by the machine's multi-body linkage.
        # A pin axis is unoriented. Reversing the reflected vector keeps both
        # left and right pins facing the established +X direction at rest.
        reflection = np.array((1., -1., -1.)) if mirror else np.ones(3)
        base_axis = reflection*self.base_axis
        rod_axis = rod_rotation @ (reflection*self.rod_axis)
        src = dict(format="dirtytools.assembly/1", id="cylinder", bodies=[{"id":"frame"},{"id":"tool"}],
                   sockets=[dict(id="mount_a",body="frame",position=list(a),axis=list(base_axis)),
                            dict(id="mount_b",body="tool",position=list(b),axis=list(rod_axis))],
                   instances=[self.instance])
        result = resolve(src)
        if result["diagnostics"]:
            raise ValueError(name + ": " + ", ".join(d["message"] for d in result["diagnostics"]))

        # Dependent pieces follow their cylinder half in the existing per-body hierarchy.
        parts = indexed(result["asset"]["parts"])
        for suffix, local, parent in [
                ("tube", "tube", barrel_parent), ("piston", "piston", rod_parent),
                ("gland", "gland", name+"_tube"), ("base_eye", "base", name+"_tube"),
                ("base_pin", "base_pin", name+"_tube"), ("rod_eye", "eye", name+"_piston"),
                ("rod_pin", "eye_pin", name+"_piston")]:
            part = parts["ram_"+suffix]
            extras = {k:part[k] for k in ("segments","vertices","triangles") if k in part}
            if part["shape"] == "cylinder":
                extras.setdefault("segments", 12)  # AssetTool's default, explicit for the rig geometry checks.
            model.put(name+"_"+local, part["shape"], part["position"], part["size"], part["material"],
                      Rotation.from_euler("xyz",part["rotation"],degrees=True).as_matrix(), parent,
                      part["collision"], **extras)
        metrics = result["metrics"]["ram"]
        model.rams[name]=(metrics["distance"], metrics["overlap"],metrics["distance"]-self.parameters["rod_length"])
