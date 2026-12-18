# Choose your path

!!! abstract "Summary"
    Pick a surface: the local Workbench, Python or Jupyter, or the desktop
    application. All of them run the same scientific nodes, so your results do
    not depend on which one you choose.

The local Workbench and Python SDK use the same canonical scientific nodes.
Choose a surface, not a different implementation of the calculation.

| Surface | Use it for | Start here |
| --- | --- | --- |
| Local Workbench | Interactive data inspection, workflows, saved results and reports | [Install and first run](local-30-minutes.md) |
| Python or Jupyter | Scripted workflows, reproducible notebooks and supported exports | [Python and notebooks](python-canonical-workflows.md) |
| Desktop application | The local Workbench in a native window, when matching installers are published | [Check installer availability](../support/local_install.md) |
| An AI client reading your project | Let Claude, ChatGPT or another MCP client inspect runs and diagnostics without changing anything | [Connect Claude or ChatGPT](connect-claude.md) |

These guides describe v0.7.8. Check PyPI for package availability and use an
exact reviewed source revision for source testing. A source tag, PyPI wheel
and desktop installer are different artifacts.

## Which one should I pick?

- **You want to look at your data and try methods quickly:** the Workbench.
  Begin with [Start from a goal](starter.md).
- **You will repeat the same analysis many times, or need it in a pipeline:**
  Python. Build it once in the Workbench, then export it, or write it directly
  with the SDK.
- **You cannot install Python, or want a desktop window:** the desktop app,
  if your version has a published installer.
- **You are comparing several surfaces:** results agree because the nodes are
  the same, provided the dataset, settings and validation design are the same.

## Optional capabilities

Choose SCP, HITRAN, NIST and MCP dependencies up front in the local installation
guide. Offline scientific calculation does not require an AI key or account.
Optional network acquisition and chat have their own configuration and terms.
[Command line and environment](../reference/cli.md#optional-extras) lists every
extra.

Managed Demo/Pro are separate hosted offerings. Their Advisor, Optimize,
accounts and usage policies are not installed by the OSS package.
See [Local OSS and hosted boundaries](../introduction/cloud-vs-local.md).
