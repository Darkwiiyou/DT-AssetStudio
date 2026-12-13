# Authoring Dirt Town assets

Return a single JSON object in the `dirtytools.asset/1` format. Follow the [schema](asset.schema.json) and read [the reference model](examples/yard_dozer.asset.json) for a complete machine-shaped document: 48 named parts, a 5.10 m blade, box and cylinder geometry and ten collision boxes. Run `AssetTool.exe new model.json` to create a minimal project. IDs must be unique within a project and contain 1–31 lowercase ASCII letters, digits or underscores. List parents before children.

This file is the field contract. For the order to model in, editor controls, collision fitting and moving parts, read [the modeling guides](docs/README.md).

Use metres. X is lateral, Y is up, and +Z is forward. Position is the centre in the parent coordinate system. Rotation is in degrees around X, then Y, then Z. Size sets the part's full dimensions before rotation except for the two bends below. Children inherit the parent position and rotation. Parent size affects its own geometry only. A cylinder's shaft runs along Y. A wedge has its high edge at negative Z and slopes toward positive Z. A mesh uses vertices inside the unit cube from -0.5 to +0.5 and zero-based counterclockwise triangle indices viewed from outside. The compiler creates flat normals.

For [irregular panels](examples/profile_plates.asset.json), use `shape: "profile_plate"` rather than filling a notch with a box. Supply `size: [width, height, thickness]` and an `outline` in the unwrapped XY plane. A point `[x,y]` starts a straight edge. `[x,y,cx,cy]` starts a quadratic Bézier edge, pulled toward control `(cx,cy)` and ending at the **next** point. Example: `"outline": [[0,0],[10,0],[10,5,10,8],[7,8],[0,5]]`. The last point connects to the first. Use 3–64 points around a single perimeter in either direction, with no repeated closing point, crossings, touching edges or enclosed holes. Concave notches are supported.

Outline coordinates are proportions, not metres: the sampled bounds fit the specified width and height. For a drawing in millimetres, keep the original XY numbers and give `size` in metres. `curve_steps` (2–32, default 6) divides each quadratic edge; use at most 512 sampled points. `arc_deg` omitted or 0 leaves a flat plate. Set it to 5–180 to wrap the outline like a `bent_plate`, with width now the mid-surface chord. An existing `bent_plate` can also take an `outline` directly. `segments` (3–64, default 8) sets regular width divisions in addition to the outline samples. No vertices or triangle indices are needed.

For [curved parts](examples/curved_structures.asset.json), `arc_deg` is 5–180° (default 90°) and `segments` is an integer from 3 to 64. The origin is the centre of the tessellated local bounds. Both shapes have closed ends.

- `bent_plate`: `size` is `[chord, height, thickness]`. The chord connects the mid-surface endpoints. The plate bends around Y, opening toward +Z. Half the thickness must be less than `chord / (2 sin(arc_deg / 2))` using degrees. `segments` counts arc facets (default 8).
- `tube_bend`: `size` is `[diameter, bend_radius, diameter]`. The editor repeats the first diameter in the last field. The circular centreline lies in YZ and its radius must exceed half the diameter. `segments` counts sides around the tube (default 12); the arc has `max(4, floor(segments / 2))` spans.

For a reference photo, establish a known dimension first, such as blade width or wheel diameter. Use a second view when available. Block out the body, running gear and silhouette before details. Use symmetric parts where the references show symmetry. Treat hidden dimensions as estimates; put those estimates in an optional notes string. Do not claim mechanical accuracy from one photo.

For the Dirt Town look, use broad panels and faceted silhouettes, graphite trim, dark running gear, muted cab glass and exposed steel on cutting edges. The industrial yellow, rubber and graphite palette follows the proportions and colors in the stock dozer setup. Put detail selectively on the joints, wheel faces and material-contact surfaces. Decks and construction props can use timber and worn steel. Give primary bodies and working surfaces colliders; keep decorative trim, windows and bolts visual-only.

A colliding profile gets one oriented box per solid interval in each width slice. Other bends get one per arc span; ordinary parts get one box. To replace these defaults, set `collision_boxes` to a list of boxes with a local `center`, positive half-extents `half` in metres and an optional unit XYZW quaternion `rot`. The boxes follow the part and its parents. Update explicit boxes when resizing geometry. Set `collision` to `false` to disable every box on the part. Keep bucket mouths, bores and other working gaps open.

A project supports 768 parts and 32,768 triangles. Geometry export bakes all transforms into one static DIGM v2 mesh with a JSON collision sidecar. Keep the editable source. For joints, controls and separate rigid bodies, use [mechanical assemblies](mechanical/README.md) and [native export](native/README.md).

For an external rig preview, start the desktop editor with `--watch-pose PROJECT.json`. It frames the initial pose and follows file updates without adding animation frames to the edit history. Ordinary authoring sessions retain their usual undo and external-edit behavior.

Run `AssetTool.exe check FILE` before publishing. For each colliding part and each box, the `fit` report gives `under` (fraction of posed vertices missed), `over` (greatest distance from a box corner to the nearest posed vertex in metres), `volume` (box volume divided by the posed vertex bounds volume) and a GOOD, ROUGH or BAD verdict. Inspect and correct poor fits. The `box_budget` field compares the static total to the 32-box limit for one rigid body. Exceeding it adds `warnings`.

Use `AssetStudio.exe --render FILE preview.bmp` to inspect the silhouette, scale and proportions after an edit. If a compatible live preview is available, `AssetTool.exe live FILE` writes the validated source to `%LOCALAPPDATA%\DirtyTools\asset-live.json`. This does not install a vehicle.

For repeatable full-asset inspection, append `catalog`, `catalog-rear` or `catalog-overhead` after the bitmap path. These views fit the assembled bounds. Use the same preset and pose for a before-and-after comparison.

The desktop editor can inspect coupled assets together. Set `inspection_scene` to true in the assembled document and give its parts unique IDs. The desktop limit for these scenes is 1,536 parts and 65,536 triangles. Edit or export the individual vehicle files for integration. Each vehicle retains its own origin, hierarchy and normal budget.
