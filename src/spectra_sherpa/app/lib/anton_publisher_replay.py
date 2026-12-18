"""Run the Anton 532 notebook protocol on verified publisher rows."""

from __future__ import annotations

import hashlib
import json
from decimal import ROUND_HALF_UP, Decimal

import numpy as np
import scipy
import sklearn
from scipy.optimize import minimize
from scipy.signal import savgol_filter
from sklearn.metrics import r2_score

from spectra_sherpa.app.lib.axes import SampleAxis, SpectralAxis
from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset, TargetContext
from spectra_sherpa.app.services.dag.nodes.data.split_planner import (
    plan_train_test_split,
)
from spectra_sherpa.core.specimen_independence import independence_violations
from spectra_sherpa.sdk.deployment import DEPLOYMENT_INPUT_SCHEMA


def printed_r2(value: float) -> str:
    """Compare to Table 2 once, using the unrounded pooled result."""
    return str(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def publisher_msc(signals: np.ndarray, reference: np.ndarray) -> np.ndarray:
    """Apply the author's negative-intensity penalty against a training-only mean."""

    def correct(spectrum: np.ndarray) -> np.ndarray:
        def objective(parameters: np.ndarray) -> float:
            offset, slope = parameters
            if slope <= 0 or not np.isfinite(parameters).all():
                return np.inf
            residual = spectrum - (offset + slope * reference)
            corrected = (spectrum - offset) / slope
            return float(np.mean(residual**2) + 1e6 * np.count_nonzero(corrected < 0))

        result = minimize(objective, [0.0, 1.0], method="Nelder-Mead", options={"maxiter": 3000, "maxfev": 6000})
        offset, slope = result.x
        if not result.success or not np.isfinite([offset, slope, result.fun]).all() or slope <= 0:
            raise ValueError("Anton 532 MSC did not converge to a finite fit with positive slope")
        corrected = (spectrum - offset) / slope
        if not np.isfinite(corrected).all():
            raise ValueError("Anton 532 MSC produced non-finite corrected intensities")
        return corrected

    return np.stack([correct(spectrum) for spectrum in signals])


def publisher_split(table: dict, signals: np.ndarray, actual: np.ndarray, fold: int):
    folds = table["source_fold"]
    issues = independence_violations(
        table,
        n_samples=len(folds),
        target_type="continuous",
        groups=folds,
        split_method="group_holdout",
    )
    if issues:
        raise ValueError(issues[0].message)
    return plan_train_test_split(signals, actual, method="group_holdout", groups=folds, held_out_groups=[fold])


def sherpa_pls_workflow(components: int, scale: bool):
    from spectra_sherpa.sdk.workflow import workflow_spec

    sources = [
        {
            "node_id": name,
            "node_type": "deploy.input",
            "parameters": {
                "stream_name": name,
                "schema_version": DEPLOYMENT_INPUT_SCHEMA,
            },
        }
        for name in ("calibration", "validation")
    ]
    return workflow_spec(
        nodes=[
            *sources,
            {
                "node_id": "fit",
                "node_type": "model.fitted_pls",
                "parameters": {"n_components": components, "scale": scale},
            },
            {"node_id": "apply", "node_type": "model.apply_fitted_pls"},
        ],
        edges=[
            {"from_node_id": "calibration", "to_node_id": "fit"},
            {"from_node_id": "validation", "to_node_id": "apply"},
            {
                "from_node_id": "fit",
                "to_node_id": "apply",
                "from_output": "fitted_state",
                "to_input": "fitted_state",
            },
        ],
    )


def evaluate(prepared, actual, specimens, wells, expected, *, solver_control=None):
    from spectra_sherpa.sdk.runtime import execute_workflow

    table = prepared.sample_axis.sample_table
    folds = np.asarray(table["source_fold"])
    ids = table["sample_id"]
    signals = prepared.X.astype(np.float32)
    axis = prepared.get_feature_axis().values
    targets = list(expected["r_squared"])
    provenance = prepared.get_extra("reference.publisher_fold_source")
    table = {**table, "specimen_id": specimens}
    sherpa_predictions = np.full(actual.shape, np.nan)
    author_solver_predictions = np.full(actual.shape, np.nan) if solver_control is not None else None
    components, scale = expected["pls_components"], expected["pls_scale"]
    workflow = sherpa_pls_workflow(components, scale)
    spec_axis = SpectralAxis(values=axis, units="cm⁻¹")
    fold_receipts = []
    for fold in range(len(expected["fold_sizes"])):
        partition = publisher_split(table, signals, actual, fold)
        train, validate = partition.train_indices, partition.test_indices
        if not np.array_equal(validate, np.flatnonzero(folds == fold)) or not np.array_equal(
            train, np.flatnonzero(folds != fold)
        ):
            raise ValueError("Sherpa's partition does not match the exact publisher fold")
        corrected = publisher_msc(signals, signals[train].mean(axis=0))
        spectral_input = savgol_filter(corrected, axis=1, **expected["savgol"])
        # Bind the verified observation IDs to the model inputs. Fold and
        # specimen authority stays in the split proof and the retained receipt.
        axes = {
            label: SampleAxis(sample_table={"sample_id": [ids[i] for i in indices]})
            for label, indices in (("calibration", train), ("validation", validate))
        }
        calibration = SherpaDataset(
            X=spectral_input[train],
            feature_axis=spec_axis,
            sample_axis=axes["calibration"],
            target=actual[train],
            target_context=TargetContext(target_type="continuous", target_names=targets, target_units="g/L"),
        )
        validation = SherpaDataset(
            X=spectral_input[validate],
            feature_axis=spec_axis,
            sample_axis=axes["validation"],
        )
        execution = execute_workflow(
            workflow,
            deployment_inputs={"calibration": calibration, "validation": validation},
        )
        sherpa_predictions[validate] = execution.output("apply")
        if solver_control is not None:
            author_solver_predictions[validate] = solver_control(
                spectral_input[train], actual[train], spectral_input[validate], components, scale
            )
        identity = execution.output("apply", "prediction_identity")
        if identity["sample_ids"] != [ids[i] for i in validate]:
            raise ValueError("Sherpa prediction custody differs from the held-out sample IDs")
        fold_receipts.append(
            {
                "fold": fold,
                "partition": partition.as_dict(),
                "calibration_ids": [ids[i] for i in train],
                "validation_identity": identity,
                "dataset_content_digests": dict(execution.dataset_content_digests),
                "validation_predictions": sherpa_predictions[validate].tolist(),
            }
        )
    if not np.isfinite(sherpa_predictions).all() or (
        author_solver_predictions is not None and not np.isfinite(author_solver_predictions).all()
    ):
        raise ValueError("A publisher observation is missing a finite out-of-fold prediction")

    sherpa_r2 = r2_score(actual, sherpa_predictions, multioutput="raw_values")
    control_r2 = r2_score(actual, author_solver_predictions, multioutput="raw_values") if solver_control else None
    metrics = []
    for i, name in enumerate(targets):
        published = expected["r_squared"][name]
        delta = Decimal(str(sherpa_r2[i])) - Decimal(published)
        metrics.append(
            {
                "target": name,
                "published_r2": published,
                "sherpa_r2": float(sherpa_r2[i]),
                **({"author_solver_control_r2": float(control_r2[i])} if control_r2 is not None else {}),
                "delta": float(delta),
                "printed_r2": printed_r2(sherpa_r2[i]),
                "printed_match": printed_r2(sherpa_r2[i]) == published,
            }
        )
    return {
        "publication": expected["doi"],
        "role": "pooled out-of-fold comparison across all 270 spectra; no independent holdout",
        "fold_sizes": expected["fold_sizes"],
        "bands": int(len(axis)),
        "protocol": {
            "spectral_range_cm_inverse": [float(axis[0]), float(axis[-1])],
            "scatter_correction": "publisher MSC with training-fold reference",
            "savgol": expected["savgol"],
            "pls_components": components,
            "pls_scale": scale,
            "rounding": "ROUND_HALF_UP to two decimal places",
            "publisher_revision": expected["publisher_revision"],
        },
        "metrics": metrics,
        "environment": {
            "numpy": np.__version__,
            "scipy": scipy.__version__,
            "scikit_learn": sklearn.__version__,
        },
        "provenance": provenance,
        "status": "Fold replay only",
        "printed_matches": sum(m["printed_match"] for m in metrics),
        "publication_policy": "Single-instrument PLS, Table 2, agreement at printed precision only",
        "publication_policy_reference": "docs/workflow-templates/publications.md",
        "population_scope": "54 acquisition wells; independence of cultivations is unestablished.",
        "specimens": len(wells),
    }, {
        "workflow": workflow.as_dict(),
        "wells": wells,
        "sample_folds": [
            {"sample_id": sid, "specimen_id": specimen, "source_fold": int(fold)}
            for sid, specimen, fold in zip(ids, specimens, folds, strict=True)
        ],
        "runs": fold_receipts,
    }


def verify_local_receipt(reopened: dict, expected: dict) -> None:
    if reopened != expected:
        raise ValueError("The saved prediction and fold receipt could not be reopened exactly")
    verify_fold_evidence(reopened)


def verify_fold_evidence(reopened: dict) -> None:
    record = _publisher_record()
    rows = record["rows"]
    members = reopened["sample_folds"]
    assignments = {row["sample_id"]: row["source_fold"] for row in members}
    if (
        len(members) != len(rows)
        or assignments.keys() != rows.keys()
        or any(
            type(row["source_fold"]) is not int
            or [row["specimen_id"], row["source_fold"]] != rows[row["sample_id"]][1:3]
            for row in members
        )
    ):
        raise ValueError("Anton 532 membership differs from the pinned acquisition wells and folds")
    runs = reopened["runs"]
    sizes = record["expected"]["fold_sizes"]
    if (
        len(runs) != len(sizes)
        or any(type(r["fold"]) is not int for r in runs)
        or {r["fold"] for r in runs} != set(range(len(sizes)))
    ):
        raise ValueError("Anton 532 requires exactly one receipt per publisher fold")
    verified = set()
    for run in reopened["runs"]:
        identity = run["validation_identity"]
        responses = list(record["expected"]["r_squared"])
        if identity.get("response_identity") != {"names": responses, "units": ["g/L"] * len(responses)}:
            raise ValueError("Anton 532 prediction responses differ from the publisher targets")
        ids = identity["sample_ids"]
        expected_ids = {sid for sid, fold in assignments.items() if fold == run["fold"]}
        if (
            len(ids) != sizes[run["fold"]]
            or set(ids) != expected_ids
            or len(run["calibration_ids"]) != len(rows) - len(ids)
            or set(run["calibration_ids"]) != assignments.keys() - expected_ids
        ):
            raise ValueError("The retained partition differs from the publisher fold labels")
        numeric = np.asarray(run["validation_predictions"], dtype="<f8")
        if (
            numeric.shape != (len(ids), len(record["expected"]["r_squared"]))
            or not np.isfinite(numeric).all()
            or numeric.shape != tuple(identity["shape"])
            or hashlib.sha256(numeric.tobytes()).hexdigest() != identity["prediction_sha256"]
        ):
            raise ValueError("The retained predictions differ from Sherpa's output receipt")
        verified.update(ids)
    if verified != assignments.keys():
        raise ValueError("The retained predictions do not cover the original cohort")


def _publisher_record():
    from importlib.resources import files

    payload = files("spectra_sherpa").joinpath("data/publication_protocols/anton-532.json").read_bytes()
    if hashlib.sha256(payload).hexdigest() != "7748c896b85e7dda28e2d52da548b33e4bf09cf328abc7d1dd5249b93fc26674":
        raise ValueError("Anton 532 publisher companion checksum mismatch")
    return json.loads(payload)


ANTON_TEMPLATE = "anton-532-publisher-fold-pls"
ANTON_DATASET = "prepared-bioprocess-analytes-anton-532"


def _study_reference(record):
    """Identify the exact observation deposit separately from the fold provider."""
    return {
        "template_id": ANTON_TEMPLATE,
        "template_revision": 1,
        "source_node_id": "evaluation",
        "dataset_id": ANTON_DATASET,
        "dataset_version": "84761d16f33c086e7127f5162f5dcc9b72b3ad87",
        "source_sha256": record["expected"]["member_sha256"],
        "claim_id": "lange-2025-anton-532-table-2-pls",
        "claim_revision": 1,
    }


def verified_study_output(output):
    """Require the exact bundled observation and publisher fold identities together."""
    record = _publisher_record()
    reference = _study_reference(record)
    if (
        output.get("study_reference") != reference
        or output.get("provenance") != record["source"]
        or output.get("publication") != record["expected"]["doi"]
        or output.get("status") != "Fold replay only"
    ):
        return None
    return reference


def checked_study_reference(*, check_bytes: bool):
    from spectra_sherpa.app.lib.local_example_pack import _prepared_example, verified_example_bytes

    root, example = _prepared_example(ANTON_DATASET)
    (member,) = example.files
    source = member.fold_source()
    record = _publisher_record()
    reference = _study_reference(record)
    if (
        example.source_version != reference["dataset_version"]
        or source is None
        or source.model_dump() != record["source"]
        or member.publisher_folds.by_sample_id != {sid: row[2] for sid, row in record["rows"].items()}
    ):
        raise ValueError("Anton 532 requires the pinned observation deposit and publisher folds")
    if check_bytes:
        verified_example_bytes(root / member.name, reference["source_sha256"])
    return reference


def replay_bundled_cohort():
    """Replay only the fixed, unfiltered reference cohort. No project files are read."""
    from spectra_sherpa.app.lib.local_example_pack import prepared_example_view

    record = _publisher_record()
    reference = checked_study_reference(check_bytes=False)
    data = prepared_example_view(ANTON_DATASET)
    if data.get_extra("reference.publisher_fold_source") != record["source"]:
        raise ValueError("Anton 532 fold provenance changed")
    table = data.sample_axis.sample_table
    ids = table["sample_id"]
    if len(ids) != 270 or len(set(ids)) != 270 or set(ids) != record["rows"].keys():
        raise ValueError("Anton 532 requires the complete 270-scan publisher cohort")
    actual, specimens = [], []
    for sid, x, glucose, fold in zip(
        ids, data.X, np.asarray(data.target).reshape(-1), table["source_fold"], strict=True
    ):
        digest, specimen, source_fold, targets = record["rows"][sid]
        if (
            hashlib.sha256(x.astype("<f4").tobytes()).hexdigest() != digest
            or len(targets) != len(record["expected"]["r_squared"])
            or not np.isfinite(targets).all()
            or targets[0] != np.float32(glucose)
            or fold != source_fold
        ):
            raise ValueError("Anton 532 source row differs from the verified publisher acquisition")
        actual.append(targets)
        specimens.append(specimen)
    summary, receipt = evaluate(
        data, np.asarray(actual, dtype=np.float32), specimens, record["wells"], record["expected"]
    )
    verify_fold_evidence(receipt)
    summary["study_reference"] = reference
    return summary, receipt
