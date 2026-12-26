# SpectraSherpa SDK

Use Python 3.11.5 through 3.14. For a [published version](https://pypi.org/project/spectra-sherpa-sdk/), install the numerical SDK in your notebook or application environment.

```bash
python -m pip install spectra-sherpa-sdk
python -m pip check
```

If your version is not yet on PyPI, run `python -m pip install ./sdk`
from the root of the corresponding source checkout. The SDK uses NumPy (1.26.4 or 2.x),
SciPy and scikit-learn. Python 3.13 and 3.14 require a compatible NumPy 2.x.
It can share an environment with `spectra-sherpa`.

Rows are samples and columns are features. Keep feature order, physical
coordinates, units and preprocessing consistent between training and prediction.
This example holds two observations out of a synthetic calibration.

```python
import numpy as np
import spectra_sherpa_sdk as ss

X = np.array([[1, 3, 2], [2, 5, 1], [1, 2, 5], [3, 4, 1],
              [2, 3, 4], [4, 1, 2]], dtype=float)
y = np.array([2., 4., 1., 3., 2., 5.])
Z = ss.normalize(X)  # Standard normal variate (SNV), independently per row
pca = ss.fit_pca(Z[:4], n_components=2, standardized=False, scaled=False)
print(pca.transform(Z[4:]))
model = ss.fit_pls(Z[:4], y[:4], n_components=1)
predictions = model.predict(Z[4:])  # rows by targets, even for one target
print(ss.validate.metrics(y[4:], predictions[:, 0]).as_dict())
```

- `normalize(X, method="scale", scale_method="area")` scales each row by
  its absolute sum. Other scale methods are `max` and `minmax`.
- `rubberband_correct(X, axis)` accepts strictly increasing or decreasing
  feature coordinates. Read `.corrected`, `.baseline` and `.anchor_indices`.
- `fit_pls` fits the exact requested SIMPLS component count and raises if
  that count cannot be identified. Pass `scale=True` to autoscale X and Y.
- `validate.make_split_plan(len(X), n_splits=3, groups=specimen_ids)`
  keeps replicate rows together. Fit each model on its training rows only.

This array interface does not manage sample identities, exclusions, axis
metadata, workflow execution or saved Workbench models. For those capabilities
install `spectra-sherpa` and use `spectra_sherpa.sdk`.

## Building from the repository

Run `python -m pip install ./sdk` from the repository root. The build takes
the numerical modules from the same checkout, redirects internal imports
and extracts the normalization functions without node registration. The
source archive produced by `python -m build sdk` includes those modules and
can be installed independently. Test an installed artifact with
`python -I -m unittest discover -s sdk/tests`.
