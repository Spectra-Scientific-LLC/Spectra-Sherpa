# Artificial single-step measurement example

These files exercise software import, identity joins and grouped PLS validation.
They are **not measured fab data, an optical simulation, or metrology
qualification**. Smooth algebraic basis functions produce arbitrary signal
values correlated with an artificial response labeled `thickness_nm`.

The multi-wafer case has 12 example wafers with four sites each. The one-wafer
case has four sites and supports exploration without an unseen-wafer claim.
Both contain one measurement step, `002`, with wavelength coordinates in nm.
Reference rows deliberately appear in reverse measurement order to exercise
the exact-ID join. Chamber effects, process-step joins and model maintenance
are outside this fixture.

From a source checkout with its Python environment installed:

```bash
spectra-sherpa prepare-measurements \
  --spectra examples/single_step_measurements/multi-wafer-spectra.json \
  --measurements examples/single_step_measurements/multi-wafer-measurements.csv \
  --references examples/single_step_measurements/multi-wafer-references.csv \
  --measurement-column measurement_id --specimen-column wafer_id \
  --step-column measurement_step --step 002 \
  --target thickness_nm --target-units nm \
  --annotation lot_id --annotation site_id --annotation metrology_tool \
  --output prepared-example.json
```

Upload `prepared-example.json` through My Dataset. Check Data View, the shared
wavelength axis and the target units separately from the plot. Choose
`thickness_nm` as the continuous response and `specimen_id` under Groups, then
explicitly bind this source to a PLS calibration workflow. Use a grouped split;
the default row-selecting Kennard–Stone split cannot hold repeated wafers apart.
A named group holdout can reserve `wafer-011` and `wafer-012`; all earlier wafers
form the development population. Inspect training fit, grouped development
cross-validation and held-out results separately. The test journey uses the
production PLS template with that explicit grouped split.

For the one-wafer case, an exploratory PLS fit can use a manually declared
component count without a held-out split. Its calibration comparison describes
the fitted observations; grouped development CV is unavailable with one
independent wafer, and no unseen-wafer claim is available.

For a stricter lot-level design, explicitly select `lot_id` as the specimen
column when preparing the source, and choose a validation design that holds
complete lots together. Four independent sites do not become four independent
wafers merely because each has its own measurement ID.

No reference-method uncertainty, gauge R&R, confidence interval or operational
fitness is established by these example values. Any displayed model statistics
describe this artificial software fixture only. Do not substitute these files
for real representative measurements when evaluating a scientific claim.

`manifest.json` records the fixed seed, limitations, file hashes and CC0-1.0
license for the generated example data. Reproduce the six input files with:

```bash
python scripts/generate_measurement_step_example.py /tmp/new-empty-example
```

The generator refuses a nonempty destination. Its code follows the repository's
source license; the generated numeric example data is dedicated under CC0-1.0.
