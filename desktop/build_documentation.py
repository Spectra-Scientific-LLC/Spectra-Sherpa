"""Build the existing documentation as a self-contained desktop site."""

from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

from mkdocs.commands.build import build
from mkdocs.config import load_config

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from check_built_help import check_built_help, generated_help_rows, method_topics  # noqa: E402


def main() -> None:
    authority = (ROOT / "frontend/src/utils/documentation.ts").read_text(encoding="utf-8")
    origins = re.findall(r'export const DOCS_BASE_URL = "(https://[^"/]+)";', authority)
    roots = re.findall(r'export const DESKTOP_DOCUMENTATION_BASE = "(/[a-z-]+)";', authority)
    if len(origins) != 1 or len(roots) != 1:
        raise ValueError("Documentation origin must come from the shared help authority")
    with tempfile.TemporaryDirectory(prefix="sherpa-offline-docs-") as temporary:
        site = Path(temporary) / "site"
        config = load_config(
            str(ROOT / "mkdocs.yml"),
            site_dir=str(site),
            site_url="",
            strict=True,
            use_directory_urls=True,
            plugins=["search", "privacy"],
        )
        config.theme["font"] = False
        config.theme["features"] = [f for f in config.theme["features"] if not f.startswith("navigation.instant")]
        build(config)
        failures = check_built_help(site, method_topics(authority), generated_help_rows(ROOT))
        if failures:
            raise RuntimeError("\n".join(failures))
        target = ROOT / "src/spectra_sherpa/static" / roots[0].lstrip("/")
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(site, target)
        policy = ROOT / "desktop/electron/assets/documentation.json"
        policy.write_text(json.dumps({"origin": origins[0]}) + "\n", encoding="utf-8")
        print(f"Offline documentation and canonical help targets verified: {target.name}")


if __name__ == "__main__":
    main()
