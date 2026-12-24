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

## GUI layout and verification

Apply these standards when building or reviewing Sherpa screens, dialogs and
panels. Reuse an existing control and its spacing before adding local CSS.

- Keep a short label and its input or dropdown on one row, vertically centered
  with a 12 px (0.75rem) gap. Keep units visible. In dense forms, leave 24 px
  (1.5rem) between adjacent field groups. Wrap whole groups first.
- Keep Run name beside its input even at narrow widths. If a longer value such
  as a plate format or date and time would be clipped, give the control a full
  line below its label. Never truncate scientific meaning to force a single row.
- Leave 16 px (1rem) between a workspace header and the next control. Separate
  related actions by 12 px, including when they wrap. Leave 16 px between
  opposing actions such as Approve and Reject. Preserve keyboard access,
  accessible names and visible focus.
- Before handoff, inspect the affected flow in a browser at 1440 px and 390 px.
  Compare a peer screen, measure the rendered gaps, try long realistic values
  and check for clipping, overlap and horizontal overflow. Change a selection
  and reopen the view where applicable. Include screenshots or measurements
  and disclose untested states. For recurring defects, add or extend a layout
  regression test such as `frontend/e2e/workspace-layout.spec.ts`.
