"""Rank only comparable out-of-fold development evidence within a project."""

from collections import defaultdict
from math import isclose

from spectra_sherpa.app.contracts.comparison_evidence import ResolvedComparisonEvidence
from spectra_sherpa.app.models.execution_run import ExecutionRun
from spectra_sherpa.app.schemas.execution_runs import DevelopmentLeader
from spectra_sherpa.app.services.scientific_comparison import compare_evidence, resolve_run_evidence

MAX_DEVELOPMENT_RUNS = 24


def development_leaders(runs: list[ExecutionRun]) -> list[DevelopmentLeader]:
    if not 2 <= len(runs) <= MAX_DEVELOPMENT_RUNS:
        return []
    return _rank_resolved([resolve_run_evidence(run) for run in runs])


def _rank_resolved(results: list[ResolvedComparisonEvidence]) -> list[DevelopmentLeader]:
    groups = defaultdict(list)
    for result in results:
        cv = [evaluation for evaluation in result.evaluations if evaluation.role == "training_cv"]
        if len(cv) != 1 or not cv[0].response or not cv[0].units:
            continue
        groups[(cv[0].response, cv[0].units)].append(result)

    leaders = []
    for (target, units), candidates in groups.items():
        if len(candidates) < 2 or any("training_cv" in result.incomplete_roles for result in candidates):
            continue
        baseline, *remaining = candidates
        scores = {}
        for candidate in remaining:
            compared = compare_evidence([baseline, candidate])
            section = next(item for item in compared.pairs[0].sections if item.role == "training_cv")
            values = section.metric_values.get("rmse") or section.metric_values.get("rmsecv")
            if section.state != "comparable" or not values:
                break
            scores[int(baseline.reference.id)] = values["left"]
            scores[int(candidate.reference.id)] = values["right"]
        if len(scores) != len(candidates):
            continue
        ordered = sorted(scores.items(), key=lambda item: item[1])
        (run_id, score), (_, runner_up) = ordered[:2]
        if not isclose(score, runner_up, rel_tol=1e-9, abs_tol=1e-12):
            leaders.append(
                DevelopmentLeader(run_id=run_id, target=target, units=units, rmsecv=score, compared_runs=len(scores))
            )
    return leaders
