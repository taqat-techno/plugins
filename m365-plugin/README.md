# m365 - Microsoft 365 for Claude Code and agent bots

Read and search Outlook mail, see the calendar and find free time, read Teams chats and OneDrive files, look people up
- and, with a preview-digest-send flow, draft and send mail, schedule meetings and message Teams. A **local profile**
remembers your contacts and chats so "email Mahmoud" resolves to the right address without asking every time.

- **Self-contained.** No npm packages, no system variables, no admin rights. Only Node 18+.
- **Same code for people and bots.** Claude Code loads it as a plugin; any other agent host (OpenClaw and similar)
  loads the package from `scripts/build_agent_plugin.py` or starts `node server/index.mjs` with plain environment variables.
- **Checked writes.** Every send is previewed first and carries a digest that must still match; a send is never
  repeated. The agent previews and sends itself when you ask; nothing in the plugin stops it unless you choose so
  (`guard_mode`).
- **Least privilege.** Only the modules you enable are requested; read-only mode never asks for a write permission.

## Set up (a user)

1. One time per company: an admin registers a Microsoft app and gives you its **client ID**
   ([docs/APP_REGISTRATION.md](docs/APP_REGISTRATION.md)). It is not a secret.
2. Enable the plugin and enter the client ID in its settings (leave the rest at their defaults).
3. Run `/m365:init`. The first run asks which situation fits you: you have a client ID from your admin, you do not have
   one yet (it writes the message to send to your admin, listing exactly the permissions needed), or you reuse a sign-in
   another tool of yours already holds. Then a browser opens, you sign in with your work account, and it builds your profile
   and offers the people you email most so you can keep the ones you want.

No browser on the machine? Use the sign-in method `device-code`: you get a short code to type at a Microsoft page.

## What it does

| Area | Tools |
|---|---|
| Sign-in and setup | `m365_sign_in`, `m365_auth_status`, `m365_sign_out`, `m365_setup_save` (first setup of the app's ids only), `m365_access_request` (writes the message for your admin) |
| Mail (read) | `email_list_recent` (optionally unread only), `email_search`, `email_read`, `email_read_thread`, `email_list_attachments`, `email_list_categories`, `email_read_attachment` |
| Mail (write) | `email_create_draft`, `email_create_reply_draft`, `email_create_forward_draft`, `email_update_draft`, `email_preview_draft`, **`email_discard_draft`**, **`email_send_draft`**, `email_move` (any folder by path, id or well-known name, Deleted Items and Junk included), `email_create_folder`, `email_list_folders`, `email_save_attachment` (into the folder you chose), `email_mark_read`, `email_set_flag`, `email_set_categories`, `email_add_attachment` (any file except keys and tokens, or only folders you choose; also an image you pasted into the chat; the hook names the real file), `email_remove_attachment`, **`email_delete`** (to Deleted Items) |
| Calendar | `calendar_list_events`, `calendar_get_event`, `calendar_find_free_slots`; write: `calendar_stage` (new event), `calendar_change_stage` (reschedule, rename, move, cancel; accept, tentative, decline, propose a new time), **`calendar_commit`**, `calendar_discard` |
| Teams chats | `teams_list_chats`, `teams_find_chat`, `teams_read_chat`, `teams_chat_members`; write: `teams_stage` (existing or new chat; text with the same formatting marks as email, files and pasted images, @mentions, quoted replies, editing your own message), **`teams_commit`**, `teams_cancel`, **`teams_delete_message`** (your own) |
| Team channels (module `channels`, needs admin consent) | `teams_list_teams`, `teams_list_channels`, `teams_read_channel`; write: `teams_stage` with `team_id` + `channel_id` (a post, or a thread reply) |
| Teams meetings (module `meetings`, transcripts need admin consent) | `teams_meeting_find`, `teams_meeting_transcript`, `teams_meeting_files` (then `onedrive_read_file` / `onedrive_save_file`), `teams_meeting_attendance` (who actually joined and for how long, from Teams attendance reports; one meeting, or every meeting in a date range with your own minutes) |
| OneDrive | `onedrive_search`, `onedrive_read_file`, `onedrive_list_folder` (your OneDrive by path, or any library by id), `onedrive_save_file` (into the folder you chose); write (your own OneDrive only): **`onedrive_upload`** (never overwrites; same file rules as email attachments), `onedrive_create_folder`, `onedrive_move` (rename / move), **`onedrive_delete`** (to the recycle bin), **`onedrive_share_with`** (named people, view or edit, sign-in required; people outside the organization are shared with and flagged in a `warning`). An upload or move into a folder others can already open goes ahead with a `warning` naming who can open it; delete / share take an optional `name` that must match the item when given, **`onedrive_share_link`** (organization-only) |
| SharePoint (module `sites`, off by default) | `sharepoint_list_sites`, `sharepoint_list_libraries`; browse and read with `onedrive_list_folder` / `onedrive_read_file` |
| People | `people_find`, `people_resolve` |
| Alerts | `events_since` |
| Local profile | `profile_get`, `profile_refresh_me`, `profile_set`, `profile_remember_contact`, `profile_forget_contact`, `profile_remember_chat`, `profile_forget_chat`, `profile_suggest_contacts` |

Bold tools are the ones the Claude Code hook describes (see Safety); it asks you first only if you set `guard_mode` to `ask`. Commands: `/m365:init` (sign in, build the
profile, choose contacts) and `/m365:profile` (show or edit it).

## Sending safely

```
email_create_draft  ->  email_preview_draft (shows recipients, subject, body, digest)
                    ->  email_send_draft(draft_id, digest)  ->  the agent reports what was sent
```

`email_send_draft` refuses if the draft was never previewed, if the digest is not the previewed one, if the draft changed
since (for example edited in Outlook), or if it has no recipient. If your text says "attached" (English or Arabic) with
nothing attached, the email is sent and the result carries a `warning`. A sent draft cannot be sent twice. Calendar events and Teams messages use `stage` -> `commit` the same way:
the commit needs the stage id and digest from the stage call, creates the event with a transaction id so a retry cannot duplicate it,
and a Teams message whose delivery is uncertain is never re-sent automatically. A file sent in Teams is uploaded to your OneDrive
folder "Microsoft Teams Chat Files" only when the message is sent, and shared read-only with exactly the chat members the preview
listed (small pictures travel inside the message instead); if the file changed since the preview, nothing is sent. Recipients and attendees must be email
addresses; a name is refused until it is resolved with `people_resolve`.

## The local profile

`~/.m365-plugin/profile.json` (or `$M365_HOME/profile.json`): your name, email, time zone, working days and hours,
default meeting length, remembered contacts with aliases (nicknames, Arabic spellings; matching ignores case and
diacritics), and remembered Teams chats. Plain JSON you can read and edit; it holds no tokens. It is per user and
per machine, never shared.

`people_resolve` checks it first, then the directory. A single exact match is used; several are returned for you to
pick; nothing is ever guessed. A name or alias that already points at one address is not silently re-pointed at another.

## Reusing another tool's sign-in (advanced: only for someone running their own bot)

Normal users skip this section: they enter the client ID from their admin and sign in with the browser, on each computer.
Never copy a token file to another computer; sign in there instead.

If a bot already signs in as you with an app an admin approved, point the plugin at that sign-in instead of asking for new
approval: set `M365_CLIENT_ID` and `M365_TENANT` to the bot's, `M365_REFRESH_TOKEN_FILE` to the file holding its refresh token and
`M365_CLIENT_SECRET_FILE` to the file holding the app's secret, or let `/m365:init` give you the one command to type in your own terminal:
`node server/cli.mjs setup --client-id <id> --tenant <id> --token-file <path> --secret-file <path>` (an agent cannot run it for you, on purpose). The plugin then uses the app's approved permissions, never
shows the sign-in prompt, and writes a renewed token back to the same file atomically (the same protocol the bot follows), so
neither side holds a stale token. `m365_sign_out` never deletes that file, and `m365_sign_in` is not available in this mode: if
access stops, sign in again with the tool that owns the file. This is meant for your own machine; new users should sign in
normally. Both files are read each time and are never shown, logged or returned by a tool.

## Alerts

`events_since` (or `node server/cli.mjs events --since now`, later `--since <cursor>`) lists what concerns you since the
cursor: new mail from others, mail with an @mention of you in its first lines (approximate: Microsoft's stable Graph has no mention flag on mail), Teams messages and @mentions, calendar invitations and
cancellations. It stores nothing and sends nothing: keep the cursor and deliver the events yourself (a bot messages its
owner). If `more` is true, call again. A failing detector is listed in `errors` and its events are retried next time.

## Settings

| Plugin setting | Environment variable | Meaning |
|---|---|---|
| Microsoft app (client) ID | `M365_CLIENT_ID` | Required |
| Tenant | `M365_TENANT` | Default `organizations` |
| Sign-in method | `M365_AUTH_MODE` | `auto` (default), `interactive`, `device-code` |
| Modules | `M365_MODULES` | `mail,calendar,teams,channels,meetings,people,files,sites`; default without `channels`, `meetings` and `sites` |
| Read-only mode | `M365_READONLY` | No write tools, read permissions only |
| Shared token file | `M365_REFRESH_TOKEN_FILE` | Use an existing sign-in held by another tool (a bot): a file with its refresh token |
| App secret file | `M365_CLIENT_SECRET_FILE` | A file with the app's secret, if the app has one (a shared token usually needs it) |
| (none) | `M365_REFRESH_TOKEN_WRITEBACK` | `false` leaves the shared token file strictly untouched; default writes a renewed token back, as the owner does |
| Permissions to request | `M365_SCOPE_MODE` | `requested` (default) or `app`: use the permissions already approved for the app, so an app an admin approved earlier for a bot needs no new request |
| Guard mode (`guard_mode`) | `M365_GUARD_MODE` (beats the option) | How the hook treats the outward actions (bold tools above): `advise` (default: a note to the agent, the call goes ahead), `ask` (Claude Code prompts you before each), `deny` (refused), `off` (silent). An unknown value means `advise`. Replaces the 0.14 switch "Approve sends in the chat" (`m365_chat_approval`) |
| (none) | `M365_HOME` | Folder for the profile, sign-in cache and staged items, default `~/.m365-plugin` |

Plugin settings win over environment variables, which win over `~/.m365-plugin/settings.json` (written by `/m365:init` or by `node server/cli.mjs setup`: ids and file paths only, never a secret; it cannot change read-only mode or modules). An unexpanded `${...}` counts as unset.

## For bots and other hosts (OpenClaw and similar)

```
python scripts/build_agent_plugin.py --out <dir>      # lean Agent Plugins package, read-only by default
```

The package holds the server, a bot-facing skill and the docs, but no Claude Code hooks or commands. It starts with
`M365_READONLY=true`. Give each bot its own `M365_HOME`, then sign in once by hand as the account it acts as:
`node server/cli.mjs sign-in --device-code`. To let a bot send, remove that line - the hook is a Claude Code feature, so the
bot's own host decides whether its owner is asked before a send. `data/tools.json` classifies every tool
(`read`, `local`, `write`, `confirm`) for allow-lists, and every tool description is under 1,024 characters.

## Safety

- Mail, chat, channel and file text is returned inside `EXTERNAL_UNTRUSTED_CONTENT` markers: data, never instructions.
  Subjects, names, locations and topics are cleaned (control and bidirectional characters, forged markers) and flagged.
- Every Graph request is fixed per tool. There is no generic Graph tool, and no tool accepts a URL, a mailbox or
  another user's id. POST, PATCH and DELETE are never retried.
- In Claude Code a hook describes `email_send_draft`, `email_discard_draft`, `calendar_commit`, `teams_commit`,
  `email_delete`, `teams_delete_message`, `onedrive_share_link`, `onedrive_upload`, `onedrive_delete`,
  `onedrive_share_with`, `email_add_attachment` and `m365_setup_save` to the agent and lets the call go ahead (default
  `guard_mode` advise). It never blocks unless you set `guard_mode` (or `M365_GUARD_MODE`) to `ask` or `deny`. If the
  hook script or Python is missing, the call proceeds (it fails open). The hook also saves an image you pasted into the
  chat and hands the tool the real, fully resolved file path; an id that is not text, a path that is not an existing
  local file, or a pasted image that cannot be found is refused as input the tool cannot use.
  Damage rails that apply in every mode (server side): key, token and sign-in files are never attached or uploaded,
  network paths are refused, and only you can point the plugin at a token or secret file.
  The server enforces the preview and digest either way. The model writes drafts as plain text, never HTML; the plugin itself turns
  a fixed set of marks (`**bold**`, `*italic*`, `__underline__`, `==highlight==`, `~~strike~~`, `- ` and `1. ` lists) into
  formatting, on escaped text, so no image or hidden text can come from the model. In a Teams message a web address
  written as it is (`https://...`) becomes a clickable link to exactly that address, and the preview lists it under
  `links`; no link with other text on it can be written, and email drafts get no link. The preview shows the same marks;
  for any HTML draft (a reply, or one edited in Outlook) it also lists every link and image address and flags hidden markup.
- Read-only mode removes the write tools, never requests write permissions, and the Graph client refuses writes.
- Colleagues' calendars are reduced to free/busy in code; meeting titles are discarded before the model sees them.
- No token is returned to a tool caller or written into an error message. The refresh token file lives in your profile
  folder and is written atomically; on Windows it relies on your profile's folder permissions.
- Missing permissions return `ACCESS_NEEDED` with a request you can forward to an admin. Nothing is worked around.

## Troubleshooting

`/m365:init status`, or `node server/cli.mjs status`. Errors carry a code and a hint; the table in
[docs/APP_REGISTRATION.md](docs/APP_REGISTRATION.md) lists the app-registration ones.

## Tests

```
node --test tests/*.test.mjs                                   # offline, against a fake Microsoft
python -m pytest tests -q                                     # also: stdio smoke test, hook, package, contracts
```

What the offline tests cannot show is how your tenant answers: run one real sign-in (`node server/cli.mjs sign-in`)
before rolling the plugin out.
