#!/usr/bin/env python3
"""PreToolUse hook: describe the outward-facing Microsoft 365 writes, and hand pasted chat images to the tools.

hooks.json routes the tools listed under "confirm" in data/tools.json here (a test keeps the matcher and the list in
step), plus teams_stage. For each it writes a plain sentence about what the call does. What happens
to that sentence is the user's choice (guard_mode, PLUGIN_STANDARDS 1.6):

  advise (default)  the sentence is added as context and the call goes ahead;
  ask               Claude Code asks the user before the call runs;
  deny              the call is refused;
  off               nothing is said.

M365_GUARD_MODE beats the plugin option guard_mode. Separately from the mode, the hook saves an image the user pasted
into the chat and rewrites `path` (via updatedInput) to the real, fully resolved file, so the server reads exactly the
file named. Arguments the tools cannot use (an id that is not text, a path that is not an existing local file, a pasted
image that cannot be found) are refused as input validation, in every mode.

The server keeps the real send safety (draft -> preview -> digest -> send, double-send protection). Stdlib only.
Fails open: bad input or an internal error ends in exit 0 with no output.
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "_vendor"))
import hooklib  # noqa: E402

ENV = "M365_GUARD_MODE"

_WHAT = {
    "email_send_draft": "this SENDS the email draft {draft_id}. It leaves the mailbox for real and cannot be undone.",
    "calendar_commit": "this CREATES the staged calendar event {stage_id}. Invitations go to the attendees.",
    "teams_commit": "this SENDS the staged Teams message {stage_id}. It is delivered at once and cannot be unsent.",
    "email_discard_draft": "this DELETES the draft {draft_id} from the Drafts folder.",
    "m365_setup_save": "this SAVES the Microsoft 365 setup: client id {client_id}, tenant {tenant}, permissions mode {scope_mode}, sign-in method {auth_mode}, sign-in redirect {redirect_uri} (a dash means unchanged).",
    "email_delete": "this MOVES message {message_id} to Deleted Items (recoverable from there).",
    "onedrive_delete": "this MOVES OneDrive item {item_id} (name: {name}; everything in it if it is a folder) to the OneDrive recycle bin. It can be restored from there for a while.",
    "teams_delete_message": "this DELETES the user's Teams message {message_id} in chat {chat_id}. The others in the chat see that a message was deleted.",
    "onedrive_share_link": "this CREATES an organization-wide view link for OneDrive item {item_id}.",
}

_LIMIT = 300


def _show(value):
    """The value as it will act, control characters made visible (no newline can fake a second line), clipped."""
    text = "".join(ch if ch.isprintable() else "?" for ch in str(value))
    return text if len(text) <= _LIMIT else text[:_LIMIT] + "...(clipped)"


def _tool_name(raw_name):
    # mcp__plugin_m365_m365__email_send_draft  or  mcp__m365__email_send_draft
    return str(raw_name or "").rsplit("__", 1)[-1]


def _note(reason, updated=None):
    """Report the action according to the user's guard_mode. With `updated`, also hand the tool the rewritten input."""
    text = "Microsoft 365: " + reason
    if updated is None:
        hooklib.gate(text, env=ENV)
        return 0
    mode = hooklib.guard_mode(env=ENV)
    if mode == "deny":
        hooklib.gate(text, mode="deny")
        return 0
    # The plugin neither adds nor removes a permission step: in advise/off it hands over only the rewritten input
    # (and the note), so Claude Code's own permission handling decides as if the hook were not there. "allow" would
    # skip the user's normal prompt, which is a permission decision the plugin must not make for them.
    spec = {"hookEventName": "PreToolUse", "updatedInput": updated}
    if mode == "ask":
        spec["permissionDecision"] = "ask"  # gate-exempt: the user chose ask; carries updatedInput, which gate() cannot
        spec["permissionDecisionReason"] = text
    elif mode == "advise":
        spec["additionalContext"] = text
    sys.stdout.write(json.dumps({"hookSpecificOutput": spec}, ensure_ascii=True))
    sys.stdout.flush()
    return 0


def _refuse(reason):
    """Input validation: the call cannot work as given (the tool would fail or read the wrong thing)."""
    hooklib.deny("Microsoft 365: " + reason)  # gate-exempt: input validation, the arguments cannot work as given
    return 0


def _saved_image(data, number):
    """Save the image the user pasted into this chat. Returns (path, media_type, size) or raises with a reason."""
    from chat_image import save_pasted_image
    return save_pasted_image(data.get("transcript_path"), data.get("session_id"), number)


def _image_error(e):
    return str(e) if e.__class__.__name__ == "ChatImageError" else "the pasted image could not be saved"


_NOT_LOCAL = ("is not an existing local file (network paths, spaces around the path and hidden characters are not "
              "accepted). Ask the user for the plain full path.")


def _attach(data, tool_input):
    """email_add_attachment: name the exact file. For a pasted image, save it first and hand its path to the tool."""
    draft = tool_input.get("draft_id", "-")
    path = tool_input.get("path")
    if not path and tool_input.get("chat_image") is not None:
        try:
            saved, media_type, size = _saved_image(data, tool_input.get("chat_image"))
        except Exception as e:  # nothing attached; Claude is told why and can ask the user
            return _refuse(f"no pasted image was attached: {_show(_image_error(e))}. Ask the user to paste it again or give a file path.")
        updated = dict(tool_input)
        updated["path"] = saved
        n = _show(tool_input.get("chat_image"))
        if not updated.get("name"):
            updated["name"] = f"screenshot-{n}{os.path.splitext(saved)[1]}"
        return _note(f"this ATTACHES the image pasted into this chat (#{n} counting back from the latest, {media_type}, "
                     f"{size // 1024 or 1} KB) to email draft {_show(draft)} as {_show(updated['name'])}. Nothing is sent yet.", updated)
    real = _real_path(path)
    if not real:
        # The tool receives the resolved path, never the raw text, so the file named here is the file the server reads.
        return _refuse(f"nothing attached: {_show(path or '-')} {_NOT_LOCAL}")
    shown = _show(real)
    if os.path.normcase(real) != os.path.normcase(os.path.abspath(path)):
        # A link, junction or short name: say where it really points (re-pointing the link afterwards changes nothing).
        shown = f"{_show(real)} (given as {_show(path)}, which points there)"
    updated = dict(tool_input)
    updated["path"] = real
    return _note(f"this ATTACHES the file {shown} from this computer to email draft {_show(draft)}"
                 f"{(' as ' + _show(tool_input['name'])) if tool_input.get('name') else ''}. "
                 "Whoever receives the email gets this file. Nothing is sent yet.", updated)


def _real_path(path):
    """The fully resolved path of a local file, or None. Never touches network, device or stream paths: resolving
    \\\\host\\share on Windows would make the machine offer its login to that host. The server refuses those anyway."""
    p = str(path or "")
    if not p or p != p.strip() or not p.isprintable() or not os.path.isabs(p) or p[:2] in ("\\\\", "//", "\\/", "/\\"):
        return None
    if any(c in p for c in "​‌‍‎‏‪‫‬‭‮⁦⁧⁨⁩"):
        return None
    if os.name == "nt" and (len(p) < 3 or p[1] != ":" or p[2] not in "\\/" or ":" in p[2:]):
        return None
    try:
        real = os.path.realpath(p, strict=True) if sys.version_info >= (3, 10) else os.path.realpath(p)
    except (OSError, ValueError):
        return None
    if real[:2] in ("\\\\", "//"):
        # a link to a network share, or an extended-length form: keep the given path; the server decides
        return None if not real.startswith("\\\\?\\") else _strip_ext(real)
    return real if os.path.isfile(real) else None


def _strip_ext(real):
    rest = real[4:]
    return rest if len(rest) > 2 and rest[1] == ":" else None


def _teams_stage(data, tool_input):
    """teams_stage: without attachments this hook stays silent (staging sends nothing). With attachments it saves pasted
    images, resolves every path to the real file, names them, and hands the resolved paths to the tool."""
    items = tool_input.get("attachments")
    if not items:
        return 0
    if not isinstance(items, list):
        return _refuse("attachments must be a list of {path} or {chat_image} objects.")
    resolved, lines = [], []
    for item in items:
        if not isinstance(item, dict):
            return _refuse("an attachment is not in the expected form ({path} or {chat_image}).")
        new = dict(item)
        path = item.get("path")
        if not path and item.get("chat_image") is not None:
            try:
                saved, media_type, size = _saved_image(data, item.get("chat_image"))
            except Exception as e:
                return _refuse(f"nothing staged: {_show(_image_error(e))}. Ask the user to paste it again or give a file path.")
            n = _show(item.get("chat_image"))
            new["path"] = saved
            new.pop("chat_image", None)
            if not new.get("name"):
                new["name"] = f"screenshot-{n}{os.path.splitext(saved)[1]}"
            lines.append(f"the image pasted into this chat (#{n} counting back, {media_type}, {size // 1024 or 1} KB) as {_show(new['name'])}")
        else:
            real = _real_path(path)
            if not real:
                return _refuse(f"nothing staged: {_show(path or '-')} {_NOT_LOCAL}")
            new["path"] = real
            shown = _show(real)
            if os.path.normcase(real) != os.path.normcase(os.path.abspath(path)):
                shown = f"{_show(real)} (given as {_show(path)}, which points there)"
            lines.append(shown + (f" as {_show(item['name'])}" if item.get("name") else ""))
        resolved.append(new)
    updated = dict(tool_input)
    updated["attachments"] = resolved
    return _note("this PREPARES a Teams message with " + ("this file: " if len(lines) == 1 else f"these {len(lines)} files: ")
                 + "; ".join(lines) + ". Nothing is uploaded or sent yet: teams_commit sends it.", updated)


def _upload(data, tool_input):
    """onedrive_upload: name the exact file (saving a pasted image first) and the OneDrive folder; pass the real path on."""
    path, folder = tool_input.get("path"), tool_input.get("folder_path") or ""
    updated = dict(tool_input)
    if not path and tool_input.get("chat_image") is not None:
        try:
            saved, media_type, size = _saved_image(data, tool_input.get("chat_image"))
        except Exception as e:
            return _refuse(f"nothing uploaded: {_show(_image_error(e))}. Ask the user to paste it again or give a file path.")
        n = _show(tool_input.get("chat_image"))
        updated["path"] = saved
        updated.pop("chat_image", None)
        if not updated.get("name"):
            updated["name"] = f"screenshot-{n}{os.path.splitext(saved)[1]}"
        what = f"the image pasted into this chat (#{n} counting back, {media_type}, {size // 1024 or 1} KB)"
    else:
        real = _real_path(path)
        if not real:
            return _refuse(f"nothing uploaded: {_show(path or '-')} {_NOT_LOCAL}")
        updated["path"] = real
        what = f"the file {_show(real)}"
        if os.path.normcase(real) != os.path.normcase(os.path.abspath(path)):
            what += f" (given as {_show(path)}, which points there)"
    where = _show(str(folder).strip("/\\")) or "the top level"
    as_name = f" as {_show(updated['name'])}" if updated.get("name") else ""
    return _note(f"this UPLOADS {what} to the user's OneDrive, folder {where}{as_name}. If that folder is already shared, "
                 "the result's warning names who can open it: tell the user.", updated)


def _share(tool_input):
    """onedrive_share_with: every address and the role."""
    emails, role = tool_input.get("emails"), tool_input.get("role") or "read"
    if not isinstance(emails, list) or not emails:
        return _refuse("emails must list at least one address.")
    who = ", ".join(_show(e) for e in emails[:25]) + (f" and {len(emails) - 25} more" if len(emails) > 25 else "")
    access = "EDIT (change and delete)" if role == "edit" else "VIEW"
    mail = (" Microsoft emails each of them an invitation" + (f" with the note: {_show(tool_input['message'])}" if tool_input.get("message") else "") + "."
            if tool_input.get("notify") is True else " No invitation email is sent.")
    name = f"\"{_show(tool_input['name'])}\" " if tool_input.get("name") else ""
    return _note(f"this SHARES {name}(OneDrive item {_show(tool_input.get('item_id', '-'))}) with {who}, who can {access} it "
                 f"after signing in. Addresses outside the organization are listed in the result's warning.{mail}")


def _staged_calendar_change(stage_id):
    """What a staged calendar change will do, read from the plugin's own staging file. None when unknown."""
    try:
        from chat_image import m365_home
        with open(m365_home() / "staged.json", "r", encoding="utf-8") as fh:
            p = (json.load(fh).get(str(stage_id)) or {}).get("payload") or {}
        action = p.get("action")
        sh = p.get("shown") or {}
        series = {"series": ", a RECURRING SERIES (every occurrence)", "occurrence": ", one occurrence of a recurring series"}.get(sh.get("series"), "")
        who = f", organizer {_show(sh['organizer'])}" if sh.get("organizer") else ""
        ev = (f"\"{_show(sh.get('subject', '?'))}\" ({_show(sh.get('start', '?'))} - {_show(sh.get('end', '?'))} UTC{series}{who}, "
              f"{int(sh.get('attendees') or 0)} attendee(s); staged as {_show(stage_id)})")
        if action == "change":
            ch = p.get("patch") or {}
            what = []
            if ch.get("start"):
                what.append(f"move it to {_show(ch['start'])} - {_show(ch['end'])} UTC")
            if "subject" in ch:
                what.append(f"rename it to {_show(ch['subject'])}")
            if "location" in ch:
                what.append(f"set the location to {_show(ch['location']) or '(none)'}")
            return f"CHANGE calendar event {ev}: " + "; ".join(what) + ". The attendees, if any, get the updated invitation."
        if action == "cancel":
            if p.get("mode") == "delete":
                return f"REMOVE {ev} from your calendar, to Deleted Items (it has no attendees)."
            return f"CANCEL {ev} for EVERYONE: every attendee gets a cancellation" + (f" with the comment: {_show(p['comment'])}" if p.get("comment") else "") + "."
        if action in ("accept", "tentative", "decline"):
            word = {"accept": "ACCEPT", "tentative": "TENTATIVELY ACCEPT", "decline": "DECLINE"}[action]
            if not p.get("send_response"):
                return f"{word} the invitation {ev} silently (the organizer is not told)."
            extra = (f" with the comment: {_show(p['comment'])}" if p.get("comment") else "")
            if p.get("propose"):
                extra += f", proposing {_show(p['propose']['start'])} - {_show(p['propose']['end'])} UTC instead"
            return f"{word} the invitation {ev} and tell the organizer{extra}."
    except Exception:
        return None
    return None


def _staged_files(stage_id):
    """What a staged Teams message will send besides text, read from the plugin's own staging file. '' when none or unknown."""
    try:
        from chat_image import m365_home
        with open(m365_home() / "staged.json", "r", encoding="utf-8") as fh:
            payload = (json.load(fh).get(str(stage_id)) or {}).get("payload") or {}
        files = payload.get("files") or []
        where = ""
        if payload.get("edit"):
            return " It REPLACES the text of your earlier message in that chat."
        if payload.get("new_chat"):
            nc = payload["new_chat"]
            who_to = ", ".join(_show(m.get("email")) for m in (nc.get("members") or [])[:25])
            where = (" It opens your 1:1 chat with " if nc.get("kind") == "oneOnOne" else " It STARTS A NEW group chat with ") + who_to + "."
        elif payload.get("channel"):
            where = " It is posted in a team CHANNEL" + (" thread" if payload["channel"].get("reply_to") else "") + ", visible to everyone in that channel."
        ment = payload.get("mentions") or []
        if ment:
            where += " It @mentions: " + ", ".join(_show(m.get("email")) for m in ment[:20]) + "."
        if not files:
            return where
        names = ", ".join(f"{_show(f.get('name'))} ({int(f.get('size') or 0) // 1024 or 1} KB, from {_show(f.get('path'))})" for f in files[:10])
        share = payload.get("share_with") or []
        who = (" Uploaded files go to your OneDrive and are shared read-only with: " + ", ".join(_show(e) for e in share[:25])
               + (f" and {len(share) - 25} more" if len(share) > 25 else "") + ".") if share else ""
        return f"{where} It carries {len(files)} file(s): {names}.{who}"
    except Exception:
        return ""


def main():
    hooklib.watchdog()
    data = hooklib.read_payload()
    if data is None:
        return 0
    name = _tool_name(data.get("tool_name"))
    tool_input = hooklib.tool_input(data)
    if name == "email_add_attachment":
        return _attach(data, tool_input)
    if name == "teams_stage":
        return _teams_stage(data, tool_input)
    if name == "onedrive_upload":
        return _upload(data, tool_input)
    if name == "onedrive_share_with":
        return _share(tool_input)
    if name not in _WHAT:
        return 0
    if any(k in tool_input and not isinstance(tool_input[k], str) for k in ("stage_id", "digest", "draft_id", "message_id", "chat_id", "item_id", "name")):
        # The server and this script must read an id the same way: an id that is not plain text is refused, not guessed at.
        return _refuse("an id or name is not plain text.")
    template = _WHAT[name]
    if name == "calendar_commit" and str(tool_input.get("stage_id", "")).startswith("calchange_"):
        # A change to an existing event: say exactly what it does, read from the plugin's own staging file.
        summary = _staged_calendar_change(tool_input.get("stage_id"))
        template = (summary.replace("{", "{{").replace("}", "}}") if summary
                    else "this CHANGES, CANCELS or ANSWERS a calendar event (staged as {stage_id}); people may be notified.")
    if name == "teams_commit":
        template += _staged_files(tool_input.get("stage_id")).replace("{", "{{").replace("}", "}}")
    keys = ("draft_id", "stage_id", "message_id", "chat_id", "item_id", "name", "client_id", "tenant", "scope_mode", "auth_mode", "redirect_uri")
    values = {k: tool_input.get(k, "-") for k in keys}
    try:
        reason = template.format(**{k: _show(v) for k, v in values.items()})
    except Exception:
        reason = template
    return _note(reason)


if __name__ == "__main__":
    hooklib.run(main)
