#!/usr/bin/env python3
"""Rebuild the atmospheric benchmark reference library in absorbance.

``Synthetic_atmospheric-6`` holds mixture absorbance generated from the
recipe's concentration profiles (ppm), a 10 cm path at 293 K and 1 atm, and
one pure-component molar absorption coefficient per species. The paired
library used to hold molar absorption coefficients from a different HITRAN
binning, so Compare vs. Library refused the pair (absorbance against
L mol^-1 cm^-1) and its methane, carbon monoxide and nitrogen dioxide shapes
did not match the spectra the mixtures were built from.

This script derives ``Library_atmospheric-9`` from the benchmark itself:

* it first proves the mixture file is reproducible from its own recipe — the
  concentration profile control points and the stored pure spectra, run
  through the canonical reference-synthesis workflow, must give back the
  stored ``C`` and ``X``;
* each of the six mixture species becomes one library row: the absorbance of
  that pure species at its profile maximum (``concentration_max_ppm``) under
  the mixture's path length, temperature and pressure, with no noise, on the
  mixture's wavenumber grid;
* the three decoy species (ammonia, ozone, nitric oxide) are not in the
  mixtures. Their molar absorption coefficients come from the existing
  library and are linearly resampled onto the mixture grid, then synthesized
  at 1000 ppm under the same conditions.

Every library row is then exactly ``mixture pure response x c_ref / c_max``
for the species that occur in the mixtures, so mixture spectra are a
non-negative combination of library rows plus the recipe's noise.

Run with ``--check`` to verify the bundled library matches a fresh build.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

import numpy as np

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
SYNTHETIC_DIR = PACKAGE_ROOT / "src" / "spectra_sherpa" / "data" / "synthetic"
MIXTURE_PATH = SYNTHETIC_DIR / "Synthetic_atmospheric-6.npz"
LIBRARY_PATH = SYNTHETIC_DIR / "Library_atmospheric-9.npz"

DECOYS: tuple[tuple[str, str], ...] = (
    ("hitran:11", "Ammonia"),
    ("hitran:3", "Ozone"),
    ("hitran:8", "Nitric oxide"),
)
# SHA-256 of the original library's coefficient rows from public 518c3f52,
# interpolated on the mixture grid and encoded as little-endian float64.
DECOY_SPECTRUM_SHA256 = {
    "hitran:11": "1fc92ac86249e3a157d4b285b15a02660ca4b88d96165df9c00c9deec944f9c8",
    "hitran:3": "912677ddcf51577c6490711a961461c8fb4a62518f9394cc78dd4894848b312d",
    "hitran:8": "c18f80794a7936087ec2215e050ec4813bc15d0a9178a61e239fee484f1cd5ea",
}
DECOY_REFERENCE_PPM = 1000.0
MOLAR_UNITS = "L mol^-1 cm^-1"
CROSS_SECTION_UNITS = "cm^2 molecule^-1"
CREATED_AT = "2026-12-12T00:00:00+00:00"


def _profile_points(component: dict[str, Any]) -> list[tuple[float, float]]:
    maximum = float(component["concentration_max_ppm"])
    points = []
    for point in component["control_points"]:
        ppm = point.get("y_ppm")
        points.append((float(point["x"]), float(ppm) if ppm is not None else float(point["y"]) * maximum))
    return points


def _synthesize(
    *,
    epsilon: np.ndarray,
    wavenumber: np.ndarray,
    names: list[str],
    concentration_ppm: np.ndarray,
    settings: dict[str, Any],
    noise_sigma_au: float,
    seed: int,
) -> np.ndarray:
    from spectra_sherpa.app.lib.axes import SpectralAxis
    from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset, TargetContext
    from spectra_sherpa.app.lib.synthetic_npz import HITRAN_CROSS_SECTION_TO_MOLAR_ABSORPTIVITY
    from spectra_sherpa.sdk.canonical_synthesis import execute_reference_synthesis, reference_synthesis_output

    responses = [
        SherpaDataset(
            X=np.asarray(epsilon[index : index + 1], dtype=np.float64) / HITRAN_CROSS_SECTION_TO_MOLAR_ABSORPTIVITY,
            feature_axis=SpectralAxis(values=wavenumber.copy(), title="Wavenumber", units="cm-1"),
            units=CROSS_SECTION_UNITS,
            title=name,
            data_role="X_spectra",
        )
        for index, name in enumerate(names)
    ]
    concentrations = SherpaDataset(
        X=concentration_ppm,
        target=concentration_ppm,
        target_context=TargetContext(target_type="continuous", target_names=list(names), target_units="ppm"),
        units="ppm",
        title="Reference synthesis concentrations",
        data_role="X_features",
    )
    execution = execute_reference_synthesis(
        pure_responses=responses,
        concentrations_ppm=concentrations,
        component_names=list(names),
        source="hitran",
        pathlength_cm=float(settings["pathlength_cm"]),
        temperature_k=float(settings["temperature_k"]),
        pressure_atm=float(settings["pressure_atm"]),
        noise_sigma_au=noise_sigma_au,
        seed=seed,
    )
    output = reference_synthesis_output(execution, noise_added=noise_sigma_au > 0)
    if str(output.units) != "absorbance":
        raise RuntimeError(f"reference synthesis returned {output.units!r}, expected absorbance")
    return np.asarray(output.X, dtype=np.float64)


def build_library(mixture_path: Path = MIXTURE_PATH, library_path: Path = LIBRARY_PATH) -> dict[str, np.ndarray]:
    from spectra_sherpa.app.lib.synthetic_npz import SYNTHETIC_NPZ_SIGNATURE
    from spectra_sherpa.app.services.synthesis import evaluate_catmull_rom_ppm

    with np.load(mixture_path, allow_pickle=False) as mixture:
        recipe = json.loads(str(mixture["recipe_json"]))
        ground_truth = json.loads(str(mixture["ground_truth_json"]))
        wavenumber = np.asarray(mixture["wavenumber"], dtype=np.float64)
        mixture_X = np.asarray(mixture["X"], dtype=np.float64)
        mixture_C = np.asarray(mixture["C"], dtype=np.float64)
        mixture_S = np.asarray(mixture["S"], dtype=np.float64)
    settings = recipe["settings"]
    components = recipe["components"]
    names = [str(component["name"]) for component in components]
    ids = [str(component["component_id"]) for component in components]
    if names != list(ground_truth["component_names"]) or set(ground_truth["S_units"]) != {MOLAR_UNITS}:
        raise RuntimeError("mixture ground truth does not match its recipe")

    profile = np.vstack(
        [evaluate_catmull_rom_ppm(_profile_points(c), n_samples=int(settings["n_samples"])) for c in components]
    ).T
    if not np.array_equal(profile, mixture_C):
        raise RuntimeError("stored mixture concentrations do not follow the recipe's concentration profile")
    regenerated = _synthesize(
        epsilon=mixture_S,
        wavenumber=wavenumber,
        names=names,
        concentration_ppm=profile,
        settings=settings,
        noise_sigma_au=float(settings["noise_sigma_au"]),
        seed=int(settings["seed"]),
    )
    if not np.allclose(regenerated, mixture_X, rtol=0.0, atol=1e-12):
        raise RuntimeError("stored mixture absorbance is not reproducible from its recipe")

    with np.load(library_path, allow_pickle=False) as library:
        library_truth = json.loads(str(library["ground_truth_json"]))
        library_axis = np.asarray(library["wavenumber"], dtype=np.float64)
        library_S = np.asarray(library["S"], dtype=np.float64)
    if set(library_truth["S_units"]) != {MOLAR_UNITS}:
        raise RuntimeError("existing library pure spectra are not molar absorption coefficients")
    library_names = list(library_truth["component_names"])
    decoy_epsilon = []
    for component_id, name in DECOYS:
        row = library_names.index(name)
        if library_truth["component_ids"][row] != component_id:
            raise RuntimeError(f"existing library row for {name} is not {component_id}")
        spectrum = np.interp(wavenumber, library_axis, library_S[row], left=0.0, right=0.0)
        if hashlib.sha256(spectrum.astype("<f8").tobytes()).hexdigest() != DECOY_SPECTRUM_SHA256[component_id]:
            raise RuntimeError(f"{name} decoy spectrum differs from the pinned source")
        decoy_epsilon.append(spectrum)

    all_names = names + [name for _, name in DECOYS]
    all_ids = ids + [component_id for component_id, _ in DECOYS]
    epsilon = np.vstack([mixture_S, np.vstack(decoy_epsilon)])
    reference_ppm = np.asarray(
        [float(c["concentration_max_ppm"]) for c in components] + [DECOY_REFERENCE_PPM] * len(DECOYS)
    )
    absorbance = _synthesize(
        epsilon=epsilon,
        wavenumber=wavenumber,
        names=all_names,
        concentration_ppm=np.diag(reference_ppm),
        settings=settings,
        noise_sigma_au=0.0,
        seed=0,
    )

    conditions = {
        "pathlength_cm": float(settings["pathlength_cm"]),
        "temperature_k": float(settings["temperature_k"]),
        "pressure_atm": float(settings["pressure_atm"]),
    }
    library_recipe = {
        "version": 2,
        "created_at": CREATED_AT,
        "settings": {
            "source": "hitran",
            "library_role": "pure_component_library",
            "derived_from": mixture_path.name,
            "derived_from_recipe_fingerprint": recipe.get("fingerprint"),
            "builder": "scripts/build_atmospheric_benchmark_library.py",
            "noise_sigma_au": 0.0,
            "resolution_cm1": float(settings["resolution_cm1"]),
            **conditions,
        },
        "components": [
            {
                "id": component_id,
                "name": name,
                "source": "hitran",
                "reference_concentration_ppm": float(ppm),
                "in_mixtures": index < len(names),
                "pure_spectrum_origin": (
                    f"{mixture_path.name} ground-truth S row {index}"
                    if index < len(names)
                    else "previous library molar absorption coefficient, linearly resampled to the mixture grid"
                ),
            }
            for index, (component_id, name, ppm) in enumerate(zip(all_ids, all_names, reference_ppm))
        ],
        "wavenumber": {
            "min": float(wavenumber[0]),
            "max": float(wavenumber[-1]),
            "n_points": int(wavenumber.size),
            "units": "cm^-1",
        },
    }
    truth = {
        "role": "pure_component_library",
        "C_units": "ppm",
        "S_units": [MOLAR_UNITS] * len(all_names),
        "component_ids": all_ids,
        "component_names": all_names,
        "reference_concentration_ppm": reference_ppm.tolist(),
        "reference_conditions": conditions,
        "grid": {
            "units": "cm^-1",
            "min": float(wavenumber[0]),
            "max": float(wavenumber[-1]),
            "step": float(np.median(np.diff(wavenumber))),
            "n_points": int(wavenumber.size),
        },
    }
    metadata = {
        "title": "Spectra Scientific Synthetic FTIR Component Library",
        "source": "synthetic_reference",
        "synthesis_source": "hitran",
        "x_title": "Wavenumber",
        "x_units": "cm^-1",
        "y_title": "Library species",
        "data_quantity": "Absorbance",
        "value_units": "absorbance",
        "data_role": "X_spectra",
        "is_time_series": False,
        "library_role": "pure_component_library",
    }
    return {
        "spectra_sherpa_synthetic": np.asarray(SYNTHETIC_NPZ_SIGNATURE),
        "X": absorbance,
        "wavenumber": wavenumber,
        "C": np.diag(reference_ppm),
        "S": epsilon,
        "sample_labels": np.asarray(all_names),
        "feature_units": np.asarray("cm^-1"),
        "recipe_json": np.asarray(json.dumps(library_recipe, sort_keys=True)),
        "units": np.asarray("absorbance"),
        "metadata_json": np.asarray(json.dumps(metadata, sort_keys=True)),
        "ground_truth_json": np.asarray(json.dumps(truth, sort_keys=True)),
    }


def _same(left: dict[str, np.ndarray], right: dict[str, np.ndarray]) -> list[str]:
    differences = []
    for key in sorted(set(left) | set(right)):
        if key not in left or key not in right:
            differences.append(key)
            continue
        a, b = np.asarray(left[key]), np.asarray(right[key])
        if a.dtype.kind == "f" or b.dtype.kind == "f":
            if a.shape != b.shape or not np.allclose(a, b, rtol=0.0, atol=1e-12):
                differences.append(key)
        elif a.shape != b.shape or not np.array_equal(a, b):
            differences.append(key)
    return differences


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="verify the bundled library matches a fresh build")
    args = parser.parse_args(argv)

    arrays = build_library()
    if args.check:
        with np.load(LIBRARY_PATH, allow_pickle=False) as bundled:
            current = {key: bundled[key] for key in bundled.files}
        differences = _same(current, arrays)
        if differences:
            print(f"{LIBRARY_PATH.name} is stale: {', '.join(differences)}", file=sys.stderr)
            return 1
        print(f"{LIBRARY_PATH.name} matches a fresh build")
        return 0
    with tempfile.NamedTemporaryFile(dir=SYNTHETIC_DIR, suffix=".npz", delete=False) as handle:
        temporary = Path(handle.name)
    try:
        np.savez_compressed(temporary, **arrays)
        temporary.replace(LIBRARY_PATH)
    finally:
        temporary.unlink(missing_ok=True)
    print(f"wrote {LIBRARY_PATH.relative_to(PACKAGE_ROOT)} {arrays['X'].shape}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
