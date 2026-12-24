# 0012 — One look, five colour schemes, drawn from the records

Status: accepted, 23 December 2026.

The site's look is a camera: the home page opens on a drawn camera back whose screen shows what projects have built, and side navigation reads like a camera menu. A chart of islands finds a camera, and prints on a line show film looks.

**Colours live in one file.** `docs/assets/themes.css` defines the colours of four day schemes (Chart, Studio, Tan, Green) and Darkroom, which is always the dark mode. `DEFAULT_SCHEME` at the top of `overrides/main.html` picks the day scheme that new readers see; the footer lets anyone switch, and the choice stays in their browser. `tests/test_site_theme.py` checks that every scheme sets every colour, that text keeps a contrast of 4.5:1, and that `atlas.css` names no colours of its own.

**The pictures come from the records.** `scripts/atlas_home.py` fills the camera screen with each project's agreed image, newest release first. A released mod without an agreed image gets a menu drawn from its feature list, on the home page, in the gallery and on its own page, and a caption says that it is drawn and not a screenshot. The film prints are crops of the E-P7 project's own comparison sheet; the site never imitates a look with a filter.

**The map grows with the Atlas.** `scripts/atlas_map.py` draws one island per TruePic generation from the list in `docs/truepic-generations.md`. A new camera page needs a link in that list, and the build stops with a clear message if it is missing. The map places the camera by itself and grows taller as islands grow, so labels stay apart on a phone. Neighbours on the map are not compatible with each other, and the page says so.

**Test results use three symbols** (`result_mark` in `scripts/atlas_markup.py`), here and in the research lists: a triangle for reported working on a camera, a cross for reported failing on a camera, and a dashed ring for the emulator. The words are always beside them.

Everything works without JavaScript and holds still for readers who ask their device for less motion. Fonts are served from the site.
