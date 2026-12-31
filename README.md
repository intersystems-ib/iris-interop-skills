# iris-interop-skills

A set of **22 Claude Code skills** for building **InterSystems IRIS For Health
Interoperability** productions — and a bank of worked examples and best practices
distilled from real-world integration projects.

These skills steer Claude when you design messages, wire Business Services /
Processes / Operations, write BPL and DTL transformations, author custom HL7 v2
schemas, build SOAP/REST/FHIR/DICOM endpoints, configure alerting and security,
and manage the production lifecycle — with a TDD-first workflow throughout.

> Originally built for the *"From Prompt to Production"* IRIS interoperability
> workshop. Published standalone so you can keep using the skills after the course.

## Quick start

```text
/plugin marketplace add intersystems-ib/iris-dev
/plugin install iris-interop-skills@intersystems-ib
```

This installs two plugins: this one, and **iris-dev**, which brings the IRIS MCP server
(`iris-interop-dev`, a pinned version it downloads itself) and connects a project to an IRIS
instance. Start a new session in your project and run:

```text
/iris-dev:bootstrap
```

Choose the **interop** pack. It asks which IRIS to use (a local Docker one, or an existing
development instance) and where source control lives, writes the project's configuration, and hands
over to `/iris-interop-skills:init`. Nothing is committed: review it with `git diff`.

## Requirements

- **Claude Code** 2.1.319 or later, so that an update also installs a newly added dependency. On an
  older version, install `iris-dev` yourself.
- An IRIS For Health (or IRIS + Interoperability) development instance, or Docker to run one.
- A Python interpreter on `PATH` for the hooks.

Using Codex, OpenCode or another agent? They load the skills but not the plugin's hooks, nor
iris-dev: see [*Without iris-dev*](#without-iris-dev).

## Upgrading from 1.x

- **The MCP server now comes with iris-dev.** After the update, run `/iris-dev:bootstrap` once per
  project. It finds an `iris-interop-dev` or `iris-agentic-dev` server you registered yourself,
  offers its connection, and tells you how to keep only one: with two, Claude sees every tool twice.
  Until you run it, your own server keeps working and iris-dev's only answers that it is waiting.
- **The marketplace `intersystems-ib/iris-interop-skills` keeps working**, and installs iris-dev too.
  Use one marketplace or the other, not both.
- **`IRIS_INTEROP_SCM` and `.claude/iis-scm` keep working**, with the values `files` and `ccr`. When
  the project has a `.claude/iris-dev.json`, that file decides instead.

## Install

1. **Install the plugin** as in *Quick start*. It ships the **22 skills**, the eleven **hooks**
   (a SessionStart conventions bootstrap, a UserPromptSubmit topic router, two PreToolUse gates that
   can block non-conformant calls, six PostToolUse guards, and a blocking Stop gate — auto-enabled;
   see *Hooks* below), and
   the four **agents** (`interop-builder`, `deploy-smoke-test`, `introspect-dont-guess`,
   `conformance-reviewer` — auto-registered; see *Agents* below).

   **Installed from inside a running session?** The skills, hooks and agents are not live until the
   plugin is loaded. If a call fails with `Unknown skill: iris-interop-skills:interop`, run
   `/reload-plugins` (or restart `claude`), then check `/plugin` shows it enabled. Until then the model
   can still read a cached `SKILL.md`, but **no hook runs** — no gate, no bootstrap (#451).

2. **Required — raise the skill-listing budget.** `/iris-interop-skills:init` does this for the project;
   to do it by hand: Claude Code reserves ~1% of context for each skill's
   name + description; with a full skill set the two longest descriptions (the `interop` router and `tdd`)
   can be evicted and **stop auto-triggering**. Add these two keys to your **own** settings —
   `~/.claude/settings.json` (user) or `.claude/settings.json` (project):

   ```json
   {
     "skillListingBudgetFraction": 0.03,
     "skillListingMaxDescChars": 2048
   }
   ```

   This is a **user setting** — a plugin can't set it for you (see *Skill-listing budget* below).

3. **Work.** **Start at the `interop` router skill** — it routes to the right sibling skill and enforces
   messages-first (design the message class before BS/BP/BO). Or hand a whole component to the
   **`interop-builder`** agent and a wired production to **`deploy-smoke-test`**.

Prefer not to install as a plugin? Clone the repo and open it as a project — Claude discovers the skills
under `skills/`, the agents under `agents/`, and the examples under `BestPractices/`.

## Permissions — let the MCP tools run without prompting

The skills call the IRIS MCP tools constantly (`iris_doc`, `iris_compile`, `iris_execute`, `iris_query`,
`iris_test`, …). By default Claude Code asks for permission on each new tool, which stalls an automated
build — and **some models (e.g. Haiku) can't switch into auto‑accept / "auto" mode at all** ("auto mode
not enabled for this model"), so toggling it is not an option. The reliable fix is an explicit
**allowlist** that pre‑approves the MCP tools regardless of mode.

`/iris-dev:bootstrap` writes the allowlist for its own server (tools named
`mcp__plugin_iris-dev_iris__*`) into the project's `.claude/settings.json`. The rest of this section is
for a server you registered yourself.

Add a `permissions.allow` block to a `settings.json` (see scope note below), with the server name you
registered — `iris-interop-dev` or `iris-agentic-dev`:

```json
{
  "permissions": {
    "allow": [
      "mcp__iris-interop-dev__*"
    ]
  }
}
```

The wildcard covers every tool on that server. Prefer to be explicit instead? List them:
`mcp__iris-interop-dev__iris_doc`, `…__iris_compile`, `…__iris_execute`, `…__iris_query`,
`…__iris_get_log`, `…__iris_production`, `…__iris_production_item`, `…__iris_interop_query`,
`…__iris_lookup_manage`, `…__iris_lookup_transfer`, `…__iris_credential_list`,
`…__iris_credential_manage`, `…__iris_table_info`, `…__docs_introspect`, `…__iris_symbols`,
`…__iris_test`, `…__check_config`.

**Scope — where to put it:**

| File | Scope | Use when |
|---|---|---|
| `.claude/settings.json` (in the project, committed) | shared with everyone who clones the repo | a workshop / team repo where every user should get the same frictionless setup |
| `~/.claude/settings.json` | your user, any project | your own machine, or when you run the skills from a directory **outside** the project tree (Claude only walks **up** from the cwd for project `settings.json`) |
| `.claude/settings.local.json` | your user, this project, git‑ignored | personal, project‑specific overrides you don't want to commit |

> **Note — the MCP tools only.** This allowlist is intentionally scoped to `mcp__…__*`. File edits
> (`Write`/`Edit`) and shell (`Bash`) still follow the normal permission flow. The agents are required
> to drive IRIS **only** through the MCP — never via `iris.exe`/`iris session`/`$SYSTEM.OBJ.Load*` — so
> you should **not** need to allowlist a shell to build components. If you want fully unattended file
> writes too, add `"Write"` and `"Edit"` to the list.

After editing `settings.json`, **restart Claude Code** so it reloads permissions, then confirm a tool
call (e.g. `check_config`) runs without a prompt.

## What's inside

### Skills (`skills/`)

| Skill | Use it for |
|---|---|
| `interop` | **Router / index.** Start here; routes to the right skill and enforces messages-first. |
| `component-map` | **Task→component quick-reference.** Load right after the router: maps a plain-English task to the exact component type, superclass, prebuilt adapter, and key methods/settings. |
| `messages` | Designing message classes (the foundational building block). |
| `business-services` | Inbound Business Services (adapters, framing, schema category). |
| `business-operations` | Generic (non-SOAP) Business Operations. |
| `soap-bo` | SOAP Business Operations via the SOAP Wizard (and its gotchas). |
| `bpl` | BPL Business Processes and routing rules. |
| `transformations` | DTL data transformations, subtransforms, util functions. |
| `hl7-schemas` | Custom HL7 v2.x schemas — Z-segments, custom structures. |
| `lookup-tables` | Lookup tables — code maps, normalization, CSV sources. |
| `fhir` | FHIR endpoints — Façade vs Repository. |
| `dicom` | DICOM — C-STORE, MWL, Q/R, STOW-RS, DICOM↔HL7/FHIR. |
| `alerting` | The alert circuit — `Ens.Alert` routing + dedup. |
| `security` | Securing endpoints — SAML, OAuth 2.0, TLS/SSL. |
| `production-lifecycle` | The production class — items, settings, deploy, restart. |
| `message-search-debug` | Message search, Visual Trace, the Event Log. |
| `tdd` | TDD-first workflow (companion skill — load it alongside the others). |
| `unit-tests` | `%UnitTest` framework reference. |
| `conformance-review` | Post-build best-practice review (criteria CR-1…CR-17) — run it once a build is TDD-green. |
| `ccr-workflow` | Working in an IRIS BASE namespace under **CCR** change control: environment check, check-out → get → edit → test, undo untouched check-outs, and the check-in or bundle hand-off that the human submits. Loaded in CCR mode (see *Source control* below). |
| `init` | Set up a project after `/iris-dev:bootstrap`: the interop block of `CLAUDE.md` and the skill-listing settings. Run it again to refresh them. |
| `report-issue` | Optionally propose a **deduped, user-confirmed** GitHub issue for a confirmed compliance violation or a reproducible MCP/skill defect (never auto-files; batches findings). |

### Agents (`agents/`)

Four subagents ship with the plugin and **auto-register on install** — invoke them by name, or let
Claude delegate based on the task description:

| Agent | Use it for |
|---|---|
| `interop-builder` | Build/modify any interop component end-to-end with TDD — loads the right skills, writes the test first, implements via the MCP, returns only when it compiles and the test is green. |
| `deploy-smoke-test` | Start a production, feed a sample input, and verify the message actually flowed (Event Log + Message Header + downstream target). |
| `introspect-dont-guess` | Resolve real class/table/column/config names from the live IRIS catalog instead of guessing (prevents nonexistent-table errors). |
| `conformance-reviewer` | After a build is TDD-green, review it against the best-practice criteria (CR-1…CR-17) — re-verifies tests via the real `iris_test` (not a self-graded `[SqlProc]`), reports findings + a scoped remediation plan, applies only unambiguous fixes after you confirm. |

The agents are **MCP-server-agnostic** (no server name pinned in their tools), so they work with either
the `iris-agentic-dev` or `iris-interop-dev` MCP.

**Which model they run on.** `interop-builder` and `deploy-smoke-test` name no model, so they run on
your session's model unless you set `CLAUDE_CODE_SUBAGENT_MODEL` — for example
`"env": {"CLAUDE_CODE_SUBAGENT_MODEL": "sonnet"}` in `~/.claude/settings.json` to keep Opus on the main
thread and build on Sonnet. `introspect-dont-guess` and `conformance-reviewer` say `model: inherit`
and always run on your session's model.

### Best practices & worked examples (`BestPractices/`)

- `BestPractices_Interop_IRIS.md` — a synthesis of interoperability patterns,
  each tagged with a **Validity** and **Severity**.
- `examples/` — standalone, runnable code artefacts (`.cls` / `.xml` / `.sh`)
  for the trickier patterns, indexed by rule in `examples/README.md`. Several
  skills cite these as concrete worked examples.
- `external/workshop-iris-dicom-interop/` — a vendored MIT snapshot of the
  InterSystems Iberia DICOM-interop workshop, used by the `dicom` skill.

All customer-identifying provenance has been removed from this public edition;
the patterns are vendor-neutral.

## Skill-listing budget (required user setting)

Claude Code reserves a slice of context (default ~1%) to inject each skill's **name +
description** into the system prompt. With many skills, or long descriptions, that budget
**overflows** and descriptions get truncated to the name — so the `interop` router and `tdd`
(the two longest, the ones carrying the routing and mandatory-companion rules) can drop out of
the listing and **stop auto-triggering**.

Raise the budget in your **own** settings — `~/.claude/settings.json` (user) or
`.claude/settings.json` (project):

```json
{
  "skillListingBudgetFraction": 0.03,
  "skillListingMaxDescChars": 2048
}
```

> The `settings.json` at the **root of this repo** records the recommended values, but a
> plugin-repo settings file is **not** auto-applied to end users — you must copy these two keys
> into your own settings. (Contrast with the hooks below, which *do* auto-enable on install.)

## Hooks

Eleven hooks ship in `hooks/` and auto-enable when the plugin is installed (wired via
`hooks/hooks.json`, referenced from `plugin.json`). They need a Python interpreter on PATH —
resolved as **`python3` → `python` → `py`** (so Windows, where the interpreter is `python`/`py`
rather than `python3`, works too); if none is found they degrade to a no-op. The two `PreToolUse`
gates and the `Stop` gate can **block**; the SessionStart bootstrap and the six `PostToolUse`
guards are advisory.

| Hook | Event | Fires on | What it does |
|---|---|---|---|
| `interop-bootstrap` | `SessionStart` | every session | Injects the core interop conventions (naming, adapter rule, router rule, MCP-only, TDD) so they hold even before any skill loads. Under CCR, rule 7 is the CCR variant and names `ccr-workflow`. |
| `interop-route` | `UserPromptSubmit` | every user turn | Names the two or three skills that turn actually needs. SessionStart names three FIXED skills before the task is known, and its context never reaches a subagent (#218). |
| `interop-conformance-gate` | `PreToolUse` (**blocking**) | IRIS write/execute tools (`iris_doc`, `iris_compile`, `iris_execute`, production / credential / lookup tools) | Blocks convention violations — wrong class naming, extending the adapter, hand-`OnRequest` routing — and class loads/compiles smuggled through `iris_execute`. On a written class it also refuses XML XData that is not well-formed and a DTL built-in called with no `..` (compiles clean, `<UNDEFINED>` at runtime), and advises when a DTL lacks `DependsOn` (#438). |
| `src-before-iris` | `PreToolUse` (**blocking**) | `iris_doc(mode=put)` | The filesystem is the source of truth: the class must exist under `src/` before it is pushed to the namespace. |
| `silent-execute-guard` | `PostToolUse` | `iris_execute` returning empty output (`success:true`, no captured output) | Reminds that HTTP CodeMode returns only what you `write`; wrap side-effecting code as a `[SqlProc]` and SELECT it, or verify with `iris_query`. |
| `tdd-enforcement` | `PostToolUse` | `Write`/`Edit`/`iris_doc(put)` of a `*.BO.*` / `*.BP.*` / `*DTL*` / `*Rule*` `.cls` with no sibling `*Test*.cls` | Reminds to write the test first (spec → test → red → implement → green; tests extend `%UnitTest.TestProduction`). |
| `conformance-prescan` | `PostToolUse` | `Write`/`Edit`/`iris_doc(put)` of an interop `.cls` | Cheap, deterministic pre-screen of that one file against the `conformance-review` criteria. |
| `docker-detect` | `PostToolUse` | An interop tool returns `DOCKER_REQUIRED` | Reminds that the instance is native/remote — the tools work over HTTP; retry without `IRIS_CONTAINER`. |
| `tdd-first-green` | `PostToolUse` | `iris_test` | Detects test-after-code: a test class whose **first ever** run is green never went red, so it proves nothing — asks for one currently-failing case. |
| `src-drift-guard` | `PostToolUse` | `iris_doc(mode=put)` whose inline content differs from the file on disk; any mutating `iris_production_item` | Presence is not agreement: `src-before-iris` checks the file *exists*, this one notices the namespace has moved *ahead* of it. Tests run against the namespace, so nothing else signals the drift. |
| `conformance-stop-gate` | `Stop` (**blocking**) | the moment the model would finish, in a session that wrote classes into IRIS | Refuses once on CR-12 (a class in IRIS with no file on disk), on CR-15, or on "the conformance pass never ran" — the last only once a BS/BP/BO/DT/RUL/production or four classes exist (#449). A backgrounded reviewer counts when its completion notification arrives (#448). Fires at most once per unresolved condition. |

**The enforcement layer is Claude Code only, and that is a deliberate scope decision (#115).**
`hooks.json` is a Claude Code plugin mechanism. Measured structurally over a 1292-run corpus, the
SessionStart bootstrap appears in **318 of 318 `claude` runs, 0 of 676 `codex`, and 0 of 289
`opencode`** — the single `opencode` hit was a run that read a config file quoting the text. Other
CLIs load the **skills** and never execute a hook, so every gate here — both `PreToolUse` denials,
the six `PostToolUse` guards and the `Stop` gate — is inert for 958 of those 1292 runs.

Two consequences worth stating rather than discovering:

- **The skills are the portable layer.** Anything that must hold on every CLI belongs in a `SKILL.md`,
  not in a hook. Where a rule lives in both, the hook is the enforcement and the skill is the fallback.
- **A hook change can only be measured on the `claude` arm.** Pooling arms dilutes any real effect
  toward zero.

### Telling the disk checks where your sources are

`src-before-iris`, `src-drift-guard` and `conformance-stop-gate`'s CR-12 all ask the same question:
"does this class have a file?" They ask it of your project's **source roots**, resolved in this
order:

1. every directory listed in `.claude/iis-source-roots`, if that file exists;
2. otherwise the `sourceDirs` that `/iris-dev:bootstrap` recorded in `.claude/iris-dev.json`. In a
   project with several IRIS instances, only those of the instance the call names;
3. otherwise every directory named `src` down to three levels deep (so a monorepo's
   `services/orders/src` counts);
4. otherwise the whole project — unchanged from before, so a project laid out any other way keeps
   working.

Two optional files tune it. Both are plain text, one entry per line, `#` comments, and neither
exists by default:

| file | holds | for |
|---|---|---|
| `.claude/iis-source-roots` | directories to treat as source roots | a project whose classes live in `app/cls/` rather than `src/` |
| `.claude/iis-ignore` | `fnmatch` globs, project-relative, of directories to skip | a seed, fixture or export tree that should never satisfy a disk check. A bare `seed` excludes `seed/` and everything under it. |

**Why this exists (#401).** Before 1.127.0 the checks walked the whole project and accepted a match
anywhere in it. A project that keeps a reset seed beside `src/` — `seed/diet/Diet/BO/Login.cls`, to
restore a namespace between demo runs — satisfied all three with **nothing written to `src/` at
all**: the disk-first gate passed, the drift guard told the model to write to `seed/`, and CR-12
counted the seed copy as on disk. That project's own `CLAUDE.md` ended up instructing the model to
disregard the drift messages, which is what a gate looks like when it has been switched off in
practice but not in code.

`.gitignore` is deliberately **not** consulted: a seed or fixture tree is usually committed, so it
is not in `.gitignore`, so honouring it would not have helped the case above.

Extending hook coverage to the other CLIs is **not a goal**: it is not a thing this plugin can do —
the mechanism belongs to the host.

Not installing as a plugin? Add the equivalent `hooks` block to your `settings.json`, pointing at
the `hooks/*.sh` wrappers.

## Source control: which side holds the truth

`/iris-dev:bootstrap` asks where source control lives and records it in `.claude/iris-dev.json`. The
hooks read that file first, and each one follows the answer:

| `sourceControl` | Source of truth | A put of a class is refused when | Stop gate's CR-12 | Naming rule |
|---|---|---|---|---|
| `client` | the files, in git | the class has no file on disk | applies | blocks |
| `server`, provider `CCR` | IRIS, under CCR | this session has not read the class | skipped; lists what to reconcile | advises |
| `server`, another provider | IRIS | this session has not read the class | skipped | advises |
| `none` | IRIS | this session has not read the class | skipped | advises |

- **Upload on save** (`uploadOnSave`, on when the legacy pack is installed too): saving a file already
  uploads and compiles it. The session rules then say to skip the `iris_doc` put, and the Stop gate
  counts saved classes as well as put ones.
- **`inside` layout**: the local files are what IRIS's own hooks export. No hook asks for one to be
  written.
- **Several IRIS instances** (`instances`): each has its own mode and source directories. A put without
  `server` is refused with the name to use, and a read of a class on one instance does not count for
  another.

Without that file the 1.x settings below decide, and the default is `files` (the same as `client`).

## CCR in detail

If your project uses **CCR** — InterSystems' own
change control — the model is reversed and four gates have to invert with it (#410).

| | git (default: `IRIS_INTEROP_SCM` unset or `files`) | CCR (`IRIS_INTEROP_SCM=ccr`) |
|---|---|---|
| Source of truth | `src/` on disk, committed to git | **The IRIS BASE namespace** |
| Edit loop | write `src/…cls` → `iris_doc put` → compile → test → commit | check out → `iris_doc get` → edit → `iris_doc put` → compile → test → undo the check-out on untouched items |
| "Commit" | git commit and PR | Bundle and Upload into a CCR, in the CCR UI, **by the human** |
| Local `src/` | canonical | a scratch copy for reading diffs; refresh it from IRIS, never over it |
| Gates that change | — | `src_before_iris`, CR-12, `src_drift_guard`, the naming rule |
| Gates that stay | all | namespace discipline, no class loading via `iris_execute`, superclass and routing rules, TDD, the rest of the conformance criteria |

**The procedure lives in the `ccr-workflow` skill:** the environment check, the per-item loop
(status → check-out → `iris_doc get` → edit → put → compile → test), `%AddToSourceControl` for a new
item, verifying the effect after every "yes", undoing untouched check-outs, and the check-in or bundle
hand-off that the human submits. In CCR mode the bootstrap names it at session start, the per-turn
router names it on CCR vocabulary, and the `interop` router points at it — the one channel that also
reaches codex and opencode.

### Turning it on

With iris-dev: choose source control `server` and the provider `CCR` in `/iris-dev:bootstrap`. That is
all, and *The MCP connection* below does not apply either.

Without it, either source works; the environment variable wins when both are set.

```jsonc
// .claude/settings.json — applies to hooks only once the folder is TRUSTED
{ "env": { "IRIS_INTEROP_SCM": "ccr" } }
```

```
.claude/iis-scm        a file containing `ccr`. Works in an untrusted folder, or when the
                       session was started without the variable.
```

Set the same variable in the MCP server's `env` in `.mcp.json` too.

**An unrecognised value means `files`**, and the session start says so. This decides whether *blocking* gates run, so a typo leaves
enforcement exactly as it is rather than silently switching it off. There is no auto-detection: a
hook cannot reach IRIS to ask which source-control class a namespace uses.

### Setting up a CCR project for the agent

The agent works **as you**: CCR attributes every check-out and change to the IRIS user the MCP
connects as, and on a connected BASE that user is also your Perforce identity. Never connect it as
`_SYSTEM` or a shared account.

#### 1. The MCP connection

Declare the server in the project's `.mcp.json` with **no secret in the file**. Claude Code replaces
`${VAR}` with the environment variable, so the file can be committed:

```json
{
  "mcpServers": {
    "iris-interop-dev": {
      "command": "iris-interop-dev",
      "args": ["mcp"],
      "env": {
        "IRIS_HOST": "${IRIS_HOST}",
        "IRIS_WEB_PORT": "${IRIS_WEB_PORT:-443}",
        "IRIS_SCHEME": "${IRIS_SCHEME:-https}",
        "IRIS_WEB_PREFIX": "${IRIS_WEB_PREFIX:-}",
        "IRIS_USERNAME": "${IRIS_USERNAME}",
        "IRIS_PASSWORD": "${IRIS_PASSWORD}",
        "IRIS_NAMESPACE": "${IRIS_NAMESPACE}",
        "IRIS_TOOLSET": "baseline",
        "IRIS_INTEROP_SCM": "ccr"
      }
    }
  }
}
```

| Variable | What to put | Why |
|---|---|---|
| `IRIS_USERNAME` | **Your own** IRIS user on the BASE | CCR records check-outs per IRIS user; with a shared Perforce workspace it is also your Perforce user |
| `IRIS_PASSWORD` | From your OS secret store (below) | — |
| `IRIS_NAMESPACE` | The BASE namespace | The skills still pass `namespace=` on every call |
| `IRIS_TOOLSET` | `baseline` (`iris-interop-dev` only) | The default `interop` toolset hides `iris_source_control`, which the CCR loop needs, until `intersystems-ib/iris-interop-dev#417` ships |
| `IRIS_INTEROP_SCM` | `ccr` | Read by the MCP once #417 ships; ignored before that |

Do not also keep credentials in an `.iris-agentic-dev.toml` in the project (that file takes
precedence over the environment), and avoid `claude mcp add --env IRIS_PASSWORD=…`, which writes
the password in plain text to `~/.claude.json`.

#### 2. Credentials: what, where, who

| Secret | Where it lives | Who enters it | Never |
|---|---|---|---|
| IRIS password (the BASE) | Your OS secret store, exported as `IRIS_PASSWORD` before you start `claude` | You, once | in `.mcp.json`, a repo, or the chat |
| Perforce password (connected BASE) | Nowhere. You type it once in the CCR login page; the BASE stores a **ticket** for your IRIS user | You, when the ticket expires | in the chat, a file, or an environment variable |
| CCR access token (disconnected BASE) | Nowhere. You type it in the Bundle screen when uploading | You, per upload | in the chat or a file |

The agent never needs the Perforce password or the CCR token. If it asks for one, answer no.

#### 3. Storing the IRIS password

Store it once in the OS secret store and have your shell export it; then start `claude` from that
shell.

```bash
# macOS (Keychain)
security add-generic-password -a "$USER" -s iris-ccr-base -w                # prompts for it
# ~/.zshrc
export IRIS_HOST=base.example.com IRIS_USERNAME=jdoe IRIS_NAMESPACE=APPBASE
export IRIS_PASSWORD="$(security find-generic-password -a "$USER" -s iris-ccr-base -w)"
```

```bash
# Linux desktop (libsecret)
secret-tool store --label="IRIS CCR BASE" service iris-ccr-base user "$USER"  # prompts for it
# ~/.bashrc
export IRIS_HOST=base.example.com IRIS_USERNAME=jdoe IRIS_NAMESPACE=APPBASE
export IRIS_PASSWORD="$(secret-tool lookup service iris-ccr-base user "$USER")"

# Linux headless or WSL: a file only you can read
mkdir -p ~/.config/iris-ccr && chmod 700 ~/.config/iris-ccr
printf 'IRIS_HOST=base.example.com\nIRIS_USERNAME=jdoe\nIRIS_NAMESPACE=APPBASE\nIRIS_PASSWORD=\n' > ~/.config/iris-ccr/env
chmod 600 ~/.config/iris-ccr/env && ${EDITOR:-vi} ~/.config/iris-ccr/env       # type it there
# ~/.bashrc
set -a; . ~/.config/iris-ccr/env; set +a
```

```powershell
# Windows (SecretManagement, encrypted per user)
Install-Module Microsoft.PowerShell.SecretManagement, Microsoft.PowerShell.SecretStore -Scope CurrentUser
Register-SecretVault -Name LocalStore -ModuleName Microsoft.PowerShell.SecretStore -DefaultVault
Set-Secret -Name IRIS_PASSWORD                                                   # prompts for it
# In $PROFILE:
$env:IRIS_HOST = 'base.example.com'; $env:IRIS_USERNAME = 'jdoe'; $env:IRIS_NAMESPACE = 'APPBASE'
$env:IRIS_PASSWORD = Get-Secret -Name IRIS_PASSWORD -AsPlainText
```

On Windows, `command` in `.mcp.json` is the full path to the executable. The shortcut
`[Environment]::SetEnvironmentVariable('IRIS_PASSWORD','…','User')` stores the password unencrypted
in the registry.

#### 4. Perforce on a connected BASE

The CCR client tools run `p4` **on the IRIS server**, as the operating-system account that runs IRIS.
Nothing Perforce-related is needed on your laptop.

**Administrator, once per BASE:**
- `p4` is on the `PATH` of the IRIS OS account, and `P4PORT` points at the Perforce server for that
  account (`p4 set P4PORT=…` on Windows; the instance owner's environment or a `P4ENVIRO` file on
  Linux). For an `ssl:` server, also run `p4 trust -y` as that account.
- `Do Configure^%buildccr` in the BASE namespace: the workspace root, the CCR System's Perforce
  branch, environment `BASE`, **Connected**. Choose the **multi-developer (shared workspace)** setup,
  then map each IRIS user to their Perforce user **once**:
  ```objectscript
  Do ##class(%Studio.SourceControl.ISC).SetCredentials($ListBuild("<IRIS user>","<Perforce user>"))
  ```
  Running it again stores the mapping with an empty password, which **wipes that user's stored
  ticket**.
- Avoid "default credentials" (one Perforce user for the whole instance): every change would be
  attributed to that user, and the login page does not store a per-user ticket.
- If the BASE runs in a container, keep the workspace root on the container's own filesystem. On a
  macOS Docker bind mount IRIS sees read-only files as writable, which breaks CCR's rule
  "read-only = not checked out".

**Each developer, when the ticket expires (often every 12 hours):**
1. Open `https://<base-host>/isc/studio/templates/%25Studio.SourceControl.UI.cls?action=Login&Namespace=<BASE ns>`
   in a browser signed in as **your** IRIS user. The parameter is `Namespace=`; with `$NAMESPACE=`
   the page runs in `%SYS` and answers "^Sources is not defined in %SYS". The same page opens by
   itself the first time a check-out needs Perforce.
2. Before typing, check the header shows your namespace and **your** IRIS user, and the prompt names
   your Perforce user. If it shows `_SYSTEM` or another account, sign out or use a private window:
   the ticket is stored for whoever is signed in.
3. Enter your Perforce password. The client tools run `p4 login` and store a ticket, not the
   password. When the agent reports "no valid Perforce ticket", or a check-out turns into a login
   page, log in again.

#### 5. Disconnected BASE

No Perforce access is needed: *Source Control → Commit Changes via ItemSet* uploads through the CCR
server, with the CCR ID and the **Access Token** from the CCR's Perforce Details, typed by you. The
value shown next to the CCR in some lists (`dev<CCR>-<server>`) is not the token.

#### 6. Check that it works

Open a new terminal, start `claude` in the project, and run `/mcp`: `iris-interop-dev` should be
connected. Then ask:

```text
Check the CCR environment of namespace <BASE ns> and tell me what you would need to start on CCR <ID>.
```

It should report `Env=BASE`, `Org` and `Sys`, connected or disconnected, **your** IRIS user, the
Perforce ticket (connected), and the CCR's state. It edits only when the CCR is In_BASE.

### What changes, and why

- **`src_before_iris`** stops asking "is there a `.cls` on disk?" — under CCR that question is both
  wrong (the namespace is the truth) and unanswerable, since CCR exports classes as **XML** by
  default while the gate only ever matched `.cls`. It asks instead whether **this session has read
  the document**, and denies a put that has not: an unread put can replace work that exists only on
  the server, with no local copy to notice afterwards. Any of these clears it —
  `iris_doc(mode=get)` if the document exists, `iris_doc(mode=head)` if you believe it does not, or
  an `iris_source_control` check-out of it.
- **CR-12 is skipped.** It asks the namespace and `src/` to agree byte for byte; under CCR that is
  an instruction to put the stale local copy back. The Stop gate instead lists the documents the
  session wrote, for the human to reconcile against the CCR uncommitted-changes queue — it cannot
  read that queue itself.
- **`src_drift_guard` is silent.** Both its warnings assume git, and CCR exports productions
  decomposed into PTD items rather than a local `Production.cls`. Inverting them ("your local copy
  is behind the server") would need server state a hook cannot see.
- **The naming rule becomes advisory.** CCR work is mostly brownfield: an existing system with its
  own conventions. Renaming under CCR is a delete plus an add — a bigger change record and every
  production reference broken — so the rule keeps teaching and stops refusing.

Because a hook cannot reach IRIS, every CCR check reads the **session transcript**. A check-out made
outside the session is invisible to it, and the fix is always the same: read the document in this
session first.

### What the agent must not do under CCR

Submit a Perforce check-in, Bundle or Upload, move a CCR through its workflow, peer-review its own
change, `%Disconnect`, `%Reconnect`, or `TakeOwnership`. Those are the human's, always.

## Without iris-dev

For Codex, OpenCode and other agents, or to run the skills from a clone. The skills work with any MCP
server that has the same tool names:
[iris-interop-dev](https://github.com/intersystems-ib/iris-interop-dev/releases/latest) or
[iris-agentic-dev](https://github.com/intersystems-community/iris-agentic-dev/releases). Each is one
self-contained binary. Register **one** of them:

```json
{
  "mcpServers": {
    "iris-interop-dev": {
      "command": "C:\\iris-interop-dev\\iris-interop-dev.exe",
      "args": ["mcp"],
      "env": {
        "IRIS_HOST": "localhost",
        "IRIS_WEB_PORT": "52773",
        "IRIS_USERNAME": "${IRIS_USERNAME}",
        "IRIS_PASSWORD": "${IRIS_PASSWORD}",
        "IRIS_NAMESPACE": "USER"
      }
    }
  }
}
```

| Variable | Default | Notes |
|---|---|---|
| `IRIS_HOST` | `localhost` | Web gateway host |
| `IRIS_WEB_PORT` | `52773` | Web gateway port (e.g. `80` for an IRIS behind a web server) |
| `IRIS_SCHEME` | `http` | `http` / `https` |
| `IRIS_WEB_PREFIX` | _(empty)_ | URL path prefix for non-root installs (e.g. `irishealth`) |
| `IRIS_USERNAME` / `IRIS_PASSWORD` | `_SYSTEM` / `SYS` | IRIS credentials |
| `IRIS_NAMESPACE` | `USER` | Default namespace |

Then restart the agent and run the `check_config` tool to confirm that it connects.

## Decision log

- **Skill names are bare** (`tdd`, `messages`, …) and internally consistent — directory name =
  frontmatter `name:` = the router's references. The `iris-interop-tdd → tdd` rename (commit
  `c6da096`) created **no** dangling-reference bug; `iris-interop-skills:tdd` is the correct id.
- The real regressions that rename-commit introduced were: (a) it **shortened the 15 sibling
  descriptions** to ~70-char stubs, stripping their trigger keywords (restored here, bilingual
  ES/EN); and (b) the **bare-vs-qualified invocation trap** — `Skill("interop")` errors with
  "Unknown skill" while `Skill("iris-interop-skills:interop")` works (the router + CLAUDE.md now
  always use the qualified id, and the router lists the exact `Skill(...)` calls to make).
- **No skill was removed.** All 20 are intentional.

## License

MIT — see [`LICENSE`](LICENSE). The vendored DICOM snapshot keeps its own MIT
license under `BestPractices/external/workshop-iris-dicom-interop/LICENSE`.
