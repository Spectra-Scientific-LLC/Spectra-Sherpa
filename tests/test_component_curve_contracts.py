"""Exact read-only compatibility for component-evidence producer changes."""

from __future__ import annotations

import pytest

import spectra_sherpa.app.services.dag.nodes  # noqa: F401
from spectra_sherpa.app.services.dag.node_base import node_registry
from spectra_sherpa.core.contract_compatibility import (
    _PACK_RETENTION_APPLICATION_PREDECESSORS,
    saved_state_predecessor_is_compatible,
)
from spectra_sherpa.sdk.fitted_state_custody import (
    DATA_FREE_APPLICATION_STATE,
    fitted_state_custody_capability,
)


@pytest.mark.parametrize(
    ("operation", "serializer", "previous", "current"),
    [
        (
            "model.pca",
            "spectrasherpa.model-artifact.pca/3",
            "c8f6c57e2e5ffe3f7ff3a6f5528cfef28ceea6eabfdac4d2c4572481d391ca75",
            "bcf69d89f62cb9e9ad1cfb46fc1f32b258c130dd571eb457df73fb535f685f0f",
        ),
        (
            "classification.plsda",
            "spectrasherpa.sherpa-plsda-state/5",
            "381926c2a35efa9c40ba364e2ef43f6055ac8133dd5754d32d5478fb916aa580",
            "50f7565a6e8ef6e6ce7b92e730588b9f1d1ef334015a8cf50555a793ed7815a2",
        ),
        (
            "classification.plsda",
            "spectrasherpa.sherpa-plsda-state/5",
            "a42f6b7a15955e08e7ec4c63fd335b17634454e21ff34b02f07a2077bea67cdb",
            "50f7565a6e8ef6e6ce7b92e730588b9f1d1ef334015a8cf50555a793ed7815a2",
        ),
        (
            "classification.plsda",
            "spectrasherpa.sherpa-plsda-state/5",
            "bae0976d0412483f985d6ad1e828cf39f8e5df5c82bb6d1284183781c4ce64ea",
            "50f7565a6e8ef6e6ce7b92e730588b9f1d1ef334015a8cf50555a793ed7815a2",
        ),
        (
            "model.fitted_pls",
            "spectra.sherpa-simpls-regression-json/9",
            "3543ba77a37677b1b5446a1fa3ff8e012cbfed71a7f6bbb75edf0ca89cbceef4",
            "ba02705c9868ae460e80af30207f8fa1c60f5ff20e8e6588be267292811472da",
        ),
        (
            "classification.plsda",
            "spectrasherpa.sherpa-plsda-state/5",
            "f691b98c691e207f7e3e1d2eed74e0236212465646e244c8c5dff9593254e6eb",
            "50f7565a6e8ef6e6ce7b92e730588b9f1d1ef334015a8cf50555a793ed7815a2",
        ),
        (
            "classification.plsda",
            "spectrasherpa.sherpa-plsda-state/5",
            "00d9f4d468b96d949d1941e902bb8af727a16e22dc83cea93f22912a38fa3603",
            "50f7565a6e8ef6e6ce7b92e730588b9f1d1ef334015a8cf50555a793ed7815a2",
        ),
        (
            "model.pca",
            "spectrasherpa.model-artifact.pca/3",
            "ad9ee0dc72e2a6e9984134d8cfd7da6176ae725641c240f488f31713b57fcf94",
            "bcf69d89f62cb9e9ad1cfb46fc1f32b258c130dd571eb457df73fb535f685f0f",
        ),
        (
            "model.pca",
            "spectrasherpa.model-artifact.pca/3",
            "def76c765075b59a536e8c6bd72be0418c20d0ea4611f11ce5ec7f1a17ca891b",
            "bcf69d89f62cb9e9ad1cfb46fc1f32b258c130dd571eb457df73fb535f685f0f",
        ),
        (
            "model.fitted_pcr",
            "spectrasherpa.model.fitted_pcr/1",
            "a207b7fc520763105b633ca6d99eb267872c38ed54dc6854082b7be1bd1756b8",
            "99359a3588dfe55e29fd32428ce896d1ca503e3472e8b17a5982ed24d72a0d0d",
        ),
        (
            "model.fitted_pcr",
            "spectrasherpa.model.fitted_pcr/1",
            "b0b7e0e32445d63b864b27cc16a6831b9561a35a3614efd19220343902c45b3f",
            "99359a3588dfe55e29fd32428ce896d1ca503e3472e8b17a5982ed24d72a0d0d",
        ),
        (
            "model.fitted_svr",
            "spectrasherpa.model.fitted_svr/1",
            "29942ded909354f2ef273444108c7feb54525539ca8a24f091d7be9e3136decb",
            "b8ba060d1154848d0f96e25a0178c0c5eeff6658a4fc36de6ae3f7c82cb3f7ed",
        ),
        (
            "model.fitted_svr",
            "spectrasherpa.model.fitted_svr/1",
            "321d4a0411f164d20a3904dc438d886b1fb807c19200a2bb640ceaeb6169fc24",
            "b8ba060d1154848d0f96e25a0178c0c5eeff6658a4fc36de6ae3f7c82cb3f7ed",
        ),
        (
            "model.fitted_linear_regression",
            "spectrasherpa.model.fitted_linear_regression/1",
            "04d5ea448432137158df7b412286a17a5fe3498f5589ce53b33414fad2388b2b",
            "0ba997bbc87209703db011f38850ee82d93027bb72ab28db27aa108a8f9cca9a",
        ),
        (
            "model.fitted_linear_regression",
            "spectrasherpa.model.fitted_linear_regression/1",
            "19380f7cbefd4bd7196649760982a8d473d4062d86bfe6f8fdbef24dea042f53",
            "0ba997bbc87209703db011f38850ee82d93027bb72ab28db27aa108a8f9cca9a",
        ),
    ],
)
def test_exact_application_predecessor_only(operation: str, serializer: str, previous: str, current: str) -> None:
    workflow_consumers = {
        "model.pca": "2bc923bbeb1055b2d795e9846efd6c735bf3f19a6ef2887923583235be481a8e",
        "classification.plsda": "a87402af5087cf79b58c421a3e936e7eb4521e91df0ff3318fc13eef893615fd",
        "model.fitted_pls": "404bb89c9299a89b972ca02379148ef4ed3f92b437510cc4ca1fa4d6cad43b7f",
        "model.fitted_linear_regression": "2126706c399de312076750bc4d54f33fb1736e88b3eb70df26b36ab38d25dba6",
        "model.fitted_pcr": "a5c5f2391a6d4fe5edb50253b6ddbc28759d4484ab95969e06174c4ed8b25f71",
        "model.fitted_svr": "6fd3f58b2f4a69418498edb4979f9dc45c0685b4f84510f779b281dca5afd8b6",
    }
    workflow_consumers.update({e.operation_id: e.consumer_digest for e in _PACK_RETENTION_APPLICATION_PREDECESSORS})
    workflow_consumers.update(
        {
            "model.fitted_pls": "a29433b819b4ea3255b0ee735eeecc5e1be430b729132a0f31be9ec1a9aa45e2",
            "model.fitted_pcr": "726c718b118f5593093bb9e19da6ab887084804b5ee573e5172f5901772d812e",
            "model.fitted_svr": "74bfaec11cadf191036d6287160d3e261141f579073effeac5444e922629e463",
            "model.fitted_linear_regression": "669035bcdbf69953698afc3839f0448a817e983a79b1810346d12d9b8bf394e9",
        }
    )
    workflow_consumers.update(
        {
            "model.pca": "9ac5149d88be2fc19b2ec55af63c27f78ad6bf21f597d38217b224d48997f15d",
            "classification.plsda": "db78db8a74493ee6fcdc3725b3683796a8fe4d941054ce29fb5314c7976e1629",
            "model.fitted_pls": "036cb59fd9ac851ad0ce7d372b39b105f6b1d155c379d923e5ad009b2e5ad8c7",
        }
    )
    consumer = workflow_consumers.get(operation, current)
    assert node_registry.get_metadata(operation).resolved_execution_contract().digest == consumer
    assert saved_state_predecessor_is_compatible(previous, consumer, operation_id=operation, serializer=serializer)
    assert not saved_state_predecessor_is_compatible(consumer, previous, operation_id=operation, serializer=serializer)
    assert not saved_state_predecessor_is_compatible(
        previous, consumer, operation_id="model.other", serializer=serializer
    )
    assert not saved_state_predecessor_is_compatible(previous, consumer, operation_id=operation, serializer="wrong/1")
    # Preserve the historical component-phase pair as a separate assertion;
    # newer current readers do not rewrite its frozen consumer identity.
    assert saved_state_predecessor_is_compatible(previous, current, operation_id=operation, serializer=serializer)
    assert not saved_state_predecessor_is_compatible(current, previous, operation_id=operation, serializer=serializer)
    assert not saved_state_predecessor_is_compatible(
        previous, current, operation_id="model.other", serializer=serializer
    )
    assert not saved_state_predecessor_is_compatible(previous, current, operation_id=operation, serializer="wrong/1")
    if operation not in {"model.pca", "model.fitted_svr"}:
        assert fitted_state_custody_capability(serializer, current).custody_class == DATA_FREE_APPLICATION_STATE
