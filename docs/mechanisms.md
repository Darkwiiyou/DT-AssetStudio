# Mechanisms

The geometry editor describes one pose. A machine that moves needs an assembly: rigid bodies, joints, named mounting sockets and controls, resolved by the same engine from the desktop editor and from `mechanical/assembly.py`.

The full mechanics reference is [mechanical/README.md](../mechanical/README.md). This guide covers when to leave the geometry editor and the order to do it in.

## Geometry or mechanism?

| Situation | Use |
| --- | --- |
| A prop, a static attachment, a model you only need to inspect | A `.asset.json` in the geometry editor. |
| A part that pivots or slides, or a machine with a working tool | A `.assembly.json`. |
| A finished pose you want to hand-edit | Resolve the assembly, then edit the resolved `.asset.json` as static geometry. |

The two are not alternatives. An assembly resolves to Asset Studio preview geometry plus body bindings, so the same mesh compiler, the same collision rules and the same `check` report apply. What the assembly adds is ownership: which body carries a socket, which body a pin belongs to.

## Source of truth

Keep the `.assembly.json`. It holds the constraints, control names, template revisions and overrides. The resolved `.asset.json` is a snapshot of one pose and cannot be swept, so it is for inspection and for hand-editing a freeform part — not for keeping the mechanism.

## First mechanism

```powershell
$tool = 'mechanical/assembly.py'
python $tool new lift.assembly.json --name "Test lift"
python $tool insert lift.assembly.json lift pinned-cylinder@1 --mount base=base_pin --mount rod=rod_pin --out lift.assembly.json
python $tool inspect lift.assembly.json
python $tool sweep lift.assembly.json --steps 21
```

`new` creates a frame and a sliding plate with two aligned pin sockets. `insert` mounts a catalog template between them. `inspect` prints the accepted parameters, current values, authored and generated sockets, and the bodies involved. `sweep` samples the control range. The same starter, with one `pinned-cylinder@1` already inserted, is [mechanical/examples/pinned-cylinder.assembly.json](../mechanical/examples/pinned-cylinder.assembly.json).

A sweep failure is a real result: it names the pose and the offending component. Short stroke, chamber bottoming, eye-to-gland interference and insufficient pin engagement are reported in millimetres. Fix the mount, the dimensions or the geometry, then sweep again — not just the failing pose, the whole range.

## Sockets decide ownership

Every joint and every template mount names two owners. A recovery eye on the chassis stays put; an eye on a folding D-ring follows the ring. Getting this wrong produces a part that moves with the wrong body, and no amount of dimension tuning fixes it.

- Put the socket on the body that physically carries the pin or the mounting face.
- Both sockets of a cylinder lie at the coupled pin centres and share the same local axis convention.
- A template can publish extra attachment sockets; the resolved socket ID combines the instance name and the port name.
- Socket order matters for chain anchors, because the game numbers recovery eyes from 1.

## Templates and families

The core templates are `pinned-cylinder@1`, `hitch@1`, `drum-carrier@1` and `hopper-conveyor@1`. Shipped families — access, articulation, glazing, plows, rigging and tracks — add the rest. Browse them in **Browse parts** or with:

```powershell
python mechanical/assembly.py catalog
python mechanical/assembly.py catalog --family Glazing --search windshield
```

Each entry carries a family, description, mount roles, parameter units and an example path relative to `mechanical`. **Open editable example** loads a working copy on its mounts. Copy it into your own project before editing; the kit examples are shared source.

A revision such as `pinned-cylinder@1` pins the geometry algorithm and its defaults. Use `overrides` for individual dimensions, `detach` for a local copy you intend to change structurally, and a new revision when a default or the mechanism itself changes.

## Clearances

Add a named clearance where two pieces must stay apart:

```json
"clearances": [{ "id": "tyre_gap", "parts": ["rear_tyre", "tongue_beam"], "margin": 0.025 }]
```

Clearances use oriented bounding boxes on the named pairs. For bends, this check includes the full arc depth and spans the opening, even when the exported collision boxes leave that opening clear. A sweep reports up to 25 failing poses with their diagnostics. They are not whole-vehicle collision detection, and they say nothing about a bore or an intentional weld.

## Calibrated benches

The templates ship with schematic dimensions. A calibrated pair for a real machine is in the mod workspace at `DirtyAsphalt/assemblies` — the DA-612 grade ram and the DTF-30 apron ram, both referencing `pinned-cylinder@1` with real pin centres and measured strokes. They are not part of this desktop kit.

Use them as the pattern: measure the two pin centres at both ends of travel, choose the closed length and stroke, then let the sweep prove the intermediate poses.

## Export and verify

```powershell
python mechanical/assembly.py inspect rig.assembly.json
python mechanical/assembly.py sweep rig.assembly.json --steps 11
python native/export.py rig.assembly.json .\build\rig
```

Only export after a clean sweep. [native/README.md](../native/README.md) covers the generated `machine.mesh`, `machine.toml`, `machine.luau` and `bindings.json`, chassis ownership and thin-steel collision proxies. `python tests/check_native.py` checks the exported bindings without a game installation.

Heights, volumes, axle segments and capacities are geometric quantities. Suspension load, vehicle braking and granular material flow need gameplay evidence, and a contact-segment recommendation does not install wheels.
