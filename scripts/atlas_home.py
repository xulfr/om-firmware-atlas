"""Render the home page's picture sections from the Atlas records.

Markup only: colours live in docs/assets/themes.css, layout in docs/assets/home.css and movement in
docs/assets/home.js. Every block reads and links correctly without JavaScript. These blocks are raw
HTML served at the site root, so links are written as site paths rather than Markdown links."""
from html import escape

import atlas_map
from atlas_core import KINDS, slug
from atlas_generate import (MOD_KINDS, camera_finder, installs, latest_release, nice_date,
                            observation_heading, plural, release_limit, short_name, showcase_items, showcase_scope)

SCREEN_LIMIT = 8
MENU_ROWS = 6
FINDING_LIMIT = 4
# The E-P7 project's agreed comparison sheet, cropped to one scene. Names and wording are the sheet's own.
FILM_PROJECT = "project.caduceus-ep7"
FILM_LOOKS = (("Classic Neg", "Superia-like: cyan-green shadows, magenta highlights."),
              ("Cl. Chrome", "Muted colour, cyan-leaning skies."),
              ("Portra 400", "Warm skin, greens toward yellow."),
              ("Kodachrome64", "Deep reds, cyan-leaning blues."),
              ("CineStill800", "Teal and orange, red halation."),
              ("Velvia", "Saturated, punchy separation."),
              ("Eterna", "Soft cinema colour, lifted shadows."),
              ("Gold 200", "Golden yellows, warm."))
# A still for readers who ask their device for less motion.
STILLS = {"assets/projects/em5-iii-notes/profile-editor-animation.webp": "assets/home/profile-editor-still.jpg"}


def page_url(row, anchor=""):
    return f"views/{KINDS[row['type']]}/{slug(row['id'])}/" + (f"#{anchor}" if anchor else "")


def text(value):
    return escape(str(value), quote=True)


def in_page(html):
    """Python-Markdown ends a raw HTML block at a blank line, so leave none."""
    return "\n".join(line for line in html.splitlines() if line.strip()) + "\n"


# ---------- camera back ----------

def drawn_items(catalogue):
    """Released mods that have no agreed picture yet, newest first. Their screen is a drawn feature list."""
    items = []
    for project in catalogue.of_type("project"):
        if project["kind"] not in MOD_KINDS or project.get("images"):
            continue
        for camera_id in project["camera_ids"]:
            release = latest_release(project, camera_id)
            features = [f for f in project.get("features", [])
                        if camera_id in f["camera_ids"] and f["status"] in ("released", "beta", "alpha")]
            if release and features and not release_limit(release, camera_id):
                items.append((project, features, camera_id, release))
                break
    return sorted(items, key=lambda item: (item[3]["date"], item[0]["title"]), reverse=True)


def menu_screen(features):
    rows = "".join(f'<li{" class=is-picked" if i == 0 else ""}>{text(f["name"])}</li>'
                   for i, f in enumerate(features[:MENU_ROWS]))
    more = f'<p>and {len(features) - MENU_ROWS} more</p>' if len(features) > MENU_ROWS else ""
    return f'<div class="menu-screen"><ul>{rows}</ul>{more}</div>'


def screens(catalogue):
    """(screen HTML, project, camera, release, note) for each stop of the camera back."""
    found = []
    for project, picture, camera_id, release in showcase_items(catalogue):
        if project["id"] == FILM_PROJECT:
            continue
        image = (f'<img src="{text(picture["path"])}" alt="{text(picture["alt"])}"'
                 f'{" loading=lazy" if found else ""}>')
        if picture["path"] in STILLS:
            image = (f'<picture><source media="(prefers-reduced-motion: reduce)" srcset="{STILLS[picture["path"]]}">'
                     f"{image}</picture>")
        found.append((image, project, camera_id, release, f'{picture["caption"]} {picture["credit"]}.'))
    for project, features, camera_id, release in drawn_items(catalogue):
        found.append((menu_screen(features), project, camera_id, release,
                      "Drawn by the Atlas from the project’s feature list. Not a screenshot."))
    return found[:SCREEN_LIMIT]


CAMERA_TOP = """<svg class="cam-top" viewBox="0 0 980 170" aria-hidden="true">
<defs><linearGradient id="cam-metal" x1="0" y1="0" x2="0" y2="1"><stop class="metal-1" offset="0"/><stop class="metal-2" offset="1"/></linearGradient><linearGradient id="cam-knob" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#7e8486"/><stop offset=".35" stop-color="#eef0f0"/><stop offset="1" stop-color="#6d7375"/></linearGradient></defs>
<rect x="92" y="62" width="118" height="44" rx="6" fill="url(#cam-knob)"/><path d="M104 64v40M116 64v40M128 64v40M140 64v40M152 64v40M164 64v40M176 64v40M188 64v40M200 64v40" stroke="#5d6365" stroke-width="2"/>
<rect x="826" y="70" width="92" height="36" rx="6" fill="url(#cam-knob)"/><path d="M838 72v32M850 72v32M862 72v32M874 72v32M886 72v32M898 72v32M910 72v32" stroke="#5d6365" stroke-width="2"/>
<path d="M0 170V126Q0 100 26 100H318L372 30Q382 16 400 16H556Q574 16 584 30L638 100H954Q980 100 980 126V170Z" fill="url(#cam-metal)"/>
<path d="M330 100 380 36Q388 26 402 26H554Q568 26 576 36L626 100" fill="none" stroke="#fff" stroke-opacity=".6" stroke-width="2"/>
<rect x="420" y="4" width="116" height="12" rx="2" fill="#6d7375"/><rect x="434" y="0" width="88" height="7" rx="2" fill="#2a2d2e"/>
<rect x="392" y="44" width="172" height="104" rx="20" fill="#141516"/><rect x="412" y="60" width="132" height="72" rx="10" fill="#26292a"/><rect x="426" y="70" width="104" height="52" rx="4" fill="#0a1316"/><path d="M430 74H500L470 118H430Z" fill="#2b4a55" opacity=".7"/>
<circle cx="580" cy="96" r="4" fill="#141516"/><text class="cam-plate" x="44" y="146">Atlas</text></svg>"""
DIAL = """<svg class="cam-dial" viewBox="0 0 120 120" aria-hidden="true"><circle cx="60" cy="60" r="58" fill="#0c0d0d"/><g data-dial><circle cx="60" cy="60" r="52" fill="#c3c8c9" stroke="#6d7375" stroke-width="6" stroke-dasharray="3 3"/><circle cx="60" cy="60" r="36" fill="#e4e7e7"/><path d="M60 14V36" stroke="#17191a" stroke-width="6" stroke-linecap="round"/><path d="M99.8 37 88 44M99.8 83 88 76M60 106V93M20.2 83 32 76M20.2 37 32 44" stroke="#6d7375" stroke-width="4" stroke-linecap="round"/></g></svg>"""


def camera_back(catalogue):
    """What people have built, on the screen of a drawn camera. The arrows and OK step through it."""
    shown = screens(catalogue)
    slides, captions = "", ""
    for i, (screen, project, camera_id, release, note) in enumerate(shown):
        hidden = "" if i == 0 else " hidden"
        camera = short_name(catalogue.records[camera_id]["title"])
        slides += f'<div class="cam-slide" data-slide{hidden}>{screen}</div>\n'
        captions += (f'<div class="cam-caption" data-caption{hidden}>\n'
                     f'<p class="cam-title"><a href="{page_url(project, "for-" + slug(camera_id))}">{text(project["title"])}</a></p>\n'
                     f'<p class="cam-scope">{text(camera)} · {text(showcase_scope(project, release))}</p>\n'
                     f'<p>{text(project.get("tagline") or project["summary"])}</p>\n'
                     f'<p class="cam-credit">{text(note)}</p>\n</div>\n')
    arrow = '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="{}" fill="currentColor"/></svg>'
    return in_page(f"""<div class="cam" data-camera-back role="group" aria-label="What people have built">
{CAMERA_TOP}
<div class="cam-body">
<div class="cam-screen">
{slides}</div>
<div class="cam-keys" data-camera-keys hidden>
{DIAL}
<div class="cam-pad">
<button type="button" data-step="-1" aria-label="Previous screen">{arrow.format("M13 3 5 10l8 7Z")}</button>
<button type="button" data-step="1" class="cam-ok" aria-label="OK, next screen">OK</button>
<button type="button" data-step="1" aria-label="Next screen">{arrow.format("M7 3l8 7-8 7Z")}</button>
</div>
</div>
</div>
<div class="cam-captions" aria-live="polite">
{captions}</div>
</div>
""")


# ---------- map ----------

def camera_status(catalogue, camera):
    """How many mods list this camera, and how many have a build for it."""
    mods = [p for p in catalogue.of_type("project")
            if camera["id"] in p["camera_ids"] and installs(catalogue.records, p, camera["id"])]
    ready = [p for p in mods if (r := latest_release(p, camera["id"])) and not release_limit(r, camera["id"])]
    if ready:
        summary = f"{plural(len(ready), 'mod')} with a release"
        if len(mods) > len(ready):
            summary += f", {len(mods) - len(ready)} more in development"
    elif mods:
        summary = f"{plural(len(mods), 'mod')} in development, no release yet"
    else:
        summary = "Research only, no mods listed yet"
    return bool(ready), summary


def port_routes(catalogue, places):
    """Lines from the PEN E-P7, where Caduceus began, to each camera that has its own Caduceus project."""
    lines, ready, waiting = [], [], []
    for project in catalogue.of_type("project"):
        if not project["title"].startswith("Caduceus") or project["id"] == FILM_PROJECT or project["kind"] not in MOD_KINDS:
            continue
        for camera_id in project["camera_ids"]:
            name = slug(camera_id)
            released = latest_release(project, camera_id)
            # A second project may cover a model that the first names without a build for it.
            if name not in places or name in [n for n, _ in ready + waiting]:
                continue
            others = [p for p in catalogue.of_type("project") if p is not project
                      and p["title"].startswith("Caduceus") and camera_id in p["camera_ids"]]
            if not released and any(latest_release(p, camera_id) for p in others):
                continue
            bend = {"om3": .35, "em10-iv": .45, "om5": -.18, "om5-ii": -.3}.get(name, .25)
            lines.append(atlas_map.route(places, "ep7", name, bend, planned=not released))
            (ready if released else waiting).append((name, short_name(catalogue.records[camera_id]["title"])))
    note = "The lines follow Caduceus from the PEN E-P7, where it began, to the cameras it has been ported to."
    if waiting:
        note += " Dotted lines have no release yet."
    return "".join(lines), note


def camera_map(catalogue):
    cameras = {slug(row["id"]): row for row in catalogue.of_type("camera")}
    guide = (catalogue.root / "docs/truepic-generations.md").read_text(encoding="utf-8")
    generation = {name: value for name, value in atlas_map.generations(guide).items() if name in cameras}
    if missing := sorted(set(cameras) - set(generation)):
        raise ValueError("docs/truepic-generations.md: link the camera pages for " + ", ".join(missing))
    places = atlas_map.layout(generation)
    lines, route_note = port_routes(catalogue, places)
    pins = ""
    for name in sorted(cameras, key=lambda n: (places[n][1], places[n][0])):
        camera = cameras[name]
        ready, summary = camera_status(catalogue, camera)
        title = short_name(camera["title"])
        names = "|".join([camera["title"], *camera["aliases"], *camera["model_codes"]])
        x, y = places[name]
        pins += (f'<li style="left:{x}%;top:{y}%"><a class="map-pin{" has-release" if ready else ""}" href="{page_url(camera)}" '
                 f'data-names="{text(names)}" data-name="{text(title)}" data-summary="{text(summary)}" '
                 f'data-detail="{text(" · ".join(["Model " + ", ".join(camera["model_codes"]), generation[name]]))}">'
                 f'<svg viewBox="0 0 28 28" aria-hidden="true"><circle class="pin-ring" cx="14" cy="14" r="13"/><path d="M14 4 24 22H4Z"/></svg>'
                 f'<span>{text(title.removeprefix("OM-D ").replace("PEN E-", "E-"))}</span></a></li>\n')
    islands = "".join(f'<li style="left:{x}%;top:{y}%">{name}</li>'
                      for name, (x, y) in atlas_map.island_names(generation, places).items())
    drawing = in_page(f"""<div class="map">
<svg viewBox="0 0 {atlas_map.WIDTH} {atlas_map.HEIGHT}" aria-hidden="true">{atlas_map.drawing(places)}{lines}</svg>
<ul class="map-islands" aria-hidden="true">{islands}</ul>
<ul class="map-pins" aria-label="Cameras in the Atlas">
{pins}</ul>
</div>
<ul class="map-key"><li><svg viewBox="0 0 28 28" aria-hidden="true"><path class="key-ready" d="M14 4 24 22H4Z"/></svg>A mod has a release</li><li><svg viewBox="0 0 28 28" aria-hidden="true"><path class="key-open" d="M14 4 24 22H4Z"/></svg>In development or research only</li></ul>
<p class="map-note">Each island is one TruePic processor generation. {route_note} Neighbours on the map are not interchangeable: a mod only fits the camera it names.</p>
""")
    return drawing


def map_section(catalogue, origin):
    return (f'<section class="home-map" id="cameras" markdown="1">\n\n<div class="map-side" markdown="1">\n\n'
            f"## Find your camera\n\n{plural(len(catalogue.of_type('camera')), 'camera')} so far. "
            f"Tap yours on the map, or type its name.\n\n{camera_finder(catalogue, origin)}"
            '<div class="map-card" data-map-card aria-hidden="true" hidden></div>\n\n'
            "[Browse all cameras](../views/cameras/index.md) · [Cameras by TruePic generation](truepic-generations.md)\n"
            "{ .home-more }\n\n</div>\n\n"
            f'<div class="map-frame">\n{camera_map(catalogue)}</div>\n\n</section>\n')


# ---------- film looks ----------

def film_looks(catalogue):
    project = catalogue.records[FILM_PROJECT]
    picture = project["images"][0]
    prints = ""
    for i, (name, note) in enumerate(FILM_LOOKS, 1):
        prints += (f'<li><button type="button" class="print" data-look="{i}" aria-pressed="{"true" if i == 3 else "false"}" '
                   f'data-name="{name}" data-note="{text(note)}"><span class="peg"></span>'
                   f'<span class="print-paper"><img src="assets/home/forest{i}.jpg" width="242" height="180" loading="lazy" alt="">'
                   f"<span>{name}</span></span></button></li>\n")
    name, note = FILM_LOOKS[2]
    return in_page(f"""<section class="home-films" data-films>
<div class="films-head">
<h2>One photo, eight film looks</h2>
<p>{text(project["tagline"])} Tap a print to compare it with the original.</p>
</div>
<ul class="print-line" tabindex="0" aria-label="Film looks">
{prints}</ul>
<div class="films-compare">
<figure><img src="assets/home/forest0.jpg" width="242" height="180" loading="lazy" alt="Sunlight through a forest, with no look applied"><figcaption>Original</figcaption></figure>
<figure><img src="assets/home/forest3.jpg" width="242" height="180" loading="lazy" alt="The same forest with the chosen look" data-look-image><figcaption data-look-name aria-live="polite">{name}</figcaption></figure>
<div><p class="look-note" data-look-note>{text(note)}</p>
<p class="cam-credit">{text(picture["caption"])} {text(picture["credit"])}.</p>
<p><a class="btn btn-primary" href="{page_url(project)}">See the project</a></p></div>
</div>
</section>
""")


# ---------- research ----------

SYMBOLS = {
    "pass": '<svg class="sym" viewBox="0 0 28 28" aria-hidden="true"><path d="M14 4 25 23H3Z" fill="currentColor"/></svg>',
    "fail": '<svg class="sym sym-fail" viewBox="0 0 28 28" aria-hidden="true"><path d="M5 5 23 23M23 5 5 23" stroke="currentColor" stroke-width="5"/></svg>',
    "emulator": '<svg class="sym" viewBox="0 0 28 28" aria-hidden="true"><circle cx="14" cy="14" r="10" fill="none" stroke="currentColor" stroke-width="3" stroke-dasharray="5 3"/></svg>',
    "other": '<svg class="sym" viewBox="0 0 28 28" aria-hidden="true"><circle cx="14" cy="14" r="5" fill="currentColor"/></svg>',
}


def finding_symbol(row):
    if row["method"] == "emulator":
        return "emulator" if row["outcome"] in ("pass", "reported-pass") else "other"
    if row["method"] != "physical-camera":
        return "other"
    return {"pass": "pass", "reported-pass": "pass", "fail": "fail", "reported-fail": "fail"}.get(row["outcome"], "other")


def findings(catalogue):
    """The newest observation for each of the last few cameras tested, with the map's symbols."""
    rows = [row for row in catalogue.of_type("evidence") if row["method"] != "upstream-description"]
    rows.sort(key=lambda row: (row["reported_on"], row["id"]), reverse=True)
    newest = {}
    for row in rows:
        newest.setdefault(row["camera_id"], row)
    # Keep one emulator result in the list, so both kinds of evidence are always represented.
    chosen = list(newest.values())[:FINDING_LIMIT]
    if not any(row["method"] == "emulator" for row in chosen):
        emulated = next((row for row in rows if row["method"] == "emulator"), None)
        if emulated:
            chosen[-1] = emulated
    items = ""
    for row in chosen:
        firmware = catalogue.records.get(row["firmware_id"])
        camera = short_name(catalogue.records[row["camera_id"]]["title"])
        scope = f"{camera} {firmware['version']}" if firmware else camera
        items += (f'<li>{SYMBOLS[finding_symbol(row)]}<a href="{page_url(row)}">{text(row["title"])}</a>'
                  f'<span>{text(scope)} · {observation_heading(row)} · {nice_date(row["reported_on"])}</span></li>\n')
    return in_page(f"""<ul class="symbol-key"><li>{SYMBOLS["pass"]}Reported working on a camera</li><li>{SYMBOLS["fail"]}Reported failing on a camera</li><li>{SYMBOLS["emulator"]}Worked in the emulator</li></ul>
<ul class="finding-list">
{items}</ul>
""")


BLOCKS = {
    "camera-back": lambda catalogue, origin: camera_back(catalogue),
    "camera-map": map_section,
    "film-looks": lambda catalogue, origin: film_looks(catalogue),
    "findings": lambda catalogue, origin: findings(catalogue),
}


def fill(catalogue, origin, page):
    """Replace this module's placeholders in a staged page."""
    for name, render in BLOCKS.items():
        marker = f"<!-- atlas:{name} -->"
        if marker in page:
            page = page.replace(marker, render(catalogue, origin))
    return page
