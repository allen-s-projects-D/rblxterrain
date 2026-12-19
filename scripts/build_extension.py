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
match = re.search(r'^version\\s*=\\s*"([^"]+)"', manifest, re.M)
version = match.group(1) if match else "0.0.0"
extension_name = "rblx_terrain_studio-%s.zip" % version
legacy_name = "rblx_terrain_studio_legacy-%s.zip" % version
EXCLUDE_PARTS = {".git", "__pycache__", ".pytest_cache", ".mypy_cache", "dist", "tests", "docs", "scripts", "roblox-studio-plugin"}


def add_tree(archive, base, prefix=""):
    for path in sorted(base.rglob("*")):
        if not path.is_file() or any(part in EXCLUDE_PARTS for part in path.parts):
            continue
        relative = path.relative_to(base)
        archive.write(path, str(Path(prefix) / relative).replace("\\\\", "/"))


def add_extension_sources(archive):
    """Package every top-level add-on module, plus its shared data/packages."""
    archive.write(ROOT / "blender_manifest.toml", "blender_manifest.toml")
    for module in sorted(ROOT.glob("*.py")):
        archive.write(module, module.name)
    for name in ("rblxterrain", "data"):
        add_tree(archive, ROOT / name, name)
    archive.write(ROOT / "LICENSE", "LICENSE")


def validate_extension_archive(path):
    """Fail the build if any top-level module is missing from the installable ZIP."""
    with zipfile.ZipFile(path, "r") as archive:
        packaged = set(archive.namelist())
    required = {
        "blender_manifest.toml",
        "LICENSE",
        *(module.name for module in ROOT.glob("*.py")),
        "rblxterrain/__init__.py",
    }
    missing = sorted(required - packaged)
    if missing:
        raise RuntimeError(
            "Blender extension package is missing required files: "
            + ", ".join(missing)
        )


with zipfile.ZipFile(DIST / extension_name, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
    add_extension_sources(zf)
validate_extension_archive(DIST / extension_name)

with zipfile.ZipFile(DIST / legacy_name, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
    add_tree(zf, ROOT, "rblx_terrain_studio")
print("Built:", DIST / extension_name)
print("Built:", DIST / legacy_name)
