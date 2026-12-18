# Working on SpectraSherpa OSS

Read [docs/AUTHORITIES.md](docs/AUTHORITIES.md) before changing scientific or
user-facing behavior. Derive from the named authority; do not redeclare node,
term, axis, help-link, or admission knowledge in a consumer.

For evidence, publication parity and bounded copy checks, follow
[repository governance](docs/developers/repository-governance.md).
Run `make evidence-check`; generation is never proof of qualification.

- Computation belongs in canonical workflow nodes. Inspectors, Runs and Reports
  present retained results; basic descriptive arithmetic is allowed.
- Keep sample identity, inclusion and units on the typed dataset axes/context.
  Do not create a second authority in free-form metadata.
- Keep actionable warnings and compact scientific context. Put methodology in
  contextual `?` help, short explanations in hover, and omit redundant prose.
  Do not add Guidance to this GUI cleanup. Preserve offline report claim scope.
- Preserve functionality. Ask before removing or consolidating user capabilities.
- Test Data View independently of plots. For scientific GUI changes, verify the
  affected workflow in Chrome and record dataset, workflow, node, port and outcome.
- Use `python scripts/run_public_tests.py` for the standalone test profile.
  Do not remove failing gates or rewrite immutable historical evidence.
- To turn a user's function into a node, follow the agent checklist in
  [custom nodes](docs/developers/custom-nodes.md) and run
  `spectra-sherpa nodes check <folder>`. For a first-party node, use
  `make node-scaffold NAME=...` and [adding a node](docs/developers/adding-a-node.md).
- Maintainer changes shared with the monorepo need linked OSS/monorepo PRs.
  Keep unrelated worktrees untouched. Do not merge without explicit approval.

## GUI design and review

- Start with the scientist's next decision. Inspect the current view and a
  comparable page. Reuse controls, placement and terminology. Preserve
  capabilities and keyboard access.
- Prefer fixing selection, defaults and available actions over adding copy.
  If the plot shows dataset A, Build workflow must use A. Keep units, genuine
  scientific restrictions and actionable errors visible. Core decisions must
  work offline with AI disconnected.
- Proceed with routine fixes. Ask the owner when a change entails an unresolved
  interaction, capability tradeoff, scientific interpretation or persistent
  explanation. Describe the choices and their consequences.
- Exercise the primary action and reopen the result at desktop and narrow
  widths. Check the displayed source against the saved result and report any
  unverified paths. See the [workspace contract](docs/developers/gui-workspace-design.md).
- For recurring mistakes, extend an existing rule or regression test. Include
  a counterexample where a restriction must remain visible, such as refusing
  to tune on held-out samples.
