"""Shared pieces of generated pages: links, labels, and what a project or release says for one camera."""
from __future__ import annotations

import datetime as dt
from html import escape
from urllib.parse import urlencode

from atlas_core import KINDS, latest_release, link, newer_test_version, reference_status, slug


def view_path(row):
    return f"views/{KINDS[row['type']]}/{slug(row['id'])}.md"


def camera_path(camera_id):
    return f"views/cameras/{slug(camera_id)}.md"


def releases_path(project):
    return f"views/releases/{slug(project['id'])}.md"


def firmware_anchor(firmware):
    return "firmware-" + slug(firmware["id"])


def page_link(origin, row):
    """Where a record can be read. Stock firmware sits on its camera's page and venues on the Community page."""
    if row["type"] == "firmware":
        return link(origin, camera_path(row["camera_id"])) + "#" + firmware_anchor(row)
    if row["type"] == "community":
        return link(origin, "docs/community.md") + "#" + slug(row["id"])
    return link(origin, view_path(row))


def record_link(origin, row):
    return f"[{cell(row['title'])}]({page_link(origin, row)})"


def label(value):
    return str(value).replace("-", " ") if value is not None else "Unknown / not recorded"


def cell(value):
    return str(value).replace("|", "\\|").replace("\n", " ")


CAMERA_LINES = ("OM SYSTEM", "Olympus OM-D", "Olympus PEN", "Other")
PRESENCE = {"native": "Native", "dormant": "Dormant code", "partial": "Partial", "strings-only": "Strings only", "absent": "Absent"}
REFERENCE_STATUS = {"camera-confirmed": ("Camera-confirmed", "released"), "corroborated": ("Corroborated", "beta"),
                    "single-source": ("Single source", "planned"), "disputed": ("Disputed", "alpha"),
                    "draft": ("Draft, unverified (Discord)", "draft")}


def draft_pill(row):
    return ' <span class="pill pill-draft" data-review-status="draft">Draft, unverified (Discord)</span>' if row.get("review_status") == "draft" else ""


def obs_attribution(item):
    parts = [item[k] for k in ("author_handle", "message_date") if item.get(k)]
    if not parts and not item.get("message_url"):
        return ""
    label_text = ", ".join(parts) if parts else "message"
    return f" ([{cell(label_text)}]({item['message_url']}))" if item.get("message_url") else f" ({cell(label_text)})"


def ref_status_cell(records, row):
    status = reference_status(records, row)
    text = REFERENCE_STATUS[status][0]
    if row.get("review_status") == "draft":
        if status == "disputed":
            return f'{text} <span class="pill pill-draft" data-review-status="draft">Draft</span>'
        return f'<span class="pill pill-draft" data-review-status="draft">{text}</span>'
    return text


def camera_line(title):
    """Group a camera for navigation by its product line, derived from the record title."""
    if title.startswith("OM SYSTEM"):
        return "OM SYSTEM"
    if "OM-D" in title:
        return "Olympus OM-D"
    if "PEN" in title:
        return "Olympus PEN"
    return "Other"


def short_name(title):
    for prefix in ("OM SYSTEM ", "Olympus "):
        if title.startswith(prefix):
            return title[len(prefix):]
    return title


def plural(count, word, many=None):
    return f"{count} {word if count == 1 else (many or word + 's')}"


PROJECT_GROUPS = (("Camera modifications", ("mod", "experimental-fork")),
                  ("Research and tools", ("research", "emulator", "tool", "reference")))


STATUS_LABELS = {"released": "Available", "beta": "Beta", "alpha": "Alpha", "testing": "Testing",
                 "in-development": "In development", "planned": "Planned", "research": "Research"}


def camera_finder(catalogue, origin, research=False):
    """Render scoped links from the same identities used by the camera pages."""
    lines = ['<div class="camera-finder" markdown="1" hidden>',
             '<label for="camera-query">Find your camera</label>',
             '<input id="camera-query" type="search" placeholder="Model name or code, e.g. E148" autocomplete="off">',
             '<p role="status"></p>', '<div class="finder-results" markdown="1">']
    for camera in catalogue.of_type("camera"):
        names = [camera["title"], *camera["aliases"], *camera["model_codes"]]
        aliases = escape("|".join(names), quote=True)
        title = cell(short_name(camera["title"]))
        codes = ", ".join(camera["model_codes"])
        display = f"{title} · {codes}" if codes else title
        lines.append(f'[{display}]({link(origin, view_path(camera))}{'#research' if research else ''}){{ data-names="{aliases}" }}')
    lines.extend(["</div>", "</div>"])
    return "\n\n".join(lines) + "\n\n"


def risk_note(origin):
    guide = link(origin, "docs/before-you-install.md")
    return (f"\n**[Before you install]({guide})** · Unofficial firmware can stop your camera from starting. "
            "Recovery is not guaranteed."
            "\n{ .install-note }\n")


SHARES_FIRMWARE = ("**Includes camera firmware files.** This project's repository or downloads contain Olympus or OM SYSTEM firmware. "
                   "The Atlas links to it for the work it documents and doesn't endorse sharing firmware.")


def shares_firmware(repo):
    return bool(repo["screening"]["files"] or repo["screening"]["releases"])


def firmware_note(records, project):
    """Shown wherever a project is offered, when any of its repositories was found to hold vendor firmware."""
    shared = any(row["type"] == "repo" and project["id"] in row["project_ids"] and shares_firmware(row) for row in records.values())
    return SHARES_FIRMWARE + "\n{ .install-note }\n\n" if shared else ""


def project_group(row):
    return next(title for title, kinds in PROJECT_GROUPS if row["kind"] in kinds)


def nice_date(value):
    day = dt.date.fromisoformat(value)
    return f"{day.day} {day.strftime('%b %Y')}"


def pill(status):
    return f'<span class="pill pill-{status}">{STATUS_LABELS[status]}</span>'


def is_app(project):
    """A program for owners that works with the camera as it is, as opposed to a tool for firmware work."""
    topics = set(project["topics"])
    return project["kind"] == "tool" and bool(topics & {"interfaces", "capture", "colour"}) and not topics & {"platform", "patching", "emulation"}


RELEASE_LIMITS = {
    "reported-not-working": "The project reports that this build does not work on this camera.",
    "features-unspecified": "The release names this camera without saying which features it adds.",
}


def release_limit(release, camera_id):
    return RELEASE_LIMITS.get((release or {}).get("camera_limits", {}).get(camera_id))


def release_notices(release, records):
    lines = [f"**{cell(short_name(records[c]['title']))}:** {release_limit(release, c)}"
             for c in release.get("camera_limits", {})]
    if not lines:
        return ""
    notes = "" if release.get("removed_upstream") else f" [Read release notes]({release['url']})."
    return "\n\n" + " ".join(lines) + notes + "\n{ .release-warning }\n\n"


def release_name(release):
    return cell(release["tag"]) + (" (pre-release)" if release["prerelease"] else "")


def test_version_note(project, camera_id=None):
    """Points to a test version that is newer than the final release shown, or nothing."""
    release = newer_test_version(project, camera_id)
    if not release:
        return ""
    limit = release_limit(release, camera_id)
    return (f"Newer test version: [{release_name(release)}]({release['url']}), {nice_date(release['date'])}."
            + (f" {limit}" if limit else ""))


def asset_link(origin, path):
    return link(origin, "docs/" + path)


def release_line(origin, release, project=None):
    who = f"[{cell(project['title'])}]({link(origin, view_path(project))}) · " if project else ""
    badge = ' <span class="pill pill-alpha">Pre-release</span>' if release["prerelease"] else ""
    return f"{who}[{cell(release['tag'])}]({release['url']}) · {nice_date(release['date'])}{badge}"


MOD_KINDS = ("mod", "experimental-fork")
MENU_ROWS = 6


def project_target(origin, project, camera_id=None):
    target = link(origin, view_path(project))
    return target + "#for-" + slug(camera_id) if camera_id else target


EFFORT_LABELS = {
    "easy": "Easiest: download it and follow the steps",
    "some-setup": "Some setup: install a tool or find a file first",
    "expert": "For experienced users: build it yourself in a terminal",
}


def install_guide(project, camera_id, release=None):
    """The guide an owner should follow: the project's current guide, else the one tied to this release."""
    if release and release_limit(release, camera_id):
        return None
    exact = (release or {}).get("installation", {}).get(camera_id)
    current = next((g for g in project.get("install_guides", []) if g["camera_id"] == camera_id), None)
    if current and exact and current["firmware_id"] != exact["firmware_id"]:
        return exact
    return current or exact


def install_details(guide):
    """What installing involves and how to undo it, in plain words."""
    if "effort" not in guide:
        return ""
    back = f" [Steps for going back]({guide['going_back_url']})" if guide.get("going_back_url") else ""
    return (f'<div class="install-facts" markdown="1">\n\n'
            f"- **{EFFORT_LABELS[guide['effort']]}.** {guide['needs']}\n"
            f"- **Going back to stock.** {guide['going_back']}{back}\n\n</div>\n\n")


def testing_requests(project):
    return [item for item in project.get("work_items", [])
            if item.get("tester_camera_id") and item["state"] in ("open", "needs-evidence")]


def report_link(camera, project=None, build=None):
    fields = {"template": "camera-report.yml", "target": camera["title"] + " · stock firmware: "}
    if project:
        fields["package"] = project["title"] + " · " + (build or "build: ")
    title = "Report your result" if project else "Report a camera result"
    return f"[{title}](https://github.com/xulfr/om-firmware-atlas/issues/new?{urlencode(fields)})"


def installs(records, project, camera_id):
    """Whether a project offers something to put on this camera: a mod, or a published patch with a capability."""
    return project["kind"] in MOD_KINDS or any(
        records[f["capability_id"]]["availability"] == "published-release"
        for f in project.get("features", []) if camera_id in f["camera_ids"] and f.get("capability_id"))


def camera_note(project, camera_id):
    return next((entry["note"] for entry in project.get("camera_notes", []) if entry["camera_id"] == camera_id), "")


def camera_picture(project, camera_id):
    return next((image for image in project.get("images", []) if image.get("camera_id") == camera_id
                 or ("camera_id" not in image and project["camera_ids"] == [camera_id])), None)


def picture_markdown(origin, picture):
    return (f"![{cell(picture['alt'])}]({asset_link(origin, picture['path'])})\n{{ .hero-image }}\n\n"
            f"{picture['caption']} *{picture['credit']}.*\n{{ .image-caption }}\n\n")


def feature_anchor(feature):
    """Stable in-page anchor for a project feature card, so other pages can link to one feature."""
    return "feature-" + "-".join("".join(c if c.isalnum() else " " for c in feature["name"].lower()).split())


def evidence_label(row):
    return f"{label(row['method'])}; {label(row['outcome'])}; {row['quality']} report; {label(row['identity_level'])}"


def observation_heading(row):
    method = {"physical-camera": "Camera test", "emulator": "Emulator test",
              "static": "Code inspection", "upstream-description": "Project description"}[row["method"]]
    outcome = {"reported-pass": "reported working", "pass": "passed", "reported-fail": "reported failure",
               "fail": "failed", "inconclusive": "inconclusive"}[row["outcome"]]
    return f"{method} · {outcome}"


def result_mark(row):
    """The map's symbol for a test: a triangle worked, a cross failed, a dashed ring is an emulator. Always beside the words."""
    outcome = {"pass": "pass", "reported-pass": "pass", "fail": "fail", "reported-fail": "fail"}.get(row["outcome"], "other")
    if row["method"] == "emulator":
        outcome = "emulator" if outcome == "pass" else "other"
    elif row["method"] != "physical-camera":
        outcome = "other"
    return f'<span class="mark mark-{outcome}"></span>'


def symptom_title(catalogue, symptom_id):
    return catalogue.taxonomy["symptoms"][symptom_id]["title"]


def trait_title(catalogue, row):
    """Display name of a platform trait or native feature."""
    if row["category"] == "platform":
        return catalogue.taxonomy.get("traits", {}).get(row["trait"], {}).get("title", row["trait"])
    return catalogue.taxonomy["features"].get(row["feature_id"], {}).get("title", row["feature_id"])


def trait_value(row):
    if row["category"] == "platform":
        return row["value"]
    return PRESENCE[row["presence"]] + (f": {row['value']}" if row.get("value") else "")


def trait_rows(catalogue, category, firmware_ids):
    rows = [r for r in catalogue.of_type("reference") if r["category"] == category and r["firmware_ids"][0] in firmware_ids]
    order = list(catalogue.taxonomy.get("traits", {}) if category == "platform" else catalogue.taxonomy["features"])
    key = (lambda r: r["trait"]) if category == "platform" else (lambda r: r["feature_id"])
    return sorted(rows, key=lambda r: (order.index(key(r)) if key(r) in order else len(order), r["id"]))


def symptom_index(catalogue, path, hazards):
    """Hazards grouped by what the camera shows, across every body, so a reader can start from a symptom."""
    records = catalogue.records
    text = ("## Diagnose by symptom\n\nKnown causes of each symptom, on any body. A cause recorded for one camera is a "
            "lead to check on another, not a diagnosis: addresses and results never transfer between builds.\n\n")
    for symptom in catalogue.taxonomy.get("symptoms", {}):
        rows = [r for r in hazards if symptom in r.get("symptoms", [])]
        if not rows:
            continue
        text += f'<a id="{slug(symptom)}"></a>\n**{cell(symptom_title(catalogue, symptom))}**\n\n'
        text += "".join(f"- {record_link(path, r)}: {', '.join(short_name(records[c]['title']) for c in r['camera_ids'])} "
                        f"({REFERENCE_STATUS[reference_status(records, r)][0].lower()})\n" for r in rows) + "\n"
    return text


def menu_screen(features):
    """A camera-menu drawing of a feature list, for a project with no picture to show."""
    rows = "".join(f'<li{" class=is-picked" if i == 0 else ""}>{escape(f["name"], quote=True)}</li>'
                   for i, f in enumerate(features[:MENU_ROWS]))
    more = f"<p>and {len(features) - MENU_ROWS} more</p>" if len(features) > MENU_ROWS else ""
    return f'<div class="menu-screen"><ul>{rows}</ul>{more}</div>'


def filter_bar(scope, placeholder, **choices):
    """Controls that atlas.js uses to filter the rows or cards inside #scope. Hidden when scripts are off."""
    text = f'<div class="filter-bar" data-filter="{scope}" hidden>\n'
    text += f'<label>Search<input type="search" data-filter-text placeholder="{escape(placeholder, quote=True)}" autocomplete="off"></label>\n'
    for name, values in choices.items():
        options = "".join(f'<option value="{escape(value, quote=True)}">{escape(value)}</option>' for value in values)
        text += f'<label>{name.capitalize()}<select data-filter-by="{name}"><option value="">All</option>{options}</select></label>\n'
    return text + '<p role="status" data-filter-status></p>\n</div>\n\n'


def camera_names(records, camera_ids):
    return ", ".join(cell(short_name(records[c]["title"])) for c in camera_ids)
