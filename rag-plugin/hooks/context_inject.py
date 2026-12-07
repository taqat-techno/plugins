#!/usr/bin/env python3
"""rag-plugin UserPromptSubmit context injector (v1.0.0, WP-7).

Merges the two previous UserPromptSubmit hooks — ``prompt_retrieval_reminder``
(D-017/D-027) and ``project_focus_inject`` (D-025/D-028) — into one decision.

Why they had to merge
---------------------
One of them knew the project and the other needed it.

``prompt_retrieval_reminder.domain_probe()`` issued
``GET /api/search?query=…&top_k=1&compact=true`` with **no project**. From
ragtools v3.0.0 that is a hard ``HTTP 422 SCOPE_UNRESOLVED``, so the probe
always returned an error, ``main()`` took the ``if err: silent_pass(err)``
branch, and ``inject_reminder()`` became unreachable.

The hook's own log recorded it precisely::

    reminder-injected                  380   last  2026-07-28T08:23:16Z
    silent-pass:probe-error:http-422   105   first 2026-07-29T07:55:59Z

Zero injections in the four days after, on 105 consecutive probes. The flagship
answer to under-retrieval had been silently dead, and the failure was invisible
because an advisory hook fails open — "the probe errored" and "nothing matched"
produce the same silence.

Meanwhile ``project_focus_inject`` was resolving the workspace's project from a
cheap state-file read on every prompt and never told the other hook.

What changed
------------
* **Phase A.6** — a prompt with no resolvable repository context exits before
  any search.
* **Phase B** — scope comes from the focus override, else the resolver cache,
  else a single resolution. Warm path: **zero** HTTP calls.
* **Phase C** — the relevance probe is **scoped**, so it measures the index
  Claude will actually search instead of returning 422 forever.
* **Phase D** — one compact block: scope, mode, freshness, and the probe verdict.

A 422 after Phase C is now a real defect and is logged distinctly
(``probe-error:http-422-after-scope``) rather than swallowed as noise.

D-031 is preserved without exception: this file is registered **advisory**, so
``hook_launcher`` normalises every exit to 0. It cannot block a prompt.
D-028 §5's anti-leak rule is preserved: a foreign workspace's project name is
never injected.

Since 0.20.0 (audit F-RAG-06, RAG-P1-05)
----------------------------------------
* A "service down" verdict is cached for ``RAG_PLUGIN_HOOK_DOWN_TTL`` seconds
  (default 60) in the plugin data directory, so a machine without a running
  ragtools pays the /health probes once a minute, not on every prompt.
* ``http_calls`` in the decision log counts every request, health probes
  included.
* The decision log rotates at 1 MB (one ``.1`` backup) and can be switched off
  with the ``hook_decision_log`` plugin option or ``/config hook-observability off``.
* State lives in ``${CLAUDE_PLUGIN_DATA}`` (``scripts/plugin_data.py``), with the
  legacy ``~/.claude/rag-plugin`` read as a fallback.

Since 0.22.0 (hook 1.2.0) — measured on 6,808 logged runs
-----------------------------------------------------------
* **Two lanes.** A knowledge question always gets the scope block. Any other
  prompt of four words or more (an imperative request, a "where is X") gets one
  scoped probe and the block only when it matches. Before, 88.8% of prompts
  stopped at the question-shape gate and were never probed. Cost: one search
  per such prompt, measured at 50-200 ms warm against a local service.
* **The nudge threshold is 0.5**, where ragtools labels a result MODERATE. At
  0.65 it fired zero times in 87 probes (best score 0.634).
* **No answer is not "no project".** A failed project fetch is not cached, and
  when ragtools does not answer the block says the scope is unknown.
* **ragtools decides scope where it can.** ``GET /api/scope`` (taqat-techno/rag#46)
  answers for the working directory; the plugin's own matcher is the fallback
  for a service without the route (404). On such a service a search that names
  no project is resolved from ``CLAUDE_PROJECT_DIR``, so the block only says
  "project may be omitted" when that folder resolves to the same project.

Python 3 stdlib only, plus the vendored ``hooks/_vendor/hooklib.py``.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import NamedTuple

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "_vendor"))
import hooklib  # noqa: E402

HOOK_VERSION = "1.2.1"

# --- endpoint -------------------------------------------------------------

def _env_port() -> str:
    """Port override: the ``service_port`` plugin option (0 = auto), then the
    ``RAG_PLUGIN_SERVICE_PORT`` / ``RAG_SERVICE_PORT`` environment variables."""
    for var in ("CLAUDE_PLUGIN_OPTION_SERVICE_PORT", "RAG_PLUGIN_SERVICE_PORT",
                "RAG_SERVICE_PORT"):
        value = os.environ.get(var, "").strip()
        if value.isdigit() and int(value) > 0:
            return value
    return ""


_ENV_PORT = _env_port()
#: Installed defaults to 21420, a SOURCE install to 21421, and both can run at
#: once. Full discovery (rules/service-discovery.md) is too expensive for a
#: per-prompt hook, so the likely pair is probed and the winner cached.
CANDIDATE_PORTS = [int(_ENV_PORT)] if _ENV_PORT else [21420, 21421]

HEALTH_TIMEOUT = float(os.environ.get("RAG_PLUGIN_HOOK_HEALTH_TIMEOUT", "0.5"))
SEARCH_TIMEOUT = float(os.environ.get("RAG_PLUGIN_HOOK_SEARCH_TIMEOUT", "1.5"))
#: 0.5 is where ragtools itself starts labelling a result MODERATE
#: (``retrieval/formatter.py``). The previous 0.65 was never reached: over 87
#: real probes the best score was 0.634, so the nudge fired zero times.
PROBE_THRESHOLD = float(os.environ.get("RAG_PLUGIN_HOOK_PROBE_THRESHOLD", "0.5"))
#: A prompt that is not a knowledge question is probed only from this length.
MIN_PROBE_WORDS = 4
#: How long a "no service answered /health" verdict is trusted (F-RAG-06).
DOWN_TTL = float(os.environ.get("RAG_PLUGIN_HOOK_DOWN_TTL", "60"))
#: The decision log rotates when it reaches this size (RAG-P1-05).
OBS_MAX_BYTES = int(os.environ.get("RAG_PLUGIN_HOOK_LOG_MAX_BYTES", str(1024 * 1024)))

_SCRIPTS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "scripts")

OBS_LOG_NAME = "hook-decisions.log"
OBS_DISABLE_MARKER_NAME = ".hook-observability-disabled"
DOWN_CACHE_NAME = "state/service-down.json"


# --- Phase A: shape heuristic (carried over unchanged) ---------------------

_CURRENT_CONTEXT_HINTS = re.compile(
    r"\b(this file|this code|the code|current file|current code|the file above|"
    r"above|below|just now|last turn|you just|the last (turn|message|response)|"
    r"what you said|what i said|this conversation|the snippet|the output above)\b",
    re.IGNORECASE,
)
_QUESTION_SHAPE = re.compile(
    r"(\?|^\s*(what|where|when|who|why|how|which|is|are|does|do|did|can|could|"
    r"should|would|list|show|find|explain|describe|summar|tell me|remind))",
    re.IGNORECASE,
)
_POSSESSIVE = re.compile(
    r"\b(our|my|we|us|the team|the company|the client|the project|internal|"
    r"the process|the procedure|the convention|the standard|the requirement|"
    r"the decision|the spec|the policy)\b",
    re.IGNORECASE,
)


def shape_match(prompt: str) -> bool:
    """Question-like, domain-possessive, and not about the current context."""
    if not prompt or not prompt.strip():
        return False
    if _CURRENT_CONTEXT_HINTS.search(prompt):
        return False
    if not _QUESTION_SHAPE.search(prompt):
        return False
    return bool(_POSSESSIVE.search(prompt)) or len(prompt.split()) >= 6


def probe_worthy(prompt: str) -> bool:
    """Whether a prompt that is not a knowledge question is worth one scoped probe.

    Not a slash command, not about the conversation itself, and long enough to
    carry a topic. Until 0.22.0 every such prompt stopped here: 88.8% of real
    prompts, among them every imperative request.
    """
    text = prompt.strip()
    if not text or text.startswith("/"):
        return False
    if _CURRENT_CONTEXT_HINTS.search(text):
        return False
    return len(text.split()) >= MIN_PROBE_WORDS


# --- Phase A.5: operational-intent classifier (D-027, byte-compatible) -----

_OPERATIONAL_INTENT = re.compile(
    r"\b(?:(?:please\s+|can\s+you\s+|could\s+you\s+|i\s+need\s+to\s+|i\s+want\s+to\s+|"
    r"help\s+me\s+|how\s+(?:do\s+i|can\s+i|to|do\s+you|would\s+i)\s+)?"
    r"(start|stop|restart|run|launch|kill|spawn|"
    r"fix|repair|debug|troubleshoot|"
    r"set\s*up|setup|install|uninstall|reinstall|upgrade|update|configure|"
    r"where\s+is|where\s+are|what'?s\s+(?:running|listening|installed|configured|in)|"
    r"is\s+\w+\s+(?:installed|running|on\s+path|reachable|up)|"
    r"why\s+is\s+(?:\w+\s+){1,4}?(?:failing|crashing|broken|down|not\s+running|"
    r"not\s+working|not\s+starting|not\s+booting)|"
    r"check\s+(?:if|whether|the)\s+|inspect\s+(?:the|my)\s+|"
    r"auto[- ]?start|wire\s+up|enable|disable|"
    r"open\s+(?:the\s+)?(?:wsl|terminal|shell|ide|browser)|"
    r"clear\s+(?:the\s+)?(?:cache|log|state)|delete\s+(?:the\s+)?(?:cache|log|file|state)|"
    r"list\s+(?:the\s+)?(?:files|processes|tasks|services)|"
    r"show\s+(?:me\s+)?(?:the\s+)?(?:status|process|log|tail)"
    r")\b)",
    re.IGNORECASE,
)


def is_operational_intent(prompt: str) -> bool:
    """Machine-state questions answer from the filesystem, not the index."""
    if not prompt or not prompt.strip():
        return False
    return bool(_OPERATIONAL_INTENT.search(prompt[:120]))


# --- Phase B: scope ---------------------------------------------------------


def _load(module_name: str, filename: str):
    """Import a plugin script by path. None on any failure — the hook degrades
    to 'no scope' rather than dying."""
    try:
        import importlib.util

        path = os.path.join(_SCRIPTS_DIR, filename)
        if not os.path.isfile(path):
            return None
        spec = importlib.util.spec_from_file_location(module_name, path)
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        return module
    except Exception:
        return None


def _point_focus_engine_at_state_file(engine) -> bool:
    """Honour ``RAG_PLUGIN_FOCUS_STATE_FILE``.

    The retired ``project_focus_inject`` hook supported this override and its
    test suite drives the hook through it. Preserving a working test seam
    across a merge is not optional — dropping it would have left the focus
    behaviour untested rather than untestable.
    """
    override = os.environ.get("RAG_PLUGIN_FOCUS_STATE_FILE")
    if not override:
        return True
    try:
        from pathlib import Path

        path = Path(override)
        engine.STATE_FILE = path
        engine.STATE_DIR = path.parent
        return True
    except Exception:
        return False


def _focus_override(engine, workspace_key: str):
    """The user's explicit /project-focus, if it applies here.

    Returns ``(project_name_or_None, source)`` where source is one of
    ``workspace`` / ``global`` / ``other-workspace-only`` / ``none``.
    D-028 precedence: workspace > global > none.
    """
    try:
        bundle = engine.read_state()
        if not bundle:
            return None, "none"
        record, source = engine.resolve_effective_focus(bundle, workspace_key)
        if record and source in ("workspace", "global"):
            name = str(record.get("project_name", "")).strip()
            return (name or None), source
        return None, source
    except Exception:
        return None, "none"


class Scope(NamedTuple):
    """What scope the injector resolved, and where it came from.

    ``focus_note`` carries D-028 §5's "focus exists for a DIFFERENT workspace"
    fact separately from the scope itself, because that case still needs a
    notice even when no project resolves — and the notice must never name the
    foreign project.
    """

    project: str = ""
    mode: str = ""
    state: str = ""
    source: str = "none"          # override-workspace | override-global |
                                  # cache | resolved | none
    ambiguous: tuple = ()
    focus_note: str = ""          # "" | "other-workspace-only"
    #: ragtools answered /api/scope: the scope above is the server's own, and
    #: its MCP server resolves a search that names no project.
    server_side: bool = False
    #: Such a search, from THIS session, resolves to ``project``.
    implicit: bool = False


def _session_identity() -> tuple:
    """``(project_dir, client_profile)`` as ragtools' MCP server will see them."""
    return (os.environ.get("CLAUDE_PROJECT_DIR", "").strip(),
            os.environ.get("RAG_CLIENT_PROFILE", "").strip())


def resolve_scope(cwd: str) -> Scope:
    """Resolve the retrieval scope for ``cwd``.

    Order: explicit focus override -> resolver cache -> one live resolution.
    Every failure degrades to "no scope", never to an unscoped search.
    """
    scope = _load("rp_scope_resolve", "scope_resolve.py")
    if scope is None:
        return Scope()

    try:
        from pathlib import Path

        workspace_key = scope.resolve_workspace_key(Path(cwd))
    except Exception:
        return Scope()

    focus_note = ""
    focus = _load("rp_project_focus", "project_focus.py")
    if focus is not None and _point_focus_engine_at_state_file(focus):
        name, source = _focus_override(focus, workspace_key)
        if name:
            # D-028 §6: a global override fires because the user asked for it,
            # NOT because it matches this directory. It must say so.
            return Scope(project=name,
                         source="override-global" if source == "global"
                         else "override-workspace")
        if source == "other-workspace-only":
            # D-028 §5: never leak the foreign project's name. Remember the
            # fact, then try to resolve THIS workspace on its own merits.
            focus_note = "other-workspace-only"

    project_dir, profile = _session_identity()
    cached = scope.read_cache(workspace_key)
    if cached and cached.get("server_side") and cached.get("cwd") != scope.norm(cwd):
        # The server answered for one exact folder; this is another folder of
        # the same workspace. Ask again.
        cached = None
    if cached:
        server_side = bool(cached.get("server_side"))
        proj = cached.get("project") or {}
        if cached.get("ambiguous"):
            ids = tuple(c.get("project_id", "")
                        for c in (cached.get("candidates") or []))
            return Scope(source="cache", ambiguous=ids, focus_note=focus_note,
                         server_side=server_side)
        if proj.get("project_id"):
            implicit = bool(server_side and not profile and project_dir
                            and cached.get("implicit_for") == scope.norm(project_dir))
            return Scope(proj["project_id"], proj.get("mode", ""),
                         proj.get("state", ""), "cache", (), focus_note,
                         server_side, implicit)
        return Scope(source="cache", focus_note=focus_note, server_side=server_side)

    base = _first_live_base_url()
    if not base:
        return Scope(focus_note=focus_note)
    try:
        from pathlib import Path

        _http_calls[0] += 1
        projects = scope.fetch_projects_or_none(base, timeout=SEARCH_TIMEOUT)
        if projects is None:
            # No answer is not "no project". Nothing is cached, so the next
            # prompt asks again instead of repeating a false negative.
            return Scope(focus_note=focus_note)
        # ragtools decides where it can (GET /api/scope); the plugin's own
        # matcher is the fallback for a service that has no such route.
        decision = scope.resolve_with_service(
            Path(cwd), projects, base, project_dir=project_dir, profile=profile,
            timeout=SEARCH_TIMEOUT)
        scope.write_cache(workspace_key, decision, service={"base_url": base},
                          cwd=str(cwd))
        if decision.ambiguous:
            return Scope(source="resolved", ambiguous=tuple(decision.union_ids),
                         focus_note=focus_note, server_side=decision.server_side)
        if decision.project:
            return Scope(decision.project.project_id, decision.project.mode,
                         decision.project.state, "resolved", (), focus_note,
                         decision.server_side, bool(decision.implicit_for))
    except Exception:
        return Scope(focus_note=focus_note)
    return Scope(source="resolved", focus_note=focus_note,
                 server_side=decision.server_side)


# --- HTTP -------------------------------------------------------------------

_live_base_url_cache: list = []
#: Every HTTP request this process made, health probes included.
_http_calls = [0]


def _data():
    """scripts/plugin_data.py, or None. Loaded lazily: only paths that touch state
    pay for it."""
    return _load("rp_plugin_data", "plugin_data.py")


def _down_cache_path():
    data = _data()
    return data.path(DOWN_CACHE_NAME) if data is not None else None


def _down_recently() -> bool:
    """True when no service answered within the last DOWN_TTL seconds."""
    if DOWN_TTL <= 0:
        return False
    try:
        path = _down_cache_path()
        if path is None or not path.is_file():
            return False
        blob = json.loads(path.read_text(encoding="utf-8"))
        if blob.get("ports") != CANDIDATE_PORTS:
            return False
        return 0 <= time.time() - float(blob.get("ts", 0)) < DOWN_TTL
    except Exception:
        return False


def _record_down(is_down: bool) -> None:
    try:
        path = _down_cache_path()
        if path is None:
            return
        if is_down:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"ts": time.time(), "ports": CANDIDATE_PORTS}),
                            encoding="utf-8")
        elif path.is_file():
            path.unlink()
    except Exception:
        pass


def _first_live_base_url():
    """The first candidate port whose /health answers. Cached per process, and a
    "down" verdict is cached on disk for DOWN_TTL seconds."""
    if _live_base_url_cache:
        return _live_base_url_cache[0]
    if _down_recently():
        return None
    for port in CANDIDATE_PORTS:
        url = f"http://127.0.0.1:{port}"
        _http_calls[0] += 1
        try:
            with urllib.request.urlopen(f"{url}/health", timeout=HEALTH_TIMEOUT) as resp:
                if resp.status == 200:
                    _live_base_url_cache.append(url)
                    _record_down(False)
                    return url
        except Exception:
            continue
    _record_down(True)
    return None


def domain_probe(prompt: str, project: str):
    """Phase C. A **scoped** top_k=1 search. ``(matched, score, error_reason)``.

    The scope argument is the whole fix. Without it this returned
    ``probe-error:http-422`` on every prompt from 2026-07-29 onward.
    """
    base = _first_live_base_url()
    if not base:
        return False, 0.0, "service-down"
    try:
        query = urllib.parse.urlencode({
            "query": prompt[:500],
            "project": project,
            "top_k": "1",
            "compact": "true",
        })
        _http_calls[0] += 1
        with urllib.request.urlopen(f"{base}/api/search?{query}",
                                    timeout=SEARCH_TIMEOUT) as resp:
            if resp.status != 200:
                return False, 0.0, f"probe-error:http-{resp.status}"
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 422:
            # Scope WAS passed and the service still refused. That is a real
            # defect, not the ambient noise the old unscoped probe produced.
            return False, 0.0, "probe-error:http-422-after-scope"
        return False, 0.0, f"probe-error:http-{e.code}"
    except urllib.error.URLError:
        return False, 0.0, "probe-error:network"
    except TimeoutError:
        return False, 0.0, "probe-error:timeout"
    except json.JSONDecodeError:
        return False, 0.0, "probe-error:json"
    except Exception:
        return False, 0.0, "probe-error:unknown"

    results = body.get("results") if isinstance(body, dict) else None
    if not results or not isinstance(results, list):
        return False, 0.0, ""
    top = results[0] if isinstance(results[0], dict) else {}
    try:
        score = float(top.get("score", 0.0))
    except (TypeError, ValueError):
        score = 0.0
    return score >= PROBE_THRESHOLD, score, ""


# --- observability ----------------------------------------------------------


def _log_enabled() -> bool:
    option = os.environ.get("CLAUDE_PLUGIN_OPTION_HOOK_DECISION_LOG", "").strip().lower()
    if option in ("false", "0", "no", "off"):
        return False
    data = _data()
    return data is not None and not data.marker_present(OBS_DISABLE_MARKER_NAME)


def _rotate(path) -> None:
    """Keep the log bounded: at OBS_MAX_BYTES the file becomes ``<name>.1``
    (replacing any older backup) and a new file starts."""
    try:
        if path.is_file() and path.stat().st_size >= OBS_MAX_BYTES:
            os.replace(str(path), str(path) + ".1")
    except Exception:
        pass


def log_decision(**fields) -> None:
    """One JSONL record. Never user content; never fails the hook (D-012)."""
    try:
        if not _log_enabled():
            return
        path = _data().path(OBS_LOG_NAME)
        path.parent.mkdir(parents=True, exist_ok=True)
        _rotate(path)
        entry = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                 "hook_version": HOOK_VERSION}
        entry.update(fields)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + chr(10))
    except Exception:
        pass


def silent_pass(reason: str, **fields) -> None:
    log_decision(action=f"silent-pass:{reason}", **fields)
    sys.exit(0)


# --- Phase D: the injected block --------------------------------------------


def build_block(scope, probe_score=0.0, probe_matched=False):
    """Three to six lines. This loads on every qualifying prompt."""
    project, mode, state = scope.project, scope.mode, scope.state
    source, ambiguous = scope.source, scope.ambiguous
    lines = [f"REMINDER (rag-plugin v{HOOK_VERSION} context injector):", ""]

    # D-028 §5: focus exists for a DIFFERENT workspace. Say so without ever
    # naming it — a leaked name is a name Claude can pass as project=.
    foreign = (
        "Project focus exists for another workspace, but it is NOT applied here. "
        "Do NOT carry that project filter into searches from this directory."
        if scope.focus_note == "other-workspace-only" else ""
    )

    # What a search that names no project does HERE. Three different services:
    # through 3.5.2 it is an HTTP 422; from 3.5.3 it is a SCOPE_UNRESOLVED
    # refusal that lists candidates; and under a restricted client profile it is
    # not resolved from the folder at all (mcp_server._implicit_scope).
    restricted = bool(scope.server_side and _session_identity()[1])
    if restricted:
        unscoped = ("With a client profile set (RAG_CLIENT_PROFILE) an unscoped call "
                    "is not resolved from the folder: it is narrowed to that client "
                    "profile's own projects.")
    elif scope.server_side:
        unscoped = "An unscoped call is refused (SCOPE_UNRESOLVED, nothing searched)."
        if ambiguous:
            unscoped += " The refusal lists these same candidates."
    else:
        unscoped = "An unscoped call is refused (HTTP 422 SCOPE_UNRESOLVED)."

    if ambiguous:
        if foreign:
            lines += [foreign, ""]
        lines += [
            "RAG scope is AMBIGUOUS for this directory: " + ", ".join(ambiguous) + ".",
            "Name one — search_knowledge_base(query=..., project=\"<id>\") — or search "
            "the union with projects=[" + ", ".join(f'"{p}"' for p in ambiguous) + "]. "
            + unscoped,
        ]
        return "\n".join(lines)

    if not project and source == "none":
        # ragtools did not answer, so whether this directory has a project is
        # unknown. Saying "no project" here was false 364 times in seven weeks.
        if foreign:
            lines += [foreign, ""]
        lines += [
            "ragtools did not answer, so the RAG project for this directory is "
            "unknown. If you need the knowledge base, call list_projects() and pass "
            "an explicit project=.",
        ]
        return "\n".join(lines)

    if not project:
        if foreign:
            lines += [foreign, ""]
        if scope.server_side:
            lines += [
                "No RAG project is resolved for this directory.",
                "If you need the knowledge base, call list_projects() and pass an "
                "explicit project=. " + unscoped,
            ]
        else:
            lines += [
                "No RAG project is resolved for this directory.",
                "If you need the knowledge base, call list_projects() and pass an "
                "explicit project= — an unscoped search_knowledge_base / "
                "search_project_context call is refused with HTTP 422 "
                "SCOPE_UNRESOLVED and returns nothing.",
            ]
        return "\n".join(lines)

    bits = [f"project={project}"]
    if mode:
        bits.append(f"mode={mode}")
    if state:
        bits.append(f"state={state}")
    if source == "override-global":
        # D-028 §6: a global override fires because the user ran
        # `--global`, NOT because it matches this directory. Label it, or a
        # reader assumes the cwd was matched.
        label = ("EXPLICIT GLOBAL FOCUS via /project-focus --global — this does NOT "
                 "match the current working directory")
    elif source == "override-workspace":
        label = "explicit /project-focus for this workspace"
    else:
        label = f"resolved ({source})"
    lines.append(f"RAG scope: {' · '.join(bits)} — {label}.")
    if scope.implicit and source not in ("override-global", "override-workspace"):
        # ragtools resolves the session's folder to this same project, so the
        # old "unscoped is refused" line would be false here.
        lines.append(
            "On this service search_knowledge_base / search_project_context "
            "without project= searches this project (the result's first line names "
            f'it). Pass project="<id>" or projects=[...] to search elsewhere; '
            f'project="{project}" is always valid.'
        )
    elif restricted:
        lines.append(
            f'Pass project="{project}" on every search_knowledge_base and '
            "search_project_context call. " + unscoped
        )
    elif scope.server_side:
        # The service resolves an unscoped call from the session's project
        # folder, which is not known to be this project.
        lines.append(
            f'Pass project="{project}" on every search_knowledge_base and '
            "search_project_context call. Without it this service resolves the "
            "project from the session's own folder, which may be another project "
            "or none (SCOPE_UNRESOLVED, nothing searched)."
        )
    else:
        lines.append(
            f'Pass project="{project}" on every search_knowledge_base and '
            "search_project_context call; unscoped is refused (HTTP 422)."
        )

    if mode == "docs":
        lines.append(
            "This project is in DOCS mode — its source code is NOT indexed. An empty "
            "find_definition / search_project_context result means nothing here; say so "
            "and use Grep/LSP for code."
        )
    if state == "indexed_stale":
        lines.append(
            "The index for this project is STALE — verify anything load-bearing against "
            "the working tree before relying on it."
        )
    if probe_matched:
        confidence = "HIGH" if probe_score >= 0.7 else "MODERATE"
        lines.append(
            f"A scoped probe suggests this prompt has a {confidence} match "
            f"(score {probe_score:.2f}) — search before answering."
        )
    return "\n".join(lines)


def inject(block: str, **fields) -> None:
    hooklib.context("UserPromptSubmit", block)
    log_decision(action="context-injected", **fields)
    sys.exit(0)


# --- main -------------------------------------------------------------------


def main() -> None:
    hooklib.watchdog(8.0)
    payload = hooklib.read_payload()
    if payload is None:
        silent_pass("stdin-invalid")
        return

    prompt = payload.get("user_prompt") or payload.get("prompt") or ""
    if not isinstance(prompt, str) or not prompt.strip():
        silent_pass("empty-prompt")
        return
    prompt_length = len(prompt)
    cwd = payload.get("cwd") or os.getcwd()

    # Phase A — shape, and Phase A.5 — operational intent (D-027).
    #
    # A knowledge question always gets the scope block. Every other prompt —
    # an imperative request, or a "where is X" that may be about the machine or
    # about the project — gets it only when the scoped probe finds a match. The
    # wording cannot tell those apart; the index can.
    is_question = shape_match(prompt)
    operational = is_operational_intent(prompt)
    probe_only = not is_question or operational
    if probe_only and not probe_worthy(prompt):
        silent_pass("shape-mismatch", shape_match=is_question,
                    prompt_length=prompt_length, http_calls=0)
        return

    # Phase A.6 — repo context. Exits before any search.
    scope = resolve_scope(str(cwd))
    if probe_only:
        if not scope.project:
            silent_pass("probe-only:no-project", shape_match=is_question,
                        prompt_length=prompt_length, scope_source=scope.source,
                        http_calls=_http_calls[0])
            return
        matched, score, err = domain_probe(prompt, scope.project)
        if err or not matched:
            silent_pass("probe-only:" + (err or "no-match"), shape_match=is_question,
                        operational=operational, prompt_length=prompt_length,
                        scope_source=scope.source, project_id=scope.project,
                        probe_top_score=round(score, 3), http_calls=_http_calls[0])
            return
        inject(build_block(scope, score, True),
               shape_match=is_question, operational=operational, lane="probe-only",
               prompt_length=prompt_length, scope_source=scope.source,
               project_id=scope.project, project_mode=scope.mode,
               project_state=scope.state, probe_match=True,
               probe_top_score=round(score, 3), http_calls=_http_calls[0])
        return

    if (not scope.project and not scope.ambiguous and scope.source == "none"
            and not scope.focus_note):
        silent_pass("no-repo-context", shape_match=True,
                    prompt_length=prompt_length, scope_source="none",
                    http_calls=_http_calls[0])
        return

    # Ambiguous or unresolved scope: say so; never probe unscoped.
    if scope.ambiguous or not scope.project:
        inject(build_block(scope),
               shape_match=True, prompt_length=prompt_length,
               scope_source=scope.source, ambiguous=bool(scope.ambiguous),
               focus_note=scope.focus_note, http_calls=_http_calls[0])
        return

    # Phase C — SCOPED probe
    matched, score, err = domain_probe(prompt, scope.project)
    if err:
        # Still inject the scope block: knowing the project and its mode is
        # useful even when relevance could not be measured.
        inject(build_block(scope),
               shape_match=True, prompt_length=prompt_length,
               scope_source=scope.source, project_id=scope.project,
               project_mode=scope.mode, project_state=scope.state,
               probe_error=err, http_calls=_http_calls[0])
        return

    inject(build_block(scope, score, matched),
           shape_match=True, prompt_length=prompt_length, scope_source=scope.source,
           project_id=scope.project, project_mode=scope.mode,
           project_state=scope.state, probe_match=matched,
           probe_top_score=round(score, 3), http_calls=_http_calls[0])


if __name__ == "__main__":
    hooklib.run(main)
