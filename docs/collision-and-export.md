# Collision and export

A model that draws is not a model that works. Two questions decide whether geometry reaches a vehicle: do the collision boxes describe the part honestly, and does the export carry the names the vehicle definition expects?

## Automatic and fitted boxes

Most colliding parts get one oriented box. A `bent_plate` gets one per arc facet, and a `tube_bend` gets one per span between adjacent rings. These boxes follow the part and its parents and update with the curve. Check the inspector's box count before increasing detail: the default panel costs eight boxes and a colliding default elbow costs six.

For a plate with an `outline`, the compiler cuts across the width at regular divisions and at each sampled corner. Each solid interval gets its own box so a notch can remain open. The boxes approximate slopes and curved boundaries with steps. Inspect narrow gaps, particularly after native export expands thin boxes. Reduce **Curve steps** or **Width slices** to save boxes, or turn off collision for trim.

Set `collision_boxes` to replace all automatic boxes:

```json
{
  "id": "blade",
  "shape": "box",
  "size": [5.1, 1.28, 0.22],
  "collision_boxes": [
    { "center": [0, 0.2, 0], "half": [2.55, 0.44, 0.11] },
    { "center": [0, -0.36, 0.28], "half": [2.55, 0.1, 0.05], "rot": [0, 0.3826834, 0, 0.9238795] }
  ]
}
```

- `center` is in the part's local space, in metres.
- `half` is a positive half-extent, never a full size.
- `rot` is an optional unit XYZW quaternion.
- The boxes follow the part and its parents, and they do not rescale when the mesh is resized. Update them when you change dimensions.
- Omitted `collision` means true. `collision: false` disables every box on the part, including a fitted list. Set it on decorative parts before they consume the 32-box budget.

Rules that avoid most rework:

- Keep working gaps open. A bucket mouth, hopper throat, ring eye or drawbar slot needs separate surrounding boxes, not one box across the opening.
- Split the part rather than fight the box. Two plates with a gap between them are cheaper than a fitted list on one plate.
- Round and sloped parts still get boxes in this format. Accept a box that is slightly proud of a cylinder, or split the cylinder so each box is small.
- Boxes describe the load path. Blade, arms, chassis and running gear collide; mirrors, handrails and glass do not.

## Check the fit before exporting

```powershell
AssetTool.exe check model.asset.json
```

The report is JSON. For each colliding part, and again for each of its boxes:

| Field | Meaning | Good value |
| --- | --- | --- |
| `under` | Fraction of the part's posed vertices the boxes miss. | `0.0` |
| `over` | Greatest distance from a box corner to the nearest posed vertex, metres. | Near `0.0` |
| `volume` | Box volume divided by the posed vertices' bounding volume. | Near `1.0` for a solid axis-aligned box; an open bend normally has a smaller ratio. |
| `verdict` | `GOOD`, `ROUGH` or `BAD`. | `GOOD` |

`box_budget` is the fullest rigid body against the 32-box limit, and `warnings` appears only above it. A file whose parts name a `body` also gets `body_budgets`, so two bodies of 20 boxes do not warn just because the file holds 40. A static file with no `body` is still one body. Repair every ROUGH and BAD entry before publishing: a ROUGH box usually means a box is too big for the part, and a BAD one usually means the boxes are in the wrong space or the part should be split.

`check` also reports `parts`, `triangles` and `box_colliders`. Compare those against the project limits in [modeling.md](modeling.md).

```powershell
AssetTool.exe bounds model.asset.json
AssetTool.exe interference model.asset.json
```

`bounds` prints the world envelope and each part's posed `min`, `max` and `size` in metres. Read that instead of unpacking the mesh. `interference` lists pairs of colliding parts whose boxes interpenetrate, with `overlap_m` in metres. A pin in a bore, a weld, and a part seated on another all appear. The command still exits successfully so you can sort designed contact from a mistake. Parts with `collision: false` are left out.

## Export

```powershell
AssetTool.exe export model.asset.json .\build\model
```

The export bakes every assembled transform into one static DIGM version 2 root:

- `<id>.mesh` — the geometry.
- `<id>.collision.json` — the collision sidecar.

Each sidecar entry names the part and gives its `center`, half-extents and XYZW quaternion in metres. That sidecar is authoring metadata for a vehicle or prop adapter; it is not a vehicle. A new machine still needs its own definition, shop entry and save support.

Use one output folder per asset. Exports overwrite by asset ID, so two documents with the same ID in one folder will collide.

## Review the export as an image

```powershell
AssetStudio.exe --render model.asset.json preview.bmp
AssetStudio.exe --render model.asset.json preview.bmp catalog
```

`catalog`, `catalog-rear` and `catalog-overhead` fit the assembled bounds. `front`, `rear`, `side` and `plan` are fixed orthographic directions. `collision` is the catalog frame with the boxes drawn. The fitted top view is `catalog-overhead`. Use the same preset and the same pose for a before-and-after comparison, otherwise you are comparing cameras rather than geometry. A desktop preview establishes geometry and motion only.

## Live preview

`AssetTool.exe live model.asset.json` writes the validated document to `%LOCALAPPDATA%\DirtyTools\asset-live.json` for a compatible in-game preview. It is a preview file, not an installation, and it does not create a vehicle. The desktop buttons **Publish to game preview** and **Open live inbox** move the same document.

## Several assets in one scene

Set `inspection_scene` to true and give every part a unique ID. The desktop limit rises to 1,536 parts and 65,536 triangles. Use it to inspect a machine with its attachment or two vehicles at a common ground plane, then export the individual assets separately. Each keeps its own origin, hierarchy and triangle budget.

## From a mesh to a drivable machine

1. Group the exported boxes by the physical owner they belong to. The sidecar names the part, not the body.
2. Author the vehicle definition with those groups as `[[body]]` entries.
3. On a format-2 machine, set `hull = true` on the supporting chassis bodies that should use native soil contact, keep ground enabled on their shapes, and check articulated halves and steering carriers separately. Leave blades, buckets and other implements independent.
4. Export motion through [mechanical assemblies](../mechanical/README.md) and [native export](../native/README.md) rather than through the static asset.

The native exporter's own guidance — chassis ownership, thin-steel expansion, 32 boxes per body and per-assembly limits — is in [native/README.md](../native/README.md).

## Checklist

- [ ] `check` exits 0 with every verdict GOOD.
- [ ] `box_budget` is under the limit, or `warnings` is understood and accepted.
- [ ] Working openings are still open in the collision overlay.
- [ ] Decorative parts have collision disabled.
- [ ] The export folder contains one mesh and one sidecar for this asset.
- [ ] A review frame from a named preset shows the silhouette and scale you intended.
