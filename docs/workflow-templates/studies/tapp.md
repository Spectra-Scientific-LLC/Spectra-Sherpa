# Olive oil origin

**Does the classifier recognize a new oil or another scan of a familiar oil?**

[Tapp, Defernez & Kemsley (2003), J. Agric. Food Chem. 51, 6110–6115, Figure 3](https://doi.org/10.1021/jf030232s) · [Method guide](../../chemometrics/classification.md)

## What the paper studied

The authors classified country of origin from olive oil infrared spectra using PLS scores and linear discriminant analysis. Figure 3 shows performance by factor count.

## What Sherpa runs

The worksheet fits the entire collection. Read the separate paired validation below for the origin comparison.

### Tapp 2003 · Olive oil origin (ATR-FTIR)

**Partially reproduced** · [Olive oil origin · ATR-FTIR](https://csr.quadram.ac.uk/example-datasets-for-download/) · 120 bundled rows before selection

| Measure | Paper | Sherpa |
| --- | --- | --- |
| Separate CV · Figure 3 at eight factors | ≈113/120 | 113/120 |
| Separate CV · page 6113 text | 115/120 | 113/120 |

## Which result belongs to the worksheet?

Select **Partially reproduced** and open **Tapp 2003 · Olive oil origin (ATR-FTIR)**.
The [Quadram archive](https://csr.quadram.ac.uk/example-datasets-for-download/) contains duplicate measurements of 60 oils.
The starter uses all 570 absorbance channels from about 799 to 1897 cm⁻¹.
The worksheet fits **PLS-DA → Apply Fitted PLS-DA → LDA** on all 120 spectra. Applying the
fitted PLS-DA gives LDA the training scores together with the identity of their projection.
Both models receive the country labels. The LDA training results describe
calibration only. Running this worksheet does not perform cross-validation.

**Separate publication evidence.** The partial status refers to the eight-factor study below.
Each of 60 folds holds out one oil. Both models are refitted on the remaining 118 spectra.
Sherpa uses four country indicators, training-set centering without scaling, eight SIMPLS factors
and equal-prior LDA with pooled Mahalanobis distance.

**113 of 120 spectra were correct (94.17%).** This agrees with the approximate eight-factor
point in [Tapp et al. (2003), Figure 3](https://doi.org/10.1021/jf030232s).
Page 6113 reports 115/120 (96%). Neither SIMPLS nor a separate NIPALS calculation reached
115 in the sweep of 1–30 factors. The paper does not identify the exact PLS algorithm.
The first maximum in Sherpa was at seven factors, with a tie at eight. The complete curves differ.

| Origin | Correct spectra | Total spectra |
| --- | ---: | ---: |
| Greece | 20 | 20 |
| Italy | 33 | 34 |
| Portugal | 16 | 16 |
| Spain | 44 | 50 |

Both measurements were correct for 56 oils, one for one oil and neither for three.
The figure was read from plotted markers, not a numerical table. The authors selected the factor
count on this same validation curve. The result does not estimate performance on an external cohort.
Cultivar and origin may be confounded.

The [held-out decisions](../tapp-decisions.csv) record fold membership by oil. For each oil,
its two source columns form the validation pair and all other oils form the training set.
No oil occurs on both sides of a split. Compare the [factor sweep](../tapp-factors.csv)
with Figure 3. These files describe only the original data and fixed study protocol.

## What to inspect and why it matters

Six of the seven incorrect spectra are Spanish. Inspect errors by oil before interpreting a percentage computed over spectra.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
