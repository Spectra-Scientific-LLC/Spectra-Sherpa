# Earlier catalog and workflow experiments

These independent snapshots preserve provider links and reference metadata, prepared-file preview and selection, and an earlier Öland PCA input binding. Each patch represents the difference from its corresponding public PR head (#310, #292 and #313 respectively). They can reverse later safeguards. Keep current checksum validation, access controls and strict export checks when porting individual ideas.

## Recover an experiment

Fetch the base in a disposable clone, check out that exact revision, then run `git apply --check /absolute/path/to/file.patch` followed by `git apply /absolute/path/to/file.patch`. For a closed pull request, fetch its head using `git fetch origin refs/pull/NUMBER/head` first. Keep the patch file outside that checkout.

| Patch | Base commit | Files |
| --- | --- | ---: |
| `reference-links.patch` | `4ad274ed7dc3e478cd5a0ceaf5879d42e4d8ce86` | 1 |
| `prepared-import.patch` | `f37cea298fb33835493b91905f65d0907fb2cf45` | 3 |
| `oland-wiring.patch` | `2112090cc0152c9c339739236f2237c1e7714840` | 2 |

Each patch was replayed against its base files and verified byte for byte. These historical edits have no runtime effect on the current application. Their scientific and product behavior remains unqualified.
