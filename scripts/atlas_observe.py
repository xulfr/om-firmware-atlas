"""Record what each upstream repository looks like now, and which Atlas facts that puts in doubt.

Reads Git objects and release metadata only: clones are bare and hold no file contents until one is compared, and
nothing from upstream is checked out, imported or run. The result is written outside the records, which stay as reviewed."""
from __future__ import annotations

import collections
import datetime as dt
import json
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from atlas_core import slug

# Names cameras and updaters use for firmware: OLY_E_144_1200_0000_0000.BIN and E1449999.BIN.
FIRMWARE_FILE = re.compile(r"(?:^|/)(?:OLY_E_\w+|E1\d{6})\.bin$", re.I)
API = "https://api.github.com/repos/"


def git_reader(clone):
    environment = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="0")

    def git(*args):
        run = subprocess.run(["git", "-C", str(clone), "-c", "protocol.ext.allow=never", *args], capture_output=True, text=True,
                             errors="replace", env=environment, timeout=300)
        return run.stdout if run.returncode == 0 else None
    return git


def open_clone(full_name, folder):
    """A bare clone with history but no file contents, brought up to date. None when GitHub does not serve it."""
    clone = Path(folder) / (full_name.replace("/", "__") + ".git")
    git = git_reader(clone)
    if clone.is_dir():
        return git if git("fetch", "--quiet", "--prune", "--prune-tags", "--force", "origin", "+refs/heads/*:refs/heads/*", "+refs/tags/*:refs/tags/*") is not None else None
    clone.parent.mkdir(parents=True, exist_ok=True)
    made = git_reader(clone.parent)("clone", "--quiet", "--bare", "--filter=blob:none", f"https://github.com/{full_name}.git", clone.name)
    return git if made is not None else None


def anchors(text):
    """The heading anchors GitHub gives a Markdown file, including explicit {#id} ones."""
    seen, found = collections.Counter(), set()
    for heading in re.findall(r"^#{1,6}\s+(.+?)\s*#*$", re.sub(r"```.*?```", "", text, flags=re.S), re.M):
        explicit = re.search(r"\{#([\w-]+)", heading)
        heading = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading)
        name = re.sub(r"[^\w\- ]", "", heading.lower()).strip().replace(" ", "-")
        found.add(f"{name}-{seen[name]}" if seen[name] else name)
        seen[name] += 1
        if explicit:
            found.add(explicit.group(1))
    found.update(re.findall(r"<a\s+(?:id|name)=[\"']([^\"']+)", text))
    return found


def tags(git, previous, today):
    """Every tag now, plus tags seen before that have gone, each with the day it was first seen or missed."""
    before = {tag["name"]: tag for tag in previous}
    now = {}
    listing = git("for-each-ref", "refs/tags", "--format=%(refname:short)%09%(creatordate:short)%09%(*objectname)%09%(objectname)") or ""
    for line in listing.splitlines():
        name, date, peeled, direct = line.split("\t")
        now[name] = dict(name=name, date=date, commit=peeled or direct, first_seen=before.get(name, {}).get("first_seen", today))
    for name, tag in before.items():
        if name not in now:
            now[name] = dict(tag, gone_since=tag.get("gone_since") or today)
    return sorted(now.values(), key=lambda tag: (tag["date"], tag["name"]), reverse=True)


def releases(full_name, fetcher):
    """Published releases with their attachment names, or None when the API is not available."""
    try:
        listing = fetcher(f"{API}{full_name}/releases?per_page=100", json_response=True)
    except (OSError, ValueError, TimeoutError):
        return None
    return [dict(tag=row["tag_name"], date=(row.get("published_at") or "")[:10], prerelease=bool(row.get("prerelease")),
                 files=[dict(name=item["name"], size=item.get("size"), digest=item.get("digest")) for item in row.get("assets", [])])
            for row in listing if not row.get("draft")]


def snapshot(repo, git, previous, today, fetcher):
    paths = (git("ls-tree", "-r", "--name-only", "HEAD") or "").splitlines()
    published = releases(repo["full_name"], fetcher)
    return dict(schema_version=1, repo_id=repo["id"], full_name=repo["full_name"], observed_on=today, reachable=True,
                head=(git("rev-parse", "HEAD") or "").strip() or None, head_date=(git("log", "-1", "--format=%cs", "HEAD") or "").strip() or None,
                branches=(git("for-each-ref", "refs/heads", "--format=%(refname:short)") or "").split(),
                tags=tags(git, previous.get("tags", []), today),
                releases=published if published is not None else previous.get("releases"), releases_read=published is not None,
                firmware_files=[path for path in paths if FIRMWARE_FILE.search(path)],
                firmware_downloads=[f"{row['tag']}/{item['name']}" for row in published or [] for item in row["files"] if FIRMWARE_FILE.search(item["name"])])


def screened(repo, now):
    """Whether the repo record already says it holds what was found, so the queue need not ask again."""
    said = repo.get("screening") or {}
    return all(said.get(field) is True for field, found in (("files", "firmware_files"), ("releases", "firmware_downloads")) if now.get(found))


def source_state(source, git):
    """Compare a cited file with the same path at the head of the branch or tag it follows. A source that
    names its own commit there is kept as history, so it only reports whether that commit still exists."""
    ref = source.get("tracked_ref")
    head = next((found.strip() for name in ((f"refs/heads/{ref}", f"refs/tags/{ref}", *([ref] if ref == source["commit"] else [])) if ref else ("HEAD",))
                 if (found := git("rev-parse", "--verify", "--quiet", name + "^{commit}"))), None)
    if not head:
        return dict(state="ref-missing", note=f"The tracked branch or tag {ref} no longer exists.")
    pinned = git("rev-parse", "--verify", "--quiet", f"{source['commit']}:{source['path']}")
    if pinned is None:
        if git("cat-file", "-e", source["commit"] + "^{commit}") is None:
            return dict(state="commit-missing", observed_revision=head, note="The cited commit is no longer on any branch or tag; its link may stop working.")
        return dict(state="link-dead", observed_revision=head, note="The path does not exist at the cited commit.")
    current = git("rev-parse", "--verify", "--quiet", f"{head}:{source['path']}")
    state = "file-missing" if current is None else "file-unchanged" if current == pinned else "file-changed"
    return dict(state=state, observed_revision=head, note="Compared the cited file with the same path at the tracked head, using Git.")


def fact_state(row, source, state, git, texts):
    """Whether a changed file still says what a reference entry took from it. A person decides; this only sorts the pile."""
    if state["state"] not in ("file-changed", "file-missing"):
        return None
    if state["state"] == "file-missing":
        return "the page has moved or gone"
    key = f"{state['observed_revision']}:{source['path']}"
    if key not in texts:
        texts[key] = git("show", key) or ""
    section = row["detail"].get("section")
    if section and source["path"].endswith(".md") and section not in anchors(texts[key]):
        return f"the section {section} has gone"
    address = (row.get("address") or {}).get("value")
    if address and not re.search(address[2:].lstrip("0") or "0", texts[key], re.I):
        return f"{address} is no longer on the page"
    return None if address else "the page changed and the entry has no address to compare"


def observe_repo(catalogue, repo, folder, previous, today, fetcher):
    git = open_clone(repo["full_name"], folder)
    if git is None:
        return dict(previous, repo_id=repo["id"], full_name=repo["full_name"], observed_on=today, reachable=False), {}, {}
    now = snapshot(repo, git, previous, today, fetcher)
    cited = [s for s in catalogue.of_type("source") if s.get("repo_id") == repo["id"] and s["source_kind"] == "github-file"]
    states = {source["id"]: source_state(source, git) for source in cited}
    facts, texts = {}, {}
    for row in catalogue.of_type("reference"):
        source = catalogue.records.get((row.get("detail") or {}).get("source_ref"))
        if source and source["id"] in states and (why := fact_state(row, source, states[source["id"]], git, texts)):
            facts[row["id"]] = why
    return now, states, facts


def new_and_gone(project, repo, now):
    """Releases upstream that the Atlas lacks, and recorded ones that upstream no longer has."""
    recorded = project["releases"]
    known = {row["tag"] for row in recorded}
    newest = max((row["date"] for row in recorded), default="")
    live = {tag["name"] for tag in now["tags"] if not tag.get("gone_since")}
    if now.get("releases_read"):
        # A project that publishes no releases at all is recorded by its tags, which stay the thing to watch.
        candidates, live = now["releases"], {row["tag"] for row in now["releases"]} or live
    elif recorded:  # without the API a tag may be a draft or a checkpoint, so it is only a hint
        candidates = [dict(tag=tag["name"], date=tag["date"], prerelease=None) for tag in now["tags"] if not tag.get("gone_since")]
    else:
        candidates = []
    # GitHub lists the newest first, so a release of the same day below a recorded one was already passed over.
    latest = next((n for n, row in enumerate(candidates) if row["tag"] in known and row["date"] == newest), len(candidates))
    fresh = [dict(tag=row["tag"], date=row["date"], prerelease=row["prerelease"], confirmed=bool(now.get("releases_read")),
                  url=f"https://github.com/{repo['full_name']}/releases/tag/{row['tag']}")
             for n, row in enumerate(candidates) if row["tag"] not in known and (row["date"] > newest or row["date"] == newest and n < latest)]
    gone = [row["tag"] for row in recorded if row["tag"] not in live and not row.get("removed_upstream")]
    return fresh, gone


def observe(catalogue, out, folder, fetcher, today=None, workers=6):
    """Write one file per repository and a summary under `out`, using what is already there as the earlier view."""
    today = (today or dt.datetime.now(dt.timezone.utc).date()).isoformat()
    out = Path(out)
    (out / "repos").mkdir(parents=True, exist_ok=True)
    # A repository recorded as gone is still looked for, so that one that comes back is noticed.
    followed = [row for row in catalogue.of_type("repo") if row["listing"] in ("listed", "candidate", "gone")]

    def visit(repo):
        path = out / "repos" / f"{slug(repo['id'])}.json"
        previous = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        now, states, facts = observe_repo(catalogue, repo, folder, previous, today, fetcher)
        path.write_text(json.dumps(now, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        return repo, now, states, facts

    summary = dict(schema_version=1, observed_on=today, repos={}, projects={}, sources={}, facts={})
    with ThreadPoolExecutor(workers) as pool:
        for repo, now, states, facts in pool.map(visit, followed):
            summary["repos"][repo["id"]] = dict(
                reachable=now["reachable"], listing=repo["listing"], head=now.get("head"), head_date=now.get("head_date"),
                releases_read=now.get("releases_read", False), firmware_files=len(now.get("firmware_files", [])),
                firmware_downloads=len(now.get("firmware_downloads", [])),
                screened=screened(repo, now))
            summary["sources"].update(states)
            summary["facts"].update(facts)
            if not now["reachable"]:
                continue
            for project_id in repo["project_ids"]:
                project = catalogue.records[project_id]
                if project["url"].lower().startswith(f"https://github.com/{repo['full_name']}".lower()):
                    fresh, gone = new_and_gone(project, repo, now)
                    summary["projects"][project_id] = dict(new_releases=fresh, gone_releases=gone)
    (out / "summary.json").write_text(json.dumps(summary, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return summary


def read_summary(root):
    """The last upstream check, if this checkout has a copy of it."""
    path = Path(root) / ".build/upstream/summary.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
