# Asset Studio for CLI agents

Work from the folder containing this guide. Start with the [README](README.md) for setup and command examples. In a source checkout, `python build.py --test` builds the Windows tools in `release`. In an extracted kit the executables are beside this guide.

- For static geometry, read [AUTHORING.md](AUTHORING.md) and [asset.schema.json](asset.schema.json). The single-object response format in the authoring guide applies to image drafts. Use metres, X across, Y up and +Z forward. Keep IDs stable and list parents before children. The workflow guides are in [docs](docs/README.md); `examples/yard_dozer.asset.json` is a complete worked model.
- For a mechanism, query `python mechanical/assembly.py catalog` and check `pack_errors`. Resolve each `example` relative to `mechanical`. Copy the assembly to the user's project before editing. Preserve socket ownership, versioned template IDs and the editable source. See [mechanical assemblies](mechanical/README.md).
- Run `AssetTool.exe check FILE` on static geometry. Inspect `fit`, `warnings` and `box_budget`. Use `bounds` for the world envelope and each part's posed size, and `interference` for colliding parts that interpenetrate. Render with `AssetStudio.exe --render FILE preview.bmp catalog` to review the actual pose. The other view names are `catalog-rear`, `catalog-overhead`, `front`, `rear`, `side`, `plan` and `collision`.
- Run `python mechanical/assembly.py inspect FILE` and `python mechanical/assembly.py sweep FILE --steps 11` before [native export](native/README.md). Inspect failing poses and repeat the sweep after a fix. Keep each assembly's exports in its own output folder.
- Report what was checked, any estimated dimensions and remaining gameplay tests. A desktop preview establishes geometry and motion only.

For source changes, edit the original files and rebuild. Generated copies in `release` and packaged ZIPs are disposable. Run `python package_parts.py` after changes to packaging, catalogs or their previews.

## New machine assets

Put every new editable machine or attachment under the workspace `Assets/` folder (sibling of this directory), not inside `AssetStudio/`. Create one subdirectory per project. Existing new work lives at `Assets/Dragline` and `Assets/BajaBeetle`. See [Assets/README.md](../Assets/README.md).
