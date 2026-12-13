# Mechanical assemblies

An assembly connects rigid bodies at named sockets. The editor and the Python command line resolve the same source document. Save the `.assembly.json` document to keep its constraints, controls, template revisions and overrides. The resolved `.asset.json` is an editable snapshot of one pose.

## First mechanism

Run PowerShell in the extracted kit folder or in `AssetStudio` in a source checkout. The first command creates a frame and sliding plate with two aligned pin sockets.

```powershell
$tool = 'mechanical/assembly.py'
python $tool new lift.assembly.json --name "Test lift"
python $tool insert lift.assembly.json lift pinned-cylinder@1 --mount base=base_pin --mount rod=rod_pin --out lift.assembly.json
python $tool inspect lift.assembly.json
python $tool sweep lift.assembly.json --steps 21
python $tool resolve lift.assembly.json --control extend=0.7 --asset-out lift-pose.asset.json --out lift-resolved.json
$compiler = if (Test-Path .\AssetTool.exe) { '.\AssetTool.exe' } else { '.\release\AssetTool.exe' }
& $compiler check lift-pose.asset.json
```

Try `python $tool set lift.assembly.json lift --set stroke=0.36 --out short.assembly.json`, then sweep the new file. Full extension reports 40 mm of missing stroke. Both end poses and their intermediate positions are evaluated. A failed pose is still available for visual inspection.

## Templates

| Template | Required mounts | Dimensions and validation |
|---|---|---|
| `pinned-cylinder@1` | `base`, `rod` | Eye-to-eye closed length and stroke, eye-to-gland barrel length, rod eye-to-bottom length, minimum overlap, actual barrel OD and bore, rod diameter, eye and pin sizes. A sweep reports short stroke, chamber bottoming, eye-to-gland interference and insufficient engagement in millimetres. Tube, gland and eye bores are hollow meshes. |
| `hitch@1` | `mount`, `mate` | The pin and fork belong to the mounting body. The eye and tongue belong to the mating body. Both sockets lie at the coupled pin center and point along the local Y pin axis. The fork extends toward local -Z and the tongue toward local +Z. Checks center separation, yaw, pitch and eye-to-plate interference. |
| `drum-carrier@1` | `carrier` | Place the mount on the centerline at outer-drum axle height. The center drum trails the outer pair in local -Z. Widths, radius and stagger produce shafts, bearings and mounting arms. Coverage metrics expose center gaps and contact segments sized to a configurable wheel-width limit. Deployment can use a hinge or slide on the carrier body. |
| `hopper-conveyor@1` | `hopper`, `gate`, `discharge`, `receiver` | The hopper origin is at its bottom center. The throat and floor belt run toward +Z. Put the gate socket at its lower edge at the forward throat, and place the discharge and receiver sockets at the lip and receiving opening. The resolver measures sloped-floor interior volume, fill-limited payload, gate opening, belt incline, vertical drop and receiver edge clearance. |

In `mechanical/examples`, open the hitch, drum or hopper examples to try these mechanisms. The hitch sample sweeps a moving parent by ±30°, and the hopper sample lifts the gate.

The templates ship with schematic dimensions. Calibrated pairs for real machines live outside this kit, in the mod workspace at `DirtyAsphalt/assemblies`: the DA-612 grade ram and the DTF-30 apron ram, both referencing `pinned-cylinder@1` with measured pin centres and strokes. Use them as the pattern for your own calibration. The authoring order, socket ownership and clearance rules are in [the mechanisms guide](../docs/mechanisms.md).

Run `inspect` to see all accepted parameters and their current values. The engine takes metres, kilograms, degrees, and normalized control values from 0 to 1. Bodies rotate around their local origins. A slide translates along its local axis. A hinge rotates around its local axis. Sensors and optional material-specific logic can consume the resulting world-space socket coordinates. Heights, volumes, axle segments and capacities are geometric quantities. Suspension load, vehicle braking and granular material flow require gameplay evidence.

## Chain anchors and towing hardware

Open the [native chain anchor example](examples/rigging-native-chain-anchor.assembly.json). It has a fixed padeye on the chassis and an eye on a folding D-ring. Each is a pickup point for Dirt Town's own tow chain.

1. Place a padeye or ring, or use a socket on existing vehicle geometry. In **Browse parts**, choose **In-game chain anchor (recovery eye)**. Select the socket at the hook position. The supplied padeye and folding-ring examples already include this marker.
2. Choose the side from which the player approaches. Leave **approach** on **automatic** for the native default, or select a socket-local direction for an angled mounting. A pin's through-axis and the player's approach direction can differ.
3. Export the vehicle. Each marker writes one `[[recovery]]` entry and retains its attachment to the owning native body. Assembly marker order is significant because Dirt Town numbers eyes from 1. Keep that order stable when a machine script refers to a particular eye.
4. On a solo site, use the default **2** binding to equip a chain. Approach and aim at the recovery eye, then follow the hook prompt with the left mouse button. Hook the free end to a second machine and pull gently until the chain goes taut. A moving-body check should also cycle the implement, verifying that the chain end follows the eye.

The [display chain](examples/rigging-chain-span.assembly.json) remains available for scenery and editor poses. For a receiver hitch, set `pin_installed` to false before previewing shank withdrawal.

Use **Browse parts** to preview the catalog. Select **Open editable example** to edit the selected part on its mounts. See [native export](../native/README.md) for the exported mesh, collider and binding files.

## Share or customize a part

A reference such as `pinned-cylinder@1` pins the geometry algorithm and defaults for that revision. Instance `overrides` replace individual dimensions. For example, two lift cylinders can use different stroke lengths while sharing the same revision. A major mechanical or default change belongs under a new explicit revision.

`python $tool detach lift.assembly.json lift --out custom.assembly.json` copies that instance's definition into its document and removes the catalog reference. The local definition retains its versioned kinematic solver, editable mounts, dimensions and per-part overrides. For a finish change, add `"part_overrides": {"gland": {"material": "cab_navy"}}` to the instance. Editable native part IDs combine the instance ID and the template member name. Keep the resulting IDs at or below 31 characters.

To share a calibrated cylinder as a named preset, run `python $tool preset lift.assembly.json lift shop-lift@1 --out shop.assembly.json`. This records the effective dimensions in the project's `templates` object. Export the revision as a portable part file, import it into another assembly and select its two sockets there.

```powershell
python $tool export-preset shop.assembly.json shop-lift@1 --out shop-lift.part.json
python $tool new grader.assembly.json --name Grader
python $tool import-preset grader.assembly.json shop-lift.part.json --out grader.assembly.json
python $tool insert grader.assembly.json blade_lift shop-lift@1 --mount base=base_pin --mount rod=rod_pin --out grader.assembly.json
```

A repeat import of the same named revision is idempotent. If the destination already contains that name and revision with different dimensions, import stops before writing. Export the changed part with a new revision, such as `shop-lift@2`, to keep both available.

To make a completely freeform static part, resolve your chosen pose with `--asset-out`, then edit its individual vertices and parts in the ordinary asset editor. That pose export contains no live mechanism.

## Discover and connect families

Run `python $tool catalog` for machine-readable entries with a family, title, description, mount roles, parameter units and example path. To narrow a search, use `python $tool catalog --family Glazing --search windshield`. The directory in each entry's `example` field is relative to the mechanical package. The panel and CLI see the same catalog. Prepare a named project preset to carry dimensions and per-member finish or collision overrides across machines.

A template can publish additional attachment sockets. The resolved socket ID combines the instance and port names. `inspect` lists both authored and generated sockets. Use either as a `--mount` value when inserting another template. Instances can appear in any order in the source. A missing port or circular chain reports the blocked instances and socket names.

To animate a template's own control, bind its role to a document control with `--drive role=name` on `insert` or `set`. Use the same document control name on two parts for synchronized motion. `resolve --control name=0.5` poses them together and `sweep` tests them together. `--drive role=` clears an existing binding. Physical return motion, compliance and interlocks remain the responsibility of the game-side implementation. Inspect reports the bound names and the active parameter values for each instance.

## Implement a family

The core catalog lives in `catalog.json`. Shipped family manifests live in `catalogs/*.json` and follow `catalog.schema.json`. Each shipped generator module exposes a `GENERATORS` mapping from an unversioned kernel kind to a callable `generate(ctx, parameters)`. The base entry for a kernel is named `kind@1`. Add a new trusted module explicitly in `load_catalog`. Portable part files contain data and a revision reference. They execute the installed kernel for that revision.

The resolver accepts numeric, integer, Boolean and string parameters. A descriptor can set a unit, range or enum. Parameters without a descriptor use the original positive-number rule. All geometry and socket IDs share the target editor's 31-character limit. Output suffixes should leave room for a meaningful instance name.

| Generator operation | Behavior |
|---|---|
| `ctx.sockets("mount", ...)` | Fetch named input socket records. |
| `ctx.frame(socket)` | Read a socket's world origin and XYZ rotation matrix. |
| `ctx.control(role, fallback)` | Read a normalized input on the bound document control. Use the supplied rest value for a missing input. |
| `ctx.part(suffix, socket, shape, size, pos, basis, ...)` | Add a shape at a world transform with explicit owner taken from the socket. |
| `ctx.port(suffix, socket, local_position, axis=X, rotation=ZERO)` | Place a new socket relative to the chosen mount. It retains the mount's body owner and exposes body-local and world transforms. |
| `ctx.error(message)` | Attach a pose-specific mechanical diagnostic to this instance. |

A generator returns a dictionary of measured quantities. Keep these free of machine-specific assumptions or state from previous calls. The editor, CLI, native exporter and sweep runner all resolve the same source at the requested pose. Catalog and inspect output include a `pack_errors` object. A malformed optional family is omitted and its filename and error remain visible while the other families load.

## Verification and export

The resolver returns AssetStudio preview geometry alongside part-to-body bindings, joint definitions, effective joint values, and posed sockets. Explicit optional `mass`, `center` and motion `ram` calibration metadata pass through to the native exporter. Consult that exporter's report for which mechanisms received native physics. Contact segment recommendations alone do not install wheels, and a gravity projection into a receiving opening does not simulate loose particles.

Add named clearance checks to an assembly when two pieces must stay apart, for example `"clearances":[{"id":"tyre_gap","parts":["rear_tyre","tongue_beam"],"margin":0.025}]`. These checks use oriented bounding boxes on the named pairs. An outlined plate is the union of its solid strips, so a notch is not a hit. Annular pin bores and intentional welds should be assessed using their own geometric checks. They do not perform whole-vehicle collision detection. A sweep samples the Cartesian product of authored controls, including end stops, and records up to 25 failing poses with their diagnostics. The first and last sample count toward `--steps`. Sweeps above 20,000 combinations report the requested size before running.

From the AssetStudio source folder, run `python tests/test_assembly.py` to check the four core examples, deliberate faults, pin geometry, rigid member lengths, independent templates, version refusal, wheel segmentation and clearances. If AssetTool is built, the test also checks the preview outputs.
