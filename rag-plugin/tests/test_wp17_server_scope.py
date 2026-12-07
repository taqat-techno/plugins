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


if __name__ == "__main__":
    unittest.main(verbosity=2)
