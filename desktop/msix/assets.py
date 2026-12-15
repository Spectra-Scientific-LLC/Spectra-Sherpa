"""Create square Store icons from the desktop logo without stretching it."""

from pathlib import Path
import sys

from PIL import Image, ImageOps


def build(output: Path) -> None:
    output.mkdir()
    with Image.open(Path(__file__).parents[1] / "electron/assets/logo.png") as logo:
        for name, edge in (("StoreLogo", 50), ("Square44", 44), ("Square150", 150)):
            size = (edge, edge)
            icon = ImageOps.pad(logo.convert("RGBA"), size, method=Image.Resampling.LANCZOS)
            icon.save(output / f"{name}.png")


if __name__ == "__main__":
    build(Path(sys.argv[1]))
