"""Portable LDA decision state. No estimator objects or training spectra."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy.special import expit, softmax

SERIALIZER = "spectrasherpa.model-artifact.lda/1"


@dataclass(frozen=True)
class LDAExtract:
    classes: list[str]
    coefficients: np.ndarray
    intercepts: np.ndarray
    priors: np.ndarray

    def _check(self) -> None:
        if (
            not isinstance(self.classes, list)
            or len(self.classes) < 2
            or not all(isinstance(label, str) and label.strip() for label in self.classes)
            or self.classes != sorted(set(self.classes))
        ):
            raise ValueError("LDA requires unique ordered class labels")
        count = len(self.classes)
        rows = 1 if count == 2 else count
        if (
            self.coefficients.ndim != 2
            or self.coefficients.shape[0] != rows
            or self.coefficients.shape[1] < 1
            or self.intercepts.shape != (rows,)
            or self.priors.shape != (count,)
        ):
            raise ValueError("LDA state dimensions disagree with class or feature count")
        for a in [self.coefficients, self.intercepts, self.priors]:
            if a.dtype.kind not in "iuf" or not np.isfinite(a).all():
                raise ValueError("LDA requires finite real-valued state")
        if np.any(self.priors <= 0) or not np.isclose(self.priors.sum(), 1.0, rtol=0, atol=1e-12):
            raise ValueError("LDA priors must be positive and sum to one")

    def to_artifact(self) -> tuple[dict[str, Any], dict[str, np.ndarray]]:
        self._check()
        return (
            {
                "model_type": "lda",
                "serializer": SERIALIZER,
                "classes": self.classes.copy(),
                "feature_count": self.coefficients.shape[1],
            },
            {
                "coefficients": self.coefficients.copy(),
                "intercepts": self.intercepts.copy(),
                "priors": self.priors.copy(),
            },
        )

    @classmethod
    def from_artifact(cls, metadata: dict, arrays: dict) -> LDAExtract:
        if metadata.get("model_type") != "lda" or metadata.get("serializer") != SERIALIZER:
            raise ValueError("Invalid LDA artifact serializer")
        if set(arrays) != {"coefficients", "intercepts", "priors"}:
            raise ValueError("Invalid LDA array set")
        out = cls(classes=metadata.get("classes"), **{key: np.asarray(v) for key, v in arrays.items()})
        out._check()
        if type(metadata.get("feature_count")) is not int or out.coefficients.shape[1] != metadata["feature_count"]:
            raise ValueError("Invalid LDA artifact feature count")
        return out

    def predict(self, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        self._check()
        x = np.asarray(X, dtype=np.float64)
        if x.ndim != 2 or x.shape[0] < 1 or x.shape[1] != self.coefficients.shape[1] or not np.isfinite(x).all():
            raise ValueError("LDA application requires a finite matrix with matching features")
        decision = x @ self.coefficients.T + self.intercepts
        if not np.isfinite(decision).all():
            raise ValueError("Nonfinite LDA discriminant")
        if len(self.classes) == 2:
            # Binary sklearn LDA saves the second class log odds versus the first.
            prob = expit(decision[:, 0])
            probabilities = np.column_stack([1 - prob, prob])
            idx = (decision[:, 0] > 0).astype(int)
        else:
            probabilities = softmax(decision, axis=1)
            idx = decision.argmax(axis=1)
        return np.asarray(self.classes, dtype=object)[idx], probabilities
