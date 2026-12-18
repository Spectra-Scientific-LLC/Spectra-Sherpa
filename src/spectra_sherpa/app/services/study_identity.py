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
    dataset_version: str = Field(pattern=r"^[0-9.-]{1,32}$")
    source_sha256: Digest
    source_node_id: Literal["data_1"]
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


def confirmed_binding(definition, fruit, reproduction):
    binding = _parse_binding(definition)
    if binding is None or (fruit is None) == (reproduction is None):
        return None
    receipt = fruit if fruit is not None else reproduction
    if not isinstance(receipt, dict) or (
        receipt.get("claim_id") != binding.claim_id or receipt.get("claim_revision") != binding.claim_revision
    ):
        return None
    if reproduction is not None:
        components = receipt.get("components")
        source = receipt.get("source")
        if (
            receipt.get("status") not in ("Reproduced", "Partly reproduced")
            or not isinstance(components, list)
            or len(components) != 10
            or not isinstance(source, dict)
            or source.get("sha256") != binding.source_sha256
        ):
            return None
    elif receipt.get("source_sha256") != binding.source_sha256:
        return None
    return binding


def retained_binding(run, definition, fruit, reproduction):
    """Reuse the validated results projections so a failed receipt read cannot expose a study."""
    if (
        not isinstance(definition, dict)
        or not run.integrity_hash
        or definition.get("integrity_hash") != run.integrity_hash
    ):
        return None
    if reproduction is None:
        return confirmed_binding(definition, fruit, None)
    binding = _parse_binding(definition)
    if (
        binding is None
        or fruit is not None
        or reproduction.status == "Unverified"
        or reproduction.expected.claim_id != binding.claim_id
        or reproduction.expected.revision != binding.claim_revision
    ):
        return None
    return binding
