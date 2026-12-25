# Sugar mixtures

[Georgiev et al. (2024)](https://doi.org/10.1073/pnas.2407439121) · [Raman data](https://doi.org/10.5281/zenodo.10779223)

## What the paper tested

The authors used physics-constrained autoencoders to estimate component spectra and abundances. They report improved accuracy and robustness relative to conventional unmixing methods in their [benchmark experiments](https://pmc.ncbi.nlm.nih.gov/articles/PMC11551349/).

## What you can inspect

The bundled high- and low-signal-to-noise mixtures allow a separate [MCR-ALS investigation](../../chemometrics/mcr-als.md). Hold the rank and constraints fixed and inspect which recovered bands persist as noise increases. Align component order and scale before comparing profiles.

## Comparison limit

There is no matched autoencoder run or retained comparison score. A low reconstruction residual can coexist with incorrect component proportions. A regression score for total sugar would answer a different question.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
