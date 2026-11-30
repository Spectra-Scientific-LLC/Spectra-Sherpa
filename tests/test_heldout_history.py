"""Held-out specimen use is recorded per run and reuse is labelled, not refused."""

from datetime import datetime, timezone

import numpy as np
import pytest

from spectra_sherpa.app.lib.sherpa_dataset import SampleAxis, SherpaDataset, SpectralAxis
from spectra_sherpa.app.services.heldout_history import record_run_heldout_history, split_populations
from spectra_sherpa.app.services.heldout_members import member_digest, specimen_tokens


def dataset(specimens, *, field="specimen_id"):
    n = len(specimens)
    return SherpaDataset(
        np.arange(n * 3, dtype=float).reshape(n, 3),
        feature_axis=SpectralAxis(values=np.arange(3.0), title="Wavelength", units="nm"),
        sample_axis=SampleAxis(labels=[f"row-{i}" for i in range(n)], sample_table={field: list(specimens)}),
        data_role="X_spectra",
    )


def split(train, test, **kwargs):
    return {"split_1": {"X_train": dataset(train, **kwargs), "X_test": dataset(test, **kwargs)}}


async def run_row(session, user, project_id):
    from spectra_sherpa.app.models.execution_run import ExecutionRun

    row = ExecutionRun(
        user_id=user.id,
        project_id=project_id,
        name="Split run",
        status="completed",
        params_snapshot={},
        results_summary={},
        executed_at=datetime.now(timezone.utc),
    )
    session.add(row)
    await session.flush()
    return row


@pytest.fixture
async def project_id(test_session, test_user):
    from spectra_sherpa.app.models.project import Project

    project = Project(user_id=test_user.id, name="Held-out history", description="")
    test_session.add(project)
    await test_session.flush()
    return project.id


def test_tokens_match_the_canonical_independence_rule():
    assert member_digest("specimen", "specimen_id", " A1 ") == member_digest("specimen", "specimen_id", "A1")
    assert member_digest("specimen", "specimen_id", "A1") != member_digest("specimen", "specimen_id", "a1")
    assert member_digest("specimen", "specimen_id", None) is None
    assert member_digest("specimen", "specimen_id", float("nan")) is None
    assert specimen_tokens(dataset(["A", "B", "A"])) == tuple(
        sorted({("specimen", "specimen_id", member_digest("specimen", "specimen_id", v)) for v in "AB"})
    )
    assert specimen_tokens(dataset(["A", "B"], field="label")) is None


def test_runs_without_a_split_are_not_recorded():
    assert split_populations({"load": {"default": dataset(["A"])}}) is None
    assert split_populations(None) is None


async def test_repeated_assessment_and_recycling_are_labelled(test_session, test_user, project_id):
    first = await record_run_heldout_history(
        test_session, await run_row(test_session, test_user, project_id), split(["A", "B", "C"], ["D", "E"])
    )
    assert first["status"] == "no_prior_recorded_use"
    assert first["held_out_specimens"] == 2 and first["prior_history"] == "recorded_runs_only"
    assert first["channel"] == "unrecorded"

    repeated = await record_run_heldout_history(
        test_session, await run_row(test_session, test_user, project_id), split(["A", "B", "C"], ["D", "E"])
    )
    assert repeated["status"] == "previously_assessed"
    assert repeated["held_out_previously_assessed"] == 2 and repeated["prior_assessments"] == 1

    third = await record_run_heldout_history(
        test_session, await run_row(test_session, test_user, project_id), split(["A", "B", "C"], ["D", "E"])
    )
    assert third["prior_assessments"] == 2

    recycled = await record_run_heldout_history(
        test_session, await run_row(test_session, test_user, project_id), split(["D", "E", "F"], ["A", "G"])
    )
    assert recycled["status"] == "recycled"
    assert recycled["held_out_previously_developed"] == 1
    assert recycled["development_previously_held_out"] == 2


async def test_history_is_scoped_to_the_project(test_session, test_user, project_id):
    from spectra_sherpa.app.models.project import Project

    other = Project(user_id=test_user.id, name="Other", description="")
    test_session.add(other)
    await test_session.flush()
    await record_run_heldout_history(
        test_session, await run_row(test_session, test_user, project_id), split(["A", "B"], ["C"])
    )
    elsewhere = await record_run_heldout_history(
        test_session, await run_row(test_session, test_user, other.id), split(["A", "B"], ["C"])
    )
    assert elsewhere["status"] == "no_prior_recorded_use"


async def test_unidentified_specimens_are_reported_not_guessed(test_session, test_user, project_id):
    history = await record_run_heldout_history(
        test_session,
        await run_row(test_session, test_user, project_id),
        split(["A", "B"], ["C"], field="label"),
    )
    assert history == {
        "schema": "spectrasherpa-heldout-history/1",
        "status": "not_recorded",
        "reason": "specimen_identity_unavailable",
    }


async def test_only_digests_are_stored(test_session, test_user, project_id):
    from sqlalchemy import select

    from spectra_sherpa.app.models.heldout_member_use import HeldoutMemberUse

    await record_run_heldout_history(
        test_session, await run_row(test_session, test_user, project_id), split(["secret-1"], ["secret-2"])
    )
    rows = (await test_session.scalars(select(HeldoutMemberUse))).all()
    assert {row.role for row in rows} == {"development", "held_out"}
    assert all("secret" not in row.digest and len(row.digest) == 64 for row in rows)


async def test_deleting_a_run_does_not_erase_history(test_session, test_user, project_id):
    first = await run_row(test_session, test_user, project_id)
    await record_run_heldout_history(test_session, first, split(["A", "B"], ["C"]))
    await test_session.delete(first)
    await test_session.flush()
    again = await record_run_heldout_history(
        test_session, await run_row(test_session, test_user, project_id), split(["A", "B"], ["C"])
    )
    assert again["status"] == "previously_assessed"


def test_unused_held_out_side_counts_for_development_only():
    outputs = split(["A", "B"], ["C"])
    unused = {"edges": [{"from_node_id": "split_1", "from_output": "X_train", "to_node_id": "pls_1"}]}
    used = {"edges": [*unused["edges"], {"from_node_id": "split_1", "from_output": "X_test", "to_node_id": "eval_1"}]}
    development, held_out = split_populations(outputs, unused)
    assert len(development) == 2 and held_out == set()
    assert len(split_populations(outputs, used)[1]) == 1
    assert len(split_populations(outputs)[1]) == 1


async def test_governed_channels_keep_their_own_ledger(test_session, test_user, project_id, monkeypatch):
    from spectra_sherpa.app.core.config import app_config
    from spectra_sherpa.app.services.execution_snapshot import (
        RunSnapshotReceipt,
        build_execution_snapshot,
        retain_execution_snapshot,
    )

    row = await run_row(test_session, test_user, project_id)
    snapshot = build_execution_snapshot(
        actor_id=test_user.id,
        project_id=project_id,
        workflow_id=None,
        workflow_version_id=None,
        definition={},
        parameters={},
        selection_revisions=[],
        review_provenance={},
        input_digests={},
    )
    await retain_execution_snapshot(test_session, row, RunSnapshotReceipt(snapshot=snapshot, started_via="mcp"))
    assert await record_run_heldout_history(test_session, row, split(["A"], ["B"])) is None
    monkeypatch.setattr(app_config, "site_profile", "demo")
    other = await run_row(test_session, test_user, project_id)
    assert await record_run_heldout_history(test_session, other, split(["A"], ["B"])) is None


async def test_collaborator_use_in_the_project_is_visible(test_session, test_user, project_id):
    from spectra_sherpa.app.models.user import User

    collaborator = User(username="collaborator")
    test_session.add(collaborator)
    await test_session.flush()
    await record_run_heldout_history(
        test_session, await run_row(test_session, collaborator, project_id), split(["A", "B"], ["C"])
    )
    mine = await record_run_heldout_history(
        test_session, await run_row(test_session, test_user, project_id), split(["A", "B"], ["C"])
    )
    assert mine["status"] == "previously_assessed" and mine["prior_assessments"] == 1


async def test_recording_the_same_run_twice_counts_once(test_session, test_user, project_id):
    from sqlalchemy import select

    from spectra_sherpa.app.models.heldout_member_use import HeldoutMemberUse

    row = await run_row(test_session, test_user, project_id)
    await record_run_heldout_history(test_session, row, split(["A"], ["B"]))
    await record_run_heldout_history(test_session, row, split(["A"], ["B"]))
    uses = (await test_session.scalars(select(HeldoutMemberUse))).all()
    assert sorted((use.role, use.run_count) for use in uses) == [("development", 1), ("held_out", 1)]


async def test_governed_lookup_covers_actor_anywhere_and_anyone_in_project(test_session, test_user, project_id):
    from spectra_sherpa.app.models.project import Project
    from spectra_sherpa.app.models.user import User
    from spectra_sherpa.app.services.heldout_history import prior_use

    collaborator = User(username="collaborator")
    elsewhere = Project(user_id=test_user.id, name="Elsewhere", description="")
    test_session.add_all([collaborator, elsewhere])
    await test_session.flush()
    await record_run_heldout_history(
        test_session, await run_row(test_session, collaborator, project_id), split(["A"], ["B"])
    )
    await record_run_heldout_history(
        test_session, await run_row(test_session, test_user, elsewhere.id), split(["C"], ["D"])
    )
    tokens = {token for value in "ABCD" for token in specimen_tokens(dataset([value]))}
    found = await prior_use(test_session, tokens=tokens, actor_id=test_user.id, project_id=project_id)
    assert {(row.actor_id, row.project_id) for row in found} == {
        (collaborator.id, project_id),
        (test_user.id, elsewhere.id),
    }
    with pytest.raises(ValueError):
        await prior_use(test_session, tokens=tokens)


def labelled(specimens):
    data = dataset(specimens)
    data.target = np.arange(len(specimens), dtype=float)
    return data


async def test_batch_assessment_after_training_is_recycled_then_repeated(test_session, test_user, project_id):
    from spectra_sherpa.app.services.batch_predict import _record_assessment_history
    from spectra_sherpa.app.services.heldout_history import AssessmentInputs

    await record_run_heldout_history(
        test_session, await run_row(test_session, test_user, project_id), split(["A", "B"], ["C"])
    )
    for expected in ("recycled", "previously_assessed"):
        batch = await run_row(test_session, test_user, project_id)
        inputs = AssessmentInputs()
        inputs.add(labelled(["A", "D"]) if expected == "recycled" else labelled(["D"]))
        inputs.add(dataset(["E"]))  # prediction-only: no accuracy claim, not recorded
        await _record_assessment_history(test_session, batch, inputs)
        assert batch.source_metadata["held_out_history"]["status"] == expected
    assert inputs.assessed == 1 and inputs.held_out == set(specimen_tokens(dataset(["D"])))


async def test_batch_without_reference_values_or_identity_is_not_recorded(test_session, test_user, project_id):
    from spectra_sherpa.app.services.heldout_history import AssessmentInputs, record_assessment_heldout_history

    batch = await run_row(test_session, test_user, project_id)
    prediction_only = AssessmentInputs()
    prediction_only.add(dataset(["A"]))
    assert await record_assessment_heldout_history(test_session, batch, prediction_only) is None
    unidentified = AssessmentInputs()
    data = dataset(["A"], field="label")
    data.target = np.zeros(1)
    unidentified.add(data)
    assert (await record_assessment_heldout_history(test_session, batch, unidentified))["reason"] == (
        "specimen_identity_unavailable"
    )
