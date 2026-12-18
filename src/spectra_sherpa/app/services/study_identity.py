"""Historical identity of a bound study. Scientific verdicts belong to the comparison readers."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

Identifier = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{0,99}$")]
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class StudyBinding(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    schema_version: Literal["spectrasherpa-study/1"] = "spectrasherpa-study/1"
    template_id: Identifier
    template_revision: int = Field(gt=0)
    template_sha256: Digest
    dataset_id: Identifier
    dataset_version: str = Field(pattern=r"^([0-9.-]{1,32}|[a-f0-9]{40})$")
    source_sha256: Digest
    source_node_id: Literal["data_1", "evaluation"]
    claim_id: Identifier
    claim_revision: int = Field(gt=0)


def launch_identity(template, revision, dataset_id):
    from spectra_sherpa.app.lib.local_example_pack import expected_reproduction_datasets
    from spectra_sherpa.app.services.template_identity import template_digest

    matches = [
        claim
        for dataset in expected_reproduction_datasets(bundled=True)
        if dataset["dataset_id"] == dataset_id
        for claim in dataset.get("claims", [])
        if claim["template"]["id"] == template.slug and str(claim["template"]["revision"]) == revision
    ]
    if len(matches) != 1:
        return None
    claim = matches[0]
    source = claim["source"]
    return (
        StudyBinding(
            template_id=template.slug,
            template_revision=claim["template"]["revision"],
            template_sha256=template_digest(template.slug, template.template_data),
            dataset_id=dataset_id,
            dataset_version=source["version"],
            source_sha256=source["sha256"],
            source_node_id="data_1",
            claim_id=claim["id"],
            claim_revision=claim["revision"],
        ),
        source["bundled_file"],
    )


def _parse_binding(definition):
    """Never infer identity from a title or consult today's catalog on a historical read."""
    if not isinstance(definition, dict) or definition.get("variant_origin"):
        return None
    raw = definition.get("study_binding")
    if not isinstance(raw, dict) or "schema_version" not in raw:
        return None
    try:
        return StudyBinding.model_validate(raw)
    except ValidationError:
        return None


def anton_launch_identity(template, revision):
    from spectra_sherpa.app.lib.anton_publisher_replay import checked_study_reference
    from spectra_sherpa.app.services.template_identity import template_digest

    reference = checked_study_reference(check_bytes=True)
    data = template.template_data
    if (
        template.slug != reference["template_id"]
        or revision != str(reference["template_revision"])
        or data["publication"]["dataset_id"] != reference["dataset_id"]
        or data["nodes"][0]["node_id"] != reference["source_node_id"]
        or data["nodes"][0].get("parameters")
        or data.get("edges")
    ):
        raise ValueError("Anton 532 requires the original publisher replay template")
    return StudyBinding(**reference, template_sha256=template_digest(template.slug, data))


def confirmed_anton_binding(definition, output):
    """Check the retained reference without consulting the mounted example pack."""
    from spectra_sherpa.app.lib.anton_publisher_replay import verified_study_output

    binding = _parse_binding(definition)
    if binding is None or not isinstance(output, dict):
        return None
    reference = verified_study_output(output)
    if binding.model_dump(exclude={"template_sha256", "schema_version"}) != reference:
        return None
    return binding


def confirmed_binding(definition, fruit, reproduction, *, outputs=None):
    binding = _parse_binding(definition)
    if binding is not None and binding.source_node_id == "evaluation":
        if fruit is not None or reproduction is not None or outputs is None:
            return None
        ports = outputs.get(binding.source_node_id)
        return confirmed_anton_binding(definition, ports.get("default")) if isinstance(ports, dict) else None
    if binding is None or (fruit is None) == (reproduction is None):
        return None
    receipt = fruit if fruit is not None else reproduction
    if not isinstance(receipt, dict) or (
        receipt.get("claim_id") != binding.claim_id
        or type(receipt.get("claim_revision")) is not int
        or receipt["claim_revision"] != binding.claim_revision
    ):
        return None
    if reproduction is not None:
        from spectra_sherpa.app.services.reproduction_evidence import oland_graph_issue
        from spectra_sherpa.app.services.saved_model_overview import verified_run_definition

        # A valid historical comparison alone cannot identify the graph that produced it.
        try:
            if (
                type(receipt.get("schema_version")) is not int
                or receipt["schema_version"] != 1
                or verified_run_definition(definition, definition.get("integrity_hash")) is None
                or oland_graph_issue(definition, receipt) is not None
            ):
                return None
        except (AttributeError, KeyError, TypeError, ValueError):
            return None
        components = receipt.get("components")
        source = receipt.get("source")
        template = receipt.get("template")
        if (
            receipt.get("status") not in ("Reproduced", "Partly reproduced")
            or not isinstance(components, list)
            or len(components) != 10
            or not isinstance(source, dict)
            or source.get("sha256") != binding.source_sha256
            or source.get("version") != binding.dataset_version
            or not isinstance(template, dict)
            or template.get("id") != binding.template_id
            or type(template.get("revision")) is not int
            or template["revision"] != binding.template_revision
        ):
            return None
    elif receipt.get("source_sha256") != binding.source_sha256:
        return None
    return binding


def retained_binding(run, definition, fruit, reproduction, *, checked_report=None, study_metrics=()):
    """Reuse the validated results projections so a failed receipt read cannot expose a study."""
    if (
        not isinstance(definition, dict)
        or not run.integrity_hash
        or definition.get("integrity_hash") != run.integrity_hash
    ):
        return None
    binding = _parse_binding(definition)
    if binding is not None and binding.source_node_id == "evaluation":
        # The bounded projection verifies all fold receipts and their study reference.
        targets = {
            row["target"]
            for row in study_metrics
            if row["node_id"] == binding.source_node_id and row["metric"] == "Pooled out-of-fold R²"
        }
        if fruit is not None or reproduction is not None or len(targets) != 3:
            return None
        return binding
    if reproduction is not None and (checked_report is None or reproduction.status == "Unverified"):
        return None
    return confirmed_binding(definition, fruit, checked_report)
