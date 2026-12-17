#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build Blender Extension and legacy add-on ZIPs without third-party packages."""
from pathlib import Path
import re
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
DIST.mkdir(exist_ok=True)
manifest = (ROOT / "blender_manifest.toml").read_text(encoding="utf-8")
match = re.search(r'^version\s*=\s*"([^"]+)"', manifest, re.M)
version = match.group(1) if match else "0.0.0"
extension_name = "rblx_terrain_studio-%s.zip" % version
legacy_name = "rblx_terrain_studio_legacy-%s.zip" % version
EXCLUDE_PARTS = {".git", "__pycache__", ".pytest_cache", ".mypy_cache", "dist", "tests", "docs", "scripts", "roblox-studio-plugin"}

def add_tree(archive, base, prefix=""):
    for path in sorted(base.rglob("*")):
        if not path.is_file() or any(part in EXCLUDE_PARTS for part in path.parts):
            continue
        relative = path.relative_to(base)
        archive.write(path, str(Path(prefix) / relative).replace("\\", "/"))

with zipfile.ZipFile(DIST / extension_name, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
    for name in ("blender_manifest.toml", "__init__.py", "operators.py", "preview_ops.py", "analysis_ops.py", "preset_ops.py", "shaping_ops.py", "advanced_shaping_ops.py", "landform_ops.py", "layer_ops.py", "ui.py", "blender_compat.py", "rblxterrain", "data"):
        path = ROOT / name
        if path.is_dir():
            add_tree(zf, path, name)
        elif path.is_file():
            zf.write(path, name)
    zf.write(ROOT / "LICENSE", "LICENSE")

with zipfile.ZipFile(DIST / legacy_name, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
    add_tree(zf, ROOT, "rblx_terrain_studio")
print("Built:", DIST / extension_name)
print("Built:", DIST / legacy_name)
