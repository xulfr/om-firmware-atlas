"""Pages for people choosing a mod: cameras, the mods gallery, project pages and home-page highlights."""
from __future__ import annotations

import re
from html import escape

from atlas_core import GENERATED, TRAIT_CATEGORIES, link, reference_status, slug
from atlas_markup import (CAMERA_LINES, MOD_KINDS, REFERENCE_STATUS, asset_link, camera_finder, camera_line, camera_names,
                          camera_note, camera_picture, cell, draft_pill, feature_anchor, filter_bar, firmware_anchor,
                          firmware_note, install_details, install_guide, installs, is_app, label, latest_release, menu_screen,
                          newer_test_version, nice_date, observation_heading, page_link, picture_markdown, pill, plural, project_group,
                          project_target, record_link, ref_status_cell, release_limit, release_line, release_name, result_mark,
                          release_notices, releases_path, report_link, risk_note, short_name, test_version_note, testing_requests,
                          trait_rows, trait_title, trait_value, view_path)


def research_highlights(origin, camera, mods, records):
    """What research projects have run on this camera itself, for pages that otherwise look empty to an owner."""
    camera_id = camera["id"]
    shown = {project["id"] for project in mods}
    text = ""
    for project in (records[p] for p in camera["project_ids"]):
        if project["id"] in shown:
            continue
        lines = ""
        for feature in project.get("features", []):
            if camera_id not in feature["camera_ids"] or not feature.get("capability_id"):
                continue
            capability = records[feature["capability_id"]]
            tests = [records[e] for e in capability["evidence_refs"] if records[e]["method"] == "physical-camera"
                     and records[e]["outcome"] in ("pass", "reported-pass")]
            if capability["camera_id"] == camera_id and tests:
                lines += (f"- **{cell(feature['name'])}.** {capability['summary']} "
                          f"[{observation_heading(tests[0])}]({link(origin, view_path(tests[0]))})\n")
        if lines:
            text += f"### {cell(project['title'])} {{ #{slug(project['id'])} }}\n\n{project.get('tagline', project['summary'])}\n\n{lines}\n"
            if picture := camera_picture(project, camera_id):
                text += picture_markdown(origin, picture)
            text += f"[See everything this project covers]({project_target(origin, project, camera_id)})\n\n"
    if not text:
        return ""
    return ("\n## What researchers have running { #research-highlights }\n\n"
            "These ran on a real camera in test builds. They are research, not downloads.\n\n" + text)


def camera_mods(records, camera):
    """The camera's installable projects: those with an install guide first, and finished releases before test versions."""
    camera_id = camera["id"]
    mods = [records[p] for p in camera["project_ids"] if installs(records, records[p], camera_id)]

    def order(project):
        release = latest_release(project, camera_id)
        return not install_guide(project, camera_id, release), not release or release["prerelease"], project["title"]
    return sorted(mods, key=order)


def similar_cameras(catalogue, camera):
    """Models an owner could mistake for this one: the same name apart from its Mark."""
    def family(row):
        return re.sub(r" \(?Mark .*", "", short_name(row["title"]))
    return [row for row in catalogue.of_type("camera") if row["id"] != camera["id"] and family(row) == family(camera)]


def camera_check(catalogue, origin, camera, builds):
    """The first thing to settle before installing anything: is this the right camera and firmware?"""
    name = short_name(camera["title"])
    text = f"- **Check the model.** These mods are for the {name} only."
    if others := similar_cameras(catalogue, camera):
        pages = " and ".join(f"[{cell(short_name(o['title']))}]({page_link(origin, o)})" for o in others)
        text += f" The {pages} {'is a different camera' if len(others) == 1 else 'are different cameras'}."
    text += "\n"
    if builds:
        versions = " or ".join(sorted({catalogue.records[f]["version"] for f in builds}))
        text += f"- **Check the firmware.** The mods below start from official firmware {versions}. Your camera's settings show its version.\n"
    return text + "\n"


def test_summary(origin, project, release, install, observations):
    """What has been reported about this exact release, in one sentence with its links."""
    reports = [ev for ev in observations if ev["project_id"] == project["id"] and ev["method"] == "physical-camera"]
    same_release = [ev for ev in reports if ev["mod_build"] == release["tag"]]
    exact = [ev for ev in same_release if not install or ev["firmware_id"] == install["firmware_id"]]
    if exact:
        return " · ".join(f"{result_mark(ev)} [{observation_heading(ev)}]({link(origin, view_path(ev))})"
                          + (" (partial report)" if ev["quality"] == "partial" else "") for ev in exact)
    text = "No camera test recorded for this release on the listed stock firmware." if same_release else (
        "No camera test recorded for this release.")
    if reports:
        other = reports[0]
        text += (f" See the camera report for [{cell(other['mod_build'] or 'a build with no recorded label')}]"
                 f"({link(origin, view_path(other))}).")
    return text


def released_panel(origin, camera, project, release, observations, records):
    """One mod an owner can install today, in the order the questions come up."""
    camera_id = camera["id"]
    limit = release_limit(release, camera_id)
    install = install_guide(project, camera_id, release)
    features = [f for f in project.get("features", []) if camera_id in f["camera_ids"]
                and f["status"] in ("released", "beta", "alpha")]
    text = f'\n<section class="model-panel" markdown="1">\n\n## {cell(project["title"])} {{ #{slug(project["id"])} }}\n\n'
    text += firmware_note(records, project)
    if note := camera_note(project, camera_id):
        text += note + "\n\n"
    scope = f" · For official firmware {records[install['firmware_id']]['version']}" if install else ""
    text += f"**{release_name(release)}**, {nice_date(release['date'])}{scope}\n{{ .release-scope }}\n\n"
    if note := test_version_note(project, camera_id):
        text += note + "\n{ .release-scope }\n\n"
    if limit:
        text += f"**{limit}**\n{{ .release-warning }}\n\n"
    if release.get("warning"):
        text += release["warning"] + "\n{ .release-warning }\n\n"
    if install and not limit:
        same_page = install["url"] == release["url"]
        text += f"[{'Install instructions & files' if same_page else 'Install guide'}]({install['url']}){{ .btn .btn-primary }}"
        if not same_page:
            text += f" · [Release notes & files]({release['url']})"
    else:
        text += f"[Read release notes]({release['url']})"
        if not limit:
            text += " · No separate install guide is recorded. Look for instructions in the release notes."
    text += "\n\n"
    if not limit:
        if features:
            text += "**What you get**\n\n" + "".join(f"- **{cell(f['name'])}.** {f['summary']}\n" for f in features[:3])
            if len(features) > 3:
                text += f"- [{plural(len(features) - 3, 'more feature')}]({project_target(origin, project)}#features)\n"
            text += "\n"
        if picture := camera_picture(project, camera_id):
            text += picture_markdown(origin, picture)
        text += f"**How it was tested.** {test_summary(origin, project, release, install, observations)}\n\n"
        if install:
            text += install_details(install)
    return text + f"[Full project details]({project_target(origin, project, camera_id)})\n\n</section>\n"


def waiting_entry(origin, records, camera, project):
    """A project without a release for this camera yet."""
    camera_id = camera["id"]
    text = f'### {cell(project["title"])} {{ #{slug(project["id"])} }}\n\n'
    text += (camera_note(project, camera_id) or project.get("tagline", project["summary"])) + "\n\n"
    features = [f for f in project.get("features", []) if camera_id in f["camera_ids"]
                and f["status"] in ("released", "beta", "alpha", "testing")]
    if guide := install_guide(project, camera_id):
        text += "".join(f"- **{cell(f['name'])}.** {f['summary']}\n" for f in features[:4]) + "\n"
        if picture := camera_picture(project, camera_id):
            text += picture_markdown(origin, picture)
        text += firmware_note(records, project)
        text += ("No release page is published. The install guide says where to get the file.\n\n" if guide["effort"] == "easy"
                 else "No release is published, so you build this yourself.\n\n")
        text += f"[Install guide]({guide['url']}){{ .btn .btn-ghost }}\n\n" + install_details(guide)
    text += f"[Full project details]({project_target(origin, project, camera_id)})"
    for request in testing_requests(project):
        if request["tester_camera_id"] == camera_id:
            text += f" · [View the testing request]({request['url']})"
    return text + "\n\n"


def camera_apps(records, camera):
    return [records[p] for p in camera["project_ids"] if is_app(records[p])]


def app_list(origin, camera, apps):
    if not apps:
        return ""
    return ("\n## Apps for this camera { #apps }\n\nThese run on your phone, computer or another device. They do not replace the camera's firmware.\n\n"
            + "".join(f"- **[{cell(p['title'])}]({project_target(origin, p, camera['id'])}).** {p['summary']}\n" for p in apps))


def install_view(catalogue, origin, camera, observations):
    records, camera_id = catalogue.records, camera["id"]
    mods = camera_mods(records, camera)
    released = [(p, r) for p in mods if (r := latest_release(p, camera_id))]
    usable = [(p, r) for p, r in released if not release_limit(r, camera_id)]
    waiting = [p for p in mods if not latest_release(p, camera_id)]
    highlights = research_highlights(origin, camera, mods, records)
    apps = camera_apps(records, camera)
    text = ""
    if len(mods) > 1:
        jumps = [f"[{cell(p['title'])}](#{slug(p['id'])})" for p, _ in released]
        if waiting:
            jumps.append("[In development](#in-development)")
        text += "On this page: " + " · ".join(jumps) + "\n{ .page-jumps }\n\n"
    if usable or any(install_guide(p, camera_id) for p in mods):
        builds = {g["firmware_id"] for p in mods if (g := install_guide(p, camera_id, latest_release(p, camera_id)))}
        text += risk_note(origin) + "\n" + camera_check(catalogue, origin, camera, builds)
    if not released:
        text += "No firmware release is published for this camera yet."
        nearest = "#in-development" if mods else "#research-highlights" if highlights else "#apps" if apps else ""
        invitation = "See the apps you can use" if nearest == "#apps" else "See what is being worked on"
        text += f" [{invitation}]({nearest}).\n" if nearest else (
            " [See what is known about its firmware](#research).\n")
    for project, release in released:
        text += released_panel(origin, camera, project, release, observations, records)
    if waiting:
        text += "\n## In development { #in-development }\n\n" + "".join(waiting_entry(origin, records, camera, p) for p in waiting)
    text += highlights + app_list(origin, camera, apps)
    text += "\n## Going back, and getting help { #help }\n\n"
    text += (f"- [Go back to stock]({link(origin, 'docs/going-back.md')}), or read what to do "
             f"[if the camera will not start]({link(origin, 'docs/going-back.md')}#if-the-camera-will-not-start).\n"
             f"- [Ask other owners]({link(origin, 'docs/community.md')}).\n")
    if released:
        text += f"- {report_link(camera)}, whether it worked or not.\n"
    return text


def findings_table(catalogue, origin, camera, observations):
    """Every claim recorded for a camera with the tests behind it, then tests that belong to no claim."""
    records = catalogue.records
    claims = [r for r in catalogue.of_type("capability") if r["camera_id"] == camera["id"]]
    linked = {obs for cap in claims for key in ("evidence_refs", "contradicting_refs") for obs in cap[key]}
    text = ""
    if claims:
        text += ("Each result belongs to the project and build in its row. An emulator run does not show how a real camera behaves.\n\n"
                 '<div class="stack-table" markdown="1">\n\n'
                 "| Finding | Tested | Project and build | Available as |\n|---|---|---|---|\n")
        for cap in claims:
            tests = [f"{result_mark(records[o])} [{observation_heading(records[o])}]({page_link(origin, records[o])}), {records[o]['quality']} report"
                     for o in cap["evidence_refs"]]
            tests += [f"Contradicting: {result_mark(records[o])} [{observation_heading(records[o])}]({page_link(origin, records[o])})" for o in cap["contradicting_refs"]]
            project = records[cap["project_id"]]
            text += (f"| {record_link(origin, cap)}{draft_pill(cap)} | {'<br>'.join(tests) or 'No test recorded'} | "
                     f"[{cell(project['title'])}]({project_target(origin, project, camera['id'])}), {cell(cap['mod_build'] or 'build not stated')} | "
                     f"{label(cap['availability']).capitalize()} |\n")
        text += "\n</div>\n"
    else:
        text += "No finding is catalogued yet. This is a gap in the Atlas, not a sign that nothing is possible.\n"
    others = [ev for ev in observations if ev["id"] not in linked]
    if others:
        text += "\n### Other observations\n\n"
        text += "".join(f"- {result_mark(ev)} **{observation_heading(ev)}** · {record_link(origin, ev)}\n" for ev in others)
    return text


def firmware_section(catalogue, origin, firmware):
    """One stock build: identity, then what the Atlas knows about its platform and built-in features."""
    records = catalogue.records
    text = f"### {cell(firmware['title'])} {{ #{firmware_anchor(firmware)} }}\n\n{firmware['summary']}\n\n"
    text += f"- **Internal build:** {label(firmware['internal_build'])}\n"
    text += "- **Container SHA-256:** " + (f"`{firmware['container_sha256']}`" if firmware["container_sha256"] else "not recorded") + "\n"
    text += f"- **Identity:** {firmware['identity_note']}\n\n"
    for category, heading in (("platform", "Platform"), ("native-feature", "Built-in features")):
        if rows := trait_rows(catalogue, category, [firmware["id"]]):
            text += f"#### {heading}\n\n| | Value | Status |\n|---|---|---|\n"
            text += "".join(f"| [{cell(trait_title(catalogue, r))}]({page_link(origin, r)}) | {cell(trait_value(r))} | {ref_status_cell(records, r)} |\n"
                            for r in rows) + "\n"
    return text


def address_section(catalogue, origin, camera):
    """Named addresses for this camera's builds, with a filter once the list is long."""
    text, count = "", 0
    for firmware in catalogue.of_type("firmware"):
        if firmware["camera_id"] != camera["id"]:
            continue
        rows = [r for r in catalogue.of_type("reference") if r.get("address") and r["firmware_ids"] == [firmware["id"]]]
        rows.sort(key=lambda r: (r["address"]["space"], int(r["address"]["value"], 16)))
        if not rows:
            continue
        count += len(rows)
        text += f"### {cell(firmware['title'])}: {plural(len(rows), 'address', 'addresses')}\n\n| Name | Address | Kind | Status |\n|---|---|---|---|\n"
        text += "".join(f"| {record_link(origin, r)} | `{r['address']['value']}` | {label(r['category']).capitalize()} | "
                        f"{ref_status_cell(catalogue.records, r)} |\n" for r in rows) + "\n"
    if not text:
        return ""
    controls = filter_bar("addresses", "Name or address", kind=sorted({label(r["category"]).capitalize() for r in catalogue.of_type("reference")
                          if r.get("address") and camera["id"] in r["camera_ids"]})) if count > 12 else ""
    return ("\n## Named addresses { #address-list }\n\nEach address belongs to one exact build and never transfers to another.\n\n"
            + controls + '<div id="addresses" class="stack-table" markdown="1">\n\n' + text + "</div>\n")


def research_view(catalogue, origin, camera, observations):
    records = catalogue.records
    firmwares = [r for r in catalogue.of_type("firmware") if r["camera_id"] == camera["id"]]
    text = ("[Findings and tests](#evidence) · [Firmware and platform](#platform) · "
            "[Projects](#projects-and-repositories)\n{ .page-jumps }\n")
    text += "\n## Findings and tests { #evidence }\n\n" + findings_table(catalogue, origin, camera, observations)
    text += "\n## Firmware and platform { #platform }\n\n"
    text += "".join(firmware_section(catalogue, origin, f) for f in firmwares) or "No stock firmware build is catalogued for this camera.\n"
    hazards = [r for r in catalogue.of_type("reference") if r["category"] == "hazard" and camera["id"] in r["camera_ids"]]
    if hazards:
        text += "\n## Known trouble spots { #trouble-spots }\n\n"
        text += "".join(f"- {record_link(origin, r)} ({REFERENCE_STATUS[reference_status(records, r)][0].lower()})\n" for r in hazards)
    others = [r for r in catalogue.of_type("reference") if camera["id"] in r["camera_ids"] and not r.get("address")
              and r["category"] not in (*TRAIT_CATEGORIES, "hazard")]
    if others:
        text += "\n## Other reference entries\n\n" + "".join(f"- {record_link(origin, r)}\n" for r in others)
    text += "\n## Projects and repositories\n\n"
    text += "".join(f"- [{cell(p['title'])}]({project_target(origin, p, camera['id'])}) · [Repository or project home]({p['url']})\n"
                    for p in (records[p] for p in camera["project_ids"])) or "No projects are catalogued for this model yet.\n"
    return text + address_section(catalogue, origin, camera)


def record_footer(catalogue, row):
    path = view_path(row)
    text = "\n## Sources and record\n\n"
    if row.get("source_refs"):
        text += "\n".join(f"- {record_link(path, catalogue.records[source])}" for source in row["source_refs"]) + "\n\n"
    text += f"[Canonical record]({link(path, catalogue.paths[row['id']])}) · Last reviewed {nice_date(row['last_reviewed'])}.\n"
    if row.get("supersedes"):
        text += "\nReplaces: " + ", ".join(record_link(path, catalogue.records[r]) for r in row["supersedes"]) + ".\n"
    return text


def camera_page(catalogue, camera):
    """One address per camera: how to install something, and what is known about its firmware."""
    origin = view_path(camera)
    observations = [ev for ev in catalogue.of_type("evidence") if ev["camera_id"] == camera["id"]]
    observations.sort(key=lambda ev: (ev["reported_on"], ev["id"]), reverse=True)
    text = GENERATED + f"# {camera['title']}\n\n"
    if camera["model_codes"]:
        text += f"Model {', '.join(camera['model_codes'])}\n{{ .camera-id }}\n\n"
    if camera.get("about"):
        text += f"{camera['about']}\n\n"
    text += "[Install a mod](#install) [Research](#research)\n{ .view-switch }\n\n"
    text += '<section class="camera-view" id="install" data-view markdown="1">\n\n'
    text += install_view(catalogue, origin, camera, observations).rstrip() + "\n\n</section>\n\n"
    text += '<section class="camera-view" id="research" data-view markdown="1">\n\n'
    text += research_view(catalogue, origin, camera, observations).rstrip() + "\n" + record_footer(catalogue, camera) + "\n</section>\n"
    return text


def camera_index(catalogue):
    records, path = catalogue.records, "views/cameras/index.md"
    text = GENERATED + "# Cameras\n\nChoose your exact model to see what you can install, and what is known about its firmware.\n\n"
    text += camera_finder(catalogue, path)
    text += f"[Browse cameras by TruePic generation]({link(path, 'docs/truepic-generations.md')}).\n\n"
    for line in CAMERA_LINES:
        members = sorted((r for r in catalogue.of_type("camera") if camera_line(r["title"]) == line), key=lambda r: r["title"])
        if not members:
            continue
        text += f"## {line}\n\n" + '<div class="camera-grid" markdown="1">\n\n'
        for row in members:
            mods, apps = camera_mods(records, row), camera_apps(records, row)
            releases = [r for p in mods if (r := latest_release(p, row["id"]))]
            meta = [plural(len(mods), "mod or port", "mods or ports")
                    + (f", {len(releases)} with a release" if releases else ", none released yet") if mods
                    else f"No mods yet, {plural(len(apps), 'app', 'apps')}" if apps else "No mods yet, research only"]
            meta += [f"{release_name(r)}: {limit}" for r in releases if (limit := release_limit(r, row["id"]))]
            text += '<div class="camera-card" markdown="1">\n\n'
            text += f"[{cell(short_name(row['title']))}]({link(path, view_path(row))}){{ .card-title }}\n\n"
            if row["model_codes"]:
                text += f"{', '.join(row['model_codes'])}\n{{ .model-code }}\n\n"
            text += f"{row['summary']}\n\n"
            text += " · ".join(meta) + "\n{ .card-meta }\n\n</div>\n\n"
        text += "</div>\n\n"
    return text + camera_updates(catalogue, path)


def camera_updates(catalogue, origin):
    text = '<section class="camera-updates" markdown="1">\n\n'
    requests = [(project, item) for project in catalogue.of_type("project") for item in testing_requests(project)]
    if requests:
        text += '<div class="tester-panel" markdown="1">\n\n## Projects looking for testers\n\n'
        for project, item in requests:
            camera = catalogue.records[item["tester_camera_id"]]
            target = project_target(origin, project, camera["id"])
            text += f"**[{cell(short_name(camera['title']))} · {cell(project['title'])}]({target})**\n\n"
            text += f"{item['summary']}. [View the testing request]({item['url']})\n\n"
        text += "</div>\n\n"
    releases = [(release, project) for project in catalogue.of_type("project") if (release := latest_release(project))]
    releases.sort(key=lambda pair: (pair[0]["date"], pair[1]["title"]), reverse=True)
    if releases:
        text += f'## Recent releases\n\n[Everything new, with test results]({link(origin, "views/whats-new.md")})\n\n<div class="release-list" markdown="1">\n\n'
        for release, project in releases[:6]:
            cameras = ", ".join(short_name(catalogue.records[c]["title"]) for c in release["camera_ids"])
            text += '<div class="release-item" markdown="1">\n\n'
            text += f"**{cell(cameras or 'Camera scope unspecified')}**\n{{ .release-model }}\n\n"
            text += release_line(origin, release, project) + "\n{ .release-head }\n\n"
            text += release_notices(release, catalogue.records)
            text += release["highlights"][0] + "\n\n</div>\n\n"
        text += "</div>\n\n"
    text += "</section>\n"
    return text


STATUS_ORDER = ("released", "beta", "alpha", "testing", "in-development", "planned", "research")


def mods_index(catalogue):
    """The gallery: every mod, pictures first, newest release first."""
    path = "views/mods/index.md"
    rows = [r for r in catalogue.of_type("project") if r["kind"] in MOD_KINDS]
    rows.sort(key=lambda r: (bool(latest_release(r)), bool(r.get("images")), (latest_release(r) or {}).get("date", ""), r["title"]), reverse=True)
    offered = sorted({c for r in rows for c in r["camera_ids"]}, key=lambda c: short_name(catalogue.records[c]["title"]))
    text = GENERATED + ("# Mods\n\nWhat people have built for these cameras. Each project is independent, with its own home and maintainers, "
                        "and describes its own features. A listing is not an endorsement.\n\n")
    text += f"[Browse by feature](features.md){{ .btn .btn-primary }} [Find your camera]({link(path, 'views/cameras/index.md')}){{ .btn .btn-ghost }}\n{{ .cta-row }}\n\n"
    text += filter_bar("mods", "Name or feature", camera=[short_name(catalogue.records[c]["title"]) for c in offered])
    text += "Menu lists on a dark screen are drawn by the Atlas from the project's feature list. They are not screenshots.\n{ .image-caption }\n\n"
    text += '<div class="project-grid" id="mods" markdown="1">\n\n' + "".join(project_card(catalogue, path, r) for r in rows) + "</div>\n\n"
    text += (f"Looking for emulators, analysis tools or notes? See [research tools]({link(path, 'views/research/tools.md')}). "
             f"To control the camera or copy photos without changing its firmware, see [apps for your camera]({link(path, 'views/mods/apps.md')}).\n")
    return text


def feature_index(catalogue):
    """One feature across every project that offers it, so a reader can start from what they want."""
    path, records = "views/mods/features.md", catalogue.records
    found = {}
    for project in catalogue.of_type("project"):
        for feature in project.get("features", []):
            for theme in feature.get("themes", []):
                found.setdefault(theme, []).append((project, feature))
    themes = [(key, info) for key, info in catalogue.taxonomy["themes"].items() if key in found]
    cameras = sorted({c for rows in found.values() for _, f in rows for c in f["camera_ids"]}, key=lambda c: short_name(records[c]["title"]))
    text = GENERATED + ("# Browse mods by feature\n\nStart from what you want the camera to do. The status is the project's own, "
                        "and a feature only works on the cameras in its row.\n\n")
    text += filter_bar("features", "Feature or project", camera=[short_name(records[c]["title"]) for c in cameras])
    text += '<div id="features" class="stack-table" markdown="1">\n\n'
    for key, info in themes:
        text += f'<div data-filter-group markdown="1">\n\n## {info["title"]} {{ #{key} }}\n\n{info["summary"]}\n\n'
        text += "| Feature | Project | Camera | Status |\n|---|---|---|---|\n"
        for project, feature in sorted(found[key], key=lambda item: (STATUS_ORDER.index(item[1]["status"]), item[0]["title"], item[1]["name"])):
            target = f"{link(path, view_path(project))}#{feature_anchor(feature)}"
            text += (f"| [{cell(feature['name'])}]({target}) | {cell(project['title'])} | "
                     f"{camera_names(records, feature['camera_ids']) or 'Not stated'} | {pill(feature['status'])} |\n")
        text += "\n</div>\n\n"
    return text + "</div>\n"


def project_card(catalogue, origin, row):
    names = "|".join(cell(short_name(catalogue.records[c]["title"])) for c in row["camera_ids"])
    text = f'<div class="project-card" data-filter-item data-camera="{escape(names, quote=True)}" markdown="1">\n\n'
    if row.get("images"):
        picture = row["images"][0]
        text += f"![{cell(picture['alt'])}]({asset_link(origin, picture['path'])})\n{{ .card-image }}\n\n"
    elif row["kind"] in MOD_KINDS and row.get("features"):
        text += f'<div class="card-screen">{menu_screen(row["features"])}</div>\n\n'
    text += f"[{cell(row['title'])}]({project_target(origin, row)}){{ .card-title }}\n\n"
    text += f"{row.get('tagline', row['summary'])}\n\n"
    names = [f["name"] for f in row.get("features", []) if f["status"] != "planned"][:3]
    if names and row.get("images"):
        text += " · ".join(names) + "\n{ .card-features }\n\n"
    offered = [c for c in row["camera_ids"] if latest_release(row, c)
               or any(c in f["camera_ids"] for f in row.get("features", []))]
    names = [short_name(catalogue.records[c]["title"]) for c in offered or row["camera_ids"]]
    if names:
        text += "For: " + ", ".join(names) + "\n{ .card-cameras }\n\n"
    release = latest_release(row)
    meta = f"Latest: {release_name(release)}, {nice_date(release['date'])}" if release else "No release yet" if row["kind"] in MOD_KINDS else label(row["kind"]).capitalize()
    text += meta + "\n{ .card-meta }\n\n"
    if note := test_version_note(row):
        text += note + "\n{ .card-meta }\n\n"
    if release:
        text += release_notices(release, catalogue.records)
    return text + "</div>\n\n"


def for_camera(row, camera):
    """What a project has for one camera, and where to get it, for that camera's page."""
    camera_id = camera["id"]
    note = camera_note(row, camera_id)
    features = [f for f in row.get("features", []) if camera_id in f["camera_ids"]]
    if len(features) > 3:
        names = [f["name"] for f in features[:3]]
        listed = f"{len(features)} features, including {names[0]}, {names[1]} and {names[2]}"
    else:
        listed = ", ".join(f"{f['name']} ({label(f['status'])})" for f in features)
    if note:
        text = note
    elif row["kind"] in MOD_KINDS:
        text = (f"{listed[0].upper()}{listed[1:]}." if len(features) > 3 else f"Listed for this camera: {listed}.") if listed else "No features are listed for this camera."
    else:
        kind = {"research": "a research project", "tool": "a tool", "emulator": "an emulator", "reference": "a reference guide"}.get(row["kind"], label(row["kind"]))
        text = f"{kind[0].upper()}{kind[1:]}; it does not change the camera." + (f" Covers this camera for: {listed}." if listed else " Its own page says what it holds for this model.")
    release = latest_release(row, camera_id)
    links = row.get("links", [])
    guide = next((item for item in links if any(word in item["label"].lower()
                  for word in ("guide", "try it", "use"))), None)
    limit = release_limit(release, camera_id)
    details = f"**For this camera:** {text}\n{{ .card-for }}\n\n" if text else ""
    test_note = test_version_note(row, camera_id)
    if test_note:
        test_note += "\n{ .card-get }\n\n"
    if limit:
        return details + f"**{release_name(release)} · {limit}** [Read release notes]({release['url']}).\n{{ .release-warning }}\n\n" + test_note
    if release:
        get = f"[{release_name(release)}]({release['url']}), {nice_date(release['date'])}"
        if install := install_guide(row, camera_id, release):
            if install["url"] != release["url"]:
                get += f" · [Install guide]({install['url']})"
        else:
            get += ". See the release notes for this model."
    elif row["kind"] in MOD_KINDS:
        get = "No release for this camera yet."
    elif guide:
        get = f"[{cell(guide['label'])}]({guide['url']})"
    else:
        get = f"[Project home]({row['url']})"
    return details + f"**Get it:** {get}\n{{ .card-get }}\n\n" + test_note


def project_actions(project, records):
    links = [{"label": "Project home", "url": project["url"]},
             {"label": "Ask or report issues", "url": project["contribution_home"]}, *project.get("links", [])]
    guides = {}
    for camera in project["camera_ids"]:
        release = latest_release(project, camera)
        guide = install_guide(project, camera, release)
        if release and guide:
            guides[camera] = guide["url"]
    requests = testing_requests(project)
    if len(set(guides.values())) == 1:
        label = "Read the install guide"
        if len(guides) == 1 and len(project["camera_ids"]) > 1:
            label = f"Read the {short_name(records[next(iter(guides))]['title'])} install guide"
        primary = {"label": label, "url": next(iter(guides.values()))}
    elif requests:
        primary = {"label": "View the testing request", "url": requests[0]["url"]}
    else:
        primary = links[0]
    buttons = [f"[{cell(primary['label'])}]({primary['url']}){{ .btn .btn-primary }}"]
    show_general_install_links = project["kind"] not in MOD_KINDS or not project.get("releases")
    buttons.extend(f"[{cell(item['label'])}]({item['url']}){{ .btn .btn-ghost }}"
                   for item in links if item["url"] != primary["url"]
                   and (show_general_install_links or "install" not in item["label"].lower()))
    return '<div class="cta-row" markdown="1">\n\n' + "\n".join(buttons) + "\n\n</div>\n"


def release_entry(release, project, records):
    text = '<div class="release-item" markdown="1">\n\n'
    removed = release.get("removed_upstream")
    title = cell(release["title"]) if removed else f"[{cell(release['title'])}]({release['url']})"
    text += (f"**{title}**" + (' <span class="pill pill-alpha">Pre-release</span>' if release["prerelease"] else "")
             + f" · {nice_date(release['date'])}\n{{ .release-head }}\n\n")
    text += "\n".join(f"- {h}" for h in release["highlights"]) + "\n\n" + release_notices(release, records)
    if removed:
        text += f"No longer on GitHub (checked {nice_date(removed)}). Kept here as history.\n{{ .release-scope }}\n\n"
    if release.get("warning"):
        text += f"{release['warning']}\n{{ .release-warning }}\n\n"
    if release["camera_ids"] and not removed:
        text += " · ".join(f"{cell(short_name(records[c]['title']))}: {report_link(records[c], project, release['tag'])}"
                           for c in release["camera_ids"]) + "\n{ .release-scope }\n\n"
    return text + "</div>\n\n"


def release_history(catalogue, project):
    path = releases_path(project)
    text = GENERATED + f"# {project['title']}: releases\n\n"
    text += f"{plural(len(project['releases']), 'release')}, newest first. [Back to the project]({link(path, view_path(project))}).\n\n"
    return text + "".join(release_entry(r, project, catalogue.records) for r in project["releases"])


def project_page(catalogue, row):
    records, path = catalogue.records, view_path(row)
    can_install = any(installs(records, row, c) for c in row["camera_ids"])
    text = GENERATED + f"# {row['title']}\n\n{row.get('tagline', row['summary'])}\n\n"
    if can_install:
        text += risk_note(path) + "\n"
    text += firmware_note(records, row) + project_actions(row, records)
    facts = [f"**Type:** {label(row['kind'])}"]
    if row["camera_ids"]:
        facts.append("**Cameras:** " + ", ".join(f"[{cell(short_name(records[c]['title']))}](#for-{slug(c)})" for c in row["camera_ids"]))
    release = latest_release(row)
    if release:
        facts.append(f"**Latest release:** [{release_name(release)}]({release['url']}), {nice_date(release['date'])}")
    if note := test_version_note(row):
        facts.append(note.replace("Newer test version:", "**Newer test version:**").removesuffix("."))
    if row.get("maintainers"):
        facts.append("**Maintained by** " + ", ".join(f"[{cell(m['label'])}]({m['url']})" for m in row["maintainers"]))
    text += "\n" + " · ".join(facts) + "\n{ .facts }\n"
    if release:
        text += release_notices(release, records)
    images = row.get("images", [])
    if images:
        text += "\n" + picture_markdown(path, images[0])
    elif row.get("features"):
        text += (f'\n<div class="drawn-screen">{menu_screen(row["features"])}</div>\n\n'
                 "Drawn by the Atlas from the project's feature list. Not a screenshot.\n{ .image-caption }\n")
    text += "\n## About\n\n" + "\n\n".join(row.get("description", [row["status_summary"]])) + "\n"
    if row.get("goals"):
        text += "\n### What it's working towards\n\n" + "\n".join(f"- {g}" for g in row["goals"]) + "\n"
    text += project_cameras(catalogue, path, row) + project_features(records, path, row)
    if len(images) > 1:
        text += "\n## Gallery\n\n" + '<div class="gallery" markdown="1">\n\n'
        for picture in images[1:]:
            text += (f'<div class="gallery-item" markdown="1">\n\n![{cell(picture["alt"])}]({asset_link(path, picture["path"])})\n\n'
                     f'{picture["caption"]} *{picture["credit"]}.*\n{{ .image-caption }}\n\n</div>\n\n')
        text += "</div>\n"
    if row.get("releases"):
        text += "\n## Latest release { #releases }\n\n" + release_entry(release or row["releases"][0], row, records)
        if test := newer_test_version(row):
            text += "### Newer test version { #test-version }\n\n" + release_entry(test, row, records)
        if len(row["releases"]) > 1:
            text += f"[All {len(row['releases'])} releases]({link(path, releases_path(row))})\n"
    text += "\n## Status and open questions { #research-notes }\n\n" + row["status_summary"] + "\n"
    if row.get("work_items"):
        text += "\n" + "".join(f"- [{cell(item['summary'])}]({item['url']}){draft_pill(item)} ({label(item['state'])})\n" for item in row["work_items"])
    talk = [record_link(path, r) for r in catalogue.of_type("community") if row["id"] in r["project_ids"]]
    if talk or can_install:
        text += "\n## Talk and report { #where-to-talk }\n\n"
        if talk:
            text += f"Talk about it at {', '.join(talk)}. For a bug you can repeat, use the project's issue tracker.\n"
        if can_install:
            text += f"\n[Report a camera result]({link(path, 'docs/report.md')}), whether it worked or not.\n"
    if row["related_projects"]:
        text += "\n## Related work\n\n" + ", ".join(record_link(path, records[p]) for p in row["related_projects"]) + "\n"
    return text + record_footer(catalogue, row)


def project_cameras(catalogue, path, row):
    """What the project offers each camera, with links to that camera's own page."""
    records = catalogue.records
    cameras = list(row["camera_ids"])
    cameras.extend(c["id"] for c in catalogue.of_type("camera") if row["id"] in c["project_ids"] and c["id"] not in cameras)
    if not cameras:
        return ""
    text = "\n## Cameras\n\n"
    for camera_id in cameras:
        camera = records[camera_id]
        title = next((a for a in camera["aliases"] if a.startswith("Original ")), short_name(camera["title"]))
        text += f'<div class="model-panel" markdown="1">\n\n### {cell(title)} {{ #for-{slug(camera_id)} }}\n\n'
        selected = latest_release(row, camera_id)
        if selected and not release_limit(selected, camera_id) and installs(records, row, camera_id):
            text += f"[Before you install: risks and recovery]({link(path, 'docs/before-you-install.md')})\n\n"
        if camera_id in row["camera_ids"]:
            text += for_camera(row, camera)
        else:
            text += "The camera page links this project as a research reference.\n\n"
            claims = [record_link(path, cap) for cap in catalogue.of_type("capability")
                      if cap["camera_id"] == camera_id and cap["project_id"] == row["id"]]
            if claims:
                text += "Recorded findings: " + ", ".join(claims) + ".\n\n"
        for item in testing_requests(row):
            if item["tester_camera_id"] == camera_id:
                text += f"[View the testing request]({item['url']}){{ .btn .btn-primary }}\n\n"
        page = link(path, view_path(camera))
        text += f"[Install a mod on this camera]({page}) · [Research and tests]({page}#research)\n\n</div>\n\n"
    return text


def project_features(records, path, row):
    if not row.get("features"):
        return ""
    text = ("\n## Features\n\nAs the project describes them. Status is the project's own; linked evidence is what the Atlas has on record.\n\n"
            '<div class="feature-grid" markdown="1">\n\n')
    for feature in row["features"]:
        text += '<div class="feature-card" markdown="1">\n\n'
        text += (f"**{cell(feature['name'])}** {pill(feature['status'])}{draft_pill(feature)}\n{{ .feature-head #{feature_anchor(feature)} }}\n\n"
                 f"{feature['summary']}\n\n")
        meta = []
        if feature["camera_ids"]:
            meta.append(", ".join(f"[{cell(short_name(records[c]['title']))}]({link(path, view_path(records[c]))})" for c in feature["camera_ids"]))
        if feature.get("since"):
            meta.append(f"since {feature['since']}")
        if feature.get("capability_id"):
            meta.append(f"[Evidence]({link(path, view_path(records[feature['capability_id']]))})")
        if meta:
            text += " · ".join(meta) + "\n{ .card-meta }\n\n"
        text += "</div>\n\n"
    return text + "</div>\n"


SHOWCASE_LIMIT = 6


def showcase_items(catalogue):
    """One agreed project image per project, newest release first, scoped to the camera it shows.

    An image without camera_id belongs to the project's only camera; a multi-model image without
    camera_id stays on the project pages, as the record format says."""
    items = []
    for project in catalogue.of_type("project"):
        for picture in project.get("images", []):
            camera_id = picture.get("camera_id") or (project["camera_ids"][0] if len(project["camera_ids"]) == 1 else None)
            if camera_id:
                items.append((project, picture, camera_id, latest_release(project, camera_id)))
                break
    items.sort(key=lambda item: (bool(item[3]), (item[3] or {}).get("date", ""), item[0]["title"]), reverse=True)
    return items[:SHOWCASE_LIMIT]


def showcase_scope(project, release):
    if release:
        return release["tag"] + (" · test version" if release["prerelease"] else "")
    return "Research" if project_group(project) == "Research and tools" else "No release yet"


SPOTLIGHT_LIMIT = 2


def spotlight_items(catalogue, today):
    """Features a reviewed record asks to highlight on the homepage, until their own end date.

    The end date is required, so a highlight can never outlive the review that set it; the
    newest `since` release comes first."""
    items = []
    for project in catalogue.of_type("project"):
        releases = {r["tag"]: r for r in project.get("releases", [])}
        for feature in project.get("features", []):
            until = feature.get("spotlight_until")
            if until and today.isoformat() <= until:
                items.append((project, feature, releases.get(feature.get("since"))))
    items.sort(key=lambda item: ((item[2] or {}).get("date", ""), item[0]["title"], item[1]["name"]), reverse=True)
    return items[:SPOTLIGHT_LIMIT]


def spotlight(catalogue, origin, today):
    """Homepage band for new features; empty when nothing is highlighted, so the page needs no edit.

    The scope names the release that introduced the feature; the notes link and warning come from
    the newest release for the feature's camera, which is what a reader would install today."""
    items = spotlight_items(catalogue, today)
    if not items:
        return ""
    records = catalogue.records
    text = '<section class="home-spotlight" markdown="1">\n\n'
    for project, feature, introduced in items:
        cameras = ", ".join(cell(short_name(records[c]["title"])) for c in feature["camera_ids"])
        current = latest_release(project, feature["camera_ids"][0]) if feature["camera_ids"] else latest_release(project)
        page = link(origin, view_path(project))
        text += '<div class="spotlight-card" markdown="1">\n\n'
        scope = [f"New in {cell(project['title'])}", cameras]
        if introduced:
            scope.append("since " + cell(introduced["tag"]))
        text += " · ".join(s for s in scope if s) + "\n{ .spotlight-scope }\n\n"
        text += f"## {cell(feature['name'])} {pill(feature['status'])}\n\n{feature['summary']}\n\n"
        text += f"[About this feature]({page}#{feature_anchor(feature)}){{ .btn .btn-primary }}\n\n"
        more = []
        if current:
            more.append(f"[{cell(current['tag'])} release notes]({current['url']})")
        if feature.get("capability_id"):
            more.append(f"[What has been tested]({link(origin, view_path(records[feature['capability_id']]))})")
        if more:
            text += " · ".join(more) + "\n{ .spotlight-links }\n\n"
        if current and current.get("warning"):
            text += f"{current['warning']}\n{{ .release-warning }}\n\n"
        text += "</div>\n\n"
    return text + "</section>\n"


def atlas_counts(catalogue):
    """Headline counts for the homepage, from the same records as every other page."""
    tests = [row for row in catalogue.of_type("evidence") if row["method"] == "physical-camera"]
    return (f"{plural(len(catalogue.of_type('camera')), 'camera')} · "
            f"{plural(len(catalogue.of_type('project')), 'project')} · "
            f"{plural(len(tests), 'recorded camera test')}\n{{ .home-counts }}\n")
