---
name: init
description: "Set up a project for this plugin after /iris-dev:bootstrap connected it to IRIS: write the interop block of CLAUDE.md (where the classes go, how a change reaches IRIS, the test package, the IRIS instances) and the skill-listing settings. Use when the iris-dev bootstrap hands over to it, or when asked to set up or refresh a project for the interop skills. Triggers EN: init interop, set up this project for interop, refresh the interop setup. Triggers ES: preparar el proyecto para interoperabilidad, configurar el proyecto interop."
---

# Init the interop skills in a project

The connection, the source directories, source control and the MCP server are iris-dev's, set up by
`/iris-dev:bootstrap`. This skill adds what is specific to interoperability productions. **It
commits nothing**: the user reviews the result with `git diff`.

```bash
S="${CLAUDE_PLUGIN_ROOT}/skills/init/scripts/init.sh"
```

## 1. Look

Run `"$S" detect` and read the JSON. It changes nothing.

- `ready` is `false`: iris-dev has not set the project up. Stop, run `/iris-dev:bootstrap` with the
  interop pack, and come back.
- `packs` lacks `interop`: say so. `/iris-dev:bootstrap` again with the interop pack gives the MCP
  server the production tools.
- `notes`: read each one to the user. They name settings left from 1.x that now disagree with
  iris-dev's file.

## 2. Write

Run `"$S" write`. It writes:

- the `iris-interop-skills` block of `CLAUDE.md`, replaced when this runs again. Project notes go
  outside it.
- `skillListingBudgetFraction` and `skillListingMaxDescChars` in `.claude/settings.json`, only when
  the project does not set them. Without them Claude Code can drop the longest skill descriptions,
  and those skills stop loading by themselves.

## 3. Hand over

Run `git status` and `git diff --stat`. Tell the user what was written and that nothing is
committed. The settings apply from the next session.
To build the first component, load `iris-interop-skills:interop`.
