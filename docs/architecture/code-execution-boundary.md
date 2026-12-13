# Code Execution Boundary

!!! abstract "Summary"
    What code SpectraSherpa will and will not run: reviewed, built-in workflow
    nodes, plus custom nodes only when you turn them on in local Workbench.
    Workflows, downloads and generated code never become executable.

SpectraSherpa OSS executes operations from the canonical node registry shipped
in the installed SpectraSherpa release. The one opt-in exception is
[custom nodes](#custom-nodes-the-explicit-exception): Python you place in your
My nodes folder, or install as a package, loads only after you turn custom
nodes on in local Workbench and restart. SpectraSherpa does not install
workflow dependencies, execute downloaded packages, or interpret a workflow
field as Python, shell, pickle, a callable path, a container specification, or
another executable instruction.

This is intentionally stricter than a general scientific programming
environment. Scientists can inspect and modify the open source, contribute a
new canonical node through review, or run exported code themselves in an
environment they control. The installed Workbench does not silently turn those
possibilities into ambient code-execution authority.

## What local OSS executes

- the installed SpectraSherpa application;
- the exact built-in node implementation named by an admitted canonical DAG;
- bounded subprocess workers started by the canonical executor; and
- configured optional scientific libraries, such as SpectroChemPy, only when a
shipped node explicitly declares that dependency.

The node registry is populated at startup from shipped modules and, when
enabled, from custom-node sources, and then frozen. It cannot be expanded,
replaced, or reduced while the application runs. A workflow can select and
configure an installed operation; it cannot register an operation.

## Custom nodes: the explicit exception

Since 0.7.0, a scientist can run their own Python as a workflow node. This is
code you choose to run with your own permissions, so it is off by default:

- Custom nodes load only in local Workbench, only after **Load custom nodes**
  is selected in Settings, and only at startup. Editing, adding or removing a
  source takes effect on restart.
- Sources are subfolders of your My nodes folder, or installed packages that
  declare a `spectra_sherpa.custom_nodes` entry point. Nothing is downloaded
  or installed by SpectraSherpa.
- Every output records the source name and version, the SHA-256 of all the
  source's files and the node's execution-contract digest.
- Custom nodes do not load in the desktop app, Demo or hosted Pro. Assistant
  workflow proposals, managed optimization and Python export do not use them.

Review a custom-node source as you would any script before turning it on. See
[Custom nodes](../developers/custom-nodes.md).

Optional packages are installed by the scientist or administrator before the
application starts. A workflow cannot ask SpectraSherpa to install one.

Generated Python and notebooks are download artifacts. SpectraSherpa never
executes them automatically.

## Data acquisition is not code acquisition

HITRAN, NIST, and Eigenvector Research resources are scientific data. Their
acquisition requires an explicit scientist action or an explicit deployment
setting, uses a source-specific HTTPS boundary, and produces data for a
shipped parser. Downloaded bytes never become an import path, package,
executable, plugin, or shell command. The optional SpectroChemPy boundary does
not discover or download data; it is invoked only when a scientist executes
EFA, MCR-ALS, or SIMPLISMA.

## Hosted boundary

Private deployment clients are not included in OSS. Shared contracts do not
grant a remote caller permission to install code or bypass the canonical
registry. Hosted policies and deployment-specific operation guides belong to
the separate service documentation.

## Release boundary

The public package is materialized from the reviewed monorepo subtree. Release
automation inspects public-repository content as data and never invokes its
scripts. Before any write credential is created, the trusted monorepo verifier
checks the complete candidate tree, Git object modes, dependency sources and
hashes, reviewed bundle and diff digests, public-branch ancestry, and exact
tree fidelity. Built wheels must be universal pure-Python archives; package
checks reject links, traversal entries, special archive members, and native
executable payloads.

These controls prevent SpectraSherpa's publication mechanisms, and every
extension mechanism other than the opt-in custom nodes described above, from
introducing arbitrary executable content. They do not claim that any
software distribution ecosystem can make an absolute guarantee about every
upstream dependency. Release qualification therefore also audits the locked
dependency set and publishes only the reviewed, versioned artifacts.
