# Import one measurement step with separate reference values

!!! abstract "Summary"
    Use `spectra-sherpa prepare-measurements` to join spectra, a measurement
    table and a separate reference-response table for one measurement step into
    a portable dataset, with the experimental unit mapped to `specimen_id` for
    grouped validation. Preparing data does not qualify a measurement method.

Use `prepare-measurements` when one spectral dataset has a separate measurement
table and a continuous reference response. It produces a portable dataset JSON
that you can upload through My Dataset. The existing loader, workflow nodes and
validation rules handle the prepared dataset.

The spectral source must contain one row per measurement, an explicit shared
spectral axis with units, and unique sample IDs matching the measurement table.
Use a supported canonical dataset file. A spectral matrix CSV can use a
`sample_id` column and numeric spectral-coordinate headers; check its inferred
axis and units before preparing it. Use a portable dataset when identifiers such
as `0001` must retain their lexical form. The source must be target-free and
unbound: prepare raw measurements before creating governed collections or
supervised analysis bindings.

For example, a measurement table might contain:

```csv
measurement_id,part_id,measurement_step,instrument
site-a,part-01,inspection-1,instrument-A
site-b,part-01,inspection-1,instrument-A
site-c,part-02,inspection-1,instrument-A
```

Keep the reference response in a separate table, joined by measurement ID:

```csv
measurement_id,reference_value
site-c,12.4
site-a,10.2
site-b,10.3
```

```bash
spectra-sherpa prepare-measurements \
  --spectra spectra.json \
  --measurements measurements.csv \
  --references references.csv \
  --measurement-column measurement_id \
  --specimen-column part_id \
  --step-column measurement_step \
  --step inspection-1 \
  --target reference_value \
  --target-units nm \
  --annotation instrument \
  --output prepared-measurements.json
```

The join uses exact IDs rather than row positions, so reordered reference rows
are safe. Both tables must contain exactly the source measurements from the one
selected step. Duplicate, missing or foreign IDs, mixed steps, blank specimen
IDs and non-finite reference values refuse preparation. Select the intended
step before preparing the input files; the command never silently drops rows.
The output path must be new, so an existing file cannot be overwritten.

The selected specimen column is retained and explicitly copied into typed
`specimen_id`. This is an experimental-unit declaration: measurements with the
same specimen ID are repeated observations of one independent specimen.
Choose a coarser identity when the scientific design requires holding out an
entire batch. Column names alone do not establish the scientific design.

Only the spectral source supplies predictors. The selected continuous response
and its declared units enter the typed target context and the matching typed
sample-table response column used by grouped source binding; unselected reference
columns are omitted. Only metadata columns selected with `--annotation` are
added alongside identity and measurement-step fields. The portable JSON retains
the preparation provenance and the dataset's typed axes and response. CLI imports
also retain the SHA-256 of each exact metadata/reference CSV byte snapshot;
the joined-content digest does not substitute for those file identities.

After uploading the prepared dataset:

1. Inspect **Data View** and the spectral plot independently. Check sample and
   specimen IDs, spectral-axis units, selected response and response units.
2. Select `specimen_id` under **Groups**, explicitly bind the source to the
   workflow, and use an existing PLS baseline with a grouped validation design.
3. Inspect retained development and held-out results separately. All sites from
   one specimen must stay together, including during development folds.

One-specimen data remains useful for exploration, but cannot support an unseen
specimen holdout claim. Preparation does not certify reference-method accuracy,
measurement uncertainty, gauge repeatability or fitness for operational use.
Record available reference evidence through the measured-sample editor, and
retain the limitation when it is unavailable. See
[validation and application](../chemometrics/validation-application.md).

## Explore imported process groups

For a direct portable dataset ZIP, use **Data → Load → Files or ZIP**. The
[Process selection matrix](process-selection.md) appears when typed metadata
records multiple processing steps or tools. Select material/batch, step, tool
and time groups before adding their spectra and aligned targets to My Dataset.
The same panel supports preliminary exploration on My Dataset; save membership
through its existing Data Portfolio controls before modeling.
