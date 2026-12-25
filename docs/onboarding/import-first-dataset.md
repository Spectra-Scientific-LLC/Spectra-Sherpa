# Import Your First Dataset

Start with one file you recognize. Before fitting anything, check that
Sherpa shows the same number of spectra, the same axis and the same sample
names as your instrument software.

## 1. Choose the file

In a project, open **Data → Upload** and select **Load**. Choose a file.
For a multi-result file, select the measurement you intend to analyze.
For a CSV table, check whether each row is a spectrum or a point on a single curve.

## 2. Check the preview

| Check | Example | If it looks wrong |
| --- | --- | --- |
| Shape | 20 specimens scanned twice give 40 spectra. | If the count resembles the number of wavelengths, check the row and column orientation. |
| Horizontal axis | A Raman spectrum uses Raman shift, often in cm⁻¹. | Check the coordinate column and units against the instrument. |
| Sample identity | Two scans from one vial have different observation IDs but the same specimen ID. | Keep the shared specimen identifier for grouping during validation. |

Add the data to **My Dataset**. Open the saved entry and inspect one
recognizable spectrum. [Save a Data Portfolio](../workflows/data-import.md#build-a-portfolio-in-my-dataset)
to reuse a particular selection.

## 3. Choose a first analysis

- **Spectra alone** — [Explore patterns with PCA](../chemometrics/pca.md).
- **Lab measurements** — Match reference values by specimen ID, then [predict a property](../workflows/index.md#concentration-moisture-or-composition).
- **Known classes** — Check the class labels, then [identify materials](../workflows/index.md#material-identity).

??? question "My file contains several results or uses a vendor format"

    [Check your file type](../introduction/file-types.md) and the
    [detailed import guide](../workflows/data-import.md#upload-your-own-files)
    for supported variants, coordinate formats and export options.
