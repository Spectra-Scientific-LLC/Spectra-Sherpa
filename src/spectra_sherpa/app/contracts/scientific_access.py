"""Commercial science hooks; standalone resource ownership remains unchanged."""

from collections.abc import Awaitable, Callable
from typing import Any, Literal

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from spectra_sherpa.app.contracts.project_access import uses_managed_project_access


class ScientificAccessDenied(HTTPException):
    """Admission failed; callers must never fall back to partial outputs."""


# PCA consumes the already-authorized dataset and fits in memory; it does not
# add an ambient file/provider/model-read capability. New node admissions need
# their own qualified journey and refusal tests.
QUALIFIED_SCIENTIFIC_NODES = frozenset(
    {
        "data.file_load",
        # Exact experiment/stage/member manifest; the bounded reader rechecks
        # membership, immutable bytes and scientific collection identity.
        "data.collection_load",
        "data.filter_samples",
        # In-memory operations on admitted graph inputs. No new source or export rights.
        "data.merge_features",
        "selection.select_columns",
        "classification.apply_lda",
        "preprocess.scale",
        "preprocess.apply_fitted_scale",
        # Reviewed in-memory spectral transforms, diagnostics and presentation.
        # Synthetic HTTP journeys assert numerical/population results for each.
        "preprocess.normalize",
        # Frozen reference fits over already-authorized graph inputs; no IO.
        "preprocess.msc",
        "preprocess.smooth",
        "preprocess.derivative",
        "diagnostics.group_normalized_rmsep",
        "baseline.penalized_ls",
        "selection.variable_select",
        "selection.anton_publisher_replay",
        "preprocess.clip_range",
        "baseline.rubberband",
        "analysis.peak_finding",
        "model.kmeans",
        "stats.summary",
        "output.data_table",
        "output.plot",
        "diagnostics.outliers",
        "model.pca",
        # The held-out PLS journey partitions an admitted dataset and passes typed
        # fitted state by graph edge. Imported bindings still require their existing
        # canonical-artifact custody grant before any fitted-state read.
        "data.train_test_split",
        "model.fitted_pls",
        "model.apply_fitted_pls",
        "model.predict_regression",
        "model.fitted_pcr",
        "model.apply_fitted_pcr",
        "model.fitted_svr",
        "model.apply_fitted_svr",
        "model.fitted_linear_regression",
        "model.apply_fitted_linear_regression",
        # Pure evaluation of explicit predictions and held-out truth; no resource IO.
        "diagnostics.regression_evaluator",
        "diagnostics.labeled_regression_evaluator",
        # DB custody is checked before execution; local and worker artifact readers
        # receive only the validated model_id set for this exact run.
        "model.load_apply",
        # v0.7.8 parity with the Demo starter library. Each node below fits or
        # transforms already-authorized graph inputs in memory: data_egress_risk
        # is "none" and it opens no file, provider or model store. output.export
        # (data_egress_risk "full_data") stays unadmitted.
        "diagnostics.calibration_cv",
        # In-memory nested CV of a declared blend; opens no file, provider or model store.
        "diagnostics.blended_cv",
        "diagnostics.classification_evaluator",
        "selection.band_area",
        "model.group_calibration",
        "classification.plsda",
        "classification.apply_plsda",
        "classification.knn",
        "classification.apply_knn",
        "classification.simca",
        "classification.apply_simca",
        # v0.7.9: LDA fit for the Tapp starter. SVD and LDA application stay pending in Pro.
        "classification.lda",
        "model.hca",
        "model.dbscan",
        "model.mcr_als",
        "model.nmf",
        "model.efa",
        "model.ica",
        "model.parafac",
        "model.simplisma",
        "preprocess.clip_floor",
        "preprocess.emsc",
        "preprocess.osc",
        "preprocess.wavenumber_align",
        "preprocess.resample_grid",
        "preprocess.cosmic_ray",
        "synthesis.species",
        "synthesis.merge",
        "synthesis.blend",
        "transfer.ds",
        "transfer.pds",
        "transfer.sst",
        "transfer.sws",
        "transfer.apply_fitted",
        "time_series.moving_window",
        "time_series.trend_removal",
        "selection.nested_cv",
        "selection.cars",
        "selection.mcuve",
        "selection.spa",
        "selection.stability",
        "selection.compare",
        "analysis.compare_library",
        "output.contour",
    }
)

# Node admission alone does not qualify every composition in the starter library.
# Each listed starter has an end-to-end managed journey with retained evidence.
QUALIFIED_SCIENTIFIC_TEMPLATES = frozenset(
    {
        "msc_reference_correction",
        "pca",
        "pls_calibration",
        "peaks",
        # Publication starters built only from admitted nodes. Each runs on its
        # server-local bundled example through Pro admission in
        # spectra-server/tests/test_pro_publication_starters.py.
        "oland-grassland-pca",
        "anton-532-publisher-fold-pls",
        "pub-eriklioglu-2023-sugar-source",
        "pub-gaviria-salazar-2023-stream-doc",
        "pub-kok-2026-phbv-fructose",
        "pub-nepper-davidsen-2024-kelp-mir",
        "pub-nepper-davidsen-2024-kelp-nir",
        "pub-parrott-2022-probe-transfer",
        "pub-wang-2026-fuel-freezing-point",
        "pub-wang-2026-fuel-t10",
        "pub-wu-2026-river-nitrogen",
        "pub-aw-2019-drosophila-nir",
        "pub-beech-2026-leaf-pca",
        "pub-chen-2025-tobacco-ph",
        "pub-coffee-2025-drying-moisture",
        "pub-flanagan-2025-pharmaceutical-peaks",
        "pub-homemade-soil-2025-organic-matter",
        "pub-kusumiyati-2021-cucurbitaceae-water",
        "pub-peng-2021-walnut-moisture",
        "pub-samadi-2020-feed-ndf",
        "pub-agussabti-2020-cocoa-moisture",
        "pub-erasmus-2021-turmeric-lead-chromate",
        "pub-fornasaro-2020-adenine-cau",
        "pub-fornasaro-2020-adenine-sau",
        "pub-holman-2026-locust-phase",
        "pub-klaverdijk-2025-yeast-ethanol",
        "pub-lange-2025-glucose-anton-785",
        "pub-lange-2025-glucose-kaiser",
        "pub-lange-2025-glucose-metrohm",
        "pub-lange-2025-glucose-mettler-toledo",
        "pub-lange-2025-glucose-tec5",
        "pub-lange-2025-glucose-timegate",
        "pub-lange-2025-glucose-tornado",
        "pub-li-2022-organic-compounds",
        "pub-munawar-2020-soil-nitrogen",
        "pub-nocera-2026-nitrate",
        "pub-ospina-rozo-2022-beetle-heating",
        "pub-parastar-2020-chicken-freshness",
        "pub-tapp-2003-olive-oil",
        "pub-xie-2023-nanoplastics",
        # Generic starters, v0.7.8 parity with Demo. Each composes only admitted
        # nodes; spectra-server/tests/test_pro_starter_parity.py runs every one
        # through Pro admission on its example data. Starters that need
        # output.export (preprocessing, simplisma, supervised_data_preparation)
        # stay pending qualification.
        "b7_b10_ward_partial_replication",
        "bilinear_mixture_synthesis",
        "calibration_transfer",
        "classification_plsda",
        "clustering_comparison",
        "efa_analysis",
        "emsc_reference_correction",
        "harmonized_nonnegative_spectra",
        "hierarchical_clustering",
        "ica_decomposition",
        "knn_classification",
        "mcr_als",
        "nested_cv_validation",
        "nmf_mixture_decomposition",
        "osc_target_orthogonal_correction",
        "parafac_multiway",
        "peak_guided_pls",
        "raman_processing",
        "representative_calibration",
        "simca_classification",
        "synthetic_ftir_benchmark",
        "variable_selection_comparison",
        "variable_selection_pls",
        "vip_assisted_pls",
    }
)

ScienceOperation = Literal["read", "write", "execute"]
_provider: Callable[..., Awaitable[None]] | None = None
_creator: Callable[..., Awaitable[Any]] | None = None
_candidates: Callable[..., Awaitable[list[int]]] | None = None


def set_scientific_access_provider(provider=None, creator=None, candidates=None):
    global _provider, _creator, _candidates
    _provider, _creator, _candidates = provider, creator, candidates


async def require_scientific_access(
    session: AsyncSession,
    user_id: int,
    project_id: int | None,
    operation: ScienceOperation = "read",
    *,
    resource_owner_id: int | None = None,
) -> None:
    if uses_managed_project_access():
        if _provider is None or project_id is None:
            raise HTTPException(404, "Authorized project required")
        try:
            await _provider(session, user_id, project_id, operation)
        except HTTPException as exc:
            raise ScientificAccessDenied(exc.status_code, detail=exc.detail) from exc
    else:
        if resource_owner_id is not None and resource_owner_id != user_id:
            raise HTTPException(404, "Resource not found")
        if project_id is not None:
            from spectra_sherpa.app.api.deps import require_project

            await require_project(project_id, user_id, session)


async def create_managed_project(session, user_id, payload):
    if not uses_managed_project_access():
        return None
    if _creator is None:
        raise HTTPException(503, "Project creation is unavailable")
    return await _creator(session, user_id, payload)


async def scientific_project_ids(session, user_id) -> list[int] | None:
    if not uses_managed_project_access():
        return None
    if _candidates is None:
        return []
    return await _candidates(session, user_id)
