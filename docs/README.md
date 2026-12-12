# Modeling guides

These guides cover the modeling half of Asset Studio: blocking out a machine, editing it in the desktop editor, fitting its collision boxes and getting geometry out of the tool. The file-format rules stay in [AUTHORING.md](../AUTHORING.md) and [asset.schema.json](../asset.schema.json), which remain the reference for documents produced by a person or a language model.

| Guide | Read it when |
| --- | --- |
| [Modeling a machine](modeling.md) | You have reference images and dimensions and need a part hierarchy that survives the game. |
| [The geometry editor](editor.md) | You are sitting in front of `AssetStudio.exe` and want the actual buttons, gestures and panels. |
| [Collision and export](collision-and-export.md) | Your model draws, and now its boxes have to fit and its files have to reach a vehicle. |
| [Mechanisms](mechanisms.md) | The part has to move: hinges, rams, hitches, belts, recovery eyes. |

## Start with a finished model

`examples/yard_dozer.asset.json` is a complete, editable machine: 48 named parts, a 5.10 m blade, box and cylinder geometry, and ten collision boxes that all report a GOOD fit. Open it in the editor or run the checks against it before writing your own file.

```powershell
.\AssetTool.exe check .\examples\yard_dozer.asset.json
.\AssetTool.exe export .\examples\yard_dozer.asset.json .\build\dozer
.\AssetStudio.exe --render .\examples\yard_dozer.asset.json .\build\dozer\preview.bmp catalog
```

`check` reports 48 parts, 972 triangles and `10/32` boxes. Use `Save As` to start from it, or `AssetTool.exe new` for an empty project.

## Working order

1. Establish one known dimension, then block out the silhouette. See [modeling.md](modeling.md).
2. Place parts and set their shapes and materials in the editor. See [editor.md](editor.md).
3. Give working surfaces colliders and check the `fit` report until nothing is ROUGH or BAD. See [collision-and-export.md](collision-and-export.md).
4. Export the mesh and collision sidecar, then render a review frame from a named preset.
5. Add motion only if the machine needs it. Static geometry cannot express a joint; use [mechanical assemblies](../mechanical/README.md) and [native export](../native/README.md) instead.

A model that passes every check is still only geometry and motion. Engine behavior, suspension, save data and shop registration belong to the vehicle definition that consumes these files.
