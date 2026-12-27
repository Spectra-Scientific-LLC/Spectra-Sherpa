# Aviation fuel blends

**Can the authors' own predictions of fuel properties be repeated from the spectra?**

[Wang (2026) Mendeley Data, V1](https://doi.org/10.17632/p8p6b6tjr5.1) · [Method guide](../../nodes/selection-validation.md)

## What was published

ATR-FTIR spectra of 50 sustainable aviation fuel blends with their physical properties, code and held-out predictions. Freezing point is measured for 33 blends. The deposit accompanies a manuscript that we could not identify, so the published values here come from the authors' result files.

## What Sherpa runs

Both starters remove 1600–2500 cm⁻¹, build two differently differentiated inputs, and average several models. Inner folds choose the averaging weights. Outer folds score the result, so no blend is predicted by a model that saw it.

### Wang 2026 · Aviation fuel freezing point (ATR-FTIR tree blend)

**Reproduced** · [Aviation fuel freezing point](https://doi.org/10.17632/p8p6b6tjr5.1) · 33 bundled rows before selection

| Measure | Published | Sherpa |
| --- | --- | --- |
| Freezing point R², held out | 0.9023 | 0.9023 |
| Freezing point RMSE, held out (°C) | 2.1379 | 2.1379 |

### Wang 2026 · Aviation fuel T10 (ATR-FTIR three-model blend)

**Partially reproduced** · [Aviation fuel properties](https://doi.org/10.17632/p8p6b6tjr5.1) · 50 bundled rows before selection

| Measure | Published | Sherpa |
| --- | --- | --- |
| T10 R², held out | 0.8329 | 0.8329 |
| T10 RMSE, held out | 0.5837 °C | 0.5836 °C |

## Assumptions we made

- The fold assignment, tree seeds and model settings are the authors'. We rewrote their method and did not run their code.
- Model settings are fixed at the authors' final values. Those values were chosen on the same samples, so both scores are optimistic.
- The authors' README says their manuscript, tables and result files do not fully agree. The numbers here are compared with the result files.
- The other properties were searched with a random optimizer that the starter does not repeat. In a separate replay with our own random search, R² was 0.95 to 0.97 for T90 and 0.92 to 0.96 for density, around the published 0.95 and 0.93.

## What to inspect and why it matters

The published split is a favourable one. With ten other random splits, the freezing-point model gave R² from 0.82 to 0.90, median 0.88. The T10 model gave 0.65 to 0.84, median 0.79. Change the random seed to see this. Many blends differ only in one additive, so expect larger errors on a new fuel.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
