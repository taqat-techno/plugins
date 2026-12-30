# Changelog

## [0.16.1] - 2026-12-30

### Fixed
- **A plain email reply keeps its line breaks (#32).** With no signature and no formatting mark, the text of a reply,
  a reply-all or a forward was passed to Microsoft Graph as `comment`, and the draft came back on one line. A note with
  a line break now goes on top of the draft Outlook builds, the way a signed or formatted note already did, with the
  quoted conversation under it. A one-line note is sent as before, `formatted` stays false when the note has only line
  breaks, and new emails are not changed.

## [0.16.0] - 2026-12-29

Web addresses in Teams messages are clickable (#31).

### Added
- **A web address written in a Teams message is a link.** A bare `http://` or `https://` address in the text of a chat
  message, a new chat, a channel post, a thread reply or an edit is sent as a link whose target is exactly the address
  shown. A message with only an address now goes as HTML; a message with no address and no mark still goes as plain text.
- **The preview lists the links.** `teams_stage` returns `links`: the addresses the reader will be able to click. The
  preview of an edit now also reports `formatted` and `links`.

### Fixed
- **The formatting marks no longer change an address.** `_`, `*`, `=` and `~` inside an address stay as typed, in Teams
  messages and in email drafts. Before, `https://example.com/__init__/x` lost its underscores and was underlined.

### Unchanged on purpose
- No hidden target: `[text](address)` links only the visible address, HTML typed in the text stays escaped text, and an
  address holding an invisible or text-direction character is never a link.
- Punctuation after an address, an unmatched `)` and a mark opened before the address are not part of the link.
- Email drafts get no link from the plugin, and a draft with only an address stays plain text.
- Messages already sent are not changed. No setting, permission or data step is needed.

## [0.15.0] - 2026-12-21

Advise by default: nothing the plugin adds stops the agent unless the user chose so. The agent previews and sends
itself when the user asks, then reports what was done.

### Changed
- **Hook (`hooks/pre_write_confirm.py`) advises by default.** It still describes every outward-facing write
  (send, discard, commit, delete, share, link, upload, attach, setup save), now through `hooklib.gate()`: in the
  default mode `advise` the description is added as context and the call goes ahead. New option **`guard_mode`**
  (`advise` / `ask` / `deny` / `off`; env **`M365_GUARD_MODE`** beats it). When the hook rewrites the input (a pasted
  chat image saved to a file, a path resolved to the real file) it returns `updatedInput` with no permission decision
  in advise and off (Claude Code's own permission handling decides, as if the hook were absent; the hook never
  returns `allow`), and with `ask` in ask mode.
- **Fails open.** The `hooks.json` wrapper no longer prints an `ask` when the script or Python is missing; it uses the
  standard launcher and the call proceeds. The hook uses the vendored `hooks/_vendor/hooklib.py`.
- **Server refusals that imposed a plugin opinion are now warnings in the result:**
  - `onedrive_upload` / `onedrive_move` into a folder others can open: goes ahead, `warning` names who can open it
    (was `FOLDER_IS_SHARED`). `into_shared_folder` is still accepted and no longer needed.
  - `onedrive_share_with` to addresses outside the organization: shared, listed in `outside_organization` and
    `warning` (was `OUTSIDE_ORGANIZATION`). `allow_outside` is still accepted and no longer needed.
  - `email_send_draft` whose text says "attached" with nothing attached: sent, with a `warning` (was
    `ATTACHMENT_PROMISE`). `confirm_no_attachment` is still accepted and silences the warning.
  - `profile_remember_contact` with a name or alias that belongs to another address: saved, with a `warning` (was
    `CONTACT_CONFLICT`). `allow_same_name` is still accepted.
- **`onedrive_delete` / `onedrive_share_with`: `name` is optional.** When given it must still match the item
  (`NAME_MISMATCH`: the id and the name point at different items).
- **`email_move` / `email_create_folder` accept every folder,** Deleted Items, Junk, Drafts, Outbox and the Recoverable
  Items folders included (was `FOLDER_NOT_ALLOWED` / `FOLDER_CHECK_FAILED`).
- Tool descriptions, `next_step` texts, the skill, `/m365:init`, `/m365:profile` and the README say "preview, act,
  then report" instead of "only after the user approved". `m365_auth_status` shows `guard_mode` instead of
  `confirm_mode`.

### Removed
- Plugin option **`m365_chat_approval`** ("Approve sends in the chat") and the legacy `m365_confirm_mode` text value,
  with the `M365_PLUGIN_CHAT_APPROVAL` server variable: `guard_mode` replaces them.
- The hook's "too long to show you in full" refusals (long values are clipped in the note instead), its 10-file and
  25-address display limits (the server still enforces its own), and its `onedrive_move` route.

### Kept (damage rails and the user's own settings)
- Preview digest and double-send protection (`NOT_PREVIEWED`, `DIGEST_MISMATCH`, `DRAFT_CHANGED`, `SEND_UNCERTAIN`,
  `ALREADY_DONE`, locks). Key, token and sign-in files are never attached or uploaded; network paths are refused;
  only the user can point the plugin at a token or secret file. Attach/download folders, read-only mode (default off)
  and module switches are unchanged. The OpenClaw bot package is unchanged and still starts read-only.

## [0.14.1] - 2026-12-06

### Fixed
- Tests: the shared-folder upload test no longer fails on macOS, where the temporary folder is under `/private` and the test looked for the word "private" in a message that quotes the file path. No change to the plugin's behaviour.

## [0.14.0] - 2026-11-23

### Added
- **`teams_meeting_attendance`** (module `meetings`, read): who actually joined a Teams meeting and for how long, from
  Teams attendance reports instead of the invitation. One meeting (`event_id` or `join_url`): every session with its
  start/end and every attendee, the user first, with role, email, minutes and join/leave intervals. A date range
  (`from` + `to`, up to 31 days): one row per Teams meeting with the user's own minutes and a total, for a timesheet;
  a recurring meeting keeps only the session of each occurrence. When Microsoft does not hand over a report (a 403/404,
  for example for a meeting the user only attended), the result is `ATTENDANCE_NOT_AVAILABLE` with a plain reason and
  the invitation + response, labelled as not proof of attendance; never a crash. Attendee names and emails are marked
  untrusted. Requested from Teqo's feedback FB-053929e8 (daily DevOps timesheet and monthly overtime).
- The `meetings` module now also requests `OnlineMeetings.Read` (find a meeting by its join link) and
  `OnlineMeetingArtifact.Read.All` (attendance reports). A sign-in with that module asks for them once.

## [0.13.4] - 2026-11-12

### Security
- **The email preview shows which local file each attachment came from.** `email_add_attachment` records the resolved
  source of every file it adds, and `email_preview_draft` lists it (`from`, plus `real_file_name` when the attachment
  was renamed); attachments not added by the plugin say so. The source is covered by the send digest. With chat
  approval on, the yes in the chat now covers the actual files, as the Teams preview already did.
- **A custom attachment name can no longer change the file's type** (`budget.xlsx` cannot go out as `agenda.pdf`).

## [0.13.3] - 2026-11-12

### Changed
- **Chat approval covers files and screenshots in a send.** With "Approve sends in the chat" on, preparing a send with a
  file (`teams_stage` with attachments, `email_add_attachment`) no longer asks with a click: it sends nothing itself,
  and every file is listed in the send preview the user approves (the digest covers it; a file changed afterwards is
  refused). Pasted images are still saved and real paths still resolved; refusals stay refusals. Sharing, uploading
  to OneDrive, deleting and the sign-in setup keep the click.

### Fixed
- **The chat reader shows pictures inside a message.** `teams_read_chat` / `teams_read_channel` report `pictures` (how
  many) for a message whose body carries images (a pasted screenshot, a meme), with a note not to describe them. Teams
  emoji are not counted. Found live: a sent meme read back as an empty message.

## [0.13.2] - 2026-11-12

### Changed
- **"Approve sends in the chat" is a yes/no switch** (`m365_chat_approval`, off by default) instead of the text field
  "Confirm Microsoft 365 actions with a click" where `chat` had to be typed. The old text value `chat` is still honoured
  while Claude Code keeps it, so nothing changes for anyone who set it. Same rules: only previewed sends skip the click.

### Fixed
- **Chat search matches names in any word order.** `teams_find_chat` with "Amr Shabara" now finds "Amr Mohamed
  Shabara" (every word typed must appear, in any order; before, the whole phrase had to appear as typed). A 1:1 chat
  with the person is listed before group chats that merely mention them. Found live: the search had missed the user's
  1:1 chat with a colleague, so the assistant wrongly reported that no chat existed.

## [0.13.1] - 2026-11-12

### Security
- **The assistant cannot switch its own confirmation off.** The hook now reads the confirm mode ONLY from the Claude Code
  plugin setting (exported to hooks as `CLAUDE_PLUGIN_OPTION_M365_CONFIRM_MODE`). 0.13.0 also accepted `confirm_mode`
  in `~/.m365-plugin/settings.json` (written by `cli.mjs setup --confirm-mode`) and the `M365_CONFIRM_MODE` environment
  variable, both of which the assistant can write or run itself. Those routes are removed: `confirm_mode` is no longer a
  settings key and the CLI flag is gone.
- **Chat mode skips the click only for previewed sends.** `email_send_draft`, `teams_commit` and `calendar_commit` (each
  carries a preview the user saw and a digest the server checks) are the only actions chat mode approves without a
  click. Sharing, uploads, deletes, attachments, moves into a shared folder and the setup tool keep the click in every
  mode (0.13.0 skipped them too).

## [0.13.0] - 2026-11-12

### Added
- **Approve in the chat instead of with a click.** New setting "Confirm Microsoft 365 actions with a click"
  (`m365_confirm_mode` / `M365_CONFIRM_MODE` / `confirm_mode` in settings.json via `cli.mjs setup --confirm-mode`):
  `always` (default) keeps the click prompt; `chat` makes the hook answer `allow` instead of `ask`, so the user's yes to
  the preview in the chat is the approval. Only the person can set it (`m365_setup_save` refuses it). Refusals stay
  refusals, pasted images and real file paths are still resolved, `m365_setup_save` always asks, and every server-side
  gate is unchanged. Any unreadable or unknown value means `always`. `m365_auth_status` reports `confirm_mode`. The
  skill tells the agent that in `chat` mode only an explicit yes to that exact preview counts.

### Security
- The calendar-change prompt names the event: subject, current time, a RECURRING SERIES / one occurrence note,
  organizer, attendee count and the stage id. They are recorded in the stage (and so covered by the digest).
- Stage ids and digests must be plain strings on both sides: the server refuses anything else (no `String([id])`
  differential), and the hook refuses an id or name that is not plain text before describing it.

## [0.12.0] - 2026-11-12

### Added
- **Change existing calendar events.** `calendar_change_stage` prepares, and the confirm-gated `calendar_commit` applies:
  `change` (new start/end, subject, location; organizer only; attendees get the update), `cancel` (organizer: a
  cancellation to everyone with an optional comment; an event without attendees is just removed), and `accept` /
  `tentative` / `decline` for invitations (optional comment, `send_response: false` to answer silently, `propose_start`
  + `propose_end` to suggest another time when the organizer allows it). The preview says who is notified, whether a
  recurring series or one occurrence changes, and lists conflicts at a new time (never the event itself). The stage
  remembers the event's changeKey and the commit refuses if the event was edited since (`EVENT_CHANGED`). A change can
  be retried; an uncertain cancellation or answer is never repeated (`SEND_UNCERTAIN`). An attendee cannot change or
  cancel someone else's meeting (`NOT_ORGANIZER`, pointing to decline / propose).
- The `calendar_commit` prompt says exactly what a staged change does (move to which time, rename, cancel for everyone
  with the comment, accept / decline silently or with a proposed time). `calendar_discard` also drops a staged change.

## [0.11.1] - 2026-11-12

### Security
- **No silent exposure through a shared folder.** `onedrive_upload` and `onedrive_move` read who can already open the
  destination folder (its permissions, inherited ones and sharing links included) and refuse (`FOLDER_IS_SHARED`, with
  the list) unless `into_shared_folder: true` is passed after the user agreed. The hook then says the folder is ALREADY
  SHARED; an ordinary move stays prompt-free. The upload prompt no longer promises "private" for a shared folder, and the
  result says who can see the file (`visible_to`).
- **The confirmation names the real item.** `onedrive_delete` and `onedrive_share_with` require the item's exact `name`:
  the prompt shows it and the server refuses if it is not the item's real name (`NAME_MISMATCH`), so an id alone can no
  longer stand in for what the person approved.
- **Outsiders are checked before sharing, not after.** `onedrive_share_with` compares every address with the
  organization's verified domains first and refuses outsiders (`OUTSIDE_ORGANIZATION`) unless `allow_outside: true`;
  the prompt then says it INCLUDES PEOPLE OUTSIDE YOUR ORGANIZATION. Result field renamed to `outside_organization`.

## [0.11.0] - 2026-11-12

### Added
- **Browse files:** `onedrive_list_folder` lists a folder of the user's OneDrive by path (`Documents/Reports`), or any
  SharePoint library / shared folder by `drive_id` (+ `item_id`).
- **SharePoint** (new module `sites`, off by default, so existing sign-ins are never asked for a new permission):
  `sharepoint_list_sites` (search, or the sites you follow) and `sharepoint_list_libraries`. Needs `Sites.Read.All`.
- **Manage your own OneDrive:** `onedrive_upload` (a local file or a pasted image; never overwrites; private until
  shared; same file rules as email attachments; confirm-gated, the hook shows the real file), `onedrive_create_folder`,
  `onedrive_move` (rename and/or move), `onedrive_delete` (to the recycle bin; confirm-gated) and `onedrive_share_with`
  (named people, view or edit, sign-in required, invitation email only on request, people outside your domain flagged;
  confirm-gated, the prompt lists every address and the role). All writes act on `/me/drive` only: no tool can change a
  team library, and the drive's top level and system folders are refused. Folder paths are checked segment by segment.

### Fixed
- A change refused by an organization's retention or hold policy (Microsoft answers 403 "on hold") is now reported as
  `BLOCKED_BY_POLICY`, not as a missing permission that an admin would be asked to grant. Found live: deleting a
  non-empty OneDrive folder in a tenant with a retention policy.

## [0.10.0] - 2026-11-12

### Added
- **Start a chat.** `teams_stage` with `to` (email addresses, resolved in the directory, never guessed): one person opens
  the 1:1 chat with them, several start a new group chat (optional `topic`). The chat is created only at `teams_commit`;
  if the message then fails, a retry posts into the chat already created instead of making a second one. An unknown
  outcome of the create is never repeated (`SEND_UNCERTAIN`, check with `teams_find_chat`). Files sent this way are
  shared with exactly the new chat's members.
- **Channel posts and thread replies** (`team_id` + `channel_id`, optional `reply_to_message_id`), in the `channels`
  module; the preview names the team and channel and says everyone in the channel will see it. Pictures can be posted;
  files are refused in channels for now. New permission requested with that module: `ChannelMessage.Send`.
- **@mentions** (`mentions`: addresses of chat members, or of people in the organization for a channel) and **quoted
  replies** in chats (`quote_message_id`, sent as a message reference). The plugin builds the mention markup from ids
  Microsoft returned; the preview lists everyone mentioned.
- **Edit your own chat message** (`edit_message_id`): the preview shows the current and the new text.
- **`teams_delete_message`** (confirm-gated): deletes the signed-in user's own chat message. Someone else's message is
  refused (`NOT_YOUR_MESSAGE`), for edit and delete alike.
- The `teams_commit` prompt says where the message goes (a new chat with whom, a channel, an edit) and who is mentioned.

### Changed
- The `teams` module also requests `User.ReadBasic.All` when writing (to find people for new chats and mentions).
- `ACCESS_NEEDED` names the exact permission for each Teams action: creating a chat, editing and deleting need
  `Chat.ReadWrite` (or `Chat.Create`); a channel post needs `ChannelMessage.Send`.

## [0.9.0] - 2026-11-12

### Added
- **Files and pictures in Teams chat messages.** `teams_stage` takes `attachments` (`path`, or `chat_image` for an image
  pasted into the Claude Code chat). The same file rules as email apply (`attach_scope`, the secrets deny-list). Nothing is
  uploaded at stage time: the stage records each file's real path, size and sha256 and the exact members who will get
  access, and the digest covers all of it. On `teams_commit` a small picture (PNG/JPEG/GIF up to 2 MB) travels inside the
  message; any other file is uploaded to the user's OneDrive folder "Microsoft Teams Chat Files", shared read-only with
  exactly the staged members (no invitation email), and referenced from the message. A file that changed since the
  preview is not sent (`FILE_CHANGED`). If sharing or the post is refused, the upload is taken back and the stage can be
  retried; an unknown outcome still blocks a repeat. Needs `Files.ReadWrite` (the `files` module) for uploaded files.
- **Formatted Teams text**: the same marks as email (`**bold**`, `*italic*`, `__underline__`, `==highlight==`,
  `~~strike~~`, lists). Text without marks is still sent as plain text. Line breaks are now accepted in Teams text.
- Hook: `teams_stage` with attachments saves pasted images, resolves real paths and shows the files (silent without
  attachments); the `teams_commit` prompt names the staged files and who gets access.

## [0.8.1] - 2026-11-08

### Fixed
- Attachment guard: the never-attachable OS credential and browser-profile folders now match case-insensitively on Linux too (a copied Windows profile keeps `AppData/Roaming/Microsoft/Protect`). Test fixtures use reserved `.example` domains.

## [0.8.0] - 2026-11-08

### Added
- **Formatted emails.** Draft, reply and forward text can use `**bold**`, `*italic*`, `__underline__`, `==highlight==`
  (yellow), `~~strike~~`, and lines starting `- ` (bullets) or `1. ` (numbered list). The plugin turns only these marks
  into fixed HTML tags, on fully escaped text, so the model still never writes HTML and no link, image, colour or hidden
  text can come from it. Works with or without a signature file; text without marks stays a plain-text email as before.
  A mark inside a word (`a==b`, `snake__case__x`, `2*3*4`) is left as typed.
- The preview shows the same marks (also for `<b>`, `<strong>`, `<em>`, `<u>`, `<s>`, highlights and lists in a draft
  edited in Outlook), so the person sees exactly which words are formatted. `email_create_*` answers `formatted`.

### Changed
- `email_create_draft` answers `signature` as whether the user's signature was added (it used to mean "the body is HTML").

## [0.7.2] - 2026-11-08

### Security
- **Hook and server act on the same path, always.** The server no longer trims a path: leading or trailing spaces,
  control and hidden (zero-width, bidirectional) characters are refused. The hook offers an attachment for approval only
  when the path resolves to an existing local file, and always hands the tool that resolved path; anything else is
  refused before a prompt appears.
- **Folder checks compare like with like.** The home folder, the plugin's own folder and the configured token files are
  matched in both their configured and their resolved spelling. OS credential/DPAPI folders and browser-profile folders
  are refused wherever they appear in a path again (0.7.1 had narrowed them to the current home); only `~/.claude` and
  `~/.config` stay home-anchored.

## [0.7.1] - 2026-11-08

### Security
- **The confirmation shows the file that is really sent.** For a path that is a link, junction or short name, the hook
  shows where it really points and hands that resolved path to the tool, so re-pointing the link after approval changes
  nothing. A path that resolves to a network or device location is refused by the server.
- **chat-files is no longer a free folder.** A file there is accepted only if it is exactly what the hook writes
  (`<session>/pasted-<its own sha256 prefix>.<png|jpg|gif|webp>` with real image bytes), in both modes, so a file put there
  by anything else is refused.
- **Path aliases cannot dodge the deny-list.** Real paths come from the native realpath (8.3 short names expanded, on-disk
  case), and comparisons ignore case on macOS as well as Windows.
- **Broader deny-list in `anywhere` mode:** `.credentials.json`, `.git-credentials`, `.netrc`/`_netrc`, `.npmrc`,
  `.pypirc`, `.htpasswd`, `msal_token_cache.*`, `.password-store`, and, under the home folder, `~/.claude`, `~/.config`,
  keyrings and browser profile folders (a project's own `.claude/docs` stays attachable).

## [0.7.0] - 2026-11-08

### Added
- **Attach any file, and screenshots pasted into the chat.** `email_add_attachment` takes `chat_image` (1 = the image the
  user pasted most recently): the Claude Code hook finds it in the session transcript (only the user's own pastes, never an
  image a tool or web page returned), checks it really is a PNG/JPEG/GIF/WebP, saves it under
  `<M365_HOME>/chat-files/<session>/` and hands that path to the tool. New setting **attach_scope** ("Files that may be
  attached", human-only): `anywhere`, the Claude Code default, allows any local file except keys, tokens, `.env`,
  credential folders (`.ssh`, `.aws`, `.azure`, any `credentials`/`secrets` folder ...), the configured token files and
  the plugin's own folder; `folders` (the server default, so bots keep the old rule) allows only `attach_dirs`. Pasted
  images are allowed in both. Network, device and stream paths stay refused before any disk access.
- `email_add_attachment` is now confirm-gated: the hook shows the full path (or the pasted image's type and size) and the
  name recipients see, before anything is added.

### Changed
- **First-run setup no longer offers a bot's token.** `/m365:init` used to list "reuse a sign-in another tool holds"
  (a refresh token file and an app secret) as one of four equal choices, so an agent setting up a second computer asked a
  normal user for their bot's token. Setup now asks one question, "Do you have the client ID from your admin?", then signs
  the user in with the browser; another computer is set up the same way (same client ID, sign in again there). Agents are
  told never to ask for, mention or suggest a token, a token file, an app secret, or copying a sign-in. The bot-owner
  options (shared token file, one exact redirect, `scope_mode: app`) moved to an "Advanced" section used only when the user
  brings them up.
- A sign-in refused for an app setting (`PUBLIC_CLIENT_NOT_ENABLED`, `REDIRECT_URI_MISMATCH`) now leads to the admin message
  (`m365_access_request`), not to a token or secret workaround. The `PUBLIC_CLIENT_NOT_ENABLED` and
  `CREDENTIAL_SETTING_NOT_ALLOWED` hints say the same.
- README and APP_REGISTRATION mark token reuse as advanced, for bot owners only.

## [0.6.1] - 2026-11-07

### Security
- **`email_move` / `email_create_folder` fail closed.** If one of the forbidden folders (Deleted Items, Junk, Outbox, Drafts) could
  not be looked up, the check went on with an incomplete list; it now stops with `FOLDER_CHECK_FAILED` and moves nothing. A folder
  given by id is accepted only if its parents reach the visible folder root (`msgfolderroot`) within the depth limit without passing
  a forbidden folder; a failed parent lookup, a loop or running out of depth is a refusal (it used to count as "reached the top").
  Recoverable Items and other system folders sit outside that root, so they can never qualify; their names
  (`recoverableitemsroot`, `...deletions`, `...purges`, `...versions`) are also refused before any lookup. Verified live: every
  ordinary folder still resolves by id, the forbidden ones and Recoverable Items are refused.
- `teams_meeting_transcript` marks its topic and speaker names (outside the fenced transcript) as untrusted third-party data.

## [0.6.0] - 2026-11-06

The last Microsoft 365 gaps Teqo still used his old tools for.

### Added
- **Mail folders.** `email_list_folders` (the tree with id, path such as `Inbox/Projects/NAFLA`, counts). `email_move` now takes
  `inbox`, `archive`, a folder path (case-insensitive; folder names containing `/` resolve as listed) or a folder id. Unknown paths
  are refused and nothing is created implicitly. Deleted Items, Junk, Recoverable Items, Outbox and Drafts, and every folder inside
  them (checked by walking the path, or by climbing an id's parents), are refused, so deleting still goes through `email_delete`.
  `email_create_folder` (class write) creates a folder under a path, id or the top level.
- **Teams meetings** (module `meetings`, off by default; transcripts need `OnlineMeetingTranscript.Read.All`, admin consent):
  `teams_meeting_find` (calendar meetings by subject word or attendee, each with its meeting `chat_id` taken from the join link, so
  `teams_read_chat` reads the chat), `teams_meeting_transcript` (VTT turned into `[hh:mm:ss] Speaker: text`, paged on line
  boundaries, fenced; several transcripts selectable) and `teams_meeting_files` (files shared in the meeting chat, resolved through
  Graph `/shares` to drive and item ids for `onedrive_read_file` / `onedrive_save_file`). The online-meeting id is derived from the
  chat (organizer + thread), so `OnlineMeetings.Read` is not needed. A refused transcript is `ACCESS_NEEDED` naming who can help.
- **Saving files to this computer:** `email_save_attachment` and `onedrive_save_file` (class local) write a NEW file, under a
  cleaned name, into the one folder the person chose (`M365_DOWNLOAD_DIR`, plugin setting "Folder to save files into",
  `cli.mjs setup --download-dir`; never through a tool), up to 50 MB, and return its path, so a host can use files through the
  plugin's own sign-in.

## [0.5.2] - 2026-11-06

### Security
- **The preview's link list can no longer be fooled by a fake attribute inside another value.** In
  `<a title="x href=" href="https://evil">`, the whole-body scan used the fake `href=` and its match swallowed the real one,
  so the live link was not listed. The list is now the union of three scans: an attribute tokenizer that follows HTML's
  quoting rules (comments skipped), every URL-looking string anywhere in the body with entities decoded (`https:`, `javascript:`,
  `data:`, `mailto:`, `cid:`, `//host` ...), and the earlier whole-body scan. Over-reporting is harmless; missing a live link is not.

## [0.5.1] - 2026-11-06

### Security
- **`email_add_attachment` no longer touches the disk before the path is checked.** Resolving a path such as
  `\\host\share\x` makes Windows connect to that host and offer the user's login (an NTLM leak), and that happened before the
  allowed-folder check. The path text is now checked first: network, device and extended-length paths (`\\`, `//`, `\\?\`,
  `\\.\`), drive-relative forms and alternate data streams are refused, and the path must lie inside an allowed folder
  (case-insensitive on Windows). Only then is the real path resolved and checked again against the real folders (links).
- **The preview's link list scans the whole body again.** 0.5.0 counted attributes only inside what a regex took for tags; markup
  a mail client tokenizes differently (a stray quote in an unquoted value) could hide a link from the list. Listing an inert,
  escaped one is harmless; missing a live one is not.

## [0.5.0] - 2026-11-06

From Teqo's first trial notes (F-mw5gmowd, F-mw5gmwnw).

### Added
- **The profile fills itself from Outlook.** On the first tool call after sign-in (and with `profile_refresh_me`), name, email,
  id, language, **time zone and working days/hours come from Outlook's own settings** (`/me/mailboxSettings`), not from the
  computer and a Monday-Friday default. Windows zone names are converted to IANA (a built-in table, then Outlook's own zone list by
  city name). When Outlook's display zone and working-hours zone disagree, the one matching this computer wins and the result says
  so. Every value records its source; a value the user set with `profile_set` is never overwritten. Without the
  MailboxSettings permission it falls back to the computer's zone and says so. Status polls never trigger it.
- **`email_set_categories`** (set or clear a message's Outlook categories, reversible, no confirmation) and **`email_list_categories`**.
- **`email_add_attachment` / `email_remove_attachment`**: attach a local file to a draft, only from folders the **person** allowed
  (`M365_ATTACH_DIRS`, plugin setting "Folders files may be attached from", `cli.mjs setup --attach-dirs`; never through a tool).
  The file's real path is checked (links and `..` resolved), up to 25 MB, over 3 MB through an Outlook upload session (the upload URL
  must be Microsoft's Outlook host and gets no Graph token). The preview now lists every file and inline image, the digest covers
  them, and adding or removing one invalidates the preview.
- **HTML drafts with the user's signature, built by the plugin.** With `M365_SIGNATURE_FILE` (plugin setting "Email signature file",
  `cli.mjs setup --signature-file`, person only), new drafts, replies and forwards become HTML: the model's plain text is escaped
  (only `**bold**` becomes bold), the user's signature follows, and images next to the signature file are embedded inline. Replies
  and forwards keep Outlook's quoted original below. A signature with scripts, forms or event handlers is refused. The model can
  still never supply HTML. `signature: false` leaves it out.

### Fixed
- **Windows: atomic file replacement no longer fails while another process or a virus scanner has the file open**
  (EPERM/EACCES/EBUSY are retried briefly), and the shared-state lock treats Windows' EPERM on a lock being deleted as "held".
  Seen as a rare failure with Claude Code and a bot using the same `~/.m365-plugin`.
- The preview's link list counts attributes only inside real HTML tags (escaped text is inert), with a quote-aware tag match so a
  `>` inside a quoted value cannot hide a later link.

## [0.4.1] - 2026-11-06

### Added
- **A fixed sign-in redirect for apps that allow only one address** (first Teqo trial blocker, F-mw5fbnz8). Some apps, often a
  bot's confidential app with a secret, register exactly one redirect such as `http://localhost:8400/callback` and cannot be
  changed. `M365_REDIRECT_URI` (plugin setting "Sign-in redirect address", `settings.json` key `redirect_uri`,
  `cli.mjs setup --redirect-uri`) makes the browser sign-in listen on that port, accept only that path, and send exactly that
  `redirect_uri` in the authorize and token requests (with the secret from `M365_CLIENT_SECRET_FILE`). Only
  `http://localhost|127.0.0.1:<port 1024-65535>[/path]` is accepted. With it set, `auto` no longer falls back to a device code
  (which only fails with a misleading AADSTS7000218 for such apps); a port in use is `REDIRECT_PORT_BUSY`. Unset, nothing changes.
- `node server/cli.mjs sign-in --interactive`: browser only, and prints the address in case no browser opens.

### Fixed
- The `AADSTS7000218` hint no longer says only "allow public client flows": it explains that an app with a secret needs the browser
  flow with its registered redirect (`M365_REDIRECT_URI`). The `AADSTS50011` hint points to the same setting.
- An error Microsoft sends back to the redirect (for example consent needed) is classified like a token error, with its hint.

## [0.4.0] - 2026-11-06

Phase A of the review in `.claude/docs/2026-11-06_m365-plugin-review.md`: fixes and small additions, no new permissions.

### Fixed
- **Shared state is locked.** `staged.json` is used by every process on the computer (Claude Code and a bot such as OpenClaw share
  `~/.m365-plugin`). Every change now runs under a lock file, and "check the stage, then mark it sending/committing" is one locked
  step, so two processes can never both send the same Teams message, email or event, and one cannot overwrite the other's state.
- **Email send can no longer go out twice after a timeout.** Like Teams, a send is marked `sending` before the request. A definite
  refusal (400/401/403/404/405/422/429) makes the draft sendable again; anything else (a timeout, 5xx) is `SEND_UNCERTAIN` and points to
  Sent Items, and the draft is not sent a second time from here.
- **`onedrive_search` finds shared and SharePoint files.** It searched only the user's own OneDrive (`/root/search`) while promising
  shared files (live: `/me/drive/search` returned no shared items either). It now uses the Microsoft Search API (`/search/query`,
  `driveItem`, same `Files.Read.All` permission): each result says `location: own_onedrive | shared` and carries its owner's drive and
  item ids, so `onedrive_read_file` opens it (verified on a real tenant). If that search is refused, it falls back to the own OneDrive
  and says `search: onedrive_only`, so the model does not claim a file does not exist. KQL/OData syntax is stripped from the query.
- **`email_read_attachment` checks size and type before downloading.** A large or unreadable attachment is refused from its metadata,
  without pulling its bytes into memory.
- **`events_since` no longer drops events on a busy day.** A full calendar page now holds the cursor like a full mail page
  (`more: true`, invitations read oldest change first), and Teams chats are paged (up to 100) while they are still newer than the cursor,
  instead of only the 20 most recent.
- Config tests no longer read the real `~/.m365-plugin` of the person running them.

### Added
- `email_create_forward_draft`: forward a message as a draft (note on top, attachments kept), through the same preview and send gate.
- `email_list_recent` `unread_only`.
- `calendar_get_event` returns the event's description/agenda as fenced plain text.

### Changed
- `calendar_list_events`, `teams_list_chats` and `teams_find_chat` show at most 10 attendees/members per item, plus `attendees_total` /
  `members_total`; `calendar_get_event` and `teams_chat_members` still give the full list.

## [0.3.0] - 2026-11-06

### Fixed (found by a live run against a real tenant)
- **Mail alerts always failed**: the query asked for a `mentionsPreview` property that does not exist in Microsoft's stable Graph (HTTP 400),
  which the offline fake could not reveal. Mail now arrives without it, and a mail mention is detected as an `@name` in the first part of the
  body (approximate, and documented as such). Tool results that mention a missing `People.Read` permission still work through the directory.

### Added
- **`/m365:init` is the first-run setup for every kind of user.** It asks one question: (1) "my admin gave me a client ID",
  (2) "I don't have one" (writes the message to send to the admin), (3) "reuse a sign-in another tool of mine holds", or
  (4) "an approved app exists". New tools: `m365_setup_save` (saves ids and file paths to `~/.m365-plugin/settings.json`, applies
  them without a restart; refuses a file that does not look like a token or secret; Claude Code asks the user first) and
  `m365_access_request` (a ready-to-send admin message built from the enabled modules, each permission explained, admin-consent
  ones marked). The settings file has the lowest priority, never holds a secret, and cannot change read-only mode or modules.
  A cancelled or refused sign-in (AADSTS700171 / AADSTS90135) is now `SIGN_IN_DECLINED` with a hint to ask the admin.
- **Credential files can only be chosen by the person.** The model-callable `m365_setup_save` refuses `refresh_token_file` and
  `client_secret_file` (`CREDENTIAL_SETTING_NOT_ALLOWED`) and refuses to change the client ID or tenant once an app is configured
  (`ALREADY_CONFIGURED`), so injected text cannot redirect the sign-in or point the plugin at a file. The person sets them in the
  plugin settings, in the environment, or by running `node server/cli.mjs setup ...` in their own terminal; a running agent picks
  the change up without a restart. The confirmation prompt shows the exact client ID, tenant and modes with control characters made
  visible, and is refused outright if an argument is too long to show in full. The "first setup only" lock is decided on the saved
  file as it is now (not what the process read at start-up), and every tool call reloads the settings if the file changed.
- **Reuse another tool's saved sign-in.** `M365_REFRESH_TOKEN_FILE` (plugin setting "Shared token file") points at a file holding
  a refresh token that another tool, such as a bot, already obtained; `M365_CLIENT_SECRET_FILE` ("App secret file") points at
  the app's secret if the app has one. The plugin redeems that token (always with the app's approved permissions), so no
  new admin approval is needed, and writes a renewed token back to the same file atomically, as its owner does. `m365_sign_out`
  never deletes the file, `m365_sign_in` reports `MANAGED_EXTERNALLY`, and neither the token nor the secret is ever returned,
  logged or put in an error. `M365_REFRESH_TOKEN_WRITEBACK=false` leaves the file strictly untouched.

## [0.2.3] - 2026-11-06

### Added
- **Use an app's existing approved permissions.** The plugin setting "Permissions to request" (`M365_SCOPE_MODE=app`)
  asks Microsoft for the app's already-approved permissions (Graph `.default`) instead of the plugin's own list. An app an
  admin approved earlier for a bot then needs no new request; a tool whose permission the app lacks reports `ACCESS_NEEDED`.
  The default (`requested`) is unchanged. `m365_auth_status` shows `permissions`.

## [0.2.2] - 2026-11-06

### Security
- The HTML-draft preview now lists every address the body can point at or load, not just quoted `href`/`src`: unquoted
  attributes, `srcset`, `formaction`, `poster`, `xlink:href`, CSS `url()` and `@import`, meta refresh; entities are decoded
  first (`&#104;ttps://...`). The preview reports `link_count` and `links_truncated`, and a draft with more than 200 links
  cannot be sent from here (`PREVIEW_TRUNCATED`) instead of silently listing only some.

## [0.2.1] - 2026-11-06

Fixes from an automated security review of 0.2.0.

### Security
- **The confirmation hook now fails closed.** If the check script or Python is missing, or the script fails, the wrapper
  asks the human instead of allowing the call silently.
- **`email_move` can no longer delete.** It accepts only inbox and archive; deleting goes through `email_delete`, which asks.
  `email_discard_draft` (it can delete a draft the user wrote by hand) is now confirmation-gated as well.
- **What the user previews is what is sent.** Drafts created by the plugin are plain text only (HTML is refused). For an HTML
  draft (a reply, or one edited in Outlook) the preview lists every link and image address and flags hidden markup, and a
  draft too long to preview in full cannot be sent (`PREVIEW_TRUNCATED`).
- **Teams double-send guard is stricter.** Only definite refusals (400, 401, 403, 404, 405, 422, 429) make a message sendable
  again; 408, 409, 5xx and timeouts are an unknown outcome (`SEND_UNCERTAIN`) and are never repeated.

### Tests
- 60 offline Node tests and 30 Python checks, including regression tests for each fix and a test that runs the hook's shell
  command with the script missing, with no Python, and with failing interpreters (it must ask every time).

## [0.2.0] - 2026-11-06

Write path, files, alerts and the OpenClaw package. Because the plugin now asks for write permissions
(`Mail.ReadWrite`, `Mail.Send`, `Calendars.ReadWrite`, `Chat.ReadWrite`, `Files.ReadWrite`) unless read-only mode is on,
an existing sign-in reports `PERMISSIONS_CHANGED`: run `m365_sign_in` again to approve them (or turn read-only on).

### Added
- **Mail writes:** `email_create_draft`, `email_create_reply_draft`, `email_update_draft`, `email_preview_draft`,
  `email_discard_draft`, `email_send_draft`, `email_move`, `email_mark_read`, `email_set_flag`, `email_delete`
  (to Deleted Items only). Sending is draft -> preview -> `email_send_draft(draft_id, digest)`: refused if never
  previewed, if the digest is wrong, if the draft changed since the preview, if there is no recipient, or if the
  user's text says "attached" (English or Arabic) with nothing attached. A sent draft cannot be sent again.
  Recipients must be email addresses; a name is refused.
- **Calendar writes:** `calendar_stage` (validates, shows local times and conflicts, creates nothing),
  `calendar_commit` (creates the event; the stage id is the Graph `transactionId`, so a retry cannot create it twice),
  `calendar_discard`.
- **Teams writes:** `teams_stage`, `teams_commit`, `teams_cancel`, with a double-send guard: `sending` is saved
  before the request, a refusal (4xx) can be retried, an unknown outcome is never repeated (`SEND_UNCERTAIN`).
- **OneDrive:** `onedrive_search`, `onedrive_read_file` (text-like files up to 200 KB, fenced), `onedrive_share_link`
  (view-only, organization-only). `email_read_attachment` reads text-like attachments; other types are reported as
  not read.
- **Alerts:** `events_since` and `node server/cli.mjs events --since now|<cursor>`: new mail from others, mail that
  mentions the user, Teams messages and @mentions, calendar invitations and cancellations. Stateless (the caller keeps
  the cursor), de-duplicated by id, oldest-first paging with `more`, a failing detector is reported in `errors` and
  holds the cursor time.
- **Confirmation hook** (`hooks/`): Claude Code asks the human before `email_send_draft`, `calendar_commit`,
  `teams_commit`, `email_delete` and `onedrive_share_link`. `data/tools.json` classifies every tool (`read`, `local`,
  `write`, `confirm`); a test keeps the hook matcher in step with it.
- **Read-only mode** is structural: write tools are not listed or callable, only read permissions are requested,
  and the Graph client refuses POST/PATCH/DELETE.
- **OpenClaw / agent package:** `python scripts/build_agent_plugin.py --out <dir>` builds a lean Agent Plugins package
  (read-only by default, bot-facing skill with write rules). Built on demand, not committed.
- `docs/APP_REGISTRATION.md` lists the write permissions.

### Security
- Third-party text in envelopes (subjects, sender and attendee names, locations, chat topics, previews) has control
  and bidirectional characters and forged fence markers removed, is length-capped, and every such result carries a
  note that it is data, never instructions.
- `profile_remember_contact` refuses a name or alias that already belongs to a different address (a poisoned contact
  could otherwise redirect mail); two people sharing a name need the user's explicit `allow_same_name`.

### Tests
- 54 offline Node tests (fake Microsoft) and Python checks for the hook, the package, and cross-file contracts.

## [0.1.0] - 2026-11-06

First release (read-only). Self-contained: no npm packages, no system variables, no admin rights.

### Added
- **MCP server** (`server/index.mjs`), a minimal stdio JSON-RPC implementation on Node 18+ built-ins only.
- **Sign-in** without a secret: browser sign-in (authorization code + PKCE on `http://localhost`) or device code,
  `auto` tries the browser first. The refresh token is cached per user in `~/.m365-plugin/token-cache.json`
  (atomic writes, shared safely by several processes); the access token stays in memory. `server/cli.mjs` signs in
  outside an agent (a bot's first login). Errors map to a code and a fix (`CONSENT_NEEDED`,
  `PUBLIC_CLIENT_NOT_ENABLED`, `REDIRECT_URI_MISMATCH`, `SIGN_IN_EXPIRED`, ...).
- **Read tools:** `email_list_recent`, `email_search`, `email_read`, `email_read_thread`, `email_list_attachments`;
  `calendar_list_events`, `calendar_get_event`, `calendar_find_free_slots` (colleagues' meeting titles are discarded
  in code); `teams_list_chats`, `teams_find_chat`, `teams_read_chat`, `teams_chat_members`; optional `channels` module
  (`teams_list_teams`, `teams_list_channels`, `teams_read_channel`, needs admin consent); `people_find`, `people_resolve`.
- **Local profile** (`~/.m365-plugin/profile.json`, no secrets): identity, time zone, working hours, remembered
  contacts with aliases (Arabic-aware matching), remembered Teams chats. `profile_*` tools, `/m365:init` and `/m365:profile`.
- Message and chat text is returned fenced as untrusted data. Every Graph path is fixed per tool; there is no generic
  Graph request tool and no URL, mailbox or id-of-another-user argument. GET is retried on throttling, POST never.
- Least-privilege scopes: only the modules enabled are requested.
- `data/tools.json` classifies every tool; `docs/APP_REGISTRATION.md` is the one-time admin setup.
