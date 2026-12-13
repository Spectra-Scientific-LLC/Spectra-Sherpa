"""Rebuild the macOS app icon from the Spectra Scientific / Spectra Sherpa logo.

The source is the same web/sidebar logo the Windows icon and the Linux
AppImage use (frontend/public/logo.png). Each size keeps the logo's aspect
ratio, centres it on a transparent square and leaves the margin of Apple's
icon grid (824 of 1024 pixels). Run on macOS, which provides iconutil:

    python desktop/create_macos_icon.py
"""

from __future__ import annotations

import argparse
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
# (file name in the .iconset, pixel size) as iconutil expects them.
SIZES = [(f"icon_{base}x{base}{suffix}.png", base * scale) for base in (16, 32, 128, 256, 512) for suffix, scale in (("", 1), ("@2x", 2))]
CONTENT = 824 / 1024


def frame(original: Image.Image, size: int) -> Image.Image:
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    box = size * CONTENT if size >= 64 else size
    ratio = min(box / original.width, box / original.height)
    width, height = max(1, round(original.width * ratio)), max(1, round(original.height * ratio))
    canvas.alpha_composite(original.resize((width, height), Image.Resampling.LANCZOS), ((size - width) // 2, (size - height) // 2))
    return canvas


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", type=Path, default=ROOT / "frontend/public/logo.png")
    parser.add_argument("--destination", type=Path, default=ROOT / "desktop/electron/assets/logo.icns")
    options = parser.parse_args()
    original = Image.open(options.source).convert("RGBA")
    with tempfile.TemporaryDirectory() as temp:
        iconset = Path(temp) / "logo.iconset"
        iconset.mkdir()
        for name, size in SIZES:
            frame(original, size).save(iconset / name)
        subprocess.run(["iconutil", "--convert", "icns", "--output", str(options.destination), str(iconset)], check=True)
    print(options.destination)


if __name__ == "__main__":
    main()
