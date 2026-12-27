# Third-Party Notices

SpectraSherpa is released under the GNU Affero General Public License v3.0 (AGPL-3.0) — see `LICENSE`.  The Python and JavaScript distributions ship a number of third-party assets and datasets that retain their own copyright and licence terms.  This file enumerates them and their attribution requirements.

If you redistribute SpectraSherpa (in source or binary form), retain this file alongside `LICENSE`.

---

## Python runtime dependencies

SpectraSherpa's Python runtime dependencies are declared in `pyproject.toml` and installed transitively from PyPI.  Each is governed by its upstream licence; none are bundled inside this distribution's source tree.

- **h5py** — BSD-3-Clause, required for bounded native MATLAB v7.3/HDF5
  container admission. SpectraSherpa uses h5py only as a storage decoder; the
  scientific Eigenvector DataSet Object mapping remains in-tree and shared
  with MATLAB v5.

Notable optional dependency:

- **SpectroChemPy** (`scp` extra) — CeCILL-B Free Software Licence Agreement.  Opt-in only.  SpectraSherpa never bundles SpectroChemPy bytecode or source; the `scp` extra triggers an install from upstream's distribution. It enables the explicitly adapted EFA, MCR-ALS, and SIMPLISMA operations, not vendor-file readers.

Desktop HITRAN clients (pip installs continue to use the optional `hitran` extra):

- **HAPI / hitran-api 1.3.0.0** — MIT, HITRAN team. Desktop installers include
  the upstream notice and original source wheel.
- **HAPI2 / hitran-api2 0.2.2** — GNU GPL v3. Desktop installers include the
  upstream license and matching, unmodified source distribution. GPLv3 section
  13 permits combination with AGPLv3. The licenses of each part still apply.
  Retained sources, notices, version/hash manifest and rebuild directions are
  under the bundled backend's `third_party/hitran/` directory. See
  `desktop/README.md` for platform paths. No personal API key or downloaded
  HITRAN line list is added to the installer by this integration.

Bundled read-only parser source:

- **brukeropus 1.4.3 parser concepts** — Copyright © 2024 Josh Duran, MIT. SpectraSherpa adapts the OPUS directory, parameter, data, and status-block parsing described by upstream tag `v1.4.3`, commit `af5a508cef7de8089acd27a215d644ab451257dd`. The complete retained MIT notice is bundled at `THIRD_PARTY_LICENSES/brukeropus-MIT.txt`; source-tree detail is in `docs/attributions/brukeropus.md`. The DDE control surface is not included.
- **spc-io 0.2.1 parser concepts** — Copyright © 2023 CHARISMA H2020 project and IDEAconsult Ltd., MIT. SpectraSherpa cross-checks its native Galactic SPC layout and exponent handling against commit `855cf9bf08e847dc62759608b7b387e410af79ed`. The complete retained notice is bundled at `THIRD_PARTY_LICENSES/spc-io-MIT.txt`.
- **spc-parser 2.1.0 parser concepts and fixture corpus** — Copyright © 2021 cheminfo, MIT. SpectraSherpa cross-checks its native Galactic SPC layout and retains independently authored conformance fixtures from commit `f770e788bd553ac8ebe6c831b4619280d083016e`. The complete retained notice is bundled at `THIRD_PARTY_LICENSES/spc-parser-MIT.txt`; source-tree detail for both SPC references is in `docs/attributions/native-spc.md`.
- **spectrochempy-omnic 0.2.1 public reverse-engineering reference** — Copyright © 2025 LCS — Laboratoire Catalyse et Spectrochimie, Caen, France, CeCILL-B. SpectraSherpa's independently implemented bounded native OMNIC reader was cross-checked against tag `v0.2.1`, commit `2eb6b7d3964451d35eeb0c185cb99a0cc147c7cd`. No upstream source or binary is bundled or imported at runtime; source-tree detail is in `docs/attributions/native-omnic.md`.
- **renishawWiRE 0.1.16 parser concepts** — Copyright © 2022 T.Tian, MIT. SpectraSherpa adapts the read-only WDF chunk, spectrum, coordinate, and map metadata grammar from tag `0.1.16`, commit `b84cc3c23ee977ffd84d58a49e5a9d94260ed07c`. The complete retained MIT notice is bundled at `THIRD_PARTY_LICENSES/renishawWiRE-MIT.txt`; source-tree detail is in `docs/attributions/native-wdf.md`. The optional image/plot/export surfaces are not included.

---

## Bundled frontend assets (under `src/spectra_sherpa/static/`)

The compiled frontend ships as part of the Python wheel so that `pip install spectra-sherpa` produces a runnable local-first application without a separate Node.js build step.  The bundle includes:

- **Inter typeface** — Copyright (c) 2016–present The Inter Project Authors.  Licensed under the SIL Open Font License v1.1.  Source: <https://github.com/rsms/inter>.
- **PrimeIcons** — Copyright (c) PrimeTek Informatics.  Licensed under the MIT License.  Source: <https://github.com/primefaces/primeicons>.
- **KaTeX fonts** (KaTeX_AMS, KaTeX_Caligraphic, KaTeX_Fraktur, KaTeX_Main, KaTeX_Math, KaTeX_SansSerif, KaTeX_Script, KaTeX_Size, KaTeX_Typewriter) — Copyright (c) Khan Academy and other contributors.  Licensed under the MIT License.  Source: <https://github.com/KaTeX/KaTeX>.
- **Plotly.js** — Copyright (c) Plotly, Inc.  Licensed under the MIT License.  Source: <https://github.com/plotly/plotly.js>.
- **Vue.js, Vite, PrimeVue, Pinia, vue-router, and other JavaScript runtime libraries** — each licensed under the MIT License (or BSD-3-Clause in a small number of cases).  See `frontend/package-lock.json` in the source repository for the full transitive tree and per-package SPDX identifiers.

---

## Example and reference datasets

The reference pack contains **81 entries across 92 CSV files**.
Each row identifies a prepared view. Follow its title to the original source.
The [full credits and preparation notes](src/spectra_sherpa/data/release_reference_datasets/ATTRIBUTION.md),
[study citations](src/spectra_sherpa/data/release_reference_datasets/CITATIONS.md), [license texts](src/spectra_sherpa/data/release_reference_datasets/licenses/)
and [file checksums](src/spectra_sherpa/data/release_reference_datasets/examples.json) accompany the data. The [expected results](src/spectra_sherpa/data/release_reference_datasets/expected-results.json) are checked separately.
In installed packages, look under `spectra_sherpa/data/release_reference_datasets/`.

[RamanBench](https://github.com/ml-lab-htw/RamanBench) and
[raman_data](https://github.com/ml-lab-htw/raman_data) helped identify Raman
studies. The terms below refer to each original deposit. For Lange's Anton
532 nm data, the publisher fold assignments also carry a separate
[MIT notice](src/spectra_sherpa/data/release_reference_datasets/licenses/MIT-Lange.txt).

### NIR (32)

| Dataset and source | Provider | Terms | Files |
| --- | --- | --- | ---: |
| [Agricultural soil fertility · NIR](https://data.mendeley.com/datasets/h8mht3jsbz/1) | Munawar, Agus Arip | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Animal feed quality · NIR](https://data.mendeley.com/datasets/r6fjtx943d/1) | Munawar, Agus Arip | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Avocado benchtop NIR · SNV-preprocessed spectra](https://doi.org/10.5061/dryad.98sf7m0rj) | Peishih Liang | [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/legalcode.en) | 1 |
| [Beech leaf second derivative](https://doi.org/10.5061/dryad.m37pvmdgv) | Andrew Miles | [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/legalcode.en) | 1 |
| [Beetle](https://doi.org/10.5061/dryad.7wm37pvx4) | Laura Ospina Rozo | [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/legalcode.en) | 1 |
| [Beetle transmittance top](https://doi.org/10.5061/dryad.7wm37pvx4) | Laura Ospina Rozo | [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/legalcode.en) | 1 |
| [Beetle transmittance ventral](https://doi.org/10.5061/dryad.7wm37pvx4) | Laura Ospina Rozo | [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/legalcode.en) | 1 |
| [Bird dorsal plumage reflectance, normal–hemispherical NIR subset](https://doi.org/10.5061/dryad.fxpnvx13b) | Thomas Lee | [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/legalcode.en) | 1 |
| [Bird dorsal plumage reflectance, normal–normal NIR subset](https://doi.org/10.5061/dryad.fxpnvx13b) | Thomas Lee | [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/legalcode.en) | 1 |
| [Blackhawk Island seasonal canopy reflectance](https://data.ecosis.org/dataset/seasonal-canopy-spectra-and-traits--blackhawk-island--wi) | Adam Chlus, Philip A. Townsend | [PDDL-1.0](https://opendatacommons.org/licenses/pddl/1-0/) | 1 |
| [Cedar Creek and Minneapolis leaf litter, intact and ground views](https://doi.org/10.5061/dryad.hdr7sqvrk) | Shan Kothari, Sarah Hobbie, Jeannine Cavender-Bares | [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/legalcode.en) | 2 |
| [Chicken meat authenticity · handheld NIR](https://data.mendeley.com/datasets/cp2hdhkys3/6) | Geert van Kollenburg | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Cocoa bean moisture and fat · NIR](https://data.mendeley.com/datasets/7734j4fd98/1) | Agussabti, Agussabti | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Coffee drying moisture · FT-NIR](https://data.mendeley.com/datasets/7c6gx7rr6d/1) | Ordoñez Lozano, Kevy Sandrith | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Cucurbitaceae fruits · Vis–NIR](https://data.mendeley.com/datasets/k55b8mvs84/1) | Hadiwijaya, Yuda | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Dragon lizard](https://doi.org/10.5061/dryad.t34qq) | Kathleen R. Smith | [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/legalcode.en) | 1 |
| [Drosophila NIR spectra](https://doi.org/10.5061/dryad.324ch00) | Wen Chyuan Aw | [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/legalcode.en) | 1 |
| [Guava leaf infestation · Vis–NIR](https://doi.org/10.5061/dryad.tx95x6bbn) | Souradji Idrissou Bachirou | [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/legalcode.en) | 1 |
| [Herbarium resurvey · near-infrared spectra](https://doi.org/10.5061/dryad.z34tmpgpw) | Paul Kühn | [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/legalcode.en) | 2 |
| [Puerto Rico leaf reflectance · NGEE Tropics G-LiHT campaign](https://doi.org/10.15486/NGT/1495204) | Shawn Serbin; Ran Meng; Jin Wu; Kim Ely | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Puerto Rico relative leaf transmittance, screened 506–1901 nm](https://doi.org/10.15486/NGT/1495204) | Shawn Serbin; Ran Meng; Jin Wu; Kim Ely | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Rice leaf reflectance](https://doi.org/10.5061/dryad.p8pq7fq) | Hao Zhang | [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/legalcode.en) | 2 |
| [Scarab beetle reflectance · first batch](https://doi.org/10.5061/dryad.rv15dv4f7) | Laura Bibiana Ospina-Rozo | [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/legalcode.en) | 1 |
| [Sea cucumber representative NIR spectra, common native grid](https://doi.org/10.5061/dryad.n1066) | Xiuhan Guo | [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/legalcode.en) | 1 |
| [Seward Peninsula canopy reflectance, screened 350–1818 nm](https://doi.org/10.5440/1783190) | Shawn P. Serbin; Daryl Yang; Ran Meng; Andrew McMahon; Wouter Hantson; Daniel Hayes; Kim Ely | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Soil organic matter and total carbon · homemade NIR](https://data.mendeley.com/datasets/yt78nwnhbd/1) | Santasup, Natchanon | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Specialty coffee FT-NIR, green and roasted views](https://data.mendeley.com/datasets/nz2fr76trm/3) | Collazos-Escobar, Gentil Andres | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 2 |
| [Tabletop leaf drydowns · leaf spectra and water content](https://data.ecosis.org/dataset/tabletop-leaf-drydowns-to-relate-leaf-spectra-and-leaf-water--santa-barbara--ca-) | Jean Allen, Leander D. L. Anderegg, Dar Roberts, Anna T. Trugman | [PDDL-1.0](https://opendatacommons.org/licenses/pddl/1-0/) | 1 |
| [Tobacco leaf chemistry · NIR](https://data.mendeley.com/datasets/9z7dgdtggk/1) | chen, hexin | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Tree leaf girdling · Vis–NIR](https://doi.org/10.5061/dryad.d51c5b01n) | Chris Doughty | [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/legalcode.en) | 1 |
| [Walnut moisture](https://doi.org/10.5061/dryad.xksn02vfp) | Dan Peng | [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/legalcode.en) | 1 |
| [Kelp composition · near-infrared](https://doi.org/10.5281/zenodo.25598635) | Nepper-Davidsen, Jacob | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |

### VIS–SWIR reflectance (1)

| Dataset and source | Provider | Terms | Files |
| --- | --- | --- | ---: |
| [Öland grassland reflectance · HySpex](https://doi.org/10.5061/dryad.cfxpnvx9w) | Thomas Astor | [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/legalcode.en) | 1 |

### FTIR (6)

| Dataset and source | Provider | Terms | Files |
| --- | --- | --- | ---: |
| [Olive oil origin · ATR-FTIR](https://csr.quadram.ac.uk/example-datasets-for-download/) | Henri S. Tapp | [LicenseRef-Quadram-Attribution](https://csr.quadram.ac.uk/example-datasets-for-download/) | 1 |
| [PHBV fermentation · ATR-FTIR](https://doi.org/10.5281/zenodo.23724434) | Kok, Rudolph Louis | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Solvent mixtures on seven probe set-ups · ATR-FTIR](https://doi.org/10.15129/42fb0eac-a54a-4b63-85f5-4ed6c965144f) | Nordon, Alison | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Aviation fuel properties · ATR-FTIR](https://doi.org/10.17632/p8p6b6tjr5.1) | Wang, Gengxin | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Aviation fuel freezing point · ATR-FTIR](https://doi.org/10.17632/p8p6b6tjr5.1) | Wang, Gengxin | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Kelp composition · mid-infrared](https://doi.org/10.5281/zenodo.25598635) | Nepper-Davidsen, Jacob | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |

### UV-Vis (3)

| Dataset and source | Provider | Terms | Files |
| --- | --- | --- | ---: |
| [River water total nitrogen · UV-Vis](https://doi.org/10.5281/zenodo.24392503) | Wu, Cong | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Beet and cane sugar · UV-Vis-NIR](https://doi.org/10.5281/zenodo.8279071) | Eriklioglu, Hilmi | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Stream dissolved organic carbon · UV-Vis](https://zenodo.org/records/8015198) | Gaviria Salazar, Christian | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |

### Raman (39)

| Dataset and source | Provider | Terms | Files |
| --- | --- | --- | ---: |
| [Adenine colloidal gold](https://doi.org/10.5281/zenodo.3572359) | Fornasaro, Stefano | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Adenine on colloidal silver, 532 and 785 nm excitation](https://doi.org/10.5281/zenodo.3572359) | Fornasaro, Stefano | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 2 |
| [Adenine on solid silver, 532 and 785 nm excitation](https://doi.org/10.5281/zenodo.3572359) | Fornasaro, Stefano | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 2 |
| [Adenine solid gold](https://doi.org/10.5281/zenodo.3572359) | Fornasaro, Stefano | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Aged oils · Raman set 1a](https://data.mendeley.com/datasets/ctgg7k4m5g/2) | Gilbraith, William | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Aged oils · Raman set 2](https://data.mendeley.com/datasets/ctgg7k4m5g/2) | Gilbraith, William | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Bacteria · SERS (GNA)](https://github.com/erkankaratas-eng/sers-gna-bacteria/tree/1028526d22d499568c4baf135b8633b7aadb90b0) | Can Gulmus, Feyzanur | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Biocatalysis · high-throughput Raman (AXP)](https://huggingface.co/datasets/chlange/HTRamanBioCatalysisAXP/tree/e6fb0fbc19d71f70d19f19ee9664c1436749e2c6) | Lange, Christoph | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Bioprocess analytes · Anton Paar 532 nm](https://huggingface.co/datasets/chlange/RamanSpectraBioprocessAnalystesAnton532/tree/84761d16f33c086e7127f5162f5dcc9b72b3ad87) | Lange, Christoph | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Bioprocess analytes · Anton Paar 785 nm](https://huggingface.co/datasets/chlange/RamanSpectraBioprocessAnalystesAnton785/tree/ad5a3c7de8d4009e74d4d4623e53906daec8839c) | Lange, Christoph | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Bioprocess analytes · Kaiser RXN1](https://huggingface.co/datasets/chlange/RamanSpectraBioprocessAnalystesKaiser/tree/416eb7cad1592298c4500e70ef7d7e57b6829135) | Lange, Christoph | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Bioprocess analytes · Metrohm i-Raman Plus](https://huggingface.co/datasets/chlange/RamanSpectraBioprocessAnalystesMetrohm/tree/0dbc22c3a06ab1f743a4fecdec4877a9b36cd6f3) | Lange, Christoph | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Bioprocess analytes · Mettler Toledo ReactRaman](https://huggingface.co/datasets/chlange/RamanSpectraBioprocessAnalystesMettlerToledo/tree/2d474a03dc5a0bd9c753e39ae25abb6a347dc7fc) | Lange, Christoph | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Bioprocess analytes · tec5 MultiSpec](https://huggingface.co/datasets/chlange/RamanSpectraBioprocessAnalystesTec5/tree/440f59ed1bd93d57a6c712430030cd846159ddb1) | Lange, Christoph | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Bioprocess analytes · Timegate PicoRaman](https://huggingface.co/datasets/chlange/RamanSpectraBioprocessAnalystesTimegate/tree/4b1abd46446960db516e14219ba0c3cba0d92ad3) | Lange, Christoph | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Bioprocess analytes · Tornado HyperFlux](https://huggingface.co/datasets/chlange/RamanSpectraBioprocessAnalystesTornado/tree/ced56e901a28244035e68be0ecccd0fbe703b336) | Lange, Christoph | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Bioprocess substrates](https://huggingface.co/datasets/chlange/SubstrateMixRaman/tree/887cf66d8cb25b2b953ee0a36889812f684de03e) | Lange, Christoph | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [CSPP serum metabolites](https://doi.org/10.5281/zenodo.5644790) | Esposito, Alessandro | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [E. coli fermentation](https://huggingface.co/datasets/chlange/RamanSpectraEcoliFermentation/tree/9db6a392de62ca8855b76bdd5a2f93d41fa2fa12) | Lange, Christoph | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [E. coli metabolites](https://huggingface.co/datasets/HTW-KI-Werkstatt/RamanSpectraEcoliMetabolites/tree/c91285686a6058b5839e2465917a76adaae35e79) | Koddenbrock, Mario | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [E. coli metabolites · DIG4BIO](https://huggingface.co/datasets/HTW-KI-Werkstatt/RamanSpectraEcoliMetabolitesDig4Bio/tree/4b468ab3392c67dd83a8084d43244ed53eecd2ca) | Lange, Christoph | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Hair dyes · SERS](https://doi.org/10.5281/zenodo.18881751) | Samantha Higgins | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Infant formula · Raman](https://data.mendeley.com/datasets/4j8bj5vv52/2) | Zhang, Yinsheng | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Locust phase hemolymph](https://doi.org/10.5281/zenodo.19653302) | Aidan P. Holman | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Microplastics weathered](https://data.mendeley.com/datasets/kpygrf9fg6/2) | Dong, Mingtan | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Nanoplastics individual](https://doi.org/10.6084/m9.figshare.22682512.v2) | Lifang Xie | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Ocean polymers · raw spectra](https://osf.io/7cqv4/) | Miller, Emily A. | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Olive sunflower mixtures](https://www.data.gouv.fr/datasets/spectres-raman-de-melanges-dhuiles-dolive-et-de-tournesol-raman-spectra-of-olive-and-sunflower-oil-mixtures) | GRAPPE, École Supérieure des Agricultures and INRAE | [Etalab Open Licence 2.0](https://www.data.gouv.fr/pages/legal/licences/etalab-2-0) | 1 |
| [Organic compounds · preprocessed Raman](https://doi.org/10.11583/DTU.20222331.v1) | Bo Li | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Organic compounds · raw Raman](https://doi.org/10.11583/DTU.20222331.v1) | Bo Li | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Pharmaceutical ingredients Raman reference library](https://doi.org/10.6084/m9.figshare.27931131.v1) | Aaron R. Flanagan | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Raman MPI reference spectra](https://doi.org/10.5683/SP3/8UQQQN) | Smith, Rodney | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 5 |
| [Raman SPI reference spectra](https://doi.org/10.5683/SP3/8UQQQN) | Smith, Rodney | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 2 |
| [Sugar mixtures · high SNR](https://doi.org/10.5281/zenodo.10779223) | Georgiev, Dimitar | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Sugar mixtures · low SNR](https://doi.org/10.5281/zenodo.10779223) | Georgiev, Dimitar | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Turmeric lead chromate](https://doi.org/10.5281/zenodo.6014148) | Erasmus, Sara | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Water quality ions](https://data.mendeley.com/datasets/cxf3zxsc3k/3) | Luciani, Lorenzo | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Wheat lines Raman reference subset](https://doi.org/10.5281/zenodo.7644521) | Ayse SEN | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |
| [Yeast bioreactor fermentation](https://doi.org/10.4121/4fbcf35e-1954-48a4-a2a3-693e19c753e7) | Klaverdijk, Maarten | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/legalcode.en) | 1 |

### Other bundled samples

- `reference/lavender-essential-oil-v1.zip` — Lavender Essential Oil FTIR Corpus v1: 33 Thermo Nicolet Avatar 370 OMNIC SPA spectra of 11 lavender essential-oil specimens in three blocks, with its manifest, license and attribution files. Ye Feng. (2026). Lavender Essential Oil FTIR Corpus v1 [Data set]. Spectra Scientific LLC. Licensed under CC BY 4.0 (<https://creativecommons.org/licenses/by/4.0/>). The dataset licence applies to the data, not to the SpectraSherpa software. It is not evidence of botanical authenticity or supplier identity.
- `synthetic/Synthetic_atmospheric-6.npz` and `synthetic/Library_atmospheric-9.npz` — SpectraSherpa synthetic FTIR benchmark files derived from HITRAN spectra. Cite HITRAN/HAPI and follow HITRAN terms when using these datasets in reports, publications, validation records, or customer-facing work.
- `app/db/seeds/sample_spectrum.csv` — sample spectrum for seeding a local installation.

The repository also includes [single-step wafer examples](examples/single_step_measurements/)
and the [TAPP factors](docs/workflow-templates/tapp-factors.csv) and
[decisions](docs/workflow-templates/tapp-decisions.csv) tutorial tables.

### External sources

The [provider file registry](src/spectra_sherpa/data/reference_artifacts_v2.json),
[package definitions](src/spectra_sherpa/data/reference_dataset_packages_v1.json) and
[external references](src/spectra_sherpa/data/release_reference_datasets/external-references.json) describe files obtained
separately. The [HITRAN](src/spectra_sherpa/data/synthesis/hitran_xsec_manifest.json) and
[NIST](src/spectra_sherpa/data/synthesis/nist_quant_ir_manifest.json) manifests identify reference
sources for synthesis. Listing a source does not confer redistribution rights.

### Eigenvector Research example data

SpectraSherpa catalogs the following Eigenvector Research, Inc. example datasets, but does **not** redistribute their raw data files in the wheel, source distribution, or desktop installers, and never downloads them on the user's behalf. Users obtain the files directly from Eigenvector Research and place them locally; each file is verified against its recorded size and SHA-256 before it is admitted:

- Art Image Data A and IASIM16 Challenge
- CGL NIR, Cargill NIR Corn and Southwest Research Institute Diesel D4052
- Metal Etch machine-sensor, OES and RF-monitor archives
- IDRC 2002 NIR Shootout

Original data is courtesy of the respective contributors (including Cargill, Southwest Research Institute, IDRC participants, SEMATECH, Texas Instruments, and the contributors named by Eigenvector for each dataset). If you publish results derived from these datasets, please cite the original source per Eigenvector Research's published guidance: <https://eigenvector.com/resources/data-sets/>.

### Workflow resources

- `templates/` — Workflow templates authored by Spectra Scientific LLC.

---

## Reporting attribution issues

If you believe an asset bundled here is missing required attribution or has been redistributed in violation of its upstream licence, please open an issue at <https://github.com/Spectra-Scientific-LLC/Spectra-Sherpa/issues> with the path and the upstream licence text, and we will remediate promptly.
