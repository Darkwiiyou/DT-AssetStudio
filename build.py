"""Build Asset Studio for Windows x64, with optional local checks."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
SRC = HERE / "src"
VENDOR = HERE / "vendor"
IMGUI = VENDOR / "imgui"


def runtime_files():
    """Files loaded by the editor and its CLI, shared with the ZIP packager."""
    for pattern in ("mechanical/*.py", "mechanical/*.json", "mechanical/catalogs/*.json",
                    "mechanical/examples/*.assembly.json", "mechanical/README.md",
                    "native/export.py", "native/README.md",
                    "docs/*.md", "examples/*.asset.json"):
        for path in sorted(HERE.glob(pattern)):
            if path.name != "model_cylinder.py":  # NumPy adapter for external vehicle generators
                yield path.relative_to(HERE)


def toolchain():
    if shutil.which("cl") and os.environ.get("VSCMD_ARG_TGT_ARCH", "x64") == "x64":
        return ""
    finder = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe"
    if finder.is_file():
        result = subprocess.check_output(
            [finder, "-latest", "-prerelease", "-products", "*", "-requires",
             "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath",
             "-utf8"], encoding="utf8").strip()
        if result:
            env = Path(result) / "VC/Auxiliary/Build/vcvars64.bat"
            return f'set "PATH={finder.parent};%PATH%"\ncall "{env}" >nul || exit /b 1'
    raise SystemExit("Install Visual Studio 2022 or newer with Desktop development with C++.")


def compile_tools(work, out, test):
    setup = toolchain()
    flags = ["/nologo", "/EHsc", "/std:c++20", "/utf-8", "/O2", "/MT", "/DNOMINMAX",
             f"/I{VENDOR}", f"/I{SRC}"]
    common = [IMGUI / "backends/imgui_impl_win32.cpp",
              *(IMGUI / (name + ".cpp") for name in ("imgui", "imgui_draw", "imgui_tables", "imgui_widgets"))]
    gui = ["/MP", "/DUNICODE", "/D_UNICODE", f"/I{IMGUI}", f"/I{IMGUI / 'backends'}"]
    libraries = ["opengl32.lib", "gdi32.lib", "user32.lib", "shell32.lib", "dwmapi.lib", "imm32.lib"]

    def compile_exe(output, *args):
        command = subprocess.list2cmdline(["cl", *flags, f"/Fe:{output}", *args])
        return command + " || exit /b 1"

    commands = ["@echo off", setup, compile_exe(out / "AssetTool.exe", SRC / "cli.cpp"),
                compile_exe(out / "AssetStudio.exe", *gui, SRC / "desktop.cpp", *common,
                            "/link", "/subsystem:windows", *libraries)]
    if test:
        commands.append(compile_exe(work / "watcher_test.exe", *gui, HERE / "tests/watcher_test.cpp",
                                    *(f.stem + ".obj" for f in common), "/link", "/subsystem:console", *libraries))
    script = work / "compile.cmd"
    script.write_text("\n".join(commands) + "\n", encoding="mbcs")
    subprocess.run(["cmd.exe", "/d", "/c", str(script)], cwd=work, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test", action="store_true", help="Run desktop, CLI and watcher tests")
    parser.add_argument("--desktop-only", action="store_true", help=argparse.SUPPRESS)  # older build commands
    parser.add_argument("--out", type=Path, default=HERE / "release")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="asset-studio-") as temp:
        work = Path(temp)
        compile_tools(work, out, args.test)
        for name in runtime_files():
            (out / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(HERE / name, out / name)
        if args.test:
            case = work / "case"
            case.mkdir()
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", ASSET_STUDIO_TEST_ROOT=str(out))
            subprocess.run([work / "watcher_test.exe", case, out], check=True, env=env)
            subprocess.run([sys.executable, HERE / "tests/check_fit_test.py", out / "AssetTool.exe"],
                           check=True, env=env)
            subprocess.run([sys.executable, HERE / "tests/verify.py", out], check=True, env=env)
            tests = HERE / "tests"
            for script in [tests / "check_native.py", *sorted(tests.glob("test_*.py"))]:
                flags = ["--native"] if script.name == "test_articulation.py" else []
                subprocess.run([sys.executable, script, *flags], check=True, env=env)
    print(f"Built desktop tools in {out}")


if __name__ == "__main__":
    main()
