"""Exact saved-state predecessors, never an execution-contract alias table.

The archived source identity stays attached to fitted state. These directional
registrations permit only reading that state with a reviewed current consumer;
they do not authorize a fit, historical graph execution, or receipt migration.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files

from spectra_sherpa.execution_contract_vocabulary import NodeExecutionContract

_CATALOG_SHA256 = "10d3c81c1708bbf8309ebe46b767a1d44498eb11c9aab10ee4f6b22614465a4d"


@lru_cache(maxsize=1)
def _catalog_bytes() -> bytes:
    raw = files("spectra_sherpa.core").joinpath("contract_predecessors_v060.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != _CATALOG_SHA256:
        raise ValueError("trusted contract predecessor catalog digest mismatch")
    return raw


def predecessor_catalog() -> dict:
    """Return detached, integrity-checked data from the packaged authority."""

    return json.loads(_catalog_bytes())


@dataclass(frozen=True)
class SavedStateCompatibility:
    operation_id: str
    predecessor_digest: str
    consumer_digest: str
    serializer: str


# Application-only, exact predecessor pairs for component-evidence output
# additions. The fitted-state serializers and training-row custody did not
# change. The historical catalog and its digest remain immutable.
_COMPONENT_EVIDENCE_PREDECESSORS = (
    SavedStateCompatibility(
        "model.pca",
        "ad9ee0dc72e2a6e9984134d8cfd7da6176ae725641c240f488f31713b57fcf94",
        "def76c765075b59a536e8c6bd72be0418c20d0ea4611f11ce5ec7f1a17ca891b",
        "spectrasherpa.model-artifact.pca/3",
    ),
    SavedStateCompatibility(
        "model.fitted_pls",
        "3543ba77a37677b1b5446a1fa3ff8e012cbfed71a7f6bbb75edf0ca89cbceef4",
        "9db6a10ca3c53faf7b0a69cee4aba35ebef148019ca21bf09ed226d578456997",
        "spectra.sherpa-simpls-regression-json/9",
    ),
    SavedStateCompatibility(
        "classification.plsda",
        "f691b98c691e207f7e3e1d2eed74e0236212465646e244c8c5dff9593254e6eb",
        "00d9f4d468b96d949d1941e902bb8af727a16e22dc83cea93f22912a38fa3603",
        "spectrasherpa.sherpa-plsda-state/5",
    ),
    # Sample diagnostic output changes the producer contract while leaving the
    # fitted-state serializer unchanged. Admit both reviewed predecessors
    # directly; compatibility is never inferred transitively.
    SavedStateCompatibility(
        "classification.plsda",
        "00d9f4d468b96d949d1941e902bb8af727a16e22dc83cea93f22912a38fa3603",
        "381926c2a35efa9c40ba364e2ef43f6055ac8133dd5754d32d5478fb916aa580",
        "spectrasherpa.sherpa-plsda-state/5",
    ),
    SavedStateCompatibility(
        "classification.plsda",
        "f691b98c691e207f7e3e1d2eed74e0236212465646e244c8c5dff9593254e6eb",
        "381926c2a35efa9c40ba364e2ef43f6055ac8133dd5754d32d5478fb916aa580",
        "spectrasherpa.sherpa-plsda-state/5",
    ),
    SavedStateCompatibility(
        "model.fitted_pcr",
        "a207b7fc520763105b633ca6d99eb267872c38ed54dc6854082b7be1bd1756b8",
        "7a58390a7bfb79ed0e7920dae41c2de5a3d8c6d8ca323754c3000fb9cd6cf4a4",
        "spectrasherpa.model.fitted_pcr/1",
    ),
    SavedStateCompatibility(
        "model.fitted_svr",
        "29942ded909354f2ef273444108c7feb54525539ca8a24f091d7be9e3136decb",
        "d3c36c524644edab0a1076190155baad4340ab549e34fc7a0e67b38f2d4f0a83",
        "spectrasherpa.model.fitted_svr/1",
    ),
    SavedStateCompatibility(
        "model.fitted_linear_regression",
        "04d5ea448432137158df7b412286a17a5fe3498f5589ce53b33414fad2388b2b",
        "a9c2343c3eb8cec79c5e25f14bf57a7793b7bbc7449eba0bc8249ad839c4463b",
        "spectrasherpa.model.fitted_linear_regression/1",
    ),
    # Independently archived pre-v0.6.0 state fixtures were already admitted
    # for application by the pinned catalog. Keep their original digests and
    # bind each directly to this consumer; do not infer compatibility by chain.
    SavedStateCompatibility(
        "model.fitted_pls",
        "5ae3215d3c522a75b16baecdf35e736537052f411fbf9833509a535320ee27d5",
        "9db6a10ca3c53faf7b0a69cee4aba35ebef148019ca21bf09ed226d578456997",
        "spectra.sherpa-simpls-regression-json/9",
    ),
    SavedStateCompatibility(
        "model.fitted_pcr",
        "905cef6cd41f355e0f9a8e6847a03377f4de3c62c262aa8ce718055124b44cb6",
        "7a58390a7bfb79ed0e7920dae41c2de5a3d8c6d8ca323754c3000fb9cd6cf4a4",
        "spectrasherpa.model.fitted_pcr/1",
    ),
    SavedStateCompatibility(
        "model.fitted_svr",
        "0daa0a05e555974ab7810bc97ddecc09abb00c24f7b5f6014be8a99aaee1b97b",
        "d3c36c524644edab0a1076190155baad4340ab549e34fc7a0e67b38f2d4f0a83",
        "spectrasherpa.model.fitted_svr/1",
    ),
    SavedStateCompatibility(
        "model.fitted_linear_regression",
        "29ba32c09e04d094afdc28724b86615a0d77e3946c3990f5f181a539ca8eff6c",
        "a9c2343c3eb8cec79c5e25f14bf57a7793b7bbc7449eba0bc8249ad839c4463b",
        "spectrasherpa.model.fitted_linear_regression/1",
    ),
)

# Cross-block repeatability changes split planning imported by the classifier,
# but not its fitted-state serializer or application math. The previous exact
# producer identities remain readable by this reviewed consumer only.
_CROSS_BLOCK_PLSDA_PREDECESSORS = tuple(
    SavedStateCompatibility(
        "classification.plsda",
        predecessor,
        "5cdcd5f0efd26e824c9c27f854d3feccca3be0018678602ef7882c30a5f645db",
        "spectrasherpa.sherpa-plsda-state/5",
    )
    for predecessor in (
        "f691b98c691e207f7e3e1d2eed74e0236212465646e244c8c5dff9593254e6eb",
        "00d9f4d468b96d949d1941e902bb8af727a16e22dc83cea93f22912a38fa3603",
        "381926c2a35efa9c40ba364e2ef43f6055ac8133dd5754d32d5478fb916aa580",
        "bae0976d0412483f985d6ad1e828cf39f8e5df5c82bb6d1284183781c4ce64ea",
        "a42f6b7a15955e08e7ec4c63fd335b17634454e21ff34b02f07a2077bea67cdb",
    )
)

# Reference-quality outputs change producer execution identities without
# changing the saved-state serializers. Each previously qualified producer is
# admitted directly to this exact consumer for application only. The pinned
# historical catalog above remains immutable and grants no graph execution.
_REFERENCE_QUALITY_PREDECESSORS = tuple(
    SavedStateCompatibility(operation, predecessor, consumer, serializer)
    for operation, serializer, consumer, predecessors in (
        (
            "model.fitted_pls",
            "spectra.sherpa-simpls-regression-json/9",
            "3939dc715653c735c11d3993942bd8e8baf5343fd42e21341d5cde130dafdde3",
            (
                "5ae3215d3c522a75b16baecdf35e736537052f411fbf9833509a535320ee27d5",
                "3543ba77a37677b1b5446a1fa3ff8e012cbfed71a7f6bbb75edf0ca89cbceef4",
                "9db6a10ca3c53faf7b0a69cee4aba35ebef148019ca21bf09ed226d578456997",
            ),
        ),
        (
            "classification.plsda",
            "spectrasherpa.sherpa-plsda-state/5",
            "bae0976d0412483f985d6ad1e828cf39f8e5df5c82bb6d1284183781c4ce64ea",
            (
                "f691b98c691e207f7e3e1d2eed74e0236212465646e244c8c5dff9593254e6eb",
                "00d9f4d468b96d949d1941e902bb8af727a16e22dc83cea93f22912a38fa3603",
                "381926c2a35efa9c40ba364e2ef43f6055ac8133dd5754d32d5478fb916aa580",
            ),
        ),
        (
            "model.fitted_pcr",
            "spectrasherpa.model.fitted_pcr/1",
            "b0b7e0e32445d63b864b27cc16a6831b9561a35a3614efd19220343902c45b3f",
            (
                "905cef6cd41f355e0f9a8e6847a03377f4de3c62c262aa8ce718055124b44cb6",
                "a207b7fc520763105b633ca6d99eb267872c38ed54dc6854082b7be1bd1756b8",
                "7a58390a7bfb79ed0e7920dae41c2de5a3d8c6d8ca323754c3000fb9cd6cf4a4",
            ),
        ),
        (
            "model.fitted_svr",
            "spectrasherpa.model.fitted_svr/1",
            "321d4a0411f164d20a3904dc438d886b1fb807c19200a2bb640ceaeb6169fc24",
            (
                "0daa0a05e555974ab7810bc97ddecc09abb00c24f7b5f6014be8a99aaee1b97b",
                "29942ded909354f2ef273444108c7feb54525539ca8a24f091d7be9e3136decb",
                "d3c36c524644edab0a1076190155baad4340ab549e34fc7a0e67b38f2d4f0a83",
            ),
        ),
        (
            "model.fitted_linear_regression",
            "spectrasherpa.model.fitted_linear_regression/1",
            "19380f7cbefd4bd7196649760982a8d473d4062d86bfe6f8fdbef24dea042f53",
            (
                "29ba32c09e04d094afdc28724b86615a0d77e3946c3990f5f181a539ca8eff6c",
                "04d5ea448432137158df7b412286a17a5fe3498f5589ce53b33414fad2388b2b",
                "a9c2343c3eb8cec79c5e25f14bf57a7793b7bbc7449eba0bc8249ad839c4463b",
            ),
        ),
    )
    for predecessor in predecessors
)

# The v0.6.1 MLR training-fit effect plot changes the fingerprint of the shared
# regression_nodes module. PCR, SVR and fitted MLR keep the same state serializers
# and application math. Admit only these reviewed producer identities to the
# exact merged-tree consumers, for saved-state application, never graph replay.
_V061_REGRESSION_DIAGNOSTIC_PREDECESSORS = tuple(
    SavedStateCompatibility(operation, predecessor, consumer, serializer)
    for operation, serializer, consumer, predecessors in (
        (
            "model.fitted_pcr",
            "spectrasherpa.model.fitted_pcr/1",
            "7f6040c174cae2889250e6a4bc22620af172207109a1d6ff0fe66ad35937f9de",
            (
                "905cef6cd41f355e0f9a8e6847a03377f4de3c62c262aa8ce718055124b44cb6",
                "a207b7fc520763105b633ca6d99eb267872c38ed54dc6854082b7be1bd1756b8",
                "7a58390a7bfb79ed0e7920dae41c2de5a3d8c6d8ca323754c3000fb9cd6cf4a4",
                "b0b7e0e32445d63b864b27cc16a6831b9561a35a3614efd19220343902c45b3f",
                "18c724b705c6c1331a82a45e7c4f7c2c8a6c4b91fb375385e3e146f3f39b9b11",
            ),
        ),
        (
            "model.fitted_svr",
            "spectrasherpa.model.fitted_svr/1",
            "6015b47482335d0931239f6a52fea6825979c43c055e319c69deb3129b344c67",
            (
                "0daa0a05e555974ab7810bc97ddecc09abb00c24f7b5f6014be8a99aaee1b97b",
                "29942ded909354f2ef273444108c7feb54525539ca8a24f091d7be9e3136decb",
                "d3c36c524644edab0a1076190155baad4340ab549e34fc7a0e67b38f2d4f0a83",
                "321d4a0411f164d20a3904dc438d886b1fb807c19200a2bb640ceaeb6169fc24",
                "f69be607b175147534980ea0afe932a6af4a846b2734d121dc76c9dceed65843",
            ),
        ),
        (
            "model.fitted_linear_regression",
            "spectrasherpa.model.fitted_linear_regression/1",
            "63501135129058b92cd8b6d0db33d5d61d3407c0be4f25a53f984d4a0101e27a",
            (
                "29ba32c09e04d094afdc28724b86615a0d77e3946c3990f5f181a539ca8eff6c",
                "04d5ea448432137158df7b412286a17a5fe3498f5589ce53b33414fad2388b2b",
                "a9c2343c3eb8cec79c5e25f14bf57a7793b7bbc7449eba0bc8249ad839c4463b",
                "19380f7cbefd4bd7196649760982a8d473d4062d86bfe6f8fdbef24dea042f53",
                "d4be993d68d26c1c38e6c09115713fe8111bf5f4ba559f75e9e8dc7d03c86e0e",
            ),
        ),
    )
    for predecessor in predecessors
)


# The v0.6.1 variable-correlation view adds a PCA result port but leaves the
# portable PCA state and its application math unchanged. Bind each reviewed
# predecessor directly to this consumer; do not infer transitive aliases.
_V061_PCA_PRESENTATION_PREDECESSORS = tuple(
    SavedStateCompatibility(
        "model.pca",
        predecessor,
        "c8f6c57e2e5ffe3f7ff3a6f5528cfef28ceea6eabfdac4d2c4572481d391ca75",
        "spectrasherpa.model-artifact.pca/3",
    )
    for predecessor in (
        "ad9ee0dc72e2a6e9984134d8cfd7da6176ae725641c240f488f31713b57fcf94",
        "def76c765075b59a536e8c6bd72be0418c20d0ea4611f11ce5ec7f1a17ca891b",
    )
)


# Persisting the already-validated PCA signal identity changes producer bytes,
# not the fitted state or projection math. These exact predecessors remain
# application-only; never authorize historical graph execution.
_PCA_SIGNAL_CUSTODY_PREDECESSORS = tuple(
    SavedStateCompatibility(
        "model.pca",
        predecessor,
        "2d4457cd7ca9ce699326aad70e1b4a77deb74d6cea88afd08066f106f45df161",
        "spectrasherpa.model-artifact.pca/3",
    )
    for predecessor in (
        "ad9ee0dc72e2a6e9984134d8cfd7da6176ae725641c240f488f31713b57fcf94",
        "def76c765075b59a536e8c6bd72be0418c20d0ea4611f11ce5ec7f1a17ca891b",
        "c8f6c57e2e5ffe3f7ff3a6f5528cfef28ceea6eabfdac4d2c4572481d391ca75",
    )
)


# Legacy admission changes the shared PLS-DA module fingerprint without
# changing native fitted-state serialization or prediction math. Keep each
# reviewed producer explicit; no transitive or graph-execution permission.
_PLSDA_LEGACY_ADMISSION_PREDECESSORS = tuple(
    SavedStateCompatibility(
        "classification.plsda",
        predecessor,
        "a42f6b7a15955e08e7ec4c63fd335b17634454e21ff34b02f07a2077bea67cdb",
        "spectrasherpa.sherpa-plsda-state/5",
    )
    for predecessor in (
        "f691b98c691e207f7e3e1d2eed74e0236212465646e244c8c5dff9593254e6eb",
        "00d9f4d468b96d949d1941e902bb8af727a16e22dc83cea93f22912a38fa3603",
        "381926c2a35efa9c40ba364e2ef43f6055ac8133dd5754d32d5478fb916aa580",
        "bae0976d0412483f985d6ad1e828cf39f8e5df5c82bb6d1284183781c4ce64ea",
    )
)


# GUI presentation and SDK sample-axis repairs change shared source hashes,
# not these closed fitted-state schemas or application math. Each predecessor
# is enumerated explicitly; no wildcard, transitive or execution permission.
_GUI_SAMPLE_AUTHORITY_PREDECESSORS = tuple(
    SavedStateCompatibility(operation, predecessor, consumer, serializer)
    for operation, serializer, consumer, predecessors in (
        (
            "model.pca",
            "spectrasherpa.model-artifact.pca/3",
            "eeca5bea6642ec33c4a51c825acd58217d1a8c17784cfa318e4840e4c4ba73a9",
            (
                "ad9ee0dc72e2a6e9984134d8cfd7da6176ae725641c240f488f31713b57fcf94",
                "def76c765075b59a536e8c6bd72be0418c20d0ea4611f11ce5ec7f1a17ca891b",
                "c8f6c57e2e5ffe3f7ff3a6f5528cfef28ceea6eabfdac4d2c4572481d391ca75",
                "2d4457cd7ca9ce699326aad70e1b4a77deb74d6cea88afd08066f106f45df161",
            ),
        ),
        (
            "classification.plsda",
            "spectrasherpa.sherpa-plsda-state/5",
            "d7044e4303ac8a2a1b32e1fff471b06ddfa33fcee0258c3d1576ebcf2b352db9",
            (
                "f691b98c691e207f7e3e1d2eed74e0236212465646e244c8c5dff9593254e6eb",
                "00d9f4d468b96d949d1941e902bb8af727a16e22dc83cea93f22912a38fa3603",
                "381926c2a35efa9c40ba364e2ef43f6055ac8133dd5754d32d5478fb916aa580",
                "bae0976d0412483f985d6ad1e828cf39f8e5df5c82bb6d1284183781c4ce64ea",
                "a42f6b7a15955e08e7ec4c63fd335b17634454e21ff34b02f07a2077bea67cdb",
                "5cdcd5f0efd26e824c9c27f854d3feccca3be0018678602ef7882c30a5f645db",
            ),
        ),
        (
            "classification.simca",
            "spectrasherpa.model-artifact.simca/2",
            "fb0f84fec93cc374fbdd00797ea361f8c9a83d22b6021f242815b4e83cecc0f0",
            ("58ae844cdcd14833a6da09a7f658e979ed08d812fc5bed7ef9d230be6e79d72e",),
        ),
        (
            "classification.knn",
            "spectrasherpa.model-artifact.knn/2",
            "7f188a7485c4774ccaa67d7efcf0cd95e35c07682633e9b5265d48f5e568be92",
            ("b75296b1e07af53623dfaf5e859b759d089eb1b4145a415bc555ff59cf4fec8a",),
        ),
        (
            "model.kmeans",
            "spectrasherpa.model.kmeans-state/1",
            "c65f7f11e6d2089abdec190e2c7aee80088eed4f2545ce55c0b92db1b2ebef30",
            (
                "c20e5cfbe10bd8957480c931f3c103684e63eb349415f5e0cd3097c9a4a962de",
                "466e832a2bdf8e856d875cfee2abfdbeff46bea55c77d6d5c005fcc2aeb01879",
            ),
        ),
        (
            "model.parafac",
            "spectrasherpa.model-artifact.parafac/2",
            "3c1525353cb993b328366260f5b751a2275048e2c39322ca424a91692ad24f68",
            (
                "dfcbb2f3a62ca3ea25bb59a62d57689f5ef338a0ca6221e8e8d92bbc38d46b43",
                "869e7edb4ca328e560bc543bfa4e6ed676314f6a8be49e2364985c3fe47a640d",
            ),
        ),
    )
    for predecessor in predecessors
)


# Scientific identity authority: exact application-only pairs. Stable row IDs
# replace display-label comparisons; serializers and application math are unchanged.
# Every previously admitted producer is listed directly, never accepted by chaining.
_SCIENTIFIC_AUTHORITY_PREDECESSORS = tuple(
    SavedStateCompatibility(operation, predecessor, consumer, serializer)
    for operation, serializer, consumer, predecessors in (
        (
            "model.pca",
            "spectrasherpa.model-artifact.pca/3",
            "5e809716a8266c4ddd5fb3902b8a68c264019fd05237bdb1397f664ae31dea10",
            (
                "ad9ee0dc72e2a6e9984134d8cfd7da6176ae725641c240f488f31713b57fcf94",
                "def76c765075b59a536e8c6bd72be0418c20d0ea4611f11ce5ec7f1a17ca891b",
                "c8f6c57e2e5ffe3f7ff3a6f5528cfef28ceea6eabfdac4d2c4572481d391ca75",
                "2d4457cd7ca9ce699326aad70e1b4a77deb74d6cea88afd08066f106f45df161",
                "eeca5bea6642ec33c4a51c825acd58217d1a8c17784cfa318e4840e4c4ba73a9",
            ),
        ),
        (
            "classification.plsda",
            "spectrasherpa.sherpa-plsda-state/5",
            "7e2148763934669f62e9de52982a9e75746e9e118ccfad820afcfd7a9230e4d0",
            (
                "f691b98c691e207f7e3e1d2eed74e0236212465646e244c8c5dff9593254e6eb",
                "00d9f4d468b96d949d1941e902bb8af727a16e22dc83cea93f22912a38fa3603",
                "381926c2a35efa9c40ba364e2ef43f6055ac8133dd5754d32d5478fb916aa580",
                "bae0976d0412483f985d6ad1e828cf39f8e5df5c82bb6d1284183781c4ce64ea",
                "a42f6b7a15955e08e7ec4c63fd335b17634454e21ff34b02f07a2077bea67cdb",
                "5cdcd5f0efd26e824c9c27f854d3feccca3be0018678602ef7882c30a5f645db",
                "d7044e4303ac8a2a1b32e1fff471b06ddfa33fcee0258c3d1576ebcf2b352db9",
            ),
        ),
        (
            "classification.simca",
            "spectrasherpa.model-artifact.simca/2",
            "16dfeba33f742c80aad2e8ae2dcccb42d430215b20b2fdfb77179f821db52034",
            (
                "58ae844cdcd14833a6da09a7f658e979ed08d812fc5bed7ef9d230be6e79d72e",
                "fb0f84fec93cc374fbdd00797ea361f8c9a83d22b6021f242815b4e83cecc0f0",
            ),
        ),
        (
            "classification.knn",
            "spectrasherpa.model-artifact.knn/2",
            "8acc66bc0b248e2ebfbd89f041dd0513b3505740fa5a2b5e3b4dbccba81f1206",
            (
                "b75296b1e07af53623dfaf5e859b759d089eb1b4145a415bc555ff59cf4fec8a",
                "7f188a7485c4774ccaa67d7efcf0cd95e35c07682633e9b5265d48f5e568be92",
            ),
        ),
        (
            "model.parafac",
            "spectrasherpa.model-artifact.parafac/2",
            "caa04a3f25923cfc7d83fe38defd47db25fcb10be1375d51d516ebc82b544ac0",
            (
                "dfcbb2f3a62ca3ea25bb59a62d57689f5ef338a0ca6221e8e8d92bbc38d46b43",
                "869e7edb4ca328e560bc543bfa4e6ed676314f6a8be49e2364985c3fe47a640d",
                "3c1525353cb993b328366260f5b751a2275048e2c39322ca424a91692ad24f68",
            ),
        ),
    )
    for predecessor in predecessors
)


# Explicit feature-coordinate declarations only; fitted schemas and numerics
# are unchanged. These are direct application registrations, never graph replay.
_FEATURE_PRESENTATION_PREDECESSORS = tuple(
    SavedStateCompatibility(operation, predecessor, consumer, serializer)
    for operation, serializer, consumer, predecessors in (
        (
            "model.fitted_pls",
            "spectra.sherpa-simpls-regression-json/9",
            "473b586d631d966d9a76a32ec3788f95b7aea3771fb8981256475061d1b52871",
            (
                "3543ba77a37677b1b5446a1fa3ff8e012cbfed71a7f6bbb75edf0ca89cbceef4",
                "3939dc715653c735c11d3993942bd8e8baf5343fd42e21341d5cde130dafdde3",
                "5ae3215d3c522a75b16baecdf35e736537052f411fbf9833509a535320ee27d5",
                "9db6a10ca3c53faf7b0a69cee4aba35ebef148019ca21bf09ed226d578456997",
            ),
        ),
        (
            "classification.plsda",
            "spectrasherpa.sherpa-plsda-state/5",
            "526a54177bad1ec421ec319c031f6ba322fa431e7235cf35604e14d7ecf23f6c",
            (
                "00d9f4d468b96d949d1941e902bb8af727a16e22dc83cea93f22912a38fa3603",
                "381926c2a35efa9c40ba364e2ef43f6055ac8133dd5754d32d5478fb916aa580",
                "5cdcd5f0efd26e824c9c27f854d3feccca3be0018678602ef7882c30a5f645db",
                "7e2148763934669f62e9de52982a9e75746e9e118ccfad820afcfd7a9230e4d0",
                "a42f6b7a15955e08e7ec4c63fd335b17634454e21ff34b02f07a2077bea67cdb",
                "bae0976d0412483f985d6ad1e828cf39f8e5df5c82bb6d1284183781c4ce64ea",
                "d7044e4303ac8a2a1b32e1fff471b06ddfa33fcee0258c3d1576ebcf2b352db9",
                "f691b98c691e207f7e3e1d2eed74e0236212465646e244c8c5dff9593254e6eb",
            ),
        ),
    )
    for predecessor in predecessors
)


_FEATURE_PRESENTATION_PREDECESSORS += tuple(
    SavedStateCompatibility(operation, predecessor, consumer, serializer)
    for operation, serializer, consumer, predecessors in (
        (
            "model.fitted_linear_regression",
            "spectrasherpa.model.fitted_linear_regression/1",
            "10b125ffb88229b92cfe1eac67e5717117cfdf57d485b3e370abb2ef8910f6a7",
            (
                "29ba32c09e04d094afdc28724b86615a0d77e3946c3990f5f181a539ca8eff6c",
                "04d5ea448432137158df7b412286a17a5fe3498f5589ce53b33414fad2388b2b",
                "a9c2343c3eb8cec79c5e25f14bf57a7793b7bbc7449eba0bc8249ad839c4463b",
                "19380f7cbefd4bd7196649760982a8d473d4062d86bfe6f8fdbef24dea042f53",
                "d4be993d68d26c1c38e6c09115713fe8111bf5f4ba559f75e9e8dc7d03c86e0e",
                "63501135129058b92cd8b6d0db33d5d61d3407c0be4f25a53f984d4a0101e27a",
            ),
        ),
        (
            "model.fitted_pcr",
            "spectrasherpa.model.fitted_pcr/1",
            "577777179c36fedf0338c84a003e9080aa8879043e2ad0e19e7dccc5f618c201",
            (
                "905cef6cd41f355e0f9a8e6847a03377f4de3c62c262aa8ce718055124b44cb6",
                "a207b7fc520763105b633ca6d99eb267872c38ed54dc6854082b7be1bd1756b8",
                "7a58390a7bfb79ed0e7920dae41c2de5a3d8c6d8ca323754c3000fb9cd6cf4a4",
                "b0b7e0e32445d63b864b27cc16a6831b9561a35a3614efd19220343902c45b3f",
                "18c724b705c6c1331a82a45e7c4f7c2c8a6c4b91fb375385e3e146f3f39b9b11",
                "7f6040c174cae2889250e6a4bc22620af172207109a1d6ff0fe66ad35937f9de",
            ),
        ),
        (
            "model.fitted_svr",
            "spectrasherpa.model.fitted_svr/1",
            "cde922310dc4713ab5349720f865595fee13c8c2a53b60f68708ceed9882bae0",
            (
                "0daa0a05e555974ab7810bc97ddecc09abb00c24f7b5f6014be8a99aaee1b97b",
                "29942ded909354f2ef273444108c7feb54525539ca8a24f091d7be9e3136decb",
                "d3c36c524644edab0a1076190155baad4340ab549e34fc7a0e67b38f2d4f0a83",
                "321d4a0411f164d20a3904dc438d886b1fb807c19200a2bb640ceaeb6169fc24",
                "f69be607b175147534980ea0afe932a6af4a846b2734d121dc76c9dceed65843",
                "6015b47482335d0931239f6a52fea6825979c43c055e319c69deb3129b344c67",
            ),
        ),
    )
    for predecessor in predecessors
)


# Reviewed typed input-refusal classification only. Comparison conditions, fitted
# schemas and numerics are unchanged. Every accepted producer is explicit;
# these registrations never authorize reverse/transitive or historical execution.
_DIAGNOSTIC_REFUSAL_PREDECESSORS = tuple(
    SavedStateCompatibility(operation, predecessor, consumer, serializer)
    for operation, serializer, consumer, predecessors in (
        (
            "classification.knn",
            "spectrasherpa.model-artifact.knn/2",
            "df59b9d414abefb1c93de58ef405f3044ad4c6a02b23dd62cf8cd38c131b58a7",
            (
                "7f188a7485c4774ccaa67d7efcf0cd95e35c07682633e9b5265d48f5e568be92",
                "8acc66bc0b248e2ebfbd89f041dd0513b3505740fa5a2b5e3b4dbccba81f1206",
                "b75296b1e07af53623dfaf5e859b759d089eb1b4145a415bc555ff59cf4fec8a",
            ),
        ),
        (
            "classification.plsda",
            "spectrasherpa.sherpa-plsda-state/5",
            "85b2a1fd3938dee8a3a12f61397a07052883cd3f0bfa4d977151b600fe4992b6",
            (
                "00d9f4d468b96d949d1941e902bb8af727a16e22dc83cea93f22912a38fa3603",
                "381926c2a35efa9c40ba364e2ef43f6055ac8133dd5754d32d5478fb916aa580",
                "526a54177bad1ec421ec319c031f6ba322fa431e7235cf35604e14d7ecf23f6c",
                "5cdcd5f0efd26e824c9c27f854d3feccca3be0018678602ef7882c30a5f645db",
                "7e2148763934669f62e9de52982a9e75746e9e118ccfad820afcfd7a9230e4d0",
                "a42f6b7a15955e08e7ec4c63fd335b17634454e21ff34b02f07a2077bea67cdb",
                "bae0976d0412483f985d6ad1e828cf39f8e5df5c82bb6d1284183781c4ce64ea",
                "d7044e4303ac8a2a1b32e1fff471b06ddfa33fcee0258c3d1576ebcf2b352db9",
                "f691b98c691e207f7e3e1d2eed74e0236212465646e244c8c5dff9593254e6eb",
            ),
        ),
        (
            "classification.simca",
            "spectrasherpa.model-artifact.simca/2",
            "2a591ac8626fe115463326b7f6b30b1ad3721c6392e6e4a07af786de13777388",
            (
                "16dfeba33f742c80aad2e8ae2dcccb42d430215b20b2fdfb77179f821db52034",
                "58ae844cdcd14833a6da09a7f658e979ed08d812fc5bed7ef9d230be6e79d72e",
                "fb0f84fec93cc374fbdd00797ea361f8c9a83d22b6021f242815b4e83cecc0f0",
            ),
        ),
        (
            "model.fitted_linear_regression",
            "spectrasherpa.model.fitted_linear_regression/1",
            "a0a31850e5ec62ce5d3d45050af62f715306d1da9d84442d76d70b1b738303f8",
            (
                "04d5ea448432137158df7b412286a17a5fe3498f5589ce53b33414fad2388b2b",
                "10b125ffb88229b92cfe1eac67e5717117cfdf57d485b3e370abb2ef8910f6a7",
                "19380f7cbefd4bd7196649760982a8d473d4062d86bfe6f8fdbef24dea042f53",
                "29ba32c09e04d094afdc28724b86615a0d77e3946c3990f5f181a539ca8eff6c",
                "63501135129058b92cd8b6d0db33d5d61d3407c0be4f25a53f984d4a0101e27a",
                "a9c2343c3eb8cec79c5e25f14bf57a7793b7bbc7449eba0bc8249ad839c4463b",
                "d4be993d68d26c1c38e6c09115713fe8111bf5f4ba559f75e9e8dc7d03c86e0e",
            ),
        ),
        (
            "model.fitted_pcr",
            "spectrasherpa.model.fitted_pcr/1",
            "e76876f01548800f4b3ee2bdf0382359e046793a1e02e61e424e17b552256bf3",
            (
                "18c724b705c6c1331a82a45e7c4f7c2c8a6c4b91fb375385e3e146f3f39b9b11",
                "577777179c36fedf0338c84a003e9080aa8879043e2ad0e19e7dccc5f618c201",
                "7a58390a7bfb79ed0e7920dae41c2de5a3d8c6d8ca323754c3000fb9cd6cf4a4",
                "7f6040c174cae2889250e6a4bc22620af172207109a1d6ff0fe66ad35937f9de",
                "905cef6cd41f355e0f9a8e6847a03377f4de3c62c262aa8ce718055124b44cb6",
                "a207b7fc520763105b633ca6d99eb267872c38ed54dc6854082b7be1bd1756b8",
                "b0b7e0e32445d63b864b27cc16a6831b9561a35a3614efd19220343902c45b3f",
            ),
        ),
        (
            "model.fitted_svr",
            "spectrasherpa.model.fitted_svr/1",
            "a6be415b3b1ed88d25ef0a220d1059031ada900f4c470d2a7cb762c250edf8af",
            (
                "0daa0a05e555974ab7810bc97ddecc09abb00c24f7b5f6014be8a99aaee1b97b",
                "29942ded909354f2ef273444108c7feb54525539ca8a24f091d7be9e3136decb",
                "321d4a0411f164d20a3904dc438d886b1fb807c19200a2bb640ceaeb6169fc24",
                "6015b47482335d0931239f6a52fea6825979c43c055e319c69deb3129b344c67",
                "cde922310dc4713ab5349720f865595fee13c8c2a53b60f68708ceed9882bae0",
                "d3c36c524644edab0a1076190155baad4340ab549e34fc7a0e67b38f2d4f0a83",
                "f69be607b175147534980ea0afe932a6af4a846b2734d121dc76c9dceed65843",
            ),
        ),
        (
            "model.ica",
            "spectrasherpa.model-artifact.fastica/2",
            "96cf3f6dd097f4bbe30b4dcaf2c70f919fdb7abdce90b9d51ba4f25aa4a2427e",
            ("053d4bf663ea8242c2ad400629f7a9436035a826781346966cb62d95a19cac5a",),
        ),
        (
            "model.mcr_als",
            "spectrasherpa.model-artifact.mcr-als/2",
            "bc1c45f468420d8931ff66c71b388abaf32e1d459cc35a6b1d668c819470389e",
            ("ce5de4a28b2258eed1ad44509ae8f0aa9952f7f8b7d5097116ad55f5b21ba9d3",),
        ),
        (
            "model.pca",
            "spectrasherpa.model-artifact.pca/3",
            "85b458d4b762f028fd9e825c47642460faf9f4682122def13416c88082a879f6",
            (
                "2d4457cd7ca9ce699326aad70e1b4a77deb74d6cea88afd08066f106f45df161",
                "5e809716a8266c4ddd5fb3902b8a68c264019fd05237bdb1397f664ae31dea10",
                "ad9ee0dc72e2a6e9984134d8cfd7da6176ae725641c240f488f31713b57fcf94",
                "c8f6c57e2e5ffe3f7ff3a6f5528cfef28ceea6eabfdac4d2c4572481d391ca75",
                "def76c765075b59a536e8c6bd72be0418c20d0ea4611f11ce5ec7f1a17ca891b",
                "eeca5bea6642ec33c4a51c825acd58217d1a8c17784cfa318e4840e4c4ba73a9",
            ),
        ),
    )
    for predecessor in predecessors
)


# Exact application-only continuity after scientific display/CV dependency
# binding. Fitted arrays, serializers and custody are unchanged; no fit or
# historical execution is admitted, and no transitive inference is performed.
_SCIENTIFIC_AUDIT_PREDECESSORS = tuple(
    SavedStateCompatibility(operation, predecessor, consumer, serializer)
    for operation, serializer, consumer, predecessors in (
        (
            "classification.plsda",
            "spectrasherpa.sherpa-plsda-state/5",
            "50f7565a6e8ef6e6ce7b92e730588b9f1d1ef334015a8cf50555a793ed7815a2",
            (
                "00d9f4d468b96d949d1941e902bb8af727a16e22dc83cea93f22912a38fa3603",
                "381926c2a35efa9c40ba364e2ef43f6055ac8133dd5754d32d5478fb916aa580",
                "526a54177bad1ec421ec319c031f6ba322fa431e7235cf35604e14d7ecf23f6c",
                "5cdcd5f0efd26e824c9c27f854d3feccca3be0018678602ef7882c30a5f645db",
                "7e2148763934669f62e9de52982a9e75746e9e118ccfad820afcfd7a9230e4d0",
                "85b2a1fd3938dee8a3a12f61397a07052883cd3f0bfa4d977151b600fe4992b6",
                "a42f6b7a15955e08e7ec4c63fd335b17634454e21ff34b02f07a2077bea67cdb",
                "bae0976d0412483f985d6ad1e828cf39f8e5df5c82bb6d1284183781c4ce64ea",
                "d7044e4303ac8a2a1b32e1fff471b06ddfa33fcee0258c3d1576ebcf2b352db9",
                "f691b98c691e207f7e3e1d2eed74e0236212465646e244c8c5dff9593254e6eb",
            ),
        ),
        (
            "model.fitted_linear_regression",
            "spectrasherpa.model.fitted_linear_regression/1",
            "0ba997bbc87209703db011f38850ee82d93027bb72ab28db27aa108a8f9cca9a",
            (
                "04d5ea448432137158df7b412286a17a5fe3498f5589ce53b33414fad2388b2b",
                "10b125ffb88229b92cfe1eac67e5717117cfdf57d485b3e370abb2ef8910f6a7",
                "19380f7cbefd4bd7196649760982a8d473d4062d86bfe6f8fdbef24dea042f53",
                "29ba32c09e04d094afdc28724b86615a0d77e3946c3990f5f181a539ca8eff6c",
                "63501135129058b92cd8b6d0db33d5d61d3407c0be4f25a53f984d4a0101e27a",
                "a0a31850e5ec62ce5d3d45050af62f715306d1da9d84442d76d70b1b738303f8",
                "a9c2343c3eb8cec79c5e25f14bf57a7793b7bbc7449eba0bc8249ad839c4463b",
                "d4be993d68d26c1c38e6c09115713fe8111bf5f4ba559f75e9e8dc7d03c86e0e",
            ),
        ),
        (
            "model.fitted_pcr",
            "spectrasherpa.model.fitted_pcr/1",
            "99359a3588dfe55e29fd32428ce896d1ca503e3472e8b17a5982ed24d72a0d0d",
            (
                "18c724b705c6c1331a82a45e7c4f7c2c8a6c4b91fb375385e3e146f3f39b9b11",
                "577777179c36fedf0338c84a003e9080aa8879043e2ad0e19e7dccc5f618c201",
                "7a58390a7bfb79ed0e7920dae41c2de5a3d8c6d8ca323754c3000fb9cd6cf4a4",
                "7f6040c174cae2889250e6a4bc22620af172207109a1d6ff0fe66ad35937f9de",
                "905cef6cd41f355e0f9a8e6847a03377f4de3c62c262aa8ce718055124b44cb6",
                "a207b7fc520763105b633ca6d99eb267872c38ed54dc6854082b7be1bd1756b8",
                "b0b7e0e32445d63b864b27cc16a6831b9561a35a3614efd19220343902c45b3f",
                "e76876f01548800f4b3ee2bdf0382359e046793a1e02e61e424e17b552256bf3",
            ),
        ),
        (
            "model.fitted_pls",
            "spectra.sherpa-simpls-regression-json/9",
            "ba02705c9868ae460e80af30207f8fa1c60f5ff20e8e6588be267292811472da",
            (
                "3543ba77a37677b1b5446a1fa3ff8e012cbfed71a7f6bbb75edf0ca89cbceef4",
                "3939dc715653c735c11d3993942bd8e8baf5343fd42e21341d5cde130dafdde3",
                "473b586d631d966d9a76a32ec3788f95b7aea3771fb8981256475061d1b52871",
                "5ae3215d3c522a75b16baecdf35e736537052f411fbf9833509a535320ee27d5",
                "9db6a10ca3c53faf7b0a69cee4aba35ebef148019ca21bf09ed226d578456997",
            ),
        ),
        (
            "model.fitted_svr",
            "spectrasherpa.model.fitted_svr/1",
            "b8ba060d1154848d0f96e25a0178c0c5eeff6658a4fc36de6ae3f7c82cb3f7ed",
            (
                "0daa0a05e555974ab7810bc97ddecc09abb00c24f7b5f6014be8a99aaee1b97b",
                "29942ded909354f2ef273444108c7feb54525539ca8a24f091d7be9e3136decb",
                "321d4a0411f164d20a3904dc438d886b1fb807c19200a2bb640ceaeb6169fc24",
                "6015b47482335d0931239f6a52fea6825979c43c055e319c69deb3129b344c67",
                "a6be415b3b1ed88d25ef0a220d1059031ada900f4c470d2a7cb762c250edf8af",
                "cde922310dc4713ab5349720f865595fee13c8c2a53b60f68708ceed9882bae0",
                "d3c36c524644edab0a1076190155baad4340ab549e34fc7a0e67b38f2d4f0a83",
                "f69be607b175147534980ea0afe932a6af4a846b2734d121dc76c9dceed65843",
            ),
        ),
        (
            "model.pca",
            "spectrasherpa.model-artifact.pca/3",
            "bcf69d89f62cb9e9ad1cfb46fc1f32b258c130dd571eb457df73fb535f685f0f",
            (
                "2d4457cd7ca9ce699326aad70e1b4a77deb74d6cea88afd08066f106f45df161",
                "5e809716a8266c4ddd5fb3902b8a68c264019fd05237bdb1397f664ae31dea10",
                "85b458d4b762f028fd9e825c47642460faf9f4682122def13416c88082a879f6",
                "ad9ee0dc72e2a6e9984134d8cfd7da6176ae725641c240f488f31713b57fcf94",
                "c8f6c57e2e5ffe3f7ff3a6f5528cfef28ceea6eabfdac4d2c4572481d391ca75",
                "def76c765075b59a536e8c6bd72be0418c20d0ea4611f11ce5ec7f1a17ca891b",
                "eeca5bea6642ec33c4a51c825acd58217d1a8c17784cfa318e4840e4c4ba73a9",
            ),
        ),
    )
    for predecessor in predecessors
)


@lru_cache(maxsize=1)
def saved_state_compatibilities() -> tuple[SavedStateCompatibility, ...]:
    """Reviewed inference producers only; no application or cohort-only nodes."""

    catalog = predecessor_catalog()
    result = []
    for operation in (
        "model.fitted_pls",
        "model.fitted_pcr",
        "model.fitted_svr",
        "model.fitted_linear_regression",
        "model.kmeans",
        "model.parafac",
    ):
        record = catalog["contracts"][operation]
        contract = NodeExecutionContract.from_dict(record["payload"])
        if contract.digest != record["digest"] or contract.payload["operation_id"] != operation:
            raise ValueError("trusted predecessor contract identity mismatch")
        result.append(
            SavedStateCompatibility(
                operation,
                contract.digest,
                catalog["current_contracts"][operation],
                contract.payload["fitted_state_serializer"],
            )
        )
    return tuple(result)


# Source curation/display hooks change implementation identities, not fitted
# state serializers or application formulas. Each previously admitted producer
# is bound directly to the exact current reader; this grants no old execution.
_WORKFLOW_POPULATION_PREDECESSORS = tuple(
    SavedStateCompatibility(operation, predecessor, consumer, serializer)
    for operation, serializer, consumer, predecessors in (
        (
            "classification.plsda",
            "spectrasherpa.sherpa-plsda-state/5",
            "1775c23851d9ec5231755349dbf04ee2dcade3af8963e2e68e7911657316a236",
            (
                "00d9f4d468b96d949d1941e902bb8af727a16e22dc83cea93f22912a38fa3603",
                "381926c2a35efa9c40ba364e2ef43f6055ac8133dd5754d32d5478fb916aa580",
                "50f7565a6e8ef6e6ce7b92e730588b9f1d1ef334015a8cf50555a793ed7815a2",
                "526a54177bad1ec421ec319c031f6ba322fa431e7235cf35604e14d7ecf23f6c",
                "5cdcd5f0efd26e824c9c27f854d3feccca3be0018678602ef7882c30a5f645db",
                "7e2148763934669f62e9de52982a9e75746e9e118ccfad820afcfd7a9230e4d0",
                "85b2a1fd3938dee8a3a12f61397a07052883cd3f0bfa4d977151b600fe4992b6",
                "a42f6b7a15955e08e7ec4c63fd335b17634454e21ff34b02f07a2077bea67cdb",
                "bae0976d0412483f985d6ad1e828cf39f8e5df5c82bb6d1284183781c4ce64ea",
                "d7044e4303ac8a2a1b32e1fff471b06ddfa33fcee0258c3d1576ebcf2b352db9",
                "f691b98c691e207f7e3e1d2eed74e0236212465646e244c8c5dff9593254e6eb",
            ),
        ),
        (
            "model.fitted_pls",
            "spectra.sherpa-simpls-regression-json/9",
            "d1c86b21218f0191716a6c696fc97d737079c6847afbe6fd4fb168b17acf201e",
            (
                "3543ba77a37677b1b5446a1fa3ff8e012cbfed71a7f6bbb75edf0ca89cbceef4",
                "3939dc715653c735c11d3993942bd8e8baf5343fd42e21341d5cde130dafdde3",
                "473b586d631d966d9a76a32ec3788f95b7aea3771fb8981256475061d1b52871",
                "5ae3215d3c522a75b16baecdf35e736537052f411fbf9833509a535320ee27d5",
                "9db6a10ca3c53faf7b0a69cee4aba35ebef148019ca21bf09ed226d578456997",
                "ba02705c9868ae460e80af30207f8fa1c60f5ff20e8e6588be267292811472da",
            ),
        ),
        (
            "model.pca",
            "spectrasherpa.model-artifact.pca/3",
            "7f5425b11e126eb8c8359dd480e9af00c62a1d852fa372bed41e31c08d5cbf60",
            (
                "869a320a282d9484457f4e3237a0a098c26403c65ed1e699482403231630b608",
                "2d4457cd7ca9ce699326aad70e1b4a77deb74d6cea88afd08066f106f45df161",
                "5e809716a8266c4ddd5fb3902b8a68c264019fd05237bdb1397f664ae31dea10",
                "85b458d4b762f028fd9e825c47642460faf9f4682122def13416c88082a879f6",
                "ad9ee0dc72e2a6e9984134d8cfd7da6176ae725641c240f488f31713b57fcf94",
                "bcf69d89f62cb9e9ad1cfb46fc1f32b258c130dd571eb457df73fb535f685f0f",
                "c8f6c57e2e5ffe3f7ff3a6f5528cfef28ceea6eabfdac4d2c4572481d391ca75",
                "def76c765075b59a536e8c6bd72be0418c20d0ea4611f11ce5ec7f1a17ca891b",
                "eeca5bea6642ec33c4a51c825acd58217d1a8c17784cfa318e4840e4c4ba73a9",
            ),
        ),
    )
    for predecessor in predecessors
)


# Reviewed display-only input reuse: unchanged fit/application math and arrays.
# These are direct exact pairs, not transitive admission of arbitrary states.
_PCA_DISPLAY_INPUT_REUSE_PREDECESSORS = tuple(
    SavedStateCompatibility(
        "model.pca",
        predecessor,
        "1f31f0ab7581b4f68319d01574545fb3038f640c171c2f2df2dc68f48ce29b3f",
        "spectrasherpa.model-artifact.pca/3",
    )
    for predecessor in (
        "7f5425b11e126eb8c8359dd480e9af00c62a1d852fa372bed41e31c08d5cbf60",
        *(
            entry.predecessor_digest
            for entry in _WORKFLOW_POPULATION_PREDECESSORS
            if entry.operation_id == "model.pca"
            and entry.serializer == "spectrasherpa.model-artifact.pca/3"
            and entry.consumer_digest == "7f5425b11e126eb8c8359dd480e9af00c62a1d852fa372bed41e31c08d5cbf60"
        ),
    )
)


# Reviewed handoff repair: sample labels/typed IDs change only comparison
# presentation. Fit mathematics and serialized fitted state remain unchanged.
# Explicit pairs preserve known application producers; no transitive inference,
# reverse aliases, historical execution, or MCR truth-scoring alias is granted.
_HANDOFF_PRESENTATION_PREDECESSORS = tuple(
    SavedStateCompatibility(operation, predecessor, consumer, serializer)
    for operation, serializer, consumer, predecessors in (
        (
            "model.fitted_linear_regression",
            "spectrasherpa.model.fitted_linear_regression/1",
            "e67835fc9e93b0a1b5dcc306ed3cfcbbcae86eb515af3f7b730fe48cc1d79782",
            (
                "f28fc334028632f8bfce32aded3019e2d4094846825d0573b743f8b513b4f69f",
                "953c95ef58def16768d7280ee71e94f3837ab7d3d2076d48999804df3e32af23",
                "04d5ea448432137158df7b412286a17a5fe3498f5589ce53b33414fad2388b2b",
                "0ba997bbc87209703db011f38850ee82d93027bb72ab28db27aa108a8f9cca9a",
                "10b125ffb88229b92cfe1eac67e5717117cfdf57d485b3e370abb2ef8910f6a7",
                "19380f7cbefd4bd7196649760982a8d473d4062d86bfe6f8fdbef24dea042f53",
                "29ba32c09e04d094afdc28724b86615a0d77e3946c3990f5f181a539ca8eff6c",
                "63501135129058b92cd8b6d0db33d5d61d3407c0be4f25a53f984d4a0101e27a",
                "a0a31850e5ec62ce5d3d45050af62f715306d1da9d84442d76d70b1b738303f8",
                "a9c2343c3eb8cec79c5e25f14bf57a7793b7bbc7449eba0bc8249ad839c4463b",
                "d4be993d68d26c1c38e6c09115713fe8111bf5f4ba559f75e9e8dc7d03c86e0e",
            ),
        ),
        (
            "model.fitted_pcr",
            "spectrasherpa.model.fitted_pcr/1",
            "25f5e986f615ae0e787dfecbac7b3a544cd2a68583fc6cb213c60773c9639b9e",
            (
                "af58a7e90bc1a7dffae447ab12048fa8b702ec493a86c256711ef0a3ccce2f63",
                "754a5a53c49fda40269196838397458ffa26d6542953b2200c595e8d4a298f2a",
                "18c724b705c6c1331a82a45e7c4f7c2c8a6c4b91fb375385e3e146f3f39b9b11",
                "577777179c36fedf0338c84a003e9080aa8879043e2ad0e19e7dccc5f618c201",
                "7a58390a7bfb79ed0e7920dae41c2de5a3d8c6d8ca323754c3000fb9cd6cf4a4",
                "7f6040c174cae2889250e6a4bc22620af172207109a1d6ff0fe66ad35937f9de",
                "905cef6cd41f355e0f9a8e6847a03377f4de3c62c262aa8ce718055124b44cb6",
                "99359a3588dfe55e29fd32428ce896d1ca503e3472e8b17a5982ed24d72a0d0d",
                "a207b7fc520763105b633ca6d99eb267872c38ed54dc6854082b7be1bd1756b8",
                "b0b7e0e32445d63b864b27cc16a6831b9561a35a3614efd19220343902c45b3f",
                "e76876f01548800f4b3ee2bdf0382359e046793a1e02e61e424e17b552256bf3",
            ),
        ),
        (
            "model.fitted_pls",
            "spectra.sherpa-simpls-regression-json/9",
            "2252dec1ff34b651be6480a68a10662470aeaa566bfb9c179eba04f0d87c83e4",
            (
                "7e577601daba52133d0e63f7496614960747b78a438c03c01297c22b28226012",
                "0544090d89826af9fe58a26321d966d36aeb55d36373e4789b6897ef7752254a",
                "a4c4da78fab49c9c21badb8b0e851ff28d6c0459b267943a6a7e0183f7ed128d",
                "3543ba77a37677b1b5446a1fa3ff8e012cbfed71a7f6bbb75edf0ca89cbceef4",
                "3939dc715653c735c11d3993942bd8e8baf5343fd42e21341d5cde130dafdde3",
                "473b586d631d966d9a76a32ec3788f95b7aea3771fb8981256475061d1b52871",
                "5ae3215d3c522a75b16baecdf35e736537052f411fbf9833509a535320ee27d5",
                "9db6a10ca3c53faf7b0a69cee4aba35ebef148019ca21bf09ed226d578456997",
                "ba02705c9868ae460e80af30207f8fa1c60f5ff20e8e6588be267292811472da",
                "d1c86b21218f0191716a6c696fc97d737079c6847afbe6fd4fb168b17acf201e",
            ),
        ),
        (
            "model.fitted_svr",
            "spectrasherpa.model.fitted_svr/1",
            "fe7266dee9a09f27a7be7fae4ecba2c38af9c643d9f1bd71b67b8884cc49ea1d",
            (
                "598257753f8ef867cf069372e8cdfb88d1a2ba3f6a862b12a8afd12e41b11179",
                "4e8a05f4ca0147570f038542448c3391444ee5df09405c8a37a506599cb66344",
                "0daa0a05e555974ab7810bc97ddecc09abb00c24f7b5f6014be8a99aaee1b97b",
                "29942ded909354f2ef273444108c7feb54525539ca8a24f091d7be9e3136decb",
                "321d4a0411f164d20a3904dc438d886b1fb807c19200a2bb640ceaeb6169fc24",
                "6015b47482335d0931239f6a52fea6825979c43c055e319c69deb3129b344c67",
                "a6be415b3b1ed88d25ef0a220d1059031ada900f4c470d2a7cb762c250edf8af",
                "b8ba060d1154848d0f96e25a0178c0c5eeff6658a4fc36de6ae3f7c82cb3f7ed",
                "cde922310dc4713ab5349720f865595fee13c8c2a53b60f68708ceed9882bae0",
                "d3c36c524644edab0a1076190155baad4340ab549e34fc7a0e67b38f2d4f0a83",
                "f69be607b175147534980ea0afe932a6af4a846b2734d121dc76c9dceed65843",
            ),
        ),
    )
    for predecessor in predecessors
)


# Optional training-fold LV selection leaves the closed saved-state numerical
# application ABI unchanged. These exact directional pairs permit application
# only: old fits are neither relabelled nor replayed with automatic selection.
_AUTOMATIC_PLS_APPLICATION_PREDECESSORS = tuple(
    SavedStateCompatibility(operation, predecessor, consumer, serializer)
    for operation, serializer, consumer, predecessors in (
        (
            "model.fitted_pls",
            "spectra.sherpa-simpls-regression-json/9",
            "806989d7315252bbcf7130ede99ed641d4288b4e1c0ea573633875e868e21963",
            (
                "0544090d89826af9fe58a26321d966d36aeb55d36373e4789b6897ef7752254a",
                "2252dec1ff34b651be6480a68a10662470aeaa566bfb9c179eba04f0d87c83e4",
                "3543ba77a37677b1b5446a1fa3ff8e012cbfed71a7f6bbb75edf0ca89cbceef4",
                "3939dc715653c735c11d3993942bd8e8baf5343fd42e21341d5cde130dafdde3",
                "473b586d631d966d9a76a32ec3788f95b7aea3771fb8981256475061d1b52871",
                "5ae3215d3c522a75b16baecdf35e736537052f411fbf9833509a535320ee27d5",
                "7e577601daba52133d0e63f7496614960747b78a438c03c01297c22b28226012",
                "9db6a10ca3c53faf7b0a69cee4aba35ebef148019ca21bf09ed226d578456997",
                "a4c4da78fab49c9c21badb8b0e851ff28d6c0459b267943a6a7e0183f7ed128d",
                "ba02705c9868ae460e80af30207f8fa1c60f5ff20e8e6588be267292811472da",
                "d1c86b21218f0191716a6c696fc97d737079c6847afbe6fd4fb168b17acf201e",
            ),
        ),
        (
            "model.fitted_pcr",
            "spectrasherpa.model.fitted_pcr/1",
            "a5c5f2391a6d4fe5edb50253b6ddbc28759d4484ab95969e06174c4ed8b25f71",
            (
                "18c724b705c6c1331a82a45e7c4f7c2c8a6c4b91fb375385e3e146f3f39b9b11",
                "25f5e986f615ae0e787dfecbac7b3a544cd2a68583fc6cb213c60773c9639b9e",
                "577777179c36fedf0338c84a003e9080aa8879043e2ad0e19e7dccc5f618c201",
                "754a5a53c49fda40269196838397458ffa26d6542953b2200c595e8d4a298f2a",
                "7a58390a7bfb79ed0e7920dae41c2de5a3d8c6d8ca323754c3000fb9cd6cf4a4",
                "7f6040c174cae2889250e6a4bc22620af172207109a1d6ff0fe66ad35937f9de",
                "905cef6cd41f355e0f9a8e6847a03377f4de3c62c262aa8ce718055124b44cb6",
                "99359a3588dfe55e29fd32428ce896d1ca503e3472e8b17a5982ed24d72a0d0d",
                "a207b7fc520763105b633ca6d99eb267872c38ed54dc6854082b7be1bd1756b8",
                "af58a7e90bc1a7dffae447ab12048fa8b702ec493a86c256711ef0a3ccce2f63",
                "b0b7e0e32445d63b864b27cc16a6831b9561a35a3614efd19220343902c45b3f",
                "e76876f01548800f4b3ee2bdf0382359e046793a1e02e61e424e17b552256bf3",
            ),
        ),
        (
            "model.fitted_svr",
            "spectrasherpa.model.fitted_svr/1",
            "6fd3f58b2f4a69418498edb4979f9dc45c0685b4f84510f779b281dca5afd8b6",
            (
                "0daa0a05e555974ab7810bc97ddecc09abb00c24f7b5f6014be8a99aaee1b97b",
                "29942ded909354f2ef273444108c7feb54525539ca8a24f091d7be9e3136decb",
                "321d4a0411f164d20a3904dc438d886b1fb807c19200a2bb640ceaeb6169fc24",
                "4e8a05f4ca0147570f038542448c3391444ee5df09405c8a37a506599cb66344",
                "598257753f8ef867cf069372e8cdfb88d1a2ba3f6a862b12a8afd12e41b11179",
                "6015b47482335d0931239f6a52fea6825979c43c055e319c69deb3129b344c67",
                "a6be415b3b1ed88d25ef0a220d1059031ada900f4c470d2a7cb762c250edf8af",
                "b8ba060d1154848d0f96e25a0178c0c5eeff6658a4fc36de6ae3f7c82cb3f7ed",
                "cde922310dc4713ab5349720f865595fee13c8c2a53b60f68708ceed9882bae0",
                "d3c36c524644edab0a1076190155baad4340ab549e34fc7a0e67b38f2d4f0a83",
                "f69be607b175147534980ea0afe932a6af4a846b2734d121dc76c9dceed65843",
                "fe7266dee9a09f27a7be7fae4ecba2c38af9c643d9f1bd71b67b8884cc49ea1d",
            ),
        ),
        (
            "model.fitted_linear_regression",
            "spectrasherpa.model.fitted_linear_regression/1",
            "2126706c399de312076750bc4d54f33fb1736e88b3eb70df26b36ab38d25dba6",
            (
                "04d5ea448432137158df7b412286a17a5fe3498f5589ce53b33414fad2388b2b",
                "0ba997bbc87209703db011f38850ee82d93027bb72ab28db27aa108a8f9cca9a",
                "10b125ffb88229b92cfe1eac67e5717117cfdf57d485b3e370abb2ef8910f6a7",
                "19380f7cbefd4bd7196649760982a8d473d4062d86bfe6f8fdbef24dea042f53",
                "29ba32c09e04d094afdc28724b86615a0d77e3946c3990f5f181a539ca8eff6c",
                "63501135129058b92cd8b6d0db33d5d61d3407c0be4f25a53f984d4a0101e27a",
                "953c95ef58def16768d7280ee71e94f3837ab7d3d2076d48999804df3e32af23",
                "a0a31850e5ec62ce5d3d45050af62f715306d1da9d84442d76d70b1b738303f8",
                "a9c2343c3eb8cec79c5e25f14bf57a7793b7bbc7449eba0bc8249ad839c4463b",
                "d4be993d68d26c1c38e6c09115713fe8111bf5f4ba559f75e9e8dc7d03c86e0e",
                "e67835fc9e93b0a1b5dcc306ed3cfcbbcae86eb515af3f7b730fe48cc1d79782",
                "f28fc334028632f8bfce32aded3019e2d4094846825d0573b743f8b513b4f69f",
            ),
        ),
    )
    for predecessor in predecessors
)


# The specimen-independence guard changes optional CV availability only. The
# classifier fit, serialized state, and application mathematics are unchanged.
# Exact reviewed predecessors are granted application, never old execution.
_PLSDA_INDEPENDENCE_READERS = tuple(
    SavedStateCompatibility(
        "classification.plsda",
        predecessor,
        "ff671687b815e9647e7b1b0ead2edab5839422196dcdb150ae1de798b9cd6824",
        "spectrasherpa.sherpa-plsda-state/5",
    )
    for predecessor in (
        "00d9f4d468b96d949d1941e902bb8af727a16e22dc83cea93f22912a38fa3603",
        "1775c23851d9ec5231755349dbf04ee2dcade3af8963e2e68e7911657316a236",
        "381926c2a35efa9c40ba364e2ef43f6055ac8133dd5754d32d5478fb916aa580",
        "50f7565a6e8ef6e6ce7b92e730588b9f1d1ef334015a8cf50555a793ed7815a2",
        "526a54177bad1ec421ec319c031f6ba322fa431e7235cf35604e14d7ecf23f6c",
        "5cdcd5f0efd26e824c9c27f854d3feccca3be0018678602ef7882c30a5f645db",
        "7e2148763934669f62e9de52982a9e75746e9e118ccfad820afcfd7a9230e4d0",
        "85b2a1fd3938dee8a3a12f61397a07052883cd3f0bfa4d977151b600fe4992b6",
        "a42f6b7a15955e08e7ec4c63fd335b17634454e21ff34b02f07a2077bea67cdb",
        "bae0976d0412483f985d6ad1e828cf39f8e5df5c82bb6d1284183781c4ce64ea",
        "d7044e4303ac8a2a1b32e1fff471b06ddfa33fcee0258c3d1576ebcf2b352db9",
        "f691b98c691e207f7e3e1d2eed74e0236212465646e244c8c5dff9593254e6eb",
    )
)


# Qualification expands only sample-local preprocessing provenance. Saved-state
# mathematics/serializers are unchanged. Exact application-only readers do not
# authorize historical fits, profile rebinding, or transitive compatibility.
_PREPROCESSING_APPLICATION_PREDECESSORS = tuple(
    SavedStateCompatibility(operation, predecessor, consumer, serializer)
    for operation, serializer, consumer, predecessors in (
        (
            "model.pca",
            "spectrasherpa.model-artifact.pca/3",
            "3832e1488a123217d7068bcf33dae7aa982b5665dec00c402cfb034fd11064c4",
            (
                "1f31f0ab7581b4f68319d01574545fb3038f640c171c2f2df2dc68f48ce29b3f",
                "2d4457cd7ca9ce699326aad70e1b4a77deb74d6cea88afd08066f106f45df161",
                "5e809716a8266c4ddd5fb3902b8a68c264019fd05237bdb1397f664ae31dea10",
                "7f5425b11e126eb8c8359dd480e9af00c62a1d852fa372bed41e31c08d5cbf60",
                "85b458d4b762f028fd9e825c47642460faf9f4682122def13416c88082a879f6",
                "869a320a282d9484457f4e3237a0a098c26403c65ed1e699482403231630b608",
                "ad9ee0dc72e2a6e9984134d8cfd7da6176ae725641c240f488f31713b57fcf94",
                "bcf69d89f62cb9e9ad1cfb46fc1f32b258c130dd571eb457df73fb535f685f0f",
                "c8f6c57e2e5ffe3f7ff3a6f5528cfef28ceea6eabfdac4d2c4572481d391ca75",
                "def76c765075b59a536e8c6bd72be0418c20d0ea4611f11ce5ec7f1a17ca891b",
                "eeca5bea6642ec33c4a51c825acd58217d1a8c17784cfa318e4840e4c4ba73a9",
            ),
        ),
        (
            "model.fitted_pls",
            "spectra.sherpa-simpls-regression-json/9",
            "ec228e11a36dfdab98bf14f8bb1ebf829044325f57ae23f3f24016cb2a0994ac",
            (
                "0544090d89826af9fe58a26321d966d36aeb55d36373e4789b6897ef7752254a",
                "2252dec1ff34b651be6480a68a10662470aeaa566bfb9c179eba04f0d87c83e4",
                "3543ba77a37677b1b5446a1fa3ff8e012cbfed71a7f6bbb75edf0ca89cbceef4",
                "3939dc715653c735c11d3993942bd8e8baf5343fd42e21341d5cde130dafdde3",
                "473b586d631d966d9a76a32ec3788f95b7aea3771fb8981256475061d1b52871",
                "5ae3215d3c522a75b16baecdf35e736537052f411fbf9833509a535320ee27d5",
                "7e577601daba52133d0e63f7496614960747b78a438c03c01297c22b28226012",
                "806989d7315252bbcf7130ede99ed641d4288b4e1c0ea573633875e868e21963",
                "9db6a10ca3c53faf7b0a69cee4aba35ebef148019ca21bf09ed226d578456997",
                "a4c4da78fab49c9c21badb8b0e851ff28d6c0459b267943a6a7e0183f7ed128d",
                "ba02705c9868ae460e80af30207f8fa1c60f5ff20e8e6588be267292811472da",
                "d1c86b21218f0191716a6c696fc97d737079c6847afbe6fd4fb168b17acf201e",
            ),
        ),
        (
            "classification.plsda",
            "spectrasherpa.sherpa-plsda-state/5",
            "65017fa4efd2c518f7f07dbdd12c332cb472b13ee6b734b69f4c9569aa445b7f",
            (
                "00d9f4d468b96d949d1941e902bb8af727a16e22dc83cea93f22912a38fa3603",
                "1775c23851d9ec5231755349dbf04ee2dcade3af8963e2e68e7911657316a236",
                "381926c2a35efa9c40ba364e2ef43f6055ac8133dd5754d32d5478fb916aa580",
                "50f7565a6e8ef6e6ce7b92e730588b9f1d1ef334015a8cf50555a793ed7815a2",
                "526a54177bad1ec421ec319c031f6ba322fa431e7235cf35604e14d7ecf23f6c",
                "5cdcd5f0efd26e824c9c27f854d3feccca3be0018678602ef7882c30a5f645db",
                "7e2148763934669f62e9de52982a9e75746e9e118ccfad820afcfd7a9230e4d0",
                "85b2a1fd3938dee8a3a12f61397a07052883cd3f0bfa4d977151b600fe4992b6",
                "a42f6b7a15955e08e7ec4c63fd335b17634454e21ff34b02f07a2077bea67cdb",
                "bae0976d0412483f985d6ad1e828cf39f8e5df5c82bb6d1284183781c4ce64ea",
                "d7044e4303ac8a2a1b32e1fff471b06ddfa33fcee0258c3d1576ebcf2b352db9",
                "f691b98c691e207f7e3e1d2eed74e0236212465646e244c8c5dff9593254e6eb",
                "ff671687b815e9647e7b1b0ead2edab5839422196dcdb150ae1de798b9cd6824",
            ),
        ),
    )
    for predecessor in predecessors
)


# Typed diagnostic identities change only the fit producer source closure.
# Keep direct application-only pairs; no reverse or transitive inference.
_PLSDA_DIAGNOSTIC_IDENTITY_PREDECESSORS = tuple(
    SavedStateCompatibility(
        "classification.plsda",
        predecessor,
        "b4910376c363b3564a1fb959b52ab75ca93b7744f5b15d19caa582258ca43f43",
        "spectrasherpa.sherpa-plsda-state/5",
    )
    for predecessor in (
        "00d9f4d468b96d949d1941e902bb8af727a16e22dc83cea93f22912a38fa3603",
        "1775c23851d9ec5231755349dbf04ee2dcade3af8963e2e68e7911657316a236",
        "381926c2a35efa9c40ba364e2ef43f6055ac8133dd5754d32d5478fb916aa580",
        "50f7565a6e8ef6e6ce7b92e730588b9f1d1ef334015a8cf50555a793ed7815a2",
        "526a54177bad1ec421ec319c031f6ba322fa431e7235cf35604e14d7ecf23f6c",
        "5cdcd5f0efd26e824c9c27f854d3feccca3be0018678602ef7882c30a5f645db",
        "7e2148763934669f62e9de52982a9e75746e9e118ccfad820afcfd7a9230e4d0",
        "85b2a1fd3938dee8a3a12f61397a07052883cd3f0bfa4d977151b600fe4992b6",
        "a42f6b7a15955e08e7ec4c63fd335b17634454e21ff34b02f07a2077bea67cdb",
        "bae0976d0412483f985d6ad1e828cf39f8e5df5c82bb6d1284183781c4ce64ea",
        "d7044e4303ac8a2a1b32e1fff471b06ddfa33fcee0258c3d1576ebcf2b352db9",
        "f691b98c691e207f7e3e1d2eed74e0236212465646e244c8c5dff9593254e6eb",
        "ff671687b815e9647e7b1b0ead2edab5839422196dcdb150ae1de798b9cd6824",
        "65017fa4efd2c518f7f07dbdd12c332cb472b13ee6b734b69f4c9569aa445b7f",
    )
)


# Exact application-only continuity after admitting one sample-local baseline
# to automatic component CV. No fit mathematics or state serializer changed;
# every predecessor below was already admitted directly by the prior consumer.
_BASELINE_CV_APPLICATION_PREDECESSORS = tuple(
    SavedStateCompatibility(operation, predecessor, consumer, serializer)
    for operation, serializer, consumer, predecessors in (
        (
            "model.pca",
            "spectrasherpa.model-artifact.pca/3",
            "2bc923bbeb1055b2d795e9846efd6c735bf3f19a6ef2887923583235be481a8e",
            (
                "1f31f0ab7581b4f68319d01574545fb3038f640c171c2f2df2dc68f48ce29b3f",
                "2d4457cd7ca9ce699326aad70e1b4a77deb74d6cea88afd08066f106f45df161",
                "3832e1488a123217d7068bcf33dae7aa982b5665dec00c402cfb034fd11064c4",
                "5e809716a8266c4ddd5fb3902b8a68c264019fd05237bdb1397f664ae31dea10",
                "7f5425b11e126eb8c8359dd480e9af00c62a1d852fa372bed41e31c08d5cbf60",
                "85b458d4b762f028fd9e825c47642460faf9f4682122def13416c88082a879f6",
                "869a320a282d9484457f4e3237a0a098c26403c65ed1e699482403231630b608",
                "ad9ee0dc72e2a6e9984134d8cfd7da6176ae725641c240f488f31713b57fcf94",
                "bcf69d89f62cb9e9ad1cfb46fc1f32b258c130dd571eb457df73fb535f685f0f",
                "c8f6c57e2e5ffe3f7ff3a6f5528cfef28ceea6eabfdac4d2c4572481d391ca75",
                "def76c765075b59a536e8c6bd72be0418c20d0ea4611f11ce5ec7f1a17ca891b",
                "eeca5bea6642ec33c4a51c825acd58217d1a8c17784cfa318e4840e4c4ba73a9",
            ),
        ),
        (
            "model.fitted_pls",
            "spectra.sherpa-simpls-regression-json/9",
            "404bb89c9299a89b972ca02379148ef4ed3f92b437510cc4ca1fa4d6cad43b7f",
            (
                "0544090d89826af9fe58a26321d966d36aeb55d36373e4789b6897ef7752254a",
                "2252dec1ff34b651be6480a68a10662470aeaa566bfb9c179eba04f0d87c83e4",
                "3543ba77a37677b1b5446a1fa3ff8e012cbfed71a7f6bbb75edf0ca89cbceef4",
                "3939dc715653c735c11d3993942bd8e8baf5343fd42e21341d5cde130dafdde3",
                "473b586d631d966d9a76a32ec3788f95b7aea3771fb8981256475061d1b52871",
                "5ae3215d3c522a75b16baecdf35e736537052f411fbf9833509a535320ee27d5",
                "7e577601daba52133d0e63f7496614960747b78a438c03c01297c22b28226012",
                "806989d7315252bbcf7130ede99ed641d4288b4e1c0ea573633875e868e21963",
                "9db6a10ca3c53faf7b0a69cee4aba35ebef148019ca21bf09ed226d578456997",
                "a4c4da78fab49c9c21badb8b0e851ff28d6c0459b267943a6a7e0183f7ed128d",
                "ba02705c9868ae460e80af30207f8fa1c60f5ff20e8e6588be267292811472da",
                "d1c86b21218f0191716a6c696fc97d737079c6847afbe6fd4fb168b17acf201e",
                "ec228e11a36dfdab98bf14f8bb1ebf829044325f57ae23f3f24016cb2a0994ac",
            ),
        ),
        (
            "classification.plsda",
            "spectrasherpa.sherpa-plsda-state/5",
            "a87402af5087cf79b58c421a3e936e7eb4521e91df0ff3318fc13eef893615fd",
            (
                "00d9f4d468b96d949d1941e902bb8af727a16e22dc83cea93f22912a38fa3603",
                "1775c23851d9ec5231755349dbf04ee2dcade3af8963e2e68e7911657316a236",
                "381926c2a35efa9c40ba364e2ef43f6055ac8133dd5754d32d5478fb916aa580",
                "50f7565a6e8ef6e6ce7b92e730588b9f1d1ef334015a8cf50555a793ed7815a2",
                "526a54177bad1ec421ec319c031f6ba322fa431e7235cf35604e14d7ecf23f6c",
                "5cdcd5f0efd26e824c9c27f854d3feccca3be0018678602ef7882c30a5f645db",
                "65017fa4efd2c518f7f07dbdd12c332cb472b13ee6b734b69f4c9569aa445b7f",
                "7e2148763934669f62e9de52982a9e75746e9e118ccfad820afcfd7a9230e4d0",
                "85b2a1fd3938dee8a3a12f61397a07052883cd3f0bfa4d977151b600fe4992b6",
                "a42f6b7a15955e08e7ec4c63fd335b17634454e21ff34b02f07a2077bea67cdb",
                "b4910376c363b3564a1fb959b52ab75ca93b7744f5b15d19caa582258ca43f43",
                "bae0976d0412483f985d6ad1e828cf39f8e5df5c82bb6d1284183781c4ce64ea",
                "d7044e4303ac8a2a1b32e1fff471b06ddfa33fcee0258c3d1576ebcf2b352db9",
                "f691b98c691e207f7e3e1d2eed74e0236212465646e244c8c5dff9593254e6eb",
                "ff671687b815e9647e7b1b0ead2edab5839422196dcdb150ae1de798b9cd6824",
            ),
        ),
    )
    for predecessor in predecessors
)


# Direct application-only readers across retained pack provenance.
# Each producer was accepted by the frozen pre-pack consumer; these new
# pairs require numerical replay and custody qualification, never chain lookup.
_PACK_RETENTION_APPLICATION_PREDECESSORS = (
    SavedStateCompatibility(
        "classification.knn",
        "7f188a7485c4774ccaa67d7efcf0cd95e35c07682633e9b5265d48f5e568be92",
        "afa3c39e6b993820de1d95d74275e38cedc5fcec25f3eac319ceb963124443a3",
        "spectrasherpa.model-artifact.knn/2",
    ),
    SavedStateCompatibility(
        "classification.knn",
        "8acc66bc0b248e2ebfbd89f041dd0513b3505740fa5a2b5e3b4dbccba81f1206",
        "afa3c39e6b993820de1d95d74275e38cedc5fcec25f3eac319ceb963124443a3",
        "spectrasherpa.model-artifact.knn/2",
    ),
    SavedStateCompatibility(
        "classification.knn",
        "b75296b1e07af53623dfaf5e859b759d089eb1b4145a415bc555ff59cf4fec8a",
        "afa3c39e6b993820de1d95d74275e38cedc5fcec25f3eac319ceb963124443a3",
        "spectrasherpa.model-artifact.knn/2",
    ),
    SavedStateCompatibility(
        "classification.knn",
        "df59b9d414abefb1c93de58ef405f3044ad4c6a02b23dd62cf8cd38c131b58a7",
        "afa3c39e6b993820de1d95d74275e38cedc5fcec25f3eac319ceb963124443a3",
        "spectrasherpa.model-artifact.knn/2",
    ),
    SavedStateCompatibility(
        "classification.plsda",
        "00d9f4d468b96d949d1941e902bb8af727a16e22dc83cea93f22912a38fa3603",
        "8409cc148280932c5dfbde40f68477b834aceb92f268acc682b23162b9d6a9e2",
        "spectrasherpa.sherpa-plsda-state/5",
    ),
    SavedStateCompatibility(
        "classification.plsda",
        "1775c23851d9ec5231755349dbf04ee2dcade3af8963e2e68e7911657316a236",
        "8409cc148280932c5dfbde40f68477b834aceb92f268acc682b23162b9d6a9e2",
        "spectrasherpa.sherpa-plsda-state/5",
    ),
    SavedStateCompatibility(
        "classification.plsda",
        "381926c2a35efa9c40ba364e2ef43f6055ac8133dd5754d32d5478fb916aa580",
        "8409cc148280932c5dfbde40f68477b834aceb92f268acc682b23162b9d6a9e2",
        "spectrasherpa.sherpa-plsda-state/5",
    ),
    SavedStateCompatibility(
        "classification.plsda",
        "50f7565a6e8ef6e6ce7b92e730588b9f1d1ef334015a8cf50555a793ed7815a2",
        "8409cc148280932c5dfbde40f68477b834aceb92f268acc682b23162b9d6a9e2",
        "spectrasherpa.sherpa-plsda-state/5",
    ),
    SavedStateCompatibility(
        "classification.plsda",
        "526a54177bad1ec421ec319c031f6ba322fa431e7235cf35604e14d7ecf23f6c",
        "8409cc148280932c5dfbde40f68477b834aceb92f268acc682b23162b9d6a9e2",
        "spectrasherpa.sherpa-plsda-state/5",
    ),
    SavedStateCompatibility(
        "classification.plsda",
        "5cdcd5f0efd26e824c9c27f854d3feccca3be0018678602ef7882c30a5f645db",
        "8409cc148280932c5dfbde40f68477b834aceb92f268acc682b23162b9d6a9e2",
        "spectrasherpa.sherpa-plsda-state/5",
    ),
    SavedStateCompatibility(
        "classification.plsda",
        "65017fa4efd2c518f7f07dbdd12c332cb472b13ee6b734b69f4c9569aa445b7f",
        "8409cc148280932c5dfbde40f68477b834aceb92f268acc682b23162b9d6a9e2",
        "spectrasherpa.sherpa-plsda-state/5",
    ),
    SavedStateCompatibility(
        "classification.plsda",
        "7e2148763934669f62e9de52982a9e75746e9e118ccfad820afcfd7a9230e4d0",
        "8409cc148280932c5dfbde40f68477b834aceb92f268acc682b23162b9d6a9e2",
        "spectrasherpa.sherpa-plsda-state/5",
    ),
    SavedStateCompatibility(
        "classification.plsda",
        "85b2a1fd3938dee8a3a12f61397a07052883cd3f0bfa4d977151b600fe4992b6",
        "8409cc148280932c5dfbde40f68477b834aceb92f268acc682b23162b9d6a9e2",
        "spectrasherpa.sherpa-plsda-state/5",
    ),
    SavedStateCompatibility(
        "classification.plsda",
        "a42f6b7a15955e08e7ec4c63fd335b17634454e21ff34b02f07a2077bea67cdb",
        "8409cc148280932c5dfbde40f68477b834aceb92f268acc682b23162b9d6a9e2",
        "spectrasherpa.sherpa-plsda-state/5",
    ),
    SavedStateCompatibility(
        "classification.plsda",
        "a87402af5087cf79b58c421a3e936e7eb4521e91df0ff3318fc13eef893615fd",
        "8409cc148280932c5dfbde40f68477b834aceb92f268acc682b23162b9d6a9e2",
        "spectrasherpa.sherpa-plsda-state/5",
    ),
    SavedStateCompatibility(
        "classification.plsda",
        "b4910376c363b3564a1fb959b52ab75ca93b7744f5b15d19caa582258ca43f43",
        "8409cc148280932c5dfbde40f68477b834aceb92f268acc682b23162b9d6a9e2",
        "spectrasherpa.sherpa-plsda-state/5",
    ),
    SavedStateCompatibility(
        "classification.plsda",
        "bae0976d0412483f985d6ad1e828cf39f8e5df5c82bb6d1284183781c4ce64ea",
        "8409cc148280932c5dfbde40f68477b834aceb92f268acc682b23162b9d6a9e2",
        "spectrasherpa.sherpa-plsda-state/5",
    ),
    SavedStateCompatibility(
        "classification.plsda",
        "d7044e4303ac8a2a1b32e1fff471b06ddfa33fcee0258c3d1576ebcf2b352db9",
        "8409cc148280932c5dfbde40f68477b834aceb92f268acc682b23162b9d6a9e2",
        "spectrasherpa.sherpa-plsda-state/5",
    ),
    SavedStateCompatibility(
        "classification.plsda",
        "f691b98c691e207f7e3e1d2eed74e0236212465646e244c8c5dff9593254e6eb",
        "8409cc148280932c5dfbde40f68477b834aceb92f268acc682b23162b9d6a9e2",
        "spectrasherpa.sherpa-plsda-state/5",
    ),
    SavedStateCompatibility(
        "classification.plsda",
        "ff671687b815e9647e7b1b0ead2edab5839422196dcdb150ae1de798b9cd6824",
        "8409cc148280932c5dfbde40f68477b834aceb92f268acc682b23162b9d6a9e2",
        "spectrasherpa.sherpa-plsda-state/5",
    ),
    SavedStateCompatibility(
        "classification.simca",
        "16dfeba33f742c80aad2e8ae2dcccb42d430215b20b2fdfb77179f821db52034",
        "ab489af8b627c076387254ee39e9a6c1d5657522712452b0f60ada486eccf6dd",
        "spectrasherpa.model-artifact.simca/2",
    ),
    SavedStateCompatibility(
        "classification.simca",
        "2a591ac8626fe115463326b7f6b30b1ad3721c6392e6e4a07af786de13777388",
        "ab489af8b627c076387254ee39e9a6c1d5657522712452b0f60ada486eccf6dd",
        "spectrasherpa.model-artifact.simca/2",
    ),
    SavedStateCompatibility(
        "classification.simca",
        "58ae844cdcd14833a6da09a7f658e979ed08d812fc5bed7ef9d230be6e79d72e",
        "ab489af8b627c076387254ee39e9a6c1d5657522712452b0f60ada486eccf6dd",
        "spectrasherpa.model-artifact.simca/2",
    ),
    SavedStateCompatibility(
        "classification.simca",
        "fb0f84fec93cc374fbdd00797ea361f8c9a83d22b6021f242815b4e83cecc0f0",
        "ab489af8b627c076387254ee39e9a6c1d5657522712452b0f60ada486eccf6dd",
        "spectrasherpa.model-artifact.simca/2",
    ),
    SavedStateCompatibility(
        "model.fitted_linear_regression",
        "04d5ea448432137158df7b412286a17a5fe3498f5589ce53b33414fad2388b2b",
        "a4a5fd5ff397ef611f71068c585590acb82c59d9a2d4a13c68d332d49594f717",
        "spectrasherpa.model.fitted_linear_regression/1",
    ),
    SavedStateCompatibility(
        "model.fitted_linear_regression",
        "0ba997bbc87209703db011f38850ee82d93027bb72ab28db27aa108a8f9cca9a",
        "a4a5fd5ff397ef611f71068c585590acb82c59d9a2d4a13c68d332d49594f717",
        "spectrasherpa.model.fitted_linear_regression/1",
    ),
    SavedStateCompatibility(
        "model.fitted_linear_regression",
        "10b125ffb88229b92cfe1eac67e5717117cfdf57d485b3e370abb2ef8910f6a7",
        "a4a5fd5ff397ef611f71068c585590acb82c59d9a2d4a13c68d332d49594f717",
        "spectrasherpa.model.fitted_linear_regression/1",
    ),
    SavedStateCompatibility(
        "model.fitted_linear_regression",
        "19380f7cbefd4bd7196649760982a8d473d4062d86bfe6f8fdbef24dea042f53",
        "a4a5fd5ff397ef611f71068c585590acb82c59d9a2d4a13c68d332d49594f717",
        "spectrasherpa.model.fitted_linear_regression/1",
    ),
    SavedStateCompatibility(
        "model.fitted_linear_regression",
        "2126706c399de312076750bc4d54f33fb1736e88b3eb70df26b36ab38d25dba6",
        "a4a5fd5ff397ef611f71068c585590acb82c59d9a2d4a13c68d332d49594f717",
        "spectrasherpa.model.fitted_linear_regression/1",
    ),
    SavedStateCompatibility(
        "model.fitted_linear_regression",
        "29ba32c09e04d094afdc28724b86615a0d77e3946c3990f5f181a539ca8eff6c",
        "a4a5fd5ff397ef611f71068c585590acb82c59d9a2d4a13c68d332d49594f717",
        "spectrasherpa.model.fitted_linear_regression/1",
    ),
    SavedStateCompatibility(
        "model.fitted_linear_regression",
        "63501135129058b92cd8b6d0db33d5d61d3407c0be4f25a53f984d4a0101e27a",
        "a4a5fd5ff397ef611f71068c585590acb82c59d9a2d4a13c68d332d49594f717",
        "spectrasherpa.model.fitted_linear_regression/1",
    ),
    SavedStateCompatibility(
        "model.fitted_linear_regression",
        "953c95ef58def16768d7280ee71e94f3837ab7d3d2076d48999804df3e32af23",
        "a4a5fd5ff397ef611f71068c585590acb82c59d9a2d4a13c68d332d49594f717",
        "spectrasherpa.model.fitted_linear_regression/1",
    ),
    SavedStateCompatibility(
        "model.fitted_linear_regression",
        "a0a31850e5ec62ce5d3d45050af62f715306d1da9d84442d76d70b1b738303f8",
        "a4a5fd5ff397ef611f71068c585590acb82c59d9a2d4a13c68d332d49594f717",
        "spectrasherpa.model.fitted_linear_regression/1",
    ),
    SavedStateCompatibility(
        "model.fitted_linear_regression",
        "a9c2343c3eb8cec79c5e25f14bf57a7793b7bbc7449eba0bc8249ad839c4463b",
        "a4a5fd5ff397ef611f71068c585590acb82c59d9a2d4a13c68d332d49594f717",
        "spectrasherpa.model.fitted_linear_regression/1",
    ),
    SavedStateCompatibility(
        "model.fitted_linear_regression",
        "d4be993d68d26c1c38e6c09115713fe8111bf5f4ba559f75e9e8dc7d03c86e0e",
        "a4a5fd5ff397ef611f71068c585590acb82c59d9a2d4a13c68d332d49594f717",
        "spectrasherpa.model.fitted_linear_regression/1",
    ),
    SavedStateCompatibility(
        "model.fitted_linear_regression",
        "e67835fc9e93b0a1b5dcc306ed3cfcbbcae86eb515af3f7b730fe48cc1d79782",
        "a4a5fd5ff397ef611f71068c585590acb82c59d9a2d4a13c68d332d49594f717",
        "spectrasherpa.model.fitted_linear_regression/1",
    ),
    SavedStateCompatibility(
        "model.fitted_linear_regression",
        "f28fc334028632f8bfce32aded3019e2d4094846825d0573b743f8b513b4f69f",
        "a4a5fd5ff397ef611f71068c585590acb82c59d9a2d4a13c68d332d49594f717",
        "spectrasherpa.model.fitted_linear_regression/1",
    ),
    SavedStateCompatibility(
        "model.fitted_pcr",
        "18c724b705c6c1331a82a45e7c4f7c2c8a6c4b91fb375385e3e146f3f39b9b11",
        "512f25478a1fd7e5623b26e9aeba7d248a15d4edbd20d776e8ba7d1de7efe545",
        "spectrasherpa.model.fitted_pcr/1",
    ),
    SavedStateCompatibility(
        "model.fitted_pcr",
        "25f5e986f615ae0e787dfecbac7b3a544cd2a68583fc6cb213c60773c9639b9e",
        "512f25478a1fd7e5623b26e9aeba7d248a15d4edbd20d776e8ba7d1de7efe545",
        "spectrasherpa.model.fitted_pcr/1",
    ),
    SavedStateCompatibility(
        "model.fitted_pcr",
        "577777179c36fedf0338c84a003e9080aa8879043e2ad0e19e7dccc5f618c201",
        "512f25478a1fd7e5623b26e9aeba7d248a15d4edbd20d776e8ba7d1de7efe545",
        "spectrasherpa.model.fitted_pcr/1",
    ),
    SavedStateCompatibility(
        "model.fitted_pcr",
        "754a5a53c49fda40269196838397458ffa26d6542953b2200c595e8d4a298f2a",
        "512f25478a1fd7e5623b26e9aeba7d248a15d4edbd20d776e8ba7d1de7efe545",
        "spectrasherpa.model.fitted_pcr/1",
    ),
    SavedStateCompatibility(
        "model.fitted_pcr",
        "7a58390a7bfb79ed0e7920dae41c2de5a3d8c6d8ca323754c3000fb9cd6cf4a4",
        "512f25478a1fd7e5623b26e9aeba7d248a15d4edbd20d776e8ba7d1de7efe545",
        "spectrasherpa.model.fitted_pcr/1",
    ),
    SavedStateCompatibility(
        "model.fitted_pcr",
        "7f6040c174cae2889250e6a4bc22620af172207109a1d6ff0fe66ad35937f9de",
        "512f25478a1fd7e5623b26e9aeba7d248a15d4edbd20d776e8ba7d1de7efe545",
        "spectrasherpa.model.fitted_pcr/1",
    ),
    SavedStateCompatibility(
        "model.fitted_pcr",
        "905cef6cd41f355e0f9a8e6847a03377f4de3c62c262aa8ce718055124b44cb6",
        "512f25478a1fd7e5623b26e9aeba7d248a15d4edbd20d776e8ba7d1de7efe545",
        "spectrasherpa.model.fitted_pcr/1",
    ),
    SavedStateCompatibility(
        "model.fitted_pcr",
        "99359a3588dfe55e29fd32428ce896d1ca503e3472e8b17a5982ed24d72a0d0d",
        "512f25478a1fd7e5623b26e9aeba7d248a15d4edbd20d776e8ba7d1de7efe545",
        "spectrasherpa.model.fitted_pcr/1",
    ),
    SavedStateCompatibility(
        "model.fitted_pcr",
        "a207b7fc520763105b633ca6d99eb267872c38ed54dc6854082b7be1bd1756b8",
        "512f25478a1fd7e5623b26e9aeba7d248a15d4edbd20d776e8ba7d1de7efe545",
        "spectrasherpa.model.fitted_pcr/1",
    ),
    SavedStateCompatibility(
        "model.fitted_pcr",
        "a5c5f2391a6d4fe5edb50253b6ddbc28759d4484ab95969e06174c4ed8b25f71",
        "512f25478a1fd7e5623b26e9aeba7d248a15d4edbd20d776e8ba7d1de7efe545",
        "spectrasherpa.model.fitted_pcr/1",
    ),
    SavedStateCompatibility(
        "model.fitted_pcr",
        "af58a7e90bc1a7dffae447ab12048fa8b702ec493a86c256711ef0a3ccce2f63",
        "512f25478a1fd7e5623b26e9aeba7d248a15d4edbd20d776e8ba7d1de7efe545",
        "spectrasherpa.model.fitted_pcr/1",
    ),
    SavedStateCompatibility(
        "model.fitted_pcr",
        "b0b7e0e32445d63b864b27cc16a6831b9561a35a3614efd19220343902c45b3f",
        "512f25478a1fd7e5623b26e9aeba7d248a15d4edbd20d776e8ba7d1de7efe545",
        "spectrasherpa.model.fitted_pcr/1",
    ),
    SavedStateCompatibility(
        "model.fitted_pcr",
        "e76876f01548800f4b3ee2bdf0382359e046793a1e02e61e424e17b552256bf3",
        "512f25478a1fd7e5623b26e9aeba7d248a15d4edbd20d776e8ba7d1de7efe545",
        "spectrasherpa.model.fitted_pcr/1",
    ),
    SavedStateCompatibility(
        "model.fitted_svr",
        "0daa0a05e555974ab7810bc97ddecc09abb00c24f7b5f6014be8a99aaee1b97b",
        "6cd8e43f86977cbaa50bb9004ae2cb2ba795e7c95f4159071e263acdcf895c55",
        "spectrasherpa.model.fitted_svr/1",
    ),
    SavedStateCompatibility(
        "model.fitted_svr",
        "29942ded909354f2ef273444108c7feb54525539ca8a24f091d7be9e3136decb",
        "6cd8e43f86977cbaa50bb9004ae2cb2ba795e7c95f4159071e263acdcf895c55",
        "spectrasherpa.model.fitted_svr/1",
    ),
    SavedStateCompatibility(
        "model.fitted_svr",
        "321d4a0411f164d20a3904dc438d886b1fb807c19200a2bb640ceaeb6169fc24",
        "6cd8e43f86977cbaa50bb9004ae2cb2ba795e7c95f4159071e263acdcf895c55",
        "spectrasherpa.model.fitted_svr/1",
    ),
    SavedStateCompatibility(
        "model.fitted_svr",
        "4e8a05f4ca0147570f038542448c3391444ee5df09405c8a37a506599cb66344",
        "6cd8e43f86977cbaa50bb9004ae2cb2ba795e7c95f4159071e263acdcf895c55",
        "spectrasherpa.model.fitted_svr/1",
    ),
    SavedStateCompatibility(
        "model.fitted_svr",
        "598257753f8ef867cf069372e8cdfb88d1a2ba3f6a862b12a8afd12e41b11179",
        "6cd8e43f86977cbaa50bb9004ae2cb2ba795e7c95f4159071e263acdcf895c55",
        "spectrasherpa.model.fitted_svr/1",
    ),
    SavedStateCompatibility(
        "model.fitted_svr",
        "6015b47482335d0931239f6a52fea6825979c43c055e319c69deb3129b344c67",
        "6cd8e43f86977cbaa50bb9004ae2cb2ba795e7c95f4159071e263acdcf895c55",
        "spectrasherpa.model.fitted_svr/1",
    ),
    SavedStateCompatibility(
        "model.fitted_svr",
        "6fd3f58b2f4a69418498edb4979f9dc45c0685b4f84510f779b281dca5afd8b6",
        "6cd8e43f86977cbaa50bb9004ae2cb2ba795e7c95f4159071e263acdcf895c55",
        "spectrasherpa.model.fitted_svr/1",
    ),
    SavedStateCompatibility(
        "model.fitted_svr",
        "a6be415b3b1ed88d25ef0a220d1059031ada900f4c470d2a7cb762c250edf8af",
        "6cd8e43f86977cbaa50bb9004ae2cb2ba795e7c95f4159071e263acdcf895c55",
        "spectrasherpa.model.fitted_svr/1",
    ),
    SavedStateCompatibility(
        "model.fitted_svr",
        "b8ba060d1154848d0f96e25a0178c0c5eeff6658a4fc36de6ae3f7c82cb3f7ed",
        "6cd8e43f86977cbaa50bb9004ae2cb2ba795e7c95f4159071e263acdcf895c55",
        "spectrasherpa.model.fitted_svr/1",
    ),
    SavedStateCompatibility(
        "model.fitted_svr",
        "cde922310dc4713ab5349720f865595fee13c8c2a53b60f68708ceed9882bae0",
        "6cd8e43f86977cbaa50bb9004ae2cb2ba795e7c95f4159071e263acdcf895c55",
        "spectrasherpa.model.fitted_svr/1",
    ),
    SavedStateCompatibility(
        "model.fitted_svr",
        "d3c36c524644edab0a1076190155baad4340ab549e34fc7a0e67b38f2d4f0a83",
        "6cd8e43f86977cbaa50bb9004ae2cb2ba795e7c95f4159071e263acdcf895c55",
        "spectrasherpa.model.fitted_svr/1",
    ),
    SavedStateCompatibility(
        "model.fitted_svr",
        "f69be607b175147534980ea0afe932a6af4a846b2734d121dc76c9dceed65843",
        "6cd8e43f86977cbaa50bb9004ae2cb2ba795e7c95f4159071e263acdcf895c55",
        "spectrasherpa.model.fitted_svr/1",
    ),
    SavedStateCompatibility(
        "model.fitted_svr",
        "fe7266dee9a09f27a7be7fae4ecba2c38af9c643d9f1bd71b67b8884cc49ea1d",
        "6cd8e43f86977cbaa50bb9004ae2cb2ba795e7c95f4159071e263acdcf895c55",
        "spectrasherpa.model.fitted_svr/1",
    ),
    SavedStateCompatibility(
        "model.ica",
        "053d4bf663ea8242c2ad400629f7a9436035a826781346966cb62d95a19cac5a",
        "3f1a10bafee2b5c991be7b034ff1e04ad76d499af9c915070090284b05d3504a",
        "spectrasherpa.model-artifact.fastica/2",
    ),
    SavedStateCompatibility(
        "model.ica",
        "96cf3f6dd097f4bbe30b4dcaf2c70f919fdb7abdce90b9d51ba4f25aa4a2427e",
        "3f1a10bafee2b5c991be7b034ff1e04ad76d499af9c915070090284b05d3504a",
        "spectrasherpa.model-artifact.fastica/2",
    ),
    SavedStateCompatibility(
        "model.pca",
        "1f31f0ab7581b4f68319d01574545fb3038f640c171c2f2df2dc68f48ce29b3f",
        "ff32cbbbd0802510c30246d8c8561bb6e83e23143a9dd7d6311061ea3a8ce786",
        "spectrasherpa.model-artifact.pca/3",
    ),
    SavedStateCompatibility(
        "model.pca",
        "2bc923bbeb1055b2d795e9846efd6c735bf3f19a6ef2887923583235be481a8e",
        "ff32cbbbd0802510c30246d8c8561bb6e83e23143a9dd7d6311061ea3a8ce786",
        "spectrasherpa.model-artifact.pca/3",
    ),
    SavedStateCompatibility(
        "model.pca",
        "2d4457cd7ca9ce699326aad70e1b4a77deb74d6cea88afd08066f106f45df161",
        "ff32cbbbd0802510c30246d8c8561bb6e83e23143a9dd7d6311061ea3a8ce786",
        "spectrasherpa.model-artifact.pca/3",
    ),
    SavedStateCompatibility(
        "model.pca",
        "3832e1488a123217d7068bcf33dae7aa982b5665dec00c402cfb034fd11064c4",
        "ff32cbbbd0802510c30246d8c8561bb6e83e23143a9dd7d6311061ea3a8ce786",
        "spectrasherpa.model-artifact.pca/3",
    ),
    SavedStateCompatibility(
        "model.pca",
        "5e809716a8266c4ddd5fb3902b8a68c264019fd05237bdb1397f664ae31dea10",
        "ff32cbbbd0802510c30246d8c8561bb6e83e23143a9dd7d6311061ea3a8ce786",
        "spectrasherpa.model-artifact.pca/3",
    ),
    SavedStateCompatibility(
        "model.pca",
        "7f5425b11e126eb8c8359dd480e9af00c62a1d852fa372bed41e31c08d5cbf60",
        "ff32cbbbd0802510c30246d8c8561bb6e83e23143a9dd7d6311061ea3a8ce786",
        "spectrasherpa.model-artifact.pca/3",
    ),
    SavedStateCompatibility(
        "model.pca",
        "85b458d4b762f028fd9e825c47642460faf9f4682122def13416c88082a879f6",
        "ff32cbbbd0802510c30246d8c8561bb6e83e23143a9dd7d6311061ea3a8ce786",
        "spectrasherpa.model-artifact.pca/3",
    ),
    SavedStateCompatibility(
        "model.pca",
        "869a320a282d9484457f4e3237a0a098c26403c65ed1e699482403231630b608",
        "ff32cbbbd0802510c30246d8c8561bb6e83e23143a9dd7d6311061ea3a8ce786",
        "spectrasherpa.model-artifact.pca/3",
    ),
    SavedStateCompatibility(
        "model.pca",
        "ad9ee0dc72e2a6e9984134d8cfd7da6176ae725641c240f488f31713b57fcf94",
        "ff32cbbbd0802510c30246d8c8561bb6e83e23143a9dd7d6311061ea3a8ce786",
        "spectrasherpa.model-artifact.pca/3",
    ),
    SavedStateCompatibility(
        "model.pca",
        "bcf69d89f62cb9e9ad1cfb46fc1f32b258c130dd571eb457df73fb535f685f0f",
        "ff32cbbbd0802510c30246d8c8561bb6e83e23143a9dd7d6311061ea3a8ce786",
        "spectrasherpa.model-artifact.pca/3",
    ),
    SavedStateCompatibility(
        "model.pca",
        "c8f6c57e2e5ffe3f7ff3a6f5528cfef28ceea6eabfdac4d2c4572481d391ca75",
        "ff32cbbbd0802510c30246d8c8561bb6e83e23143a9dd7d6311061ea3a8ce786",
        "spectrasherpa.model-artifact.pca/3",
    ),
    SavedStateCompatibility(
        "model.pca",
        "def76c765075b59a536e8c6bd72be0418c20d0ea4611f11ce5ec7f1a17ca891b",
        "ff32cbbbd0802510c30246d8c8561bb6e83e23143a9dd7d6311061ea3a8ce786",
        "spectrasherpa.model-artifact.pca/3",
    ),
    SavedStateCompatibility(
        "model.pca",
        "eeca5bea6642ec33c4a51c825acd58217d1a8c17784cfa318e4840e4c4ba73a9",
        "ff32cbbbd0802510c30246d8c8561bb6e83e23143a9dd7d6311061ea3a8ce786",
        "spectrasherpa.model-artifact.pca/3",
    ),
)


# Named response units and the local fold scheduler change implementation
# fingerprints. The four stored-state formats, application equations and
# validation of previously fitted inputs remain unchanged. These exact
# previously accepted producers remain readable for application only.
_BOARD_RESPONSE_UNIT_PREDECESSORS = tuple(
    SavedStateCompatibility(operation, predecessor, consumer, serializer)
    for operation, serializer, consumer, predecessors in (
        (
            "model.fitted_linear_regression",
            "spectrasherpa.model.fitted_linear_regression/1",
            "669035bcdbf69953698afc3839f0448a817e983a79b1810346d12d9b8bf394e9",
            (
                "04d5ea448432137158df7b412286a17a5fe3498f5589ce53b33414fad2388b2b",
                "0ba997bbc87209703db011f38850ee82d93027bb72ab28db27aa108a8f9cca9a",
                "10b125ffb88229b92cfe1eac67e5717117cfdf57d485b3e370abb2ef8910f6a7",
                "19380f7cbefd4bd7196649760982a8d473d4062d86bfe6f8fdbef24dea042f53",
                "2126706c399de312076750bc4d54f33fb1736e88b3eb70df26b36ab38d25dba6",
                "29ba32c09e04d094afdc28724b86615a0d77e3946c3990f5f181a539ca8eff6c",
                "63501135129058b92cd8b6d0db33d5d61d3407c0be4f25a53f984d4a0101e27a",
                "953c95ef58def16768d7280ee71e94f3837ab7d3d2076d48999804df3e32af23",
                "a0a31850e5ec62ce5d3d45050af62f715306d1da9d84442d76d70b1b738303f8",
                "a4a5fd5ff397ef611f71068c585590acb82c59d9a2d4a13c68d332d49594f717",
                "a9c2343c3eb8cec79c5e25f14bf57a7793b7bbc7449eba0bc8249ad839c4463b",
                "d4be993d68d26c1c38e6c09115713fe8111bf5f4ba559f75e9e8dc7d03c86e0e",
                "e67835fc9e93b0a1b5dcc306ed3cfcbbcae86eb515af3f7b730fe48cc1d79782",
                "f28fc334028632f8bfce32aded3019e2d4094846825d0573b743f8b513b4f69f",
            ),
        ),
        (
            "model.fitted_pcr",
            "spectrasherpa.model.fitted_pcr/1",
            "726c718b118f5593093bb9e19da6ab887084804b5ee573e5172f5901772d812e",
            (
                "18c724b705c6c1331a82a45e7c4f7c2c8a6c4b91fb375385e3e146f3f39b9b11",
                "25f5e986f615ae0e787dfecbac7b3a544cd2a68583fc6cb213c60773c9639b9e",
                "512f25478a1fd7e5623b26e9aeba7d248a15d4edbd20d776e8ba7d1de7efe545",
                "577777179c36fedf0338c84a003e9080aa8879043e2ad0e19e7dccc5f618c201",
                "754a5a53c49fda40269196838397458ffa26d6542953b2200c595e8d4a298f2a",
                "7a58390a7bfb79ed0e7920dae41c2de5a3d8c6d8ca323754c3000fb9cd6cf4a4",
                "7f6040c174cae2889250e6a4bc22620af172207109a1d6ff0fe66ad35937f9de",
                "905cef6cd41f355e0f9a8e6847a03377f4de3c62c262aa8ce718055124b44cb6",
                "99359a3588dfe55e29fd32428ce896d1ca503e3472e8b17a5982ed24d72a0d0d",
                "a207b7fc520763105b633ca6d99eb267872c38ed54dc6854082b7be1bd1756b8",
                "a5c5f2391a6d4fe5edb50253b6ddbc28759d4484ab95969e06174c4ed8b25f71",
                "af58a7e90bc1a7dffae447ab12048fa8b702ec493a86c256711ef0a3ccce2f63",
                "b0b7e0e32445d63b864b27cc16a6831b9561a35a3614efd19220343902c45b3f",
                "e76876f01548800f4b3ee2bdf0382359e046793a1e02e61e424e17b552256bf3",
            ),
        ),
        (
            "model.fitted_pls",
            "spectra.sherpa-simpls-regression-json/9",
            "a29433b819b4ea3255b0ee735eeecc5e1be430b729132a0f31be9ec1a9aa45e2",
            (
                "0544090d89826af9fe58a26321d966d36aeb55d36373e4789b6897ef7752254a",
                "2252dec1ff34b651be6480a68a10662470aeaa566bfb9c179eba04f0d87c83e4",
                "3543ba77a37677b1b5446a1fa3ff8e012cbfed71a7f6bbb75edf0ca89cbceef4",
                "3939dc715653c735c11d3993942bd8e8baf5343fd42e21341d5cde130dafdde3",
                "404bb89c9299a89b972ca02379148ef4ed3f92b437510cc4ca1fa4d6cad43b7f",
                "473b586d631d966d9a76a32ec3788f95b7aea3771fb8981256475061d1b52871",
                "5ae3215d3c522a75b16baecdf35e736537052f411fbf9833509a535320ee27d5",
                "7e577601daba52133d0e63f7496614960747b78a438c03c01297c22b28226012",
                "806989d7315252bbcf7130ede99ed641d4288b4e1c0ea573633875e868e21963",
                "9db6a10ca3c53faf7b0a69cee4aba35ebef148019ca21bf09ed226d578456997",
                "a4c4da78fab49c9c21badb8b0e851ff28d6c0459b267943a6a7e0183f7ed128d",
                "ba02705c9868ae460e80af30207f8fa1c60f5ff20e8e6588be267292811472da",
                "d1c86b21218f0191716a6c696fc97d737079c6847afbe6fd4fb168b17acf201e",
                "ec228e11a36dfdab98bf14f8bb1ebf829044325f57ae23f3f24016cb2a0994ac",
            ),
        ),
        (
            "model.fitted_svr",
            "spectrasherpa.model.fitted_svr/1",
            "74bfaec11cadf191036d6287160d3e261141f579073effeac5444e922629e463",
            (
                "0daa0a05e555974ab7810bc97ddecc09abb00c24f7b5f6014be8a99aaee1b97b",
                "29942ded909354f2ef273444108c7feb54525539ca8a24f091d7be9e3136decb",
                "321d4a0411f164d20a3904dc438d886b1fb807c19200a2bb640ceaeb6169fc24",
                "4e8a05f4ca0147570f038542448c3391444ee5df09405c8a37a506599cb66344",
                "598257753f8ef867cf069372e8cdfb88d1a2ba3f6a862b12a8afd12e41b11179",
                "6015b47482335d0931239f6a52fea6825979c43c055e319c69deb3129b344c67",
                "6cd8e43f86977cbaa50bb9004ae2cb2ba795e7c95f4159071e263acdcf895c55",
                "6fd3f58b2f4a69418498edb4979f9dc45c0685b4f84510f779b281dca5afd8b6",
                "a6be415b3b1ed88d25ef0a220d1059031ada900f4c470d2a7cb762c250edf8af",
                "b8ba060d1154848d0f96e25a0178c0c5eeff6658a4fc36de6ae3f7c82cb3f7ed",
                "cde922310dc4713ab5349720f865595fee13c8c2a53b60f68708ceed9882bae0",
                "d3c36c524644edab0a1076190155baad4340ab549e34fc7a0e67b38f2d4f0a83",
                "f69be607b175147534980ea0afe932a6af4a846b2734d121dc76c9dceed65843",
                "fe7266dee9a09f27a7be7fae4ecba2c38af9c643d9f1bd71b67b8884cc49ea1d",
            ),
        ),
    )
    for predecessor in predecessors
)


# Current readers admit the preceding board's reviewed producers with exact
# direct entries. Retained CV observations never enter portable model state.
_CV_LEDGER_FITTED_READERS = {
    "model.fitted_linear_regression": (
        "669035bcdbf69953698afc3839f0448a817e983a79b1810346d12d9b8bf394e9",
        "5f9070de8c50b67314a999ef4b6a4957b1b5e5a05a1e16e19fd14ed6f2cea6c1",
        "spectrasherpa.model.fitted_linear_regression/1",
    ),
    "model.fitted_pcr": (
        "726c718b118f5593093bb9e19da6ab887084804b5ee573e5172f5901772d812e",
        "1c1fd61046e7a42e89afd727dae997f0a317933066d974882c4e4be104ba13a9",
        "spectrasherpa.model.fitted_pcr/1",
    ),
    "model.fitted_pls": (
        "a29433b819b4ea3255b0ee735eeecc5e1be430b729132a0f31be9ec1a9aa45e2",
        "c1a690418df4417bbe0d62266d91f61acf12d0cec7ccd8dbff8a4e8c8b771729",
        "spectra.sherpa-simpls-regression-json/9",
    ),
    "model.fitted_svr": (
        "74bfaec11cadf191036d6287160d3e261141f579073effeac5444e922629e463",
        "0a8b05aa349138a0243f5264860464dc531251439bf0f7b99e7962f4121e722b",
        "spectrasherpa.model.fitted_svr/1",
    ),
}
_CV_LEDGER_APPLICATION_PREDECESSORS = tuple(
    SavedStateCompatibility(operation, producer, consumer, serializer)
    for operation, (prior, consumer, serializer) in _CV_LEDGER_FITTED_READERS.items()
    for producer in (
        prior,
        *(
            entry.predecessor_digest
            for entry in _BOARD_RESPONSE_UNIT_PREDECESSORS
            if (entry.operation_id, entry.consumer_digest, entry.serializer) == (operation, prior, serializer)
        ),
    )
)


# Integer coding preserves the ordered class vocabulary and stored training rows.
_KNN_LABEL_PREDECESSORS = tuple(
    SavedStateCompatibility(
        "classification.knn",
        predecessor,
        "7df6b279185349417a81ed8f20c3b7c78432b9af68970978f13bf5b39537ece4",
        "spectrasherpa.model-artifact.knn/2",
    )
    for predecessor in (
        "7f188a7485c4774ccaa67d7efcf0cd95e35c07682633e9b5265d48f5e568be92",
        "8acc66bc0b248e2ebfbd89f041dd0513b3505740fa5a2b5e3b4dbccba81f1206",
        "b75296b1e07af53623dfaf5e859b759d089eb1b4145a415bc555ff59cf4fec8a",
        "df59b9d414abefb1c93de58ef405f3044ad4c6a02b23dd62cf8cd38c131b58a7",
        "afa3c39e6b993820de1d95d74275e38cedc5fcec25f3eac319ceb963124443a3",
    )
)


def saved_state_predecessor_is_compatible(
    predecessor: object,
    consumer: str,
    *,
    operation_id: str | None = None,
    serializer: str | None = None,
) -> bool:
    """Match one exact registration, without reverse or transitive inference.

    The artifact reader has an exact contract pair and serializer but no
    operation argument. That pair must resolve unambiguously to one operation.
    Operation-aware callers separately validate their closed serializer/state.
    """

    matches = [
        entry
        for entry in (
            *saved_state_compatibilities(),
            *_COMPONENT_EVIDENCE_PREDECESSORS,
            *_REFERENCE_QUALITY_PREDECESSORS,
            *_V061_REGRESSION_DIAGNOSTIC_PREDECESSORS,
            *_V061_PCA_PRESENTATION_PREDECESSORS,
            *_PCA_SIGNAL_CUSTODY_PREDECESSORS,
            *_PLSDA_LEGACY_ADMISSION_PREDECESSORS,
            *_CROSS_BLOCK_PLSDA_PREDECESSORS,
            *_GUI_SAMPLE_AUTHORITY_PREDECESSORS,
            *_SCIENTIFIC_AUTHORITY_PREDECESSORS,
            *_FEATURE_PRESENTATION_PREDECESSORS,
            *_DIAGNOSTIC_REFUSAL_PREDECESSORS,
            *_SCIENTIFIC_AUDIT_PREDECESSORS,
            *_WORKFLOW_POPULATION_PREDECESSORS,
            *_PCA_DISPLAY_INPUT_REUSE_PREDECESSORS,
            *_HANDOFF_PRESENTATION_PREDECESSORS,
            *_AUTOMATIC_PLS_APPLICATION_PREDECESSORS,
            *_PREPROCESSING_APPLICATION_PREDECESSORS,
            *_PLSDA_INDEPENDENCE_READERS,
            *_PLSDA_DIAGNOSTIC_IDENTITY_PREDECESSORS,
            *_BASELINE_CV_APPLICATION_PREDECESSORS,
            *_PACK_RETENTION_APPLICATION_PREDECESSORS,
            *_KNN_LABEL_PREDECESSORS,
            *_BOARD_RESPONSE_UNIT_PREDECESSORS,
            *_CV_LEDGER_APPLICATION_PREDECESSORS,
            *_v075_saved_state_compatibilities(),
            *_v076_native_response_saved_state_compatibilities(),
            *_v071_merge_saved_state_compatibilities(),
            *_rpd_saved_state_compatibilities(),
            *_study_msc_application_pairs(),
            *_flat_channel_application_pairs(),
        )
        if entry.predecessor_digest == predecessor
        and entry.consumer_digest == consumer
        and (operation_id is None or entry.operation_id == operation_id)
        and (serializer is None or entry.serializer == serializer)
    ]
    return len(matches) == 1 and (operation_id is not None or serializer is not None)


# These transforms only inherit the additive target context. Replay keeps
# the exact saved operation and parameters and does not refit the model.
_BOARD_STATELESS_APPLICATION_PREDECESSORS = (
    (
        "baseline.rubberband",
        "e95b6d6912f9e120ced468d610b5bd9adc7a41ee105e54e6ef1aefcc40864ed2",
        "f051f087c2f95d67b43e8f9546f941cfe8b0a79598edfb66b1d3357ea1dc967d",
    ),
    (
        "custom.golden_grid_align",
        "4fc4c2f1713aff5225fa543686ca122907fc74fff0e7a30af08aaad0b9676913",
        "bb13a3087482979546f9a92dc4387dd60be24635e3231f563a2d8061ecd06811",
    ),
    (
        "custom.hybrid_selector",
        "71029bebe889a50c865a85c9594fac68ba08059eaf876873d1a0c07a9cedcf91",
        "c5bb151232e6f4d5511733320007e232798ebf9a1e451980cc304a0518f2d8cb",
    ),
    (
        "custom.linear_calibration",
        "2548b9fa106d27864482d0b4042b70e4e4dbf5f22ed452c4ef914742f0ae4332",
        "b20feec5f052b90bab7bc188fd07d91f4117ded1ae5bf4719b61b5700ed185b7",
    ),
    (
        "custom.noise_injection",
        "72933054d9e3f7990d6cbf2654aea7dc202ba165b138ee13b62db14a85d7b3d8",
        "2467807bab7b5eb98f8a667c02aedb252e5a909d27631836d86ea60c67935bd8",
    ),
    (
        "custom.saturation_model",
        "b8b82f83727ca8ea6f7d5adbfa2156501edac4995a96395f3db76dde8eddcc18",
        "8e375da3cab0910b5c79a41dbc823f906cb7f243a077c0a52937c6eecd6e315b",
    ),
    (
        "custom.system_saturation",
        "881e7c203dd4f056d30269f1d06f19d42a2da6214350dcd1562da4a7cd8ac4fa",
        "501c77d6249c86800680419801d55712bc3749d5d2a37affd89bcebbc3feab2e",
    ),
    (
        "preprocess.clip_floor",
        "0923a1774db6f5854c54841742684f3f69cb346c6ca30f8eebbdfc143453417d",
        "2afb75711862056b71ec8854c74454966ffad81f659be0ea83297fdeb67998a5",
    ),
    (
        "preprocess.clip_range",
        "07f9b5b8ee9a0b3992138e6dc86986cfbb7a6b91ed0f8653b5f174f563e8bd38",
        "a6468bcfab9509ae9c9b9ecc90ec8158a3c41327ceaf3fb08c68793e8b617829",
    ),
    (
        "preprocess.cosmic_ray",
        "0d06637cca6092a38af01ae56247cd210312d5419aecf18856a24082cd6010a9",
        "f7e026d96de8883ac71ceb4f983ee24abb63de7b94a9286db740b5b850fa60ce",
    ),
    (
        "preprocess.wavenumber_align",
        "d398d1996248635dc5453103168c102bf1ccdc4b7aec75c6417089f5f32a0239",
        "6ef67ed0bd19d4bee6912b5e9c4b3714199b261a95ab530b995bc23fade569ef",
    ),
    (
        "synthesis.blend",
        "faaabc3a15a20b19d1f75fbc37db11c6356c240c70211b24f4f70c81e4b1383f",
        "05f1e0a4dcf2b155ef480f59c82d2ace8a2ed983502b6a0db2766a514a49229e",
    ),
    (
        "synthesis.hitran_response",
        "fe133fb0150603badb199dfde8b8ad010e7682dd1caeab45fc8b2cc8999a1cee",
        "4181a35a43ace95edcf1990c2c3da63a8501ba181456318737e64c0e28afd888",
    ),
    (
        "synthesis.merge",
        "eb3e0a596a880f563c79bb558f1ec7c7a0a51ef513da651be4c401219649a424",
        "3b6f6c8f93391e5840a823d3bce0e401ae2de3a2f5e35d90d5ed8bf0849419db",
    ),
    (
        "synthesis.nist_quant_ir_response",
        "25d2f9668b94d6a437c915d2b9459f2114554b3c4811ff4cebac371b8fac7751",
        "3dd0a610d93b639cac2bc1f645d4c7d36bd3f8501611967e1d1f3a8b0ebb6be9",
    ),
    (
        "synthesis.ppm_fraction",
        "b0b7bf7bc4a90871871ef63dc257248243d9c810876d08eb575d02f54bcb75de",
        "0d825396d4f9d78da0d197b4c798ee8ca8fa12b7681bc1c798f7f1d362f52a98",
    ),
    (
        "synthesis.species",
        "82791da8613576d1159ff12421787e95f34b4142e127096f49c44c94d2e214a3",
        "d16f8d838277f0ac56339230ccea3a13a400b409223bbaba3c10e1e40ad27e6e",
    ),
)


@lru_cache(maxsize=1)
def _v078_stratified_quantile_bindings() -> dict:
    """Exact pre-quantile-stratification readers for the split planner and its two consumers.

    Adding the ``stratified_quantile`` split method changed only the shared split
    planner implementation (and, for the split node, one new select option). Every
    other scientific declaration is identical, so saved graphs keep their exact
    previous identity for inspection and application.
    """
    raw = files("spectra_sherpa.core").joinpath("contract_readers_v078_stratified_quantile.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "540d147ba80d83b532d4e428eedf374adcdfc51039cba9df886fe3ad37a8b35e":
        raise ValueError("trusted v0.7.8 stratified-quantile reader bindings mismatch")
    return json.loads(raw)


def _stratified_quantile_inspection_reader(current: NodeExecutionContract) -> NodeExecutionContract:
    record = _v078_stratified_quantile_bindings().get(current.payload["operation_id"])
    if record is None or record["consumer_digest"] != current.digest:
        return current
    previous = NodeExecutionContract.from_dict(record["previous"]["payload"])
    ignored = {"implementation_components", "implementation_digest"}
    if current.payload["operation_id"] == "data.train_test_split":
        # One new select option; older graphs keep their original parameter schema.
        ignored.add("parameter_schema_digest")
    if previous.digest != record["previous"]["digest"] or {
        key: value for key, value in previous.payload.items() if key not in ignored
    } != {key: value for key, value in current.payload.items() if key not in ignored}:
        raise ValueError("v0.7.8 stratified-quantile inspection declarations differ")
    return previous


def stratified_quantile_previous_consumer(operation: str, consumer: str) -> str | None:
    """The exact consumer identity this contract succeeded, if it is a v0.7.8 split successor."""
    # Carry forward only the previously qualified stateless pairs. This does
    # not admit the prior consumer itself or grant collection-load rights.
    pair = _RECORDED_COLUMN_READERS.get(operation)
    if pair is not None and consumer == pair[0] and operation in _SOURCE_HOLDOUT_CONSUMERS:
        consumer = pair[1]
    record = _v078_stratified_quantile_bindings().get(operation)
    if record is None or record["consumer_digest"] != consumer:
        return None
    return str(record["previous"]["digest"])


def stateless_application_predecessor_is_compatible(operation: str, predecessor: object, consumer: str) -> bool:
    """Read an exact saved stateless transform for application only."""
    # The apply node shares the KNN module, but only training changed.
    live, previous, *_ = _NUMERICAL_READERS["classification.apply_knn"]
    if operation == "classification.apply_knn" and consumer == live:
        return predecessor == previous or stateless_application_predecessor_is_compatible(
            operation, predecessor, previous
        )
    prior = study_application_predecessor(operation, consumer)
    if prior is not None:
        return predecessor == prior or stateless_application_predecessor_is_compatible(operation, predecessor, prior)
    prior = projection_application_predecessor(operation, consumer)
    if prior is not None:
        # Same predictions and outputs, plus projected scores: read everything its predecessor read.
        return predecessor == prior or stateless_application_predecessor_is_compatible(operation, predecessor, prior)
    succeeded = stratified_quantile_previous_consumer(operation, consumer)
    if succeeded is not None:
        # The successor reads everything its exact predecessor read, plus that predecessor itself.
        return predecessor == succeeded or stateless_application_predecessor_is_compatible(
            operation, predecessor, succeeded
        )
    renewed = _SST_AND_MERGE_READERS.get(operation)
    if operation in _SST_AND_MERGE_STATELESS and renewed is not None and consumer == renewed[0]:
        # Same numerical result; DS, PDS and SWS states are read exactly as before.
        return predecessor == renewed[1] or stateless_application_predecessor_is_compatible(
            operation, predecessor, renewed[1]
        )
    binding = (operation, predecessor, consumer)
    selection = _VARIABLE_SELECT_BINDING_READERS.get(operation)
    if operation == "selection.variable_select" and selection is not None and consumer == selection[0]:
        # Same selected variables and values; only the supervision receipt is new.
        return predecessor == selection[1] or stateless_application_predecessor_is_compatible(
            operation, predecessor, selection[1]
        )
    holdout_reader = _SOURCE_HOLDOUT_CONSUMERS.get(operation)
    native_response = {tuple(entry) for entry in _v076_native_response_bindings()["stateless_application"]}
    if holdout_reader is not None and consumer == holdout_reader[0]:
        previous = holdout_reader[1]
        # New contracts preserve old parameter semantics for model replay.
        return predecessor == previous or (operation, predecessor, previous) in native_response
    return (
        binding in _BOARD_STATELESS_APPLICATION_PREDECESSORS
        or binding in {tuple(entry) for entry in _v075_import_bindings()["stateless_application"]}
        or binding in native_response
    ) or binding == (
        "preprocess.smooth",
        "4d405cdbf887713619a462b33e9c941a62abcd281176f590415c46bf606507b6",
        "da86321ad34a334b778e3e3632e542fbfb6374f9283bd92c34657f1e79f1b490",
    )


@lru_cache(maxsize=1)
def _v071_merge_bindings() -> dict:
    """Readers for PLS contracts whose reviewed v0.7.1 and main implementations were merged."""
    raw = files("spectra_sherpa.core").joinpath("contract_readers_v071_merge.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "210ed3db45f5df0b5c633918a740dd821a95bfcdc1aceea57f73ee52535aa687":
        raise ValueError("v0.7.1 merge reader declarations differ")
    return json.loads(raw)


def _v071_merge_saved_state_compatibilities() -> tuple[SavedStateCompatibility, ...]:
    return tuple(
        SavedStateCompatibility(operation, predecessor, consumer, serializer)
        for operation, serializer, predecessor, consumer in _v071_merge_bindings()["saved_state_application"]
    )


@lru_cache(maxsize=1)
def _v077_typed_sample_id_bindings() -> dict:
    """Exact pre-typed-sample-ID source readers for inert inspection only."""
    raw = files("spectra_sherpa.core").joinpath("contract_readers_v077_typed_sample_ids.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "b718737f3cd6ac7a4a8f92b5d174f0aca8dfce82a1c2c142f1c6f659963afce1":
        raise ValueError("trusted v0.7.7 typed sample ID reader bindings mismatch")
    return json.loads(raw)


@lru_cache(maxsize=1)
def _v076_reflectance_bindings() -> dict:
    """Exact pre-reflectance source readers for inert inspection only."""
    raw = files("spectra_sherpa.core").joinpath("contract_readers_v076_reflectance.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "0cab1a226311f96b08e51e1b21de834f53613dfb41eb7ace17b9d8785200d88b":
        raise ValueError("trusted v0.7.6 reflectance reader bindings mismatch")
    return json.loads(raw)


@lru_cache(maxsize=1)
def _v076_point_zip_bindings() -> dict:
    """Exact prior source readers for inert inspection only; no execution alias."""
    raw = files("spectra_sherpa.core").joinpath("contract_readers_v076_point_zip.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "62a4bb84229d76fa46b0d6f6a5dfb9da9f03719e3067b1cfbae69dd24b1fd36a":
        raise ValueError("trusted v0.7.6 point ZIP reader bindings mismatch")
    return json.loads(raw)


@lru_cache(maxsize=1)
def _v076_native_response_bindings() -> dict:
    """Exact prior readers for native-response grouping; no graph execution alias."""
    raw = files("spectra_sherpa.core").joinpath("contract_readers_v076_native_response.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "b664e5b00c6cc01cd932612d56e748e5fc96ed88c3356c2f77b1ab05b941f463":
        raise ValueError("trusted v0.7.6 native response compatibility bindings mismatch")
    return json.loads(raw)


def _v076_native_response_saved_state_compatibilities() -> tuple[SavedStateCompatibility, ...]:
    return tuple(
        SavedStateCompatibility(operation, predecessor, consumer, serializer)
        for operation, serializer, predecessor, consumer in _v076_native_response_bindings()["saved_state_application"]
    )


@lru_cache(maxsize=1)
def _v075_import_bindings() -> dict:
    """Exact reviewed readers and directional application pairs; no execution alias."""
    raw = files("spectra_sherpa.core").joinpath("contract_readers_v075.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "3fd106800d791b624399270fafb68a0023ec3997305783eec0c69500dc9a52e4":
        raise ValueError("trusted v0.7.5 import compatibility bindings mismatch")
    return json.loads(raw)


def _v075_saved_state_compatibilities() -> tuple[SavedStateCompatibility, ...]:
    return tuple(
        SavedStateCompatibility(operation, predecessor, consumer, serializer)
        for operation, serializer, predecessor, consumer in _v075_import_bindings()["saved_state_application"]
    )


@lru_cache(maxsize=1)
def _board_reader_bindings() -> dict:
    raw = files("spectra_sherpa.core").joinpath("contract_readers_workbench.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "565a04a404adaa48f3fa71f34eb249894d79cc752d328d318f256cb0bf02a00a":
        raise ValueError("trusted workbench inspection reader bindings mismatch")
    return json.loads(raw)


_SOURCE_HOLDOUT_CONSUMERS = {
    "data.attach_target": (
        "5f8d4dbb750d4d5b4e92357ea8497c30faf22f1c77e610f99a09776582fc7c24",
        "5288f1f02f8a9fc428767066bc83d63e42ff2e91af4aa804b8d01db93db8cc74",
        "b2af8cb0685131ebb846f54e605465f9afd7c7ef206a99f7a271d12106cc1a2e",
    ),
    "data.filter_samples": (
        "bc5e6cd42b0b066c5a91453bb1578e27d3c2595046351771de84ecc133d19437",
        "fc64e121608bc70c4e56c55eaff2d24c29b120449ab4ec9b78058f16687a3af9",
        "fc64e121608bc70c4e56c55eaff2d24c29b120449ab4ec9b78058f16687a3af9",
    ),
    "data.train_test_split": (
        "651aefd2e82cf08f158e1bdbf5bacc2b0fa2d28eea235402a1b5e21f09ede416",
        "a46c5ad019af90215d4aa01cce91444ae84274f8e62b12ed708c20b0144a1305",
        "a53e3768d5bd95583d996210b46240d6c97fa2ec2650b4c80f122ad445601a05",
    ),
}


def _source_holdout_inspection_reader(current: NodeExecutionContract) -> NodeExecutionContract:
    current = _recorded_column_inspection_reader(current)
    # The v0.7.8 split-planner successor reads exactly as its source-holdout predecessor.
    current = _response_identity_inspection_reader(current)
    current = _stratified_quantile_inspection_reader(current)
    operation = current.payload["operation_id"]
    pair = _SOURCE_HOLDOUT_CONSUMERS.get(operation)
    if pair is None or pair[0] != current.digest:
        return current
    catalog = inspection_predecessor_catalog("a66a3b73b19b1e864df07a5e1622b8f8c9fa75b65a36b83ee2b7c3b84da680cf")
    archived = catalog["contracts"][operation]
    previous = NodeExecutionContract.from_dict(archived["payload"])
    ignored = {"implementation_components", "implementation_digest"}
    if operation == "data.train_test_split":
        # The exact current schema adds a new optional validation goal.
        # Older graphs retain their original parameter schema during inspection.
        ignored.add("parameter_schema_digest")
    if (
        previous.digest != archived["digest"]
        or previous.digest != pair[2]
        or {key: value for key, value in previous.payload.items() if key not in ignored}
        != {key: value for key, value in current.payload.items() if key not in ignored}
    ):
        raise ValueError("original source holdout inspection declarations differ")
    if previous.digest == pair[1]:
        return previous
    # Reconstruct the exact pre-holdout reader before the older v0.7.6
    # and v0.7.5 stages run. The holdout change did not touch supervision.
    archived_payload = previous.as_dict()
    live_components = {row["component_id"]: row for row in current.as_dict()["implementation_components"]}
    supervision = "spectra_sherpa.app.services.dag.supervision_binding"
    archived_payload["implementation_components"] = [
        live_components[supervision] if row["component_id"] == supervision else row
        for row in archived_payload["implementation_components"]
    ]
    components = {"components": archived_payload["implementation_components"]}
    archived_payload["implementation_digest"] = hashlib.sha256(
        json.dumps(components, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    preceding = NodeExecutionContract.from_dict(archived_payload)
    if preceding.digest != pair[1]:
        raise ValueError("original source holdout predecessor identity mismatch")
    return preceding


# Streaming CSV admission and blank-cell metadata (public #291) change the shared
# reader implementation identity. Inspection reads the exact preceding
# declarations, then continues through the earlier reader chain.
_CSV_STREAMING_SOURCE_CONSUMERS = {
    "data.collection_load": "50b154d1ede1aa54403c7b6ff842a74fdde2c26a702aa5f753a3c615ff528663",
    "data.file_load": "9434fcf93fed302c335d31c056d9ade2c01c58a8173a698f25316f0d945fd35a",
    "data.load_group": "3a95c5aa2fbbeef6419185dfc02d190d47e1ac80c6853c23b5d6b41e43051ccb",
    "data.nist_library": "b7e347a767c4abfbc5c137dfc60ab04159f2fd6724798b4607e7dbe2afdcbea3",
}
_CSV_STREAMING_INSPECTION_DIGESTS = {
    "data.collection_load": "393847cc3ad9ad2e9ef44b5e5008ca6c94c1c46e2a9063d367f6a36790f406d4",
    "data.file_load": "ed931a4045aebb0e78532a436f22e367368b545f67557505e5d3cc2ca7abe3b0",
    "data.load_group": "fe5ccc3aea215589e429eb44ecb8639e6cd6494a2a8f059ce53c900c42e8bfc2",
    "data.nist_library": "ba71afa99dadd161845436ff1a834463ce348bfe4c6082c8d2cf7af0f8fdd960",
}
_PRE_CSV_STREAMING_SOURCE_COMPONENTS = {
    "spectra_sherpa.app.lib.io": "31eaa70206e4ae2a82875e2890d8da370e13dc86628689dfdea90dcbfb0a0c50",
    "spectra_sherpa.core.prepared_data": "ea3feddc955c9dc0168a2bef84062e80fcf1ed9aa80adeab6b6ad1e0eb17c714",
    "spectra_sherpa.io.formats._text_limits": "57c586230f62402781a68dc680a68e00068cb8b4e10796b3e79daa5edb18bfd4",
    "spectra_sherpa.io.formats.csv": "ede5ae1838a98d26252cf4f6c09d3cd2af517978c0d1dca282e42cc490ed4231",
}


def _csv_streaming_source_inspection_reader(current: NodeExecutionContract) -> NodeExecutionContract:
    operation = current.payload["operation_id"]
    if _CSV_STREAMING_SOURCE_CONSUMERS.get(operation) != current.digest:
        return current
    payload = current.as_dict()
    components = payload["implementation_components"]
    for component in components:
        component_id = component["component_id"]
        if component_id in _PRE_CSV_STREAMING_SOURCE_COMPONENTS:
            component["digest"] = _PRE_CSV_STREAMING_SOURCE_COMPONENTS[component_id]
    payload["implementation_digest"] = hashlib.sha256(
        json.dumps({"components": components}, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    previous = NodeExecutionContract.from_dict(payload)
    if previous.digest != _CSV_STREAMING_INSPECTION_DIGESTS[operation]:
        raise ValueError("streaming CSV source inspection predecessor identity mismatch")
    return previous


# The multipart change affects shared reader implementation identity. Inspection
# can still read the exact public pre-multipart declarations for these sources.
_MULTIPART_SOURCE_CONSUMERS = {
    "data.collection_load": "393847cc3ad9ad2e9ef44b5e5008ca6c94c1c46e2a9063d367f6a36790f406d4",
    "data.file_load": "ed931a4045aebb0e78532a436f22e367368b545f67557505e5d3cc2ca7abe3b0",
    "data.load_group": "fe5ccc3aea215589e429eb44ecb8639e6cd6494a2a8f059ce53c900c42e8bfc2",
}
_PRE_MULTIPART_SOURCE_COMPONENTS = {
    "spectra_sherpa.app.lib.collection_assembly": "f4607f411e77046cfde5ea154675750e44c9d32a81dc5aaae0a716f1a4937bbe",
    "spectra_sherpa.core.prepared_data": "b56484b8f71893a3b90074f0d19e2cfa1a49046df49611b053cbf3800602762d",
}


def _multipart_source_inspection_reader(current: NodeExecutionContract) -> NodeExecutionContract:
    operation = current.payload["operation_id"]
    if _MULTIPART_SOURCE_CONSUMERS.get(operation) != current.digest:
        return current
    payload = current.as_dict()
    components = payload["implementation_components"]
    for component in components:
        component_id = component["component_id"]
        if component_id in _PRE_MULTIPART_SOURCE_COMPONENTS:
            component["digest"] = _PRE_MULTIPART_SOURCE_COMPONENTS[component_id]
    payload["implementation_digest"] = hashlib.sha256(
        json.dumps({"components": components}, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    previous = NodeExecutionContract.from_dict(payload)
    if previous.digest != _v077_typed_sample_id_bindings()[operation]["consumer_digest"]:
        raise ValueError("multipart source inspection predecessor identity mismatch")
    return previous


# Portable CSV fold citations add metadata without changing the declared
# operations. Retained inspection can still use the exact public #314 reader.
_PUBLISHER_FOLD_CSV_READERS = {
    "data.collection_load": (
        "da152a178a248cef68de6b3e9a18996f3c17980e87ce4af9c654b6ba3a19efd9",
        "50b154d1ede1aa54403c7b6ff842a74fdde2c26a702aa5f753a3c615ff528663",
    ),
    "data.file_load": (
        "7e9ada60924eec2df369255219ee1ffa9da7f6d2545e4f71a45df8a58fe13b2a",
        "9434fcf93fed302c335d31c056d9ade2c01c58a8173a698f25316f0d945fd35a",
    ),
    "data.load_group": (
        "bc458ee06818a1abd594cb6fe0de019179851e0bd9377d6872dc760d20a54ce4",
        "3a95c5aa2fbbeef6419185dfc02d190d47e1ac80c6853c23b5d6b41e43051ccb",
    ),
}
_PRE_PUBLISHER_FOLD_CSV_COMPONENTS = {
    "spectra_sherpa.app.lib.io": "a5c5a2bf3cc6e93394b476ca14edf30a33e2b379738e9c7e86f17cdb4614e9f2",
    "spectra_sherpa.app.lib.portable_csv": "7965182ed59762b40df3de35608db29d1df36f06ac3563c627ce68d8a5067916",
}


# Exact readers for response retention and explicit CSV row identity. Only
# inert inspection can follow this edge. Never substitute a fitted-state digest.
_RESPONSE_IDENTITY_READERS = {
    "baseline.rubberband": (
        "bdca87a83ac3e7774ee417666c993ba3cca37de9d9394276caea6f49dbc172ea",
        "4adb2ced079cbe886afd842eda4fda397d89a0c7d1d265f32aad5ae9e7b33baf",
    ),
    "custom.golden_grid_align": (
        "2d24dba69479aecad8fc549250708f8e13d77fa3226300c7ee09f713d208936b",
        "bb13a3087482979546f9a92dc4387dd60be24635e3231f563a2d8061ecd06811",
    ),
    "custom.hybrid_selector": (
        "f7a21c9cb5f823bc39dc70c987457d56df1df53272709be9e16947439372941b",
        "c5bb151232e6f4d5511733320007e232798ebf9a1e451980cc304a0518f2d8cb",
    ),
    "custom.linear_calibration": (
        "4a4eba61ead40c6f9b0148b9c41918f3420addf9c62d751ea6d430c1989beb51",
        "b20feec5f052b90bab7bc188fd07d91f4117ded1ae5bf4719b61b5700ed185b7",
    ),
    "custom.noise_injection": (
        "55d081e68e5779a4ad9403b1e4578779df0db64151cb0cfabf524df2f928f8da",
        "2467807bab7b5eb98f8a667c02aedb252e5a909d27631836d86ea60c67935bd8",
    ),
    "custom.saturation_model": (
        "a60a348715ad023628ce9758efd7cfa62cdccab04fe2ce6ba0da5a1a448c7a9c",
        "8e375da3cab0910b5c79a41dbc823f906cb7f243a077c0a52937c6eecd6e315b",
    ),
    "custom.system_saturation": (
        "e1c203402f434e703a3b689611f644b25c8b29af8101393ebf0b39f558178912",
        "501c77d6249c86800680419801d55712bc3749d5d2a37affd89bcebbc3feab2e",
    ),
    "data.collection_load": (
        "a5fdf52a073e320078ab416c4315a432acfb3fdf465e80f7b984f1c0d96042de",
        "da152a178a248cef68de6b3e9a18996f3c17980e87ce4af9c654b6ba3a19efd9",
    ),
    "data.file_load": (
        "e59a032f60d284829d628b1ee991cf7a864ac3c99f2ed21390c1898002ebf53f",
        "7e9ada60924eec2df369255219ee1ffa9da7f6d2545e4f71a45df8a58fe13b2a",
    ),
    "data.load_group": (
        "07352635bee550897f3bb31004fe0688b45f9bb34f3d492fdfaf771a5d0c994b",
        "bc458ee06818a1abd594cb6fe0de019179851e0bd9377d6872dc760d20a54ce4",
    ),
    "data.nist_library": (
        "960bce885afc8084bd2a98b37da4dc8571a563e22da9365a7be70f0d778f523b",
        "b7e347a767c4abfbc5c137dfc60ab04159f2fd6724798b4607e7dbe2afdcbea3",
    ),
    "data.synthetic_curve": (
        "5d8cda84b724275edd15ac2791d9548d700fcb8034976a841ae51346761d639c",
        "9476db6e5fdb0c7004693ec5d605da064c68882aebf0a586cf90ba5317080bde",
    ),
    "diagnostics.labeled_regression_evaluator": (
        "0923a28655702bcaa94e1a1ed08d39ee2a3834d572d75ac5244c7915f9559a35",
        "efc8e2b8aff5815eceedb93165c0a7691a4b03ad95351908775b8cec7187ac90",
    ),
    "preprocess.clip_floor": (
        "75832d11cd120299c50a0553241e39132289c4a09346824522fede6f2ff06aea",
        "a7dab9a36d11d4bd045c1bcbd63cce8657c980d2f4f88d6fc56c9367283281bd",
    ),
    "preprocess.clip_range": (
        "a74cd2ff4d7ab8f43c90588f2802710f445ecf00fd7f4776a85c7ed647d02c36",
        "b2bcf988e112f9bca08232a2c62bf55e3a3158c4321eadc0bcaa312368f90a28",
    ),
    "preprocess.cosmic_ray": (
        "3003bc68d096561c9022f555996802798f1f93401385f0423237e99f45f03ce6",
        "da7e55fccd2c69cd8eff569433377ea68962ac777c294fe5c2eb1a8f58b6ce13",
    ),
    "preprocess.wavenumber_align": (
        "eebc47d42625b886dd26208b7846e68ad27ff25bbc9f58e00d69541910c2779b",
        "1a06d6a7272abfe9bb2df1ed80b15a1ac2ab8634a587296af3343340706a156a",
    ),
    "synthesis.blend": (
        "770b55062ca0b2ac9e20b5c1cd7c1b712e5b15e95bf3ffa0f170542871420470",
        "05f1e0a4dcf2b155ef480f59c82d2ace8a2ed983502b6a0db2766a514a49229e",
    ),
    "synthesis.hitran_response": (
        "ddd02652095cd66f3ed1f3138f6d77c22992f313864dc4c35d58083c52923ab0",
        "4181a35a43ace95edcf1990c2c3da63a8501ba181456318737e64c0e28afd888",
    ),
    "synthesis.merge": (
        "d898295bcadaaa7adaf572617676a096d5771eb0a9f45b0faa58fb6740501f44",
        "3b6f6c8f93391e5840a823d3bce0e401ae2de3a2f5e35d90d5ed8bf0849419db",
    ),
    "synthesis.nist_quant_ir_response": (
        "e13c7f9430017141d854a0289a867361bb9a0504fd9b736b908e4b0ed80e815b",
        "3dd0a610d93b639cac2bc1f645d4c7d36bd3f8501611967e1d1f3a8b0ebb6be9",
    ),
    "synthesis.ppm_fraction": (
        "fe4c2adbc9f1d13f3fb2314d90b290cab0f2041699bb0d2d81fcc8867bd0b9e3",
        "0d825396d4f9d78da0d197b4c798ee8ca8fa12b7681bc1c798f7f1d362f52a98",
    ),
    "synthesis.species": (
        "6dfbb0ce305c29352a49d068d5c82b77251651aff0568ebd01481bf5d1e3aa1c",
        "d16f8d838277f0ac56339230ccea3a13a400b409223bbaba3c10e1e40ad27e6e",
    ),
}


# v0.7.9 adds the versioned Virtual Fab target input. The version 1 reader and its output are
# unchanged (tests/test_virtual_fab_targets.py), so earlier loads keep their exact identity.
_VIRTUAL_FAB_TARGET_READERS = {
    "data.collection_load": (
        "cb90671996bb06d09d4cd3989e7b7a9ae4c64c28336a83f786cd893a0564505e",
        "a5fdf52a073e320078ab416c4315a432acfb3fdf465e80f7b984f1c0d96042de",
    ),
    "data.file_load": (
        "4b1707b3703cf38c306d0a6d35d9cc405023cf393b10fa9acbab1051efcc11e6",
        "e59a032f60d284829d628b1ee991cf7a864ac3c99f2ed21390c1898002ebf53f",
    ),
    "data.load_group": (
        "00c425c83a27acee5302eee9b420e9e530331cbe80b9a40f24dd4938c636cbfe",
        "07352635bee550897f3bb31004fe0688b45f9bb34f3d492fdfaf771a5d0c994b",
    ),
}
_PRE_VIRTUAL_FAB_TARGET_COMPONENT = "3ba1e9427479a1b430cdefc38568508acfb40d225552324604a9d9c1eb0608b7"


@lru_cache(maxsize=1)
def _v079_projection_bindings() -> dict:
    """Six application contracts before PLS scores became an application output."""
    raw = files("spectra_sherpa.core").joinpath("contract_readers_v079_projection.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "6e1d18a8d9a5740cfcda46f9bf6aa9b524c7100e09e674fff1629b921db44d94":
        raise ValueError("v0.7.9 projection reader declarations differ")
    return json.loads(raw)["readers"]


def projection_application_predecessor(operation: str, consumer: str) -> str | None:
    """The exact application contract this one succeeded when it added projected PLS scores."""
    record = _v079_projection_bindings().get(operation)
    if record is None or record["consumer_digest"] != consumer:
        return None
    return str(record["previous"]["digest"])


def _projection_inspection_reader(current: NodeExecutionContract) -> NodeExecutionContract:
    record = _v079_projection_bindings().get(current.payload["operation_id"])
    if record is None or record["consumer_digest"] != current.digest:
        return current
    previous = NodeExecutionContract.from_dict(record["previous"]["payload"])
    ignored = {"implementation_components", "implementation_digest", "semantic_outputs"}
    if (
        previous.digest != record["previous"]["digest"]
        or {k: v for k, v in previous.payload.items() if k not in ignored}
        != {k: v for k, v in current.payload.items() if k not in ignored}
        # Projected scores are an added output: every earlier output keeps its declaration.
        or any(port not in current.payload["semantic_outputs"] for port in previous.payload["semantic_outputs"])
    ):
        raise ValueError("v0.7.9 projection inspection predecessor mismatch")
    return previous


# v0.7.9: variable selection now re-derives the supervision receipt for its reduced X, as other
# feature transforms do. The selected variables and every output value are unchanged.
_VARIABLE_SELECT_BINDING_READERS = {
    "model.load_apply": (
        "81063797726114e4a5b65c92d15204924db7ff45bbc50b06e846ab1e00412f7b",
        "71ce63198859477d3485008be6c228d82f51f5406846893869ce4af32fc96989",
    ),
    "selection.variable_select": (
        "eec66e37c197c372c9e6eaf9ad014aefa99e5c9f24c323be83f3ef9a94535c1e",
        "d59bb4d8dac5d77830c633a15d9da90aab42cd9f2377344269a4d80d14841f16",
    ),
}
_PRE_VARIABLE_SELECT_BINDING_COMPONENT = "f80265f96aad2dd3beb1e7d6121db6636aaa508a2aaa5279d50535474c90b40c"


def _variable_select_binding_inspection_reader(current: NodeExecutionContract) -> NodeExecutionContract:
    pair = _VARIABLE_SELECT_BINDING_READERS.get(current.payload["operation_id"])
    if pair is None or pair[0] != current.digest:
        return current
    payload = current.as_dict()
    components = payload["implementation_components"]
    for component in components:
        if component["component_id"] == "spectra_sherpa.app.services.dag.nodes.selection.variable_select_node":
            component["digest"] = _PRE_VARIABLE_SELECT_BINDING_COMPONENT
    payload["implementation_digest"] = hashlib.sha256(
        json.dumps({"components": components}, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    previous = NodeExecutionContract.from_dict(payload)
    if previous.digest != pair[1]:
        raise ValueError("variable selection binding inspection predecessor mismatch")
    return previous


# Explicit property binding affects the common sample-preparation component.
# Reconstruct the exact prior declarations for inspection only.
_RECORDED_COLUMN_READERS = {
    "data.collection_load": (
        "2672d06f619546a0fa5adffe2f5b91e9394986c2789aff28388354f212a9cffe",
        "cb90671996bb06d09d4cd3989e7b7a9ae4c64c28336a83f786cd893a0564505e",
    ),
    "data.filter_samples": (
        "d38e026f5200bdef9470e0ca125d0889bb7f85590344023b5dfa18bd8992bacf",
        "ca27a93d3bbb6fb9395ec16fb587590c485e61b057245026d765ba4691766eb4",
    ),
    "data.train_test_split": (
        "667c2ad760b1d951915939321ba87782ec26d36f536be071f81b671aad68fba1",
        "dfdd725a9b6539afcd29c3e66af27cb28e30d23db70d2c9a36c38a2b165b7e1d",
    ),
    "data.attach_target": (
        "d6362444264e718348cbad5c1c85497d64e5d7b8160eb3c74ce9f69adeee7460",
        "34aa9fe977ef7cec1fc4d9f46a83518e5efc3e852ee6e24fa851a9045d550e9e",
    ),
}


def _recorded_column_inspection_reader(current: NodeExecutionContract) -> NodeExecutionContract:
    pair = _RECORDED_COLUMN_READERS.get(current.payload["operation_id"])
    if pair is None or current.digest != pair[0]:
        return current
    payload = current.as_dict()
    components = payload["implementation_components"]
    for component in components:
        if component["component_id"] == "spectra_sherpa.app.services.dag.nodes.data.sample_preparation":
            component["digest"] = "4b057e787c4527e179a153e091be8695b3294d6d83520b0e957379ad37b8f092"
    payload["implementation_digest"] = hashlib.sha256(
        json.dumps({"components": components}, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    previous = NodeExecutionContract.from_dict(payload)
    if previous.digest != pair[1]:
        raise ValueError("Recorded column inspection predecessor mismatch")
    return previous


def _virtual_fab_target_inspection_reader(current: NodeExecutionContract) -> NodeExecutionContract:
    current = _recorded_column_inspection_reader(current)
    pair = _VIRTUAL_FAB_TARGET_READERS.get(current.payload["operation_id"])
    if pair is None or pair[0] != current.digest:
        return current
    payload = current.as_dict()
    components = payload["implementation_components"]
    for component in components:
        if component["component_id"] == "spectra_sherpa.io.formats.virtual_fab":
            component["digest"] = _PRE_VIRTUAL_FAB_TARGET_COMPONENT
    payload["implementation_digest"] = hashlib.sha256(
        json.dumps({"components": components}, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    previous = NodeExecutionContract.from_dict(payload)
    if previous.digest != pair[1]:
        raise ValueError("Virtual Fab target inspection predecessor mismatch")
    return previous


def _response_identity_inspection_reader(current: NodeExecutionContract) -> NodeExecutionContract:
    operation = current.payload["operation_id"]
    pair = _RESPONSE_IDENTITY_READERS.get(operation)
    if pair is None or pair[0] != current.digest:
        return current
    payload = current.as_dict()
    components = payload["implementation_components"]
    for component in components:
        if component["component_id"] == "spectra_sherpa.app.lib.io":
            component["digest"] = "5426646bf0e417a954bf90003cf3368f896ef2bb99ee59a6962c91830f81c49c"
        elif component["component_id"] == "spectra_sherpa.app.lib.sherpa_dataset":
            component["digest"] = "3b833c7282c90163923629e674f780a8636942ab70251209653cc6ba6bbe3d82"
    payload["implementation_digest"] = hashlib.sha256(
        json.dumps({"components": components}, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    previous = NodeExecutionContract.from_dict(payload)
    if previous.digest != pair[1]:
        raise ValueError("CSV identity inspection predecessor mismatch")
    return previous


def _publisher_fold_csv_inspection_reader(current: NodeExecutionContract) -> NodeExecutionContract:
    current = _response_identity_inspection_reader(current)
    pair = _PUBLISHER_FOLD_CSV_READERS.get(current.payload["operation_id"])
    if pair is None or current.digest != pair[0]:
        return current
    payload = current.as_dict()
    components = payload["implementation_components"]
    for component in components:
        component_id = component["component_id"]
        if component_id in _PRE_PUBLISHER_FOLD_CSV_COMPONENTS:
            component["digest"] = _PRE_PUBLISHER_FOLD_CSV_COMPONENTS[component_id]
    payload["implementation_digest"] = hashlib.sha256(
        json.dumps({"components": components}, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    previous = NodeExecutionContract.from_dict(payload)
    if previous.digest != pair[1]:
        raise ValueError("publisher fold CSV source inspection predecessor identity mismatch")
    return previous


# Held-out RPD adds a run statistic. Only the shared regression comparison
# implementation changed. Pin each current reader and its published v0.7.8 identity.
_RPD_READERS = {
    "diagnostics.labeled_regression_evaluator": (
        "5fb3155e8653307cd0bd233ff21990775e65f82649345d7e556918d2b43140f5",
        "0923a28655702bcaa94e1a1ed08d39ee2a3834d572d75ac5244c7915f9559a35",
    ),
    "diagnostics.regression_evaluator": (
        "a526994171d397bf1c261b4f5b0f0838485c87f72d43f72acd4ccd71be5e7e92",
        "769f2b7129ae580721435b91c2df1fd11ee6e2400e8489d266643da74ae96684",
    ),
    "model.fitted_pls": (
        "f7de0d7e212f649347e7f877442c88d18e6c62aa40c538b3d7642ba6ccdbd936",
        "ea333ae100f8810d70fda58eb7311d02a9d974c48480519739d7a8b05ffc045b",
    ),
    "output.plot": (
        "0501067966033ba47962779f5478427fd2a8bb7a492273dba0d00c63b84196ac",
        "11fba9cd99089286b3afdc50ceeb9480631c1a14c02c7c7af26e446e5e5100a7",
    ),
    "selection.nested_cv": (
        "ed879c6ac9763372b8cdcc81c49742101f77a47d3fabdf5445a64e3a9585dc5b",
        "00f43bb552618fbf8cdcc49f7e12c33d28aa71b3f4206b558ef2ec0ea638245b",
    ),
}


# The closed plot specification is shared by Plot and Contour. Only Plot
# consumes response units. Neither change authorizes saved-state application.
_RESPONSE_AXES_READERS = {
    "output.plot": (
        "868ffdae3098b4e43b04dbbfb0b3d0e83ba6231e9f76fc846e618ca390d0cea1",
        _RPD_READERS["output.plot"][0],
    ),
    "output.contour": (
        "0987ed51d7a21eaefe091cf92552abbb8635904abfaac20eaf369f872ee71360",
        "c2c29525531a94c52eae4c6e88861de35ea7c085b3a12f67aab99f2e6b9b8854",
    ),
}


def _response_axes_inspection_reader(current: NodeExecutionContract) -> NodeExecutionContract:
    operation = current.payload["operation_id"]
    pair = _RESPONSE_AXES_READERS.get(operation)
    if pair is None or current.digest != pair[0]:
        return current
    if not isinstance(current, NodeExecutionContract):
        raise ValueError("historical inspection requires a validated execution contract")
    payload = current.as_dict()
    components = payload["implementation_components"]
    if operation == "output.plot":
        payload["implementation_version"] = "2.2.0"
        components[:] = [item for item in components if item["component_id"] != "spectra_sherpa.core.target_units"]
    for component in components:
        if component["component_id"] == "spectra_sherpa.sdk.plot_spec":
            component["digest"] = "49df5fd573b113df86a4f5812c3eef9afbbbec162172638a5d1b83cd1bf0d85f"
        elif component["component_id"] == "spectra_sherpa.app.services.dag.nodes.output.plot_node":
            component["digest"] = "a2ad8d2b43bbb774c1b82a8996e187a86f5238c0325348c3958dedf260dfe55a"
    payload["implementation_digest"] = hashlib.sha256(
        json.dumps({"components": components}, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    previous = NodeExecutionContract.from_dict(payload)
    if previous.digest != pair[1]:
        raise ValueError("response axes inspection predecessor identity mismatch")
    return previous


# Autoscaling changed after the study readers. Restore only the reviewed
# pls_core component before applying the earlier study and numerical layers.
_FLAT_CHANNEL_READERS = {
    "classification.plsda": (
        "2953bf08b54a3a1d4d82e124ad5e83ec5dcffeddddabc9c8223564f22c8eeea9",
        "cf95164fb132442073183eefa5ec8487494f90248abec2676a4fa7168f20fe42",
        "spectra_sherpa.app.services.dag.nodes.modeling.pls_core",
        "daade064bc2296f07b0f258973fca67bbaa99a221733937d8ee463a88fb3fbb3",
    ),
    "diagnostics.calibration_cv": (
        "14c2d9e722396c088fcd0862d0d391f04329d38a66fa82b75a68af66265248dd",
        "69a955cd557eb17d2893d3fbee6b0cc911765d4ef74928246601a54755b672e4",
        "spectra_sherpa.app.services.dag.nodes.modeling.pls_core",
        "daade064bc2296f07b0f258973fca67bbaa99a221733937d8ee463a88fb3fbb3",
    ),
    "model.fitted_pls": (
        "afe88bb4b2a94c503eb4ebda51a4b95dd8094f2c29a2ef94b1289e1dde29bd95",
        "f7de0d7e212f649347e7f877442c88d18e6c62aa40c538b3d7642ba6ccdbd936",
        "spectra_sherpa.app.services.dag.nodes.modeling.pls_core",
        "daade064bc2296f07b0f258973fca67bbaa99a221733937d8ee463a88fb3fbb3",
    ),
    "model.group_calibration": (
        "41034e93299253742f4a43c8011bb432ef51185aa61f400bb1af3f67767f20fd",
        "222ba62c067169c2ed5df8f31ae5fd2e70fda28c5fc5336a23ad22a38488bcdb",
        "spectra_sherpa.app.services.dag.nodes.modeling.pls_core",
        "daade064bc2296f07b0f258973fca67bbaa99a221733937d8ee463a88fb3fbb3",
    ),
    "selection.cars": (
        "9de66a3e06d5b06ddf2febae9f8cda3933b3e1dedd1246397a4dfde935f013a1",
        "e69db6140ef8399c0e923a30c0a4e183ba841b04160da243d073febd4e7340ea",
        "spectra_sherpa.app.services.dag.nodes.modeling.pls_core",
        "daade064bc2296f07b0f258973fca67bbaa99a221733937d8ee463a88fb3fbb3",
    ),
    "selection.ipls": (
        "a142b550ece6d57e5a08249c4c95e3e9cb5b41918b6f1636583313adcd09f42d",
        "b95e991b51102459468811bfb6f7dc1d393ad61a185ea1134a4314c41d60536f",
        "spectra_sherpa.app.services.dag.nodes.modeling.pls_core",
        "daade064bc2296f07b0f258973fca67bbaa99a221733937d8ee463a88fb3fbb3",
    ),
    "selection.mcuve": (
        "0d551e660d1e44791ff42accc2faf92354861a17c51287a5ec19201aadb134a0",
        "791f47f67afaf5a05a51ad91aaff3e219cb9f80536847325788eae715d60a0e9",
        "spectra_sherpa.app.services.dag.nodes.modeling.pls_core",
        "daade064bc2296f07b0f258973fca67bbaa99a221733937d8ee463a88fb3fbb3",
    ),
    "selection.nested_cv": (
        "1508a46e988ffca836e7ab6511b1ef36982b48eac0edb663f2f3954dafe5d6a4",
        "ed879c6ac9763372b8cdcc81c49742101f77a47d3fabdf5445a64e3a9585dc5b",
        "spectra_sherpa.app.services.dag.nodes.modeling.pls_core",
        "daade064bc2296f07b0f258973fca67bbaa99a221733937d8ee463a88fb3fbb3",
    ),
    "selection.stability": (
        "73239eb8178ab66d10bcdd3fad60d19c3b098dc1d93436ade75dc16ee2a681b2",
        "e24b8542788e248d82c1650a41fabc2f520d9ffd500ad61bf66b3db992a709ff",
        "spectra_sherpa.app.services.dag.nodes.modeling.pls_core",
        "daade064bc2296f07b0f258973fca67bbaa99a221733937d8ee463a88fb3fbb3",
    ),
    "transfer.pds": (
        "019331ccc708dd3f2d7f20c884486c544ac0404f9d30fa096f64a7309f28c4ea",
        "c31de8e46cb56afb57142f79bceb99093c9b00c3049a4d69a9787f5e3aeb27ce",
        "spectra_sherpa.app.services.dag.nodes.modeling.pls_core",
        "daade064bc2296f07b0f258973fca67bbaa99a221733937d8ee463a88fb3fbb3",
    ),
}

# The local numerical range changes KNN encoding, HCA cuts and the NumPy trapezoid API.
# Restore only the reviewed source identities for historical inspection.
_NUMERICAL_READERS = {
    # SIMPLS removes unresolved training variation without altering the feature axis.
    "analysis.peak_finding": (
        "38ceda2e5ea79a36b1128e693b6237aaac4af3d820362ef71c3e92a65edd1b10",
        "6cecafbd81cfd3510d4af2191747195dc2a6ba016fb296d274c706ced8d4de94",
        "spectra_sherpa.app.services.dag.nodes.modeling.peak_finding_nodes",
        "a0342564366cb732cbef176542583836c0f5c89e8c5c3cf7f68c2fd23a310aae",
    ),
    "classification.apply_knn": (
        "ee302fe97f679ce883d6b495b167b15ed81ac51ef0123dd39977175682f15406",
        "cf42e439510eb850387bf97d2416b1b5d649fda4a56f45e78186cc5bffdf5fa9",
        "spectra_sherpa.app.services.dag.nodes.classification.knn_nodes",
        "0da4d38ba1f38965faa6fdeae52052bfccc1a10a51abb392f53ad0da9f152a19",
    ),
    "classification.knn": (
        "7df6b279185349417a81ed8f20c3b7c78432b9af68970978f13bf5b39537ece4",
        "afa3c39e6b993820de1d95d74275e38cedc5fcec25f3eac319ceb963124443a3",
        "spectra_sherpa.app.services.dag.nodes.classification.knn_nodes",
        "0da4d38ba1f38965faa6fdeae52052bfccc1a10a51abb392f53ad0da9f152a19",
    ),
    "model.hca": (
        "f8875189434cc34bff0f1d9fbd911f65f00294f1c6f14a0b459b23a07b20468f",
        "0adc84cec3ce752df725518210701d744af62e2cbfd6cd3396eab0d3bce8495b",
        "spectra_sherpa.app.services.dag.nodes.modeling.hca_core",
        "44393895e7c657f8fc5bec3187aca2bef44bada055a66fc4c233aba32f96398a",
    ),
}


def _numerical_inspection_reader(current: NodeExecutionContract) -> NodeExecutionContract:
    return _component_inspection_reader(current, _NUMERICAL_READERS.get(current.payload["operation_id"]))


def _flat_channel_inspection_reader(current: NodeExecutionContract) -> NodeExecutionContract:
    return _component_inspection_reader(current, _FLAT_CHANNEL_READERS.get(current.payload["operation_id"]))


def _component_inspection_reader(
    current: NodeExecutionContract, record: tuple[str, str, str, str] | None
) -> NodeExecutionContract:
    if record is None or current.digest != record[0]:
        return current
    if not isinstance(current, NodeExecutionContract):
        raise ValueError("Invalid numerical contract")
    payload = current.as_dict()
    components = payload["implementation_components"]
    for component in components:
        if component["component_id"] == record[2]:
            component["digest"] = record[3]
    payload["implementation_digest"] = hashlib.sha256(
        json.dumps({"components": components}, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    previous = NodeExecutionContract.from_dict(payload)
    if previous.digest != record[1]:
        raise ValueError("numerical inspection predecessor identity mismatch")
    return previous


@lru_cache(maxsize=1)
def _study_bindings() -> dict:
    """Exact producer records captured before adding evaluator-defined validation."""
    raw = files("spectra_sherpa.core").joinpath("contract_readers_v079_studies.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "147c0533c2ef7c7d6b41e4bb9fa09a56ea251c2acc6d87887729f983d0518fb6":
        raise ValueError("Study inspection reader declarations differ")
    return json.loads(raw)["readers"]


def _study_inspection_reader(current: NodeExecutionContract) -> NodeExecutionContract:
    record = _study_bindings().get(current.payload["operation_id"])
    if record is None or record["consumer_digest"] != current.digest:
        return current
    previous = NodeExecutionContract.from_dict(record["previous"]["payload"])
    if previous.digest != record["previous"]["digest"]:
        raise ValueError("Invalid study inspection predecessor")
    return previous


def study_application_predecessor(operation: str, consumer: str) -> str | None:
    """The existing derivative paths and the v2 MSC application algorithm are unchanged."""
    if operation not in ("preprocess.derivative", "preprocess.apply_fitted_msc"):
        return None
    record = _study_bindings()[operation]
    return record["previous"]["digest"] if record["consumer_digest"] == consumer else None


def _study_msc_application_pairs() -> tuple[SavedStateCompatibility, ...]:
    # The new reference method is opt-in. Existing v2 states preserve their method,
    # reference, axis and units. Enumerate producers without relaxing the serializer.
    operation = "preprocess.msc"
    record = _study_bindings()[operation]
    serializer = "spectra.msc-reference-json.v2"
    previous = record["previous"]["digest"]
    producers = [
        entry.predecessor_digest
        for entry in _v076_native_response_saved_state_compatibilities()
        if entry.operation_id == operation and entry.consumer_digest == previous and entry.serializer == serializer
    ]
    return tuple(
        SavedStateCompatibility(operation, source, record["consumer_digest"], serializer)
        for source in [*producers, previous]
    )


# v0.7.9: the SST node joins the shared data-role list and the transfer producers. Merged or selected
# features re-derive the supervision receipt of their input. Source readers keep the unit declared for
# the selected response. No existing output value changes.
# A component mapped to None did not exist in the preceding contract.
_DATA_ROLES_COMPONENT = {
    "spectra_sherpa.app.lib.data_roles": "17f0485cc54b94ddf0da6942e627f63b994cc8ecf10b41a7a466ec0c76c3f1e7"
}
_SOURCE_READER_COMPONENTS = {
    **_DATA_ROLES_COMPONENT,
    "spectra_sherpa.app.lib.io": "cd61852f2cf196400e6c74fbe12f47818f7d9ac40da725c49c5d1c8516d7d9bc",
}
_FEATURE_ENGINEERING_COMPONENTS = {
    "spectra_sherpa.app.services.dag.nodes.data.feature_engineering": (
        "076a66c5b9eb2d859e8156feb444a37f9b932c8a3bc284ad80fdc48501bf41bc"
    ),
    "spectra_sherpa.app.services.dag.supervision_binding": None,
}
_SST_AND_MERGE_READERS: dict[str, tuple[str, str, dict[str, str | None]]] = {
    "data.collection_load": (
        "5ec9b2299eb7f99f3853a479d1139818d12dcb4776a7a95ced7593c2f43e1d4e",
        "2672d06f619546a0fa5adffe2f5b91e9394986c2789aff28388354f212a9cffe",
        _SOURCE_READER_COMPONENTS,
    ),
    "data.file_load": (
        "5e687f17f5bcccc480719696a999983aca9c8f078d39fa96158edd48b56f4d9a",
        "4b1707b3703cf38c306d0a6d35d9cc405023cf393b10fa9acbab1051efcc11e6",
        _SOURCE_READER_COMPONENTS,
    ),
    "data.load_group": (
        "7e76b7eb8b4036994b47e164f5fd57a06a7bfe3b41f5b62f241cd9c148cb97f4",
        "00c425c83a27acee5302eee9b420e9e530331cbe80b9a40f24dd4938c636cbfe",
        _SOURCE_READER_COMPONENTS,
    ),
    "data.nist_library": (
        "392b7a1e3ea928a1615721620ae268aa79dd0e6ce8c7846c453b5826944043ce",
        "960bce885afc8084bd2a98b37da4dc8571a563e22da9365a7be70f0d778f523b",
        _DATA_ROLES_COMPONENT,
    ),
    "data.merge_features": (
        "da59ba3a4641be25cb96b2c6b8494cdf0862a15b099dee748e6e13a53ce8c108",
        "fae942b147508d417dc6831aa8ed8af5f6e5ee00e55b73ced3838fc26ae77673",
        _FEATURE_ENGINEERING_COMPONENTS,
    ),
    "selection.select_columns": (
        "20f51c73c50b565d91345241a75b04b56a804e19245131c2e764ba1e0b0f06dc",
        "9c1a800506eea402e04727e90690765e40ecfb3a431879081b61f21a5c19aae9",
        _FEATURE_ENGINEERING_COMPONENTS,
    ),
    "transfer.apply_fitted": (
        "227f03ac5a5fa1531d21ebf23ff94f5985784978aede1db563d9920ff9df3d19",
        "225f72e71dca4d5125c12a8db4f905cb6430619f6f2a90f01d5f165e23173611",
        {
            "spectra_sherpa.app.services.dag.nodes.transfer.apply_node": (
                "1616bf29f15ee58eb3edcd25437e3255ec8d79a1194e013c9b08dc5ac7a78a0c"
            ),
            "spectra_sherpa.app.services.dag.nodes.transfer.sst_node": None,
        },
    ),
}
_SST_AND_MERGE_STATELESS = frozenset({"data.merge_features", "selection.select_columns", "transfer.apply_fitted"})


def _sst_and_merge_inspection_reader(current: NodeExecutionContract) -> NodeExecutionContract:
    record = _SST_AND_MERGE_READERS.get(current.payload["operation_id"])
    if record is None or current.digest != record[0]:
        return current
    _, original, prior = record
    payload = current.as_dict()
    components = [
        {**item, "digest": prior.get(item["component_id"], item["digest"])}
        for item in payload["implementation_components"]
        if prior.get(item["component_id"], item["digest"]) is not None
    ]
    payload["implementation_components"] = components
    payload["implementation_digest"] = hashlib.sha256(
        json.dumps({"components": components}, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    previous = NodeExecutionContract.from_dict(payload)
    if previous.digest != original:
        raise ValueError("SST and merge inspection predecessor mismatch")
    return previous


# v0.7.9: Virtual Fab version 2 no longer puts the lot in a target's identity, because a wafer can change lots.
# Other sources load exactly as before.
_WAFER_IDENTITY_READERS = {
    "data.collection_load": (
        "93f8f003ba448e4122337f3cd510726c21fa8aa5a567b26bd359e7c7df34c32b",
        "5ec9b2299eb7f99f3853a479d1139818d12dcb4776a7a95ced7593c2f43e1d4e",
        "spectra_sherpa.io.formats.virtual_fab",
        "0b0f0c10ec6dce8116afabb9c3e94fc47bf5c71bc7469fbc18b4d920b81aeb27",
    ),
    "data.file_load": (
        "4bf10013dbe4c1dd5fb12d5de24a960cd041a9e2f8d27e842fa692d96db55aee",
        "5e687f17f5bcccc480719696a999983aca9c8f078d39fa96158edd48b56f4d9a",
        "spectra_sherpa.io.formats.virtual_fab",
        "0b0f0c10ec6dce8116afabb9c3e94fc47bf5c71bc7469fbc18b4d920b81aeb27",
    ),
    "data.load_group": (
        "f014de1eb81444e1d8d58333719ff9f05aa0bc636fd0249b5a6cb273eb94b252",
        "7e76b7eb8b4036994b47e164f5fd57a06a7bfe3b41f5b62f241cd9c148cb97f4",
        "spectra_sherpa.io.formats.virtual_fab",
        "0b0f0c10ec6dce8116afabb9c3e94fc47bf5c71bc7469fbc18b4d920b81aeb27",
    ),
}


def _wafer_identity_inspection_reader(current: NodeExecutionContract) -> NodeExecutionContract:
    return _component_inspection_reader(current, _WAFER_IDENTITY_READERS.get(current.payload["operation_id"]))


def _rpd_inspection_reader(current: NodeExecutionContract) -> NodeExecutionContract:
    # The newest layers are read first: each live node becomes its contract before v0.7.9.
    current = _wafer_identity_inspection_reader(current)
    current = _sst_and_merge_inspection_reader(current)
    current = _flat_channel_inspection_reader(current)
    current = _study_inspection_reader(current)
    current = _numerical_inspection_reader(current)
    current = _projection_inspection_reader(current)
    current = _variable_select_binding_inspection_reader(current)
    current = _virtual_fab_target_inspection_reader(current)
    pair = _RPD_READERS.get(current.payload["operation_id"])
    if pair is None or current.digest != pair[0]:
        return current
    if not isinstance(current, NodeExecutionContract):
        raise ValueError("historical inspection requires a validated execution contract")
    payload = current.as_dict()
    components = payload["implementation_components"]
    for component in components:
        if component["component_id"] == "spectra_sherpa.app.services.dag.regression_comparison":
            component["digest"] = "b02d5c5abc18c43bfa9117bc9125ba18ad9b25c00996507cee7380ea2aa147c0"
    payload["implementation_digest"] = hashlib.sha256(
        json.dumps({"components": components}, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    previous = NodeExecutionContract.from_dict(payload)
    if previous.digest != pair[1]:
        raise ValueError("held-out RPD inspection predecessor identity mismatch")
    return previous


def _rpd_saved_state_compatibilities() -> tuple[SavedStateCompatibility, ...]:
    """Direct PLS application pairs only, from the frozen list and the published producer."""
    operation = "model.fitted_pls"
    serializer = "spectra.sherpa-simpls-regression-json/9"
    consumer, published = _RPD_READERS[operation]
    sources = [
        entry.predecessor_digest
        for entry in _v071_merge_saved_state_compatibilities()
        if entry.operation_id == operation and entry.consumer_digest == published and entry.serializer == serializer
    ]
    return tuple(SavedStateCompatibility(operation, source, consumer, serializer) for source in [*sources, published])


def previous_board_inspection_reader(current: NodeExecutionContract) -> NodeExecutionContract:
    """Keep historical inspection on its exact preceding consumer identity."""
    current = _response_axes_inspection_reader(current)
    current = _rpd_inspection_reader(current)
    current = _publisher_fold_csv_inspection_reader(current)
    current = _csv_streaming_source_inspection_reader(current)
    current = _multipart_source_inspection_reader(current)
    current = _source_holdout_inspection_reader(current)
    merge_record = _v071_merge_bindings()["readers"].get(current.payload["operation_id"])
    if merge_record is not None and merge_record["consumer_digest"] == current.digest:
        previous = NodeExecutionContract.from_dict(merge_record["previous"]["payload"])
        implementation_fields = {"implementation_components", "implementation_digest"}
        if previous.digest != merge_record["previous"]["digest"] or {
            key: item for key, item in previous.payload.items() if key not in implementation_fields
        } != {key: item for key, item in current.payload.items() if key not in implementation_fields}:
            raise ValueError("v0.7.1 merge inspection declarations differ")
        current = previous
    typed_id_record = _v077_typed_sample_id_bindings().get(current.payload["operation_id"])
    if typed_id_record is not None and typed_id_record["consumer_digest"] == current.digest:
        previous = NodeExecutionContract.from_dict(typed_id_record["previous"]["payload"])
        implementation_fields = {"implementation_components", "implementation_digest"}
        if previous.digest != typed_id_record["previous"]["digest"] or {
            key: item for key, item in previous.payload.items() if key not in implementation_fields
        } != {key: item for key, item in current.payload.items() if key not in implementation_fields}:
            raise ValueError("v0.7.7 typed sample ID inspection declarations differ")
        current = previous
    reflectance_record = _v076_reflectance_bindings().get(current.payload["operation_id"])
    if reflectance_record is not None and reflectance_record["consumer_digest"] == current.digest:
        previous = NodeExecutionContract.from_dict(reflectance_record["previous"]["payload"])
        implementation_fields = {"implementation_components", "implementation_digest"}
        if previous.digest != reflectance_record["previous"]["digest"] or {
            key: item for key, item in previous.payload.items() if key not in implementation_fields
        } != {key: item for key, item in current.payload.items() if key not in implementation_fields}:
            raise ValueError("v0.7.6 reflectance inspection declarations differ")
        current = previous
    point_record = _v076_point_zip_bindings().get(current.payload["operation_id"])
    if point_record is not None and point_record["consumer_digest"] == current.digest:
        previous = NodeExecutionContract.from_dict(point_record["previous"]["payload"])
        implementation_fields = {"implementation_components", "implementation_digest"}
        if previous.digest != point_record["previous"]["digest"] or {
            key: item for key, item in previous.payload.items() if key not in implementation_fields
        } != {key: item for key, item in current.payload.items() if key not in implementation_fields}:
            raise ValueError("v0.7.6 point ZIP inspection declarations differ")
        current = previous
    native_record = _v076_native_response_bindings()["readers"].get(current.payload["operation_id"])
    if native_record is not None and native_record["consumer_digest"] == current.digest:
        previous = NodeExecutionContract.from_dict(native_record["previous"]["payload"])
        implementation_fields = {"implementation_components", "implementation_digest"}
        if previous.digest != native_record["previous"]["digest"] or {
            key: item for key, item in previous.payload.items() if key not in implementation_fields
        } != {key: item for key, item in current.payload.items() if key not in implementation_fields}:
            raise ValueError("v0.7.6 native response inspection declarations differ")
        current = previous
    import_record = _v075_import_bindings()["readers"].get(current.payload["operation_id"])
    if import_record is not None and import_record["consumer_digest"] == current.digest:
        previous = NodeExecutionContract.from_dict(import_record["previous"]["payload"])
        implementation_fields = {"implementation_components", "implementation_digest"}
        if previous.digest != import_record["previous"]["digest"] or {
            key: item for key, item in previous.payload.items() if key not in implementation_fields
        } != {key: item for key, item in current.payload.items() if key not in implementation_fields}:
            raise ValueError("v0.7.5 inspection reader declarations differ")
        current = previous
    record = _board_reader_bindings().get(current.payload["operation_id"])
    if record is None or record["consumer_digest"] != current.digest:
        return current
    previous = NodeExecutionContract.from_dict(record["previous"]["payload"])
    implementation_fields = {"implementation_components", "implementation_digest"}
    if previous.digest != record["previous"]["digest"] or {
        key: item for key, item in previous.payload.items() if key not in implementation_fields
    } != {key: item for key, item in current.payload.items() if key not in implementation_fields}:
        raise ValueError("workbench inspection reader declarations differ")
    return previous


def inspection_predecessor_catalog(profile_digest: str | None = None) -> dict:
    """Pinned read-only campaign profiles; not saved-state application aliases."""
    if profile_digest == "a66a3b73b19b1e864df07a5e1622b8f8c9fa75b65a36b83ee2b7c3b84da680cf":
        raw = files("spectra_sherpa.core").joinpath("contract_predecessors_pack_retention.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != "4157f55bdcba320167463ca70073353391d06bc680e9585b152d72547582e5a1":
            raise ValueError("trusted pre-pack-retention catalog digest mismatch")
        return json.loads(raw)
    if profile_digest == "4e75fd88112e9b46d8adbcf860dcc9598b994b48f9d36716651a9ede139cfd68":
        raw = files("spectra_sherpa.core").joinpath("contract_predecessors_baseline_cv.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != "9960700d4ea5e428b2f4c0ec8440160040d1f12191253247de21ff5350ba4567":
            raise ValueError("trusted pre-baseline-CV inspection catalog digest mismatch")
        return json.loads(raw)
    if profile_digest == "61b569f87ff357307444ec60e1f8adbf1f6a3e0e1555408e73d6756f6ed919ed":
        raw = files("spectra_sherpa.core").joinpath("contract_predecessors_baseline_warning.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != "259e315e4fa44e692c8642be3f59aa3315fec4ac1459516df168cecb49e9e85c":
            raise ValueError("trusted pre-baseline-warning inspection catalog digest mismatch")
        return json.loads(raw)
    if profile_digest == "d82af6a5a5b9922b1c57531d3ce9d121ad6e7c6f80ee3dc6bb24119f6b2f24c9":
        raw = files("spectra_sherpa.core").joinpath("contract_predecessors_plsda_identity.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != "8180787692c1f5162a0e8b0077dca5cfc530bfc8b1bbf7babe0050936dd5364d":
            raise ValueError("trusted pre-diagnostic-identity inspection catalog digest mismatch")
        return json.loads(raw)
    if profile_digest == "a90673771ee6f54d95591e8eb9cd56470dca68dae5a319a58936552d77a96140":
        raw = files("spectra_sherpa.core").joinpath("contract_predecessors_preprocessing.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != "2396b86869d660efd2a0bea2899c231d3ee87300dc750afefee6f6997d05fb14":
            raise ValueError("trusted pre-preprocessing inspection catalog digest mismatch")
        return json.loads(raw)
    if profile_digest == "af74c1883601c4db7943953a864eb319794e19cebf5b303ef3f67ac858714336":
        raw = files("spectra_sherpa.core").joinpath("contract_predecessors_grouped_cv.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != "a3b95a3510226e94cdcee16b50c8eb729ec033c8893bf08711b0548cd59e7619":
            raise ValueError("trusted pre-grouped-CV inspection catalog digest mismatch")
        return json.loads(raw)
    if profile_digest == "eec02d6f13ac5b5fa1af45dfea754b0c054faf1c92d75cf9af88ec74ac066cdb":
        raw = files("spectra_sherpa.core").joinpath("contract_predecessors_staging_20261029.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != "193ec28fe2034d819b3e12c0d66d5fd7cf618cc50170fcf4facf89828076e641":
            raise ValueError("trusted pre-automatic PLS inspection catalog digest mismatch")
        return json.loads(raw)
    original = predecessor_catalog()
    if profile_digest is None or profile_digest == original["profile"]["profile_digest"]:
        return original
    raw = files("spectra_sherpa.core").joinpath("contract_predecessors_staging_20261011.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "7bdcbdd1af0d6a86ba6eed4cefb4f0c7438f148c6f81bcdf8ec01e403ad2fc47":
        raise ValueError("trusted inspection predecessor catalog digest mismatch")
    catalog = json.loads(raw)
    if profile_digest != catalog["profile"]["profile_digest"]:
        raise ValueError("unrecognized historical inspection profile")
    return catalog


def pack_retention_inspection_registration(
    profile: str, operation: str, predecessor: str, consumer: str
) -> dict | None:
    """Exact read-only qualification; never execution or fitted-state authority."""
    raw = files("spectra_sherpa.core").joinpath("contract_inspection_pack_retention.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "8497d2307f88760c5f6123751d65e2b75f8122417a810bf51576b666b1177d33":
        raise ValueError("trusted pack-retention inspection registrations mismatch")
    matches = [
        entry
        for entry in json.loads(raw)
        if (entry["profile_digest"], entry["operation_id"], entry["predecessor_digest"], entry["consumer_digest"])
        == (profile, operation, predecessor, consumer)
    ]
    if len(matches) > 1:
        raise ValueError("duplicate pack-retention inspection registration")
    return matches[0] if matches else None


@lru_cache(maxsize=1)
def _flat_channel_application_pairs() -> tuple[SavedStateCompatibility, ...]:
    """Only the training transform changed. Application still reads the exact same arrays."""
    pairs = []
    for operation, serializer, sources in (
        ("model.fitted_pls", "spectra.sherpa-simpls-regression-json/9", _rpd_saved_state_compatibilities()),
        ("classification.plsda", "spectrasherpa.sherpa-plsda-state/5", _v075_saved_state_compatibilities()),
    ):
        consumer, previous, _, _ = _FLAT_CHANNEL_READERS[operation]
        producers = {previous}
        producers.update(
            entry.predecessor_digest
            for entry in sources
            if entry.operation_id == operation and entry.consumer_digest == previous and entry.serializer == serializer
        )
        pairs.extend(SavedStateCompatibility(operation, source, consumer, serializer) for source in sorted(producers))
    return tuple(pairs)
