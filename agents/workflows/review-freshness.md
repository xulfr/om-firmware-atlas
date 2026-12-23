# Review freshness

Start from the open `atlas-update-queue` issue, or run `python scripts/atlas.py observe`, `freshness --fetch` and `queue` for `.build/update-queue.md`; network access is required. `observe` compares cited files, tags and releases through Git and names the reference entries whose section or address has gone; `freshness` covers threads, release text and other URLs. Neither runs source code. The daily results are also on the `upstream-data` branch.

For a new release, read its notes and add it to `records/releases/<project>.yaml` (newest first) and to the project's `features` where it adds or changes one, citing a release source. Keep the project's own status words and warnings; test claims stay attributed.

If the GitHub API is unreachable, `observe` still compares files and tags, but cannot tell a release from a bare tag; report that in the PR. A file source is queued only when its own file changed at the head of the tracked branch; give a source that follows a side branch, or release notes pinned at a tag, that branch or tag as its `tracked_ref`. A source for one release is checked against that release's notes; newer releases are reported per project. Release-only repositories (every tag on one commit) need their release pages read. Test versions on side branches often carry their notes in the repository; pin those to the tag commit.

Read only changed/overdue source shards. A changed upstream revision queues review; it does not alter a capability. A failed fetch retains the source record and is reported as a failed check. Follow the ingestion workflow for a substantive update.

Update `last_reviewed` only after reviewing facts; link checking alone does not renew it. Historical observations retain their event/report dates. When a maintainer reverses a stated status (an inactive project resumes, a known issue is fixed), treat it as correcting: update the current state and keep the earlier statement as a historical source. Never convert a scheduled job into automatic claim promotion or merging.
