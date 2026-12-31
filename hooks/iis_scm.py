#!/usr/bin/env python3
"""Which side holds the truth in this project: `files` (default), `ccr`, `server` or `none`.

WHY. The plugin assumes FILE-BASED source control: code lives in `src/`, is pushed to IRIS, and
is committed to git. Four hooks enforce that and the bootstrap states it as rule 7, "THE FILESYSTEM
IS THE SOURCE OF TRUTH". Under CCR — InterSystems' own change control — the model is reversed: you
edit in the BASE namespace through the server-side hooks, they export each item to the CCR workspace
and queue it, and a "commit" is a Bundle and Upload in the CCR UI. **The namespace is the truth**,
and a stale local `src/` can overwrite the server version.

So a CCR session with this plugin enabled is blocked on its first edit, and nothing could switch the
conflicting gates off: the hooks read only IRIS_INTEROP_HOOK_DEBUG and
IRIS_INTEROP_STOP_GATE_GAP_HOURS, and Claude Code cannot disable one plugin's hooks selectively.

FOUR MODES SINCE 2.0, because iris-dev knows three and names the provider separately:

    files    (iris-dev: client)               the files are the truth, versioned with git
    ccr      (iris-dev: server, provider CCR) IRIS is the truth, under InterSystems CCR
    server   (iris-dev: server, any other)    IRIS is the truth, its source-control hooks run
    none     (iris-dev: none)                 IRIS is the truth, with no source control there

`iris_truth()` is the question most gates ask; `is_ccr()` is only for what is CCR's own (the
check-out loop, the uncommitted queue). In the last three a local file is a COPY.

iris-dev's `.claude/iris-dev.json` COMES FIRST, before both 1.x sources below, and it must: its
bootstrap also writes the 1.x values, where `server` and `none` can only be said as `files`, and an
environment variable outranking the file would then give the wrong side the truth. With several IRIS
instances each has its own mode, so every question here takes the instance (`server`).

THEN TWO 1.x SOURCES, env first, because they fail in opposite situations:

    IRIS_INTEROP_SCM=ccr        in the project's .claude/settings.json `env`. Reaches hooks because
                                hook processes inherit the session environment -- but project `env`
                                applies only once the folder is TRUSTED.
    .claude/iis-scm             a file containing `ccr`. Works in an untrusted folder, or when the
                                session was started without the variable. Same convention as
                                .claude/iis-source-roots / .claude/iis-ignore (#401).

NO AUTO-DETECTION. A hook cannot reach IRIS, so it cannot read the namespace's source-control class
to find out. Guessing would be worse than asking: guessing `ccr` disables real gates on a git
project, and guessing `files` is what blocks the CCR session today.

AN UNRECOGNISED VALUE MEANS `files`, deliberately. This decides whether BLOCKING gates run, so a
typo must not silently switch enforcement off -- it must leave it exactly as it is today. The typo
is recorded in the debug trace instead, where it can be found.

The same variable name as the MCP side (intersystems-ib/iris-interop-dev#417), so one setting
configures both halves.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import iis_runtime
except Exception:
    iis_runtime = None                   # a broken sibling leaves the two 1.x sources

FILES = "files"
CCR = "ccr"
SERVER = "server"
NONE = "none"

# What each source may say, and the mode it means. `client` is iris-dev's word for `files`.
VALUES = {"files": FILES, "client": FILES, "ccr": CCR, "server": SERVER, "none": NONE}

SCM_FILE = os.path.join(".claude", "iis-scm")

# Stable marker for every message this mode adds (#162).
MARKER = "[IIS-SCM-CCR] "
MARKER_IRIS = "[IIS-SCM-IRIS] "     # the same, for server and none


def _trace(where, **kw):
    path = os.environ.get("IRIS_INTEROP_HOOK_DEBUG")
    if not path:
        return
    try:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"hook": "iis_scm", "exit": where, **kw}) + "\n")
    except Exception:
        pass


def _declared(root, server=None):
    """(raw value, where it was read), from the first source that says anything."""
    if iis_runtime is not None and root:
        raw = iis_runtime.setting(root, "sourceControl", server)
        if isinstance(raw, str) and raw.strip():
            raw = raw.strip()
            provider = iis_runtime.setting(root, "provider", server)
            if raw.lower() == SERVER and str(provider or "").strip().lower() == CCR:
                raw = CCR
            return raw, iis_runtime.CONF_FILE.replace(os.sep, "/")
    raw = os.environ.get("IRIS_INTEROP_SCM")
    if (raw or "").strip():
        return raw.strip(), "IRIS_INTEROP_SCM"
    return _from_file(root).strip(), SCM_FILE


def scm_mode(root=None, server=None):
    """One of the four modes. Never raises, never returns anything else.

    `server` names one of iris-dev's instances; without it the project's own value answers.
    """
    raw, src = _declared(root, server)
    if not raw:
        return FILES
    mode = VALUES.get(raw.lower())
    if mode is None:
        # A value that is none of them: keep the gates on and say so where it can be found.
        _trace("unrecognised_mode", value=raw[:40], source=src, using=FILES)
        return FILES
    return mode


def modes(root=None):
    """{instance: mode} for a project with several IRIS instances, else {None: mode}."""
    inst = iis_runtime.instances(root) if (iis_runtime is not None and root) else {}
    if not inst:
        return {None: scm_mode(root)}
    return {name: scm_mode(root, name) for name in inst}


def unrecognised(root=None):
    """The raw value when it resolves to `files` by FALLBACK rather than by intent, else "".

    A SWALLOWED TYPO IS A NEGATIVE FACT, which is the shape this repo keeps removing: the debug
    trace above is invisible unless IRIS_INTEROP_HOOK_DEBUG is set, so an operator who typed
    `IRIS_INTEROP_SCM=CRR` would sit in `files` mode with every CCR gate silently inactive and no
    way to find out. The bootstrap surfaces this once per session. An iris-dev config that does not
    parse is the same fact, one step earlier.

    Matching the MCP side, which returns the same thing as `scm_mode_warning` on `check_config`
    (iris-interop-dev#417) -- their idea, and they were right that the trace alone is not enough.
    """
    out = []
    if iis_runtime is not None and iis_runtime.problem(root):
        out.append(iis_runtime.problem(root))
    for name in modes(root):
        raw, src = _declared(root, name)
        if raw and raw.lower() not in VALUES:
            w = "%s=%r is not a source-control mode; using %r. Valid: %s." % (
                src, raw[:40], FILES, ", ".join(repr(v) for v in VALUES))
            if w not in out:
                out.append(w)
    return " ".join(out)


def _from_file(root):
    if not root:
        return ""
    try:
        with open(os.path.join(root, SCM_FILE), encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.split("#", 1)[0].strip()
                if line:
                    return line
    except OSError:
        pass
    return ""


def is_ccr(root=None, server=None):
    """True under CCR. Asked without an instance in a project that has several, any of them counts:
    the callers that do so only decide whether CCR's vocabulary is unambiguous here."""
    if server:
        return scm_mode(root, server) == CCR
    return CCR in modes(root).values()


def iris_truth(root=None, server=None):
    """True when IRIS holds the truth and a local file is only a copy (ccr, server, none)."""
    return scm_mode(root, server) != FILES


def inside(root=None, server=None):
    """True in iris-dev's `inside` layout: the code folder is what IRIS's hooks export to, and the
    project settings deny Edit and Write there, so nothing may ask for a file to be written."""
    return (iis_runtime is not None and bool(root) and iris_truth(root, server)
            and str(iis_runtime.setting(root, "layout", server) or "").lower() == "inside")


def uploads(root=None, server=None):
    """True when iris-dev's hook sends each saved source file to IRIS (`uploadOnSave`), so an
    iris_doc put of the same class repeats what the save already did."""
    return (iis_runtime is not None and bool(root) and not inside(root, server)
            # The project's key only: iris-dev has no per-instance one.
            and iis_runtime.config(root).get("uploadOnSave") is True)


def marker(root=None, server=None):
    return MARKER if scm_mode(root, server) == CCR else MARKER_IRIS


# --- evidence, because a hook cannot ask IRIS who holds the check-out --------------------
#
# Every CCR-mode check reads the SESSION TRANSCRIPT. Verified against 24 of 24 real PreToolUse
# payloads captured from a live project: `transcript_path` is present on PreToolUse, PostToolUse,
# Stop, SubagentStop, SessionStart and UserPromptSubmit alike, so a PreToolUse gate can read it.
#
# THE CHECKOUT BRANCH NEEDS THE FULL TOOLSET. `iris_source_control` exists in the MCP
# (crates/.../src/tools/scm.rs) but is NOT in `INTEROP_TOOLS`, the default profile -- exposing it
# there is iris-interop-dev#417. With `IRIS_TOOLSET=baseline` it is exposed, and that is what
# skills/ccr-workflow tells a CCR project to set: check-out, add and undo through it were measured
# on a connected BASE (2026-10-04). Every message this mode writes still prescribes
# `iris_doc(mode=get)`, which works on either profile.
#
# THE TOOL NAMES ITS DOCUMENT `document`, NOT `name` (ScmParams.document, scm.rs). This branch
# read only `name`/`names` until the ccr-workflow merge, so a real check-out never counted as
# evidence -- and its test passed, because the test built the call with `name`, a shape the MCP
# never sends. `_line_shows_read` now reads `document` too, and the test uses the real shape.
CHECKOUT_TOOL = "iris_source_control"
CHECKOUT_ACTIONS = ("checkout", "check_out", "execute")


def seen_document(transcript_path, cls, server=None):
    """True when THIS session already read or checked out `cls`.

    Accepts, in the order they became available:
      * iris_doc(mode=get) naming it            <- works on every MCP profile
      * iris_doc(mode=head) naming it           <- and this is how you clear the gate for a NEW one
      * iris_source_control(action=checkout)    <- needs IRIS_TOOLSET=baseline until #417
      * a put that carried an elicitation id    <- the MCP's check-out dialog was answered

    WHY `head` COUNTS, and it closes a gap in #410 as filed. That design says to deny a put of an
    EXISTING document and allow a first put of a NEW one -- but a hook cannot reach IRIS, so it
    cannot tell the two apart, and "no prior read" is exactly the ambiguous case. `iris_doc`'s
    `mode=head` checks existence. So the instruction becomes: read it first, with `get` if it is
    there and `head` if you believe it is not, and either way the call itself is the evidence.
    That makes the gate VERIFIABLE rather than assertable -- the same reason #169's CR-12 remedy
    names `iris_doc(mode=get)` instead of asking the model to promise something.

    With `server`, the read must have been of THAT instance: the same class can exist in two, and
    having read one says nothing about the other.

    Unreadable transcript -> True. A hook must never deny because it could not look; that would
    block a CCR session for a reason it cannot act on, which is the failure this whole mode exists
    to remove.
    """
    if not transcript_path:
        return True
    want = (cls or "").strip().lower()
    if not want:
        return True
    try:
        opened = False
        for path in _transcript_files(transcript_path):
            try:
                fh = open(path, encoding="utf-8", errors="replace")
            except OSError:
                continue
            opened = True
            with fh:
                for line in fh:
                    if want not in line.lower():
                        continue          # cheap reject before the JSON parse
                    if _line_shows_read(line, want, server):
                        return True
        if not opened:
            return True
        return False
    except Exception:
        return True


def _transcript_files(transcript_path):
    """The main transcript plus any subagent transcripts beside it.

    Same shape conformance_stop_gate uses: a subagent's work lands in
    `<transcript-without-.jsonl>/subagents/`, and a delegated edit is still this session's edit.
    """
    out = [transcript_path]
    base = transcript_path[:-6] if transcript_path.endswith(".jsonl") else transcript_path
    sub = os.path.join(base, "subagents")
    for dirpath, dirnames, filenames in os.walk(sub):
        for fn in filenames:
            if fn.endswith(".jsonl"):
                out.append(os.path.join(dirpath, fn))
    return out


def _line_shows_read(line, want, server=None):
    try:
        rec = json.loads(line)
    except Exception:
        return False
    content = (rec.get("message") or {}).get("content")
    if not isinstance(content, list):
        return False
    for b in content:
        if not isinstance(b, dict) or b.get("type") != "tool_use":
            continue
        tool = str(b.get("name") or "")
        inp = b.get("input") or {}
        if not isinstance(inp, dict):
            continue
        # `document` is iris_source_control's key; `name`/`names` are iris_doc's.
        names = [inp.get("name"), inp.get("document")] + list(inp.get("names") or [])
        named = any(isinstance(n, str) and want == _strip(n) for n in names)
        if not named:
            continue
        if server and str(inp.get("server") or "").strip() != server:
            continue
        if "iris_doc" in tool and str(inp.get("mode") or "get").lower() in ("get", "head"):
            return True
        if CHECKOUT_TOOL in tool and str(inp.get("action") or "").lower() in CHECKOUT_ACTIONS:
            return True
        if "iris_doc" in tool and inp.get("elicitation_id"):
            return True
    return False


def _strip(name):
    n = name.strip().lower()
    for ext in (".cls", ".xml", ".mac", ".inc", ".int"):
        if n.endswith(ext):
            return n[: -len(ext)]
    return n


if __name__ == "__main__":       # `python3 hooks/iis_scm.py` prints the resolved mode
    print(scm_mode(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()))
