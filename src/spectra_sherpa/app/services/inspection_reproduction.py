"""Bounded MCP views of the published Öland claim and checksum-verified run comparison."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from spectra_sherpa.app.schemas.run_evidence import OutputEvidence
from spectra_sherpa.app.services.reproduction_evidence import TEMPLATE_ID, oland_record
from spectra_sherpa.app.services.run_output_retention import read_output

Text = Annotated[str, Field(min_length=1, max_length=256)]
RoundedPercent = Annotated[str, Field(pattern=r"^\d{1,3}(\.\d{1,3})?$")]
PREFLIGHT_ISSUES = frozenset({"settings_mismatch", "source_mismatch", "population_mismatch"})
ComparisonReason = Literal[
    "settings_mismatch",
    "source_mismatch",
    "population_mismatch",
    "run_incomplete",
    "invalid_variance_shares",
    "outside_published_tolerance",
    "retained_comparison_unavailable",
]


class ClosedModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class ExpectedComponent(ClosedModel):
    component: int = Field(ge=1, le=10)
    published_value: RoundedPercent
    absolute_tolerance: RoundedPercent


class ObservedComponent(ExpectedComponent):
    observed_percent: float = Field(ge=0, le=100)
    difference_pp: float = Field(ge=-100, le=100)
    within_tolerance: bool


class Population(ClosedModel):
    role: Literal["descriptive"]
    sample_unit: Literal["plot"]
    samples: int = Field(gt=0)
    spectral_bands: int = Field(gt=0)


class ExpectedReproduction(ClosedModel):
    claim_id: Text
    revision: int = Field(gt=0)
    publication_doi: Text
    method_locator: Text
    result_locator: Text
    status: Literal[
        "Reproduced",
        "Partly reproduced",
        "Fold replay only",
        "Built-in method unavailable",
        "Source unavailable",
        "Unverified",
    ]
    scope: Text
    population: Population
    metric: Literal["explained_variance_percent"]
    components: list[ExpectedComponent] = Field(min_length=10, max_length=10)


class RetainedPCA(ClosedModel):
    plot_order_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    band_sd_ddof: Literal[0]
    covariance_ddof: Literal[1]
    total_variance: float = Field(gt=0)
    eigenvalues: list[Annotated[float, Field(gt=0)]] = Field(min_length=10, max_length=10)


class RetainedReproduction(ClosedModel):
    pca: RetainedPCA | None = None
    expected: ExpectedReproduction
    status: Literal["Reproduced", "Partly reproduced", "Unverified"]
    reason: ComparisonReason | None
    components: list[ObservedComponent] = Field(max_length=10)


def expected_reproduction(slug: str) -> ExpectedReproduction | None:
    if slug != TEMPLATE_ID:
        return None
    dataset, claim = oland_record()
    return ExpectedReproduction(
        claim_id=claim["id"],
        revision=claim["revision"],
        publication_doi=claim["publication"]["doi"],
        method_locator=claim["publication"]["method_locator"],
        result_locator=claim["publication"]["result_locator"],
        status=dataset["reproduction_status"],
        scope=dataset["scope"],
        population=Population.model_validate(claim["population"]),
        metric=claim["metric"]["id"],
        components=[ExpectedComponent.model_validate(row) for row in claim["metric"]["components"]],
    )


def retained_reproduction(user_id: int, item: OutputEvidence | None) -> RetainedReproduction | None:
    if item is None:
        return None
    expected = expected_reproduction(TEMPLATE_ID)
    assert expected is not None
    try:
        if item.state != "exact" or item.byte_count is None or not 0 < item.byte_count <= 16 * 1024:
            raise ValueError("Retained reproduction comparison exceeds its read budget")
        report = read_output(user_id, item)
        if (
            report["schema_version"] != 1
            or report["claim_id"] != expected.claim_id
            or report["claim_revision"] != expected.revision
            or report["population"] != expected.population.model_dump()
        ):
            raise ValueError("Unexpected reproduction claim and revision")
        components = report["components"]
        if not isinstance(components, list) or len(components) > len(expected.components):
            raise ValueError("Unexpected reproduction component count")
        from spectra_sherpa.app.services.reproduction_evidence import capped_reproduction_status

        # Reports retained before the cap was applied still read at the claim's level.
        status = report["status"]
        if status in {"Reproduced", "Partly reproduced"}:
            status = capped_reproduction_status(True, expected.status)
        result = RetainedReproduction(
            expected=expected,
            status=status,
            pca=report.get("pca"),
            reason=report["reason"],
            components=[ObservedComponent.model_validate(row) for row in components],
        )
        if (
            result.components
            and [
                ExpectedComponent.model_validate(row.model_dump(include=set(ExpectedComponent.model_fields)))
                for row in result.components
            ]
            != expected.components
        ):
            raise ValueError("Unexpected expected values in retained reproduction evidence")
        if result.status in {"Reproduced", "Partly reproduced"} and (
            result.reason is not None
            or len(result.components) != len(expected.components)
            or not all(row.within_tolerance for row in result.components)
        ):
            raise ValueError("Incomplete reproduced comparison")
        return result
    except (KeyError, TypeError, ValueError, OSError):
        return RetainedReproduction(
            expected=expected, status="Unverified", reason="retained_comparison_unavailable", components=[]
        )
