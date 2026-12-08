"""The run-settings projection reports executed settings in order, bounded."""

from spectra_sherpa.app.services import inspection_settings as settings
from spectra_sherpa.mcp.catalog import inspection_registry


def test_settings_tool_is_in_the_shared_read_catalog():
    from spectra_sherpa.app.services.inspection_bridge import OPERATIONS

    assert "get_run_settings" in OPERATIONS
    parsed = inspection_registry().validate_arguments("get_run_settings", {"run_id": 3})
    assert isinstance(parsed, settings.RunSettingsArguments)


def test_every_value_is_reported_except_locations():
    assert settings._setting("n_components", 9) == 9
    assert settings._setting("split_method", "kennard_stone") == "kennard_stone"
    assert settings._setting("wavelength_range", [1100.0, 2498.0]) == [1100.0, 2498.0]
    assert settings._setting("mask", list(range(500))) == list(range(500))
    assert settings._setting("authority", {"a": {"b": [1, 2]}}) == {"a": {"b": [1, 2]}}
    assert settings._setting("file_path", "/home/me/data.csv") == {"omitted": "location"}
    assert settings._setting("ratio", float("nan")) == "nan"


def test_only_an_oversized_response_trims_its_largest_value_and_says_so():
    nodes = [{"node_id": "a", "node_type": "x"}, {"node_id": "b", "node_type": "y"}]
    recorded = {"a": {"big": list(range(20000)), "small": 1}, "b": {"k": 3}}
    limitations = []
    steps = settings.project_steps(nodes, [], recorded, limitations)
    assert steps[0]["settings"]["small"] == 1
    assert steps[0]["settings"]["big"]["omitted"] == "too_large"
    assert steps[0]["settings"]["big"]["length"] == 20000
    assert steps[1]["settings"] == {"k": 3}
    assert "a.big" in limitations[-1]


def test_steps_follow_edges_and_prefer_effective_settings(monkeypatch):
    definition = {
        "nodes": [
            {"node_id": "model", "node_type": "model.fitted_pls", "label": "PLS", "parameters": {"n_components": 2}},
            {"node_id": "load", "node_type": "data.collection_load", "parameters": {"path": "/x"}},
            {"node_id": "split", "node_type": "data.train_test_split", "parameters": {}},
        ],
        "edges": [
            {"from_node_id": "load", "to_node_id": "split"},
            {"from_node_id": "split", "to_node_id": "model"},
        ],
    }

    class Reader:
        def read(self, _user, _item):
            return definition

    monkeypatch.setattr(
        "spectra_sherpa.app.services.run_population_summary.RetainedDefinitionRead", Reader, raising=True
    )
    row = {
        "user_id": 1,
        "workflow_id": 7,
        "params_snapshot": {"model": {"n_components": 3, "scale": False}, "split": {"split_method": "random"}},
        "evidence_completeness": {},
    }
    result = settings._project(11, row)
    assert [step["node_id"] for step in result["steps"]] == ["load", "split", "model"]
    model = result["steps"][2]
    assert model["settings"] == {"n_components": 3, "scale": False}
    assert model["settings_source"] == "effective"
    assert model["inputs"] == ["split"]
    load = result["steps"][0]
    assert load["settings_source"] == "saved"
    assert load["settings"] == {"path": {"omitted": "location"}}


def test_missing_definition_still_reports_recorded_settings(monkeypatch):
    class Reader:
        def read(self, _user, _item):
            raise ValueError("unavailable")

    monkeypatch.setattr(
        "spectra_sherpa.app.services.run_population_summary.RetainedDefinitionRead", Reader, raising=True
    )
    row = {
        "user_id": 1,
        "workflow_id": None,
        "params_snapshot": {"model": {"n_components": 4}},
        "evidence_completeness": {},
    }
    result = settings._project(2, row)
    assert result["steps"] == [
        {
            "node_id": "model",
            "node_type": None,
            "label": None,
            "inputs": [],
            "settings": {"n_components": 4},
            "settings_source": "effective",
        }
    ]
    assert any("definition is unavailable" in text for text in result["limitations"])
