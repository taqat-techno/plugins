#!/usr/bin/env python3
"""WP-16: the context injector reaches the prompts people actually type.

Measured on the hook's own decision log, 2026-10-19 to 2026-12-06 (6,808 runs):

* 6,047 runs (88.8%) stopped at the question-shape gate, so an imperative
  request ("add a refund endpoint to the wallet module") never reached the probe.
* 87 probes ran. The best score was 0.634 and the nudge threshold was 0.65, so
  "search before answering" was injected zero times. ragtools itself labels a
  result MODERATE from 0.5 (``retrieval/formatter.py``); 16 of the 87 were there.
* 524 injections said "No RAG project is resolved for this directory". 364 of
  them came from runs where ragtools did not answer at all, so the hook did not
  know that. They were injected only because a ``/project-focus`` record for one
  other workspace was on disk.

These tests drive the real hook as a subprocess against a small local HTTP
server, so each one fails for the reason it names.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _tree import PLUGIN_ROOT, is_baseline  # type: ignore[import-not-found]  # noqa: E402

HOOK = PLUGIN_ROOT / "hooks" / "context_inject.py"


def _fold(path: "str | os.PathLike[str]") -> str:
    """A folder as a dictionary key: forward slashes, no trailing slash,
    lower-cased on Windows."""
    out = str(path).replace("\\", "/").rstrip("/")
    return out.lower() if os.name == "nt" else out


class _FakeRagtools:
    """A ragtools stand-in: /health, /api/projects/configured, /api/search."""

    def __init__(self, project_path: str, score: float = 0.0,
                 projects_status: int = 200):
        self.project_path = project_path
        self.score = score
        self.projects_status = projects_status
        self.requests: list[str] = []
        self.search_projects: list[str] = []
        #: None = the route does not exist (ragtools <= 3.5.2 answers 404).
        #: Otherwise ``{folder: answer}``; an unlisted folder is ``no_match``.
        self.scope_answers: dict | None = None
        self.scope_status = 200
        self.scope_cwds: list[str] = []
        self.scope_profiles: list[str] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):  # noqa: A002 - keep output clean
                return

            def _send(self, status: int, body: dict) -> None:
                raw = json.dumps(body).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):  # noqa: N802 - http.server API
                url = urlparse(self.path)
                fake.requests.append(url.path)
                if url.path == "/health":
                    self._send(200, {"status": "ready", "version": "3.5.2"})
                elif url.path in ("/api/projects/configured", "/api/projects"):
                    if fake.projects_status != 200:
                        self._send(fake.projects_status, {"detail": "boom"})
                        return
                    self._send(200, {"projects": [{
                        "id": "demo", "path": fake.project_path, "mode": "docs",
                        "state": "indexed", "enabled": True}]})
                elif url.path == "/api/scope" and fake.scope_answers is not None:
                    cwd = (parse_qs(url.query).get("cwd") or [""])[0]
                    fake.scope_cwds.append(cwd)
                    fake.scope_profiles.append(self.headers.get("X-Client-Profile") or "")
                    if fake.scope_status != 200:
                        self._send(fake.scope_status, {"detail": "boom"})
                        return
                    answer = fake.scope_answers.get(_fold(cwd)) or {
                        "project": None, "reason": "no_match", "candidates": []}
                    self._send(200, dict(answer, cwd=cwd))
                elif url.path == "/api/search":
                    fake.search_projects.append(
                        (parse_qs(url.query).get("project") or [""])[0])
                    self._send(200, {"results": [{"score": fake.score}]})
                else:
                    self._send(404, {"detail": "not found"})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


class _Case(unittest.TestCase):
    def setUp(self):
        if is_baseline():
            self.skipTest("behavioural suite: runs the live hook only")
        self.tmp = Path(tempfile.mkdtemp(prefix="rag_wp16_")).resolve()
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.project = self.tmp / "demo_project"
        self.project.mkdir()
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.fake = None

    def serve(self, **kwargs) -> _FakeRagtools:
        self.fake = _FakeRagtools(str(self.project), **kwargs)
        self.addCleanup(self.fake.close)
        return self.fake

    def run_hook(self, prompt: str, focus_state: Path | None = None,
                 port: int | None = None, cwd: Path | None = None,
                 project_dir: Path | None = None, profile: str = "") -> str:
        env = dict(os.environ)
        # The session's project folder and client profile are part of the case.
        env.pop("CLAUDE_PROJECT_DIR", None)
        env.pop("RAG_CLIENT_PROFILE", None)
        if project_dir is not None:
            env["CLAUDE_PROJECT_DIR"] = str(project_dir)
        if profile:
            env["RAG_CLIENT_PROFILE"] = profile
        # Nothing may be read from, or written to, the real ~/.claude.
        env["HOME"] = env["USERPROFILE"] = str(self.home)
        env["RAG_PLUGIN_DATA_DIR"] = str(self.tmp / "data")
        env["RAG_PLUGIN_FOCUS_STATE_FILE"] = str(
            focus_state or (self.tmp / "no-focus.json"))
        env["RAG_PLUGIN_SERVICE_PORT"] = str(port or (self.fake.port if self.fake else 9))
        env["RAG_PLUGIN_HOOK_DOWN_TTL"] = "0"
        for var in ("CLAUDE_PLUGIN_DATA", "CLAUDE_PLUGIN_OPTION_SERVICE_PORT",
                    "RAG_PLUGIN_HOOK_PROBE_THRESHOLD"):
            env.pop(var, None)
        payload = json.dumps({"hook_event_name": "UserPromptSubmit",
                              "user_prompt": prompt,
                              "cwd": str(cwd or self.project)})
        proc = subprocess.run([sys.executable, str(HOOK)], input=payload,
                              capture_output=True, text=True, timeout=30, env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = proc.stdout.strip()
        if not out:
            return ""
        return json.loads(out)["hookSpecificOutput"]["additionalContext"]


IMPERATIVE = "Add a refund endpoint to the wallet module and cover it with tests."
QUESTION = "What is our convention for naming the wallet refund endpoints?"


class TestImperativePromptsReachTheProbe(_Case):
    def test_an_imperative_prompt_with_a_match_gets_the_nudge(self):
        fake = self.serve(score=0.62)
        text = self.run_hook(IMPERATIVE)
        self.assertIn("search before answering", text)
        self.assertIn('project="demo"', text)
        self.assertEqual(fake.search_projects, ["demo"], "the probe must be scoped")

    def test_an_imperative_prompt_without_a_match_stays_silent(self):
        self.serve(score=0.31)
        self.assertEqual(self.run_hook(IMPERATIVE), "")

    def test_an_operational_prompt_with_a_match_gets_the_nudge(self):
        """'where is X' asks about the machine or about the project. The probe
        tells them apart; the wording cannot."""
        self.serve(score=0.71)
        text = self.run_hook("Where is the refund logic for the wallet module?")
        self.assertIn("search before answering", text)

    def test_an_operational_prompt_without_a_match_stays_silent(self):
        self.serve(score=0.2)
        self.assertEqual(
            self.run_hook("Where is ripgrep installed on my machine?"), "")

    def test_a_short_prompt_is_not_probed(self):
        fake = self.serve(score=0.9)
        self.assertEqual(self.run_hook("continue please"), "")
        self.assertEqual(fake.requests, [], "a two-word prompt must cost no HTTP")

    def test_a_current_context_prompt_is_not_probed(self):
        fake = self.serve(score=0.9)
        self.assertEqual(self.run_hook("Refactor the code above into two functions."), "")
        self.assertEqual(fake.requests, [])

    def test_a_slash_command_is_not_probed(self):
        fake = self.serve(score=0.9)
        self.assertEqual(self.run_hook("/rag:doctor --logs and show the tail"), "")
        self.assertEqual(fake.requests, [])


class TestTheNudgeThresholdIsReachable(_Case):
    def test_a_moderate_score_nudges(self):
        """0.5 is where ragtools itself starts calling a result MODERATE."""
        self.serve(score=0.52)
        text = self.run_hook(QUESTION)
        self.assertIn("MODERATE", text)
        self.assertIn("search before answering", text)

    def test_a_low_score_gives_the_scope_block_without_the_nudge(self):
        self.serve(score=0.49)
        text = self.run_hook(QUESTION)
        self.assertIn('project="demo"', text)
        self.assertNotIn("search before answering", text)


class TestAnUnknownScopeIsNotReportedAsNoProject(_Case):
    def _foreign_focus(self) -> Path:
        other = self.tmp / "other_ws"
        other.mkdir()
        key = str(other).replace("\\", "/")
        key = key.lower() if os.name == "nt" else key
        state = self.tmp / "focus.json"
        state.write_text(json.dumps({
            "schema_version": 2, "engine_version": "0.10.0",
            "workspaces": {key: {
                "enabled": True, "scope": "workspace", "workspace_key": key,
                "project_name": "secret-other", "project_path": str(other)}},
            "global": None,
        }), encoding="utf-8")
        return state

    def test_service_down_does_not_claim_no_project(self):
        text = self.run_hook(QUESTION, focus_state=self._foreign_focus(), port=9)
        self.assertNotIn("No RAG project is resolved", text)
        self.assertNotIn("secret-other", text)

    def test_a_failed_project_fetch_does_not_claim_no_project(self):
        self.serve(projects_status=500)
        text = self.run_hook(QUESTION, focus_state=self._foreign_focus())
        self.assertNotIn("No RAG project is resolved", text)

    def test_a_failed_project_fetch_is_not_cached(self):
        fake = self.serve(projects_status=500)
        self.assertEqual(self.run_hook(QUESTION), "")
        fake.projects_status = 200
        fake.score = 0.8
        text = self.run_hook(QUESTION)
        self.assertIn('project="demo"', text,
                      "a failed fetch was cached as 'no project' for this directory")

    def test_a_directory_with_no_project_still_says_so(self):
        """The true negative must survive: ragtools answered and nothing matched."""
        fake = self.serve()
        fake.project_path = str(self.tmp / "elsewhere")
        text = self.run_hook(QUESTION)
        self.assertIn("No RAG project is resolved", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
