"""Canonical scientific identity of a run, independent of its start channel."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from contextvars import ContextVar
from typing import TYPE_CHECKING, Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from spectra_sherpa.app.services.dag.proposal_contract import content_digest

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from spectra_sherpa.app.models.execution_run import ExecutionRun, ExecutionRunSnapshot
    from spectra_sherpa.app.services.saved_execution_admission import SavedExecutionSnapshot
    from spectra_sherpa.core.captured_model_artifacts import CapturedModelArtifacts

Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
# Where a run was started. "mcp" and "scheduler" are set only by server-side
# dispatchers and can be relied on. "ui" is reported by the caller through the
# X-Spectra-Run-Channel header: it is a provenance hint, not proof that a run
# came from the Workbench, and nothing may grant or refuse authority on it.
RunStartChannel = Literal["ui", "api", "mcp", "scheduler"]
UncapturedInput = Literal["live_input", "model_artifact"]


# Set by request authentication. A request authenticated with an API key is a
# programmatic client, so it cannot label its run as a Workbench run.
_api_key_request: ContextVar[bool] = ContextVar("spectra_api_key_request", default=False)


def mark_api_key_request(value: bool) -> None:
    _api_key_request.set(value)


def http_run_start_channel(value: str | None) -> RunStartChannel:
    """Workbench or API provenance hint for an HTTP run.

    ``mcp`` and ``scheduler`` are set only by server-side dispatchers and can
    never be claimed by a header. ``ui`` is refused for API-key requests, but
    any other authenticated client can still send the header, so ``ui`` is
    caller-reported provenance, not attestation.
    """
    return "ui" if value == "ui" and not _api_key_request.get() else "api"


class ExecutionInputIdentity(BaseModel):
    """An exact authority identified by a canonical digest."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1, max_length=256)
    digest: Digest


class ExecutionSnapshot(BaseModel):
    """Immutable scientific identity retained alongside the actual execution."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["spectrasherpa-execution-snapshot/1"] = "spectrasherpa-execution-snapshot/1"
    actor_id: int = Field(gt=0)
    project_id: int | None = Field(gt=0)
    workflow_id: int | None = Field(gt=0)
    workflow_version_id: int | None = Field(gt=0)
    definition_digest: Digest
    parameters_digest: Digest
    selection_revisions_digest: Digest
    review_provenance_digest: Digest
    input_identities: tuple[ExecutionInputIdentity, ...]
    uncaptured_inputs: tuple[UncapturedInput, ...] = ()

    def canonical_payload(self) -> dict[str, Any]:
        # Receipts with complete capture keep their existing wire identity.
        exclude = {"uncaptured_inputs"} if not self.uncaptured_inputs else None
        return self.model_dump(mode="json", exclude=exclude)

    def digest(self) -> str:
        return content_digest(self.canonical_payload())


class RunSnapshotReceipt(BaseModel):
    """Scientific identity plus the provenanced start channel."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    snapshot: ExecutionSnapshot
    started_via: RunStartChannel


def _authority_digest(value: Any) -> str:
    try:
        return content_digest(value)
    except ValueError:
        # SQLite can retain nonfinite numbers inside older opaque parameter
        # objects. Encode those distinct values in the hash input only.
        encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=True).encode()
        return hashlib.sha256(encoded).hexdigest()


def build_execution_snapshot(
    *,
    actor_id: int,
    project_id: int | None,
    workflow_id: int | None,
    workflow_version_id: int | None,
    definition: Mapping[str, Any],
    parameters: Mapping[str, Any],
    selection_revisions: list[dict[str, Any]],
    review_provenance: Mapping[str, Any],
    input_digests: Mapping[str, str],
    uncaptured_inputs: tuple[UncapturedInput, ...] = (),
) -> ExecutionSnapshot:
    """Build from already resolved authorities, without retaining raw input values."""

    return ExecutionSnapshot(
        actor_id=actor_id,
        project_id=project_id,
        workflow_id=workflow_id,
        workflow_version_id=workflow_version_id,
        definition_digest=_authority_digest(dict(definition)),
        parameters_digest=_authority_digest(dict(parameters)),
        selection_revisions_digest=_authority_digest(selection_revisions),
        review_provenance_digest=_authority_digest(dict(review_provenance)),
        uncaptured_inputs=uncaptured_inputs,
        input_identities=tuple(
            ExecutionInputIdentity(name=name, digest=digest) for name, digest in sorted(input_digests.items())
        ),
    )


async def retain_execution_snapshot(
    session: AsyncSession, run: ExecutionRun, receipt: RunSnapshotReceipt
) -> ExecutionRunSnapshot:
    """Bind the receipt in the same transaction as the canonical run admission."""
    from spectra_sherpa.app.models.execution_run import ExecutionRunSnapshot

    identity = receipt.snapshot
    if (run.user_id, run.project_id, run.workflow_id, run.workflow_version_id) != (
        identity.actor_id,
        identity.project_id,
        identity.workflow_id,
        identity.workflow_version_id,
    ):
        raise ValueError("Execution snapshot belongs to another run scope")
    if run.id is None:
        await session.flush([run])
    projection = identity.canonical_payload()
    digest = identity.digest()
    existing = await session.get(ExecutionRunSnapshot, run.id)
    if existing is not None:
        if (existing.snapshot_digest, existing.snapshot, existing.started_via) != (
            digest,
            projection,
            receipt.started_via,
        ):
            raise ValueError("Execution snapshot cannot change after admission")
        return existing
    row = ExecutionRunSnapshot(
        run_id=run.id,
        snapshot=projection,
        snapshot_digest=digest,
        started_via=receipt.started_via,
    )
    session.add(row)
    await session.flush([row])
    return row


async def retain_application_snapshot(
    session: AsyncSession,
    run: ExecutionRun,
    *,
    operation: str,
    definition: Mapping[str, Any],
    inputs: Mapping[str, Any],
    started_via: RunStartChannel,
    uncaptured_inputs: tuple[UncapturedInput, ...],
) -> ExecutionRunSnapshot:
    """Bind resolved application or evaluation authorities in the run transaction."""
    snapshot = build_execution_snapshot(
        actor_id=run.user_id,
        project_id=run.project_id,
        workflow_id=run.workflow_id,
        workflow_version_id=run.workflow_version_id,
        definition={"operation": operation, **definition},
        parameters=run.params_snapshot or {},
        selection_revisions=[],
        review_provenance={},
        input_digests={key: _authority_digest(value) for key, value in inputs.items()},
        uncaptured_inputs=uncaptured_inputs,
    )
    return await retain_execution_snapshot(session, run, RunSnapshotReceipt(snapshot=snapshot, started_via=started_via))


def captured_workflow_receipt(
    captured: SavedExecutionSnapshot,
    *,
    workflow_version_id: int | None,
    started_via: RunStartChannel,
    models: CapturedModelArtifacts | None = None,
    request_scope: Mapping[str, Any] | None = None,
    uncaptured_inputs: tuple[UncapturedInput, ...] = (),
) -> RunSnapshotReceipt:
    input_digests = captured.sources.execution_input_digests()
    if request_scope:
        input_digests["request/execution_scope"] = _authority_digest(dict(request_scope))
    if models is not None:
        for model in models.artifacts:
            input_digests[f"model/{model.artifact_uid}"] = content_digest(
                {
                    "manifest": hashlib.sha256(model.manifest_bytes).hexdigest(),
                    "arrays": hashlib.sha256(model.arrays_bytes).hexdigest(),
                }
            )
    snapshot = build_execution_snapshot(
        actor_id=captured.actor_id,
        project_id=captured.project_id,
        workflow_id=captured.workflow_id,
        workflow_version_id=workflow_version_id,
        # Older workflows can lack the cached graph hash. The full definition
        # carries its own digest regardless of whether the caller verifies the cache.
        definition={key: value for key, value in captured.definition.items() if key != "integrity_hash"},
        parameters=captured.params,
        selection_revisions=captured.selection_revisions,
        review_provenance=captured.review_provenance,
        input_digests=input_digests,
        uncaptured_inputs=uncaptured_inputs,
    )
    return RunSnapshotReceipt(snapshot=snapshot, started_via=started_via)
