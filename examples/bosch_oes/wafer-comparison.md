# Recover the experimental wafer comparison

This branch preserves the My Dataset comparison built on the [original public reader](https://github.com/Spectra-Scientific-LLC/Spectra-Sherpa/pull/156). It is an unmerged research snapshot. The [upload-to-report plan](https://github.com/Spectra-Scientific-LLC/Spectra-Sherpa/pull/207) describes further work.

Use a fresh checkout and disposable local profile. Keep the branch isolated from release and production environments. Install the checkout's Python dependencies and use `npm ci` in frontend. Follow the local development launch instructions for this checkout.

## Reconstruct the inputs

From the repository root, with a new data directory outside the checkout, run the [example helper](README.md).

```sh
python examples/bosch_oes/download_data.py "$BOSCH_DATA"
PYTHONPATH=src python examples/bosch_oes/verify_ingestion.py "$BOSCH_DATA" --report "$BOSCH_DATA/check.json"
```

The helper obtains the August 5 daily acquisition, process companion and two lookup dictionaries from [Zenodo 17122442](https://zenodo.org/records/17122442) and checks their published checksums. Keep instrument data, generated reports and project-specific interpretation files out of commits.

## What to preserve when porting

1. Upload Day_2024_08_05.nc and Process_data.nc to one dataset. Prepare the step catalog and open My Dataset. Check the matrix under Steps Selection.
2. Select Etch for two available wafers and Passivation for one. Removing one cell must leave both other selections intact. Check that group colors track the plot.
3. Compare three acquisitions per group with All spectra. Match transitions by direction and occurrence. Check that the wavelength trace uses the same frames as the comparison.
4. Save a snapshot and reopen it. Compare the retained source file, wafer, step and exact acquisition numbers. An example with three groups of three distinct acquisitions must stay at nine on reload. Test the whole-interval option separately.

The entry points are DataContent.vue, ProcessingStepFilter.vue, BoschStepMatrix.vue and useProcessingStepSelection.ts. The backend persists selections in time_series_portfolios.py. The data.portfolio_spectra node restores the selected acquisitions. Run the renderer and selection tests before adapting to a newer GUI. Actual dataset and end-to-end scientific qualification remain separate from component tests.
