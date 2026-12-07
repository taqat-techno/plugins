#!/usr/bin/env python3
"""WP-17: the hook asks ragtools which project a folder belongs to.

ragtools gained ``GET /api/scope?cwd=`` (taqat-techno/rag#46) and its MCP server
now resolves a search that names no project from the session's project folder.
Shapes read from the merged source on 2026-12-07:

    {"cwd": ..., "project": "<id>" | null,
     "reason": "inside" | "ambiguous" | "no_match", "candidates": [...]}

The hook's own matcher disagreed with the server in one case: standing in a
folder ABOVE exactly one project, the hook resolved that project and the server
answers ``ambiguous``. A hook that names a project the server will refuse is
worse than no hook, so the server's answer wins wherever the route exists.

**The gate is the route, not the version.** On the day this was written the
merged source still reported ``__version__ = "3.5.2"``, so a version check would
have missed a build that already had the feature. 404 means "older service":
the hook keeps its own matcher and its old wording.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_wp16_nudge_reach import QUESTION, _Case, _fold  # noqa: E402

IMPLICIT = "without project= searches this project"
LEGACY = "unscoped is refused (HTTP 422)"


def _inside(project: str = "demo") -> dict:
    return {"project": project, "reason": "inside", "candidates": [project]}


class TestTheServerDecidesScope(_Case):
    def test_the_hook_asks_the_server_about_its_own_folder(self):
        fake = self.serve(score=0.2)
        fake.scope_answers = {_fold(self.project): _inside()}
        text = self.run_hook(QUESTION, project_dir=self.project)
        self.assertIn("project=demo", text)
        self.assertIn(_fold(self.project), [_fold(c) for c in fake.scope_cwds])

    def test_above_a_single_project_is_ambiguous_because_the_server_says_so(self):
        """The hook's own matcher resolves this folder to ``demo``."""
        fake = self.serve(score=0.2)
        fake.scope_answers = {_fold(self.tmp): {
            "project": None, "reason": "ambiguous", "candidates": ["demo"]}}
        text = self.run_hook(QUESTION, cwd=self.tmp, project_dir=self.tmp)
        self.assertIn("AMBIGUOUS", text)
        self.assertIn("demo", text)
        self.assertNotIn(IMPLICIT, text)

    def test_no_match_from_the_server_is_no_project(self):
        fake = self.serve(score=0.2)
        fake.scope_answers = {}
        text = self.run_hook(QUESTION, project_dir=self.project)
        self.assertIn("No RAG project is resolved", text)

    def test_a_404_keeps_the_old_matcher_and_the_old_wording(self):
        self.serve(score=0.2)                       # scope_answers is None -> 404
        text = self.run_hook(QUESTION, project_dir=self.project)
        self.assertIn('project="demo"', text)
        self.assertIn(LEGACY, text)
        self.assertNotIn(IMPLICIT, text)

    def test_a_failing_scope_route_falls_back_to_the_old_matcher(self):
        fake = self.serve(score=0.2)
        fake.scope_answers = {}
        fake.scope_status = 500
        text = self.run_hook(QUESTION, project_dir=self.project)
        self.assertIn('project="demo"', text)
        self.assertIn(LEGACY, text)


class TestTheWordingMatchesWhatAnUnscopedCallWillDo(_Case):
    def test_same_folder_says_project_may_be_omitted(self):
        fake = self.serve(score=0.2)
        fake.scope_answers = {_fold(self.project): _inside()}
        text = self.run_hook(QUESTION, project_dir=self.project)
        self.assertIn(IMPLICIT, text)
        self.assertNotIn(LEGACY, text)

    def test_a_session_folder_elsewhere_keeps_project_explicit(self):
        """The MCP server resolves from the session's project folder, not from
        the folder the hook runs in. When they differ, omitting ``project``
        would search something else or be refused."""
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir()
        fake = self.serve(score=0.2)
        fake.scope_answers = {_fold(self.project): _inside()}
        text = self.run_hook(QUESTION, project_dir=elsewhere)
        self.assertIn('project="demo"', text)
        self.assertNotIn(IMPLICIT, text)
        self.assertNotIn(LEGACY, text, "on this service an unscoped call is not a 422")

    def test_an_unknown_session_folder_keeps_project_explicit(self):
        fake = self.serve(score=0.2)
        fake.scope_answers = {_fold(self.project): _inside()}
        text = self.run_hook(QUESTION)              # no CLAUDE_PROJECT_DIR
        self.assertIn('project="demo"', text)
        self.assertNotIn(IMPLICIT, text)

    def test_a_restricted_profile_keeps_project_explicit(self):
        """ragtools resolves implicitly for the owner only."""
        fake = self.serve(score=0.2)
        fake.scope_answers = {_fold(self.project): _inside()}
        text = self.run_hook(QUESTION, project_dir=self.project, profile="roy")
        self.assertIn('project="demo"', text)
        self.assertNotIn(IMPLICIT, text)
        self.assertEqual(set(fake.scope_profiles), {"roy"},
                         "the scope question must be asked as the same profile")

    def test_the_second_prompt_reuses_the_answer(self):
        fake = self.serve(score=0.2)
        fake.scope_answers = {_fold(self.project): _inside()}
        first = self.run_hook(QUESTION, project_dir=self.project)
        asked = len(fake.scope_cwds)
        second = self.run_hook(QUESTION, project_dir=self.project)
        self.assertEqual(len(fake.scope_cwds), asked, "the scope answer was not cached")
        self.assertIn(IMPLICIT, first)
        self.assertIn(IMPLICIT, second)


class TestRefusalWordingOnAServiceWithServerSideScope(_Case):
    """Checked against ragtools 3.5.3 on 2026-12-07: an unscoped MCP search that
    cannot be resolved answers ``[RAG ERROR] SCOPE_UNRESOLVED: …`` with the
    candidate ids. The hook's ``HTTP 422`` belongs to the older service."""

    def test_ambiguous_names_the_error_code_not_an_http_status(self):
        fake = self.serve(score=0.2)
        fake.scope_answers = {_fold(self.tmp): {
            "project": None, "reason": "ambiguous", "candidates": ["demo", "other"]}}
        text = self.run_hook(QUESTION, cwd=self.tmp, project_dir=self.tmp)
        self.assertIn("SCOPE_UNRESOLVED", text)
        self.assertNotIn("422", text)
        self.assertIn('projects=["demo", "other"]', text)

    def test_no_project_names_the_error_code_not_an_http_status(self):
        fake = self.serve(score=0.2)
        fake.scope_answers = {}
        text = self.run_hook(QUESTION, project_dir=self.project)
        self.assertIn("list_projects()", text)
        self.assertIn("SCOPE_UNRESOLVED", text)
        self.assertNotIn("422", text)

    def test_the_older_service_keeps_the_http_status(self):
        fake = self.serve(score=0.2)                # no /api/scope
        fake.project_path = str(self.tmp / "somewhere_else")
        text = self.run_hook(QUESTION)
        self.assertIn("No RAG project is resolved", text)
        self.assertIn("422", text)


class TestARestrictedProfileIsDescribedAsNarrowed(_Case):
    """``mcp_server._implicit_scope``: a restricted client profile is not
    resolved from the folder; it "keeps its existing behaviour (narrowing to its
    own projects)". Telling it the folder decides would be wrong."""

    def test_a_resolved_project_under_a_profile_mentions_the_profile(self):
        fake = self.serve(score=0.2)
        fake.scope_answers = {_fold(self.project): _inside()}
        text = self.run_hook(QUESTION, project_dir=self.project, profile="roy")
        self.assertIn('project="demo"', text)
        self.assertIn("client profile", text)
        self.assertNotIn("session's own folder", text)

    def test_no_project_under_a_profile_mentions_the_profile(self):
        fake = self.serve(score=0.2)
        fake.scope_answers = {}
        text = self.run_hook(QUESTION, project_dir=self.project, profile="roy")
        self.assertIn("client profile", text)
        self.assertNotIn("422", text)


class TestCitedPathGuidanceIsNotUnconditional(unittest.TestCase):
    """ragtools 3.5.3 prints the project id once in text output. "Always strip
    one leading segment" would then eat a real directory of a framework corpus
    (``odoo/odoo/addons``), so the guidance must be tied to the older output."""

    def test_the_rule_ties_the_doubled_path_to_the_older_service(self):
        from _tree import is_baseline, read  # type: ignore[import-not-found]
        if is_baseline():
            self.skipTest("the baseline predates this wording")
        for rel in ("rules/claude-md-retrieval-rule.md",
                    "skills/ragtools-retrieval/SKILL.md"):
            text = read(rel)
            line = next(l for l in text.splitlines() if "rag/rag/docs/x.md" in l)
            self.assertIn("3.5.2", line, f"{rel}: doubled paths stated for every version")


class TestCitationRepairOnBothTextFormats(unittest.TestCase):
    """A project whose folder contains a directory named like its id (a
    framework corpus ``odoo`` holding ``odoo/addons``) is the case where the two
    text formats collide: 3.5.3 prints ``odoo/odoo/addons/x.py`` for the file
    that 3.5.2 printed as ``odoo/odoo/odoo/addons/x.py``."""

    def setUp(self):
        from _tree import PLUGIN_ROOT, is_baseline  # type: ignore[import-not-found]
        if is_baseline():
            self.skipTest("behavioural: runs the live helper only")
        import importlib.util
        import shutil
        import tempfile
        from pathlib import Path

        spec = importlib.util.spec_from_file_location(
            "citation_path_wp17", PLUGIN_ROOT / "scripts" / "citation_path.py")
        self.cp = importlib.util.module_from_spec(spec)
        sys.modules["citation_path_wp17"] = self.cp
        spec.loader.exec_module(self.cp)
        self.root = Path(tempfile.mkdtemp(prefix="rag_wp17_cite_")).resolve()
        self.addCleanup(shutil.rmtree, str(self.root), True)
        (self.root / "odoo" / "addons").mkdir(parents=True)
        (self.root / "odoo" / "addons" / "x.py").write_text("x", encoding="utf-8")
        (self.root / "docs").mkdir()
        (self.root / "docs" / "d.md").write_text("d", encoding="utf-8")

    def test_single_prefix_with_a_real_directory_of_the_same_name_is_kept(self):
        c = self.cp.normalize("odoo/odoo/addons/x.py", "odoo", str(self.root))
        self.assertFalse(c.stripped, "a real directory was eaten")
        self.assertTrue(c.exists)
        self.assertEqual(c.stored, "odoo/odoo/addons/x.py")

    def test_the_older_triple_form_is_still_repaired(self):
        c = self.cp.normalize("odoo/odoo/odoo/addons/x.py", "odoo", str(self.root))
        self.assertTrue(c.stripped)
        self.assertTrue(c.exists)
        self.assertEqual(c.stored, "odoo/odoo/addons/x.py")

    def test_the_older_doubled_form_is_still_repaired(self):
        c = self.cp.normalize("odoo/odoo/docs/d.md", "odoo", str(self.root))
        self.assertTrue(c.stripped)
        self.assertTrue(c.exists)
        self.assertEqual(c.stored, "odoo/docs/d.md")

    def test_the_newer_single_form_is_untouched(self):
        c = self.cp.normalize("odoo/docs/d.md", "odoo", str(self.root))
        self.assertFalse(c.stripped)
        self.assertTrue(c.exists)


if __name__ == "__main__":
    unittest.main(verbosity=2)
