# MCR-ALS and Curve Resolution

!!! abstract "Summary"
    MCR-ALS and curve resolution: separating mixture spectra into component spectra and concentration profiles without pure references. Requires the optional SpectroChemPy add-on.

Multivariate Curve Resolution by Alternating Least Squares estimates component spectra and concentration-like profiles from mixture data, without reference spectra for the pure components.

MCR-ALS, EFA, and SIMPLISMA run through the optional SpectroChemPy runtime: install with `spectra-sherpa[scp]` (see [Optional SpectroChemPy Nodes](../nodes/spectrochempy.md)).

## Use MCR-ALS For

- evolving mixtures
- overlapping spectral bands
- synthetic benchmark recovery
- reaction or process series where pure spectra are not directly observed

## When It Struggles

- Components with nearly identical spectra or perfectly correlated profiles — no constraint can separate what the data does not distinguish.
- Severe rank-deficient data (one component always hidden behind another).
- Small component counts assumed wrong: if the true system has four components and you fit three, the residuals carry the missing chemistry.

## Choosing Settings

For a reaction series, keep spectra in acquisition order. Start with
**MCR-ALS Curve Resolution**. Use PCA or evolving factor analysis (EFA) to
estimate how many independent patterns are visible. The fit initializes
internally. EFA and SIMPLISMA help investigate the data separately.

| Setting | Decision |
| --- | --- |
| **Number of Components** | Compare adjacent counts around the estimated rank. Inspect the residual spectra at each count. |
| **Non-negative Concentrations** | Keep enabled for physical abundances. Check whether the recovered profiles follow the expected reaction sequence. |
| **Non-negative Spectra** | Appropriate for positive absorbance contributions. A derivative spectrum has signed lobes, so forcing positivity can distort the recovered shapes. |
| **Spectra Normalization** | Euclidean norm gives each spectrum unit length. Maximum intensity sets its tallest peak to one. Either choice changes the scale of the profiles. |

## Outputs to Inspect

Suppose a two-component fit leaves a reproducible band midway through the
reaction. Compare three components using **Residuals**, **Pure Spectra** and
**Concentrations**. A new profile that rises then falls as that band appears
and disappears supports investigating an intermediate. If a fourth component
only splits an existing band between two nearly identical spectra, a lower
lack of fit alone gives little reason to keep it.

If the fit reaches **Maximum Iterations**, repeat with a higher limit while
holding **Convergence Tolerance** fixed. Compare the recovered shapes and
profiles. A stable solution can still have the wrong chemical interpretation.

With known mixtures, select **Validation Target** and **Validation MCR
Component** explicitly. Both counts start at one. Match the recovered
spectrum to the known species before comparing profiles. Component order
can change between fits, and normalized profiles need a separate calibration
to express concentration in physical units.

## Ambiguity

MCR solutions can be scaled, permuted, or locally ambiguous. A resolved "component spectrum" is defined only up to these transformations unless constraints and external knowledge pin it down. Interpret recovered profiles with chemical constraints, known references, and residual diagnostics rather than treating a single run as uniquely true. SpectraSherpa checks MCR-ALS against synthetic ground truth precisely because recovered profiles must be compared to something known before they are trusted on unknowns.

## Further reading

- W. H. Lawton and E. A. Sylvestre, *Self modeling curve resolution*, Technometrics 13 (1971) 617–633 — the original curve-resolution formulation.
- R. Tauler, *Multivariate curve resolution applied to second order data*, Chemometrics and Intelligent Laboratory Systems 30 (1995) 133–146.
- A. de Juan and R. Tauler, *Multivariate Curve Resolution (MCR) from 2000: progress in concepts and applications*, Critical Reviews in Analytical Chemistry 36 (2006) 163–176.
