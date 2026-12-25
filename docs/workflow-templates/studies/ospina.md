# Heating of beetle wing covers

**Can reflectance alone explain temperature rise?**

[Ospina-Rozo et al. (2022) Integrative Organismal Biology 4:obac036](https://doi.org/10.1093/iob/obac036) · [Method guide](../../chemometrics/pls.md)

## What the paper studied

ΔT5 ~ solar-weighted absorptivity (100 − R − T) + elytron size, linear model, 56 elytra.

## What Sherpa runs

Integrate reflectance from 700 to 1400 nm by the trapezoidal rule without subtracting a baseline. Fit a straight line to this area on a random 75% subset (seed 42). Read R² on the remaining 25%.

### Ospina-Rozo 2022 · Beetle NIR heating vs reflectance

**Comparison differs** · [Beetle](https://doi.org/10.5061/dryad.7wm37pvx4) · 56 bundled rows before selection

| Measure | Paper | Sherpa |
| --- | --- | --- |
| ΔT5 NIR model R² | 32 % | reflectance band only: R² −0.01 |

The starter uses reflectance alone. The catalog contains separate transmittance measurements. Their presence does not establish matching specimens, orientation, elytron size or the solar weighting required by the published model.


## What to inspect and why it matters

Two samples with equal reflectance can transmit different fractions of the incident light. Absorptivity requires both measurements on the same specimens, and solar weighting requires a matching irradiance spectrum.

[All studies](../publications.md) · [Metric definitions](../../chemometrics/quick-reference.md#metrics-at-a-glance)
