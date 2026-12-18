"""Closed serializer custody authority for data-free review packages."""

from __future__ import annotations

import pytest

from spectra_sherpa.app.services.dag import node_registry
from spectra_sherpa.app.services.dag.nodes.classification.knn_nodes import KNN_FITTED_STATE_SERIALIZER
from spectra_sherpa.app.services.dag.nodes.classification.plsda_state import (
    FITTED_STATE_SERIALIZER as PLSDA_FITTED_STATE_SERIALIZER,
)
from spectra_sherpa.app.services.dag.nodes.classification.simca_nodes import SIMCA_FITTED_STATE_SERIALIZER
from spectra_sherpa.app.services.dag.nodes.modeling.fitted_pls_node import FITTED_PLS_STATE_SERIALIZER
from spectra_sherpa.core.contract_compatibility import predecessor_catalog
from spectra_sherpa.sdk.fitted_state_custody import (
    DATA_FREE_APPLICATION_STATE,
    RETAINS_TRAINING_ROWS,
    FittedStateCustodyError,
    fitted_state_custody_capability,
    require_data_free_fitted_state_members,
)

_CONTRACTS = {
    "spectrasherpa.model.fitted_pcr/1": "99359a3588dfe55e29fd32428ce896d1ca503e3472e8b17a5982ed24d72a0d0d",
    "spectrasherpa.model.fitted_svr/1": "b8ba060d1154848d0f96e25a0178c0c5eeff6658a4fc36de6ae3f7c82cb3f7ed",
    "spectrasherpa.model.fitted_linear_regression/1": (
        "0ba997bbc87209703db011f38850ee82d93027bb72ab28db27aa108a8f9cca9a"
    ),
    PLSDA_FITTED_STATE_SERIALIZER: "50f7565a6e8ef6e6ce7b92e730588b9f1d1ef334015a8cf50555a793ed7815a2",
    SIMCA_FITTED_STATE_SERIALIZER: "2a591ac8626fe115463326b7f6b30b1ad3721c6392e6e4a07af786de13777388",
    FITTED_PLS_STATE_SERIALIZER: "ba02705c9868ae460e80af30207f8fa1c60f5ff20e8e6588be267292811472da",
    "spectra.scale-reference-json.v2": "15bce0eb5aa942173878a911a7eba23cd3638f59fe37aa3c0e54f90506ff7e91",
    KNN_FITTED_STATE_SERIALIZER: "df59b9d414abefb1c93de58ef405f3044ad4c6a02b23dd62cf8cd38c131b58a7",
}

_OPERATIONS = {
    "spectrasherpa.model.fitted_pcr/1": "model.fitted_pcr",
    "spectrasherpa.model.fitted_svr/1": "model.fitted_svr",
    "spectrasherpa.model.fitted_linear_regression/1": "model.fitted_linear_regression",
    PLSDA_FITTED_STATE_SERIALIZER: "classification.plsda",
    SIMCA_FITTED_STATE_SERIALIZER: "classification.simca",
    FITTED_PLS_STATE_SERIALIZER: "model.fitted_pls",
    "spectra.scale-reference-json.v2": "preprocess.scale",
    KNN_FITTED_STATE_SERIALIZER: "classification.knn",
}


def test_custody_capabilities_bind_the_current_registered_execution_contracts() -> None:
    observed = {
        serializer: node_registry.get_metadata(operation_id).resolved_execution_contract().digest
        for serializer, operation_id in _OPERATIONS.items()
    }
    current = predecessor_catalog()["current_contracts"]
    expected = {
        serializer: (
            digest
            if serializer
            in {
                FITTED_PLS_STATE_SERIALIZER,
                PLSDA_FITTED_STATE_SERIALIZER,
                KNN_FITTED_STATE_SERIALIZER,
                SIMCA_FITTED_STATE_SERIALIZER,
                "spectrasherpa.model.fitted_pcr/1",
                "spectrasherpa.model.fitted_svr/1",
                "spectrasherpa.model.fitted_linear_regression/1",
            }
            else current.get(_OPERATIONS[serializer], digest)
        )
        for serializer, digest in _CONTRACTS.items()
    }
    expected.update(
        {
            FITTED_PLS_STATE_SERIALIZER: "404bb89c9299a89b972ca02379148ef4ed3f92b437510cc4ca1fa4d6cad43b7f",
            "spectrasherpa.model.fitted_pcr/1": "a5c5f2391a6d4fe5edb50253b6ddbc28759d4484ab95969e06174c4ed8b25f71",
            "spectrasherpa.model.fitted_svr/1": "6fd3f58b2f4a69418498edb4979f9dc45c0685b4f84510f779b281dca5afd8b6",
            "spectrasherpa.model.fitted_linear_regression/1": (
                "2126706c399de312076750bc4d54f33fb1736e88b3eb70df26b36ab38d25dba6"
            ),
            PLSDA_FITTED_STATE_SERIALIZER: "a87402af5087cf79b58c421a3e936e7eb4521e91df0ff3318fc13eef893615fd",
            "spectra.scale-reference-json.v2": "5bcce28bb446d20a2a5f1a44b43d10dc5d98c69e1b981d831151885b069b41e8",
        }
    )
    # Exact pack-retention consumers; older custody assertions remain below.
    expected.update(
        {
            "spectrasherpa.model-artifact.knn/2": "afa3c39e6b993820de1d95d74275e38cedc5fcec25f3eac319ceb963124443a3",
            "spectrasherpa.sherpa-plsda-state/5": "8409cc148280932c5dfbde40f68477b834aceb92f268acc682b23162b9d6a9e2",
            "spectrasherpa.model-artifact.simca/2": "ab489af8b627c076387254ee39e9a6c1d5657522712452b0f60ada486eccf6dd",
            "spectrasherpa.model.fitted_linear_regression/1": (
                "a4a5fd5ff397ef611f71068c585590acb82c59d9a2d4a13c68d332d49594f717"
            ),
            "spectrasherpa.model.fitted_pcr/1": "512f25478a1fd7e5623b26e9aeba7d248a15d4edbd20d776e8ba7d1de7efe545",
            "spectrasherpa.model.fitted_svr/1": "6cd8e43f86977cbaa50bb9004ae2cb2ba795e7c95f4159071e263acdcf895c55",
        }
    )
    expected.update(
        {
            FITTED_PLS_STATE_SERIALIZER: "c1a690418df4417bbe0d62266d91f61acf12d0cec7ccd8dbff8a4e8c8b771729",
            "spectrasherpa.model.fitted_linear_regression/1": (
                "5f9070de8c50b67314a999ef4b6a4957b1b5e5a05a1e16e19fd14ed6f2cea6c1"
            ),
            "spectrasherpa.model.fitted_pcr/1": "1c1fd61046e7a42e89afd727dae997f0a317933066d974882c4e4be104ba13a9",
            "spectrasherpa.model.fitted_svr/1": "0a8b05aa349138a0243f5264860464dc531251439bf0f7b99e7962f4121e722b",
        }
    )
    # v0.7.5 changes source grouping admission and recognizes the lossless
    # import provenance; fitted arrays and custody classes are unchanged.
    expected.update(
        {
            FITTED_PLS_STATE_SERIALIZER: "379270579f0fb54374bf6029fd672ee1f710dcdca3de32ba2ec80855ff73471e",
            PLSDA_FITTED_STATE_SERIALIZER: "cf95164fb132442073183eefa5ec8487494f90248abec2676a4fa7168f20fe42",
            "spectra.scale-reference-json.v2": "98915e1a9f4611f436fdc7102ff77d7d0c50e74ba1913a68c28412780e75d19f",
        }
    )
    expected["spectra.scale-reference-json.v2"] = "e7c92ad00d9092e2ff90155f73f76f3cfc1ed387e387fae9bd827d036456c2cd"
    # Merging v0.7.1 into main combined the CV-ledger and import PLS implementations.
    expected[FITTED_PLS_STATE_SERIALIZER] = "ea333ae100f8810d70fda58eb7311d02a9d974c48480519739d7a8b05ffc045b"
    assert (
        fitted_state_custody_capability(
            FITTED_PLS_STATE_SERIALIZER, expected[FITTED_PLS_STATE_SERIALIZER]
        ).custody_class
        == DATA_FREE_APPLICATION_STATE
    )
    expected[FITTED_PLS_STATE_SERIALIZER] = "f7de0d7e212f649347e7f877442c88d18e6c62aa40c538b3d7642ba6ccdbd936"
    # Preserve both sides of the preflight-only extraction, especially SVR row custody.
    for serializer, successor in {
        "spectrasherpa.model.fitted_linear_regression/1": (
            "0f4ab73e747dd555ca8d027574dc2d954a41fdbcbf80e1dbc26a7a769ba9095a"
        ),
        "spectrasherpa.model.fitted_pcr/1": "77089d625740a45739d3f29efd43229d7a43e234a1622e326b55e10adfeddc8f",
        "spectrasherpa.model.fitted_svr/1": "1e7d15f09f28e3a0af2caaf5c0ed7fd73b3472fec2d5feb53994eaf888c6c3ee",
    }.items():
        prior = fitted_state_custody_capability(serializer, expected[serializer])
        assert fitted_state_custody_capability(serializer, successor).custody_class == prior.custody_class
        expected[serializer] = successor
    assert observed == expected
    for serializer in expected:
        fitted_state_custody_capability(serializer, expected[serializer])
    assert current["model.fitted_pls"] == "3543ba77a37677b1b5446a1fa3ff8e012cbfed71a7f6bbb75edf0ca89cbceef4"
    assert current["classification.plsda"] == "f691b98c691e207f7e3e1d2eed74e0236212465646e244c8c5dff9593254e6eb"


@pytest.mark.parametrize(
    "serializer",
    (
        PLSDA_FITTED_STATE_SERIALIZER,
        SIMCA_FITTED_STATE_SERIALIZER,
        FITTED_PLS_STATE_SERIALIZER,
        "spectra.scale-reference-json.v2",
        "spectrasherpa.model.fitted_pcr/1",
        "spectrasherpa.model.fitted_linear_regression/1",
    ),
)
def test_campaign_serializers_are_positively_classified_data_free(serializer: str) -> None:
    contract_digest = _CONTRACTS[serializer]
    assert fitted_state_custody_capability(serializer, contract_digest).custody_class == DATA_FREE_APPLICATION_STATE
    require_data_free_fitted_state_members(({"serializer": serializer, "contract_digest": contract_digest},))


def test_previous_scale_contract_remains_admitted_for_replay() -> None:
    previous = "1d575d6ae82824e6a10a9d7c0716584f7c47c22dfbd38a411212b48095c273a4"
    require_data_free_fitted_state_members(
        ({"serializer": "spectra.scale-reference-json.v1", "contract_digest": previous},)
    )


def test_knn_is_explicitly_classified_as_retaining_training_rows() -> None:
    contract_digest = _CONTRACTS[KNN_FITTED_STATE_SERIALIZER]
    assert (
        fitted_state_custody_capability(KNN_FITTED_STATE_SERIALIZER, contract_digest).custody_class
        == RETAINS_TRAINING_ROWS
    )
    with pytest.raises(FittedStateCustodyError, match="retains calibration"):
        require_data_free_fitted_state_members(
            ({"serializer": KNN_FITTED_STATE_SERIALIZER, "contract_digest": contract_digest},)
        )


@pytest.mark.parametrize(
    "serializer",
    [
        "spectrasherpa.model.fitted_svr/1",
        "spectrasherpa.model.fitted_pcr/1",
        "spectrasherpa.model.fitted_linear_regression/1",
    ],
)
def test_new_regression_serializer_contract_drift_is_not_silently_reclassified(serializer):
    with pytest.raises(FittedStateCustodyError, match="no closed custody capability"):
        fitted_state_custody_capability(serializer, "1" * 64)


@pytest.mark.parametrize("kernel", ["linear", "rbf"])
def test_svr_support_vectors_are_training_rows_even_for_linear_kernel(kernel):
    import numpy as np

    from spectra_sherpa.app.lib.sherpa_dataset import SherpaDataset

    X = np.random.default_rng(81).normal(size=(15, 4))
    fit = node_registry.create_node("model.fitted_svr", "model", {"kernel": kernel, "scale": False})
    state = fit.fit_fitted_state(SherpaDataset(X=X), X[:, 0] ** 2)
    support = np.asarray(state["state"]["support_vectors"])
    assert len(support) > 0
    assert all(any(np.array_equal(row, original) for original in X) for row in support)
    contract = fit.metadata.resolved_execution_contract()
    assert fitted_state_custody_capability(fit.serializer, contract.digest).custody_class == RETAINS_TRAINING_ROWS
    with pytest.raises(FittedStateCustodyError, match="retains calibration"):
        require_data_free_fitted_state_members(({"serializer": fit.serializer, "contract_digest": contract.digest},))


@pytest.mark.parametrize("serializer", (None, "", "spectrasherpa.future-serializer/1"))
def test_unknown_or_invalid_serializer_refuses_fail_closed(serializer: object) -> None:
    with pytest.raises(FittedStateCustodyError):
        fitted_state_custody_capability(serializer, "1" * 64)


def test_known_serializer_with_changed_contract_refuses_fail_closed() -> None:
    with pytest.raises(FittedStateCustodyError, match="serializer and contract"):
        fitted_state_custody_capability(PLSDA_FITTED_STATE_SERIALIZER, "1" * 64)
    with pytest.raises(FittedStateCustodyError, match="serializer and contract"):
        require_data_free_fitted_state_members(
            ({"serializer": PLSDA_FITTED_STATE_SERIALIZER, "contract_digest": "1" * 64},)
        )


def test_one_unsafe_member_refuses_the_complete_inventory() -> None:
    with pytest.raises(FittedStateCustodyError, match="retains calibration"):
        require_data_free_fitted_state_members(
            (
                {
                    "serializer": PLSDA_FITTED_STATE_SERIALIZER,
                    "contract_digest": _CONTRACTS[PLSDA_FITTED_STATE_SERIALIZER],
                },
                {
                    "serializer": KNN_FITTED_STATE_SERIALIZER,
                    "contract_digest": _CONTRACTS[KNN_FITTED_STATE_SERIALIZER],
                },
            )
        )


def test_native_response_grouping_readers_change_only_the_supervision_component():
    from spectra_sherpa.core.contract_compatibility import (
        _source_holdout_inspection_reader,
        _v076_native_response_bindings,
    )

    readers = _v076_native_response_bindings()["readers"]
    assert len(readers) == 21
    for operation, record in readers.items():
        live = node_registry.get_metadata(operation).resolved_execution_contract()
        current = _source_holdout_inspection_reader(live)
        assert current.digest == record["consumer_digest"]
        old = record["previous"]["payload"]
        ignored = {"implementation_components", "implementation_digest"}
        assert {k: v for k, v in current.as_dict().items() if k not in ignored} == {
            k: v for k, v in old.items() if k not in ignored
        }
        previous_components = {v["component_id"]: v["digest"] for v in old["implementation_components"]}
        current_components = {v["component_id"]: v["digest"] for v in current.payload["implementation_components"]}
        assert set(previous_components) == set(current_components)
        assert {k for k in previous_components if previous_components[k] != current_components[k]} == {
            "spectra_sherpa.app.services.dag.supervision_binding"
        }


def test_immediately_preceding_stateless_application_plans_remain_admitted():
    from spectra_sherpa.core.contract_compatibility import _v076_native_response_bindings
    from spectra_sherpa.core.node_identity import node_contract_digest_is_compatible

    bindings = _v076_native_response_bindings()
    operations = {entry[0] for entry in bindings["stateless_application"]}
    assert len(operations) == 13
    for operation in operations:
        reader = bindings["readers"][operation]
        previous = reader["previous"]["digest"]
        current = reader["consumer_digest"]
        assert node_contract_digest_is_compatible(operation, previous, current)
        assert not node_contract_digest_is_compatible(operation, current, previous)
        assert not node_contract_digest_is_compatible(operation, "f" * 64, current)
