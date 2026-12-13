# The geometry editor

`AssetStudio.exe` is a single window: a viewport on the left and the part inspector on the right. Work in metres with X across, Y up and +Z forward. A document with `"drive": "trax"`, and the historical `trax_blade` and `trax_bucket` files, also shows **Start Trax test drive**. Other machines do not.

## Before you start

From a built source checkout, run `python build.py` and open `release\AssetStudio.exe`. From the extracted desktop kit, `AssetStudio.exe` sits beside `mechanical`, `native` and `docs`. Keep those folders where they are; the image draft script and the assembly tools look for them relative to the executable.

The editor opens empty. **Open** `examples/yard_dozer.asset.json` to see a finished 48-part machine, then **Save As** your own copy. `AssetTool.exe new model.asset.json` creates the minimal starting document if you prefer to begin empty.

## Toolbar

| Control | What it does |
| --- | --- |
| **New** | Starts an empty document, discarding unsaved edits after confirmation. |
| **Open** | Loads an editable `dirtytools.asset/1` JSON file. |
| **Save** | Writes back to the current path. |
| **Save As** | Writes a copy; use this to fork an example. |
| **Undo** / **Redo** | Step through document edits. A new edit clears the redo chain. |
| **Reload** | Re-reads the file from disk, discarding local edits after confirmation. |
| **Watch file** | Applies valid external edits while the editor stays open. Invalid edits keep the last valid geometry; a conflicting local document reports it. |
| **Open live inbox** / **Publish to game preview** | Move a validated document to and from the optional in-game preview. File watching applies accepted changes about every 0.75 s. |

## View controls

| Control | What it does |
| --- | --- |
| **Fit view** | Frames the assembled bounds. The first thing to press after opening a file. |
| **Wireframe** | Draws edges only, so you can see inside a shelled body and check for geometry crossing a surface. |
| **Collision boxes** | Draws the boxes that will export, exactly as the checker sees them. |
| **Front**, **Side**, **Top**, **Three-quarter** | Camera presets. These are angles in perspective, not an orthographic projection; the editor has no ortho camera, so a preset is a consistent viewpoint rather than a plan view. |

Gestures: right-drag orbits, the wheel zooms, middle-drag pans. Click a part to select it, shift-drag to move it in the current view plane.

## The part inspector

| Field | Notes |
| --- | --- |
| **Part** | Selects the active part from the list. The same list is the hierarchy; a part's parent shows in the **Parent** field. |
| **Add box** | Adds a part with the default box shape. |
| **Add profile plate** | Adds an editable flat outline with a rounded corner. |
| **Add bent plate** | Adds a curved panel (`bent_plate`) with a 90° arc. |
| **Add tube bend** | Adds a pipe elbow (`tube_bend`) with collision off. |
| **Duplicate** | Copies the selected part, its transform, material and collision settings under a new generated ID. |
| **Delete part** | Removes the selected part. Its children keep their own parent references and must be re-parented. |
| **Asset ID** | The internal name, also used for the exported filenames. |
| **Part ID** | Rename here. Lowercase ASCII letters, digits and underscores, up to 31 characters. Renaming also updates the children that pointed at the old ID. |
| **Shape** | `box`, `wedge`, `cylinder`, `profile_plate`, `bent_plate`, `tube_bend` or `mesh`. Curved shapes also expose **Arc degrees** and segment controls. |
| **Material** | One of the palette entries: industrial yellow, graphite, track steel, rubber, blue glass, cab navy, timber, worn edge, feeder green, primer red. |
| **Parent** | The owning part, or `(root)`. A part's size affects its own geometry only; children inherit position and rotation. |
| **position**, **rotation**, **size** | Centre in parent space, XYZ degrees applied X then Y then Z, and full dimensions before rotation. A bent plate has separate chord, height and thickness controls. A tube bend has diameter and centreline radius controls. |
| **Collision** | Enables the part's box or fitted box list. Turn it off for trim, glass and hardware that should never block anything. |
| **Mesh and document source** | Opens the mesh editor and the raw JSON panel described below. |
| **Export DIGM mesh + collision** | Writes the mesh and the collision sidecar. The command-line equivalent is `AssetTool.exe export`. |
| **Open reference image** | Displays a local PNG, JPEG or WebP beside the model. Reference thumbnails are session-local and are not embedded in the asset. |

Shape notes: a wedge's high edge sits at −Z and slopes toward +Z; a cylinder's shaft runs along local Y; a bent plate arcs about Y with its concave face toward +Z; a tube bend sweeps in the YZ plane; a mesh's vertices live in the unit cube and are scaled by size.

## Edit a plate outline

1. Choose **Add profile plate**, change a box's **Shape** to `profile_plate`, or choose **Edit outline** on an existing bent plate.
2. Drag a corner in the unwrapped XY drawing or select its number under **Point** and edit **Point XY**. The highlighted edge starts at that point. **Split edge** inserts a midpoint, including on a curve. **Remove point** joins the neighbours.
3. Enable **Curve to next point** and drag the red handle or edit **Control XY**. The handle pulls the edge toward it. Disable the checkbox to restore a straight edge. The last edge returns to the first corner automatically.
4. Set the physical dimensions in metres. The drawing is scaled to fit, so changing the outermost point can shift the other corners relative to the centre. **Bend plate** wraps the panel around Y without changing its outline. **Curve steps** controls edge detail separately from **Arc segments**.
5. Inspect **Collision boxes**. Notches split the boxes, but slanted edges are approximated by steps. Width slices and curve detail cost boxes; check the 32-box body budget. Use explicit boxes for critical clearances. Keep a single perimeter without holes or crossings.

## Mesh and document source

The mesh editor appears for `mesh` parts and edits them in place:

- vertex coordinate fields for the selected vertex,
- **Add vertex** and **Add face**,
- **Flip winding** for a face whose normal points the wrong way,
- **Delete face**.

Triangles are zero-based and must be counterclockwise seen from outside. The compiler creates flat normals, so a smooth surface needs more faces rather than a smoothing flag.

The same panel shows the entire document as JSON. **Apply JSON** validates and loads an edit, **Reset text** restores the panel from the live document. It is the fastest way to set `collision_boxes`, check a part list, or paste a draft from another tool.

## A short first pass

1. **Open** the yard dozer and **Fit view**.
2. **Save As** `my_machine.asset.json`.
3. Select `blade` and turn on **Wireframe** and **Collision boxes**. Note that the box is one clean volume, not a hull.
4. Add a part with **Add box**, rename it, set a material and parent it to `chassis`.
5. **Export DIGM mesh + collision** into a folder of its own, then run `AssetTool.exe check` on the JSON before you go further.

Headless capture uses the same editor: `AssetStudio.exe --render FILE preview.bmp VIEW` writes one frame. `catalog`, `catalog-rear` and `catalog-overhead` fit the assembled bounds. `front`, `rear`, `side` and `plan` are fixed orthographic directions, and `collision` draws the boxes on the catalog frame. Without a view name the camera frames the assembled bounds. `--watch-pose FILE` follows an external rig preview without adding animation frames to the edit history.
