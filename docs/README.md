# Documentation

| Document | What it covers |
| --- | --- |
| [architecture.md](architecture.md) | How Protokol is put together: the two halves of the pipeline, the modules of the sidecar and the path a recording takes. |
| [screenshots/README.md](screenshots/README.md) | The ten images, what each one shows and the script that takes them. |
| [PRODUCT.md](PRODUCT.md) | The behaviour of the current build, for the person who uses the app. In Russian. |
| [ADMIN.md](ADMIN.md) | The guide for the administrator who installs it on a Mac: the policy file, the licence and the data on the disk. In Russian. |
| [LICENSING.md](LICENSING.md) | The guide for the owner who issues the licences, with the signing key. In Russian. |
| [../README.md](../README.md) | The front door: what it does, how to run it and how to configure it. |
| [../AGENTS.md](../AGENTS.md) | The traps, the commands and the rails of the repository. |
| [../DESIGN.md](../DESIGN.md) | The visual system: the palette, the type, the document layout. |
| [../DESKTOP.md](../DESKTOP.md) | The desktop bundle: the shell, the build and the check. |
| [../HYPOTHESES.md](../HYPOTHESES.md) | The open questions and the measurements behind them. |

Three more files sit here: [policy.example.json](policy.example.json), the
organisation's policy file with the values filled in, and the landing page the
repository publishes on GitHub Pages in two languages, [index.html](index.html)
in English and [ru.html](ru.html) in Russian, which link to each other from the
header. The page is built by hand, not generated: a change to one belongs in the
other.

## Reading order

New here: [../README.md](../README.md), then
[architecture.md](architecture.md). The README says what the app does and
how to run it, the architecture shows where the work happens.

Changing the behaviour: [../PRODUCT.md](../PRODUCT.md) for what the current
build promises, [architecture.md](architecture.md) for the code behind it,
then [../AGENTS.md](../AGENTS.md) for the traps. A change that moves the
transcript or the masking has to be written into the product document as
well.
