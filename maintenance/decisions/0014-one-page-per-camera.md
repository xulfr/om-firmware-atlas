# 0014: Four sections, and one page per camera

Status: accepted, 23 December 2026. Replaces the page structure in decisions 0006 (owner and developer navigation) and 0007 (direct routes).

An audit found that the site served neither of its two audiences well. An owner had to choose between a showcase, a camera page and a project page. A developer met the same tests on a research page, an evidence index, a claims index and a source index.

- **Sections** are My camera, Mods, Research and Community, named for what a reader wants rather than who they are.
- **A camera has one address.** It holds an Install view and a Research view, and shows one at a time. Without scripts both are on the page. Stock firmware and its addresses sit in the Research view, so those records have no page of their own.
- **Mods** has a gallery and a list by feature. A project feature names the `themes` it belongs to, from `taxonomy/topics.yaml`, because each project uses its own feature names.
- **Research** has one home, a dated What's new with a feed, one Library for tests, claims and sources, and open questions.
- **Old addresses forward**, section links included. `scripts/atlas_forward.py` lists them, and the build fails if a forward leads to a page or section that does not exist.

The generator is split to match: `atlas_markup.py` has the shared pieces, `atlas_pages.py` the pages for owners, `atlas_research.py` those for researchers, and `atlas_generate.py` single records and agent routes. Record ids and agent routes did not change.
