# Profile Loader & Project Context

## Profile Location

The profile is `${CLAUDE_PLUGIN_DATA}/profile.md`: the plugin's data directory, which
survives plugin updates and is deleted when the plugin is uninstalled.

Profiles written before v8.0.0 live at `~/.claude/devops.md`. Read that legacy file when
`${CLAUDE_PLUGIN_DATA}/profile.md` does not exist (the hooks do the same). `/init profile`
and `/init profile --refresh` always write the new location; after a refresh moves the
profile, tell the user the legacy file can be deleted. Never write the legacy path.

The profile holds personal data about the user and their teammates (display names, e-mail
addresses, identity GUIDs). It stays on this machine and is never committed or posted.

## Profile Loading (Every Session)

At session start or first DevOps operation:

```
1. Read the profile (location above)
2. If found:
   a. Parse YAML frontmatter
   b. Build lookup tables:
      - currentUser = identity (name, email, guid)
      - teamByAlias = Map(alias -> {name, email, guid, role})
        Include "me"/"myself" -> current user
      - teamByEmail = Map(email -> {name, guid, role})
      - projectsByName = Map(name -> {role, team, repos})
      - statePerms = from profile statePermissions section (custom presets only)
   c. Resolve the process preset: profile `process` -> ${CLAUDE_PLUGIN_ROOT}/data/state_machine.json
      `processPresets[process]`. Missing or unknown -> generic rules (no role or
      naming rules) and suggest `/init profile` to detect the process.
      Profile `roleRules` / `taskNaming` (inline JSON or `off`) replace the preset's.
   d. Set defaultProject from profile
   e. Set taskPrefix from preferences
   f. Log: "Profile loaded: {displayName} ({role}, {process}) -- {defaultProject}"
3. If NOT found:
   a. Show: "No DevOps profile found. Run /init profile for faster operations."
   b. Fall back to API-based resolution
   c. Continue (graceful degradation)
```

## Profile-Aware Shortcuts

| User Says | Without Profile | With Profile |
|-----------|----------------|--------------|
| "assign to me" | API call | Instant: use `identity.guid` |
| "@teammate" | API call | Cache lookup -> instant if found |
| /create "Fix bug" | No prefix | Use `preferences.taskPrefix`; required only if the preset/profile defines `taskNaming` |
| State change | Generic reminder | Validate against `processPresets[process]` states/transitions |
| (session start) | Auto-detect project | Use `defaultProject` |

## Cache-First Resolution

For any operation needing a user identity:

1. "me"/"myself"/"I" -> return currentUser from profile
2. Check teamByAlias -> if found, return cached {name, email, guid}
3. Check teamByEmail -> if found, return cached
4. Fall back to API: `core_get_identity_ids({ searchFilter: name })`
5. If API fails -> ask user for clarification

---

## Project Context Management

### Core Rule: User should never have to repeat project name

**Context persists** throughout the conversation session.

### Context Rules

| Action | Behavior |
|--------|----------|
| "switch to PROJECT" | Changes default permanently for session |
| "tasks in PROJECT" | One-time override, default unchanged |
| "all my tasks across all projects" | Query all, default unchanged |
| No context set + no project specified | Auto-detect most active project and tell the user which one |

### Initial Context Setup

If no context and no project specified:
1. Check profile `defaultProject` -> use it
2. If no profile -> query `core_list_projects`, check `wit_my_work_items` per project
3. Pick most active and tell the user: "I'll use {project} as default. Say 'switch to [project]' to change."

### Switch Triggers

"switch to", "use", "change project to", "set project", "work on" -> permanent context change.
