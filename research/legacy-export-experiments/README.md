# Historical export and evaluation experiments

These are independent snapshots of the Python services and tests from three early experiments. They have no effect on the installed application. The first explores notebook generation, nested cross-validation and instrument transfer exports. The second contains earlier evaluation, plotting and partition logic. The third combines PLS validation with per-target tables and plots. Compare it with #13 and #353 before reusing it.

Each patch applies separately to its listed public base. In a disposable clone, check out that revision and run `git apply --check /path/to/experiment.patch`, then `git apply /path/to/experiment.patch`. Keep the patch outside the disposable clone. The snapshots omit frontend changes, deployment configuration and generated assets.

| Patch | Base | Files |
| --- | --- | ---: |
| `notebook-and-python-export.patch` | `dac6baad79630892cdcf6722d9adaeaabd3efc59` | 18 |
| `holdout-and-plots.patch` | `b76ddf6507c295c34b78f48beeb03d08a2362bea` | 11 |
| `multi-target-cv.patch` | `701f184da52a79ee9017294055344671d9352615` | 4 |

All reconstructed files matched their source bytes. Scientific behavior has not been requalified. Use current canonical nodes and validation rules for new development.
