# Your first result in Spectra Sherpa

Run a published analysis on your computer, then reopen the result. The example
includes the data and workflow. You can finish it offline without an account,
an AI assistant or a separate Python installation.

## 1. Open the desktop app

Already in Sherpa? [Go straight to the study](#2-open-the-grassland-study).

Choose your computer on the [official downloads page](https://github.com/Spectra-Scientific-LLC/Spectra-Sherpa/releases).
These steps describe v0.7.9. Check the release number before downloading.

=== "Windows"

    On Windows x64, open the signed **.exe** and follow the installer.
    Launch Spectra Sherpa from **Start**. If you installed from the Microsoft
    Store, open the Store copy directly.

=== "Mac"

    On Apple Silicon, open the **.dmg** and drag the app to **Applications**.
    Launch the copy in Applications. You can eject the disk image.

=== "Ubuntu"

    On Ubuntu 22.04 x64, save the **.AppImage** in your home folder. In
    **Properties → Permissions**, allow it to run as a program, then open it.
    See the [Ubuntu steps](../support/local_install.md#ubuntu-2204) if it does not start.

[Check a download or troubleshoot installation](../support/local_install.md)

## 2. Open the grassland study

1. In **Dashboard**, switch from **Starter** to **My Project**.
2. Select **New Analysis** and then **Partially reproduced**.
3. Find **Öland Grassland PCA** and select **Start**. The study brings its own data.

**What you should see** — A workflow with two steps. One loads the
reflectance data and the other fits ten principal components.

??? question "I see a dataset picker instead"

    Switch from **Generic** to **Partially reproduced**. A study supplies its
    own data. A generic workflow uses data you select.

## 3. Run the analysis

In **Workflow**, select **Run**. Sherpa reads reflectance measurements from
104 grassland plots at 317 spectral bands. Principal component analysis (PCA)
summarizes how the spectra vary across plots.

Open **Runs** and find the completed run. Its number identifies the result
you will reopen later.

## 4. Read the comparison

Open **Report**. Select the Öland workflow and the completed run, keep
**Short summary**, then select **Generate Report**. In **Preview**, find
**Published PCA variance shares**.

| Look at | Expected result |
| --- | --- |
| PC1 | About 65.5% of the variation |
| PC2 | About 23.5% |
| Result column | All ten components pass the paper's printed precision check |

The first two components capture about 89% of the spectral variation.
That tells you how much the two-dimensional view represents. The paper also
studied species distributions. This workflow checks only the PCA, which is
why the study is **Partially reproduced**.

## 5. Reopen your work

Close and reopen Sherpa. Open the same project under **Dashboard → My Project**,
then select the same run number in **Runs**. The result is there without
running the analysis again.

## What do you want to do next?

- [Try my own measurements](import-first-dataset.md)
- [Find an analysis by application](../workflows/index.md)
- [Ask Claude about this result](connect-claude.md) — grant results access and ask which part of the study was checked.
- [Look up a term](../concepts/glossary.md)
