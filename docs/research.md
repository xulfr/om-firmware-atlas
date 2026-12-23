# Research { #firmware-research }

What is known about the firmware in these cameras, who found it and how it was tested.

<!-- atlas:research-finder -->

## What's new

<!-- atlas:recent-news -->

[See everything new](../views/whats-new.md){ .btn .btn-primary } [Feed](https://xulfr.github.io/om-firmware-atlas/feed.xml){ .btn .btn-ghost }
{ .cta-row }

## Start with a task { #choose-a-task }

| You want to… | Start here |
|---|---|
| Find out why a changed firmware will not start | [Diagnose by symptom](../views/reference/index.md#diagnose-by-symptom) |
| Identify or unpack firmware | [Firmware identity and address spaces](../knowledge/platform/identity.md) |
| Build a patch and check it | [Patching and scoped validation](../knowledge/methods/patching.md) · [Risks and pitfalls](cross-body.md) |
| Learn how one camera works, step by step | [E-M5 III firmware guides](../views/sources/em5n.guides.md) |
| Draw your own screens or graphics | [Display and drawing](../knowledge/subsystems/display.md) |
| Trace or decompile code | [Analysis tool profiles](../knowledge/tooling/analysis.md) · [Research workbench](https://github.com/xulfr/om-firmware-atlas/blob/main/workbench/README.md) |
| Run firmware without a camera | [Emulation coverage](../knowledge/emulation/coverage.md) |
| Add or move film looks | [Looks and interfaces](../knowledge/interfaces/looks.md) |

## Topic guides { #topics }

<div class="explore-grid" markdown="1">

[**Firmware identity** <span>Containers, versions and address spaces</span>](../knowledge/platform/identity.md)
[**Patching** <span>How projects change firmware, and how they check it</span>](../knowledge/methods/patching.md)
[**Analysis tools** <span>Ghidra, IDA and binutils for this processor</span>](../knowledge/tooling/analysis.md)
[**Emulation** <span>What the emulators run, and what they leave out</span>](../knowledge/emulation/coverage.md)
[**Display and drawing** <span>Screen layers, graphics and overlays</span>](../knowledge/subsystems/display.md)
[**Colour and settings** <span>Colour editing, profiles and saved values</span>](../knowledge/subsystems/colour.md)
[**Image engine, video and power** <span>Encoders, image processing and the power block</span>](../knowledge/subsystems/imaging-video-power.md)
[**Looks and interfaces** <span>Look files, exporters and shared formats</span>](../knowledge/interfaces/looks.md)
[**Debug and test rigs** <span>Serial, USB and network access to a running camera</span>](../knowledge/interfaces/debug-and-rigs.md)
[**Comparing cameras** <span>What carries over between models, and what does not</span>](../knowledge/comparisons/models.md)

</div>

## Look something up { #browse-the-catalogue }

<div class="explore-grid" markdown="1">

[**Technical reference** <span>Trouble spots, built-in features and platforms compared</span>](../views/reference/index.md)
[**Library** <span>Every test, claim and source, with filters</span>](../views/library/index.md)
[**Tools and notes** <span>Emulators, analysis tools and firmware notes</span>](../views/research/tools.md)
[**Open questions** <span>Problems that need a test or an answer</span>](../views/research/questions.md)

</div>

## Contribute what you find { #contribute }

Work on an existing mod or tool belongs in its own repository. Before you start a new one, check the [mods](../views/mods/index.md) and [tools](../views/research/tools.md) for an attempt that already exists.

Send the Atlas your sources and results, including failed ones: [add a source](add.md), [report a camera result](report.md) or [work with your AI agent](research-with-ai.md).
