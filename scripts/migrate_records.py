#!/usr/bin/env python3
"""One-off: convert records written before decision 0013 to repository, release and slim source records.

  python scripts/migrate_records.py [records directory]

Safe to run again, and on drafts: rows already in the new form are left alone. Every GitHub repository a source
names needs a record in records/repos/ first."""
from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

FILE_URL = re.compile(r"https://github\.com/([^/]+/[^/]+)/blob/([0-9a-f]{40})/([^?#]+)(?:#(.+))?$")
RELEASE_URL = re.compile(r"https://github\.com/([^/]+/[^/]+)/releases(?:/tag/([^/?#]+))?$")
DEFAULT_REUSE = "Linked and synthesised; upstream material retains its own terms."
SOURCE_ORDER = ("type", "id", "title", "summary", "topics", "source_kind", "repo_id", "path", "section", "commit", "tracked_ref",
                "tag", "newest_tag", "url", "revision", "locator", "removed_upstream", "published_on", "last_reviewed", "last_checked",
                "retrieved_on", "content_sha256")


class Dumper(yaml.SafeDumper):
    def ignore_aliases(self, data):
        return True


def dump(rows):
    return yaml.dump({"schema_version": 1, "records": rows}, Dumper=Dumper, sort_keys=False, allow_unicode=True, width=118)


def plain(value):
    """YAML dates back to the text the records use."""
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [plain(v) for v in value]
    return value.isoformat() if hasattr(value, "isoformat") else value


def load(path):
    return plain(yaml.safe_load(path.read_text(encoding="utf-8")))["records"]


def release_id(project_id, tag):
    return "release." + project_id.split(".", 1)[1] + "." + re.sub(r"[^a-z0-9.-]+", "-", tag.lower())


def slim_source(row, repos):
    if row["source_kind"] in ("github-file", "github-release") and "url" not in row:
        return row
    row = dict(row)
    repo, revision = row.pop("upstream_repo", None), row.pop("revision", None)
    if repo and repo.lower() in repos:
        row["repo_id"] = repos[repo.lower()]
    file, release = FILE_URL.match(row["url"]), RELEASE_URL.match(row["url"])
    if row["source_kind"] == "github-file" and file:
        row.update(path=file[3], commit=file[2])
        if file[4]:
            row["section"] = file[4]
        if row.get("locator") == file[3]:
            del row["locator"]
    elif row["source_kind"] == "github-release" and release:
        row["tag" if release[2] else "newest_tag"] = release[2] or revision
        if (row.get("locator") or "").lower() == "release notes":
            del row["locator"]
    elif revision:
        row["revision"] = revision
    if row["source_kind"] in ("github-file", "github-release"):
        if "repo_id" not in row:
            raise SystemExit(f"{row['id']}: add {repo} to records/repos/ first.")
        del row["url"]
    for field in ("last_checked", "retrieved_on"):
        if row.get(field) == row["last_reviewed"]:
            del row[field]
    for field, default in (("topics", []), ("source_refs", []), ("publication", "public"), ("reuse_note", DEFAULT_REUSE)):
        if row.get(field) == default:
            del row[field]
    return {k: row[k] for k in sorted(row, key=lambda k: SOURCE_ORDER.index(k) if k in SOURCE_ORDER else len(SOURCE_ORDER))}


def slim_reference(row, sources, firmware, has_section):
    row = dict(row)
    url = row.pop("upstream_detail", None)
    if url:
        repo, commit, path, section = FILE_URL.match(url).groups()
        cited = [o["source_ref"] for o in row["observations"] + row["conflicts"]]
        same = [s for s in sources if s["source_kind"] == "github-file" and s["path"] == path and s["full_name"] == repo]
        same.sort(key=lambda s: (s["id"] not in cited, s["commit"] != commit, s["id"]))
        usable = [s for s in same if s["commit"] == commit or has_section(repo, s["commit"], path, section)]
        if not usable:
            raise SystemExit(f"{row['id']}: no source record cites {path} with section {section}.")
        row["detail"] = dict(source_ref=usable[0]["id"], **({"section": section} if section else {}))
    if row.get("camera_ids") == list(dict.fromkeys(firmware[f] for f in row["firmware_ids"] if f in firmware)):
        del row["camera_ids"]
    if row.get("source_refs") == list(dict.fromkeys(o["source_ref"] for o in row["observations"] + row["conflicts"])):
        del row["source_refs"]
    return row


def without_releases(text):
    """Cut the releases list out of a project file, leaving every other line as it was."""
    return re.sub(r"(?m)^  releases:.*\n(?:(?:  - |   ).*\n|\n)*", "", text)


def migrate(records, has_section=lambda *_: True):
    files = {path: load(path) for path in sorted(records.rglob("*.yaml"))}
    rows = [row for group in files.values() for row in group]
    names = {row["id"]: row["full_name"] for row in rows if row["type"] == "repo"}
    repos = {name.lower(): node_id for node_id, name in names.items()}
    firmware = {row["id"]: row["camera_id"] for row in rows if row["type"] == "firmware"}
    changed = {}
    for path, group in files.items():
        if group[0]["type"] == "source":
            files[path] = [slim_source(row, repos) for row in group]
            if files[path] != group:
                changed[path] = dump(files[path])
    sources = [dict(row, full_name=names.get(row.get("repo_id"))) for group in files.values() for row in group if row["type"] == "source"]
    for path, group in files.items():
        if group[0]["type"] == "reference":
            slim = [slim_reference(row, sources, firmware, has_section) for row in group]
            if slim != group:
                changed[path] = dump(slim)
        for row in group:
            if row["type"] == "project" and row.get("releases"):
                text = without_releases(path.read_text(encoding="utf-8"))
                kept = plain(yaml.safe_load(text))["records"]
                if kept != [{k: v for k, v in r.items() if k != "releases"} for r in group]:
                    raise SystemExit(f"{path}: could not lift the releases list out cleanly.")
                changed[path] = text
                out = [dict(type="release", id=release_id(row["id"], r["tag"]), project_id=row["id"],
                            **{k: v for k, v in r.items() if k != "url"}) for r in row["releases"]]
                changed[records / "releases" / (row["id"].split(".", 1)[1] + ".yaml")] = dump(out)
    for path, text in changed.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return changed


if __name__ == "__main__":
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "records"
    print(f"Rewrote {len(migrate(root))} files.")
