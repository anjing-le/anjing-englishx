#!/usr/bin/env python3
"""Resize the supplied artwork into an ICNS; preserve source and alpha."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parent.parent
source = root / "Resources/AppIcon-cutout.png"
if not source.is_file():
    source = root / "Resources/AppIcon-source.png"
with tempfile.TemporaryDirectory() as temporary:
    iconset = Path(temporary) / "EnglishX.iconset"
    iconset.mkdir()
    subprocess.run(["swift", str(root / "scripts/render-icon.swift"), str(source), str(iconset)], check=True)
    subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(root / "Resources/AppIcon.icns")], check=True)
