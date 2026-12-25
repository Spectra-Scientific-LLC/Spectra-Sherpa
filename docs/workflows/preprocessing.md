# Preprocessing Spectra

Keep an unchanged branch for comparison. In **Preprocessing Pipeline**,
inspect a blank, repeat scans and samples at both ends of the intended range
after each step. Keep the steps that reduce unwanted variation while
preserving the differences you need to measure.

## Common Steps

| What you see | Try | What to verify |
| --- | --- | --- |
| Slowly varying background | **Baseline (Penalized LS)** | Broad analyte bands survive and blank regions approach the expected baseline. |
| Narrow random fluctuations | **Smooth** with Savitzky–Golay | Nearby bands remain resolved. Compare the weakest useful peak before and after smoothing. |
| Repeat scans differ mainly in offset and amplitude | **Normalize** with SNV | Replicates agree better and concentration differences remain visible. |
| Constant offset or sloping baseline obscures bands | **Derivative** | First derivatives remove constant offsets. Second derivatives also remove linear trends but can amplify noise strongly. |
| One spectral edge is saturated | Select a fixed usable region | The same interval is available in every future spectrum and retains diagnostic bands. |

![The same spectra before and after SNV](../assets/preprocessing-snv.png)

*Illustrative synthetic data. Left: raw spectra with offset and scale drift —
the same chemistry at different baselines. Right: after Standard Normal Variate
(SNV), each spectrum is centered and scaled to itself, so shape becomes
comparable. Preprocessing like this helps when the drift is physical (scatter,
path length), not chemical.*

## Practical Order

### Tune the baseline

For a curved Raman background, inspect isolated spikes first. The **Raman
Processing Pipeline** includes cosmic ray removal before baseline correction.
For ALS, compare **Lambda (Smoothness)** values of 10,000, 100,000 and
1,000,000 with asymmetry fixed. Larger values make the baseline smoother.
Check a broad reference band and a blank region together. A flexible baseline
can follow the band itself, while a rigid one can leave background curvature.
Inspect any convergence warning before comparing results.

### Match smoothing to the spectral grid

A Savitzky–Golay window of 11 points spans ten intervals. On a grid spaced
2 cm⁻¹ apart, that covers 20 cm⁻¹. If a close doublet merges, compare 5, 7
and 11 points at polynomial order 2. Use an odd window larger than the
polynomial order. For derivatives, keep the polynomial order at least as
high as the derivative order.

### Check what normalization removes

In a dilution series, peak heights may be the main concentration signal.
SNV centers each spectrum and divides by its own standard deviation. Two
spectra differing only by a positive multiplier then look identical. Compare
with the unchanged branch on the same development folds before keeping SNV.
Use [PCA](../chemometrics/pca.md) to see whether variation still follows
sample composition or mainly reflects instrument and batch.

## Leakage Awareness

Sample-wise Normalize (SNV, max, area or min–max) may precede a split with fixed
settings. Scale / Center learns column statistics: split first, fit on training
rows and apply the same fitted state to test rows. Within CV, fit inside each
training fold. Whole-cohort fitting can bias validation in either direction;
it does not prove that a particular score is optimistic.

For example, a fixed Savitzky–Golay window acts on each spectrum separately.
Choosing that window after inspecting test error still uses the test set for
development. Reserve an untouched set for the final assessment.

See [Preprocessing nodes](../nodes/preprocessing.md) for controls and
[Preprocessing and validation](../scientific-references/preprocessing-validation.md)
for examples and supporting studies.
