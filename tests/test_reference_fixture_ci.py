"""An LFS pointer cannot be used as an example dataset or shipped in the test wheel."""

from pathlib import Path

import pytest
import yaml


@pytest.mark.parametrize("job", ["scientific-browser", "mcp-inspection"])
def test_reference_data_verified_before_product_installation(job):
    workflow = Path(__file__).resolve().parents[1] / ".github/workflows/ci.yml"
    steps = yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"][job]["steps"]
    commands = "\n".join(step.get("run", "") for step in steps)
    fetch = commands.index('git lfs pull --include="src/spectra_sherpa/data/release_reference_datasets/*.csv"')
    verify = commands.index("python scripts/verify_reference_pack.py")
    install = commands.index("python -m build --wheel" if job == "mcp-inspection" else "python -m pip install -e .")
    assert fetch < verify < install
