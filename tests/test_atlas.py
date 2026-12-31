"""Regression cases for scope, evidence integrity, routing and freshness."""
import copy
import datetime as dt
import hashlib
import json
import re
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from atlas_core import Catalogue, FIRMWARE_FILE_LINK, read_yaml
from atlas_forward import forwards
from atlas_generate import generated_diff, render
from atlas_markup import latest_release, newer_test_version, release_limit
from atlas_pages import camera_updates, spotlight
from atlas_research import news, open_questions, venues
from atlas import QUEUE_PROMPT, freshness, inspect_remote, review_notice, update_queue, upstream_notice
from atlas_core import reference_status


class AtlasTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = Catalogue(ROOT)

    def setUp(self):
        self.catalogue = copy.deepcopy(self.original)

    def test_canonical_corpus_validates(self):
        self.assertEqual(self.catalogue.validate(), [])

    def test_cross_model_evidence_rejected(self):
        cap = self.catalogue.records["capability.om5-ii-alpha12-overall"]
        cap["evidence_refs"] = ["evidence.om5-prealpha1-boot"]
        self.assertTrue(any("different camera_id" in e for e in self.catalogue.validate()))

    def test_cross_package_evidence_rejected(self):
        self.catalogue.records["capability.om5-ii-alpha12-overall"]["mod_build"] = "v0.1.0-alpha13"
        self.assertTrue(any("different mod_build" in e for e in self.catalogue.validate()))

    def test_firmware_cannot_change_camera(self):
        self.catalogue.records["evidence.om5-prealpha1-boot"]["firmware_id"] = "firmware.om5-ii-1100"
        self.assertTrue(any("belongs to camera.om5-ii" in e for e in self.catalogue.validate()))

    def test_expected_hash_does_not_complete_report(self):
        row = self.catalogue.records["evidence.om5-ii-alpha12-owner"]
        row["quality"] = "complete"
        errors = self.catalogue.validate()
        self.assertTrue(any("requires package_sha256" in e for e in errors))
        self.assertTrue(any("requires procedure" in e for e in errors))

    def test_label_only_cannot_claim_installed_digest(self):
        row = self.catalogue.records["evidence.om5-ii-alpha12-owner"]
        row["package_sha256"] = row["expected_package_sha256"]
        self.assertTrue(any("label-only" in e for e in self.catalogue.validate()))

    def test_synthetic_complete_report_is_accepted(self):
        row = self.catalogue.records["evidence.om5-ii-alpha12-owner"]
        row.update(quality="complete", identity_level="reported-hash", package_sha256="a" * 64, tested_on="2026-11-16",
                   procedure="Synthetic fixture: identify input, install, exercise the stated behaviour and record result.")
        self.assertEqual(self.catalogue.validate(), [])

    def test_posting_date_does_not_fill_unknown_test_date(self):
        row = self.catalogue.records["evidence.om5-prealpha1-boot"]
        self.assertIsNone(row["tested_on"])
        row["quality"] = "complete"
        self.assertTrue(any("requires tested_on" in e for e in self.catalogue.validate()))

    def test_missing_emulator_profile_rejected(self):
        del self.catalogue.records["evidence.om5-ii-image-store-probe"]["emulator"]
        self.assertTrue(any("emulator evidence needs" in e for e in self.catalogue.validate()))

    def test_dependency_cycles_rejected(self):
        row = self.catalogue.articles["guide.platform.identity"]
        row["depends_on"] = [row["id"]]
        self.assertTrue(any("dependency cycle" in e for e in self.catalogue.validate()))

    def test_deep_dependency_chain_rejected(self):
        base = self.catalogue.articles["guide.platform.identity"]
        for i in range(4):
            node = copy.deepcopy(base)
            node["id"] = f"guide.test.{i}"
            node["depends_on"] = [f"guide.test.{i+1}"] if i < 3 else []
            self.catalogue.articles[node["id"]] = node
        self.assertTrue(any("exceeds three guides" in e for e in self.catalogue.validate()))

    def test_ambiguous_family_requires_exact_model(self):
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.catalogue.resolve_camera("OM5")
        self.assertEqual(self.catalogue.resolve_camera("camera.om5"), "camera.om5")
        self.assertEqual(self.catalogue.resolve_camera("E148"), "camera.om5-ii")

    def test_look_task_does_not_load_tools(self):
        plan = self.catalogue.reading_plan("research", camera="om5-ii", topic="interfaces")
        self.assertIn("knowledge/interfaces/looks.md", plan)
        self.assertNotIn("knowledge/tooling/analysis.md", plan)
        self.assertEqual(len(plan), len(set(plan)))

    def test_required_base_precedes_tool_profile(self):
        plan = self.catalogue.reading_plan("research", camera="ep7", topic="tooling")
        self.assertLess(plan.index("knowledge/platform/identity.md"), plan.index("knowledge/tooling/analysis.md"))

    def test_release_url_routes_to_sparse_repo(self):
        plan = self.catalogue.reading_plan("ingest", source="https://github.com/azqeurio/om-c-firmware/releases/tag/dbv0.4.1")
        self.assertIn("agents/routes/projects/db-firmware.md", plan)

    def test_generated_human_report_retains_missing_identity(self):
        output = render(self.catalogue)["views/evidence/om5-ii-alpha12-owner.md"]
        self.assertIn("Reported/observed package SHA-256:** not recorded", output)
        self.assertIn("Expected manifest SHA-256:", output)
        self.assertIn("partial report", output)

    def test_generated_drift_is_detected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "views").mkdir()
            (root / "views/test.md").write_text("manual edit", encoding="utf-8")
            self.assertIn("views/test.md", generated_diff(root, {"views/test.md": "canonical output"}))

    def test_network_failure_preserves_canonical_sources(self):
        before = copy.deepcopy(self.catalogue.records)

        def unavailable(*args, **kwargs):
            raise urllib.error.URLError("synthetic offline fixture")

        report = freshness(self.catalogue, fetch=True, today=dt.date(2026, 11, 18), fetcher=unavailable)
        self.assertTrue(all(
            row["state"] == ("removed-upstream" if source.get("removed_upstream")
                             else "unsupported" if source["source_kind"] == "discord" else "check-failed")
            for row in report["sources"] for source in [self.catalogue.records[row["id"]]]
        ))
        self.assertEqual(before, self.catalogue.records)

    @staticmethod
    def fake_github(routes):
        """Answer GitHub API URLs by substring; anything else is a 404, as the API reports it."""
        seen = []

        def fetch(url, json_response=False):
            seen.append(url)
            for fragment, answer in routes.items():
                if fragment in url:
                    return answer
            raise urllib.error.HTTPError(url, 404, "Not Found", None, None)
        fetch.seen = seen
        return fetch

    def test_repo_advance_is_not_claim_promotion(self):
        source = self.catalogue.records["source.om5.readme"]
        reviewed = source["last_reviewed"]
        result = inspect_remote(source, self.fake_github({
            "/commits?": [{"sha": "f" * 40}], f"ref={source['revision']}": {"sha": "a" * 40}, "ref=" + "f" * 40: {"sha": "b" * 40}}))
        self.assertEqual(result["state"], "file-changed")
        self.assertEqual(source["last_reviewed"], reviewed)

    def test_file_source_is_queued_only_when_its_own_file_changes(self):
        source = self.catalogue.records["source.om5.readme"]
        path = source["url"].split(f"/blob/{source['revision']}/", 1)[1]
        moved = {"/commits?": [{"sha": "f" * 40}], f"/contents/{path}?ref={source['revision']}": {"sha": "a" * 40}}
        same = inspect_remote(source, self.fake_github(dict(moved, **{"ref=" + "f" * 40: {"sha": "a" * 40}})))
        self.assertEqual(same["state"], "file-unchanged")
        self.assertEqual(inspect_remote(source, self.fake_github(moved))["state"], "file-missing")
        report = {"checked_on": "2026-11-25", "sources": [dict(id=source["id"], url=source["url"], review_due=False, **same)]}
        self.assertNotIn(source["id"], update_queue(report))
        report["sources"][0]["state"] = "file-changed"
        self.assertIn(source["id"], update_queue(report))

    def test_branch_source_compares_with_its_tracked_branch(self):
        source = self.catalogue.records["source.tom5.port"]
        self.assertEqual(source["tracked_ref"], "om5-port")
        fetch = self.fake_github({"/commits?per_page=1&sha=om5-port": [{"sha": source["revision"]}]})
        self.assertEqual(inspect_remote(source, fetch)["state"], "revision-match")
        row = copy.deepcopy(source)
        row["source_kind"] = "web-page"
        self.catalogue.records[row["id"]] = row
        self.assertTrue(any("tracked_ref" in error for error in self.catalogue.validate()))

    def test_pinned_release_is_checked_against_its_own_notes(self):
        source = copy.deepcopy(self.catalogue.records["source.db.release041"])
        self.assertEqual(inspect_remote(source, self.fake_github({}))["state"], "removed-upstream")
        del source["removed_upstream"]
        body = "Reviewed notes"
        source["content_sha256"] = hashlib.sha256(body.encode()).hexdigest()
        newer = {"/releases?per_page=1": [{"tag_name": "dbv9.9", "body": "later"}]}
        own = dict(newer, **{"/releases/tags/dbv0.4.1": {"tag_name": "dbv0.4.1", "body": body}})
        self.assertEqual(inspect_remote(source, self.fake_github(own))["state"], "unchanged")
        own["/releases/tags/dbv0.4.1"] = {"tag_name": "dbv0.4.1", "body": body + " edited"}
        self.assertEqual(inspect_remote(source, self.fake_github(own))["state"], "text-changed")
        self.assertEqual(inspect_remote(source, self.fake_github(newer))["state"], "release-missing")
        listing = self.catalogue.records["source.db.releases"]
        self.assertEqual(inspect_remote(listing, self.fake_github(newer))["state"], "new-release")

    def test_issue_thread_source_reports_activity_instead_of_failing(self):
        source = self.catalogue.records["source.om10mi.issue-1"]
        self.assertNotIn("issuecomment-", source["url"])
        later = self.fake_github({"/issues/1": {"updated_at": "2099-01-01T00:00:00Z", "comments": 9}})
        self.assertEqual(inspect_remote(source, later)["state"], "thread-updated")
        quiet = self.fake_github({"/issues/1": {"updated_at": source["last_checked"] + "T00:00:00Z", "comments": 3}})
        self.assertEqual(inspect_remote(source, quiet)["state"], "thread-quiet")

    def test_source_schema_rejects_unknown_fields(self):
        schema = json.loads((ROOT / "schemas/records.schema.json").read_text())
        selected = {"$ref": "#/$defs/source", "$defs": schema["$defs"]}
        row = copy.deepcopy(self.catalogue.records["source.om5.readme"])
        row["verified_safe"] = True
        self.assertTrue(Catalogue.schema_errors(selected, row, "synthetic source"))

    def test_publication_age_does_not_renew_sources(self):
        row = self.catalogue.records["camera.om5-ii"]
        checked = self.catalogue.records["source.om5.readme"]["last_checked"]
        oldest = min(self.catalogue.records[s]["last_checked"] for s in row["source_refs"])
        notice = review_notice(self.catalogue, row, dt.date.fromisoformat(oldest) + dt.timedelta(days=31))
        self.assertIn("Sources last checked", notice)
        self.assertIn("may have changed since", notice)
        self.assertNotIn("may have changed", review_notice(self.catalogue, row, dt.date.fromisoformat(checked)))
        self.assertEqual(self.catalogue.records["source.om5.readme"]["last_checked"], checked)

    def test_community_directory_has_direct_venue_links(self):
        output = venues(self.catalogue, "docs/community.md")
        self.assertIn("https://discord.gg/gUNSYHFJPg", output)
        self.assertIn("https://www.reddit.com/r/M43/", output)

    def test_home_and_community_pages_use_the_recorded_discord_invite(self):
        invite = self.catalogue.records["community.caduceus-discord"]["url"]
        for page in ("docs/index.md", "docs/community.md"):
            text = (ROOT / page).read_text(encoding="utf-8")
            self.assertEqual(set(re.findall(r"https://discord\.gg/\w+", text)), {invite}, page)

    def test_each_camera_has_one_page_with_both_views_and_old_addresses_forward(self):
        pages = render(self.catalogue)
        moved = forwards(self.catalogue)
        for row in self.catalogue.of_type("camera"):
            name = row["id"].split(".", 1)[1]
            with self.subTest(camera=name):
                page = pages[f"views/cameras/{name}.md"]
                self.assertIn(f"]({name}.md)", pages["views/cameras/index.md"])
                self.assertLess(page.index('id="install" data-view'), page.index('id="research" data-view'))
                self.assertNotIn(f"views/research/{name}.md", pages)
                self.assertEqual(moved[f"views/research/{name}/"][:2], (f"views/cameras/{name}/", "research"))
                self.assertEqual(moved[f"views/showcases/{name}/"][0], f"views/cameras/{name}/")

    def test_forward_page_keeps_known_sections_and_maps_moved_ones(self):
        from atlas_forward import forward_page, write_forwards
        page = forward_page("views/projects/", "views/mods/", "", {"open-research-questions": "views/research/questions/"}, "https://example.test/")
        self.assertIn('"../../views/research/questions/"', page)
        self.assertIn('to="../../views/mods/"', page)
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(ValueError, "not in the built site"):
                write_forwards(self.catalogue, Path(folder), "https://example.test/")

    def test_feature_page_groups_the_same_feature_across_projects(self):
        page = render(self.catalogue)["views/mods/features.md"]
        section = page.split("{ #focus-stacking }")[1].split("\n## ")[0]
        for title in ("Caduceus for OM-3", "db firmware"):
            self.assertIn(title, section)
        self.catalogue.records["project.omkit"]["features"][0]["themes"] = ["no-such-theme"]
        self.assertTrue(any("unknown theme" in e for e in self.catalogue.validate()))

    def test_news_leaves_out_removed_releases_and_dates_every_entry(self):
        entries = news(self.catalogue)
        gone = {r["id"] for r in self.catalogue.of_type("release") if r.get("removed_upstream")}
        self.assertTrue(gone)
        self.assertFalse(gone & {e["id"] for e in entries})
        self.assertEqual([e["date"] for e in entries], sorted((e["date"] for e in entries), reverse=True))

    def test_open_questions_are_short_and_keep_their_draft_label(self):
        page = open_questions(self.catalogue)
        self.assertIn("**[Battery drain reports](", page)
        self.assertIn("Draft, unverified (Discord)", page)
        self.assertNotIn("#dev-general", page)

    def test_mark_ii_showcase_keeps_project_features_and_installs_together(self):
        pages = render(self.catalogue)
        showcase = pages["views/cameras/om5-ii.md"]
        caduceus = showcase.split("{ #caduceus-om5 }")[1].split("</section>")[0]
        omkit = showcase.split("{ #omkit }")[1].split("</section>")[0]
        self.assertIn("Studio recipe editor", caduceus)
        self.assertIn("picture-mode-look.png", caduceus)
        self.assertIn("/docs/INSTALL-OMKIT.md", caduceus)
        self.assertIn("Card-loaded core and modules", omkit)
        self.assertIn("/fw1100/install.md", omkit)
        self.assertNotIn("Card-loaded core and modules", caduceus)
        self.assertNotIn("picture-mode-look.png", pages["views/cameras/om5.md"])
        self.assertIn("partial report", showcase.split('id="research"')[1])

    def test_spotlight_shows_a_feature_only_until_its_date(self):
        project = self.catalogue.records["project.caduceus-om3"]
        for feature in project["features"]:
            feature.pop("spotlight_until", None)
        feature = project["features"][0]
        release = latest_release(project, feature["camera_ids"][0])
        self.assertEqual(spotlight(self.catalogue, "docs/index.md", dt.date(2026, 12, 1)), "")
        feature["spotlight_until"] = "2026-12-01"
        band = spotlight(self.catalogue, "docs/index.md", dt.date(2026, 12, 1))
        self.assertIn(feature["name"], band)
        self.assertIn("#feature-", band)
        if release and release.get("warning"):
            self.assertIn(release["warning"], band)
        self.assertEqual(spotlight(self.catalogue, "docs/index.md", dt.date(2026, 12, 2)), "")

    def test_spotlight_cannot_outlive_the_review_that_set_it(self):
        project = self.catalogue.records["project.caduceus-om3"]
        reviewed = dt.date.fromisoformat(str(project["last_reviewed"]))
        project["features"][0]["spotlight_until"] = (reviewed + dt.timedelta(days=60)).isoformat()
        self.assertTrue(any("spotlight_until" in e for e in self.catalogue.validate()))

    def test_new_upstream_release_is_queued_not_applied(self):
        before = copy.deepcopy(self.catalogue.records)

        def newer(*args, **kwargs):
            return [{"tag_name": "v9.9", "html_url": "https://github.com/example/r/releases/tag/v9.9",
                     "published_at": "2026-12-01T00:00:00Z", "prerelease": False}]

        report = freshness(self.catalogue, fetch=True, today=dt.date(2026, 12, 2), fetcher=newer)
        om3 = next(p for p in report["projects"] if p["id"] == "project.caduceus-om3")
        self.assertEqual(om3["state"], "release-not-catalogued")
        self.assertIn("v9.9", update_queue(report))
        self.assertEqual(before, self.catalogue.records)

    def test_original_om5_showcase_keeps_research_and_release_scope_clear(self):
        pages = render(self.catalogue)
        showcase, research = pages["views/cameras/om5.md"].split('id="research"')
        note = next(n["note"] for n in self.catalogue.records["project.caduceus-om5"]["camera_notes"]
                    if n["camera_id"] == "camera.om5")
        self.assertIn(note, showcase)
        self.assertIn("[Ghidra MN103", research)
        self.assertNotIn("[Ghidra MN103", showcase)
        self.assertNotIn("v0.2.0-alpha1", showcase)
        self.assertIn(latest_release(self.catalogue.records["project.db-firmware"], "camera.om5")["tag"], showcase)
        self.assertIn("No camera test recorded for this release.", showcase)
        self.assertIn("## In development", showcase)
        self.assertNotIn("[Install guide]", showcase.split("## In development")[1])
        self.assertNotIn("## Findings and tests", showcase)
        self.assertIn("## Findings and tests", research)

    def test_owner_page_keeps_camera_report_scoped_to_its_release_label(self):
        showcase = render(self.catalogue)["views/cameras/om5-ii.md"]
        caduceus = showcase.split("{ #caduceus-om5 }")[1].split("</section>")[0]
        omkit = showcase.split("{ #omkit }")[1].split("</section>")[0]
        self.assertIn("No camera test recorded for this release.", caduceus)
        self.assertIn("../evidence/om5-ii-v020-alpha1-withdrawn.md", caduceus)
        self.assertIn("No camera test recorded for this release.", omkit)
        self.assertIn("[loader fw1100 (OMKit 0.1.0)](../evidence/om5-ii-omkit-loader.md)", omkit)
        self.assertEqual(showcase.count("[Report a camera result]"), 1)

    def test_installation_cannot_point_to_another_camera_or_transfer_to_a_new_release(self):
        project = self.catalogue.records["project.caduceus-om5"]
        del project["install_guides"]
        current = latest_release(project)
        later = dict(current, tag="next")
        del later["installation"]
        project["releases"].insert(0, later)
        owner = render(self.catalogue)["views/cameras/om5-ii.md"]
        caduceus = owner.split("{ #caduceus-om5 }")[1].split("</section>")[0]
        self.assertNotIn("[Install guide]", caduceus)
        self.assertIn("[Read release notes]", caduceus)
        project["releases"].pop(0)
        current["installation"]["camera.om5-ii"]["firmware_id"] = "firmware.om5-1200"
        self.assertTrue(any("references stock firmware for a different camera" in error
                            for error in self.catalogue.validate()))

    def test_project_install_guide_serves_new_releases_but_not_limited_or_mismatched_ones(self):
        from atlas_markup import install_guide
        project = copy.deepcopy(self.catalogue.records["project.caduceus-om5"])
        camera = "camera.om5-ii"
        current = project["install_guides"][0]
        release = copy.deepcopy(latest_release(project, camera))
        exact = release["installation"][camera]
        self.assertIs(install_guide(project, camera, release), current)
        exact["firmware_id"] = "firmware.om5-ii-9999"
        self.assertIs(install_guide(project, camera, release), exact)
        del release["installation"]
        self.assertIs(install_guide(project, camera, release), current)
        release["camera_limits"] = {camera: "reported-not-working"}
        self.assertIsNone(install_guide(project, camera, release))
        self.assertIsNone(install_guide(project, "camera.om5", None))

    def test_install_guides_name_one_matching_camera_each(self):
        project = self.catalogue.records["project.omkit"]
        guide = project["install_guides"][0]
        guide["firmware_id"] = "firmware.om5-1200"
        project["install_guides"].append(dict(guide, camera_id="camera.om3"))
        project["install_guides"].append(dict(guide))
        errors = "\n".join(self.catalogue.validate())
        self.assertIn("references stock firmware for a different camera", errors)
        self.assertIn("names a camera outside the project", errors)
        self.assertIn("keep one install guide per camera", errors)

    def test_owner_apps_are_listed_apart_from_research_tools(self):
        pages = render(self.catalogue)
        apps, tools = pages["views/mods/apps.md"], pages["views/research/tools.md"]
        for name, home, other in (("olympus-wifi", apps, tools), ("omcap", apps, tools), ("ghidra-mn103", tools, apps), ("om-emu", tools, apps)):
            self.assertIn(f"projects/{name}.md", home)
            self.assertNotIn(f"projects/{name}.md", other)

    def test_camera_page_introduces_an_unusual_camera_and_lists_its_apps(self):
        pages = render(self.catalogue)
        page = pages["views/cameras/air-a01.md"].split('id="research"')[0]
        self.assertIn("A digital camera shaped like a lens", page.split('id="install"')[0])
        self.assertIn("[See the apps you can use](#apps)", page)
        self.assertIn("projects/aira01-apps.md", page.split("{ #apps }")[1])
        self.assertNotIn("{ #apps }", pages["views/cameras/sp550uz.md"])

    def test_camera_tested_research_is_shown_apart_from_downloads(self):
        pages = render(self.catalogue)
        self.assertIn("No firmware release is published for this camera yet", pages["views/cameras/sp550uz.md"])
        page = pages["views/cameras/em5-iii.md"].split("{ #research-highlights }")[1].split('id="research"')[0]
        self.assertIn("**Focus stacking with any lens.**", page)
        self.assertIn("They are research, not downloads.", page)
        self.assertNotIn("[Install guide]", page)

    def test_search_sections_name_their_page(self):
        from atlas import label_search_sections
        docs = [{"location": "a/", "title": "Page", "text": ""}, {"location": "a/#s", "title": "Sources", "text": ""},
                {"location": "a/#page", "title": "Page", "text": ""}]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "search_index.json"
            path.write_text(json.dumps({"config": {}, "docs": docs}), encoding="utf-8")
            label_search_sections(path)
            titles = [doc["title"] for doc in json.loads(path.read_text(encoding="utf-8"))["docs"]]
        self.assertEqual(titles, ["Page", "Page: Sources", "Page"])

    def test_homepage_showcase_is_camera_scoped_and_honest_about_status(self):
        from atlas_pages import atlas_counts, showcase_items, showcase_scope
        items = showcase_items(self.catalogue)
        self.assertTrue(items)
        for project, picture, camera_id, release in items:
            self.assertIn(camera_id, project["camera_ids"])
            self.assertIs(picture, next(p for p in project["images"]
                                        if (p.get("camera_id") or (project["camera_ids"][0] if len(project["camera_ids"]) == 1 else None))))
            if release:
                self.assertIn(camera_id, release["camera_ids"])
        dates = [(release or {}).get("date", "") for _, _, _, release in items if release]
        self.assertEqual(dates, sorted(dates, reverse=True))
        self.assertIn("v0.3.0-alpha1 · test version", [showcase_scope(project, release) for project, _, _, release in items])
        project = copy.deepcopy(self.catalogue.records["project.caduceus-om5"])
        for picture in project["images"]:
            picture.pop("camera_id")
        self.catalogue.records["project.caduceus-om5"] = project
        self.assertNotIn("project.caduceus-om5", [p["id"] for p, *_ in showcase_items(self.catalogue)])
        self.assertIn(f"{len(self.original.of_type('project'))} projects", atlas_counts(self.original))

    @staticmethod
    def published_again(project):
        for release in project["releases"]:
            release.pop("removed_upstream", None)

    def test_removed_release_is_history_not_an_offer(self):
        project = self.catalogue.records["project.db-firmware"]
        gone = next(r for r in project["releases"] if r.get("removed_upstream"))
        project["releases"] = [r for r in project["releases"] if r.get("removed_upstream")]
        self.assertIsNone(latest_release(project))
        pages = render(self.catalogue)
        self.assertNotIn(f"]({gone['url']})", pages["views/projects/db-firmware.md"])
        self.assertIn("No longer on GitHub", pages["views/projects/db-firmware.md"])
        self.assertNotIn(gone["url"], pages["views/cameras/om5-ii.md"])
        self.assertNotIn(f"]({gone['url']})", pages["views/sources/" + gone["source_ref"].removeprefix("source.") + ".md"])
        gone["removed_upstream"] = "2026-12-01"
        self.assertTrue(any("disagree on removed_upstream" in e for e in self.catalogue.validate()))

    def test_final_release_is_offered_before_a_newer_test_version(self):
        project = self.catalogue.records["project.epm2mod"]
        final = dict(project["releases"][0], tag="v2099.01.01", url="https://example.invalid/final", prerelease=False, date="2099-01-01")
        candidate = dict(final, tag="v2099.01.02-rc.1", url="https://example.invalid/rc", prerelease=True, date="2099-01-02")
        project["releases"][:0] = [candidate, final]
        self.assertIs(latest_release(project, "camera.epm2"), final)
        self.assertIs(newer_test_version(project, "camera.epm2"), candidate)
        pages = render(self.catalogue)
        panel = pages["views/cameras/epm2.md"].split("{ #epm2mod }")[1].split("</section>")[0]
        self.assertIn("**v2099.01.01**", panel)
        self.assertIn(f"Newer test version: [v2099.01.02-rc.1 (pre-release)]({candidate['url']})", panel)
        self.assertIn(f"**Latest release:** [v2099.01.01]({final['url']})", pages["views/projects/epm2mod.md"])
        project["releases"].remove(candidate)
        project["releases"].insert(1, candidate)
        self.assertIsNone(newer_test_version(project), "a test version that led up to the final release is history")
        project["releases"] = [candidate]
        self.assertIs(latest_release(project), candidate, "a project with test versions only still shows one")
        self.assertIsNone(newer_test_version(project))

    def test_final_release_is_queued_and_announced_behind_a_newer_test_version(self):
        listing = [{"tag_name": tag, "html_url": f"https://github.com/example/r/releases/tag/{tag}", "published_at": "2099-01-01T00:00:00Z",
                    "prerelease": pre} for tag, pre in (("v9.10-rc1", True), ("v9.9", False), ("v9.8", False))]
        report = freshness(self.catalogue, fetch=True, today=dt.date(2026, 12, 2), fetcher=lambda *args, **kwargs: listing)
        queue = update_queue(report)
        self.assertIn("[v9.9]", queue)
        self.assertIn("[v9.10-rc1]", queue)
        self.assertNotIn("[v9.8]", queue)
        fresh = [dict(tag=r["tag_name"], date="2099-01-01", prerelease=r["prerelease"], confirmed=True, url=r["html_url"]) for r in listing]
        notice = upstream_notice(self.catalogue, self.catalogue.records["project.omkit"],
                                 dict(projects={"project.omkit": dict(new_releases=fresh)}))
        self.assertIn("a newer release, [v9.9]", notice)
        self.assertIn("a newer test version, [v9.10-rc1]", notice)

    def test_latest_link_must_open_the_newest_release(self):
        project = self.catalogue.records["project.caduceus-em10-ii"]
        project.setdefault("links", []).append({"label": "Latest release", "url": project["releases"][1]["url"]})
        self.assertTrue(any("not the latest recorded release" in e for e in self.catalogue.validate()))
        project["links"][-1]["url"] = project["releases"][0]["url"]
        self.assertEqual(self.catalogue.validate(), [])

    def upstream_repo(self, root, files):
        """A small local Git repository; returns its folder and the commit made from `files`."""
        import subprocess
        def git(*args):
            return subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                                  check=True, capture_output=True, text=True).stdout.strip()
        if not (root / ".git").exists():
            git("init", "--quiet", "--initial-branch=main")
        for name, text in files.items():
            if text is None:
                (root / name).unlink()
            else:
                (root / name).write_text(text, encoding="utf-8")
        git("add", "--all")
        git("commit", "--quiet", "--message", "x")
        return git

    def test_observation_sorts_changed_files_from_doubtful_facts(self):
        from atlas_observe import fact_state, git_reader, source_state
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            git = self.upstream_repo(root, {"map.md": "# Map\n\n## Hooks\n\nAt 0x60012345.\n", "old.md": "x\n"})
            commit = git("rev-parse", "HEAD")
            read = git_reader(root)
            source = dict(id="source.x", path="map.md", commit=commit)
            row = dict(detail=dict(source_ref="source.x", section="hooks"), address=dict(value="0x60012345"))
            self.assertEqual(source_state(source, read)["state"], "file-unchanged")
            self.assertEqual(source_state(dict(source, path="never.md"), read)["state"], "link-dead")
            self.assertEqual(source_state(dict(source, tracked_ref="gone"), read)["state"], "ref-missing")
            self.upstream_repo(root, {"map.md": "# Map\n\nNew words.\n\n## Hooks\n\nAt 0x60012345.\n", "old.md": None})
            state = source_state(source, read)
            self.assertEqual(state["state"], "file-changed")
            self.assertEqual(source_state(dict(source, tracked_ref=commit), read)["state"], "file-unchanged", "kept as history")
            self.assertIsNone(fact_state(row, source, state, read, {}))
            self.assertIn("no longer on the page", fact_state(dict(row, address=dict(value="0x60099999")), source, state, read, {}))
            self.assertIn("section gone-now has gone", fact_state(dict(row, detail=dict(section="gone-now")), source, state, read, {}))
            self.assertEqual(source_state(dict(source, path="old.md"), read)["state"], "file-missing")

    def test_observation_reports_new_and_vanished_releases(self):
        from atlas_observe import new_and_gone, tags
        project = copy.deepcopy(self.catalogue.records["project.omkit"])
        repo = self.catalogue.records["repo.necrostaz-omkit"]
        recorded = [dict(tag=r["tag"], date=r["date"], prerelease=False) for r in project["releases"]]
        now = dict(tags=[], releases_read=True, releases=[dict(tag="v9.9", date="2099-01-01", prerelease=True), *recorded[1:]])
        fresh, gone = new_and_gone(project, repo, now)
        self.assertEqual([r["tag"] for r in fresh], ["v9.9"])
        self.assertEqual(gone, [recorded[0]["tag"]])
        newest = max(recorded, key=lambda r: r["date"])
        same_day = dict(now, releases=[dict(newest, tag="later"), newest, dict(newest, tag="earlier")])
        self.assertEqual([r["tag"] for r in new_and_gone(project, repo, same_day)[0]], ["later"], "releases of one day, newest first")
        tagged = dict(tags=[dict(name=r["tag"], date=r["date"]) for r in recorded], releases_read=True, releases=[])
        self.assertEqual(new_and_gone(project, repo, tagged), ([], []), "a project that only tags its versions")
        project["releases"][0]["removed_upstream"] = "2099-01-01"
        self.assertEqual(new_and_gone(project, repo, now)[1], [])
        with tempfile.TemporaryDirectory() as directory:
            from atlas_observe import git_reader
            self.upstream_repo(Path(directory), {"a": "1"})("tag", "v2")
            seen = tags(git_reader(directory), [dict(name="v1", date="2026-01-01", commit="a" * 40, first_seen="2026-01-02")], "2026-12-23")
        self.assertEqual({t["name"]: t.get("gone_since") for t in seen}, {"v1": "2026-12-23", "v2": None})

    def test_newer_upstream_release_is_announced_but_not_recorded(self):
        before = copy.deepcopy(self.catalogue.records)
        fresh = dict(tag="v9.9", date="2099-01-01", prerelease=False, confirmed=True, url="https://github.com/necrostaz/omkit/releases/tag/v9.9")
        observed = dict(projects={"project.omkit": dict(new_releases=[fresh], gone_releases=["v0.1.0"])}, facts={"reference.x": "the page has moved or gone"},
                        repos={"repo.necrostaz-omkit": dict(reachable=False, firmware_files=0, firmware_downloads=0)},
                        sources={"source.omkit.readme": dict(state="link-dead", note="n")})
        for node_id in ("project.omkit", "camera.om5-ii"):
            self.assertIn("The Atlas has not reviewed it yet", upstream_notice(self.catalogue, before[node_id], observed))
        self.assertEqual(upstream_notice(self.catalogue, before["camera.pen-f"], observed), "")
        report = freshness(self.catalogue, today=dt.date(2026, 12, 23), observed=observed)
        queue = update_queue(report)
        for text in ("`source.omkit.readme` (link-dead)", "v0.1.0 is no longer on GitHub", "`reference.x`", "did not answer"):
            self.assertIn(text, queue)
        fresh["confirmed"] = False
        self.assertEqual(upstream_notice(self.catalogue, before["project.omkit"], observed), "")
        self.assertEqual(before, self.catalogue.records)

    def test_firmware_files_are_queued_until_the_repo_record_names_them(self):
        from atlas_observe import screened
        found = dict(firmware_files=["DCOLYMP/E1309999.BIN"], firmware_downloads=[])
        self.assertFalse(screened(dict(screening=dict(files=False, releases=False)), found))
        self.assertFalse(screened({}, found))
        self.assertTrue(screened(dict(screening=dict(files=True, releases=False)), found))
        self.assertFalse(screened(dict(screening=dict(files=True, releases=False)), dict(found, firmware_downloads=["v1/E1309999.BIN"])))
        observed = dict(projects={}, facts={}, sources={}, repos={
            f"repo.{name}": dict(reachable=True, firmware_files=1, firmware_downloads=0, screened=known) for name, known in (("a-known", True), ("b-new", False))})
        queue = update_queue(dict(checked_on="2026-12-29", sources=[], projects=[], upstream=observed))
        self.assertIn("`repo.b-new`", queue)
        self.assertNotIn("`repo.a-known`", queue)

    def test_queue_prompt_stands_alone_and_covers_every_section(self):
        row = dict(reachable=True, firmware_files=0, firmware_downloads=0)
        observed = dict(projects={"project.x": dict(gone_releases=["v1"])}, facts={"reference.x": "moved"}, sources={}, repos={
            "repo.away": dict(row, reachable=False), "repo.back": dict(row, listing="gone"), "repo.shared": dict(row, firmware_files=1)})
        queue = update_queue(dict(checked_on="2026-12-31", projects=[], upstream=observed,
                                  sources=[dict(id="source.x", url="https://example.org", state="check-failed", review_due=False)]))
        sections = [line[3:].split(" (")[0] for line in queue.split("```text")[0].splitlines() if line.startswith("## ")]
        self.assertEqual(sections.pop(), "Hand this to an agent")
        self.assertEqual(len(sections), 9)
        for section in sections:
            self.assertIn(f"\n- {section}: ", QUEUE_PROMPT)
        self.assertIn("https://github.com/xulfr/om-firmware-atlas/issues?", QUEUE_PROMPT)
        self.assertIn("label%3Aatlas-update-queue", QUEUE_PROMPT)

    def test_a_repository_that_was_gone_is_still_looked_for_and_queued_when_it_returns(self):
        import atlas_observe
        repos = [dict(self.catalogue.records["repo.necrostaz-omkit"], id=f"repo.{name}", listing=name, project_ids=[]) for name in ("gone", "declined")]
        catalogue = mock.Mock(of_type=lambda kind: repos if kind == "repo" else [])
        now = dict(reachable=True, firmware_files=[], firmware_downloads=[])
        with tempfile.TemporaryDirectory() as directory, mock.patch.object(atlas_observe, "observe_repo", return_value=(now, {}, {})):
            seen = atlas_observe.observe(catalogue, directory, directory, None)["repos"]
        self.assertEqual(list(seen), ["repo.gone"])
        observed = dict(projects={}, facts={}, sources={}, repos=seen)
        self.assertIn("`repo.gone` is public again", update_queue(dict(checked_on="2026-12-31", sources=[], projects=[], upstream=observed)))
        seen["repo.gone"]["reachable"] = False
        self.assertNotIn("repo.gone", update_queue(dict(checked_on="2026-12-31", sources=[], projects=[], upstream=observed)))

    def test_links_are_built_from_repository_source_and_section(self):
        records = self.catalogue.records
        row = next(r for r in self.catalogue.of_type("reference") if (r.get("detail") or {}).get("section"))
        source = records[row["detail"]["source_ref"]]
        repo = records[source["repo_id"]]["full_name"]
        self.assertEqual(row["upstream_detail"], f"https://github.com/{repo}/blob/{source['commit']}/{source['path']}#{row['detail']['section']}")
        self.assertEqual(source["revision"], source["commit"])
        release = records["project.omkit"]["releases"][0]
        self.assertEqual(release["url"], f"https://github.com/necrostaz/omkit/releases/tag/{release['tag']}")
        row["detail"]["source_ref"] = "source.missing"
        self.assertTrue(any("detail references missing" in e for e in self.catalogue.validate()))

    def test_every_project_home_has_one_repository_record(self):
        repo = self.catalogue.records["repo.necrostaz-omkit"]
        repo["project_ids"] = ["project.caduceus-om3"]
        self.assertTrue(any("project.omkit: add a records/repos/ entry" in e for e in self.catalogue.validate()))
        repo["full_name"] = "AndroidFanMan/caduceus-om3"
        self.assertTrue(any("already recorded" in e for e in self.catalogue.validate()))

    def test_repository_with_vendor_firmware_is_linked_with_a_note(self):
        note = "doesn't endorse sharing firmware"
        for row in self.catalogue.records.values():
            if row["type"] == "repo":
                row["screening"].update(files=False, releases=False)
        pages = render(self.catalogue)
        self.assertNotIn(note, pages["views/projects/omkit.md"] + pages["views/repos/index.md"])
        self.catalogue.records["repo.necrostaz-omkit"]["screening"]["releases"] = True
        pages = render(self.catalogue)
        panel = pages["views/cameras/om5-ii.md"].split("{ #omkit }")[1].split("</section>")[0]
        for text in (pages["views/projects/omkit.md"], pages["views/repos/index.md"], panel):
            self.assertIn(note, text)
        self.assertIn("https://github.com/necrostaz/omkit)", pages["views/repos/index.md"])

    def test_unreleased_mod_with_vendor_firmware_carries_the_note(self):
        page = render(self.catalogue)["views/cameras/tg7.md"]
        panel = page.split("{ #tg7-unlocked }")[1]
        self.assertIn("doesn't endorse sharing firmware", panel)
        self.assertNotIn("you build this yourself", panel)

    def test_record_cannot_link_straight_to_a_firmware_file(self):
        self.assertTrue(FIRMWARE_FILE_LINK.search("https://github.com/a/b/raw/main/OLY_E_145_1600_0000_0000.BIN"))
        self.assertFalse(FIRMWARE_FILE_LINK.search("https://github.com/a/b/blob/main/docs/binary-layout.md"))

    def test_migration_converts_old_records_and_can_run_twice(self):
        from migrate_records import dump, migrate
        commit = "a" * 40
        url = f"https://github.com/Some/Repo/blob/{commit}/docs/notes.md"
        old = {
            "repos/r.yaml": [dict(type="repo", id="repo.some-repo", full_name="Some/Repo")],
            "firmware/f.yaml": [dict(type="firmware", id="firmware.x-1", camera_id="camera.x")],
            "projects/p.yaml": [dict(type="project", id="project.p", title="P", releases=[dict(
                tag="v1", title="One", date="2026-12-01", url="https://github.com/Some/Repo/releases/tag/v1", source_ref="source.p.v1")], images=[])],
            "sources/s.yaml": [
                dict(type="source", id="source.p.notes", title="N", summary="S", source_refs=[], topics=[], last_reviewed="2026-12-01", url=url,
                     source_kind="github-file", upstream_repo="some/repo", revision=commit, locator="docs/notes.md", retrieved_on="2026-12-01",
                     last_checked="2026-12-02", publication="public", reuse_note="Linked and synthesised; upstream material retains its own terms."),
                dict(type="source", id="source.p.v1", title="V", summary="S", last_reviewed="2026-12-01", source_kind="github-release",
                     url="https://github.com/Some/Repo/releases/tag/v1", upstream_repo="Some/Repo", revision="v1", locator="release notes")],
            "reference/r.yaml": [dict(type="reference", id="reference.x", firmware_ids=["firmware.x-1"], camera_ids=["camera.x"],
                                      source_refs=["source.p.notes"], observations=[dict(source_ref="source.p.notes")], conflicts=[],
                                      upstream_detail=url + "#part")]}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, rows in old.items():
                (root / name).parent.mkdir()
                (root / name).write_text(dump(rows), encoding="utf-8")
            migrate(root)
            notes, release = read_yaml(root / "sources/s.yaml")["records"]
            self.assertEqual(notes, dict(type="source", id="source.p.notes", title="N", summary="S", source_kind="github-file", repo_id="repo.some-repo",
                                         path="docs/notes.md", commit=commit, last_reviewed="2026-12-01", last_checked="2026-12-02"))
            self.assertEqual((release["tag"], "url" in release), ("v1", False))
            self.assertEqual(read_yaml(root / "reference/r.yaml")["records"][0]["detail"], {"source_ref": "source.p.notes", "section": "part"})
            self.assertEqual(read_yaml(root / "projects/p.yaml")["records"], [dict(type="project", id="project.p", title="P", images=[])])
            self.assertEqual(read_yaml(root / "releases/p.yaml")["records"][0]["id"], "release.p.v1")
            self.assertEqual(migrate(root), {})

    def test_deleted_branch_is_reported_as_such(self):
        source = self.catalogue.records["source.tom5.port"]
        self.assertEqual(inspect_remote(source, self.fake_github({}))["state"], "ref-missing")

    def test_latest_release_is_chronological_and_camera_specific(self):
        project = copy.deepcopy(self.catalogue.records["project.db-firmware"])
        self.published_again(project)
        # Start from dbv0.4.6 so later releases do not change the scenario: OM-3 skips it for an older shared release.
        project["releases"] = project["releases"][next(i for i, r in enumerate(project["releases"]) if r["tag"] == "dbv0.4.6"):]
        release = latest_release(project)
        historical = next(r for r in project["releases"] if r["tag"] == "dbv0.4.3")
        newest = next(r for r in project["releases"] if r["tag"] == "dbv0.4.6")
        shared = next(r for r in project["releases"] if r["tag"] == "dbv0.4.4b")
        self.assertIs(release, newest)
        self.assertIs(latest_release(project, "camera.om5"), newest)
        self.assertIs(latest_release(project, "camera.om5-ii"), newest)
        self.assertIs(latest_release(project, "camera.om3"), shared)
        for camera in ("camera.om5", "camera.om5-ii"):
            self.assertIsNone(release_limit(latest_release(project, camera), camera))
            self.assertIn("does not work", release_limit(historical, camera))
        self.assertIsNone(release_limit(historical, "camera.om3"))
        self.assertEqual(latest_release(project, "camera.pen-f")["tag"], "dbv0.3.2")
        self.assertIn("without saying which features", release_limit(latest_release(project, "camera.pen-f"), "camera.pen-f"))
        newer = dict(release, tag="next-beta", prerelease=True)
        project["releases"].insert(0, newer)
        self.assertIs(latest_release(project, "camera.om5"), newest, "a beta does not displace a final release")
        self.assertIs(newer_test_version(project, "camera.om5"), newer)
        newer["prerelease"] = False
        self.assertIs(latest_release(project, "camera.om5"), newer)
        self.assertIsNone(release_limit(newer, "camera.om5"))
        self.assertIsNone(latest_release(self.catalogue.records["project.caduceus-ep7"], "camera.em10-iv"))
        self.assertTrue(latest_release(self.catalogue.records["project.oly-fw-analysis"], "camera.pen-f")["prerelease"])

    def test_failed_build_warning_reaches_install_decisions(self):
        project = self.catalogue.records["project.db-firmware"]
        # Recreate the catalogue before the follow-up releases.
        self.published_again(project)
        failed_index = next(i for i, r in enumerate(project["releases"]) if r["tag"] == "dbv0.4.3")
        project["releases"] = project["releases"][failed_index:]
        failed_date = project["releases"][0]["date"]
        pages = render(self.catalogue)
        warning = "The project reports that this build does not work on this camera."
        for camera in ("om5", "om5-ii"):
            page = pages[f"views/cameras/{camera}.md"]
            self.assertIn(warning, page)
            showcase = page.split("{ #db-firmware }")[1].split("</section>")[0]
            self.assertIn(warning, showcase)
            self.assertNotIn("[Install guide]", showcase)
            project = pages["views/projects/db-firmware.md"].split("{ #for-" + camera + " }")[1].split("</div>")[0]
            self.assertIn(warning, project)
            self.assertIn("Read release notes", project)
            self.assertNotIn("**Get it:**", project)
        # The directory lists only the newest few releases; keep other projects' later releases out of that window.
        for other in self.catalogue.of_type("project"):
            if other["id"] != "project.db-firmware":
                other["releases"] = [r for r in other.get("releases", []) if r["date"] <= failed_date]
        self.assertIn(warning, camera_updates(self.catalogue, "views/cameras/index.md"))
        latest_release(self.catalogue.records["project.db-firmware"])["camera_limits"]["camera.pen-f"] = "features-unspecified"
        self.assertTrue(any("limitation outside" in error for error in self.catalogue.validate()))

    def test_original_camera_links_to_its_own_project_details(self):
        pages = render(self.catalogue)
        self.assertIn("../projects/caduceus-om5.md#for-om5)", pages["views/cameras/om5.md"])
        project = pages["views/projects/caduceus-om5.md"]
        original = project.split("{ #for-om5 }")[1].split("{ #for-om5-ii }")[0]
        self.assertIn("No release for this camera yet", original)
        self.assertNotIn("INSTALL.md", original)
        self.assertIn("Read the OM-5 Mark II install guide", project)

    def test_only_explicit_current_tester_requests_appear_in_camera_directory(self):
        item = self.catalogue.records["project.caduceus-ep7"]["work_items"][0]
        self.assertIn(item["url"], camera_updates(self.catalogue, "views/cameras/index.md"))
        item["state"] = "paused"
        self.assertNotIn(item["url"], camera_updates(self.catalogue, "views/cameras/index.md"))
        item["tester_camera_id"] = "camera.om5"
        self.assertTrue(any("outside the project" in error for error in self.catalogue.validate()))

    def test_camera_note_must_name_a_catalogued_camera(self):
        self.catalogue.records["project.caduceus-om3"]["camera_notes"] = [{"camera_id": "camera.pen-f", "note": "x"}]
        self.assertTrue(any("camera note for camera.pen-f" in e for e in self.catalogue.validate()))

    def test_showcase_image_cannot_claim_uncatalogued_camera(self):
        self.catalogue.records["project.caduceus-om5"]["images"][0]["camera_id"] = "camera.om3"
        self.assertTrue(any("image" in error and "camera outside the project" in error
                            for error in self.catalogue.validate()))

    def test_showcase_feature_cannot_claim_uncatalogued_camera(self):
        self.catalogue.records["project.caduceus-om3"]["features"][0]["camera_ids"] = ["camera.pen-f"]
        self.assertTrue(any("not in the project's camera_ids" in e for e in self.catalogue.validate()))

    def test_releases_must_be_listed_newest_first(self):
        self.catalogue.records["project.caduceus-om3"]["releases"].reverse()
        self.assertIn("project.caduceus-om3: list releases newest first.", self.catalogue.validate())

    def test_project_page_attributes_features_and_warns_before_install(self):
        output = render(self.catalogue)["views/projects/caduceus-om3.md"]
        self.assertIn("As the project describes them", output)
        self.assertIn("Before you install", output)
        self.assertIn("v0.30.3", output)

    def reference(self, node_id="reference.om3-1100.half-press-hook"):
        return self.catalogue.records[node_id]

    def test_reference_rejects_duplicate_address(self):
        twin = copy.deepcopy(self.reference())
        twin["id"] = "reference.om3-1100.half-press-twin"
        self.catalogue.records[twin["id"]] = twin
        self.assertTrue(any("merge them and add an observation" in e for e in self.catalogue.validate()))

    def test_reference_rejects_disassembly_and_byte_dumps(self):
        self.reference()["note"] = "Hook: call 0x60415343,[d2,d3,a2,a3],36 then resume."
        self.assertTrue(any("contains disassembly" in e for e in self.catalogue.validate()))
        self.reference()["note"] = "Stock bytes f1 ec cd cb f7 f0 38 00 11 at the site."
        self.assertTrue(any("contains byte dumps" in e for e in self.catalogue.validate()))

    def test_reference_address_belongs_to_one_build(self):
        self.reference()["firmware_ids"].append("firmware.ep7-1100")
        self.reference()["camera_ids"].append("camera.ep7")
        self.assertTrue(any("exactly one firmware build" in e for e in self.catalogue.validate()))

    def test_reference_requires_pinned_source_and_upstream_link(self):
        self.catalogue.records["source.om3.devnotes"]["revision"] = None
        self.reference()["upstream_detail"] = "https://example.com/notes"
        errors = self.catalogue.validate()
        self.assertTrue(any("is not pinned" in e for e in errors))
        self.assertTrue(any("upstream_detail must link" in e for e in errors))

    def test_reference_status_is_derived_from_observations(self):
        records = self.catalogue.records
        hazard = records["reference.hazard.section-load-order"]
        self.assertEqual(reference_status(records, hazard), "camera-confirmed")
        self.assertEqual(reference_status(records, records["reference.hazard.logical-flash-writes"]), "corroborated")
        self.assertEqual(reference_status(records, records["reference.em5-iii-1700.section-ready-test"]), "single-source")
        self.assertEqual(reference_status(records, self.reference()), "camera-confirmed")
        hazard["conflicts"] = [{"source_ref": "source.om3.devnotes", "summary": "A different load order."}]
        self.assertEqual(reference_status(records, hazard), "disputed")

    def test_hazard_needs_known_symptoms(self):
        hazard = self.catalogue.records["reference.hazard.section-load-order"]
        hazard["symptoms"] = ["symptom.not-in-taxonomy"]
        self.assertTrue(any("unknown symptom symptom.not-in-taxonomy" in e for e in self.catalogue.validate()))
        del hazard["symptoms"]
        self.assertTrue(any("a hazard needs the symptoms" in e for e in self.catalogue.validate()))
        self.reference()["symptoms"] = ["symptom.freeze"]
        self.assertTrue(any("symptoms belong to hazard entries" in e for e in self.catalogue.validate()))

    def test_reference_index_groups_hazards_by_symptom_across_bodies(self):
        output = render(self.catalogue)["views/reference/index.md"]
        section = output.split("## Diagnose by symptom", 1)[1].split("\n## ", 1)[0]
        slow = section.split('<a id="slow-start"></a>', 1)[1].split("<a id=", 1)[0]
        self.assertIn("hazard.section-load-order.md", slow)
        self.assertIn("PEN E-PM2", slow)
        self.assertNotIn("hazard.word-alignment.md", slow)
        page = render(self.catalogue)["views/reference/hazard.section-load-order.md"]
        self.assertIn("(index.md#slow-start)", page)

    def test_platform_entry_needs_known_trait_and_value(self):
        row = self.reference("reference.em5-iii-1700.main-cpu")
        row["trait"] = "trait.not-in-taxonomy"
        del row["value"]
        errors = self.catalogue.validate()
        self.assertTrue(any("choose a trait" in e for e in errors))
        self.assertTrue(any("needs a value" in e for e in errors))

    def test_native_feature_needs_presence_and_known_feature(self):
        row = self.reference("reference.om5-1200.native-nd")
        del row["presence"]
        row["feature_id"] = "feature.not-in-taxonomy"
        errors = self.catalogue.validate()
        self.assertTrue(any("needs a presence" in e for e in errors))
        self.assertTrue(any("choose a feature_id" in e for e in errors))

    def test_build_facts_belong_to_one_build_without_address(self):
        row = self.reference("reference.om5-1200.native-nd")
        row["firmware_ids"].append("firmware.om5-ii-1100")
        row["camera_ids"].append("camera.om5-ii")
        row["address"] = {"space": "runtime-cached", "value": "0x60021020"}
        errors = self.catalogue.validate()
        self.assertTrue(any("describes exactly one firmware build" in e for e in errors))
        self.assertTrue(any("put addresses in their own entries" in e for e in errors))

    def test_build_fact_fields_rejected_on_other_categories(self):
        self.reference()["presence"] = "native"
        self.assertTrue(any("belong to platform and native-feature entries" in e for e in self.catalogue.validate()))

    def test_duplicate_build_fact_rejected(self):
        twin = copy.deepcopy(self.reference("reference.om5-1200.native-nd"))
        twin["id"] = "reference.om5-1200.native-nd-twin"
        self.catalogue.records[twin["id"]] = twin
        self.assertTrue(any("same build and native-feature fact" in e for e in self.catalogue.validate()))

    def test_feature_matrix_and_platform_tables_are_generated(self):
        outputs = render(self.catalogue)
        index = outputs["views/reference/index.md"]
        self.assertIn("## Built-in features by build", index)
        self.assertIn("## Platform by build", index)
        self.assertIn("Native: ND2 to ND16", index)
        self.assertIn("## Firmware and platform", outputs["views/cameras/em5-iii.md"])
        self.assertIn("#### Built-in features", outputs["views/cameras/om5.md"].split("{ #firmware-om5-1200 }")[1])
        self.assertIn("platform and built-in features", outputs["agents/routes/reference/om5.md"])

    def _add_discord_channel_source(self, source_id="source.caduceus-discord.dev-general", channel="dev-general"):
        row = copy.deepcopy(self.catalogue.records["source.caduceus-discord"])
        row.update(id=source_id, channel=channel, locator=f"#{channel} on Caduceus Discord")
        self.catalogue.records[source_id] = row
        self.catalogue.paths[source_id] = "records/sources/caduceus-discord.yaml"
        return row

    def test_discord_source_validation(self):
        row = self._add_discord_channel_source()
        self.assertEqual(self.catalogue.validate(), [])

        del row["server"]
        self.assertTrue(any("discord source requires server" in e for e in self.catalogue.validate()))
        row["server"] = "Caduceus Discord"
        row["tracked_ref"] = "main"
        self.assertTrue(any("tracked_ref" in e for e in self.catalogue.validate()))
        del row["tracked_ref"]
        row["message_url"] = "https://discord.com/channels/1/2/3"
        self.assertTrue(any("message_url requires message_date" in e for e in self.catalogue.validate()))

    def test_discord_only_claims_require_draft(self):
        src = self._add_discord_channel_source()
        ref_row = self.reference()
        ref_row["source_refs"] = [src["id"]]
        ref_row["observations"] = [{"method": "physical-camera", "source_ref": src["id"], "summary": "Observed on camera."}]
        ref_row["upstream_detail"] = None
        self.assertTrue(any("must set review_status: draft" in e for e in self.catalogue.validate()))
        ref_row["review_status"] = "draft"
        self.assertEqual(self.catalogue.validate(), [])

        cap = self.catalogue.records["capability.om5-ii-alpha12-overall"]
        cap["source_refs"] = [src["id"]]
        self.assertTrue(any("capability citing only discord sources must set review_status: draft" in e for e in self.catalogue.validate()))
        cap["review_status"] = "draft"

        ev = self.catalogue.records["evidence.om5-prealpha1-boot"]
        ev["source_refs"] = [src["id"]]
        self.assertTrue(any("evidence citing only discord sources must set review_status: draft" in e for e in self.catalogue.validate()))
        ev["review_status"] = "draft"

        proj = self.catalogue.records["project.caduceus-om3"]
        proj["features"][0]["source_ref"] = src["id"]
        self.assertTrue(any("cites a discord source and must set review_status: draft" in e for e in self.catalogue.validate()))
        proj["features"][0]["review_status"] = "draft"

        proj.setdefault("work_items", []).append({
            "summary": "Discord-reported issue", "state": "open",
            "url": "https://discord.gg/gUNSYHFJPg", "source_ref": src["id"],
        })
        self.assertTrue(any("cites a discord source and must set review_status: draft" in e for e in self.catalogue.validate()))
        proj["work_items"][-1]["review_status"] = "draft"
        self.assertEqual(self.catalogue.validate(), [])

    def test_draft_reference_status_and_upstream_detail_rules(self):
        s1 = self._add_discord_channel_source("source.caduceus-discord.ch1", "ch1")
        s2 = self._add_discord_channel_source("source.caduceus-discord.ch2", "ch2")
        ref_row = self.reference()
        ref_row["source_refs"] = [s1["id"], s2["id"]]
        ref_row["observations"] = [
            {"method": "physical-camera", "source_ref": s1["id"], "summary": "First report.", "author_handle": "alice", "message_date": "2026-12-01"},
            {"method": "static-analysis", "source_ref": s2["id"], "summary": "Second report."},
        ]
        ref_row["upstream_detail"] = None
        ref_row["review_status"] = "draft"
        self.assertEqual(reference_status(self.catalogue.records, ref_row), "draft")

        ref_row["conflicts"] = [{"source_ref": s2["id"], "summary": "Disputed size."}]
        self.assertEqual(reference_status(self.catalogue.records, ref_row), "disputed")
        ref_row["conflicts"] = []

        # Adding a pinned non-Discord physical-camera observation and flipping to verified promotes it.
        non_discord_src = next(
            s["id"] for s in self.catalogue.of_type("source")
            if s.get("upstream_repo") and (s.get("revision") or s.get("content_sha256"))
        )
        ref_row["source_refs"].append(non_discord_src)
        ref_row["observations"].append({"method": "physical-camera", "source_ref": non_discord_src, "summary": "Verified on hardware."})
        # Without upstream_detail, verified fails validation.
        ref_row["review_status"] = "verified"
        self.assertTrue(any("upstream_detail must link" in e for e in self.catalogue.validate()))
        ref_row["upstream_detail"] = f"https://github.com/{self.catalogue.records[non_discord_src]['upstream_repo']}/blob/main/README.md"
        self.assertEqual(self.catalogue.validate(), [])
        self.assertEqual(reference_status(self.catalogue.records, ref_row), "camera-confirmed")

    def test_discord_freshness_is_unsupported(self):
        src = self._add_discord_channel_source()
        result = inspect_remote(src, lambda *a, **kw: (_ for _ in ()).throw(AssertionError("should not fetch")))
        self.assertEqual(result["state"], "unsupported")

    def test_draft_badge_and_route_warning_rendered(self):
        src = self._add_discord_channel_source()
        ref_row = self.reference()
        ref_row["source_refs"] = [src["id"]]
        ref_row["observations"] = [{"method": "static-analysis", "source_ref": src["id"], "summary": "Lead.", "author_handle": "bob", "message_date": "2026-12-02"}]
        ref_row["upstream_detail"] = None
        ref_row["review_status"] = "draft"
        outputs = render(self.catalogue)
        page = outputs[f"views/reference/{ref_row['id'].split('.', 1)[1]}.md"]
        self.assertIn("Draft, unverified (Discord)", page)
        self.assertIn("bob, 2026-12-02", page)
        self.assertIn("no upstream repository detail link yet", page)
        self.assertIn('data-draft-filter', outputs["views/reference/index.md"])
        self.assertIn('data-review-status="draft"', outputs["views/reference/index.md"])
        cam_slug = ref_row["camera_ids"][0].split(".", 1)[1]
        self.assertIn("Draft entries are unverified Discord leads, not confirmed facts.", outputs[f"agents/routes/reference/{cam_slug}.md"])


if __name__ == "__main__":
    unittest.main()
