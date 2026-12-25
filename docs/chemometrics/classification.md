# Classification

Choose the decision you need before fitting a classifier.

| Question | Method |
| --- | --- |
| Which reference specimens resemble this one? | K-nearest neighbors (KNN) |
| Which known class best matches this spectrum across many correlated channels? | Partial least squares discriminant analysis (PLS-DA) |
| Can a linear boundary distinguish my classes using their shared within-class variation? | Linear discriminant analysis (LDA) |
| Is this sample consistent with any reference class? | [SIMCA](simca.md) |

Start with **KNN Classification** or **Classification (PLS-DA)** in Analysis
Starter. Bind one class label per observation. Check that each class has
independent specimens on both sides of the split. If all examples of one
class came from the same batch, collect more batches before claiming the
model distinguishes material from batch effects.

## KNN

Compare **Number of Neighbors (k)** of 3 and 5 on the same development folds.
With **Weight Function** set to uniform, every neighbor has one vote. If only
two training specimens represent a rare class in a binary problem with one
spectrum per specimen, that class can never win a five-neighbor majority.

Check **Neighbor Distances** and **Neighbor Indices** in the fit for duplicate
scans. Distance weighting gives nearby observations more influence, including
duplicates. **Autoscale Features** gives low-variance channels more influence
too. Compare the effect on noisy regions before keeping it.

## PLS-DA

PLS-DA predicts a response for each class using 0/1 reference columns. The
largest response wins. Start with two latent variables and compare adjacent
counts on the same development folds. Look for fewer errors in the classes
that matter while checking the cost to other classes.

For example, responses of 0.52 and 0.49 assign the first class. Reporting
52% confidence would be incorrect. Check T² and Q on application even for a
clear winner. An unfamiliar spectrum can trigger a domain warning and still
receive a label.

## LDA

Use **Train LDA Classifier** when a shared within-class covariance is plausible.
Choose empirical **Class Priors** if the training proportions represent expected
use. Equal priors give each class the same starting weight when sampling
proportions reflect the study design. Compare sensitivity and false positives
by class. Check the [classification nodes](../nodes/classification.md) for
requirements when applying LDA to fitted scores.

## SIMCA Classification

SIMCA builds class models and accepts samples based on distance to each class model. It is especially useful when class boundaries are better understood as acceptance regions rather than hard discriminant boundaries. See [SIMCA QC](simca.md).

## Validation for Classifiers

Read the confusion matrix for held-out or out-of-fold predictions. Check which
axis contains the reference classes. For each class, divide correct assignments
by the number of actual members to get sensitivity.

Suppose 95 of 100 specimens are grade A. Calling every specimen A gives 95%
accuracy and **zero sensitivity for grade B**. If missing B is costly, specify
a minimum B sensitivity before comparing settings and count the extra false
alarms among A specimens.

Verify which predictions entered the evaluator. It scores the labels supplied
to it, including training predictions if connected. See
[Designing validation](validation-design.md) for specimen grouping.

## What to Report

Always report the class order, confusion-matrix orientation, validation split, and whether any samples were unassigned.

## Further reading

- M. Barker and W. Rayens, *Partial least squares for discrimination*, Journal of Chemometrics 17 (2003) 166–173.
- R. G. Brereton and G. R. Lloyd, *Partial least squares discriminant analysis: taking the magic away*, Journal of Chemometrics 28 (2014) 213–225 — a clear-eyed assessment of PLS-DA's limits.
- T. M. Cover and P. E. Hart, *Nearest neighbor pattern classification*, IEEE Transactions on Information Theory 13 (1967) 21–27.
