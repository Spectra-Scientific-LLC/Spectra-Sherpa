# Anton 532 publisher-fold PLS

The template evaluates the bundled Lange et al. 532 nm Raman reference cohort. Each spectrum receives one out-of-fold prediction. All scans of a well stay together. The reference for multiplicative scatter correction is fitted independently on each training partition. The subsequent first derivative and scaled eight-component PLS fit use the published settings.

The validation output compares pooled R² separately for each of the three responses with Table 2 and retains fold membership and predictions. The absolute tolerance is 0.005. A match for glucose does not imply that every response matched or that the workflow performed an independent test.
