"""Deterministic Markdown views and bounded reading routes."""
from __future__ import annotations

import json
from pathlib import Path

from atlas_core import GENERATED, KINDS, PAGE_KINDS, TRAIT_CATEGORIES, cost, link, reference_status, slug
from atlas_markup import (REFERENCE_STATUS, cell, draft_pill, evidence_label, label, nice_date, obs_attribution, record_link, releases_path,
                          report_link, symptom_title, trait_rows, trait_title, trait_value, view_path)
from atlas_pages import camera_index, camera_page, feature_index, mods_index, project_page, record_footer, release_history
from atlas_research import library, open_questions, reference_index, repository_list, tools_index, whats_new


def record_page(catalogue, row):
    """A claim, observation, source or reference entry on its own page."""
    records, path, kind = catalogue.records, view_path(row), row["type"]

    def ref(node_id):
        return record_link(path, records[node_id])

    def refs(ids):
        return ", ".join(ref(node_id) for node_id in ids) or "None catalogued"

    text = GENERATED + f"# {row['title']}\n\n{row['summary']}\n"
    if kind == "capability":
        text += f"\n**Camera:** {ref(row['camera_id'])} · **Project:** {ref(row['project_id'])}{draft_pill(row)}\n"
        text += f"\n**Firmware:** {ref(row['firmware_id']) if row['firmware_id'] else 'Unknown / unspecified'} · **Mod build:** {row['mod_build'] or 'unspecified'}\n"
        text += f"\n{row['assertion']}\n\n**Availability:** {label(row['availability'])}. **Implementation basis:** {label(row['implementation'])}.\n"
        text += "\n## Supporting observations\n\n"
        if not row["evidence_refs"]:
            text += "No separate test observation is catalogued. The assertion is attributed to its sources; release availability does not establish test coverage.\n"
        for node_id in row["evidence_refs"]:
            text += f"- {ref(node_id)} — {evidence_label(records[node_id])}.\n"
        if row["contradicting_refs"]:
            text += "\n## Contradicting observations\n\n" + refs(row["contradicting_refs"]) + ".\n"
        text += "\n## Limits\n\n" + ("\n".join(f"- {x}" for x in row["limitations"]) or "No additional limit recorded; follow the source scope.") + "\n"
    elif kind == "evidence":
        text += f"\n**{evidence_label(row)}.**{draft_pill(row)}\n"
        text += f"\n**Camera:** {ref(row['camera_id']) if row['camera_id'] else 'Not camera-specific'} · **Project:** {ref(row['project_id'])}\n"
        text += f"\n**Firmware:** {ref(row['firmware_id']) if row['firmware_id'] else 'Not recorded'} · **Mod build:** {row['mod_build'] or 'Not specified'}\n"
        if row["camera_id"]:
            text += "\n" + report_link(records[row["camera_id"]], records[row["project_id"]], row["mod_build"]) + "\n"
        text += f"\n**Provenance:** {label(row['provenance'])}. **Reported:** {row['reported_on']}. **Test date:** {row['tested_on'] or 'Not explicitly recorded'}.\n"
        text += f"\n**Reported/observed package SHA-256:** `{row['package_sha256']}`\n" if row["package_sha256"] else "\n**Reported/observed package SHA-256:** not recorded.\n"
        if row["expected_package_sha256"]:
            text += f"\n**Expected manifest SHA-256:** `{row['expected_package_sha256']}`. This does not establish the installed package identity.\n"
        text += "\n## Procedure and coverage\n\n" + (row["procedure"] or "No step-by-step procedure was supplied.") + "\n\n"
        text += "\n".join(f"- {x}" for x in row["coverage"]) + "\n"
        if row.get("emulator"):
            emulator = row["emulator"]
            text += f"\nEmulator: [{emulator['url']}]({emulator['url']}), revision `{emulator['revision']}`, model `{emulator['model']}`.\n"
            text += "\nStand-ins: " + ", ".join(emulator["stand_ins"]) + ".\n"
        text += "\n## Limits and assumptions\n\n" + ("\n".join(f"- {x}" for x in row["limitations"] + row["assumptions"]) or "None additionally recorded.") + "\n"
    elif kind == "source":
        original = (f"No longer available upstream (checked {nice_date(row['removed_upstream'])}). The original address was `{row['url']}`."
                    if row.get("removed_upstream") else f"**[Open original source]({row['url']})**")
        text += f"\n{original}\n\n**Kind:** {label(row['source_kind'])}. **Locator:** {row['locator']}.\n"
        if row["source_kind"] == "discord":
            parts = [f"**Server:** {row['server']}"]
            if row.get("channel"):
                parts.append(f"**Channel:** #{row['channel']}")
            if row.get("author_handle"):
                parts.append(f"**Author:** {row['author_handle']}")
            if row.get("message_date"):
                parts.append(f"**Message date:** {row['message_date']}")
            if row.get("message_url"):
                parts.append(f"[Message link]({row['message_url']})")
            text += "\n" + " · ".join(parts) + "\n"
            text += f"\n**Retrieved:** {row['retrieved_on']}. **Last source check:** {row['last_checked']}.\n"
        else:
            text += f"\n**Revision / release:** `{row['revision'] or 'Mutable page; no pinned revision'}`. **Retrieved:** {row['retrieved_on']}. **Last source check:** {row['last_checked']}.\n"
        text += f"\n**Publication:** {label(row['publication'])}. {row['reuse_note']}\n"
    elif kind == "reference":
        ref_status = reference_status(records, row)
        status, tone = REFERENCE_STATUS[ref_status]
        facts = [f"**Category:** {label(row['category'])}", f'<span class="pill pill-{tone}">{status}</span>']
        if row.get("review_status") == "draft" and ref_status == "disputed":
            facts.append('<span class="pill pill-draft" data-review-status="draft">Draft, unverified (Discord)</span>')
        if row.get("address"):
            address = row["address"]
            span = f"`{address['value']}`" + (f" to `{address['end']}`" if address.get("end") else "")
            facts.insert(1, f"**Address:** {span} ({label(address['space'])})")
        if row["category"] in TRAIT_CATEGORIES:
            facts.insert(1, f"**{cell(trait_title(catalogue, row))}:** {cell(trait_value(row))}")
        text += "\n" + " · ".join(facts) + "\n{ .facts }\n"
        text += f"\n**Build:** {refs(row['firmware_ids'])} · **Cameras:** {refs(row['camera_ids'])}\n"
        text += f"\n{row['note']}\n"
        if row.get("consequence"):
            text += f"\n> **What happens:** {row['consequence']}\n"
        if row.get("symptoms"):
            text += ("\n**Symptoms:** " + "; ".join(f"[{cell(symptom_title(catalogue, s))}]({link(path, 'views/reference/index.md')}#{slug(s)})"
                                                  for s in row["symptoms"]) + "\n")
        text += "\n## Observations\n\n"
        for item in row["observations"]:
            who = f" ({ref(item['project_id'])})" if item.get("project_id") else ""
            text += f"- **{label(item['method']).capitalize()}**{who}: {item['summary']} Source: {ref(item['source_ref'])}{obs_attribution(item)}.\n"
        if row["conflicts"]:
            text += "\n## Conflicting reports\n\n" + "".join(
                f"- {c['summary']} Source: {ref(c['source_ref'])}{obs_attribution(c)}.\n" for c in row["conflicts"]
            )
        if row.get("upstream_detail"):
            text += f"\n**[Full detail upstream]({row['upstream_detail']})**\n"
        else:
            text += "\n*Draft from Discord; no upstream repository detail link yet.*\n"
    return text + record_footer(catalogue, row)


def pages(catalogue):
    outputs = {}
    for row in catalogue.records.values():
        if row["type"] in PAGE_KINDS:
            build = {"camera": camera_page, "project": project_page}.get(row["type"], record_page)
            outputs[view_path(row)] = build(catalogue, row)
        if row["type"] == "project" and len(row["releases"]) > 1:
            outputs[releases_path(row)] = release_history(catalogue, row)
    outputs["views/cameras/index.md"] = camera_index(catalogue)
    outputs["views/mods/index.md"] = mods_index(catalogue)
    outputs["views/mods/features.md"] = feature_index(catalogue)
    outputs["views/whats-new.md"] = whats_new(catalogue)
    outputs["views/library/index.md"] = library(catalogue)
    outputs["views/reference/index.md"] = reference_index(catalogue)
    outputs["views/research/tools.md"] = tools_index(catalogue)
    outputs["views/research/questions.md"] = open_questions(catalogue)
    outputs["views/repos/index.md"] = repository_list(catalogue)
    return outputs


def render(catalogue):
    records = catalogue.records
    outputs = pages(catalogue)
    manifest = {}

    def reading_row(origin, path, description):
        size, tokens = cost(catalogue.root / path)
        manifest[path] = {"bytes": size, "approx_tokens": tokens, "method": "ceil(utf8-bytes/4)"}
        return f"| [{Path(path).name}]({link(origin, path)}) | {cell(description)} | {size:,} | ~{tokens:,} |\n"

    def route_table():
        return "| Read when relevant | Scope / purpose | Bytes | Approx. tokens |\n|---|---|---:|---:|\n"

    for camera in catalogue.of_type("camera"):
        path = f"agents/routes/cameras/{slug(camera['id'])}.md"
        text = GENERATED + f"# {camera['title']}\n\n{camera['summary']}\n\n"
        text += f"Exact ID: `{camera['id']}`. Codes: {', '.join(camera['model_codes'])}. [Human status view]({link(path, view_path(camera))}).\n\n"
        text += route_table() + reading_row(path, catalogue.paths[camera["id"]], "Identity and aliases")
        for record in catalogue.of_type("firmware"):
            if record["camera_id"] == camera["id"]:
                text += reading_row(path, catalogue.paths[record["id"]], record["title"])
        text += "\n## Existing project homes\n\n"
        for node_id in camera["project_ids"]:
            project = records[node_id]
            text += f"- [{project['title']}]({link(path, 'agents/routes/projects/' + slug(node_id) + '.md')}): {project['summary']}\n"
        files = sorted({catalogue.paths[r["id"]] for r in catalogue.of_type("capability") if r["camera_id"] == camera["id"]})
        if files:
            # The purpose is the same for every capability file, so state it once rather than on each row.
            text += "\nBuild-scoped capability assertions; follow evidence IDs only as needed.\n\n" + route_table()
            for file in files:
                text += reading_row(path, file, "Capabilities")
        if any(camera["id"] in r["camera_ids"] for r in catalogue.of_type("reference")):
            text += f"\nCompact technical reference for this camera: [reference shard](../reference/{slug(camera['id'])}.md).\n"
        text += "\nThen choose the [task topic](../topics/index.md). Read exact upstream sections only as needed. Do not transfer test results between models or packages.\n"
        outputs[path] = text

    for camera in catalogue.of_type("camera"):
        entries = [r for r in catalogue.of_type("reference") if camera["id"] in r["camera_ids"]]
        if not entries:
            continue
        path = f"agents/routes/reference/{slug(camera['id'])}.md"
        text = GENERATED + f"# Technical reference: {camera['title']}\n\n"
        has_drafts = any(r.get("review_status") == "draft" or reference_status(records, r) == "draft" for r in entries)
        draft_note = " Draft entries are unverified Discord leads, not confirmed facts." if has_drafts else ""
        text += f"Exact-build facts only: never apply an address to another build or body. Status: camera-confirmed > corroborated > single source; disputed entries list their conflict.{draft_note} Follow Detail for the explanation.\n\n"
        details = []

        def detail(url):
            if not url:
                return "—"
            if url not in details:
                details.append(url)
            return f"[d{details.index(url) + 1}]"

        hazards = [r for r in entries if r["category"] == "hazard"]
        if hazards:
            text += "## Trouble spots\n\n| Rule | Status | Detail |\n|---|---|---|\n"
            text += "".join(f"| {cell(r['title'])} | {reference_status(records, r)} | {detail(r['upstream_detail'])} |\n" for r in hazards) + "\n"
        for firmware in catalogue.of_type("firmware"):
            traits = trait_rows(catalogue, "platform", [firmware["id"]]) + trait_rows(catalogue, "native-feature", [firmware["id"]])
            traits = [r for r in traits if r in entries]
            if traits:
                text += f"## {firmware['id']}: platform and built-in features\n\n| Fact | Value | Status | Detail |\n|---|---|---|---|\n"
                text += "".join(f"| {cell(trait_title(catalogue, r))} | {cell(trait_value(r))} | {reference_status(records, r)} | {detail(r['upstream_detail'])} |\n" for r in traits) + "\n"
            rows = sorted((r for r in entries if r.get("address") and r["firmware_ids"] == [firmware["id"]]), key=lambda r: int(r["address"]["value"], 16))
            if rows:
                text += f"## {firmware['id']}\n\n| Name | Space | Address | Kind | Status | Detail |\n|---|---|---|---|---|---|\n"
                for r in rows:
                    span = r["address"]["value"] + (f"..{r['address']['end']}" if r["address"].get("end") else "")
                    text += f"| {cell(r['title'])} | {r['address']['space']} | `{span}` | {r['category']} | {reference_status(records, r)} | {detail(r['upstream_detail'])} |\n"
                text += "\n"
        text += "".join(f"[d{i + 1}]: {url}\n" for i, url in enumerate(details)) + "\n"
        text += f"Records: {', '.join(sorted({f'[{Path(catalogue.paths[r["id"]]).name}]({link(path, catalogue.paths[r["id"]])})' for r in entries}))}.\n"
        outputs[path] = text

    for project in catalogue.of_type("project"):
        path = f"agents/routes/projects/{slug(project['id'])}.md"
        text = GENERATED + f"# {project['title']}\n\n{project['summary']}\n\n[Contribution home]({project['contribution_home']}). {project['status_summary']}\n\n" + route_table()
        text += reading_row(path, catalogue.paths[project["id"]], "Project scope, related work and contribution destination")
        for file in dict.fromkeys(catalogue.paths[r["id"]] for r in project["releases"] if r.get("id")):
            text += reading_row(path, file, "Releases, newest first, with install details and warnings")
        files = sorted({catalogue.paths[s] for s in project["source_refs"]})
        files += sorted({catalogue.paths[e["id"]] for e in catalogue.of_type("evidence") if e["project_id"] == project["id"]})
        for file in dict.fromkeys(files):
            text += reading_row(path, file, "Find the relevant source/observation ID; use bounded reads")
        text += "\nFollow only relevant camera/topic routes. Upstream policies apply to work there; Atlas does not assign ownership across projects.\n"
        outputs[path] = text

    for topic, info in catalogue.taxonomy["topics"].items():
        path = f"agents/routes/topics/{topic}.md"
        text = GENERATED + f"# {info['title']}\n\n{info['summary']}\n\n" + route_table()
        for article in sorted(catalogue.articles.values(), key=lambda r: r["id"]):
            if topic in article["topics"]:
                text += reading_row(path, article["path"], article["summary"] + " Load when: " + "; ".join(article["load_when"]))
        if topic == "community":
            for file in sorted({catalogue.paths[r["id"]] for r in catalogue.of_type("community")}):
                text += reading_row(path, file, "Community links and their listing/check scope; not technical test evidence")
        text += "\nLoad declared guide dependencies first; at most three guides along a dependency path. A scoped upstream claim is not a community-wide rule.\n"
        outputs[path] = text

    for kind in ("camera", "project"):
        directory = KINDS[kind]
        path = f"agents/routes/{directory}/index.md"
        text = GENERATED + f"# Choose a {kind}\n\nOpen only the matching route.\n\n| Route | Scope |\n|---|---|\n"
        for row in catalogue.of_type(kind):
            text += f"| [{row['title']}]({slug(row['id'])}.md) | {cell(row['summary'])} |\n"
        if kind == "camera":
            text += "\nIf the model/generation is ambiguous, ask before applying target-specific information. An absent listing means a catalogue gap.\n"
        outputs[path] = text
    text = GENERATED + "# Choose a topic\n\n| Route | Scope |\n|---|---|\n"
    for topic, info in catalogue.taxonomy["topics"].items():
        text += f"| [{info['title']}]({topic}.md) | {info['summary']} |\n"
    outputs["agents/routes/topics/index.md"] = text
    outputs["agents/routes/manifest.json"] = json.dumps({"schema_version": 1, "files": manifest}, indent=2, sort_keys=True) + "\n"
    return outputs


def generated_diff(root, outputs):
    differences = []
    for path, text in outputs.items():
        target = root / path
        if not target.exists() or target.read_text(encoding="utf-8") != text:
            differences.append(path)
    for directory in ("views", "agents/routes"):
        for target in (root / directory).rglob("*"):
            if target.is_file() and target.suffix in (".md", ".json") and target.relative_to(root).as_posix() not in outputs:
                differences.append(target.relative_to(root).as_posix() + " (obsolete generated file)")
    return differences


def write_generated(root, outputs):
    root = root.resolve()
    for path, text in outputs.items():
        target = (root / path).resolve()
        if not target.is_relative_to(root) or not (path.startswith("views/") or path.startswith("agents/routes/")):
            raise ValueError(f"Refusing generated output outside owned directories: {path}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
    for directory in ("views", "agents/routes"):
        for target in (root / directory).rglob("*"):
            if target.is_file() and target.suffix in (".md", ".json") and target.relative_to(root).as_posix() not in outputs:
                if not target.resolve().is_relative_to((root / directory).resolve()):
                    raise ValueError(f"Refusing obsolete-file cleanup through symlink: {target}")
                target.unlink()
