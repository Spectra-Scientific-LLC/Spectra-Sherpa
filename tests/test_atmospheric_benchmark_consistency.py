"""The atmospheric benchmark mixtures and library describe one physical system."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

from spectra_sherpa.app.lib.synthetic_references import synthetic_reference_path

_BUILDER = Path(__file__).resolve().parents[1] / "scripts" / "build_atmospheric_benchmark_library.py"


def _builder():
    spec = importlib.util.spec_from_file_location("build_atmospheric_benchmark_library", _BUILDER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _arrays(name: str) -> dict[str, np.ndarray]:
    with np.load(synthetic_reference_path(name), allow_pickle=False) as data:
        return {key: data[key] for key in data.files}


def test_bundled_library_matches_a_fresh_build_from_the_mixture_recipe() -> None:
    # The build itself asserts that the stored mixture concentrations follow the
    # recipe's profile control points and that the stored absorbance is
    # reproducible from them through the canonical synthesis workflow.
    assert _builder().main(["--check"]) == 0


def test_mixtures_are_the_profile_weighted_library_plus_recipe_noise() -> None:
    mixture = _arrays("Synthetic_atmospheric-6")
    library = _arrays("Library_atmospheric-9")
    recipe = json.loads(str(mixture["recipe_json"]))
    truth = json.loads(str(library["ground_truth_json"]))

    assert str(mixture["units"]) == str(library["units"]) == "absorbance"
    np.testing.assert_array_equal(mixture["wavenumber"], library["wavenumber"])
    assert truth["reference_conditions"] == {
        "pathlength_cm": recipe["settings"]["pathlength_cm"],
        "temperature_k": recipe["settings"]["temperature_k"],
        "pressure_atm": recipe["settings"]["pressure_atm"],
    }
    names = [component["name"] for component in recipe["components"]]
    assert truth["component_names"][: len(names)] == names
    reference_ppm = np.diag(library["C"])[: len(names)]
    np.testing.assert_array_equal(
        reference_ppm, [component["concentration_max_ppm"] for component in recipe["components"]]
    )

    residual = mixture["X"] - (mixture["C"] / reference_ppm) @ library["X"][: len(names)]
    assert float(np.std(residual)) == pytest.approx(recipe["settings"]["noise_sigma_au"], rel=0.02)
    assert float(np.abs(residual.mean())) < 1e-4


@pytest.mark.parametrize("name", ["Ammonia", "Ozone", "Nitric oxide"])
def test_changed_decoy_is_refused(tmp_path: Path, name: str) -> None:
    library = _arrays("Library_atmospheric-9")
    row = json.loads(str(library["ground_truth_json"]))["component_names"].index(name)
    library["S"][row, 42] += 1.0
    changed = tmp_path / "changed.npz"
    np.savez(changed, **library)
    with pytest.raises(RuntimeError, match=f"{name} decoy spectrum differs"):
        _builder().build_library(library_path=changed)
