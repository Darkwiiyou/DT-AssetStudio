# Dirt Town Asset Studio

Asset Studio is a Windows x64 editor and command-line toolkit for Dirt Town modders. Build a model from individual parts, check how its collision boxes fit, and export a mesh. For moving equipment, connect parts at named mounting points and test their range of motion in the viewport. You can do all of this without launching Dirt Town.

| What you want to make | Editable file | Where to start |
| --- | --- | --- |
| A static model or a snapshot of one pose | `.asset.json` | [Geometry editor and AssetTool](#create-a-static-model) |
| A mechanism with moving bodies, joints and controls | `.assembly.json` | [Try the folding D-ring](#try-the-folding-d-ring) |
| A first draft from reference photos | `.asset.json` | [Reference images](#draft-from-reference-images) |

The detailed modeling guides are in [docs](docs/README.md): [modeling](docs/modeling.md), [the geometry editor](docs/editor.md), [collision and export](docs/collision-and-export.md) and [mechanisms](docs/mechanisms.md). The reference machine is `examples/yard_dozer.asset.json`.

## Start the editor

**From GitHub source** — Install Python 3.11 or newer on PATH and Visual Studio 2022 or newer with **Desktop development with C++** and a Windows SDK. Open PowerShell in the folder containing `build.py`. If you downloaded the source ZIP, extract it first.

```powershell
python build.py
.\release\AssetStudio.exe
```

The build creates the editor and `AssetTool.exe` in `release`. The source includes the C++ dependencies. You can build and run the tools without DirtyTools or a game installation.

**From a built desktop kit** — Extract the entire `AssetStudio-Parts.zip` and open `AssetStudio.exe`. Keep `mechanical` and `native` beside the executables. Install Python 3.11 or newer on PATH for assemblies, native export and automated image drafts.

## Try the folding D-ring

This example shows why a mounting point needs an owner. The front recovery eye stays on the frame. The rear eye belongs to the D-ring and follows it as the ring pivots.

1. Open **Mechanical assemblies**. In the part catalog, search for **chain anchor** and select **In-game chain anchor (recovery eye)**. If an assembly is already open, choose **Browse parts** first.
2. Choose **Open editable example**, then **Save as** to work on your own copy.
3. Enable **Chain anchors** and slide **fold** from 0 to 1. The ring travels through 85°. Watch which anchor moves. Use **Fit view** if the assembly is outside the viewport.
4. Choose **Sweep** to check intermediate poses. Review any failed poses before using **Export native**.

The catalog contains 26 templates, including hydraulic cylinders, hitches, plows, tracks and cab parts. Its 22 small assemblies supply the previews and editable starting points. To build your own, choose **New assembly → Browse parts → Configure in this assembly**, give the part an ID, select a socket for each mount and choose **Insert**.

### Check the same assembly in PowerShell

Run the commands from the source folder after building, or from the extracted desktop kit. The editor and CLI use the same assembly definitions. The following commands read the bundled example and write exports to a separate folder.

```powershell
python mechanical/assembly.py catalog --search "chain anchor"
$rig = "mechanical/examples/rigging-native-chain-anchor.assembly.json"
python mechanical/assembly.py inspect $rig
python mechanical/assembly.py sweep $rig --steps 11
python native/export.py $rig .\build\anchors
```

The sweep should report 11 poses and zero failures. Open `build/anchors/machine.toml` and find the two `[[recovery]]` entries. The front one belongs to `frame` and the rear one to `ring_body`. The exporter also writes `machine.mesh`, `machine.luau` and `bindings.json`, which maps your part and control IDs to the exported model.

Keep the original assembly. Export uses its default pose, and a static snapshot saves only one pose. A playable mod still needs registration, physics tuning and in-game testing. See the [mechanical guide](mechanical/README.md) for mounts and controls and the [native export guide](native/README.md) for the generated files.

## Create a static model

For an irregular piece, choose **Add profile plate**. Drag the outline points, split an edge to add a corner, or turn on **Curve to next point** and drag the red control. **Bend plate** wraps the same outline around an arc. Try the [notched bracket and arched guard](examples/profile_plates.asset.json).

To start from the command line, run `.\release\AssetTool.exe new panel.asset.json profile_plate`, edit `outline` in the JSON, then run `.\release\AssetTool.exe check panel.asset.json`. The [authoring guide](AUTHORING.md) describes the same point format for scripts and image drafts.

Open `examples/yard_dozer.asset.json` to inspect a finished model before starting your own. It is a 48-part tracked dozer with a 5.10 m blade and ten collision boxes, built from box and cylinder parts. Use **Save As** to keep an editable copy.

For a new project, choose **New** and **Add box**. Select a part and edit its **Part ID**, **Shape**, **Material**, **Parent**, position, rotation and size in the part inspector. The shape can be a box, a wedge, a cylinder, a bent plate, a tube bend or an indexed mesh. Use **Add bent plate** or **Add tube bend** for curved panels and pipe elbows without writing a custom mesh. **Duplicate** and **Delete part** act on the selected part. Work in metres with X across, Y up and +Z forward. Open `examples/curved_structures.asset.json` for a small curved-geometry sample.

Every control, gesture and panel is listed in the [geometry editor guide](docs/editor.md). For the order to model in, shape choices, materials and limits, read [modeling a machine](docs/modeling.md). Collision fitting and export are in [collision and export](docs/collision-and-export.md), and moving parts are in [mechanisms](docs/mechanisms.md).

To try the same workflow from PowerShell, start with an unused filename. The first line locates the tools in either a built source checkout or an extracted kit.

```powershell
$bin = if (Test-Path .\AssetTool.exe) { "." } else { ".\release" }
& "$bin\AssetTool.exe" new model.asset.json
& "$bin\AssetTool.exe" check model.asset.json
& "$bin\AssetTool.exe" export model.asset.json .\build\model
& "$bin\AssetStudio.exe" --render model.asset.json .\build\model\preview.bmp catalog
```

`check` reports triangle counts, collision fit and the box budget as JSON. `bounds` prints the world envelope and each part's posed size. `interference` lists colliding parts whose boxes interpenetrate. Review `fit` and any `warnings` before exporting. The export filenames use the model's internal ID. A new project produces `untitled.mesh` and `untitled.collision.json`. Open `preview.bmp` to inspect the result.

See the [geometry guide](AUTHORING.md) and [asset schema](asset.schema.json) for the file format. [CLI agent instructions](AGENTS.md) cover editing and verification.

## Draft from reference images

Choose **Open reference image** to model by eye. For an automated draft, start a local vision model with an OpenAI-compatible chat endpoint. The default endpoint is `http://127.0.0.1:1234/v1/chat/completions`. Replace the model ID and image paths below, and include a known dimension to establish scale.

```powershell
python from_reference.py front.jpg side.jpg --model YOUR_MODEL_ID --brief "Dozer with a 5.10 m blade" --out draft.asset.json
```

Supply up to four PNG, JPEG or WebP files of at most 12 MiB each. The script checks the draft with AssetTool before saving it to a new file. Compare the result with your references to verify dimensions and clearances.

## Test and package

Run these commands from a source checkout in a graphical Windows session.

```powershell
python build.py --test
python package_parts.py
```

The first command rebuilds both tools and runs the editor, file watcher, CLI, assembly and native export tests. The image draft test uses a local fixture. The second command extracts a temporary kit, checks the catalog, exports every bundled preview and verifies a desktop capture before writing `dist/AssetStudio-Parts.zip`. In the full mod workspace it uses the shared `Releases` folder. Use `--out path\kit.zip` to choose a destination. To check an extracted kit, run `python tests/verify.py "path\to\kit"`.

C++ sources live in `src`, and regression tests live in `tests`. The build includes Dear ImGui 1.93.2 WIP and nlohmann/json 3.11.2. Third-party notices are in `vendor` in the source and `licenses` in the kit. Only the optional `mechanical/model_cylinder.py` adapter for external model generators requires NumPy and SciPy.

## Where to put new assets

Keep this tree for the editor and shared templates. Put **all new** machine and attachment projects in the sibling [Assets](../Assets/README.md) folder — one subdirectory per project — not under `AssetStudio/`.
