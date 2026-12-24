# How the Atlas works

The Atlas is a set of files in a [GitHub repository](https://github.com/xulfr/om-firmware-atlas) and a few scripts that check them and build this site. Anyone can propose a change, and nothing appears here until a maintainer has merged it.

1. **Someone brings a source.** A release, a repository, a camera report or a correction. [Add one](add.md).
2. **It becomes a record.** The camera, firmware, project and build are written down exactly, with what is missing left visible. The Atlas never runs a project's code or files.
3. **Checks run.** They catch broken links, missing sources and results matched to the wrong camera or build.
4. **A maintainer reviews and merges.** The site is then rebuilt. The footer shows the version you are reading.
5. **A daily check looks for changes upstream.** If a project has a newer release that nobody has reviewed yet, its page and its cameras' pages say so.

Every record is also published as one file, [data/atlas.json](https://xulfr.github.io/om-firmware-atlas/data/atlas.json), and new releases and results as a [feed](https://xulfr.github.io/om-firmware-atlas/feed.xml).

## What the checks cannot tell you

- **Passing checks do not make a claim true.** The checker confirms that records are complete, consistent and sourced. It cannot tell whether a source is accurate, whether the prose summarises it fairly, or whether a reporter's account is right.
- **Nothing here establishes that firmware is safe.** A published release, an emulator run and an owner's report are different kinds of information. None of them is a safety guarantee for your camera. Read [how to interpret evidence](evidence.md).
- **Routing tests do not prove that agents behave.** They confirm that the routing script picks the right files for fixed example requests. They cannot make any particular AI agent read those files or follow the instructions. Human review exists for this reason.
- **The catalogue is incomplete.** A missing entry means "not catalogued yet", not "does not exist" or "does not work".

## Copyable prompts

Give these to an AI coding agent that can access the repository. Replace the capitalised placeholder.

**Add a source**

```text
Read AGENTS.md and follow agents/start.md in xulfr/om-firmware-atlas.
Add this source: SOURCE_URL.
Inspect the relevant releases, branches, issues and reports, not only the README, and do not run its code.
Synthesise only the useful change, update the relevant records and human pages, and keep missing details visible.
Regenerate, run the checks, tests and build, inspect the affected pages, and open a focused PR for human review.
Do not approve or merge it.
```

[Use the Atlas with your AI](research-with-ai.md) has a research prompt, a worked example and a follow-up prompt for contributing your findings.

## For maintainers { #contributing-locally }

The full route, the checks, the daily job, branch rules and site previews are in [the maintainer guide](../maintenance/how-it-works.md). [Contribution steps](https://github.com/xulfr/om-firmware-atlas/blob/main/CONTRIBUTING.md) list what a pull request needs.
