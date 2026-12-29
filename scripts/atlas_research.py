"""Pages for people researching firmware: what is new, the library, the reference index, tools and open questions."""
from __future__ import annotations

import re

from atlas_core import GENERATED, link, slug
from atlas_markup import (MOD_KINDS, camera_names, cell, draft_pill, filter_bar, is_app, label, nice_date,
                          observation_heading, page_link, plural, record_link, ref_status_cell, result_mark, shares_firmware, short_name,
                          symptom_index, trait_rows, trait_title, trait_value, view_path)
from atlas_pages import project_card


def news(catalogue):
    """Dated entries for What's new: (date, kind, Markdown-ready title, link target or record, camera IDs, detail). A test also has its result mark."""
    records, entries = catalogue.records, []
    for release in catalogue.of_type("release"):
        if not release.get("removed_upstream"):
            project = records[release["project_id"]]
            entries.append(dict(date=release["date"], kind="Release", title=f"{project['title']} {release['tag']}", url=release["url"],
                                camera_ids=release["camera_ids"], detail=release["highlights"][0], id=release["id"]))
    for row in catalogue.of_type("evidence"):
        if row["method"] != "upstream-description":
            entries.append(dict(date=row["reported_on"], kind="Test result", title=row["title"], record=row,
                                camera_ids=[row["camera_id"]] if row["camera_id"] else [], detail=observation_heading(row), mark=result_mark(row) + " ", id=row["id"]))
    notes = {}
    for row in catalogue.of_type("source"):
        if row["source_kind"] == "github-file" and row.get("upstream_repo"):
            notes.setdefault((row["retrieved_on"], row["upstream_repo"]), []).append(row)
    for (date, repo), rows in notes.items():
        if len(rows) < 3:  # one or two pages are the notes of a release that is already listed
            continue
        names = "; ".join(row["title"] for row in rows[:3])
        more = f"; and {len(rows) - 3} more" if len(rows) > 3 else ""
        entries.append(dict(date=date, kind="Research notes", title=f"{plural(len(rows), 'page')} read from {repo}",
                            url=f"https://github.com/{repo}", camera_ids=[], detail=names + more, id=f"{repo}@{date}"))
    return sorted(entries, key=lambda e: (e["date"], e["id"]), reverse=True)


def month_name(date):
    return nice_date(date[:8] + "01").split(" ", 1)[1]


def whats_new(catalogue):
    path, records = "views/whats-new.md", catalogue.records
    entries = news(catalogue)
    cameras = sorted({c for e in entries for c in e["camera_ids"]}, key=lambda c: short_name(records[c]["title"]))
    text = GENERATED + ("# What's new\n\nReleases, test results and research notes, by the date each was published or, for notes, read for the Atlas. "
                        "A release here is one the Atlas has reviewed; a project may have a newer one.\n\n")
    text += filter_bar("news", "Project, camera or topic", kind=["Release", "Test result", "Research notes"],
                       camera=[short_name(records[c]["title"]) for c in cameras])
    text += '<div id="news" class="stack-table" markdown="1">\n\n'
    month = None
    for entry in entries:
        if entry["date"][:7] != month:
            text += "\n</div>\n\n" if month else ""
            month = entry["date"][:7]
            text += f'<div data-filter-group markdown="1">\n\n## {month_name(entry["date"])}\n\n| Date | What | Kind | Camera |\n|---|---|---|---|\n'
        target = entry.get("url") or page_link(path, entry["record"])
        text += (f"| {nice_date(entry['date']).rsplit(' ', 1)[0]} | [{cell(entry['title'])}]({target})<br>{entry.get('mark', '')}{cell(entry['detail'])} | "
                 f"{entry['kind']} | {camera_names(records, entry['camera_ids'])} |\n")
    return text + "\n</div>\n\n</div>\n"


def recent_news(catalogue, origin, limit=6):
    """The newest releases and test results, for the Research page."""
    lines, shown = [], {"Release": 0, "Test result": 0}
    for entry in news(catalogue):
        if entry["kind"] in shown and shown[entry["kind"]] < limit // 2:
            shown[entry["kind"]] += 1
            target = entry.get("url") or page_link(origin, entry["record"])
            scope = camera_names(catalogue.records, entry["camera_ids"][:3])
            detail = f" · {entry['mark']}{entry['detail']}" if entry["kind"] == "Test result" else ""
            lines.append(f"- [{cell(entry['title'])}]({target}) · {entry['kind']}{detail} · "
                         + (f"{scope} · " if scope else "") + nice_date(entry["date"]))
    return "\n".join(lines)


def library(catalogue):
    """Every test, claim and source in one filterable place."""
    path, records = "views/library/index.md", catalogue.records

    def camera(row):
        return cell(short_name(records[row["camera_id"]]["title"])) if row["camera_id"] else "Any"

    used = {r["camera_id"] for kind in ("evidence", "capability") for r in catalogue.of_type(kind) if r["camera_id"]}
    text = GENERATED + ("# Library\n\nThe records behind the Atlas: what was tested, what is claimed and where each fact comes from. "
                        f"[How to read the evidence]({link(path, 'docs/evidence.md')}).\n\n")
    text += filter_bar("library", "Title, project or build", kind=["Test", "Claim", "Source"],
                       camera=sorted(short_name(records[c]["title"]) for c in used))
    text += '<div id="library" class="stack-table" markdown="1">\n\n<div data-filter-group data-kind="Test" markdown="1">\n\n'
    text += "## Tests and observations { #tests }\n\nWhat one person saw on one build, on a camera, in an emulator or in the code.\n\n"
    text += "| Observation | Result | Camera | Date |\n|---|---|---|---|\n"
    for row in sorted(catalogue.of_type("evidence"), key=lambda r: (r["reported_on"], r["id"]), reverse=True):
        text += f"| {record_link(path, row)}{draft_pill(row)} | {result_mark(row)} {observation_heading(row)} | {camera(row)} | {nice_date(row['reported_on'])} |\n"
    text += ('\n</div>\n\n<div data-filter-group data-kind="Claim" markdown="1">\n\n## Claims { #claims }\n\n'
             "What a project says one build does on one camera, with the tests that support or contradict it.\n\n"
             "| Claim | Project and build | Camera | Tests |\n|---|---|---|---|\n")
    for row in catalogue.of_type("capability"):
        tests = plural(len(row["evidence_refs"]), "test") if row["evidence_refs"] else "None"
        if row["contradicting_refs"]:
            tests += f", {len(row['contradicting_refs'])} contradicting"
        text += (f"| {record_link(path, row)}{draft_pill(row)} | {cell(records[row['project_id']]['title'])}, {cell(row['mod_build'] or 'build not stated')} | "
                 f"{camera(row)} | {tests} |\n")
    text += ('\n</div>\n\n<div data-filter-group data-kind="Source" markdown="1">\n\n## Sources { #sources }\n\n'
             "Everything the Atlas cites, at the version it read.\n\n| Source | From | Last checked |\n|---|---|---|\n")
    for row in sorted(catalogue.of_type("source"), key=lambda r: ((r.get("upstream_repo") or "~").lower(), r["title"].lower())):
        text += f"| {record_link(path, row)} | {cell(row.get('upstream_repo') or label(row['source_kind']))} | {nice_date(row['last_checked'])} |\n"
    return text + "\n</div>\n\n</div>\n"


def apps_index(catalogue):
    path = "views/mods/apps.md"
    rows = sorted((r for r in catalogue.of_type("project") if is_app(r)), key=lambda r: r["title"].lower())
    text = GENERATED + ("# Apps for your camera\n\nRemote control, photo transfer and recipe programs from the community. They run outside the camera and do not replace its firmware, "
                        "so there is nothing to install on the camera. The cameras named are the ones each project tested or was made for.\n\n")
    return text + '<div class="project-grid" markdown="1">\n\n' + "".join(project_card(catalogue, path, r) for r in rows) + "</div>\n"


def tools_index(catalogue):
    path = "views/research/tools.md"
    rows = [r for r in catalogue.of_type("project") if r["kind"] not in MOD_KINDS and not is_app(r)]
    rows.sort(key=lambda r: (bool(r.get("images")), r["title"]), reverse=True)
    text = GENERATED + ("# Research tools and notes\n\nEmulators, analysis tools and firmware notes to build on. "
                        "Each is run by its own maintainers. "
                        f"Looking for a remote control or photo transfer? See [apps for your camera]({link(path, 'views/mods/apps.md')}).\n\n")
    text += '<div class="project-grid" markdown="1">\n\n' + "".join(project_card(catalogue, path, r) for r in rows) + "</div>\n\n"
    text += (f"- [Research workbench](https://github.com/xulfr/om-firmware-atlas/blob/main/workbench/README.md): analyse firmware on your own computer and link it to these records.\n"
             f"- [All repositories]({link(path, 'views/repos/index.md')}), including ones found but not reviewed yet.\n")
    return text


SOURCE_NOTE = re.compile(r"\s*\((?:[^()]*#[^()]*)\)")


def question_line(item):
    """A short title for an open question. The project page keeps the full wording and where it was reported."""
    text = re.sub(r"\[(?:observed|unverified lead)\] ", "", SOURCE_NOTE.sub("", item["summary"])).strip()
    title, separator, rest = text.partition(": ")
    if separator and len(title) < 60:
        return title, re.split(r"(?<=[.;])\s", rest, maxsplit=1)[0].rstrip(".;")
    return re.split(r"(?<=\.)\s", text, maxsplit=1)[0].rstrip("."), ""


def open_questions(catalogue):
    path = "views/research/questions.md"
    text = GENERATED + ("# Open research questions\n\nProblems that projects have asked about or that need a test on a real camera. "
                        "Reports from chat are leads, not confirmed faults.\n\n")
    for project in catalogue.of_type("project"):
        items = [i for i in project.get("work_items", []) if i["state"] in ("open", "needs-evidence", "proposed")]
        if not items:
            continue
        text += f"## [{cell(project['title'])}]({link(path, view_path(project))}#research-notes) {{ #{slug(project['id'])} }}\n\n"
        for item in items:
            title, rest = question_line(item)
            text += f"- **[{cell(title)}]({item['url']}).**{' ' + (rest if re.match('[~v]+[0-9]', rest) else rest[0].upper() + rest[1:]) + '.' if rest else ''}{draft_pill(item)}\n"
        text += "\n"
    return text


def reference_index(catalogue):
    """Shared hazards and side-by-side build facts. Each camera's addresses are on its own page."""
    path, records = "views/reference/index.md", catalogue.records
    rows = catalogue.of_type("reference")
    text = GENERATED + ("# Technical reference\n\nShort, sourced facts to build on: known trouble spots, what each stock firmware contains and how the platforms differ. "
                        "Each entry links the upstream section that explains it.\n\n")
    text += ("[Trouble spots](#trouble-spots) · [Diagnose by symptom](#diagnose-by-symptom) · [Firmware builds](#firmware-builds) · "
             "[Built-in features](#built-in-features-by-build) · [Platforms](#platform-by-build)\n{ .page-jumps }\n\n"
             '<div class="draft-filter" data-draft-filter hidden>\n'
             '  <label><input type="checkbox" data-draft-toggle checked> Show unverified Discord drafts</label>\n</div>\n\n')
    hazards = [r for r in rows if r["category"] == "hazard"]
    if hazards:
        text += "## Trouble spots\n\n| Rule | Cameras | Status |\n|---|---|---|\n"
        text += "".join(f"| {record_link(path, r)} | {camera_names(records, r['camera_ids'])} | {ref_status_cell(records, r)} |\n" for r in hazards)
        text += "\n" + symptom_index(catalogue, path, hazards)
    text += ("## Firmware builds and their addresses { #firmware-builds }\n\nThe stock versions that work starts from. "
             "Named addresses are listed on each camera's page.\n\n| Firmware | Camera | Internal build | Named addresses |\n|---|---|---|---|\n")
    for firmware in catalogue.of_type("firmware"):
        camera = records[firmware["camera_id"]]
        count = sum(1 for r in rows if r.get("address") and r["firmware_ids"] == [firmware["id"]])
        found = f"[{count}]({link(path, view_path(camera))}#address-list)" if count else "None yet"
        text += f"| {record_link(path, firmware)} | {cell(short_name(camera['title']))} | {label(firmware['internal_build'])} | {found} |\n"
    text += "\n"
    for category, heading, intro in (
            ("native-feature", "Built-in features by build", "What each stock firmware contains, before any project changes it. Absent means checked and not found; a blank cell means nobody has recorded it."),
            ("platform", "Platform by build", "Hardware and layout facts per stock firmware build.")):
        cat_rows = [r for r in rows if r["category"] == category]
        builds = [f for f in catalogue.of_type("firmware") if any(r["firmware_ids"][0] == f["id"] for r in cat_rows)]
        if not builds:
            continue
        keys = list(dict.fromkeys(r.get("trait") or r["feature_id"] for r in trait_rows(catalogue, category, [f["id"] for f in builds])))
        text += f"## {heading}\n\n{intro}\n\n| | " + " | ".join(cell(f"{short_name(records[f['camera_id']]['title'])} {f['version']}") for f in builds) + " |\n"
        text += "|---|" + "---|" * len(builds) + "\n"
        for key in keys:
            cells = []
            for firmware in builds:
                match = next((r for r in cat_rows if (r.get("trait") or r["feature_id"]) == key and r["firmware_ids"][0] == firmware["id"]), None)
                mark = ' <span class="draft-mark" data-review-status="draft">(draft)</span>' if match and match.get("review_status") == "draft" else ""
                cells.append(f"[{cell(trait_value(match))}]({link(path, view_path(match))}){mark}" if match else "")
            title = trait_title(catalogue, {"category": category, "trait": key, "feature_id": key})
            text += f"| {cell(title)} | " + " | ".join(cells) + " |\n"
        text += "\n"
    return text + ("What belongs here, and what stays upstream: [the reference policy](../../maintenance/reference-policy.md). "
                   "For detailed research, start with [Olympus firmware research](../projects/oly-fw-analysis.md).\n")


def venues(catalogue, origin):
    """Where to talk, for the Community page."""
    text = '<div class="venue-grid" markdown="1">\n\n'
    for row in catalogue.of_type("community"):
        text += f'<div class="person-card" id="{slug(row["id"])}" markdown="1">\n\n[{cell(row["title"])}]({row["url"]}){{ .venue-title }}\n\n{row["summary"]}\n\n'
        projects = ", ".join(record_link(origin, catalogue.records[p]) for p in row["project_ids"])
        verb = "added" if row["link_state"] == "unchecked" else "checked"
        checked = f"Link {verb} {nice_date(row['checked_on'])}"
        text += (f"Projects: {projects}. " if projects else "") + f"{checked}.\n{{ .card-meta }}\n\n</div>\n\n"
    return text + "</div>\n"


TEST_CLAIMS = {"camera-tested": "Tested on a camera, says the author", "emulator-only": "Tested in an emulator only, says the author",
               "untested": "Not tested, says the author", "do-not-install": "The author says not to install it",
               "not-stated": "No test stated", "not-applicable": "Notes or tools, nothing to install"}


def repository_list(catalogue):
    """Every upstream repository the Atlas follows, then the ones found but not reviewed yet."""
    records, path = catalogue.records, "views/repos/index.md"
    rows = sorted(catalogue.of_type("repo"), key=lambda r: r["full_name"].lower())
    text = GENERATED + ("# Repositories\n\nThe GitHub repositories behind the Atlas. A listing is not an endorsement or a review of the code. "
                        "Licences are what each repository states.\n\n")

    def home(row):
        return f"[{cell(row['full_name'])}](https://github.com/{row['full_name']})"

    def licence(row):
        return "; ".join((item["spdx"] or "No standard licence") + (f" ({cell(item['covers'])})" if len(row["licences"]) > 1 else "")
                         for item in row["licences"]) or "None stated"

    listed = [row for row in rows if row["listing"] in ("listed", "gone")]
    text += "## In the Atlas\n\n| Repository | Projects | Licence |\n|---|---|---|\n"
    for row in listed:
        projects = ", ".join(f"[{cell(records[p]['title'])}]({link(path, view_path(records[p]))})" for p in row["project_ids"])
        gone = " (no longer on GitHub)" if row["listing"] == "gone" else ""
        text += f"| {home(row) if not gone else cell(row['full_name'])}{gone} | {projects} | {licence(row)} |\n"
    candidates = [row for row in rows if row["listing"] == "candidate"]
    if candidates:
        text += ("\n## Found, not reviewed yet\n\nThese were found by searching and only screened. Nobody has checked their claims for the Atlas, "
                 "and the test column repeats what each author says.\n\n| Repository | What it is | Cameras | Tested |\n|---|---|---|---|\n")
        for row in candidates:
            cameras = ", ".join(cell(short_name(records[c]["title"])) if c in records else c.split(".", 1)[1].upper() for c in row.get("likely_cameras", []))
            shared = " Includes camera firmware files." if shares_firmware(row) else ""
            text += f"| {home(row)} | {cell(row['about'])}{shared} | {cameras or 'Not specific'} | {TEST_CLAIMS[row['test_claim']['level']]} |\n"
    if any(shares_firmware(row) for row in rows if row["listing"] != "declined"):
        text += "\nSome repositories include Olympus or OM SYSTEM firmware files. The Atlas links to them for the work they document and doesn't endorse sharing firmware.\n"
    return text


def people_markdown(catalogue, origin):
    """Maintainers and the projects they run, derived from project records."""
    people = {}
    for project in catalogue.of_type("project"):
        for person in project.get("maintainers", []):
            people.setdefault((person["label"], person["url"]), []).append(project)
    text = '<div class="people-grid" markdown="1">\n\n'
    for (name, url), projects in sorted(people.items(), key=lambda item: item[0][0].lower()):
        text += '<div class="person-card" markdown="1">\n\n'
        text += f"[{cell(name)}]({url}){{ .card-title }}\n\n"
        text += ", ".join(f"[{cell(p['title'])}]({link(origin, view_path(p))})" for p in projects) + "\n{ .card-meta }\n\n</div>\n\n"
    return text + "</div>\n"
