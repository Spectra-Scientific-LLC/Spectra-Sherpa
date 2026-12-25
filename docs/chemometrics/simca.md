# SIMCA QC

!!! abstract "Summary"
    SIMCA: class-modeling for quality control — "is this sample consistent with the reference material?" Each class gets its own model, and "none of the above" is a valid answer.

SIMCA (Soft Independent Modeling by Class Analogy) models whether a sample is consistent with one or more reference classes. Unlike discriminant methods, each class gets its own PCA model and its own acceptance region — SIMCA can answer "none of the above," which is exactly what QC needs.

## Use SIMCA QC For

- acceptance testing (is this raw material the material we qualified?)
- outlier screening
- reference-class monitoring
- detecting samples that do not belong to known classes

## When to Prefer Something Else

- You want maximum separation between well-sampled, balanced classes: consider PLS-DA and compare held-out performance; it is not universally better.
- Classes are defined by one or two samples: SIMCA class models need enough members to estimate within-class variance; a class built from three spectra is a suggestion, not a model.

## Core Diagnostics

Open the acceptance plot. Each point shows a sample relative to its nearest
class model. Check the full set of accepted classes when models overlap.
A class accepts a sample only when **both** normalized distances are at most 1.

| Example T² / limit | Q / limit | Decision for this class |
| --- | --- | --- |
| 0.80 | 0.65 | Accepted. Both distances fall within the limits. |
| 1.30 | 0.65 | Rejected. Check whether the class includes the expected range of grades or lots. |
| 0.80 | 1.30 | Rejected. Inspect the spectrum for unexpected bands, contamination or a measurement fault. |

## Choosing Settings

1. Assemble representative reference lots and a separate challenge set of
   plausible substitutes. Keep repeated scans of each lot together if you
   need to assess new lots.
2. Compare **Number of Components per Class** of 1, 2 and 3 where sample sizes
   permit. One requested count applies to every class. Check each class
   separately for genuine members rejected and substitutes accepted.
3. Start with **Confidence Level** 0.95. Raising it usually widens the limits.
   This can recover genuine members while admitting more substitutes. The
   level alone cannot predict the fraction of future lots accepted.
4. Record **Critical-Limits Method**. The default `ddmoments` estimates limits
   from the calibration distances. Use `classical` when reproducing a method
   that used classical limits. Reassess both errors if you change methods.

Freeze the settings before testing on fresh lots. For example, if a wider
limit recovers two genuine lots but admits a substitute previously rejected,
check the permitted false-acceptance rate before adopting it.

## Interpretation

A sample can be accepted by one class, multiple classes, or no class. For QC, an unassigned sample is often scientifically important and should not be forced into the nearest class without review. Multiple acceptance usually means overlapping class models — inspect whether the classes are genuinely distinct before trusting either assignment.

SIMCA reports own-class acceptance sensitivity plus unassigned and multiple-acceptance rates. Specificity is reported as unavailable unless a representative challenge population is bound — without genuine non-members, "how often does it correctly reject?" has no honest answer.

## Further reading

- S. Wold and M. Sjöström, *SIMCA: a method for analyzing chemical data in terms of similarity and analogy*, in *Chemometrics: Theory and Application*, ACS Symposium Series 52 (1977) 243–282.
- S. Wold, *Pattern recognition by means of disjoint principal components models*, Pattern Recognition 8 (1976) 127–139.
