# 0013 — Repository and release records, and links built from facts

Status: accepted, 23 December 2026.

An audit on 23 December found 67 reference entries linking pages that did not exist at the commit in the link, camera pages offering deleted releases and a "Latest release" button twelve versions old. Each had the same cause. One upstream fact was written in several places, and a bulk edit or an upstream change left them disagreeing.

Records now state an upstream fact once:

- **Repositories** have records in `records/repos/`: name, licences, projects, and whether vendor firmware was found. Repositories that were found but not reviewed are kept there too, as candidates, and the site lists them separately.
- **Releases** moved from project records to `records/releases/`, one file per project, newest first.
- **GitHub sources** name a repository, a path and a commit, or a tag. A **reference** names the source and section that explain it. The checker builds the links.
- Fields that repeat another record or hold their usual value are left out.

The loader fills these in when it reads the records, so pages, routes and the older field names in the code (`url`, `upstream_repo`, `revision`, `upstream_detail`, a project's `releases`) keep working. Record ids did not change. Moving 82 reference links to the commit of the source they cite was checked: each section exists there, and no address in the old target was missing from the new one.

`scripts/migrate_records.py` converts older drafts and branches. Remove it once none are left.

**Repositories that share firmware may be linked**, with a note on their pages that the Atlas does not endorse sharing firmware. Links straight to a firmware file are rejected. This follows the maintainer's decision of 23 December 2026.
