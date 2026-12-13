# Modeling a machine

A Dirt Town asset is a flat list of parts with a parent tree. Each part has one shape, one material, a transform and an optional collision box. Nothing is a mesh by default, so the same small vocabulary has to describe a dozer, a paver and a set of stairs.

The normative field list is [AUTHORING.md](../AUTHORING.md) and [asset.schema.json](../asset.schema.json). This guide is the order in which to use those fields. Read [the reference model](../examples/yard_dozer.asset.json) alongside it: 48 parts, 5.10 m blade, ten fitted boxes, no part larger than it needs to be.

## Units, axes and scale

- Metres everywhere: sizes, positions, collision extents, offsets.
- X is lateral, Y is up, +Z is forward. A vehicle faces +Z.
- Position is the centre of the part in the parent's coordinate system, not a corner.
- Rotation is in degrees, applied around X, then Y, then Z.
- Size is the part's full extent before rotation, never a half-extent. A `0.3` size is 30 cm across.
- The exchange uses one fixed axis convention. Do not model in the game's native basis and convert later; the native exporter handles that.

Choose a datum before adding detail: a ground plane at Y=0, a longitudinal centreline at X=0, and a front datum at the blade or bumper. Write those numbers down. Every later dimension is measured from them, and a wrong datum is the one error that survives every other fix.

## Start from one known dimension

A photograph has no scale. Take one dimension from a specification or a tape measure — blade width, wheel diameter, track gauge, bucket width — and derive the rest from the image.

1. Pick the dimension that constrains the most parts. For a dozer that is blade width, not cab height.
2. Measure the same part in both directions in the reference and check that the ratio matches the real ratio. A photo taken with a wide lens will not, and the error is worth knowing before it is baked into 40 parts.
3. Use a second view — side, front or rear — for the axis the first view hides, and note where the two views disagree.
4. Put every inferred dimension in a `notes` string so the next person can tell a measurement from a guess. Do not claim mechanical accuracy from one photograph.
5. For anything that has an official drawing, prefer the drawing. A related generation can explain a mechanism; it cannot supply a dimension.

## Block out before detailing

1. Body, running gear and silhouette first. Get the stance, track or tyre contact, cab position and which end does the work.
2. Use symmetric parts where the reference is symmetric, and mirror by position rather than by copying a wrong number.
3. Only then add the features that explain the machine: panel breaks, recesses, glazing, exposed cutting edges, the joints the operator looks at.
4. Spend geometry where the game's lighting will show it. Faceted silhouettes and broad panels read better at shop-thumbnail size than dense bolts.

The Dirt Town look is broad panels, graphite trim, dark running gear, muted cab glass and exposed steel on wear surfaces. Use colour to separate function — a yellow body with graphite running gear and a grey wear strip — not to decorate individual bolts.

| Material | RGB |
| --- | --- |
| `industrial_yellow` | 224, 158, 26 |
| `graphite` | 56, 61, 65 |
| `track_steel` | 77, 81, 82 |
| `rubber` | 40, 43, 42 |
| `glass_blue` | 94, 128, 139 |
| `cab_navy` | 34, 47, 69 |
| `timber` | 146, 106, 67 |
| `worn_edge` | 157, 158, 150 |
| `feeder_green` | 67, 113, 71 |
| `primer_red` | 145, 65, 49 |

## Choose a shape per part

| Shape | Use it for | Watch out for |
| --- | --- | --- |
| `box` | Panels, plates, beams, tyres without detail, most of the machine. | A box always fills its interior. Two parts are better than one box that bridges an opening. |
| `profile_plate` | [Notched brackets, arches and tapered guards](../examples/profile_plates.asset.json). Mix straight and curved edges, then leave the piece flat, bend it, crown the other direction, or lean the top edge. | One closed perimeter, no holes. `arc_deg` and `crown_deg` are separate bends. Check the fitted boxes along both. |
| `cylinder` | Pins, hubs, exhaust stacks, drums, pipe. The shaft runs along local Y. Rotate 90° about Z for a shaft along X, or 90° about X for a shaft along Z. | Flat ends are open to interpretation; cap them with a thin box if the end is visible. |
| `wedge` | Blade mouldboards, chute floors, dozer cutting edges, sloped hoods. The high edge is at −Z and it slopes toward +Z. | A wedge has no thickness unless the size gives it one. |
| `bent_plate` | Fenders, windshields, hood crowns, hopper or mouldboard skins. Size is chord, height, thickness; `arc_deg` bends about Y and `crown_deg` bends about X, both concave toward +Z. | Half the thickness must be smaller than each radius. A crown adds one box per height row. |
| `tube_bend` | Handrail elbows, exhaust bends, decorative hose runs. Size is tube diameter, bend radius, and the same diameter again. At identity the chord runs along Y and the bow is toward −Z. | The mesh uses the first diameter. A 90° rotation about X turns the chord onto Z. Bend radius must clear the tube. New editor parts default to `collision: false`. |
| `mesh` | Only what the primitives cannot express: a curved casting, a grille, a specific profile. | Vertices live inside the unit cube (−0.5 to +0.5) and are scaled by size. Triangles are zero-based and counterclockwise seen from outside. Normals are flat, so smooth shading is not available. |

Prefer `bent_plate` or `tube_bend` over a hand-built mesh when a constant-thickness panel or circular elbow is enough. An indexed mesh is cheap to get wrong and expensive to debug. Model it in the unit cube, check the winding on the faces the player sees, and keep the triangle count for the parts that carry the silhouette.

## Hierarchy and identifiers

- Each part ID is unique, 1–31 characters, lowercase ASCII letters, digits or underscores.
- List parents before children; a forward reference is an error.
- Children inherit the parent's position and rotation. A child's own size does not change when the parent is resized — a parent's size affects its own geometry only.
- Use the tree for assembly logic, not for shading. Cab on chassis, blade on arms, arms on chassis, cutting edge on blade. That order also tells the collision story.
- Keep IDs stable once a vehicle definition refers to them. The native exporter and binding manifest use these names.

## Colliders while you model

Curved parts use a chain of oriented boxes when collision is enabled. Other parts start with one oriented box that follows the part and its parents.

- A part that wraps an opening — bucket mouth, hopper throat, ring eye, grab — needs `collision_boxes` with several smaller boxes, or it needs to be split into parts.
- Omitted `collision` means true. Decorative trim, windows, mirrors, handrails and bolts should not collide, so set `collision` to false on those parts rather than authoring a box you do not want.
- Resize the boxes when you resize the mesh. A fitted box list does not rescale itself.
- Round and sloped parts still get box proxies in this format. A cylinder's collision is a box; accept that, or split it so the box is small enough to be honest.

Aim for boxes that describe the load path — blade, arms, chassis, running gear — and leave the rest visual. The full procedure and the `fit` report are in [collision-and-export.md](collision-and-export.md).

## Budgets

| Limit | Value | Where it bites |
| --- | --- | --- |
| Parts per project | 768 | A detailed machine lands well under this; a scene of several machines does not. |
| Triangles per project | 32,768 | Indexed meshes are the usual cause. A 500-triangle grille is fine; ten of them are not. |
| Boxes per rigid body | 32 | `check` reports `box_budget` for the fullest body. Without `body` fields the whole file is one body. With them, `body_budgets` is the per-body split native export enforces. |
| Parts in an inspection scene | 1,536 | Desktop-only coupled inspection, set by `inspection_scene`. |
| Triangles in an inspection scene | 65,536 | Same document. |

## What a static model does not give you

The geometry export bakes the assembled transforms into one static root with a collision sidecar. It has no engine, no suspension, no hinge, no animation and no shop entry. A part-based machine needs its own vehicle definition, and a moving machine needs an assembly. See [mechanisms.md](mechanisms.md) for the boundary between the two.
