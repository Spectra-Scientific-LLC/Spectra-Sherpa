# Anton 532 publisher-fold replay

**Fold replay only.** All 270 spectra match the bundled Anton 532 view. The
original acquisition files independently identify 54 wells with five scans
each. Sherpa's specimen-independence check verified that every well stayed
inside one publisher fold. Fold sizes were 50, 55, 55, 55 and 55. Fold 0
contains the deposit test partition and fold 1 contains the deposit validation
partition. Folds 2–4 cover the deposit training partition. This is pooled
out-of-fold evaluation across the whole cohort, with no independent holdout.
[Paper, §2.2.1](https://doi.org/10.1016/j.saa.2025.125861)

| Analyte | Paper Table 2 R² | Sherpa SIMPLS R² | Author-solver control R² | Sherpa printed match |
| --- | ---: | ---: | ---: | --- |
| Glucose | 0.87 | 0.867856 | 0.857579 | Yes |
| Sodium acetate | 0.43 | 0.424845 | 0.437322 | No |
| Magnesium sulfate | 0.87 | 0.870986 | 0.872779 | Yes |

Round once to two decimals with ties away from zero for Table 2. The replay uses
the saved Anton 532 notebook settings. It crops to the instrument's
300–3,500 cm⁻¹ range, fits the notebook's scatter correction with a
negative-intensity penalty and a mean reference calculated from the
training spectra of each fold, and applies the 25-point, order-1
Savitzky–Golay first derivative. Each fit uses eight components, scaling
and all three responses. The helper reproduces the notebook preprocessing
locally. Sherpa's canonical PLS fit and apply nodes use SIMPLS. The control
uses the same preprocessed inputs with scikit-learn's PLSRegression, the
estimator in the notebook. The control also differs from the table.
The hyperparameter search and original software environment were not replayed.
The report records NumPy 1.26.4, SciPy 1.17.1 and scikit-learn 1.9.0.
[Original Anton 532 notebook](https://git.tu-berlin.de/bvt-htbd/kiwi/tf3/raman-and-nir/-/blob/09f14097ab64fff104a75bcf7886530f4b4008b2/notebooks/partial_least_squares/pls_on_anton_532.ipynb)

## Run locally

Use a checkout with the bundled Anton 532 Git LFS member hydrated. Obtain
the pinned author CSV and original well files from the links below and
leave them outside the repository. The script checks the author CSV, bundled
member and 532 nm acquisition-file hashes. It prints the aggregate comparison
and saves a local receipt with the exact train and validation membership,
input digests and per-spectrum predictions. It reopens the receipt and checks
the prediction digests against Sherpa's emitted run outputs.
[Publisher CSV](https://git.tu-berlin.de/bvt-htbd/kiwi/tf3/raman-and-nir/-/blob/09f14097ab64fff104a75bcf7886530f4b4008b2/raman_and_nir/raw_data/data_as_csv/anton_532.csv) · [Original well files](https://git.tu-berlin.de/bvt-htbd/kiwi/tf3/raman-and-nir/-/tree/09f14097ab64fff104a75bcf7886530f4b4008b2/raman_and_nir/raw_data/mock_experiments/anton_paar/v_well)

```console
python scripts/reproduction/anton_532/replay.py /path/to/anton_532.csv /path/to/v_well \
  --local-receipt /path/to/anton-532-receipt.json
```

The retired single-response starter returned Q² 0.839 on 215 scans and four folds. The publication starter uses all 270 scans and the three publisher responses. The catalog applies the published absolute R² tolerance of 0.03. The stricter 0.005 check remains recorded for comparison with printed precision.
