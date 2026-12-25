# Published studies re-run in Sherpa

!!! abstract "Summary"
    Starters that re-run published chemometric studies on their bundled datasets, grouped by agreement, with the numbers side by side.

For a first example, [check the Öland grassland study](../onboarding/index.md#2-open-the-grassland-study).
For another paper, open **Dashboard → My Project → New Analysis**, choose its agreement
category and select **Start**. Each publication starter uses the study's own data.

## How a study is classified

- **Reproduced**: every compared value matches the paper when rounded to the precision the paper prints, and nothing in the comparison remains open. The app labels this **Agrees with the reported result**.
- **Partially reproduced**: a value differs from the paper, only some claims match, or part of the study or its scoring remains open. Each starter says what differs and why.
- **Not reproduced**: the results differ in substance, or the paper's protocol cannot be formed from the paper and the bundled data. Each starter states the reason. The app labels this **Comparison differs**.

A close result is still marked partial when its numbers differ from the paper. Sherpa shows both values so you can judge the difference.

Unless explicitly marked as a separate study, numbers are what the starter produces on the bundled data. Ranges come from repeated random splits where the paper does not state its split. Automated tests run every publication starter on its bundled data. They pin the displayed headline numbers of the Klaverdijk, Kusumiyati, Fornasaro (cAu and sAu), Chen, Peng, Erasmus, Lange (Kaiser, tec5, Timegate and Anton 532) and Munawar starters. The Öland variance shares are checked by the existing Öland reproduction evidence. The Flanagan peak counts were matched by hand per spectrum against the paper's tables and are not regression-tested.

## Öland grassland PCA

The paper reports ten variance shares. The bundled workflow checks all ten
on 104 plots and 317 spectral bands. Matching the PCA leaves the species
distribution analysis untested. Find the starter under **Partially reproduced**.
[Read the comparison](../onboarding/index.md#4-read-the-comparison).

## Reproduced

| Study | Starter | Bundled dataset | Paper vs Sherpa |
| --- | --- | --- | --- |
| [Lange et al. (2025) Spectrochimica Acta A 334:125861](https://doi.org/10.1016/j.saa.2025.125861) | `pub-lange-2025-glucose-kaiser` | `prepared-bioprocess-analytes-kaiser` | Glucose R² (5-fold CV, PLS): paper 0.91 · Sherpa 0.908 |


Other observations outside a starter include Fornasaro (2020) colloidal-silver cAg@532 (normalized RMSEP 24 % vs 20.6 %) and solid-silver sAg@532 (29 % vs 28.1 %). Their bundles hold two acquisition methods in two files, and one-click examples load a single file.

## Partially reproduced

| Study | Starter | Bundled dataset | Paper vs Sherpa | What differs |
| --- | --- | --- | --- | --- |
| [Löfgren et al. (2026) Applied Vegetation Science](https://doi.org/10.1111/avsc.70060) | `oland-grassland-pca` | `prepared-dryad-grassland-hyspex-species-manual` | Variance shares within tolerance: paper 10 · Sherpa 10 / 10 | The species-distribution analysis remains untested. |
| [Chen et al. (2025) Data in Brief 64:112418](https://doi.org/10.1016/j.dib.2025.112418) | `pub-chen-2025-tobacco-ph` | `prepared-mendeley-tobacco-leaf-chemical-nir-manual` | pH validation RMSE: paper 0.0386 · Sherpa 0.0442 this run · 0.034–0.045 over 10 splits<br>pH validation R²: paper 0.871 · Sherpa 0.864 this run · 0.84–0.92 | RMSE is 14.5% higher in this run. Sherpa draws its own 70/30 split, so its samples can differ from the paper's. |
| [Flanagan & Glavin (2025) Scientific Data](https://doi.org/10.1038/s41597-025-04848-6) | `pub-flanagan-2025-pharmaceutical-peaks` | `prepared-pharmaceutical-ingredients` | Peaks matched (±3 cm⁻¹): paper 394 listed · Sherpa 370 / 394<br>Distinct peaks matched: paper 192 listed · Sherpa 186 / 192 | 24 listed peaks and 6 distinct peaks were not matched. Matching was done by hand. |
| [Lange et al. (2025) Spectrochimica Acta A 334:125861](https://doi.org/10.1016/j.saa.2025.125861) | `pub-lange-2025-glucose-tec5` | `prepared-bioprocess-analytes-tec5` | Glucose R² (5-fold CV, PLS): paper 0.85 · Sherpa 0.826 | R² rounds to 0.83. The paper's folds are not in the bundle, so the folds differ. |
| [Lange et al. (2025) Spectrochimica Acta A 334:125861](https://doi.org/10.1016/j.saa.2025.125861) | `pub-lange-2025-glucose-timegate` | `prepared-bioprocess-analytes-timegate` | Glucose R² (5-fold CV, PLS): paper 0.88 · Sherpa 0.860 | R² rounds to 0.86. The paper's folds are not in the bundle, so the folds differ. |

### Olive oil origin by ATR-FTIR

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

The [held-out decisions](tapp-decisions.csv) record fold membership by oil. For each oil,
its two source columns form the validation pair and all other oils form the training set.
No oil occurs on both sides of a split. Compare the [factor sweep](tapp-factors.csv)
with Figure 3. These files describe only the original data and fixed study protocol.

To verify the comparison, download the [Quadram olive oil archive](https://csr.quadram.ac.uk/example-datasets-for-download/)
and run `PYTHONPATH=src python scripts/verify_tapp.py /path/to/FTIRSpectraOliveOils.zip`
from the package root. This checks the bundled data against the source, refits the registered
PLS and LDA operations for each fold, compares all 120 decisions and checks both factor curves.

### Other studies

[Lange et al. (2025), Table 2](https://doi.org/10.1016/j.saa.2025.125861) report single-instrument PLS scores for Anton 532. The `anton-532-publisher-fold-pls` starter uses `prepared-bioprocess-analytes-anton-532`. Round each pooled R² once to two decimals, with ties away from zero. Glucose (0.86786 versus 0.87) and magnesium sulfate (0.87099 versus 0.87) match. Sodium acetate rounds to 0.42 versus 0.43. The five folds support replay only. Performance on new cultivations remains unknown.

[Fornasaro et al. (2020)](https://doi.org/10.1021/acs.analchem.9b05658) report normalized RMSEP of 13% for colloidal gold and 28% for solid gold. The `pub-fornasaro-2020-adenine-cau` and `pub-fornasaro-2020-adenine-sau` starters give 13.3% and 27.7% across 25 laboratory and level combinations, using `prepared-adenine-colloidal-gold` and `prepared-adenine-solid-gold`. No acceptance tolerance was established for the differences.

[Peng et al. (2021)](https://doi.org/10.1155/2021/9986940) report prediction R² 0.9865 and RMSEP 0.17 percentage points. The `pub-peng-2021-walnut-moisture` starter uses a local 102/34 split of the bundled kernels because original membership is unknown. Seed 42 gives R² 0.9900 and RMSEP 0.1666 percentage points. Across separate seeds 0–29, median R² was 0.9909 (range 0.9729–0.9954) and median RMSEP was 0.1325 percentage points (range 0.0928–0.2494). These overlapping splits measure sensitivity to allocation. They cannot establish independent validation.

[Kusumiyati et al. (2021), Table 1](https://doi.org/10.1016/j.dib.2021.107458) report raw water PCR. The [version 1 deposit](https://data.mendeley.com/datasets/k55b8mvs84/1) supplies 200 calibration and 100 prediction specimens. Its RAW_PRED_WC record identifies five PCs and mean centering. The `pub-kusumiyati-2021-cucurbitaceae-water` starter uses `prepared-mendeley-cucurbitaceae-fruits-visnir`. Prediction R² 0.824974 and RMSEP 0.894086 percentage points round to 0.82 and 0.89. Round once from full precision. The provider correlation rounds to 0.91 versus 0.90 in print. Dividing prediction sample SD by RMSEP gives 2.402318 and dividing by bias-corrected SEP gives 2.396994. Both round to 2.40. The published RPD formula remains unresolved. The prediction set spans six commodities, which account for most of the variation in water content. Predicting each commodity's calibration mean, without spectra, gives R² 0.870 and RMSEP 0.771 percentage points, better than this PCR model. In five of the six commodities the model predicts worse than that commodity's own average (within-commodity R² from −2.57 to −0.22). Chayote is the exception at 0.12. The pooled scores do not show prediction within a commodity.

[Klaverdijk et al. (2025), Table 1](https://doi.org/10.1007/s00216-025-05768-5) report ethanol RMSEC 3.67, RMSECV 4.34 and external RMSEP 4.36 mM. The `pub-klaverdijk-2025-yeast-ethanol` starter uses `prepared-yeast-bioreactor-fermentation` and gives RMSECV 4.15 mM on 38 rows from B1–B3. Venetian folds share batches. B4 was previously exposed and the starter does not run it. A separate replay gave 4.36 mM. Treat that value as exploratory and use fresh data for independent validation.

[Erasmus et al. (2021)](https://doi.org/10.1016/j.foodcont.2020.107714) describe linear baseline correction and normalization. The `pub-erasmus-2021-turmeric-lead-chromate` starter uses `prepared-turmeric-lead-chromate` and assumes a lower convex hull baseline, SNV and leave-one-out validation. With two PLS factors on 70 sample means, RMSECV is 1.008% w/w and Q² is 0.911 against a published RMSE of 0.993 and R² of 0.913. The paper does not identify the validation scheme or the baseline anchors, so the scores may measure different things.

[Munawar et al. (2020)](https://doi.org/10.1016/j.dib.2020.105469) report calibration statistics on 40 soils. The seven-component fit gives RMSEC 0.0427 against 0.04 in the paper. Calibration R² is 0.9092 against 0.87. The separate ten-fold CV branch gives Q² −0.2778. The authors did not report a CV score.

## Not reproduced

| Study | Starter | Bundled dataset | Paper vs Sherpa | Why |
| --- | --- | --- | --- | --- |
| [Agussabti et al. (2020) Data in Brief](https://doi.org/10.1016/j.dib.2020.105251) | `pub-agussabti-2020-cocoa-moisture` | `prepared-mendeley-cocoa-beans-moisture-fat-nir` | Moisture RMSE: paper 0.42 · Sherpa RMSECV 0.71 · RMSEC 0.53<br>R²: paper 0.88 · Sherpa Q² 0.69 | The authors removed Hotelling-T² outliers without listing them, so the published sample set cannot be re-created. |
| [Aw et al. (2019) Ecology and Evolution 9:1336–1343](https://doi.org/10.1002/ece3.4847) | `pub-aw-2019-drosophila-nir` | `prepared-dryad-drosophila-spc-nir-manual` | Triglyceride R² (independent set): paper 0.70 · Sherpa not available<br>Species accuracy: paper > 80 % · Sherpa not available | The bundled view carries no triglyceride values or species labels. |
| [Frontiers in Forests and Global Change (2026) 9:1782331](https://doi.org/10.3389/ffgc.2026.1782331) | `pub-beech-2026-leaf-pca` | `prepared-dryad-beech-leaf-second-derivative-nir-manual` | PC1 variance: paper 47.8 % · Sherpa 42.2 % (bundle) · 47.82 % (tree averages)<br>PC2 variance: paper 9.0 % · Sherpa 8.0 % (bundle) · 9.03 % (tree averages) | The bundled view keeps individual spectra without tree and symptom identifiers, so the paper's tree-level averages cannot be formed from it. |
| [Data in Brief (2025) 59:111436](https://doi.org/10.1016/j.dib.2025.111436) | `pub-coffee-2025-drying-moisture` | `prepared-mendeley-coffee-drying-ftnir-moisture` | Moisture R²: paper > 0.98 · Sherpa 0.58 (PC1 only)<br>RMSE (% w.b.): paper < 3.4 · Sherpa 11.4 (PC1 only) | Drying time is not in the bundled dataset, so the published covariate model (now expressible with Metadata Covariates) cannot be fitted. |
| [Holman et al. (2026) Journal of the Royal Society Interface](https://doi.org/10.1098/rsif.2026.0471) | `pub-holman-2026-locust-phase` | `prepared-locust-phase-hemolymph` | Macro F1 (I vs C): paper 91.6 (3.2) over 10 sample-level splits · Sherpa 86.6 (2.2) over 10 sample-level splits · 88.7 this spectrum-level split | The bundle keeps 3 of the 25 technical spectra per sample and the paper's baseline penalty and bootstrap LV procedure are not reported. |
| [Data in Brief (2025) 61:111840](https://doi.org/10.1016/j.dib.2025.111840) | `pub-homemade-soil-2025-organic-matter` | `prepared-mendeley-homemade-soil-om-tc-nir` | RMSEP (raw): paper 0.712 · Sherpa 0.917 this run · 0.75–1.03 over 30 splits<br>R² prediction: paper 0.78 · Sherpa 0.80 this run · 0.57–0.78<br>RMSEC: paper 0.618 · Sherpa 0.575 (median) | The paper does not say how its 30 % test set was chosen; its results match only the luckiest random splits. |
| [Lange et al. (2025) Spectrochimica Acta A 334:125861](https://doi.org/10.1016/j.saa.2025.125861) | `pub-lange-2025-glucose-anton-785` | `prepared-bioprocess-analytes-anton-785` | Glucose R² (5-fold CV, PLS): paper 0.64 · Sherpa 0.707 | Load Data drops the provider's validation rows from this bundle, so the template sees fewer samples than the paper, and the bundle carries no published fold_idx, so the folds differ. The bundle carries glucose only (a single-target PLS1 model), whereas the paper fits glucose, acetate and MgSO4 jointly (PLS2) and does not report its tuned filter settings. |
| [Lange et al. (2025) Spectrochimica Acta A 334:125861](https://doi.org/10.1016/j.saa.2025.125861) | `pub-lange-2025-glucose-metrohm` | `prepared-bioprocess-analytes-metrohm` | Glucose R² (5-fold CV, PLS): paper 0.85 · Sherpa 0.963 | Load Data drops the provider's validation rows from this bundle, so the template sees fewer samples than the paper, and the bundle carries no published fold_idx, so the folds differ. The bundle carries glucose only (a single-target PLS1 model), whereas the paper fits glucose, acetate and MgSO4 jointly (PLS2) and does not report its tuned filter settings. |
| [Lange et al. (2025) Spectrochimica Acta A 334:125861](https://doi.org/10.1016/j.saa.2025.125861) | `pub-lange-2025-glucose-mettler-toledo` | `prepared-bioprocess-analytes-mettler-toledo` | Glucose R² (5-fold CV, PLS): paper 0.67 · Sherpa 0.546 | Load Data drops the provider's validation rows from this bundle, so the template sees fewer samples than the paper, and the bundle carries no published fold_idx, so the folds differ. The bundle carries glucose only (a single-target PLS1 model), whereas the paper fits glucose, acetate and MgSO4 jointly (PLS2) and does not report its tuned filter settings. |
| [Lange et al. (2025) Spectrochimica Acta A 334:125861](https://doi.org/10.1016/j.saa.2025.125861) | `pub-lange-2025-glucose-tornado` | `prepared-bioprocess-analytes-tornado` | Glucose R² (5-fold CV, PLS): paper 0.87 · Sherpa 0.828 | Load Data drops the provider's validation rows from this bundle, so the template sees fewer samples than the paper, and the bundle carries no published fold_idx, so the folds differ. The bundle carries glucose only (a single-target PLS1 model), whereas the paper fits glucose, acetate and MgSO4 jointly (PLS2) and does not report its tuned filter settings. |
| [Li, Schmidt & Alstrøm (2022) Analyst 147:2238–2246](https://doi.org/10.1039/d2an00403h) | `pub-li-2022-organic-compounds` | `prepared-organic-compounds-raw` | Matching accuracy: paper reported in paper (contrastive network) · Sherpa 55 % (1-NN, random split) | Sherpa has no contrastive neural network, the paper's method. |
| [Nocera et al. (2026) Measurement 265:120429](https://doi.org/10.1016/j.measurement.2026.120429) | `pub-nocera-2026-nitrate` | `prepared-water-quality-ions` | Nitrate MAPE (mixtures, averaged spectra): paper 7.5 % · Sherpa not comparable<br>Band-area line on a random split: paper — · Sherpa RMSE 378 mg/L, R² 0.995 | The bundled view does not record which solutions are single-analyte and which are mixtures, so the paper's train-on-singles, test-on-mixtures design cannot be formed. |
| [Ospina-Rozo et al. (2022) Integrative Organismal Biology 4:obac036](https://doi.org/10.1093/iob/obac036) | `pub-ospina-rozo-2022-beetle-heating` | `prepared-dryad-beetle-reflectance-manual` | ΔT5 NIR model R²: paper 32 % · Sherpa reflectance band only: R² −0.01 | The bundle has reflectance but not transmittance, elytron size or the solar spectrum, which the published absorptivity model needs (Weighted Band Summary can compute it once those are supplied). |
| [Parastar et al. (2020) Food Control 112:107149](https://doi.org/10.1016/j.foodcont.2020.107149) | `pub-parastar-2020-chicken-freshness` | `prepared-mendeley-chicken-meat-authenticity-handheld-nir` | Fresh vs thawed test accuracy: paper 85.2 % (RSDE, OM) · Sherpa 76.6 % (PLS-DA, all modes) | Sherpa has no random subspace discriminant ensemble, the paper's classifier; the bundled view also lacks the recording-mode label. |
| [Samadi, Wajizah & Munawar (2020) Data in Brief](https://doi.org/10.1016/j.dib.2020.105211) | `pub-samadi-2020-feed-ndf` | `prepared-mendeley-animal-feed-quality-nir` | NDF R² (raw PCR): paper 0.757 · Sherpa ≤ 0.45 (calibration)<br>NDF RMSE: paper 3.665 · Sherpa ≥ 4.35 | Hotelling-T² outlier removal is described but the removed samples are not listed. |
| [Xie et al. (2023) Environmental Science & Technology](https://doi.org/10.1021/acs.est.3c03210) | `pub-xie-2023-nanoplastics` | `prepared-nanoplastics-individual` | Identification accuracy: paper 98.8 % (random forest) · Sherpa 90.0 % (kNN, k = 3) | Sherpa has no random forest classifier, the paper's method. |

## Studies without a starter

- **Georgiev et al. (2024) PNAS, 10.1073/pnas.2407439121** (sugar mixtures): an unmixing study with no regression to compare.
- **Integrative Organismal Biology (2026), 10.1093/iob/obag006** (bird plumage): the bundled view covers 700–2500 nm, while the published tables are 400–700 nm absorptance and 300–2500 nm solar absorptance.
