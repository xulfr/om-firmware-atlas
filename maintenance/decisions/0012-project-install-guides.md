# 0012 — One current install guide per project and camera

Status: accepted, 23 December 2026.

Decision 0007 shows an Install guide button only when the newest release carries its own `installation` entry. Most releases do not, so on 23 December five of the nine cameras with a release offered owners only release notes, although the Atlas already held a guide for two of them.

A project may now carry `install_guides`, one per camera. Each names the stock firmware it was written for, links the project's current guide, and says in plain words how much work it is (`effort`), what is needed and how to go back to stock. `checked_on` is the day someone read the guide as a beginner would.

The project's guide is shown for any newer release until someone changes it, because projects keep one guide up to date. Two boundaries stay. If the release has its own `installation` entry for different stock firmware, that entry is used. A release marked `reported-not-working` or `features-unspecified` for a camera shows no guide. A guide says nothing about whether a release was tested; that line is separate on the page. `effort` describes the work, never the risk.

Projects without a release can have a guide too. The camera page then lists it under In development with a quieter button.

Cameras with no release also show the features that ran on a real camera in research builds, taken from capability records with passing camera evidence, under a heading that says they are not downloads.

Search puts short answers for owners' words, such as uninstall, above the results. They live in `mkdocs.yml` as `atlas_answers`. Results are then ordered by title match and page type, one per page, so source and reference records no longer bury guides.
