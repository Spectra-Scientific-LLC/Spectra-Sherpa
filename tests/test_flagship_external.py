"""Opt-in application checks. Freeze all arms before scoring, then reopen in a fresh process."""

import hashlib
import json
import os
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pytest

from spectra_sherpa.app.lib.reference_materialization import materialize_reference_member
from spectra_sherpa.app.lib.sample_identity import sample_ids
from spectra_sherpa.app.services.dag.nodes.data.split_planner import bind_split_target
from spectra_sherpa.app.services.dag.nodes.transfer._core import admit_paired_spectra, paired_specimen_ids
from spectra_sherpa.app.services.run_output_retention import OutputEvidence, read_output, retain_output
from tests.test_accessible_template_execution_matrix import _executor

ROOT = os.environ.get("SHERPA_REPLAY_ROOT")
ARCHIVES = os.environ.get("SHERPA_BENCHMARK_ARCHIVES")
DATA = Path(__file__).resolve().parents[1] / "src/spectra_sherpa/data"
REGISTRY = json.loads((DATA / "reference_artifacts_v2.json").read_text(encoding="utf-8"))
STOCK = dict(
    component_fit_mode="one_standard_error", component_cv_folds=5, component_curve_max=10, n_components=3, scale=False
)


def source(directory, filename, key, target):
    (projection,) = [p for p in REGISTRY["projections"] if p["projection_id"] == f"public-{key}-v1"]
    (artifact,) = [a for a in REGISTRY["artifacts"] if a["artifact_id"] == projection["artifact_id"]]
    archive = Path(ARCHIVES) / filename
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == artifact["sha256"]
    (member,) = artifact["members"]
    with ZipFile(archive) as z:
        data = z.read(member["path"])
    assert hashlib.sha256(data).hexdigest() == member["sha256"]
    path = directory / Path(member["path"]).name
    path.write_bytes(data)
    d = materialize_reference_member(path, projection["projection_id"]).dataset
    d.target_context = d.target_context.model_copy(update={"selected_target": target})
    d.target, d.target_context = bind_split_target(d, None)
    return d


def yeast():
    import spectra_sherpa.sdk.data as sd

    bundle = DATA / "release_reference_datasets"
    (fixture,) = [
        entry
        for entry in json.loads((bundle / "examples.json").read_text(encoding="utf-8"))["examples"]
        if entry["id"] == "prepared-yeast-bioreactor-fermentation"
    ]
    (file,) = fixture["files"]
    assert hashlib.sha256((bundle / file["name"]).read_bytes()).hexdigest() == file["sha256"]
    raw = sd.read(bundle / file["name"], y="Ethanol")
    table = raw.sample_axis.sample_table
    batches = np.array(table["analysis_group"])
    train = np.isin(batches, ["B1", "B2", "B3"])
    b4 = batches == "B4"
    assert train.sum() == 38 and b4.sum() == 13
    assert np.array_equal(train, np.array(table["source_partition"]) == "train")
    assert np.array_equal(b4, np.array(table["source_partition"]) == "val")
    assert np.all(raw.sample_axis.include_mask[train]) and not raw.sample_axis.include_mask[b4].any()
    # Separate prediction-only projection of the publisher validation rows, never the fit input.
    application = raw[b4, :]
    assert set(application.sample_axis.exclusion_reasons) == {"Original validation reserved"}
    application.sample_axis = application.sample_axis.model_copy(
        update={"include_mask": np.ones(13, dtype=bool), "exclusion_reasons": None}
    )
    assert application.sample_axis.include_mask.all()
    assert not raw.sample_axis.include_mask[b4].any()
    return raw[train, :], {"B4": application}


# FACSS 2008 slides 9–11. Reconstructed split and standards remain fixed across arms.
CORN_ARMS = ("corn_pds5", "corn_snv_before", "corn_snv_after")
SUBSET_EXCLUSIONS = (11, 145, 267, 294, 295, 313, 341, 342, 343)


def cohorts(case, directory):
    if case == "yeast":
        return yeast()
    if case in ("corn", "corn_pds", *CORN_ARMS):
        instruments = [
            source(directory, "corn.mat_.zip", f"corn-{name}-moisture", "Moisture") for name in ("m5", "mp5", "mp6")
        ]
        train = instruments[0][:60, :]
        for d in instruments[1:]:
            admit_paired_spectra(instruments[0], d, require_common_axis=True)
            np.testing.assert_array_equal(instruments[0].target, d.target)
        tests = {key: d[60:, :] for key, d in zip(("M5", "MP5", "MP6"), instruments)}
        assert all(paired_specimen_ids(t) == paired_specimen_ids(tests["M5"]) for t in tests.values())
        if case in ("corn_pds", *CORN_ARMS):
            del tests["M5"]
        return train, tests
    if case in ("diesel", "diesel_hl", "diesel_full"):
        low, other, high = [
            source(directory, "d4052gatest.zip", f"diesel-{prefix}d4052", "D4052 density")
            for prefix in ("", "low-level-b-", "high-level-")
        ]
        if case == "diesel_full":
            # Teófilo et al., Table I. Archive d_sd matrices already contain first derivatives.
            assert (low.X.shape, other.X.shape) == ((122, 401), (121, 401))
            return low, {"low_b": other}
        if case == "diesel_hl":
            from spectra_sherpa.app.lib.collection_assembly import CollectionMember, assemble_collection
            from spectra_sherpa.app.lib.export_artifact import build_export_artifact

            members = []
            for name, part in [("hl.csv", high), ("a.csv", low)]:
                content = build_export_artifact(part, filename=name, format="portable_csv")["content"].encode()
                members.append(CollectionMember(part, name, len(content), hashlib.sha256(content).hexdigest()))
            combined = assemble_collection(members, title="D4052 HL + A")
            assert combined.n_samples == 142 and other.n_samples == 121
            np.testing.assert_array_equal(combined.target, np.concatenate([high.target, low.target]))
            return combined, {"low_b": other}
        return low, {"low_b": other, "high": high}
    parts = {}
    for role in ("cal", "validation", "test"):
        left, right = [
            source(directory, "nir_shootout_2002.mat_.zip", f"nir-shootout-{role}{i}-assay", "Assay") for i in [1, 2]
        ]
        assert paired_specimen_ids(left) == paired_specimen_ids(right)
        np.testing.assert_array_equal(left.target, right.target)
        parts[role] = right if case == "tablet_bandmsc2_2" else left
    if case == "tablet_screen_2":
        # Sensitivity only. Miller Fig. 2, |Y residual| > 10 or Q > 2e-5.
        # The publication does not identify its final exclusions. Never filter the test set.
        excluded = {19, 122, 125, 126, 127, 150}
        train = parts["cal"]
        assert train.n_samples == 155
        parts["cal"] = train[[i for i in range(155) if i + 1 not in excluded], :]
        assert parts["cal"].n_samples == 149
    if case in {"tablet_literature_2", "tablet_glsw_2", "tablet_glswcv_2", "tablet_glswref_2"}:
        # Secondary population sensitivity. Analytical Sciences 36 (2020), doi:10.2116/analsci.19P283.
        # Score the complete test set alongside the reduced population.
        train, test = parts["cal"], parts["test"]
        assert (train.n_samples, test.n_samples) == (155, 460)
        excluded_train = {19, 122, 126, 127}
        excluded_test = SUBSET_EXCLUSIONS
        parts["cal"] = train[[i for i in range(155) if i + 1 not in excluded_train], :]
        parts["subset"] = test[[i for i in range(460) if i + 1 not in excluded_test], :]
        assert (parts["cal"].n_samples, parts["subset"].n_samples) == (151, 451)
    return parts.pop("cal"), parts


def transfer_standards(directory, train, populations):
    standards = {}
    for role, test in populations.items():
        secondary = source(directory, "corn.mat_.zip", f"corn-{role.lower()}-moisture", "Moisture")[:60, :]
        admit_paired_spectra(train, secondary, require_common_axis=True)
        assert set(paired_specimen_ids(secondary)).isdisjoint(paired_specimen_ids(test))
        np.testing.assert_array_equal(train.target, secondary.target)
        standards[role + "_standards"] = secondary
    return standards


def graph(case, roles, *, alpha=0.01):
    nodes = []
    edges = []

    def add(name, typ, **params):
        nodes.append(dict(node_id=name, node_type=typ, parameters=params))
        return name

    def edge(a, b, out="default", port="default"):
        edges.append(dict(from_node_id=a, to_node_id=b, from_output=out, to_input=port))

    components = 2 if case in ("yeast", "msc") else None
    if case in CORN_ARMS:
        components = 9 if case == "corn_pds5" else 6
    if case == "diesel_full":
        components = 6
    method = case
    if case.startswith("tablet_"):
        _, method, count = case.split("_")
        components = int(count)
    band = method in {"bandraw", "bandmsc", "screen", "bandmsc2", "literature", "glsw", "glswcv", "glswref"}

    def preprocess(key):
        src = add(key, "data.file_load")
        if band:
            clip = add(key + "_clip", "preprocess.clip_range", minimum=1100.0, maximum=1650.0, exclude_range=False)
            edge(src, clip)
            src = clip
        if method in {"msc", "bandmsc", "screen", "bandmsc2", "literature", "glsw", "glswcv", "glswref"}:
            dst = add(key + "_msc", "preprocess.msc", reference_method="mean")
            edge(src, dst)
            if key != "train":
                edge("train_clip" if band else "train", dst, port="reference")
            if method in {"glsw", "glswcv", "glswref"}:
                weighted = add(key + "_glsw", "preprocess.y_gradient_glsw", alpha=alpha)
                edge(dst, weighted)
                if key != "train":
                    edge("train_msc", weighted, port="reference")
                return weighted
            return dst
        if method in {"d1", "d2", "d2snv"}:
            derivative = add(
                key + "_der", "preprocess.derivative", method="savitzky_golay", size=15, order=2, deriv=method[1]
            )
            edge(src, derivative)
            src = derivative
        if method in {"snv", "d2snv"}:
            norm = add(key + "_norm", "preprocess.normalize", method="snv")
            edge(src, norm)
            return norm
        if case == "derivative":
            dst = add(key + "_sg", "preprocess.derivative", method="savitzky_golay", size=15, order=2, deriv="1")
            edge(src, dst)
            return dst
        if case == "yeast":
            clip = add(key + "_clip", "preprocess.clip_range", minimum=450.0, maximum=1800.0, exclude_range=False)
            dst = add(key + "_emsc", "preprocess.emsc", reference_method="mean", poly_order=2)
            edge(src, clip)
            edge(clip, dst)
            if key != "train":
                edge("train_clip", dst, port="reference")
            return dst
        return src

    def snv(src):
        dst = add(src + "_snv", "preprocess.normalize", method="snv")
        edge(src, dst)
        return dst

    fit = preprocess("train")
    if case in ("corn_snv_before", "corn_snv_after"):
        fit = snv(fit)
    model = add("model", "model.fitted_pls", **(dict(n_components=components, scale=False) if components else STOCK))
    edge(fit, model)
    for role in roles:
        data = preprocess(role)
        if case in ("corn_pds", *CORN_ARMS):
            secondary = add(role + "_standards", "data.file_load")
            primary = "train"
            if case == "corn_snv_before":
                primary, secondary, data = fit, snv(secondary), snv(data)
            transfer = add(role + "_pds", "transfer.pds", half_window=2 if case in CORN_ARMS else 5, n_components=1)
            edge(primary, transfer, port="X_primary")
            edge(secondary, transfer, port="X_secondary")
            apply = add(role + "_corrected", "transfer.apply_fitted")
            edge(data, apply)
            edge(transfer, apply, "fitted_state", "fitted_state")
            data = snv(apply) if case == "corn_snv_after" else apply
        pred = add(role + "_predict", "model.predict_regression")
        edge(data, pred)
        edge(model, pred, "fitted_state", "fitted_state")
        score = add(role + "_score", "diagnostics.labeled_regression_evaluator")
        edge(pred, score)
        edge(role, score, "target", "y_true")
        edge(role, score, port="sample_context")
    return {"slug": case, "template_data": {"nodes": nodes, "edges": edges}}


@pytest.mark.skipif(not ROOT, reason="Opt-in external role checks")
@pytest.mark.parametrize("case", ["yeast", "corn", "diesel", "stock", "derivative"])
@pytest.mark.asyncio
async def test_application(case, tmp_path):
    from spectra_sherpa.app.core.config import settings

    root = Path(ROOT).resolve() / ("application-" + case)
    previous = settings.data_dir
    object.__setattr__(settings, "data_dir", root)
    try:
        index = root / "results.json"
        if os.environ.get("SHERPA_REOPEN") == "1":
            record = read_output(1, OutputEvidence.model_validate_json(index.read_text()))
        else:
            root.mkdir(parents=True, exist_ok=False)
            train, tests = cohorts(case, tmp_path)
            config = graph(case, tests)
            executor = _executor(config, root)
            for key, d in {"train": train, **tests}.items():
                executor.inject_result(key, {"default": d, "target": d.target})
            out = await executor.execute()
            record = {"fit_ids": sample_ids(train), "graph": config, "scores": {}}
            for key, d in tests.items():
                np.testing.assert_array_equal(train.feature_axis.values, d.feature_axis.values)
                assert train.feature_axis.units == d.feature_axis.units
                if case == "corn":
                    assert set(paired_specimen_ids(train)).isdisjoint(paired_specimen_ids(d))
                metrics = out[key + "_score"]["default"]
                record["scores"][key] = dict(
                    ids=sample_ids(d),
                    observed=np.ravel(d.target).tolist(),
                    predicted=np.ravel(out[key + "_predict"]["default"]).tolist(),
                    **{k: metrics[k] for k in ("rmse", "bias", "r2", "n_samples")},
                )
            evidence = retain_output(1, record)
            assert evidence.state == "exact"
            index.write_text(evidence.model_dump_json())
        for key, row in record["scores"].items():
            obs = np.array(row["observed"])
            error = np.array(row["predicted"]) - obs
            assert len(set(row["ids"])) == row["n_samples"] == len(obs)
            assert set(record["fit_ids"]).isdisjoint(row["ids"])
            np.testing.assert_allclose(
                [row["rmse"], row["bias"], row["r2"]],
                [np.sqrt(np.mean(error**2)), error.mean(), 1 - np.mean(error**2) / obs.var()],
                rtol=0,
                atol=1e-9,
            )
            print(case, key, len(obs), row["rmse"], row["bias"], row["r2"])
    finally:
        object.__setattr__(settings, "data_dir", previous)


@pytest.mark.skipif(not ROOT or os.environ.get("SHERPA_REOPEN") != "1", reason="Reads previously scored arms")
def test_paired_shootout():
    from spectra_sherpa.app.core.config import settings

    previous = settings.data_dir
    records = []
    try:
        for arm in ("stock", "derivative"):
            root = Path(ROOT).resolve() / ("application-" + arm)
            object.__setattr__(settings, "data_dir", root)
            evidence = OutputEvidence.model_validate_json((root / "results.json").read_text())
            records.append(read_output(1, evidence))
    finally:
        object.__setattr__(settings, "data_dir", previous)
    a, b = records
    assert a["fit_ids"] == b["fit_ids"] and len(set(a["fit_ids"])) == 155
    for key, count in [("test", 460), ("validation", 40)]:
        left, right = a["scores"][key], b["scores"][key]
        assert left["ids"] == right["ids"] and len(left["ids"]) == count
        assert left["observed"] == right["observed"]
        print(key, {name: right[name] - left[name] for name in ("rmse", "bias", "r2")})
    assert set(a["scores"]["validation"]["ids"]).isdisjoint(a["scores"]["test"]["ids"])


@pytest.mark.skipif(not ARCHIVES, reason="Requires provider archive")
@pytest.mark.asyncio
async def test_glsw_calibration_only(tmp_path):
    """Freeze alpha on calibration folds only, fitting MSC, GLSW and PLS within each fold."""
    calibration = source(tmp_path, "nir_shootout_2002.mat_.zip", "nir-shootout-cal1-assay", "Assay")
    train = calibration[[i for i in range(155) if i + 1 not in {19, 122, 126, 127}], :]
    folds = np.array_split(np.random.default_rng(20261213).permutation(151), 5)
    scores = {}
    for exponent in range(7):
        alpha = 10.0 ** (-exponent)
        sse = 0.0
        for i, fold in enumerate(folds):
            fit = np.setdiff1d(np.arange(151), fold)
            executor = _executor(graph("tablet_glswcv_2", ["held"], alpha=alpha), tmp_path / f"{exponent}_{i}")
            for key, rows in (("train", fit), ("held", np.sort(fold))):
                d = train[rows.tolist(), :]
                executor.inject_result(key, {"default": d, "target": d.target})
            out = await executor.execute()
            score = out["held_score"]["default"]
            assert score["n_samples"] == len(fold)
            sse += score["rmse"] ** 2 * len(fold)
        scores[alpha] = float(np.sqrt(sse / 151))
        print(alpha, scores[alpha], flush=True)
    # Guard the frozen replay against meaningful changes without demanding an exact argmin.
    assert np.isfinite(list(scores.values())).all()
    assert min(scores.values()) == pytest.approx(2.792, abs=0.01)
    assert scores[1e-5] <= min(scores.values()) + 0.01
