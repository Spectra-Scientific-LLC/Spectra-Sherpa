"""Fit synthetic NIR spectra with PLS, then round-trip a separate canonical SDK workflow."""

import json

import numpy as np

import spectra_sherpa.sdk as ss
from spectra_sherpa.examples.canonical_workflow import build_workflow, example_dataset


def main() -> None:
    rng = np.random.default_rng(11)
    axis = np.linspace(4000.0, 10000.0, 120)
    concentration = rng.uniform(0.0, 10.0, size=48)
    band_analyte = np.exp(-0.5 * ((axis - 5200.0) / 150.0) ** 2)
    band_background = np.exp(-0.5 * ((axis - 7000.0) / 220.0) ** 2)
    background = rng.uniform(0.0, 1.0, size=concentration.shape[0])
    X = (
        concentration[:, None] * band_analyte
        + background[:, None] * band_background
        + 0.005 * rng.normal(size=(48, 120))
    )
    dataset = ss.data.from_array(X, x=axis, units="cm-1")
    result = ss.regression.pls(dataset, y=concentration, n_components=2)
    summary = result.summary()
    assert summary["model_type"] == "PLS"
    assert summary["n_components"] == 2
    assert summary["n_samples"] == 48
    assert summary["n_features"] == 120

    workflow = build_workflow()
    reopened = ss.workflow.WorkflowSpec.from_dict(json.loads(json.dumps(workflow.as_dict())))
    execution = ss.runtime.execute_workflow(reopened, deployment_inputs={"quickstart-spectra": example_dataset()})
    visualization = dict(execution.output("plot", "visualization"))
    assert visualization["data"]
    print(
        json.dumps(
            {"pls": summary, "workflow_nodes": sorted(execution.results), "plot_traces": len(visualization["data"])},
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
