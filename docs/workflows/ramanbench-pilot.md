# RamanBench pilot for local Workbench

!!! abstract "Summary"
    Prepared views of three RamanBench datasets (ROD minerals, RaSPI plastics,
    olive–sunflower oil) for local Workbench, with their sources, licenses and
    the grouping to use for validation. Cite RamanBench and each original source.

This pilot uses the [RamanBench benchmark by Koddenbrock et al. (2026)](https://arxiv.org/abs/2605.02003) and its [pinned dataset mirror](https://huggingface.co/datasets/HTW-KI-Werkstatt/RamanBench/tree/cc7d4b4f90155d917e1ff4d161d7baf222aeacf9).
Cite RamanBench and the original source for each dataset you use.

| Dataset | Prepared views | Original source and data license |
| --- | --- | --- |
| ROD minerals | 219 measured spectra across the ten most populated exact native Raman-shift grids in the October 20, 2026 snapshot. Each view keeps its original ROD record IDs and available mineral annotations. | [El Mendili et al. (2019), Raman Open Database](https://doi.org/10.1107/S1600576719004229), [CC0 dedication](https://solsa.crystallography.net/rod/). |
| RaSPI plastics | 396 processed spectra across two reported laser groups, with publisher spectrum IDs, specimen grouping and polymer targets. The publisher has 402 processed spectra. This pilot uses the RamanBench selection. | [Hogan et al. (2026)](https://doi.org/10.1038/s41597-026-07103-8), [Borealis deposit](https://doi.org/10.5683/SP3/8UQQQN), CC BY 4.0. |
| Olive–sunflower oil | 605 spectra, EVOO concentration in percent, acquisition groups and publisher partition labels. | [Picouet (2023)](https://doi.org/10.57745/DOGT0E), Etalab Open Licence 2.0. |

For RaSPI, the original metadata table contains laser codes 523 and 633 nm.
The publication describes 532 and 633 nm. The pilot groups by the deposited
codes and preserves them as reported. Use the shared specimen group when
splitting repeated measurements, including across the laser views. For oil,
two acquisition groups span both publisher calibration and prediction roles.
Check independence before making a held-out performance claim.

To prepare the local files, save the following sources under the listed names
in one directory. The preparation script verifies each file's SHA-256 before
reading it.

| Save as | Download |
| --- | --- |
| `rod.zip` | [RamanBench original ROD ZIP](https://huggingface.co/datasets/HTW-KI-Werkstatt/RamanBench/resolve/cc7d4b4f90155d917e1ff4d161d7baf222aeacf9/rod_minerals/snapshot/rod_all_2026-10-20.zip) |
| `raspi.parquet` | [RamanBench RaSPI table](https://huggingface.co/datasets/HTW-KI-Werkstatt/RamanBench/resolve/cc7d4b4f90155d917e1ff4d161d7baf222aeacf9/raman_spi/data/train-00000-of-00001.parquet) |
| `RaSPI_metadata.tab` | [Borealis spectrum metadata](https://borealisdata.ca/api/access/datafile/1018849) |
| `RaSPI_processed.tab` | [Borealis processed spectra](https://borealisdata.ca/api/access/datafile/1280693) |
| `ramanbench-oil.parquet` | [RamanBench oil table](https://huggingface.co/datasets/HTW-KI-Werkstatt/RamanBench/resolve/cc7d4b4f90155d917e1ff4d161d7baf222aeacf9/olive_sunflower_mixtures/data/train-00000-of-00001.parquet) |
| `publisher-oil.csv` | [Picouet's publisher table](https://entrepot.recherche.data.gouv.fr/api/access/datafile/164617) |

From the SpectraSherpa checkout, run the preparation script with SpectraSherpa
and PyArrow installed in the preparation environment.

```sh
python scripts/prepare_ramanbench.py /path/to/sources /path/to/new-output
```

In local Workbench, open **Data > Upload** and add each generated CSV you want
to inspect. Keep files with different Raman-shift grids in separate datasets.
Open them in **My Dataset**. The spectra files, targets and sample annotations
are available offline after preparation.
