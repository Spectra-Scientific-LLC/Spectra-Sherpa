# Changing an ATR probe

**Can four samples keep a calibration working after the probe changes?**

[Parrott et al. (2022) Analytical Methods 14:1889–1896](https://doi.org/10.1039/D2AY00116K) · [Method guide](../../nodes/preprocessing.md)

## What was published

Sixteen mixtures of acetone, ethanol and ethyl acetate were measured on seven combinations of spectrometer and ATR probe. The authors build a PLS model on one combination and use it on another. They compare direct standardization (DS), piecewise direct standardization (PDS) and spectral space transformation (SST).

## What Sherpa runs

Fit the acetone model on ten calibration mixtures of combination 4. Learn the change to combination 5 from mixtures 1, 2, 3 and 7. Predict the six test mixtures of combination 5 twice, without and with the transfer. The probe crystals differ in size, so SST also matches the overall signal size.

### Parrott 2022 · Calibration transfer between probes (ATR-FTIR SST)

**Reproduced** · [Solvent mixtures on seven probe set-ups](https://doi.org/10.15129/42fb0eac-a54a-4b63-85f5-4ed6c965144f) · 112 bundled rows before selection

| Measure | Published | Sherpa |
| --- | --- | --- |
| Acetone RMSEP, no transfer (% w/w) | 78.4 | 78.4 |
| Acetone RMSEP, scaled SST (% w/w) | 3.0 | 2.96 |

## Assumptions we made

- The seven files are labelled A to G. We read them as combinations 1 to 7, and the published errors confirm this.
- The starter shows one solvent and one change of probe. In a separate replay, all 147 errors in the paper's Table 3 agreed within 0.08 % w/w, and 140 of them agreed at the printed decimal.
- In the same replay, all 18 published SST errors in Table 4 matched, with and without scaling.
- Of nine DS errors, five matched, three differed by 0.1, and one was 1.2 instead of 1.6 % w/w. We have not found the cause.
- PDS was run with three local components. The paper sets a tolerance instead. The ranges overlap in all nine cases but are not identical.
- The supplementary tables on other choices of standards were not tried.

## What to inspect and why it matters

Compare the two evaluations. The test has six mixtures, so one poor prediction moves the error a lot. The mixtures also use only three solvents, so the result does not show how the method copes with an unknown component.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
