"""
Headless Prediction Server API.

A specialized, ultra-lightweight FastAPI application designed solely for
running predictions against a pre-defined (or frozen) workflow. It lacks
the UI and standard exploratory routes of the main app.
"""

from __future__ import annotations

import hmac
import json
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response

from spectra_sherpa.app.api.error_details import has_storage_cause, validation_or_storage_detail
from spectra_sherpa.app.core.logging import fastapi_telemetry_options
from spectra_sherpa.app.core.mode_policy import is_loopback
from spectra_sherpa.app.core.security import get_client_host
from spectra_sherpa.app.db.session import async_session
from spectra_sherpa.app.services.batch_predict import build_executor_from_workflow
from spectra_sherpa.sdk.deployment import validate_deployment_input_set

logger = logging.getLogger(__name__)

# Single global executor loaded at startup
_executor = None
_executor_workflow_id: int | None = None
_executor_workflow_user_id: int | None = None


def _prediction_failure(exc: Exception) -> tuple[int, str]:
    """Project classified refusals through the executor's explicit cause chain."""
    from spectra_sherpa.app.services.batch_verification import application_refusal_reason
    from spectra_sherpa.app.services.dag.fitted_input_identity import FittedInputMismatch
    from spectra_sherpa.app.services.legacy_model_application import LegacyAcknowledgementRequired, LegacyInputRefusal
    from spectra_sherpa.core.scientific_refusal import ScientificInputRefusal

    unavailable = (500, "Prediction failed. Contact the operator with the time of this request.")
    if has_storage_cause(exc):
        return unavailable
    current: BaseException = exc
    seen: set[int] = set()
    while id(current) not in seen:
        seen.add(id(current))
        if isinstance(
            current, (FittedInputMismatch, ScientificInputRefusal, LegacyAcknowledgementRequired, LegacyInputRefusal)
        ):
            return 422, application_refusal_reason(current)
        if current.__cause__ is None:
            # An unclassified validation failure gets safe generic advice, never
            # the executor's interpolated node/exception message.
            return (422, application_refusal_reason(current)) if isinstance(current, ValueError) else unavailable
        current = current.__cause__
    return unavailable


def _env_truthy(*names: str) -> bool:
    for name in names:
        value = os.getenv(name, "").strip().lower()
        if value in {"1", "true", "yes", "on"}:
            return True
    return False


def _allow_unauthenticated_headless() -> bool:
    return _env_truthy(
        "SPECTRA_SHERPA_ALLOW_UNAUTHENTICATED_HEADLESS",
        "SPECTRASHERPA_ALLOW_UNAUTHENTICATED_HEADLESS",
    )


def _configured_headless_api_key() -> str | None:
    key = os.getenv("HEADLESS_API_KEY", "").strip()
    return key or None


def _require_headless_access(request: Request) -> None:
    """Gate prediction requests for deployed headless workflows.

    Loopback remains convenient for local testing. Network-exposed headless
    servers require HEADLESS_API_KEY unless the operator makes an explicit
    unsafe opt-in for an externally protected environment.
    """

    expected_key = _configured_headless_api_key()
    presented_key = request.headers.get("X-API-Key", "")
    client_host = get_client_host(request)

    if expected_key:
        if not hmac.compare_digest(presented_key, expected_key):
            raise HTTPException(status_code=401, detail="Authentication required")
        return

    if is_loopback(client_host) or _allow_unauthenticated_headless():
        return

    logger.warning("Blocked unauthenticated non-loopback headless prediction client_host=%r", client_host)
    raise HTTPException(
        status_code=403,
        detail=(
            "Headless prediction requires HEADLESS_API_KEY for non-loopback clients. "
            "Set SPECTRA_SHERPA_ALLOW_UNAUTHENTICATED_HEADLESS=true only behind a trusted access-control layer."
        ),
    )


@asynccontextmanager
async def _workflow_lifespan(app: FastAPI):
    """Load the workflow into memory on startup."""
    global _executor, _executor_workflow_id, _executor_workflow_user_id

    # Initialize ModelStore so LoadApplyModelNode can load saved artifacts
    from spectra_sherpa.app.core.config import settings
    from spectra_sherpa.app.services.canonical_artifact_store import init_canonical_artifact_store
    from spectra_sherpa.app.services.model_store import init_model_store

    init_model_store(settings.data_dir)
    init_canonical_artifact_store(settings.data_dir)

    workflow_id_str = os.getenv("HEADLESS_WORKFLOW_ID")
    if not workflow_id_str:
        logger.warning("HEADLESS_WORKFLOW_ID not set. API will not function.")
        yield
        return

    workflow_id = int(workflow_id_str)
    # Note: Headless server runs with arbitrary permissions for the specified workflow for now.
    # In a full production env, you'd specify a token or valid user.
    # For this implementation, we just get the first user or mock one if needed,
    # but luckily `load_workflow_with_graph` requires a user_id.
    # Let's read the workflow manually to bypass user check if it's strictly a "deployed" model.
    # Actually, we can just use the standard session to load the workflow directly.
    import sqlalchemy as sa
    from sqlalchemy.orm import selectinload

    from spectra_sherpa.app.models.workflow import Workflow

    async with async_session() as session:
        query = (
            sa.select(Workflow)
            .where(Workflow.id == workflow_id)
            .options(
                selectinload(Workflow.nodes),
                selectinload(Workflow.edges),
            )
        )
        result = await session.execute(query)
        workflow = result.scalar_one_or_none()
        if not workflow:
            raise RuntimeError(f"Workflow {workflow_id} not found in database.")

        from spectra_sherpa.app.services.workflow_access import validate_workflow_execution_access

        await validate_workflow_execution_access(
            workflow.nodes,
            None,
            workflow.user_id,
            workflow.project_id,
            session,
        )
        logger.info(f"Loading '{workflow.name}' (ID: {workflow_id}) for headless prediction...")
        _executor = build_executor_from_workflow(workflow)
        _executor_workflow_id = workflow_id
        _executor_workflow_user_id = workflow.user_id

    try:
        yield
    finally:
        _executor = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    from spectra_sherpa.app.services.model_store import get_model_store
    from spectra_sherpa.app.services.storage_custody import publication_recovery_service

    async with _workflow_lifespan(app):
        async with publication_recovery_service(async_session, get_model_store()):
            yield


app = FastAPI(
    title="SpectraSherpa Headless Prediction API",
    description="Ultra-lightweight API for running predictions using deploy nodes.",
    version="1.0.0",
    docs_url="/docs",
    redoc_url=None,
    lifespan=lifespan,
    **fastapi_telemetry_options(),
)


@app.get("/health")
async def health_check():
    """Check API and model status."""
    return {"status": "ok", "model_loaded": _executor is not None}


@app.post("/predict")
async def predict(request: Request) -> Response:
    """
    Run a prediction.

    The request body must be JSON, where keys correspond to the `stream_name`
    of the `deploy.input` nodes in the workflow.
    """
    global _executor
    _require_headless_access(request)

    if not _executor:
        raise HTTPException(status_code=500, detail="Model executor not initialized.")

    # Only accept JSON for now to map to streams
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload")
    # Clone the executor so concurrent requests don't mix state if we enable multithreading later
    import copy

    executor = copy.deepcopy(_executor)
    if _executor_workflow_user_id is not None:
        from dataclasses import replace

        from spectra_sherpa.app.services.model_store import get_model_store
        from spectra_sherpa.app.services.storage_custody import OwnedModelWriter

        # Bind after cloning: database engines are not deepcopyable and the
        # deployment's owner, never request input, supplies publication scope.
        executor.runtime = replace(
            executor.runtime,
            model_artifact_writer=OwnedModelWriter(get_model_store(), async_session, _executor_workflow_user_id),
        )

    # Find the deploy entry nodes
    _entry_nodes = executor.find_entry_nodes()  # noqa: F841
    deploy_input_nodes = [n for n in executor.nodes.values() if n.metadata.node_type == "deploy.input"]

    if not deploy_input_nodes:
        raise HTTPException(status_code=500, detail="Workflow does not contain any deploy.input nodes")

    declared_streams = [str(node.parameters.get("stream_name", "sample")) for node in deploy_input_nodes]
    try:
        payload = validate_deployment_input_set(payload, expected_streams=tuple(declared_streams))
    except ValueError as exc:
        status_code = 500 if "workflow" in str(exc) and "duplicate" in str(exc) else 400
        raise HTTPException(status_code=status_code, detail=str(exc)) from exc

    # Inject data into the correct nodes based on stream_name
    for node in deploy_input_nodes:
        stream_name = node.parameters.get("stream_name", "sample")
        try:
            executor.inject_deployment_input(node.node_id, payload[stream_name], stream_name=stream_name)
        except Exception as e:
            raise HTTPException(
                status_code=400,
                detail=validation_or_storage_detail(
                    e,
                    fallback=(
                        "Prediction input could not be read. Check the input and contact the operator if it persists."
                    ),
                    logger=logger,
                ),
            ) from e

    # Process workflow
    try:
        results = await executor.execute()
    except Exception as e:
        logger.exception("Graph execution failed")
        status_code, detail = _prediction_failure(e)
        raise HTTPException(status_code=status_code, detail=detail) from e

    # Persist model artifact DB records (prevent orphaned files on disk)
    saved_artifacts = getattr(executor, "saved_artifacts", [])
    if saved_artifacts:
        try:
            from spectra_sherpa.app.services.model_store import persist_model_artifact_records

            async with async_session() as session:
                await persist_model_artifact_records(
                    session,
                    saved_artifacts,
                    user_id=_executor_workflow_user_id or 0,
                    workflow_id=_executor_workflow_id,
                )
                await session.commit()
        except Exception:
            logger.warning("Failed to persist model artifact DB records", exc_info=True)

    # Collect model_ids for provenance (from saved artifacts and result dicts)
    model_ids: list[str] = []
    for art in saved_artifacts:
        uid = art.get("artifact_uid")
        if uid and uid not in model_ids:
            model_ids.append(uid)
    for node_id, node_result in results.items():
        if isinstance(node_result, dict) and "model_id" in node_result:
            mid = node_result["model_id"]
            if mid and mid not in model_ids:
                model_ids.append(mid)

    # Build provenance headers (keeps payload clean)
    provenance_headers: dict[str, str] = {}
    if model_ids:
        provenance_headers["X-Model-Ids"] = ",".join(model_ids)

    # Extract results from deploy.output node(s)
    deploy_output_nodes = [n for n in executor.nodes.values() if n.metadata.node_type == "deploy.output"]
    if not deploy_output_nodes:
        raise HTTPException(status_code=500, detail="Workflow does not contain a deploy.output node")

    # Aggregate ALL deploy.output nodes (multiple outputs for advanced workflows)
    if len(deploy_output_nodes) == 1:
        # Single output: return formatted result directly
        out_node_id = deploy_output_nodes[0].node_id
        if out_node_id not in results:
            raise HTTPException(status_code=500, detail="Deploy output node did not produce a result")

        fmt_result = results[out_node_id]  # Expected to be a dict from DeployOutputNode.execute()
        response_headers = {
            **provenance_headers,
            "X-Content-SHA256": fmt_result["content_sha256"],
            "X-Deployment-Response-Schema": fmt_result["schema_version"],
        }
        return Response(
            content=fmt_result["body"],
            media_type=fmt_result["media_type"],
            headers=response_headers,
        )
    else:
        # Multiple outputs: return dict keyed by node ID
        outputs = {}
        for node in deploy_output_nodes:
            out_node_id = node.node_id
            if out_node_id in results:
                fmt_result = results[out_node_id]
                outputs[out_node_id] = fmt_result
        body = json.dumps(outputs, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
        return Response(content=body, media_type="application/json", headers=provenance_headers)
