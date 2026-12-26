"""Array-based scientific tools from SpectraSherpa."""

from . import validate
from ._normalize import _normalize_dispatch as normalize
from .pca import PCAExtract, fit_pca
from .pls_core import PLSFit
from .pls_core import fit_simpls_exact as fit_pls
from .rubberband import RubberbandResult, rubberband_correct

__all__ = [
    "PCAExtract",
    "PLSFit",
    "RubberbandResult",
    "fit_pca",
    "fit_pls",
    "normalize",
    "rubberband_correct",
    "validate",
]
