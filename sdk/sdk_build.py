"""PEP 517 build from a checkout or its self-contained SDK source archive."""

from __future__ import annotations

import ast
import os
import shutil
from contextlib import chdir, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from setuptools import build_meta

ROOT = Path(__file__).resolve().parent
PACKAGE = "spectra_sherpa_sdk"
NODES = "app/services/dag/nodes"
MODULES = (
    "app/lib/numerical_scaling.py",
    "app/lib/pca.py",
    "app/lib/pca_numerics.py",
    "app/lib/rubberband.py",
    f"{NODES}/modeling/pls_core.py",
    "sdk/validate.py",
)


def _normalize_source(source: str) -> str:
    # The numerical functions live alongside the Workbench node registration.
    # Select their complete definitions without importing the graph runtime.
    required = {"_normalize_dispatch", "_snv_transform", "_sample_scale_transform", "_canonical_normalize_parameters"}
    functions = {
        node.name: ast.get_source_segment(source, node)
        for node in ast.parse(source).body
        if isinstance(node, ast.FunctionDef) and node.name in required
    }
    if functions.keys() != required:
        raise ValueError(f"Missing normalization functions: {required - functions.keys()}")
    return "from __future__ import annotations\n\nimport numpy as np\n\n\n" + "\n\n\n".join(functions.values()) + "\n"


def _project(target: Path) -> None:
    source = ROOT.parent / "src/spectra_sherpa"
    package = target / PACKAGE
    package.mkdir()
    shutil.copy(ROOT / PACKAGE / "__init__.py", package)
    for name in ("LICENSE", "NOTICE.md"):
        shutil.copy(ROOT.parent / name, target)
    for name in ("README.md", "pyproject.toml", "sdk_build.py", "MANIFEST.in"):
        shutil.copy(ROOT / name, target)
    shutil.copytree(ROOT / "tests", target / "tests", ignore=shutil.ignore_patterns("__pycache__"))
    for path in MODULES:
        code = (source / path).read_text(encoding="utf-8")
        code = code.replace("from spectra_sherpa.app.lib.", "from .")
        (package / Path(path).name).write_text(code, encoding="utf-8")
    normalize = (source / NODES / "preprocessing/normalize_node.py").read_text(encoding="utf-8")
    (package / "_normalize.py").write_text(_normalize_source(normalize), encoding="utf-8")


@contextmanager
def _staged():
    # A source archive already contains all projected modules. Never look at
    # sibling directories when building it, even in a different checkout.
    if (ROOT / PACKAGE / "_normalize.py").is_file():
        yield
        return
    with TemporaryDirectory(prefix="sherpa-sdk-build-") as directory:
        _project(Path(directory))
        with chdir(directory):
            yield


def build_sdist(sdist_directory, config_settings=None):
    output = os.path.abspath(sdist_directory)
    with _staged():
        return build_meta.build_sdist(output, config_settings)


def build_wheel(wheel_directory, config_settings=None, metadata_directory=None):
    output = os.path.abspath(wheel_directory)
    metadata = os.path.abspath(metadata_directory) if metadata_directory else None
    with _staged():
        return build_meta.build_wheel(output, config_settings, metadata)
