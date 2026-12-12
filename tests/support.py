"""Test source directly, or exercise the copied modules in a desktop build."""
import os
from pathlib import Path
import sys

STUDIO = Path(os.environ.get("ASSET_STUDIO_TEST_ROOT", Path(__file__).resolve().parents[1]))
MECHANICAL = STUDIO / "mechanical"
TOOL = STUDIO / "AssetTool.exe"
if not TOOL.is_file():
    TOOL = STUDIO / "release/AssetTool.exe"
sys.path[:0] = [str(MECHANICAL), str(STUDIO / "native")]
