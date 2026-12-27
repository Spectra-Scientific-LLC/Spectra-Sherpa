"""Read-only reconstruction under the exact pre-Batch contract authority.

No historical implementation is installed or registered here. Structural
admission is shared with the current graph authority only while the archived
scientific declarations are exactly unchanged. Execution re-admission remains
live-only and rejects the historical representation explicitly.
"""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from dataclasses import replace
from typing import Iterable, Mapping

from spectra_sherpa.app.services.dag.executor_types import WorkflowEdge, WorkflowNode
from spectra_sherpa.app.services.dag.managed_optimization_profile import ManagedOptimizationProfile
from spectra_sherpa.app.services.dag.node_base import node_registry
from spectra_sherpa.app.services.dag.stable_execution_contract import _canonical_digest, _parameter_schema
from spectra_sherpa.app.services.dag.validation_graph import (
    ValidationGraph,
    ValidationGraphError,
    admit_validation_graph,
    validation_graph_from_dict,
    validation_graph_identity_digest,
)
from spectra_sherpa.core.contract_compatibility import (
    _numerical_inspection_reader,
    _study_inspection_reader,
    inspection_predecessor_catalog,
    pack_retention_inspection_registration,
    previous_board_inspection_reader,
)
from spectra_sherpa.execution_contract_vocabulary import NodeExecutionContract


class HistoricalValidationGraph(ValidationGraph):
    """Verified historical identity for inspection, never executable authority."""


# Exact inspected consumers after the component-evidence implementation added
# shared module digests. The catalog pins the preceding consumer. A later code
# change must be reviewed again rather than inheriting historical authority.
# PR154 binds the existing component-CV dependencies and presentation source
# changes to exact new consumers below. Archived declarations/digests are not
# rewritten; contract() still verifies declarations and never admits execution.
_INSPECTION_CONSUMERS = {
    "diagnostics.regression_evaluator": (
        "b501f52469d6ae7d36cc2b1624a3f5bbdfd07295c04ca328a455987bb7637e1d",
        "769f2b7129ae580721435b91c2df1fd11ee6e2400e8489d266643da74ae96684",
    ),
    "baseline.penalized_ls": (
        "b3b824ef38585a9f7e1e673f2369f03c3d2e4900028168f79948aa35592095da",
        "6d0ba8461fa1aba633e96a9def01514785bff4f68bc6f90091116f3c944ad599",
    ),
    "preprocess.emsc": (
        "631c4572049eb1905849bf92a2ea724a431e4b5adb1784833e94f9f362440d16",
        "0da011667fde2f08550fe6f637df908a551a6157f9030a1c46052b4e97926d1f",
    ),
    "preprocess.msc": (
        "7ef892787a6eba403892932a0fe46be310cd018bd9b7b912c91cf9107dc8b808",
        "844ebd3436bace984337141982e3bdd3be446cc388d6f0d2c5efaac549172f13",
    ),
    "preprocess.normalize": (
        "bd82b536be57256c0c54233d85bb5c8206b93a4c670aca4e878b1c3be824180e",
        "b245b1e293f1b89b311663a3d73bfb36ac56a1898f586cb81a07ffefee72bd6e",
    ),
    "preprocess.smooth": (
        "4d405cdbf887713619a462b33e9c941a62abcd281176f590415c46bf606507b6",
        "da86321ad34a334b778e3e3632e542fbfb6374f9283bd92c34657f1e79f1b490",
    ),
    "preprocess.derivative": (
        "99e268546748f7c1cbe0bbd1ad29f7d23291e77b5200e7900dbee3ae55e168a7",
        "ede30b45160f45b072086c5ae83aaaf7acbf86a37ffe270fc27e7cc55c69df9c",
    ),
    "preprocess.scale": (
        "cbe147638d9ba374a04f1f333fb50c81e3cc031c3a62046012c979f0ec2472d7",
        "5bcce28bb446d20a2a5f1a44b43d10dc5d98c69e1b981d831151885b069b41e8",
    ),
    "preprocess.osc": (
        "02a4281542fe5fe2a349dbc5e61a42e82fa4a9f346ddb21fd5bf2d64b96c7b1b",
        "65b5b9a4b266638082d75717e7cf33d75ce0e4fb6a4fbc9d1062e65ed430bd03",
    ),
    "selection.variable_select": (
        "3209ca10ae4dfa04fe81b944d866182bb88bf5f3f9677c2618c5c100542b4f52",
        "d59bb4d8dac5d77830c633a15d9da90aab42cd9f2377344269a4d80d14841f16",
    ),
    "classification.knn": (
        "b75296b1e07af53623dfaf5e859b759d089eb1b4145a415bc555ff59cf4fec8a",
        "df59b9d414abefb1c93de58ef405f3044ad4c6a02b23dd62cf8cd38c131b58a7",
    ),
    "classification.simca": (
        "58ae844cdcd14833a6da09a7f658e979ed08d812fc5bed7ef9d230be6e79d72e",
        "2a591ac8626fe115463326b7f6b30b1ad3721c6392e6e4a07af786de13777388",
    ),
    # PR119: display descriptions/input-coordinate bindings and canonical
    # sample helpers changed source identities, not archived declarations.
    "model.dbscan": (
        "451a9425e58ba219a12584c037edce136cd263ab9e161e3e8ecf72b03c063a97",
        "5fae2be3e60e35b85b13cb9b80eb09b171743f319bed7dd48b13a8265f31690a",
    ),
    "model.hca": (
        "83d5a8ef60c050f623911740cd60ae1f31ca9abe38fd93ac969e2608b3fe4ed3",
        "0adc84cec3ce752df725518210701d744af62e2cbfd6cd3396eab0d3bce8495b",
    ),
    "model.kmeans": (
        "466e832a2bdf8e856d875cfee2abfdbeff46bea55c77d6d5c005fcc2aeb01879",
        "c65f7f11e6d2089abdec190e2c7aee80088eed4f2545ce55c0b92db1b2ebef30",
    ),
    "model.parafac": (
        "869e7edb4ca328e560bc543bfa4e6ed676314f6a8be49e2364985c3fe47a640d",
        "caa04a3f25923cfc7d83fe38defd47db25fcb10be1375d51d516ebc82b544ac0",
    ),
    "classification.plsda": (
        "f691b98c691e207f7e3e1d2eed74e0236212465646e244c8c5dff9593254e6eb",
        "a87402af5087cf79b58c421a3e936e7eb4521e91df0ff3318fc13eef893615fd",
    ),
    "model.load_apply": (
        "31e7394e58fa5f78fb8f1bdb1d9b848a6af69d0fb9345cfff033378c22d510dd",
        # Previous inspected consumer (retained as history):
        # 272022dfaa41de8e593ed606612f4a3fd00d8fed2b0e8ca7080d33786bc43ee2
        # Producer/source provenance changes core.model_artifact source bytes,
        # not declarations or model application. Inspection only, no execution.
        # Review: docs/developers/model-load-apply-source-binding-review.md
        # Previous inspected consumer (retained as history):
        # a6d6a6712ac63ce16ff15d96dae43b785496c43b3ce19169b7b7b28da59ca23b
        # Baseline non-convergence warnings change these source bytes only.
        "2f8785e9894436099e4e8de2755aa4107fa8930aba90ba597efacd8023b1bfbc",
    ),
    "model.apply_fitted_linear_regression": (
        "9c43658d5b6ac5f8848979832e2eed47f573bb5598ccbe2f882727f7720ed379",
        "520728c0451ffd8f5904ea5c3227c40698d601647365a6e38bebf69144d78e2c",
    ),
    "model.apply_fitted_pcr": (
        "1aecb57326c2c3a8f71823a035cbcb2f21be34d72a3049daedcc5e67a399f2e9",
        "f09403b8c0f41c32ea591a1761e9e8dfa57149746634c5748be9b27d876f228c",
    ),
    "model.apply_fitted_svr": (
        "244fe3defede23aefb869e74d97034600b1a73c9abb63694fb6101ed2fea9c34",
        "265de5fa6c87e0629cffcaa742da2c84a1fc3ed848ac1c8750fbd7f83d640a58",
    ),
    "model.fitted_linear_regression": (
        "04d5ea448432137158df7b412286a17a5fe3498f5589ce53b33414fad2388b2b",
        "2126706c399de312076750bc4d54f33fb1736e88b3eb70df26b36ab38d25dba6",
    ),
    "model.fitted_pcr": (
        "a207b7fc520763105b633ca6d99eb267872c38ed54dc6854082b7be1bd1756b8",
        "a5c5f2391a6d4fe5edb50253b6ddbc28759d4484ab95969e06174c4ed8b25f71",
    ),
    "model.fitted_pls": (
        "3543ba77a37677b1b5446a1fa3ff8e012cbfed71a7f6bbb75edf0ca89cbceef4",
        "404bb89c9299a89b972ca02379148ef4ed3f92b437510cc4ca1fa4d6cad43b7f",
    ),
    "model.fitted_svr": (
        "29942ded909354f2ef273444108c7feb54525539ca8a24f091d7be9e3136decb",
        "6fd3f58b2f4a69418498edb4979f9dc45c0685b4f84510f779b281dca5afd8b6",
    ),
}


def historical_port_topology(graph: HistoricalValidationGraph) -> dict[str, object]:
    """Reproduce the sealed pre-component-curve port identity for readers."""

    from spectra_sherpa.app.services.dag.managed_port_topology import managed_port_topology

    if type(graph) is not HistoricalValidationGraph:
        raise ValidationGraphError("historical port topology requires a historical graph")
    value = managed_port_topology(
        [WorkflowNode(node.node_id, node.operation_id, dict(node.parameters)) for node in graph.nodes],
        [WorkflowEdge(edge.from_node, edge.to_node, edge.from_output, edge.to_input) for edge in graph.edges],
    )
    identity = {key: item for key, item in value.items() if key != "topology_digest"}
    for node, declaration in zip(graph.nodes, identity["nodes"], strict=True):
        if node.operation_id not in {"model.fitted_pls", "classification.plsda"}:
            continue
        archived = node.contract.payload["semantic_outputs"]
        current = declaration["output_ports"]
        if node.operation_id == "classification.plsda" and len(current) == len(archived) + 2:
            if current[-3]["name"] != "component_curve" or current[-2]["name"] != "sample_diagnostics":
                raise ValidationGraphError("historical PLS-DA output additions changed")
            declaration["output_ports"] = current[:-3] + current[-1:]
        elif len(current) == len(archived) + 1:
            curve = len(current) - (1 if node.operation_id == "model.fitted_pls" else 2)
            if current[curve]["name"] == "component_curve":
                declaration["output_ports"] = current[:curve] + current[curve + 1 :]
        if len(declaration["output_ports"]) != len(archived):
            raise ValidationGraphError("historical component port topology changed")
    encoded = json.dumps(identity, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode(
        "utf-8"
    )
    return {**identity, "topology_digest": hashlib.sha256(encoded).hexdigest()}


_PRE_AUTOMATIC_PLS_CONSUMERS = {
    "classification.plsda": (
        "1775c23851d9ec5231755349dbf04ee2dcade3af8963e2e68e7911657316a236",
        "a87402af5087cf79b58c421a3e936e7eb4521e91df0ff3318fc13eef893615fd",
    ),
    "model.fitted_linear_regression": (
        "e67835fc9e93b0a1b5dcc306ed3cfcbbcae86eb515af3f7b730fe48cc1d79782",
        "2126706c399de312076750bc4d54f33fb1736e88b3eb70df26b36ab38d25dba6",
    ),
    "model.fitted_pcr": (
        "25f5e986f615ae0e787dfecbac7b3a544cd2a68583fc6cb213c60773c9639b9e",
        "a5c5f2391a6d4fe5edb50253b6ddbc28759d4484ab95969e06174c4ed8b25f71",
    ),
    "model.fitted_pls": (
        "2252dec1ff34b651be6480a68a10662470aeaa566bfb9c179eba04f0d87c83e4",
        "404bb89c9299a89b972ca02379148ef4ed3f92b437510cc4ca1fa4d6cad43b7f",
    ),
    "model.fitted_svr": (
        "fe7266dee9a09f27a7be7fae4ecba2c38af9c643d9f1bd71b67b8884cc49ea1d",
        "6fd3f58b2f4a69418498edb4979f9dc45c0685b4f84510f779b281dca5afd8b6",
    ),
}


# Non-convergence became a recorded warning. Reading a record does not run the
# node, so only the implementation source identity differs from this predecessor.
_BASELINE_WARNING_CONSUMER = (
    "baseline.penalized_ls",
    "3572299978c258b77523d201247340fc62dce738c2feff9357583016f37574c1",
    "6d0ba8461fa1aba633e96a9def01514785bff4f68bc6f90091116f3c944ad599",
)


def _baseline_warning_predecessor(catalog: Mapping, current: NodeExecutionContract) -> NodeExecutionContract:
    operation, predecessor, _ = _BASELINE_WARNING_CONSUMER
    if catalog["profile"]["operations"].get(operation) != predecessor:
        raise ValidationGraphError("unknown historical operation/contract identity")
    archived = inspection_predecessor_catalog("61b569f87ff357307444ec60e1f8adbf1f6a3e0e1555408e73d6756f6ed919ed")
    contract = NodeExecutionContract.from_dict(archived["contracts"][operation]["payload"])
    ignored = {"implementation_components", "implementation_digest"}
    if contract.digest != predecessor or {k: v for k, v in contract.payload.items() if k not in ignored} != {
        k: v for k, v in current.payload.items() if k not in ignored
    }:
        raise ValidationGraphError("pre-baseline-warning scientific declarations changed")
    return contract


def _require_source_only_inspection(
    operation: str, contract: NodeExecutionContract, current: NodeExecutionContract
) -> None:
    # These exact readers have the current ports/parameters. Never inherit
    # older classifier-output/schema exceptions or infer a transitive alias.
    triple = (operation, contract.digest, current.digest)
    if triple not in _BASELINE_CV_INSPECTION_CONSUMERS and triple != (
        "classification.plsda",
        "65017fa4efd2c518f7f07dbdd12c332cb472b13ee6b734b69f4c9569aa445b7f",
        "a87402af5087cf79b58c421a3e936e7eb4521e91df0ff3318fc13eef893615fd",
    ):
        raise ValidationGraphError("unqualified source-only inspection consumer")
    ignored = {"implementation_components", "implementation_digest"}
    if {k: v for k, v in contract.payload.items() if k not in ignored} != {
        k: v for k, v in current.payload.items() if k not in ignored
    }:
        raise ValidationGraphError("source-only scientific declarations changed")


# One-operation eligibility expansion changes only source closures. These exact
# previous consumers retain their complete recorded declarations for inspection.
_BASELINE_CV_INSPECTION_CONSUMERS = {
    (
        "classification.plsda",
        "b4910376c363b3564a1fb959b52ab75ca93b7744f5b15d19caa582258ca43f43",
        "a87402af5087cf79b58c421a3e936e7eb4521e91df0ff3318fc13eef893615fd",
    ),
    (
        "diagnostics.plsda_permutation",
        "cefd94b6d587d017f5ec33a99d4443c2ea715d9294d5140e7045aae0ea9a80ec",
        "7b903722a01c8466003fccc48799a41a76c39e4874152a1a83244e0abe86a5c5",
    ),
    (
        "model.fitted_pls",
        "ec228e11a36dfdab98bf14f8bb1ebf829044325f57ae23f3f24016cb2a0994ac",
        "404bb89c9299a89b972ca02379148ef4ed3f92b437510cc4ca1fa4d6cad43b7f",
    ),
    (
        "model.pca",
        "3832e1488a123217d7068bcf33dae7aa982b5665dec00c402cfb034fd11064c4",
        "2bc923bbeb1055b2d795e9846efd6c735bf3f19a6ef2887923583235be481a8e",
    ),
}


def _verified_archived_contract(archived: Mapping, digest: str) -> NodeExecutionContract:
    contract = NodeExecutionContract.from_dict(archived["payload"])
    if contract.digest != archived["digest"] or contract.digest != digest:
        raise ValidationGraphError("unknown historical operation/contract identity")
    return contract


def _reviewed_inspection_reader(operation: str) -> NodeExecutionContract:
    try:
        current = node_registry.get_metadata(operation).resolved_execution_contract()
    except KeyError as exc:
        raise ValidationGraphError("historical operation is not locally recognized") from exc
    if current is None:
        raise ValidationGraphError("historical operation lacks a current structural authority")
    try:
        return previous_board_inspection_reader(current)
    except ValueError as exc:
        raise ValidationGraphError("historical scientific declarations changed") from exc


def _pack_inspection_reader(catalog, operation, contract, current):
    if contract.digest == current.digest:
        return None, True
    registration = pack_retention_inspection_registration(
        catalog["profile"]["profile_digest"], operation, contract.digest, current.digest
    )
    if registration is None or not registration["source_only"]:
        return registration, False
    ignored = {"implementation_components", "implementation_digest"}
    if {k: v for k, v in contract.payload.items() if k not in ignored} != {
        k: v for k, v in current.payload.items() if k not in ignored
    }:
        raise ValidationGraphError("pack-retention scientific declarations changed")
    return registration, True


def _inspection_exceptions(registration, inspected, operation, predates_automatic_pls):
    if registration is not None:
        return registration["component_curve"], registration["classifier_curve"], registration["legacy_application"]
    return (
        inspected and operation == "model.fitted_pls",
        inspected and operation == "classification.plsda" and not predates_automatic_pls,
        inspected and operation == "model.load_apply",
    )


# Last released first-party profile before visible study validation. The
# operation list is fixed: newly admitted transforms cannot enter a saved run.
_PRE_FLAT_PROFILE = "982e48206bfe870fcce38a7edcf67412ddce215e6866886d66116d5880bbe9ea"
_PRE_FLAT_OPERATIONS = {
    "baseline.penalized_ls": "40e337bff939d07cc802827f302e9933b9403786d28914d2117ef84dd8340e85",
    "baseline.rubberband": "bdca87a83ac3e7774ee417666c993ba3cca37de9d9394276caea6f49dbc172ea",
    "classification.knn": "7df6b279185349417a81ed8f20c3b7c78432b9af68970978f13bf5b39537ece4",
    "classification.plsda": "cf95164fb132442073183eefa5ec8487494f90248abec2676a4fa7168f20fe42",
    "classification.simca": "ab489af8b627c076387254ee39e9a6c1d5657522712452b0f60ada486eccf6dd",
    "diagnostics.classification_evaluator": "38d89772f68ee55e8bd7fac80409dfde71da853312c403140bd97b06d917b763",
    "diagnostics.regression_evaluator": "651ddbad13589b0a638ce1f5cf08eb794e4709562a1f19600a5018c7db2ac997",
    "model.fitted_linear_regression": "5f9070de8c50b67314a999ef4b6a4957b1b5e5a05a1e16e19fd14ed6f2cea6c1",
    "model.fitted_pcr": "1c1fd61046e7a42e89afd727dae997f0a317933066d974882c4e4be104ba13a9",
    "model.fitted_pls": "f7de0d7e212f649347e7f877442c88d18e6c62aa40c538b3d7642ba6ccdbd936",
    "model.fitted_svr": "0a8b05aa349138a0243f5264860464dc531251439bf0f7b99e7962f4121e722b",
    "preprocess.clip_floor": "75832d11cd120299c50a0553241e39132289c4a09346824522fede6f2ff06aea",
    "preprocess.clip_range": "a74cd2ff4d7ab8f43c90588f2802710f445ecf00fd7f4776a85c7ed647d02c36",
    "preprocess.cosmic_ray": "3003bc68d096561c9022f555996802798f1f93401385f0423237e99f45f03ce6",
    "preprocess.derivative": "e3e9d71c64902dc6d3d17819f4c9654166b43a7d929fcd5caf68fe926be8378e",
    "preprocess.emsc": "e5a4e6a14122d91c444f1273901c999bd615557d234173ac7fe56a43ee1b553c",
    "preprocess.msc": "b1156d24444c3694d6d7e06c4074adc8c839b2c30751d94438d86f3c20f65bb2",
    "preprocess.normalize": "40407a67583bd544495ba4b3e5677cfe531e9f6eb435fe1dbc6e5d3cec23c0ef",
    "preprocess.osc": "c1cd62acc3932921d2572d732a05b7bef736d5b61f5b4aec08f4b3cdcc38168f",
    "preprocess.resample_grid": "f85f052e29749d88a17a8a72ee99627fcf02fd1f64b242b758e9a47bd369c512",
    "preprocess.scale": "e7c92ad00d9092e2ff90155f73f76f3cfc1ed387e387fae9bd827d036456c2cd",
    "preprocess.smooth": "80f8fa3babc2320c026c68f6505dde50f40a4dfb6937c175c0c6cce6d9abec7e",
    "selection.band_area": "552c3b07e9d20b58367515966047579e4319f4312dde4e2722df1c488468e77e",
    "selection.variable_select": "eec66e37c197c372c9e6eaf9ad014aefa99e5c9f24c323be83f3ef9a94535c1e",
}

_PRE_STUDY_PROFILE = "86d372f0f95bc125aa149fc8c8803c69531327ef3a99bce92c244f860518a4de"
_PRE_STUDY_OPERATIONS = {
    "baseline.penalized_ls": "40e337bff939d07cc802827f302e9933b9403786d28914d2117ef84dd8340e85",
    "baseline.rubberband": "bdca87a83ac3e7774ee417666c993ba3cca37de9d9394276caea6f49dbc172ea",
    "classification.knn": "7df6b279185349417a81ed8f20c3b7c78432b9af68970978f13bf5b39537ece4",
    "classification.plsda": "cf95164fb132442073183eefa5ec8487494f90248abec2676a4fa7168f20fe42",
    "classification.simca": "ab489af8b627c076387254ee39e9a6c1d5657522712452b0f60ada486eccf6dd",
    "diagnostics.classification_evaluator": "38d89772f68ee55e8bd7fac80409dfde71da853312c403140bd97b06d917b763",
    "diagnostics.regression_evaluator": "a526994171d397bf1c261b4f5b0f0838485c87f72d43f72acd4ccd71be5e7e92",
    "model.fitted_linear_regression": "5f9070de8c50b67314a999ef4b6a4957b1b5e5a05a1e16e19fd14ed6f2cea6c1",
    "model.fitted_pcr": "1c1fd61046e7a42e89afd727dae997f0a317933066d974882c4e4be104ba13a9",
    "model.fitted_pls": "f7de0d7e212f649347e7f877442c88d18e6c62aa40c538b3d7642ba6ccdbd936",
    "model.fitted_svr": "0a8b05aa349138a0243f5264860464dc531251439bf0f7b99e7962f4121e722b",
    "preprocess.clip_floor": "75832d11cd120299c50a0553241e39132289c4a09346824522fede6f2ff06aea",
    "preprocess.clip_range": "a74cd2ff4d7ab8f43c90588f2802710f445ecf00fd7f4776a85c7ed647d02c36",
    "preprocess.cosmic_ray": "3003bc68d096561c9022f555996802798f1f93401385f0423237e99f45f03ce6",
    "preprocess.derivative": "b507355d8f1079e2c55155116de15f369274c1e20ff64ee1a9f88743d248c13f",
    "preprocess.emsc": "e5a4e6a14122d91c444f1273901c999bd615557d234173ac7fe56a43ee1b553c",
    "preprocess.msc": "47580ca01a62155e47d7e384500a0ab2356610f4604aae1740d047d5ef35f1b7",
    "preprocess.normalize": "40407a67583bd544495ba4b3e5677cfe531e9f6eb435fe1dbc6e5d3cec23c0ef",
    "preprocess.osc": "c1cd62acc3932921d2572d732a05b7bef736d5b61f5b4aec08f4b3cdcc38168f",
    "preprocess.scale": "e7c92ad00d9092e2ff90155f73f76f3cfc1ed387e387fae9bd827d036456c2cd",
    "preprocess.smooth": "80f8fa3babc2320c026c68f6505dde50f40a4dfb6937c175c0c6cce6d9abec7e",
    "selection.variable_select": "eec66e37c197c372c9e6eaf9ad014aefa99e5c9f24c323be83f3ef9a94535c1e",
}


def _pre_flat_contract(operation: str, digest: str) -> NodeExecutionContract:
    if _PRE_FLAT_OPERATIONS.get(operation) != digest:
        raise ValidationGraphError("unknown historical operation/contract identity")
    current = node_registry.get_metadata(operation).resolved_execution_contract()
    if current is not None and operation in ("model.fitted_pls", "classification.plsda"):
        current = _numerical_inspection_reader(current)
    if current is None or current.digest != digest:
        raise ValidationGraphError("historical autoscaling contract changed")
    return current


def _pre_study_contract(operation: str, digest: str) -> NodeExecutionContract:
    if _PRE_STUDY_OPERATIONS.get(operation) != digest:
        raise ValidationGraphError("unknown historical operation/contract identity")
    current = node_registry.get_metadata(operation).resolved_execution_contract()
    if current is None:
        raise ValidationGraphError("missing historical study consumer")
    if operation in ("model.fitted_pls", "classification.plsda"):
        current = _numerical_inspection_reader(current)
    inspected = _study_inspection_reader(current)
    if inspected.digest != digest:
        raise ValidationGraphError("historical study consumer identity changed")
    return inspected


def require_historical_parameters(operation: str, parameters: Mapping) -> None:
    """Reject study-only settings under every older contract, even on a rehashed graph."""
    if (
        (operation == "diagnostics.regression_evaluator" and set(parameters) - {"target_names"})
        or (operation == "preprocess.msc" and parameters.get("reference_method") == "publisher")
        or (operation == "preprocess.derivative" and parameters.get("method") == "savitzky_golay_channel")
    ):
        raise ValidationGraphError("historical graph contains post-profile study controls")


class HistoricalReconstructionContext:
    """One packaged predecessor authority; callers cannot supply contracts."""

    def __init__(self, profile_digest: str | None = None):
        if profile_digest == _PRE_FLAT_PROFILE:
            self._catalog = {
                "profile": {
                    "profile_id": "first_party_pls",
                    "profile_version": "11",
                    "profile_digest": profile_digest,
                    "operations": dict(_PRE_FLAT_OPERATIONS),
                }
            }
        elif profile_digest == _PRE_STUDY_PROFILE:
            self._catalog = {
                "profile": {
                    "profile_id": "first_party_pls",
                    "profile_version": "10",
                    "profile_digest": _PRE_STUDY_PROFILE,
                    "operations": dict(_PRE_STUDY_OPERATIONS),
                }
            }
        else:
            self._catalog = inspection_predecessor_catalog(profile_digest)

    @property
    def predates_pack_retention(self) -> bool:
        return (
            self._catalog["profile"]["profile_digest"]
            == "a66a3b73b19b1e864df07a5e1622b8f8c9fa75b65a36b83ee2b7c3b84da680cf"
        )

    @property
    def predates_baseline_cv(self) -> bool:
        return (
            self._catalog["profile"]["profile_digest"]
            == "4e75fd88112e9b46d8adbcf860dcc9598b994b48f9d36716651a9ede139cfd68"
        )

    @property
    def predates_plsda_diagnostic_identity(self) -> bool:
        return (
            self._catalog["profile"]["profile_digest"]
            == "d82af6a5a5b9922b1c57531d3ce9d121ad6e7c6f80ee3dc6bb24119f6b2f24c9"
        )

    @property
    def predates_baseline_warning(self) -> bool:
        return (
            self._catalog["profile"]["profile_digest"]
            == "61b569f87ff357307444ec60e1f8adbf1f6a3e0e1555408e73d6756f6ed919ed"
        )

    @property
    def predates_automatic_pls(self) -> bool:
        return (
            self._catalog["profile"]["profile_digest"]
            == "eec02d6f13ac5b5fa1af45dfea754b0c054faf1c92d75cf9af88ec74ac066cdb"
        )

    @property
    def predates_preprocessing_expansion(self) -> bool:
        return (
            self._catalog["profile"]["profile_digest"]
            == "a90673771ee6f54d95591e8eb9cd56470dca68dae5a319a58936552d77a96140"
        )

    @property
    def predates_grouped_cv(self) -> bool:
        return (
            self._catalog["profile"]["profile_digest"]
            == "af74c1883601c4db7943953a864eb319794e19cebf5b303ef3f67ac858714336"
        )

    @property
    def includes_study_controls(self) -> bool:
        return self._catalog["profile"]["profile_digest"] == _PRE_FLAT_PROFILE

    def added_pls_parameters(self) -> set[str]:
        if (
            self.includes_study_controls
            or self._catalog["profile"]["profile_digest"] == _PRE_STUDY_PROFILE
            or self.predates_pack_retention
            or self.predates_baseline_cv
            or self.predates_baseline_warning
            or self.predates_plsda_diagnostic_identity
            or self.predates_preprocessing_expansion
            or self.predates_grouped_cv
        ):
            return set()
        if self.predates_automatic_pls:
            return {"component_fit_mode"}
        return {"component_selection_rule", "component_curve_max", "component_cv_folds", "component_fit_mode"}

    def require_historical_graph(self, graph: ValidationGraph) -> None:
        """Do not let an unchanged live reference escape a historical reader.

        Even a graph whose individual contracts have not changed must have
        been reconstructed in this context before a reader can retain it.
        """
        if type(graph) is not HistoricalValidationGraph:
            raise ValidationGraphError("historical reconstruction requires an explicitly historical graph")
        self.graph(graph.as_dict())

    def reconstruct(self, nodes: Iterable[WorkflowNode], edges: Iterable[WorkflowEdge]) -> HistoricalValidationGraph:
        """Reconstruct historical declarations without issuing execution authority.

        Used by deterministic record readers to independently rebuild recipes.
        Their outer record comparison must still verify the original identities.
        """

        current = admit_validation_graph(nodes, edges, require_live_runtime=False)
        wire = current.as_dict()
        membership = self._catalog["profile"]["operations"]
        for node in wire["nodes"]:
            if node["operation_id"] not in membership:
                raise ValidationGraphError("historical recipe uses an unrecognized operation")
            if node["operation_id"] == "model.fitted_pls":
                metadata = node_registry.get_metadata(node["operation_id"])
                if membership[node["operation_id"]] != metadata.resolved_execution_contract().digest:
                    # Current admission fills these new defaults even when a
                    # historical recipe never mentioned them. Remove only
                    # exact defaults before rebuilding the archived identity;
                    # graph() re-admits them into a detached projection.
                    additions = self.added_pls_parameters()
                    defaults = {p.name: p.default for p in metadata.parameters if p.name in additions}
                    parameters = node["parameters"]
                    if {key: parameters.get(key) for key in additions} != defaults:
                        raise ValidationGraphError("historical PLS recipe contains changed component controls")
                    for key in additions:
                        parameters.pop(key)
            if node["operation_id"] == "model.load_apply" and not self.predates_pack_retention:
                parameters = node["parameters"]
                if parameters.pop("acknowledge_legacy_input_uncertainty", None) is not False:
                    raise ValidationGraphError("historical application cannot acknowledge a legacy model")
            node["contract_digest"] = membership[node["operation_id"]]
        wire["graph_digest"] = validation_graph_identity_digest({k: v for k, v in wire.items() if k != "graph_digest"})
        return self.graph(wire)

    def _archived_contract(self, operation: str, digest: str) -> dict | None:
        catalog = self._catalog
        archived = catalog["contracts"].get(operation) or catalog.get("profile_contracts", {}).get(operation)
        if (
            archived is None
            and catalog["profile"]["operations"].get(operation) == digest
            and any(op == operation and previous == digest for op, previous, _ in _BASELINE_CV_INSPECTION_CONSUMERS)
        ):
            # Some earlier profiles recorded this exact contract digest without
            # repeating its payload. The new frozen catalog supplies only those
            # identical bytes; never infer an unknown intermediate identity.
            baseline_cv = inspection_predecessor_catalog(
                "4e75fd88112e9b46d8adbcf860dcc9598b994b48f9d36716651a9ede139cfd68"
            )
            candidate = baseline_cv["contracts"].get(operation)
            if candidate is not None and candidate["digest"] == digest:
                archived = candidate
        if (
            archived is None
            and not self.predates_plsda_diagnostic_identity
            and catalog["profile"]["operations"].get(operation) == digest
        ):
            # Reuse an already integrity-pinned payload; do not mint another
            # historical catalog just because this profile omitted its bytes.
            staging = inspection_predecessor_catalog("9f37d08a914c3e276859c0ba10b5d2187d5d5ba4ff85f6d00b35cba23e7369f4")
            candidate = staging["contracts"].get(operation) or staging.get("profile_contracts", {}).get(operation)
            if candidate is not None and candidate["digest"] == digest:
                archived = candidate
        if archived is None and catalog["profile"]["operations"].get(operation) == digest:
            frozen = inspection_predecessor_catalog("a66a3b73b19b1e864df07a5e1622b8f8c9fa75b65a36b83ee2b7c3b84da680cf")
            candidate = frozen["contracts"].get(operation)
            if candidate is not None and candidate["digest"] == digest:
                verified = NodeExecutionContract.from_dict(candidate["payload"])
                if verified.digest != digest:
                    raise ValidationGraphError("pre-pack historical payload identity mismatch")
                archived = candidate
        return archived

    def contract(self, operation: str, digest: str) -> NodeExecutionContract:
        catalog = self._catalog
        if self.includes_study_controls:
            return _pre_flat_contract(operation, digest)
        if catalog["profile"]["profile_digest"] == _PRE_STUDY_PROFILE:
            return _pre_study_contract(operation, digest)
        current = _reviewed_inspection_reader(operation)
        if (operation, digest, current.digest) == _BASELINE_WARNING_CONSUMER:
            return _baseline_warning_predecessor(catalog, current)
        archived = self._archived_contract(operation, digest)
        if archived is None:
            if catalog["profile"]["operations"].get(operation) != digest or current.digest != digest:
                raise ValidationGraphError("unknown historical operation/contract identity")
            return current
        contract = _verified_archived_contract(archived, digest)
        pack_reader, source_only = _pack_inspection_reader(catalog, operation, contract, current)
        if source_only:
            return contract
        if (
            self.predates_plsda_diagnostic_identity
            or (operation, contract.digest, current.digest) in _BASELINE_CV_INSPECTION_CONSUMERS
        ):
            _require_source_only_inspection(operation, contract, current)
            return contract
        if self.predates_preprocessing_expansion or self.predates_grouped_cv:
            reviewed = {
                "model.fitted_pls": (
                    "806989d7315252bbcf7130ede99ed641d4288b4e1c0ea573633875e868e21963",
                    "404bb89c9299a89b972ca02379148ef4ed3f92b437510cc4ca1fa4d6cad43b7f",
                ),
                "classification.plsda": (
                    (
                        "1775c23851d9ec5231755349dbf04ee2dcade3af8963e2e68e7911657316a236"
                        if self.predates_grouped_cv
                        else "ff671687b815e9647e7b1b0ead2edab5839422196dcdb150ae1de798b9cd6824"
                    ),
                    "a87402af5087cf79b58c421a3e936e7eb4521e91df0ff3318fc13eef893615fd",
                ),
            }
            if current.digest != digest and reviewed.get(operation) != (digest, current.digest):
                raise ValidationGraphError("unqualified pre-preprocessing inspection consumer")
            ignored = {"implementation_components", "implementation_digest"}
            if {k: v for k, v in contract.payload.items() if k not in ignored} != {
                k: v for k, v in current.payload.items() if k not in ignored
            }:
                raise ValidationGraphError("pre-preprocessing scientific declarations changed")
            return contract
        inspected = (_PRE_AUTOMATIC_PLS_CONSUMERS if self.predates_automatic_pls else _INSPECTION_CONSUMERS).get(
            operation
        )
        previous_consumer = catalog["current_contracts"].get(operation, digest)
        inspected_consumer = inspected == (previous_consumer, current.digest)
        component_curve_consumer, classifier_curve_consumer, legacy_application_consumer = _inspection_exceptions(
            pack_reader, inspected_consumer, operation, self.predates_automatic_pls
        )
        if current.digest != previous_consumer and not inspected_consumer and pack_reader is None:
            raise ValidationGraphError("current implementation is not qualified for historical reconstruction")
        # A parameter-schema digest alone is not a schema. Reusing the current
        # admission requires the exact reviewed consumer and unchanged complete
        # declarations, not just matching serializer names or operation IDs.
        non_semantic = {"implementation_components", "implementation_digest"}
        # Exact, integrity-pinned registrations preserve read-only old profiles
        # across classifier state-schema upgrades. They never admit old state
        # for application or permit re-executing a historical graph.
        read_only_changes = set(archived.get("read_only_declaration_changes", ()))
        if not read_only_changes <= {"implementation_version", "fitted_state_serializer", "runtime_requirements"}:
            raise ValidationGraphError("unsupported historical declaration registration")
        non_semantic.update(read_only_changes)
        if component_curve_consumer:
            # This exact consumer only adds optional tuning controls and one
            # retained output. Verify the old declarations still project to
            # the archived bytes before using current structural admission.
            expected_old_runtime = (
                tuple(current.payload["runtime_requirements"])
                if self.predates_automatic_pls
                else ({"distribution": "numpy", "version": "1.26.4"},)
            )
            if tuple(contract.payload["runtime_requirements"]) != expected_old_runtime or tuple(
                current.payload["runtime_requirements"]
            ) != (
                {"distribution": "numpy", "version": "1.26.4"},
                {"distribution": "scipy", "version": "1.17.1"},
            ):
                raise ValidationGraphError("historical PLS runtime requirements changed")
            # Inspection projects only the historical manual mode. The exact
            # consumer may fit automatically for new graphs, never old records.
            if (contract.payload["implementation_version"], current.payload["implementation_version"]) != (
                "9.0.0",
                "10.0.0",
            ):
                raise ValidationGraphError("historical PLS implementation declarations changed")
            if (contract.payload["group_access"], current.payload["group_access"]) != ("none", "fit_only"):
                raise ValidationGraphError("historical PLS group authority changed")
            non_semantic.update({"implementation_version", "group_access"})
            metadata = node_registry.get_metadata(operation)
            mode = next((p for p in metadata.parameters if p.name == "component_fit_mode"), None)
            if (
                mode is None
                or mode.default != "manual"
                or mode.options
                != [
                    {"label": "Manual", "value": "manual"},
                    {"label": "Automatic · one-standard-error", "value": "one_standard_error"},
                ]
            ):
                raise ValidationGraphError("historical PLS manual default changed")
            additions = self.added_pls_parameters()
            if {parameter.name for parameter in metadata.parameters if parameter.name in additions} != additions:
                raise ValidationGraphError("historical PLS component controls changed")
            old_metadata = replace(
                metadata,
                parameters=[
                    replace(p, visible_when=None) if p.name == "n_components" else p
                    for p in metadata.parameters
                    if p.name not in additions
                ],
            )
            if _canonical_digest(_parameter_schema(old_metadata)) != contract.payload["parameter_schema_digest"]:
                raise ValidationGraphError("historical PLS parameter schema changed")
            old_outputs = contract.payload["semantic_outputs"]
            new_outputs = current.payload["semantic_outputs"]
            if self.predates_automatic_pls:
                if tuple(new_outputs) != tuple(old_outputs):
                    raise ValidationGraphError("historical PLS output ports changed")
            elif len(new_outputs) != len(old_outputs) + 1 or tuple(new_outputs[:-1]) != tuple(old_outputs):
                raise ValidationGraphError("historical PLS output ports changed")
            if (
                new_outputs[-1]["name"] != "component_curve"
                or new_outputs[-1]["type_ref"] != "spectrasherpa://types/ValidationResult/1.0"
            ):
                raise ValidationGraphError("historical PLS component output changed")
            non_semantic.update({"parameter_schema_digest", "semantic_outputs"})
        if classifier_curve_consumer:
            old_outputs = contract.payload["semantic_outputs"]
            new_outputs = current.payload["semantic_outputs"]
            if (
                len(new_outputs) != len(old_outputs) + 2
                or tuple(new_outputs[:-3]) != tuple(old_outputs[:-1])
                or new_outputs[-1] != old_outputs[-1]
                or new_outputs[-3]["name"] != "component_curve"
                or new_outputs[-3]["type_ref"] != "spectrasherpa://types/ValidationResult/1.0"
                or new_outputs[-2]["name"] != "sample_diagnostics"
                or new_outputs[-2]["type_ref"] != "spectrasherpa://types/PLSDASampleDiagnostics/1.0"
            ):
                raise ValidationGraphError("historical PLS-DA component output changed")
            non_semantic.add("semantic_outputs")
        if legacy_application_consumer:
            metadata = node_registry.get_metadata(operation)
            addition = "acknowledge_legacy_input_uncertainty"
            matching = [parameter for parameter in metadata.parameters if parameter.name == addition]
            if len(matching) != 1 or matching[0].default is not False or matching[0].param_type != "boolean":
                raise ValidationGraphError("historical application acknowledgement declaration changed")
            old_metadata = replace(metadata, parameters=[p for p in metadata.parameters if p.name != addition])
            if _canonical_digest(_parameter_schema(old_metadata)) != contract.payload["parameter_schema_digest"]:
                raise ValidationGraphError("historical application parameter schema changed")
            non_semantic.add("parameter_schema_digest")
        before = {k: v for k, v in contract.payload.items() if k not in non_semantic}
        after = {k: v for k, v in current.payload.items() if k not in non_semantic}
        if before != after:
            raise ValidationGraphError("historical scientific declarations differ from current admission")
        return contract

    def profile(self) -> ManagedOptimizationProfile:
        record = self._catalog["profile"]
        contracts = tuple(self.contract(op, digest) for op, digest in sorted(record["operations"].items()))
        profile = ManagedOptimizationProfile(record["profile_id"], record["profile_version"], contracts)
        if profile.digest != record["profile_digest"]:
            raise ValidationGraphError("historical managed profile identity mismatch")
        return profile

    def require_profile(self, identity: Mapping[str, object]) -> ManagedOptimizationProfile:
        profile = self.profile()
        if dict(identity) != {
            "profile_id": profile.profile_id,
            "profile_version": profile.profile_version,
            "profile_digest": profile.digest,
        }:
            raise ValidationGraphError("unknown historical managed profile")
        return profile

    def graph(self, payload: Mapping[str, object]) -> HistoricalValidationGraph:
        """Preserve historical bytes after shared, non-executing admission.

        A detached current projection proves topology and closed parameters.
        It is discarded; the returned graph retains the archived contracts and
        must reproduce the caller's original graph digest exactly.
        """

        if not isinstance(payload, Mapping) or set(payload) != {"schema_version", "nodes", "edges", "graph_digest"}:
            raise ValidationGraphError("historical validation graph fields are closed")
        raw_nodes = payload["nodes"]
        if not isinstance(raw_nodes, list):
            raise ValidationGraphError("historical validation graph nodes must be an array")
        projection = deepcopy(dict(payload))
        contracts = {}
        historical_parameters = {}
        membership = self._catalog["profile"]["operations"]
        for raw, projected in zip(raw_nodes, projection["nodes"], strict=True):
            if not isinstance(raw, Mapping) or set(raw) != {"node_id", "operation_id", "parameters", "contract_digest"}:
                raise ValidationGraphError("historical validation graph node fields are closed")
            operation, digest, node_id = raw["operation_id"], raw["contract_digest"], raw["node_id"]
            if not all(isinstance(value, str) for value in (operation, digest, node_id)):
                raise ValidationGraphError("historical validation graph node identities must be text")
            if membership.get(operation) != digest:
                raise ValidationGraphError("historical graph mixes unsupported profile identities")
            if not isinstance(raw["parameters"], Mapping):
                raise ValidationGraphError("historical parameters must be an object")
            if not self.includes_study_controls:
                require_historical_parameters(operation, raw["parameters"])
            contracts[node_id] = self.contract(operation, digest)
            if (
                operation == "model.fitted_pls"
                and contracts[node_id].digest
                != node_registry.get_metadata(operation).resolved_execution_contract().digest
            ):
                additions = self.added_pls_parameters()
                parameters = raw["parameters"]
                if not isinstance(parameters, Mapping) or additions.intersection(parameters):
                    raise ValidationGraphError("historical PLS graph contains post-profile controls")
                historical_parameters[node_id] = dict(parameters)
                defaults = {
                    parameter.name: parameter.default
                    for parameter in node_registry.get_metadata(operation).parameters
                    if parameter.name in additions
                }
                projected["parameters"] = {**parameters, **defaults}
            if (
                operation == "model.load_apply"
                and not self.predates_pack_retention
                and contracts[node_id].digest
                != node_registry.get_metadata(operation).resolved_execution_contract().digest
            ):
                parameters = raw["parameters"]
                addition = "acknowledge_legacy_input_uncertainty"
                if not isinstance(parameters, Mapping) or addition in parameters:
                    raise ValidationGraphError("historical application contains post-profile acknowledgement")
                historical_parameters[node_id] = dict(parameters)
                projected["parameters"] = {**parameters, addition: False}
            projected["contract_digest"] = node_registry.get_metadata(operation).resolved_execution_contract().digest
        # Use the graph's existing canonical identity function, not a second
        # digest algorithm. Normal wire admission then checks every field.
        unsigned = {k: v for k, v in projection.items() if k != "graph_digest"}
        projection["graph_digest"] = validation_graph_identity_digest(unsigned)
        admitted = validation_graph_from_dict(projection, require_live_runtime=False)
        restored_nodes = []
        for node in admitted.nodes:
            if node.node_id in historical_parameters:
                old = historical_parameters[node.node_id]
                current = dict(node.parameters)
                additions = (
                    {"acknowledge_legacy_input_uncertainty"}
                    if node.operation_id == "model.load_apply"
                    else self.added_pls_parameters()
                )
                metadata = node_registry.get_metadata(node.operation_id)
                defaults = {
                    parameter.name: parameter.default
                    for parameter in metadata.parameters
                    if parameter.name in additions
                }
                if {key: current.pop(key, None) for key in additions} != defaults or current != old:
                    raise ValidationGraphError("historical PLS parameters changed during current admission")
                node = replace(
                    node,
                    parameters_json=json.dumps(
                        old, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
                    ),
                )
            restored_nodes.append(replace(node, contract=contracts[node.node_id]))
        historical = object.__new__(HistoricalValidationGraph)
        object.__setattr__(historical, "nodes", tuple(restored_nodes))
        object.__setattr__(historical, "edges", admitted.edges)
        if historical.as_dict() != dict(payload):
            raise ValidationGraphError("historical validation graph does not reproduce its recorded identity")
        return historical
