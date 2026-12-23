"""Keep old addresses working: every page that was merged or moved sends its readers, and their #section, to the new place."""
from __future__ import annotations

import json
import os
import re
from html import escape

from atlas_core import slug
from atlas_markup import firmware_anchor


def forwards(catalogue):
    """Old site address -> (new address, section to use when the old link names none, {old section: new address}).

    A section that is not in the map is kept as it is, because merged pages kept their section names."""
    moved = {
        "knowledge/": ("research/", "topics", {}),
        "views/research/": ("views/cameras/", "", {}),
        "views/projects/": ("views/mods/", "", {"research-and-tools": "views/research/tools/", "open-research-questions": "views/research/questions/",
                                                "camera-modifications": "views/mods/"}),
        "views/evidence/": ("views/library/", "tests", {}),
        "views/capabilities/": ("views/library/", "claims", {}),
        "views/sources/": ("views/library/", "sources", {}),
        "views/firmware/": ("views/reference/", "firmware-builds", {}),
        "views/community/": ("community/", "where-to-talk", {}),
        "views/showcases/": ("views/cameras/", "", {}),
    }
    for row in catalogue.of_type("camera"):
        name = slug(row["id"])
        page = f"views/cameras/{name}/"
        moved[f"views/research/{name}/"] = (page, "research", {})
        moved[f"views/showcases/{name}/"] = (page, "", {f"{name}-showcase": page})
    for row in catalogue.of_type("firmware"):
        page = f"views/cameras/{slug(row['camera_id'])}/"
        moved[f"views/firmware/{slug(row['id'])}/"] = (page, firmware_anchor(row), {
            "platform": f"{page}#platform", "built-in-features": f"{page}#{firmware_anchor(row)}", "technical-reference": f"{page}#research"})
    for row in catalogue.of_type("community"):
        moved[f"views/community/{slug(row['id'])}/"] = ("community/", slug(row["id"]), {})
    return moved


def forward_page(old, target, section, sections, site_url):
    depth = os.path.relpath(".", old).replace(os.sep, "/") + "/"
    default = depth + target + (f"#{section}" if section else "")
    script = (f"var to={json.dumps(depth + target)},sections={json.dumps({k: depth + v for k, v in sections.items()})},"
              f"from=location.hash.slice(1);location.replace(from?sections[from]||to+'#'+from:{json.dumps(default)});")
    return ("<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n<title>This page has moved</title>\n"
            f'<link rel="canonical" href="{escape(site_url + target)}">\n<meta name="robots" content="noindex">\n'
            f"<script>{script}</script>\n"
            f'<noscript><meta http-equiv="refresh" content="0; url={escape(default)}"></noscript>\n</head>\n'
            f'<body><p>This page has moved. <a href="{escape(default)}">Open the new page</a>.</p></body>\n</html>\n')


def write_forwards(catalogue, site, site_url):
    """Write the forwarding pages into a built site. Refuse a forward to a page or section that does not exist."""
    for old, (target, section, sections) in forwards(catalogue).items():
        page = site / old / "index.html"
        if page.exists():
            raise ValueError(f"Forwarding would replace the live page {old}.")
        for address in [target + (f"#{section}" if section else ""), *sections.values()]:
            path, _, anchor = address.partition("#")
            destination = site / path / "index.html"
            if not destination.exists() or anchor and not re.search(rf'id="{re.escape(anchor)}"', destination.read_text(encoding="utf-8")):
                raise ValueError(f"{old} forwards to {address}, which is not in the built site.")
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(forward_page(old, target, section, sections, site_url), encoding="utf-8")
