"""hooklib - the small runtime every Python hook in this marketplace shares.

Canonical copy: shared/hooklib.py at the repository root. Each plugin that uses it
carries a vendored copy at <plugin>/hooks/_vendor/hooklib.py, because Claude Code
caches every plugin on its own and one plugin cannot import from another. Do not edit
a vendored copy; edit this file and run `python tools/sync_vendor.py`. CI runs
`python tools/sync_vendor.py --check` and fails when a copy has drifted.

Stdlib only. Every helper fails open: a hook that cannot read its input or hits an
unexpected error should end in exit 0 with no output, so the tool call proceeds as
if the hook were not installed.

A hook never stops the agent by default (PLUGIN_STANDARDS 1.6). A risky but intended
action goes through `gate()`, which only adds a note unless the user chose the `ask`
mode. A hard refusal goes through `rail()`, and only for damage no approval makes safe.

Typical use:

    import os, sys
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "_vendor"))
    import hooklib

    def main():
        hooklib.watchdog()
        payload = hooklib.read_payload()
        if payload is None:
            return 0
        command = hooklib.tool_input(payload).get("command", "")
        if looks_risky(command):
            hooklib.gate("This drops the database 'shop'.", env="MYPLUGIN_GUARD_MODE")
        return 0

    if __name__ == "__main__":
        hooklib.run(main)
"""
from __future__ import annotations

import json
import os
import re
import sys
import threading

__version__ = "1.2.0"

# --------------------------------------------------------------------------- input


def read_payload(stream=None):
    """Return the hook's JSON payload as a dict, or None when it is missing or invalid.

    Reads raw bytes and decodes them as UTF-8. On Windows, `sys.stdin.read()` decodes
    with the console code page (cp1252), which turns non-ASCII prompts and commands
    into mojibake or raises, so a guard silently stops seeing what it should match.
    """
    stream = stream if stream is not None else sys.stdin
    try:
        raw = stream.buffer.read() if hasattr(stream, "buffer") else stream.read()
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", "replace")
        data = json.loads(raw) if raw and raw.strip() else None
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    return data if _first_claim(data) else None


def _first_claim(payload: dict) -> bool:
    """False when an identical handler of this same hook already took this tool call.

    A guard with several trigger words registers one handler per word, each with its own
    `if` filter (`Bash(*drop*)`, `Bash(*DROP*)`, ...). Claude Code runs every handler whose
    filter matches, so a command containing two trigger words would start the same script
    twice. The first process to create the claim file for (tool_use_id, event, script,
    argv) runs; the rest see None and exit 0. Events without a tool_use_id (SessionStart,
    Stop, UserPromptSubmit) are never deduplicated. Any error returns True: running twice
    is acceptable, skipping a guard is not.
    """
    tool_use_id = payload.get("tool_use_id")
    if not isinstance(tool_use_id, str) or not tool_use_id:
        return True
    try:
        import hashlib
        base = os.environ.get("CLAUDE_PLUGIN_DATA")
        if not base:
            import tempfile
            base = tempfile.gettempdir()
        folder = os.path.join(base, "hooklib-once")
        os.makedirs(folder, exist_ok=True)
        parts = [tool_use_id, str(payload.get("hook_event_name") or ""),
                 os.path.abspath(sys.argv[0]) if sys.argv and sys.argv[0] else ""] + sys.argv[1:]
        key = hashlib.sha1("\0".join(parts).encode("utf-8", "replace")).hexdigest()
        fd = os.open(os.path.join(folder, key), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.close(fd)
        if os.urandom(1)[0] < 3:  # ~1% of claims: drop claim files older than an hour
            _prune(folder, 3600)
        return True
    except FileExistsError:
        return False
    except Exception:
        return True


def _prune(folder: str, max_age: float) -> None:
    try:
        import time
        cutoff = time.time() - max_age
        for name in os.listdir(folder):
            path = os.path.join(folder, name)
            try:
                if os.path.getmtime(path) < cutoff:
                    os.remove(path)
            except OSError:
                pass
    except OSError:
        pass


def tool_input(payload) -> dict:
    """The `tool_input` object of a tool-event payload, or {} when absent or malformed."""
    value = payload.get("tool_input") if isinstance(payload, dict) else None
    return value if isinstance(value, dict) else {}


# --------------------------------------------------------------------------- safety


def watchdog(seconds: float = 8.0) -> None:
    """Exit 0 after `seconds`, whatever the hook is doing. A stuck hook must never hang
    a session; exiting 0 means the tool call proceeds."""
    timer = threading.Timer(seconds, lambda: os._exit(0))
    timer.daemon = True
    timer.start()


def run(main) -> None:
    """Call main() and exit with its return code. Any exception exits 0 (fail open);
    set HOOKLIB_DEBUG=1 to see the traceback on stderr."""
    try:
        code = main()
    except SystemExit:
        raise
    except Exception:
        if os.environ.get("HOOKLIB_DEBUG"):
            import traceback
            traceback.print_exc()
        code = 0
    sys.exit(code if isinstance(code, int) else 0)


# --------------------------------------------------------------------------- output


def _emit(obj: dict) -> None:
    # ASCII-escaped JSON: a non-ASCII reason written to a cp1252 Windows stdout would raise,
    # and the hook would silently fail open. JSON consumers decode \uXXXX back to the text.
    sys.stdout.write(json.dumps(obj, ensure_ascii=True))
    sys.stdout.flush()


def context(event: str, text: str) -> None:
    """Hand Claude extra context (SessionStart, UserPromptSubmit, PreToolUse, PostToolUse).
    Plain stdout or stderr with exit 0 does not reach the model on every event; this does."""
    _emit({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}})


def ask(reason: str, event: str = "PreToolUse") -> None:
    """Low-level emitter: put the decision in front of the user. Hooks call `gate()` or
    `rail()` instead, so the default never stops the agent (PLUGIN_STANDARDS 1.6)."""
    _emit({"hookSpecificOutput": {"hookEventName": event, "permissionDecision": "ask",
                                  "permissionDecisionReason": reason}})


def deny(reason: str, event: str = "PreToolUse") -> None:
    """Low-level emitter: refuse the tool call and tell the model why. Hooks call `gate()`
    or `rail()` instead."""
    _emit({"hookSpecificOutput": {"hookEventName": event, "permissionDecision": "deny",
                                  "permissionDecisionReason": reason}})


# --------------------------------------------------------------------------- decisions

GUARD_MODES = ("advise", "ask", "deny", "off")
_MODE_ALIASES = {"advisory": "advise", "warn": "advise", "note": "advise",
                 "confirm": "ask", "prompt": "ask",
                 "block": "deny", "enforce": "deny",
                 "0": "off", "false": "off", "no": "off", "none": "off", "disabled": "off"}


def norm_mode(value) -> str | None:
    """The guard mode a setting names, or None when it names none."""
    if not isinstance(value, str):
        return None
    text = value.strip().lower()
    text = _MODE_ALIASES.get(text, text)
    return text if text in GUARD_MODES else None


def guard_mode(env: str | None = None, option: str = "guard_mode", default: str = "advise",
               environ=None) -> str:
    """Resolve a hook's mode: the user's environment variable `env` first, then the plugin
    option `option` (exported by Claude Code as CLAUDE_PLUGIN_OPTION_<OPTION>), then
    `default`.

    An empty or unrecognised value falls through to the next source, and in the end to the
    default. A typo therefore never makes a guard stricter than its default.
    """
    environ = os.environ if environ is None else environ
    for name in ([env] if env else []) + ["CLAUDE_PLUGIN_OPTION_" + option.upper()]:
        mode = norm_mode(environ.get(name))
        if mode:
            return mode
    return norm_mode(default) or "advise"


def gate(reason: str, mode: str | None = None, event: str = "PreToolUse",
         env: str | None = None, option: str = "guard_mode") -> str:
    """Report a risky but intended action according to the user's chosen mode.

    advise (default): add `reason` as context; the tool call goes ahead.
    ask:   ask the user before the call runs.
    deny:  refuse the call.
    off:   say nothing.

    `mode` overrides the lookup; otherwise `guard_mode(env, option)` decides. Returns the
    mode applied, so a caller can log it.
    """
    applied = norm_mode(mode) or guard_mode(env=env, option=option)
    if applied == "ask":
        ask(reason, event)
    elif applied == "deny":
        deny(reason, event)
    elif applied == "advise":
        context(event, reason)
    return applied


def rail(reason: str, event: str = "PreToolUse", ask_user: bool = False) -> None:
    """A damage rail: refuse (or with ask_user=True, ask about) a call whose damage no
    approval makes safe, whatever the guard mode.

    Use it only for the cases PLUGIN_STANDARDS 1.6 lists: a secret leaving the machine or
    entering git history, a process that would corrupt shared data, an edit to a source
    tree the user declared off-limits. A destructive action the user may well intend
    (dropping a database, a force-push, a production write, sending mail) is not a rail;
    it goes through `gate()`.
    """
    if ask_user:
        ask(reason, event)
    else:
        deny(reason, event)


# --------------------------------------------------------------------------- redaction

_SECRET_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr|github_pat)_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
    re.compile(r"(?i)\b(?:bearer|basic)\s+[A-Za-z0-9._~+/=-]{16,}"),
    re.compile(r"(?i)((?:password|passwd|pwd|secret|token|api[_-]?key|pat)\s*[=:]\s*)[^\s'\"&]{6,}"),
    re.compile(r"(?i)(://[^/\s:@]+:)[^@\s/]+(@)"),
]


def redact(text: str, mask: str = "[REDACTED]") -> str:
    """Mask common secret shapes: private keys, GitHub/Anthropic/OpenAI/Slack/AWS/Google
    tokens, JWTs, bearer/basic credentials, key=value secrets, and URL passwords.
    Shape-based: it cannot recognise a secret with no distinctive form, so never treat
    redacted text as safe to publish without a human looking at it."""
    if not text:
        return text
    for pattern in _SECRET_PATTERNS:
        if pattern.groups == 2:
            text = pattern.sub(lambda m: m.group(1) + mask + m.group(2), text)
        elif pattern.groups == 1:
            text = pattern.sub(lambda m: m.group(1) + mask, text)
        else:
            text = pattern.sub(mask, text)
    return text
