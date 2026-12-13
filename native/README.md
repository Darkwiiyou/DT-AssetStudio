# Export a mechanical assembly

Run the exporter from the extracted kit folder or the `AssetStudio` directory in a source checkout. It requires Python 3.11+ and AssetTool. This example exports a fixed recovery eye and one on a folding D-ring.

```powershell
python native/export.py mechanical/examples/rigging-native-chain-anchor.assembly.json .\build\anchors
```

The exporter writes the default pose. Use a separate output directory per assembly. Add `--chassis path/to/chassis.toml` to include the name, seat, axles, hitch and powertrain of a format-1 vehicle. Use `--asset-tool PATH` to choose a compiler. The mod supplies the manifest, identity, referenced resources and registration.

The binding manifest maps every authored control to an `axis_`-prefixed native ID. For example, connect an authored `steer` channel by looking up `controls.steer`. The resulting native ID is `axis_steer`. Long names use a deterministic suffix to fit the game's 31-character field. A native body supports up to 32 collision boxes across all of its fixed child groups. Export reports the owning body and total if this limit is exceeded. Turn off collision on decorative pieces or author a smaller set of structural proxies that preserves moving clearances and openings.

| File | Use |
|---|---|
| `machine.mesh` | DIGM v2 body nodes, socket markers and native cylinder-half leaves with local geometry. |
| `machine.toml` | Native rigid bodies, oriented box colliders, hinge/slider limits, cylinder pairs, controls and calibrated actuators. Supplying a chassis includes its format-1 vehicle settings. |
| `machine.luau` | Position controller for calibrated script-driven joints. Each normalized input selects a travel position between 0 and 1. If the chassis supplies its own script, integrate the generated drivePose calls into that script's step callback. |
| `bindings.json` | Source part to native node and vertex range, body ownership, pin/socket transforms, joint records, control IDs, template metrics and file hashes. |

Lengths are in metres. Author rotations are X then Y then Z in degrees. DIGM nodes store parent-local XYZW quaternions. Rigid bodies use the vehicle rest datum. Fixed child groups share their parent's physics body. Supply the mass in kg and optional body-local center of mass as `mass` and `center` on each contributing body for the exported body to receive a combined mass and center of mass.

Most colliding parts contribute one oriented box. `profile_plate`, `bent_plate` and `tube_bend` use AssetTool's fitted boxes, including explicit `collision_boxes` replacements. A native `collision_proxy` overrides those boxes with one proxy; specify its full `size` in metres. All boxes count toward the owning body's limit and follow the minimum thickness rule below.

Calibrate a slide actuator with `"ram":{"lever":"script","rate":0.12,"force":185000}` on the body's motion. For a hinge the fields are `rate_deg` and `torque`. Hinge and slide limits in the exported definition are relative to the chosen rest pose. The generated Luau reads the native joint range, so both kinds share one normalized position control. A motion without actuator calibration exports a free joint. A native carrier reserves several lever names. The bindings file records the generated axis ID, for example `lift` maps to `axis_lift` on an attachment.

The native loader requires each cylinder half to be a leaf. The exporter bakes its gland and eye into that half and keeps each original part's exact vertex range. The barrel node pivots at the base pin and the rod at the rod pin. Both local +Z axes point from base to rod. Mesh colors and rigid dimensions are preserved. The fixture reconstructs transformed vertices directly from the exported bytes.

Hitch mating envelopes, drum contact segmentation and hopper capacity/transfer metrics are in the binding manifest. A vehicle's author chooses which physical hitch socket to expose, configures the axle contacts and implements its material behavior in game code. A coupled inspection scene can contain multiple independent body roots. Export each playable vehicle separately. Keep the chassis file's referenced scripts, portraits and sounds beside the final assembled vehicle as required by its paths.

## Format-2 chassis contact

On staging2 27314317, use `bindings.json` to identify each box’s physical owner. Set `hull = true` on each supporting chassis `[[body]]` in the final format-2 generator. Check articulated halves and steering carriers separately. Keep ground enabled on their shapes and leave working implements independent. The intermediate format-1 fragment does not select chassis owners.

## Thin steel and individual collision boxes

The exporter accepts full box dimensions up to 40 m and expands dimensions under 20 mm to 20 mm while keeping the authored mesh thickness. Read `collider_adjustments` in `bindings.json` to see the requested and exported sizes and local offsets. Inspect working gaps after expansion. A hole through a plate requires separate surrounding colliders.

For a 12.7 mm wear bar with its working face at local +Z, author `"collision_proxy":{"size":[2.74,0.1524,0.02],"offset":[0,0,-0.00365]}`. This places the extra thickness on the backing side. Sizes and offsets are in metres along the part's own unscaled axes. Native cylinders require separate physical parent and child bodies and leaf nodes for their moving halves; an invalid same-body cylinder stops export.

## Player chain attachment points

Place an **In-game chain anchor (recovery eye)** on the eye socket of a padeye, folding D-ring, shackle, or another authored part. Each placed anchor becomes an ordered `[[recovery]]` row containing the physical body name, point in the native vehicle rest frame and side (`front`, `rear`, `left` or `right`). The default approach uses the game's side direction. An explicit approach axis follows the local mounting socket, then exports as a unit `face` direction in the rest frame. Fixed descendants bind to their combined physical body. Moving links retain their own body assignment.

The `chain_anchors` binding list gives the authored ID, socket, native body, coordinates and 1-based `recovery_index`. Chassis points come first. The exporter allows 16 points per vehicle. Geometry-only rings, named mesh nodes, drawbar mounts and the display chain require an explicit anchor. Use the exported index for `machine.chain_pull`. The anchor supplies a pickup point for the game’s tow chain.

## Verification in the source checkout

From the AssetStudio source folder, `python tests/check_native.py` checks the exported mesh, collider and cylinder bindings without a game installation.

Use `python tests/test_rigging.py` to check recovery eye positions and body bindings. Confirm chain pickup, tension and release in a local game site after integrating the vehicle.
