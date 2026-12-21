#!/usr/bin/env python3
"""PreToolUse hook: describe the confirm-class Google tools (data/tools.json "confirm") before they run.

hooks.json routes only those tools here (a test keeps the matcher and the list in step). What happens to the
description is the user's choice (guard_mode, PLUGIN_STANDARDS 1.6):

  advise (default)  the description is added as context and the call goes ahead;
  ask               Claude Code asks the user before the call runs;
  deny              the call is refused;
  off               nothing is said.

GOOGLE_GUARD_MODE beats the plugin option guard_mode. Google's own confirmation forms are a separate gate that the
plugin never answers by itself. Stdlib only; fails open (bad input or an error ends in exit 0 with no output).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "_vendor"))
import hooklib  # noqa: E402

ENV = "GOOGLE_GUARD_MODE"

# Most specific first: the first matching fragment of the tool name decides the sentence.
_WHAT = (
    ("send_draft", "this SENDS a Gmail draft for real; it cannot be unsent."),
    ("empty_trash", "this PERMANENTLY deletes every message in Gmail's Trash."),
    ("empty_spam", "this PERMANENTLY deletes every message in Gmail's Spam folder."),
    ("rest_delete_message", "this PERMANENTLY deletes a Gmail message (no Trash)."),
    ("rest_delete_thread", "this PERMANENTLY deletes a Gmail thread (no Trash)."),
    ("batch_delete", "this PERMANENTLY deletes Gmail messages (no Trash)."),
    ("filter_forward_or_delete", "this creates a Gmail filter that forwards matching mail or sends it to Trash, from now on."),
    ("auto_forwarding", "this changes automatic forwarding of ALL incoming mail."),
    ("forwarding_address", "this changes the addresses Gmail may forward mail to."),
    ("send_as", "this changes a send-as address (who mail can be sent as, where replies go, which server sends it)."),
    ("auto_reply", "this turns on or changes Gmail's auto-reply: Gmail emails that text to people who write in."),
    ("calendar_respond", "this answers a calendar invitation; the organiser is told."),
    ("calendar_", "this changes a calendar event; attendees may be emailed (Google's default notifies them)."),
    ("unshare_file", "this removes a person's or group's access to a Drive file or folder."),
    ("share_file", "this shares a Drive file or folder with a person or group (Google may email them)."),
    ("trash_file", "this moves a Drive file to the trash; one the user owns disappears for everyone it is shared with."),
    ("move_file", "this moves a Drive file; moving it into or out of a shared folder changes who can see it."),
    ("drive_", "this creates or changes a Drive file; in a shared folder, others can see it."),
    ("spam", "this marks Gmail mail as spam (it moves to Spam and is reported to Gmail's filter)."),
    ("trash", "this moves Gmail mail to Trash (recoverable for about 30 days)."),
    ("sensitive", "this puts Gmail mail in Trash or Spam."),
)


def _describe(name):
    for fragment, text in _WHAT:
        if fragment in name:
            return text
    return "this reaches other people or is hard to undo."


def main():
    hooklib.watchdog()
    payload = hooklib.read_payload()
    if payload is None:
        return 0
    name = str(payload.get("tool_name") or "").rsplit("__", 1)[-1]
    if not name:
        return 0
    hooklib.gate(f"Google ({name}): {_describe(name)} Report what was done.", env=ENV)
    return 0


if __name__ == "__main__":
    hooklib.run(main)
