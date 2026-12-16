"""data.train_test_split stratified_quantile: continuous-response stratification by equal-count ranges."""

from __future__ import annotations

import numpy as np
import pytest

from spectra_sherpa.app.services.dag.nodes.data.split_planner import (
    QUANTILE_STRATA,
    plan_train_test_split,
    quantile_strata,
)


def test_quantile_strata_are_equal_count_ranges():
    y = np.arange(100, dtype=float)
    strata = quantile_strata(y)
    assert QUANTILE_STRATA == 5
    assert np.bincount(strata).tolist() == [20, 20, 20, 20, 20]
    assert np.all(np.diff(strata[np.argsort(y)]) >= 0)


def test_tied_responses_merge_strata_instead_of_failing():
    strata = quantile_strata(np.array([1.0] * 8 + [2.0] * 2))
    assert len(np.unique(strata)) == 2


def test_each_range_is_represented_in_the_test_set_in_proportion():
    rng = np.random.default_rng(0)
    y = rng.gamma(2.0, 3.0, size=200)
    X = rng.normal(size=(200, 4))
    plan = plan_train_test_split(X, y, method="stratified_quantile", test_size=0.3, random_seed=7)
    assert plan.test_indices.size == 60
    counts = np.bincount(quantile_strata(y)[plan.test_indices], minlength=5)
    assert counts.tolist() == [12, 12, 12, 12, 12]
    again = plan_train_test_split(X, y, method="stratified_quantile", test_size=0.3, random_seed=7)
    assert again.digest == plan.digest
    other = plan_train_test_split(X, y, method="stratified_quantile", test_size=0.3, random_seed=8)
    assert other.digest != plan.digest


def test_plain_stratified_still_refuses_continuous_targets_and_names_the_alternative():
    y = np.linspace(0.0, 1.0, 40)
    with pytest.raises(ValueError, match="stratified_quantile"):
        plan_train_test_split(np.ones((40, 2)) * y[:, None], y, method="stratified", test_size=0.25)


def test_stratified_quantile_requires_a_numeric_response():
    with pytest.raises(ValueError, match="requires explicit or embedded target"):
        plan_train_test_split(np.ones((10, 2)), None, method="stratified_quantile", test_size=0.3)
    with pytest.raises(ValueError, match="numeric continuous response"):
        plan_train_test_split(
            np.ones((10, 2)), np.array(list("abababcdcd")), method="stratified_quantile", test_size=0.3
        )


def test_split_node_keeps_the_seed_and_test_size_for_stratified_quantile():
    import asyncio

    import spectra_sherpa.app.services.dag.nodes  # noqa: F401
    import spectra_sherpa.sdk.data as sd
    from spectra_sherpa.app.services.dag.node_base import node_registry

    rng = np.random.default_rng(1)
    dataset = sd.from_array(
        rng.normal(size=(60, 5)), samples=[f"s{i}" for i in range(60)], y=rng.gamma(2.0, 2.0, 60), y_name="c"
    )

    def test_rows(seed):
        node = node_registry.create_node(
            "data.train_test_split",
            "split",
            {"split_method": "stratified_quantile", "test_size": 0.3, "random_seed": seed},
        )
        outputs = asyncio.run(node.execute(X=dataset))
        return tuple(np.asarray(outputs["test_indices"]).tolist())

    first, again, other = test_rows(3), test_rows(3), test_rows(4)
    assert len(first) == 18
    assert first == again
    assert first != other


def test_too_small_a_test_set_for_the_response_ranges_is_explained():
    X = np.arange(30, dtype=float).reshape(15, 2)
    y = np.linspace(0.0, 1.0, 15)
    # test_size 0.2 of 15 samples gives 3 test samples for 5 response ranges.
    with pytest.raises(ValueError, match="one sample of each of its 5 response ranges"):
        plan_train_test_split(X, y, method="stratified_quantile", test_size=0.2, random_seed=1)


def test_a_single_sample_response_range_is_explained():
    X = np.arange(40, dtype=float).reshape(20, 2)
    y = np.array([-1.0] + [0.0] * 9 + [1.0] * 10)
    with pytest.raises(ValueError, match="at least two samples in every response range"):
        plan_train_test_split(X, y, method="stratified_quantile", test_size=0.3, random_seed=1)
