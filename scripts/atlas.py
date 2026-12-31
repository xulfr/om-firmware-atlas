"""Atlas documentation CLI. Run from any directory with the environment active."""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from html import escape
from pathlib import Path

import yaml

from atlas_core import Catalogue, LINK_RE, REPO, cost, markdown_links, read_yaml, routing_checks
from atlas_forward import write_forwards
from atlas_generate import generated_diff, render, write_generated
from atlas_home import fill as fill_home
from atlas_markup import camera_finder, nice_date, view_path
from atlas_observe import observe, read_summary
from atlas_pages import atlas_counts, spotlight
from atlas_research import news, people_markdown, recent_news, venues

ROOT = Path(__file__).resolve().parents[1]


def checked(catalogue, generated=True, links=True):
    errors = catalogue.validate()
    if errors:
        return errors
    if generated:
        for path in generated_diff(catalogue.root, render(catalogue)):
            errors.append(f"Generated drift: {path}; run python scripts/atlas.py generate and commit the result.")
    if links:
        errors.extend(markdown_links(catalogue.root))
        errors.extend(routing_checks(catalogue))
    for directory in ("records", "knowledge"):
        for path in (catalogue.root / directory).rglob("*"):
            if path.is_file() and path.suffix.lower() in (".bin", ".exe", ".gpr", ".gz", ".zip"):
                errors.append(f"{path.relative_to(catalogue.root)}: keep firmware, research binaries and dumps upstream.")
    return errors


def review_notice(catalogue, row, day):
    """When the page's sources were last read. Older than a month is worth saying in words."""
    sources = [row] if row.get("type") == "source" else [catalogue.records[s] for s in row.get("source_refs", [])]
    if not sources:
        return ""
    oldest = min(source["last_checked"] for source in sources)
    late = " It may have changed since." if (day - dt.date.fromisoformat(oldest)).days > 30 else ""
    return f"\n\nSources last checked {nice_date(oldest)}.{late}\n{{ .checked-date }}\n"


def with_upstream_notice(text, notice):
    """Put a newer-release notice where the reader decides: under a camera's view switch, or a project's facts."""
    for marker in ("{ .view-switch }\n", "{ .facts }\n"):
        if marker in text:
            return text.replace(marker, marker + notice + "\n", 1)
    return text + notice


def stage_site(catalogue, revision=None, timestamp=None):
    root = catalogue.root
    stage = (root / ".build/docs").resolve()
    if stage != root / ".build/docs" or not stage.is_relative_to(root):
        raise ValueError("Refusing site staging cleanup outside the resolved checkout .build/docs directory.")
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    publication_day = dt.datetime.fromisoformat(timestamp).date() if timestamp else dt.datetime.now(dt.timezone.utc).date()
    record_pages = {view_path(row): row for row in catalogue.records.values()}
    observed = read_summary(root)
    blocks = {
        "camera-finder": lambda origin: camera_finder(catalogue, origin),
        "research-finder": lambda origin: camera_finder(catalogue, origin, research=True),
        "recent-news": lambda origin: recent_news(catalogue, origin),
        "spotlight": lambda origin: spotlight(catalogue, origin, publication_day),
        "counts": lambda origin: atlas_counts(catalogue),
        "people": lambda origin: people_markdown(catalogue, origin),
        "venues": lambda origin: venues(catalogue, origin),
    }
    mapping = {}
    for directory in ("docs", "knowledge", "views"):
        for source in (root / directory).rglob("*"):
            if source.is_file():
                relative = source.relative_to(root)
                target_relative = source.relative_to(root / "docs") if directory == "docs" else relative
                mapping[source.resolve()] = stage / target_relative
    # The topic list is part of the Research page on the site; in the repository it is the index of knowledge/.
    mapping[(root / "knowledge/README.md").resolve()] = stage / "research.md"
    for source, destination in mapping.items():
        if source == (root / "knowledge/README.md").resolve():
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        if source.suffix != ".md":
            shutil.copyfile(source, destination)
            continue
        text = source.read_text(encoding="utf-8")
        origin = source.relative_to(root).as_posix()
        record = record_pages.get(origin)
        if record:
            text += review_notice(catalogue, record, publication_day)
            if observed:
                text = with_upstream_notice(text, upstream_notice(catalogue, record, observed))
            metadata = yaml.safe_dump({"title": record["title"]}, allow_unicode=True)
            text = f"---\n{metadata}---\n\n{text}"
        for name, fill in blocks.items():
            marker = f"<!-- atlas:{name} -->"
            if marker in text:
                text = text.replace(marker, fill(origin))
        text = fill_home(catalogue, origin, text)

        def rewrite(match):
            target = match.group(1)
            if target.startswith(("http://", "https://", "mailto:", "#")):
                return match.group(0)
            path, separator, fragment = target.partition("#")
            resolved = (source.parent / path).resolve()
            if resolved in mapping:
                rewritten = os.path.relpath(mapping[resolved], destination.parent).replace(os.sep, "/")
            elif resolved.is_relative_to(root):
                rewritten = f"{REPO}/blob/main/{resolved.relative_to(root).as_posix()}"
            else:
                raise ValueError(f"{source}: link leaves checkout: {target}")
            return match.group(0).replace(target, rewritten + (separator + fragment if separator else ""), 1)

        # Code examples are not links; preserve fenced blocks byte-for-byte.
        chunks = re.split(r"(```.*?```)", text, flags=re.S)
        text = "".join(chunk if chunk.startswith("```") else LINK_RE.sub(rewrite, chunk) for chunk in chunks)
        if source.relative_to(root).as_posix() not in {"docs/404.md", "docs/index.md"}:
            text += f"\n\n---\n[View this page's source]({REPO}/blob/main/{source.relative_to(root).as_posix()})\n"
        destination.write_text(text, encoding="utf-8", newline="\n")
    (stage / "data").mkdir(exist_ok=True)
    (stage / "data/atlas.json").write_text(json.dumps(dict(
        schema_version=1, licence="Apache-2.0", observed_on=(observed or {}).get("observed_on"),
        records=[{k: v for k, v in row.items() if k != "releases"} for row in sorted(catalogue.records.values(), key=lambda r: r["id"])]),
        ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    if revision is None:
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    timestamp = timestamp or dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    config = read_yaml(root / "mkdocs.yml")
    config.update(docs_dir=str(stage), site_dir=str(root / "site"))
    config["theme"]["custom_dir"] = str(root / "overrides")
    config["extra"] = dict(config.get("extra", {}), atlas_revision=revision, atlas_built_at=timestamp)
    config["extra"]["atlas_cameras"] = [
        {"title": row["title"], "codes": row["model_codes"], "aliases": row["aliases"],
         "owner": view_path(row).removesuffix(".md") + "/", "research": view_path(row).removesuffix(".md") + "/#research"}
        for row in catalogue.of_type("camera")
    ]
    config_path = root / ".build/mkdocs.yml"
    config_path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    return config_path


def label_search_sections(path):
    """Name the page in each section's search title."""
    data = json.loads(path.read_text(encoding="utf-8"))
    pages = {doc["location"]: doc["title"] for doc in data["docs"] if "#" not in doc["location"]}
    for doc in data["docs"]:
        page, _, anchor = doc["location"].partition("#")
        name = pages.get(page)
        if anchor and name and doc["title"] != name:
            doc["title"] = f"{name}: {doc['title']}"
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def write_feed(catalogue, site, site_url, limit=40):
    """An Atom feed of the releases and test results on What's new."""
    entries = [e for e in news(catalogue) if e["kind"] != "Research notes"][:limit]
    text = ('<?xml version="1.0" encoding="utf-8"?>\n<feed xmlns="http://www.w3.org/2005/Atom">\n<title>OM Firmware Atlas</title>\n'
            f'<id>{site_url}feed.xml</id>\n<link rel="self" href="{site_url}feed.xml"/>\n<link href="{site_url}views/whats-new/"/>\n'
            f'<updated>{entries[0]["date"]}T00:00:00Z</updated>\n<author><name>OM Firmware Atlas</name></author>\n')
    for entry in entries:
        url = entry.get("url") or site_url + view_path(entry["record"]).removesuffix(".md") + "/"
        text += (f'<entry><title>{escape(entry["title"])}</title><id>{site_url}#{escape(entry["id"])}</id><link href="{escape(url)}"/>'
                 f'<updated>{entry["date"]}T00:00:00Z</updated><category term="{entry["kind"]}"/><summary>{escape(entry["detail"])}</summary></entry>\n')
    (site / "feed.xml").write_text(text + "</feed>\n", encoding="utf-8")


def get_remote(url, json_response=False):
    headers = {"User-Agent": "OM-Firmware-Atlas-source-check/1"}
    if url.startswith("https://api.github.com/"):
        headers["Accept"] = "application/vnd.github+json"
        token = os.environ.get("GITHUB_TOKEN")
        if token:
            headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=12) as response:
        payload = response.read(4 * 1024 * 1024 + 1)
        if len(payload) > 4 * 1024 * 1024:
            raise ValueError("Source response exceeds the bounded 4 MiB check; inspect it manually.")
        return json.loads(payload) if json_response else response.status


GITHUB_FILE_PATH = re.compile(r"^https://github\.com/[^/]+/[^/]+/blob/[0-9a-f]{40}/([^?#]+)$")
GITHUB_RELEASE_TAG = re.compile(r"/releases/tag/([^/?#]+)$")
GITHUB_THREAD = re.compile(r"/(?:issues|pull)/(\d+)/?(?:#issuecomment-(\d+))?$")
# States that put a source on the weekly update queue. Matching or unchanged states do not.
CHANGED_STATES = ("commit-missing", "link-dead", "upstream-advanced", "file-changed", "file-missing", "new-release", "release-missing",
                  "text-changed", "thread-updated", "ref-missing")


def inspect_remote(source, fetcher=get_remote, cache=None):
    """Compare one source with upstream without changing it.

    A file source compares the pinned file with the same path at the head of its tracked branch (the default
    branch unless tracked_ref names a branch, or a tag for pinned release notes), so commits elsewhere in the repository do not queue it. A release
    source for one tag compares that release's notes with the reviewed digest; a releases-listing source
    compares the newest release. An issue or pull-request thread reports activity after the last check."""
    if source.get("removed_upstream"):
        return dict(state="removed-upstream", note=f"Recorded as removed on {source['removed_upstream']}; kept as history and not queued.")
    cache = cache if cache is not None else {}

    def fetch(url, as_json=True):
        if url not in cache:
            cache[url] = fetcher(url, json_response=as_json)
        return cache[url]

    def fetch_optional(url):
        try:
            return fetch(url)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            raise

    try:
        repo = source.get("upstream_repo")
        kind = source["source_kind"]
        api = f"https://api.github.com/repos/{repo}"
        if kind == "github-file":
            ref = source.get("tracked_ref")
            branch = f"&sha={urllib.parse.quote(ref, safe='')}" if ref else ""
            commits = fetch_optional(f"{api}/commits?per_page=1{branch}")
            if commits is None and ref:
                return dict(state="ref-missing", note=f"The tracked branch or tag {ref} no longer exists; check whether the file moved to the default branch.")
            head = commits[0]["sha"]
            if head == source["revision"]:
                return dict(state="revision-match", observed_revision=head, note="The pinned commit is the head of the tracked branch.")
            path = GITHUB_FILE_PATH.match(source["url"]).group(1)
            pinned = fetch(f"{api}/contents/{path}?ref={source['revision']}")
            current = fetch_optional(f"{api}/contents/{path}?ref={head}")
            if current is None:
                return dict(state="file-missing", observed_revision=head,
                            note=f"{path} is not at the head of the tracked branch; it may have moved or been removed.")
            state = "file-unchanged" if current["sha"] == pinned["sha"] else "file-changed"
            return dict(state=state, observed_revision=head,
                        note="Compared the pinned file with the same path at the branch head; inspect it before changing assertions.")
        if kind == "github-release":
            tag = GITHUB_RELEASE_TAG.search(source["url"])
            if tag:
                data = fetch_optional(f"{api}/releases/tags/{tag.group(1)}")
                if data is None:
                    return dict(state="release-missing", note="This release is no longer published upstream.")
                digest = hashlib.sha256((data.get("body") or "").encode()).hexdigest()
                state = ("text-untracked" if not source.get("content_sha256")
                         else "unchanged" if digest == source["content_sha256"] else "text-changed")
                return dict(state=state, observed_revision=data["tag_name"], content_sha256=digest,
                            note="Compared this release's own notes; newer releases are reported per project.")
            # Newest release including pre-releases, so test versions are noticed too.
            listing = fetch(f"{api}/releases?per_page=1")
            if not listing:
                return dict(state="no-releases", note="The repository lists no releases.")
            data = listing[0]
            digest = hashlib.sha256((data.get("body") or "").encode()).hexdigest()
            changed = data["tag_name"] != source["revision"]
            state = "new-release" if changed else ("text-changed" if source.get("content_sha256") and digest != source["content_sha256"] else "tag-match-text-untracked" if not source.get("content_sha256") else "unchanged")
            return dict(state=state, observed_revision=data["tag_name"], content_sha256=digest,
                        note="No source record or substantive review date was modified.")
        if kind == "github-comment":
            thread = GITHUB_THREAD.search(source["url"])
            if thread and thread.group(2):
                data = fetch(f"{api}/issues/comments/{thread.group(2)}")
                digest = hashlib.sha256((data.get("body") or "").encode()).hexdigest()
                state = "text-untracked" if not source.get("content_sha256") else "unchanged" if digest == source["content_sha256"] else "text-changed"
                return dict(state=state, content_sha256=digest, note="Comment text may change; record a reviewed baseline to compare it.")
            data = fetch(f"{api}/issues/{thread.group(1)}")
            updated = (data.get("updated_at") or "")[:10]
            state = "thread-updated" if updated > source["last_checked"] else "thread-quiet"
            return dict(state=state, observed_updated=updated, comments=data.get("comments"),
                        note="Thread activity after the last check; read the new comments before changing assertions.")
        if kind == "discord":
            return dict(state="unsupported", note="Discord channels and messages are not fetched automatically; check manually.")
        status = fetch(source["url"], False)
        return dict(state="reachable", http_status=status, note="Reachability only; activity and content were not validated.")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError, IndexError, AttributeError, TypeError) as exc:
        return dict(state="check-failed", note=f"{type(exc).__name__}: {exc}. Previous evidence and dates remain unchanged.")


def github_repo(url):
    match = re.match(r"https://github\.com/([^/]+/[^/#?]+)", url or "")
    return match.group(1).removesuffix(".git") if match else None


def project_releases(project, fetcher, cache):
    """Compare a project's newest upstream release, and its newest final one, with the releases recorded for it."""
    repo = github_repo(project["url"])
    recorded = [r["tag"] for r in project.get("releases", [])]
    row = dict(id=project["id"], title=project["title"], recorded_latest=recorded[0] if recorded else None)
    if not repo:
        return dict(row, state="not-github")
    url = f"https://api.github.com/repos/{repo}/releases?per_page=100"
    try:
        if url not in cache:
            cache[url] = fetcher(url, json_response=True)
        listing = cache[url]
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        return dict(row, state="check-failed", note=f"{type(exc).__name__}: {exc}")
    if not listing:
        return dict(row, state="no-releases-upstream")
    newest = listing[0]
    row.update(upstream_latest=newest.get("tag_name"), upstream_url=newest.get("html_url"),
               upstream_published=(newest.get("published_at") or "")[:10], upstream_prerelease=bool(newest.get("prerelease")))
    # A test version published after a final release would otherwise hide that release from the queue.
    final = next((r for r in listing if not r.get("prerelease")), None)
    row["missing"] = [dict(tag=r.get("tag_name"), url=r.get("html_url"), published=(r.get("published_at") or "")[:10],
                           prerelease=bool(r.get("prerelease")))
                      for r in ([newest] if final in (None, newest) else [newest, final]) if r.get("tag_name") not in recorded]
    row["state"] = "release-not-catalogued" if row["missing"] else "releases-current"
    return row


def freshness(catalogue, fetch=False, today=None, fetcher=get_remote, observed=None):
    """Sources and projects against upstream. Files already compared by `observe` keep that answer and cost no request."""
    compared = (observed or {}).get("sources", {})
    today = today or dt.datetime.now(dt.timezone.utc).date()
    cache = {}
    rows = []
    for source in catalogue.of_type("source"):
        age = (today - dt.date.fromisoformat(source["last_checked"])).days
        row = dict(id=source["id"], url=source["url"], last_checked=source["last_checked"], age_days=age,
                   review_due=age > 30 and not source.get("removed_upstream"), state="not-fetched")
        if source["id"] in compared:
            row.update(compared[source["id"]])
        elif fetch:
            row.update(inspect_remote(source, fetcher, cache))
        rows.append(row)
    projects = [project_releases(p, fetcher, cache) if fetch else dict(id=p["id"], title=p["title"], state="not-fetched")
                for p in catalogue.of_type("project")]
    return dict(checked_on=today.isoformat(), network_used=fetch, sources=rows, projects=projects, upstream=observed)


def upstream_notice(catalogue, row, observed):
    """Tell a reader when the last daily check saw a release that nobody has reviewed for the Atlas yet."""
    projects = [row["id"]] if row["type"] == "project" else row["project_ids"] if row["type"] == "camera" else []
    lines = []
    for project_id in projects:
        fresh = [r for r in observed["projects"].get(project_id, {}).get("new_releases", []) if r["confirmed"]]
        if fresh:
            # Upstream order is newest first, so `max` settles a shared date in favour of the later release.
            newest = max(fresh, key=lambda r: r["date"])
            final = max((r for r in fresh if not r["prerelease"]), key=lambda r: r["date"], default=newest)
            found = [f"a newer {'test version' if r['prerelease'] else 'release'}, [{r['tag']}]({r['url']}) ({r['date']})"
                     for r in ([final] if final is newest else [final, newest])]
            lines.append(f"> **{catalogue.records[project_id]['title']}** has {', and '.join(found)}. "
                         f"The Atlas has not reviewed {'it' if len(found) == 1 else 'them'} yet.")
    return "\n\n" + "\n>\n".join(lines) + "\n" if lines else ""


# Copied out of the issue on its own, so it links to the queue by label: the issue number changes when one is closed.
# It must cover every section `update_queue` can write; a test compares the two.
QUEUE_PROMPT = """Read AGENTS.md and follow agents/start.md in xulfr/om-firmware-atlas, using the freshness job.
Work through the open Atlas update queue issue, which the daily check refreshes:
https://github.com/xulfr/om-firmware-atlas/issues?q=is%3Aissue+is%3Aopen+label%3Aatlas-update-queue
If you cannot open it, agents/workflows/review-freshness.md says how to produce the same list yourself.
Handle every section it has; empty ones say "None." or are left out:
- New releases to add: read the notes and add each release to records/releases/ for its project, and to the project's features
  if it adds or changes one. Never leave out a final release because a newer test version exists.
- Changed sources to review: read what changed and update the records the source supports.
- Recorded releases that are gone: confirm it, then set removed_upstream on the release and keep it as history.
- Reference entries to read again: check each entry against its source, then correct it or its link.
- Repositories that did not answer: find out whether each was renamed, made private or deleted, and update its record.
- Repositories that are back: set listing to listed and review the project again.
- Repositories holding firmware files: check what is there and update the repository's screening.
- Reviews due: read the source again and check the facts it supports. A working link alone does not renew a review date.
- Checks that failed: try each source another way. If it still cannot be read, leave its record and dates alone.
Keep claims attributed and scoped, regenerate, run the checks, tests and build, and open one focused PR
that lists anything you could not settle. Do not approve or merge it."""


def update_queue(report):
    """Markdown for the update-queue issue. It lists work; it changes nothing."""
    lines = [f"Daily source and release check, {report['checked_on']}. Generated by `python scripts/atlas.py queue`; "
             "nothing in the Atlas has been changed.", ""]
    releases = [p for p in report.get("projects", []) if p["state"] == "release-not-catalogued"]
    changed = [s for s in report["sources"] if s["state"] in CHANGED_STATES]
    failed = [s for s in report["sources"] if s["state"] == "check-failed"] + \
             [p for p in report.get("projects", []) if p["state"] == "check-failed"]
    due = [s for s in report["sources"] if s.get("review_due")]
    lines += ["## New releases to add", ""]
    lines += [f"- [ ] **{p['title']}**: [{r['tag']}]({r['url']})"
              f"{' (pre-release)' if r['prerelease'] else ''}, published {r['published']}. "
              f"Newest recorded: {p['recorded_latest'] or 'none'}." for p in releases for r in p["missing"]] or ["None."]
    lines += ["", "## Changed sources to review", ""]
    lines += [f"- [ ] `{s['id']}` ({s['state']}): {s['url']}" for s in changed] or ["None."]
    lines += upstream_queue(report.get("upstream"))
    lines += ["", "## Reviews due (last checked more than 30 days ago)", ""]
    lines += [f"- [ ] `{s['id']}`, last checked {s['last_checked']}" for s in due] or ["None."]
    if failed:
        lines += ["", "## Checks that failed", ""]
        lines += [f"- `{row['id']}`: {row.get('note', 'see the report artifact')}" for row in failed]
    lines += ["", "## Hand this to an agent", "", "```text", QUEUE_PROMPT, "```", ""]
    return "\n".join(lines)


def upstream_queue(observed):
    """What the daily check saw that a person should settle: vanished releases, doubtful facts, unreachable repositories."""
    if not observed:
        return []
    gone = [f"- [ ] `{p}`: {tag} is no longer on GitHub; set `removed_upstream`." for p, row in sorted(observed["projects"].items()) for tag in row["gone_releases"]]
    facts = [f"- [ ] `{node_id}`: {why}" for node_id, why in sorted(observed["facts"].items())]
    away = [f"- [ ] `{r}` did not answer; it may be renamed, private or deleted." for r, row in sorted(observed["repos"].items()) if not row["reachable"] and row.get("listing") != "gone"]
    back = [f"- [ ] `{r}` is public again; set its `listing` to `listed` and review its project." for r, row in sorted(observed["repos"].items())
            if row["reachable"] and row.get("listing") == "gone"]
    shared = [f"- [ ] `{r}`: files with firmware names in {'the repository' if row['firmware_files'] else 'its downloads'}; check its `screening`."
              for r, row in sorted(observed["repos"].items()) if (row["firmware_files"] or row["firmware_downloads"]) and not row.get("screened")]
    lines = []
    for title, items in (("Recorded releases that are gone", gone), ("Reference entries to read again", facts),
                         ("Repositories that did not answer", away), ("Repositories that are back", back), ("Repositories holding firmware files", shared)):
        if items:
            lines += ["", f"## {title}", "", *items]
    return lines


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["validate", "generate", "check", "build", "route", "observe", "freshness", "queue"])
    parser.add_argument("--job", default="research")
    parser.add_argument("--camera")
    parser.add_argument("--topic")
    parser.add_argument("--project")
    parser.add_argument("--source")
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--out", default=str(ROOT / ".build/upstream"), help="observe: where to write, and read the earlier view")
    parser.add_argument("--clones", default=str(ROOT / ".build/clones"), help="observe: where to keep the bare clones")
    args = parser.parse_args()
    catalogue = Catalogue(ROOT)
    errors = catalogue.validate()
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    if args.command == "generate":
        outputs = render(catalogue)
        write_generated(ROOT, outputs)
        print(f"Generated {len(outputs)} views/routes from {len(catalogue.records)} records and {len(catalogue.articles)} guides.")
    elif args.command in ("validate", "check", "build"):
        errors = checked(catalogue, generated=args.command != "validate", links=args.command != "validate")
        if errors:
            print("\n".join(errors), file=sys.stderr)
            return 1
        print(f"Atlas validation passed: {len(catalogue.records)} records, {len(catalogue.articles)} guides.")
        if args.command == "build":
            config = stage_site(catalogue)
            status = subprocess.call([sys.executable, "-m", "mkdocs", "build", "--strict", "--config-file", str(config)], cwd=ROOT)
            if status == 0:
                site_url = read_yaml(ROOT / "mkdocs.yml")["site_url"]
                label_search_sections(ROOT / "site/search/search_index.json")
                write_forwards(catalogue, ROOT / "site", site_url)
                write_feed(catalogue, ROOT / "site", site_url)
            return status
    elif args.command == "route":
        try:
            plan = catalogue.reading_plan(args.job, args.camera, args.topic, args.project, args.source)
        except ValueError as exc:
            print(exc, file=sys.stderr)
            return 2
        for path in plan:
            size, tokens = cost(ROOT / path)
            print(f"{path} | {size} bytes | ~{tokens} tokens")
        print("Approximate cost uses ceil(UTF-8 bytes / 4); read only what the route requires.")
    elif args.command == "observe":
        summary = observe(catalogue, args.out, args.clones, get_remote)
        away = [repo for repo, row in summary["repos"].items() if not row["reachable"]]
        print(f"Looked at {len(summary['repos'])} repositories; {len(summary['facts'])} reference entries need reading again. "
              f"No answer from: {', '.join(away) or 'none'}. No canonical records changed.")
    elif args.command == "queue":
        report_path = ROOT / ".build/freshness.json"
        if not report_path.exists():
            print("Run python scripts/atlas.py freshness --fetch first.", file=sys.stderr)
            return 1
        queue_path = ROOT / ".build/update-queue.md"
        queue_path.write_text(update_queue(json.loads(report_path.read_text(encoding="utf-8"))), encoding="utf-8")
        print(f"Wrote {queue_path.relative_to(ROOT)}.")
    else:
        report = freshness(catalogue, fetch=args.fetch, observed=read_summary(ROOT))
        path = ROOT / ".build/freshness.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        from collections import Counter
        print(json.dumps(dict(Counter(row["state"] for row in report["sources"])), sort_keys=True))
        print(f"Review report: {path}. No canonical records or dates changed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
