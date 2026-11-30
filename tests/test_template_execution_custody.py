"""Exact template creation and caller custody share one transaction."""

import pytest

from spectra_sherpa.app.models.experiment import Experiment
from spectra_sherpa.app.models.experiment_file import ExperimentFile
from spectra_sherpa.app.models.project import Project
from spectra_sherpa.app.models.workflow import Workflow
from spectra_sherpa.app.models.workflow_template import WorkflowTemplate
from spectra_sherpa.app.types import ensure_type_registry_loaded
from tests.test_workflow_templates import _make_template_data, _materialize_bound_jdx


@pytest.mark.asyncio
@pytest.mark.parametrize("reject", [False, True])
async def test_exact_template_creation_commits_with_caller_custody(test_session, test_user, reject):
    from spectra_sherpa.app.api.v1.routes.workflow_templates import instantiate_template_revision
    from spectra_sherpa.app.services.inspection_template_validation import ValidateTemplateArguments
    from spectra_sherpa.app.services.template_identity import template_digest

    template_data = _make_template_data(
        nodes=[_make_template_data()["nodes"][0]],
        edges=[],
        data_roles={
            "X_spectra": {
                "role_type": "X_spectra",
                "node_binding": "data_1",
                "required": True,
                "binding_mode": "embedded",
            }
        },
        status="ready",
    )
    template = WorkflowTemplate(
        slug="atomic_template_custody",
        name="Atomic template custody",
        description="Existing project data",
        category="exploratory",
        template_data=template_data,
        is_active=True,
    )
    owner_id = test_user.id
    project = Project(user_id=owner_id, name="Original name", description="")
    test_session.add_all([project, template])
    await test_session.flush()
    project_id = project.id
    experiment = Experiment(user_id=owner_id, project_id=project_id, name="Owned source", metadata_path="{}")
    test_session.add(experiment)
    await test_session.flush()
    source = ExperimentFile(experiment_id=experiment.id, file_path="raw/custody.jdx", file_type="jdx", stage="raw")
    test_session.add(source)
    await test_session.commit()
    _materialize_bound_jdx(experiment.id, source.file_path)
    ensure_type_registry_loaded()
    arguments = ValidateTemplateArguments.model_validate(
        {
            "slug": template.slug,
            "template_digest": template_digest(template.slug, template_data),
            "project_id": project_id,
            "data_bindings": {"data_1": {"source": "experiment", "experiment_id": experiment.id, "file_id": source.id}},
        }
    )
    calls = []

    async def bind(session, workflow_id):
        assert (await session.get(Workflow, workflow_id)).project_id == project_id
        calls.append(workflow_id)
        project.name = "Bound by caller"
        if reject:
            raise ValueError("custody refused")

    if reject:
        with pytest.raises(ValueError, match="custody refused"):
            await instantiate_template_revision(test_session, test_user, arguments, before_commit=bind)
        assert await test_session.get(Workflow, calls[0]) is None
    else:
        result = await instantiate_template_revision(test_session, test_user, arguments, before_commit=bind)
        assert calls == [result.id]
        assert (await test_session.get(Workflow, result.id)).created_from_template_id == template.id
    assert (await test_session.get(Project, project_id)).name == ("Original name" if reject else "Bound by caller")
