# Historical PLS and result inspection experiments

The PLS patch exposes CV options only. It does not implement validation. The results patch explores per-target scoring, row dictionaries and predicted-versus-actual series. The stream patch closes an async provider stream on early exit. Review each against current implementations before reuse.

## Recover an experiment

Fetch the base in a disposable clone, check out that exact revision, then run `git apply --check /absolute/path/to/file.patch` followed by `git apply /absolute/path/to/file.patch`. For a closed pull request, fetch its head using `git fetch origin refs/pull/NUMBER/head` first. Keep the patch file outside that checkout.

| Patch | Base commit | Files |
| --- | --- | ---: |
| `pls-cv-controls.patch` | `56e091c7694ce6dbb56a84926e291b600d9077da` | 1 |
| `multi-target-results.patch` | `56e091c7694ce6dbb56a84926e291b600d9077da` | 3 |
| `close-chat-stream.patch` | `56e091c7694ce6dbb56a84926e291b600d9077da` | 1 |

Each patch was replayed against its base files and verified byte for byte. These historical edits have no runtime effect on the current application. Their scientific and product behavior remains unqualified.
