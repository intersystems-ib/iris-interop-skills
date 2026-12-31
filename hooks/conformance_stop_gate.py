#!/usr/bin/env python3
"""Stop gate: "before declaring done" needs a point at which done is declared.

The plugin specifies a final compliance pass, defines seventeen criteria for it, and tells the
model to run it before declaring the work finished. Measured over 206 runs that produced
authored `.cls`, the `conformance-reviewer` agent was spawned **0 times** — while
`interop-builder`, whose instruction lives in the SessionStart hook, was spawned 79 times.
The two instructions differ only in where they live (issue #96).

The registered events were SessionStart, PreToolUse x2 and PostToolUse x4. There was no
`Stop` hook, so "before declaring done" had no enforcement point at all: the model decided
it was finished, stopped, and nothing ran. An advisory PostToolUse nudge is empirically
worth 0 invocations in 206 runs.

This hook is that missing point. It fires once, at the moment the model would stop.

THREE CHECKS, DELIBERATELY DIFFERENT IN KIND
--------------------------------------------
1. **Orphaned classes (CR-12), mechanical.** Every class this session wrote into IRIS with
   `iris_doc(mode=put)` must also exist on disk. This needs no model judgement and no IRIS
   connection — the transcript records what was put, and the filesystem is right here.

   This closes a real gap in the PreToolUse gate rather than duplicating it.
   `src_before_iris.py` returns early when the project has no `src/` tree at all ("a scratch
   namespace with no source tree is none of this hook's business"). That is defensible per
   call and fails open exactly when the loss is total: a run that never writes a file has no
   source tree, so every put is permitted, and it ends with the namespace holding the only
   copy. 16 runs in the corpus finished with no `.cls` on disk; 12 of them scored as passes,
   one at 96.45. A Stop hook sees the whole session, so it can tell "scratch namespace, no
   authoring" from "authored a production and saved none of it".

2. **CR-15, mechanical and PROVEN.** A hand `Ens.BusinessProcess` that calls
   `SendRequestAsync` leaving `pResponseRequired` at its default of 1, and overrides no
   `OnResponse`, terminates with `ERROR #5003: Not implemented` on every reply. Measured on
   this image, three BPs in one production, one message each:

       pResponseRequired   OnResponse   Event Log                             reached the BO
       default (1)         absent       ERROR #5003 / <Ens>ErrBPTerminated    yes
       explicit 0          absent       clean                                 yes
       default (1)         present      clean                                 yes

   It is here rather than left advisory because #331 measured the advisory being read,
   acknowledged and stepped over: two classes flagged CR-1 by the PostToolUse pre-scan both
   shipped, and the resulting production logged 16 `ErrBPTerminated`. An advisory competes
   with sixty steps of context; a check at the end does not.

   CR-15 and not CR-1 is escalated, deliberately. CR-1 ("do not write a BP to route") has
   legitimate exceptions, so blocking on it would eventually block correct work at the end of
   a long session, which is worse than an ignored warning. CR-15 has no exception once
   `pResponseRequired` is 1: the base method is unimplemented and the reply is guaranteed.

   The predicate is IMPORTED from the pre-scan, never restated -- see the import note below.
   Note row 3 of the table: every case DELIVERED to the operation. That is why this needs a
   gate at all. The flow works, so the end-to-end test passes and the only evidence is in the
   Event Log, which nobody reads once the data has arrived.

3. **Conformance pass not run, behavioural.** If the session authored interop classes and
   never invoked the reviewer, say so once. This one is a nudge with teeth rather than a
   proof of error, so it blocks a single time and then gets out of the way.

All three respect `stop_hook_active`, and all are additionally bounded by a session cutoff
and a persisted latch (#122). That combination — not `stop_hook_active` alone — is what makes the
model interrupted at most once per body of work. `stop_hook_active` is true only while the
model is already being re-invoked by THIS hook; it resets on every new user turn, so on its
own it prevents an infinite loop within one turn and nothing more. Relying on it for "once
per session" is how this gate came to fire on seventeen consecutive turns, over classes
written the previous day, in turns that authored nothing.

A gate that cannot be satisfied is a gate that gets disabled.

NOT MEASURED. That 0/206 is measured; whether this moves it is not, and cannot be from the
skills session — it needs an eval pass (issue #102). Checks (1) and (2) do not depend on model
behaviour and so cannot regress to zero; check (3) might.
"""
import sys, json, os, re, hashlib, calendar, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from iis_io import read_payload      # #447: UTF-8 from the raw bytes, never the locale
except Exception:
    def read_payload():                  # a broken sibling must never cost the hook its payload
        return json.load(sys.stdin)

# CR-15's predicate is IMPORTED, never restated here. The pre-scan and this gate must agree
# about what fires: a copy would be a second definition to keep in step, and the same
# criterion meaning two things in the advisory layer and the enforcing layer is precisely the
# defect behind #331 ("the detector is correct; the warning obliges nothing"). A restatement
# would also have to carry the pResponseRequired call-site analysis, which is the part that
# took a measurement to get right.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from conformance_prescan import cr15_verdict as _cr15_verdict
except Exception:
    _cr15_verdict = None      # a broken sibling must degrade this branch, never crash the gate
try:
    import iis_scope
except Exception:
    iis_scope = None          # same rule: degrade to the pre-#401 whole-project walk
try:
    import iis_scm
except Exception:
    iis_scm = None            # same rule: degrade to the default (git) behaviour
try:
    import iis_runtime
except Exception:
    iis_runtime = None

# Every exit path in this hook is silent by design — an allowing hook writes no
# attachment and produces no transcript event. That makes a hook that never fires
# indistinguishable from a hook that fires and allows, which is exactly the position
# the 1.8.1 eval left us in: reason text absent from 11/11 eligible runs, no way to
# tell whether the gate ran at all. Set IRIS_INTEROP_HOOK_DEBUG to a writable path
# and every invocation appends one JSON line saying where it exited.
def _trace(where, **kw):
    path = os.environ.get("IRIS_INTEROP_HOOK_DEBUG")
    if not path:
        return
    try:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"hook": "conformance_stop_gate", "exit": where, **kw}) + "\n")
    except Exception:
        pass  # diagnostics must never break the hook

# Generated in IRIS by design, exported afterwards — never hand-authored, so never orphans.
GENERATED = re.compile(r"(?:^|\.)(?:WSC|SOAPENC)\.|\.Record$|\.Record\.cls$", re.I)

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".idea", ".vscode"}

REVIEWER_AGENT = "conformance-reviewer"
REVIEW_SKILL = "conformance-review"


def project_root(data):
    # #446: never the bare payload cwd -- it follows the shell, and after a `cd src/Pkg/MSG`
    # every flagged CR-12 orphan was on disk (10 of 10). iis_scope owns the resolution.
    if iis_scope is not None:
        return iis_scope.resolve_root(data)
    return data.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()


# A .cls file declares its class; a .cls.xml export names it in an attribute.
CLASS_DECL = re.compile(r"^[ \t]*Class[ \t]+([A-Za-z0-9_.%]+)", re.M)
XML_DECL = re.compile(r"<Class\s+name=[\"\']([A-Za-z0-9_.%]+)[\"\']", re.I)


def _candidate_files(root, server=None):
    """Files that could define a class, under the project's SOURCE ROOTS (#401).

    Scope only. How presence is DECIDED is untouched -- see the docstring below for why this
    gate reads the class name out of the file rather than matching its path, and why that must
    not change. Before #401 the walk covered the whole project, so a reset seed kept beside
    `src/` counted as "on disk" and CR-12 passed for a class that was never written to the
    source tree, which is the exact orphan CR-12 exists to catch.

    Falls back to the whole project when iis_scope is unavailable or when the project has no
    source root at all -- that is this plugin's own repo, whose bank lives under
    BestPractices/examples/ with no src/ anywhere.
    """
    exts = (".cls", ".cls.xml", ".xml")
    if iis_scope is None:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for fn in filenames:
                if fn.lower().endswith(exts):
                    yield os.path.join(dirpath, fn)
        return
    for path in iis_scope.walk_files(root, exts=exts, server=server):
        yield path


def classes_on_disk(root, server=None):
    """Every class name actually DEFINED by a file under the project, mapped to its path.

    The path half exists for CR-15 below, which has to READ the class it judges. Membership
    tests behave identically on a dict, so find_orphans is unchanged by it.

    Matching on filename is the obvious implementation and it is wrong. This plugin's own
    example bank names files by topic — `dtl-order-to-vendor.cls` defines
    `Example.DT.OrderToVendor` — and a path-only check calls every one of them missing.
    Tested against a real session transcript before this was fixed: 25 classes put into
    IRIS, all 25 on disk, all 25 reported as orphans. A gate that is wrong 25 times out of
    25 on a normal workflow does not get obeyed, it gets removed.

    So presence is decided by content. The conventional path is still used, but only to
    tell the model WHERE to write a class that genuinely is missing.

    os.walk rather than glob('**'): glob silently skips dot-directories, so a class staged
    under one reads as missing (#95 cost a cycle to that).
    """
    found = {}
    for path in _candidate_files(root, server):
        fn = os.path.basename(path)
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except OSError:
            continue
        for name in CLASS_DECL.findall(text) + XML_DECL.findall(text):
            found.setdefault(name, path)
        # a file named for its class counts even if the body cannot be parsed
        base = fn[:-4] if fn.lower().endswith(".cls") else None
        if base and "." in base:
            found.setdefault(base, path)
    return found


# .cls paths this session wrote with Write/Edit, filled by scan_transcript (#446).
WRITTEN_PATHS = set()


# {class: instances it was put on}, filled by scan_transcript; {None} when no `server` was named.
PUT_SERVERS = {}


def _written_defines(cls):
    """True when a file this session WROTE still exists and defines `cls` (#446, belt and braces).

    The project root is resolved by iis_scope, which already survives a `cd src/Pkg/MSG`. This is
    the second line: whatever the root turns out to be, a class the transcript shows being written
    to a file that is still there, and that still declares it, is on disk. Decided by the class
    declared INSIDE the file, exactly like classes_on_disk -- never by the path alone.
    """
    for path in WRITTEN_PATHS:
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except OSError:
            continue
        if cls in CLASS_DECL.findall(text) or cls in XML_DECL.findall(text):
            return True
    return False


def find_orphans(root, classes):
    """Classes this session put into IRIS that no file under the project defines."""
    # 2.0: asked per instance. Where IRIS holds the truth, a class with no local file is not an
    # orphan -- and in the `inside` layout the project denies writing one. With several instances
    # a file in ANOTHER instance's directory does not save this one's class.
    several = bool(iis_runtime is not None and iis_runtime.instances(root))
    disk, out = {}, []
    for c in sorted(classes):
        for server in (PUT_SERVERS.get(c) or {None}) if several else (None,):
            if iis_scm is not None and iis_scm.iris_truth(root, server):
                continue
            if server not in disk:
                disk[server] = classes_on_disk(root, server)
            if c not in disk[server] and not _written_defines(c):
                out.append(c)
                break
    return out


def cr15_offenders(root, put, srcs):
    """(class, path) for every class among `put` that PROVABLY fails CR-15.

    SOURCE SELECTION, and it decides whether this branch is honest: the file on disk wins over
    the content that was put. The plugin's own rule is that the filesystem is the source of
    truth, CR-12 above has already established that each of these classes has a file, and the
    file is what the model will edit to fix this. Judging the put content instead would keep
    demanding a fix that has already been made on disk but not yet re-put -- a gate that
    cannot be satisfied by doing the right thing, which is how gates get disabled.

    Only "provable" blocks. cr15_verdict's "possible" -- a hand BP whose pResponseRequired is a
    variable this file cannot evaluate -- stays with the advisory pre-scan, because here a false
    positive costs the credibility of the whole gate rather than one warning.
    """
    if _cr15_verdict is None:
        return []                       # no predicate -> this branch does not exist
    on_disk = classes_on_disk(root)
    out = []
    for cname in sorted(put):
        path = on_disk.get(cname)
        src = ""
        if path:
            try:
                with open(path, encoding="utf-8", errors="replace") as fh:
                    src = fh.read()
            except OSError:
                src = ""
        if not src:
            src = srcs.get(cname) or ""
        if not src:
            continue
        try:
            if _cr15_verdict(src) == "provable":
                out.append((cname, path or "(in the namespace only)"))
        except Exception:
            continue                    # never block on a parser bug
    return out


def transcript_set(path):
    """The main transcript plus every subagent transcript belonging to this session.

    THIS IS THE WHOLE BUG THE 1.8.1 EVAL FOUND. A Stop hook is handed the MAIN session's
    transcript, and a subagent's tool calls are not in it — every entry in a main transcript
    carries isSidechain=False, and a session that spawned five agents shows none of their
    work. Measured on a real session: 33 classes were put into IRIS by subagents and the
    gate saw zero of them.

    That made the gate blind on exactly the path this plugin RECOMMENDS. The SessionStart
    hook says "or hand the whole component to the interop-builder agent", and interop-builder
    was the most-spawned agent in the corpus (79 spawns). So the gate fired only in the
    minority of runs where the main session happened to author something itself — 2 of 11
    sonnet runs, 0 of 11 haiku.

    Subagent transcripts live at a deterministic path: strip ".jsonl" from the main
    transcript and look under "<that>/subagents/". os.walk rather than glob("**") because
    glob skips dot-directories.
    """
    files = [path]
    base = path[:-6] if path.lower().endswith(".jsonl") else path
    sub = os.path.join(base, "subagents")
    if os.path.isdir(sub):
        for dirpath, dirnames, filenames in os.walk(sub):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for fn in sorted(filenames):
                if fn.lower().endswith(".jsonl"):
                    files.append(os.path.join(dirpath, fn))
    return files



# --- #122: recency bound + a real once-per-session latch --------------------------------
#
# Two defects, independent, and fixing either alone leaves the other. Both were measured
# against a live transcript in which this gate fired on SEVENTEEN consecutive user turns.
#
# 1. NO RECENCY BOUND. scan_transcript accumulated `put` over the entire transcript with no
#    horizon, so classes written on 2026-08-28 gated every turn on 2026-08-29 — through two
#    releases, in turns that authored nothing. A transcript is not a working session: it
#    survives /exit and resume, and spans days.
#
#    The proxy for a session boundary is a long gap between records. That adapts, where a
#    fixed max-age does not: a genuine multi-hour build keeps all of its puts, while work
#    resumed the next morning correctly starts clean.
#
# 2. `stop_hook_active` CANNOT EXPRESS "ONCE PER SESSION". It is true only while the model is
#    already being re-invoked by this hook, and it resets on every new user turn. It prevents
#    an infinite loop within one turn and nothing more. The docstring's "interrupted at most
#    once per session" and the message's "this fires once per session, not in a loop" were
#    both promising something the mechanism could not deliver — and the documented escape
#    hatch ("say so and stop again") had nowhere to record that it had been said.
#
#    So the latch is written to disk, keyed on the transcript, holding a signature of the
#    body of work it fired about. Same unreviewed work -> already said, stay silent. New
#    classes -> new signature -> it speaks again, which is correct.
#
# The signature deliberately ignores WHICH branch fired. Clearing the orphan condition used
# to hand the turn straight to the no-review branch, which read to the user as a gate that
# would not stop. One body of work gets one interruption.

SESSION_GAP_HOURS = float(os.environ.get("IRIS_INTEROP_STOP_GATE_GAP_HOURS", "4") or 4)


def _epoch(rec):
    """Epoch seconds from a transcript record's ISO-8601 timestamp, or None."""
    ts = rec.get("timestamp")
    if not isinstance(ts, str) or not ts:
        return None
    t = ts.strip().replace("Z", "+0000").replace("z", "+0000")
    t = re.sub(r"\.(\d{1,6})\d*", r".\1", t)          # trim over-long fractional seconds
    t = re.sub(r"([+-]\d{2}):(\d{2})$", r"\1\2", t)     # +00:00 -> +0000
    for fmt in ("%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%dT%H:%M:%S%z",
                "%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S"):
        try:
            d = time.strptime(t, fmt)
        except ValueError:
            continue
        try:
            return calendar.timegm(d) - (d.tm_gmtoff or 0) if getattr(d, "tm_gmtoff", None) else calendar.timegm(d)
        except Exception:
            return calendar.timegm(d)
    return None


def session_cutoff(path):
    """Epoch second at which the CURRENT working session starts.

    The last inter-record gap longer than SESSION_GAP_HOURS is treated as a session
    boundary; anything before it belongs to a previous sitting. Returns 0.0 when there is
    no such gap (one continuous session) or when timestamps cannot be read, so an
    unparseable transcript degrades to the old behaviour rather than to silence.
    """
    stamps = []
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    e = _epoch(json.loads(line))
                except Exception:
                    continue
                if e:
                    stamps.append(e)
    except OSError:
        return 0.0
    stamps.sort()
    gap, cutoff = SESSION_GAP_HOURS * 3600.0, 0.0
    for a, b in zip(stamps, stamps[1:]):
        if b - a > gap:
            cutoff = b
    return cutoff


def _latch_path(transcript):
    d = os.path.join(os.path.expanduser("~"), ".claude", "iris-interop-skills", "stop-gate")
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        return None
    key = hashlib.sha1(os.path.abspath(transcript).encode("utf-8")).hexdigest()[:16]
    return os.path.join(d, key + ".json")


REVIEW_SENTINEL = "review-pending"

# #449: WHEN the review nudge is worth an interruption. Measured in a classroom cohort (18
# students, plugin 1.134.0): 19 [IIS-STOP-REVIEW] blocks, 14 of them on sessions that had put only
# a message class and its test -- the first step of an exercise. 7 models correctly declined ("the
# criteria are about a built production"), the 12 that complied spent a median 81 s per reviewer
# run to be told that BS/DTL/router/BO were "not evaluable yet". So the nudge waits for something
# the criteria can judge: a component, a production, or enough classes to be a body of work.
#
# Deliberately NOT latched while it waits. The latch records that the nudge was SAID; holding it
# back is not saying it, so the first Stop after a BS/BP/BO/DT/RUL/production lands still fires.
# CR-12 and CR-15 above are unaffected: those are proofs and fire on any class.
REVIEW_MIN_CLASSES = 4
COMPONENT_TIPO = {"BS", "BP", "BO", "DT", "DTL", "RUL"}
COMPONENT_SUPER = re.compile(
    r"^[ \t]*Class[ \t]+[\w.%]+[ \t]+Extends[ \t]*\(?[^{]*?\b(?:"
    r"Ens\.(?:BusinessService|BusinessProcess(?:BPL)?|BusinessOperation|DataTransform(?:DTL)?"
    r"|Production|Rule\.Definition)"
    r"|EnsLib\.[\w.]*(?:Service|Operation|RoutingEngine|Process)\w*"
    r")\b", re.M)


def is_component(cls, src=""):
    """True for a class the seventeen criteria can judge: a BS/BP/BO/DT/RUL or a production.

    By the plugin's naming convention first (`<Pkg>.<Tipo>.<Name>`), then by superclass, so a
    class named outside the convention is still recognised by what it extends.
    """
    segs = cls.split(".")
    if any(s in COMPONENT_TIPO for s in segs[1:-1]) or "Production" in segs[-1:]:
        return True
    return bool(src and COMPONENT_SUPER.search(src))


def review_warranted(put, srcs):
    """#449: fire the review nudge only once there is something for the criteria to judge."""
    if len(put) >= REVIEW_MIN_CLASSES:
        return True
    return any(is_component(c, srcs.get(c) or "") for c in put)


def _latch_state(transcript):
    p = _latch_path(transcript)
    if not p:
        return {}
    try:
        with open(p, encoding="utf-8") as fh:
            s = json.load(fh)
            return s if isinstance(s, dict) else {}
    except Exception:
        return {}


def latch_seen(transcript, key, value):
    """True if this exact UNRESOLVED CONDITION has already been raised under `key`.

    #122 keyed this on put_signature(put) -- the sha1 of the WHOLE body of work the session
    had written into IRIS. Write one more class and the signature changes, the latch misses,
    and the gate blocks again for the SAME unresolved problem. In an exercise designed to
    build one component per step that is one interruption per step: measured, 32 firings
    across 10 of 14 students, eight of them to one person for one unchanged condition. The
    mechanism was right and the KEY was wrong (#210).
    """
    return _latch_state(transcript).get(key) == value


def latch_record(transcript, key, value):
    p = _latch_path(transcript)
    if not p:
        return
    state = _latch_state(transcript)
    state[key] = value
    state["at"] = int(time.time())
    try:
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(state, fh)
    except OSError:
        pass  # a latch we cannot write costs a repeat, never a crash


# --- #157: a put that never reached IRIS is not a write -----------------------
#
# The gate used to match on the CALL and never on its outcome, so an
# iris_doc(mode=put) that src_before_iris.py BLOCKED was counted as a class
# written into IRIS -- and CR-12's remedy then told the session to create a
# source file for a class that deliberately does not exist. The correct
# behaviour (respecting the sibling gate) was punished, and the prescribed fix
# manufactured the very evidence the gate asks for.
#
# Four result shapes appear in real transcripts (37 specimens, 2026-09-03):
#
#   A  PreToolUse block   is_error, content is this plugin's own prose
#                         ("Source-of-truth: ... would exist only in ...")   NOT written
#   B  MCP refusal        is_error, {"error": "...explicit Storage definition..."}  NOT written
#   C  compile failed     is_error, {"compile_console": [...], "compile_errors": [...]}
#                         -> the document IS stored, only the compile was skipped.  WRITTEN
#   D  success            no is_error, {"open_uri": ..., "storage_stripped": ...}   WRITTEN
#
# C is why "is_error means not written" would be wrong: it would switch CR-12 off
# for orphaned work that really is sitting in the namespace -- turning a false
# positive into a false negative, which is the failure this criterion exists for.
#
# So the test is not "did it error" but "is there positive evidence it never got
# to IRIS". Anything unrecognised, unparseable, or missing a result still counts,
# so this can only ever REMOVE a false positive.

# Keys only present once iris_doc has actually written and/or compiled.
# Matched as JSON KEYS, never as substrings of prose -- a substring gate here
# would guard a spelling rather than the outcome.
REACHED_IRIS_KEYS = ("compile_console", "compile_errors", "compiled",
                     "open_uri", "storage_stripped")


def _result_text(block):
    c = block.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "\n".join(b["text"] for b in c
                          if isinstance(b, dict) and isinstance(b.get("text"), str))
    return ""


def put_reached_iris(block):
    """False only with positive evidence the put never reached the namespace."""
    if not isinstance(block, dict):
        return True                       # no result recorded -> unchanged behaviour
    if not block.get("is_error"):
        return True                       # D
    txt = _result_text(block).strip()
    if not txt:
        return True
    try:
        payload = json.loads(txt)
    except Exception:
        return False                      # A -- prose, so nothing was stored
    if not isinstance(payload, dict):
        return True
    if any(k in payload for k in REACHED_IRIS_KEYS):
        return True                       # C
    if "error" in payload:
        return False                      # B
    return True


# A reviewer that was LAUNCHED is not a reviewer that RAN.
#
# `reviewed` used to be set the moment an Agent(subagent_type=...conformance-reviewer) tool_use
# appeared, with no look at its outcome -- the same "match the call, never the result" defect
# #157 fixed for puts. It never propagated here.
#
# Measured, not inferred. In the demo project's transcripts, 28 Agent calls: 26 resolved with a
# real result, and 2 were launched with run_in_background=true -- one of them the
# conformance-reviewer, at 2026-09-27T07:23:24. Its whole tool_result is the launch notice:
#
#   "Async agent launched successfully. ... The agent is working in the background. You will be
#    notified automatically when it completes. You know nothing about its results until that
#    notification arrives"
#
# So that session set reviewed=True, the Stop gate allowed, and the turn could end with no
# review verdict in existence -- the gate's one job, defeated by a flag.
#
# NOTE for anyone chasing this from #401: the string to match is "Async agent launched", NOT
# `async_launched`. The latter appears in Bash and StructuredOutput results in the same
# transcripts and belongs to neither the Agent tool nor this gate; #401 item 3 cited it as
# evidence about Agent and it is not.
# BOTH alternatives are strings only a launch notice says. "working in the background" was in a
# first draft and taken out: a reviewer legitimately describing a polling BO could write it, and
# that would make a REAL verdict read as a launch. A guard on a blocking gate must not be wider
# than the thing it names.
LAUNCH_ONLY = re.compile(
    r"Async agent launched"
    r"|know nothing about its results until that notification", re.I)


def review_ran(block):
    """True when a reviewer Agent call produced an actual result.

    Errs toward BLOCKING, deliberately, and the cost is bounded: this gate fires at most once
    per session (the latch), so a review that really did finish in the background costs one
    extra interruption, which the model clears by saying so and stopping again. A review that
    never ran costs an unreviewed production shipped as done. Those are not symmetrical.

    No result at all is the in-flight case and also reads as not-run -- if the turn is ending
    while the reviewer has not reported, that is precisely the situation to interrupt.
    """
    if not isinstance(block, dict):
        return False
    return not LAUNCH_ONLY.search(_result_text(block))


# #448: the background reviewer's verdict arrives as a <task-notification>, not as the Agent
# call's tool_result. Real record, captured from a session transcript: the notification text
# names the Agent call it closes and its status --
#
#   <task-notification>
#   <task-id>aaa075bfb5399f487</task-id>
#   <tool-use-id>toolu_01Nkon8F93az29d5VCqrpuB4</tool-use-id>
#   ...
#   <status>completed</status>
#
# It is carried by a `queue-operation` record and by an `attachment` (queued_command) record, not
# by message.content, so it is matched on the RAW LINE. Measured in a classroom cohort (#448): 12 of
# 12 reviewer launches the Stop gate prompted ran in the background whatever flag was passed, so a
# gate that only reads the tool_result could never be satisfied by the one thing it asks for.
_NOTIFY_ID = re.compile(r"<tool-use-id>\s*([A-Za-z0-9_-]+)\s*</tool-use-id>")
_NOTIFY_DONE = re.compile(r"<status>\s*completed\s*</status>", re.I)


def _notified_complete(line):
    """Agent tool_use ids that a task-notification in this raw transcript line reports completed."""
    # JSON-escaped newlines do not matter: both patterns allow only spaces inside the tags.
    if not _NOTIFY_DONE.search(line):
        return set()
    return set(_NOTIFY_ID.findall(line))


def get_says_absent(block):
    """True only for the exact NOT_FOUND envelope iris_doc returns for a missing document.

    The MCP's failure envelope is {"success": false, "error_code": ..., "error": ...}.
    NAMESPACE_NOT_FOUND and ATELIER_NOT_FOUND mean the call could not LOOK -- they are not
    evidence the class is absent and must never discard a put. Match error_code EXACTLY, never
    by suffix: a suffix match would drop real puts on a mistyped namespace and turn a false
    positive into the false negative CR-12 exists to prevent.

    Without this, removing the file with `rm` instead of iris_doc(mode=delete) left the put on
    the books and the gate demanded, five times over to one student, that a class be recovered
    from a namespace that does not have it (#210).
    """
    if not isinstance(block, dict) or not block.get("is_error"):
        return False
    try:
        payload = json.loads(_result_text(block).strip())
    except Exception:
        return False
    return isinstance(payload, dict) and payload.get("error_code") == "NOT_FOUND"


def uploaded_class(root, path):
    """(class, source) when saving `path` sent it to IRIS through iris-dev's hook, else None.

    With `uploadOnSave` a class reaches the namespace with no iris_doc put at all, so a gate that
    counts puts would see an authored production as an idle session and never ask for the review.
    The file is read as it is NOW: the last save is what IRIS holds.
    """
    if iis_scm is None or iis_runtime is None or not root:
        return None
    path = path if os.path.isabs(path) else os.path.join(root, path)
    if iis_runtime.instances(root):
        server = iis_runtime.instance_of(root, path)
        if server is None:
            return None
    else:
        server = None
        if not iis_runtime.in_source_dirs(root, path):
            return None
    if not iis_scm.uploads(root, server):
        return None
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            src = fh.read()
    except OSError:
        return None
    m = CLASS_DECL.search(src)
    if not m or GENERATED.search(m.group(1)):
        return None
    return m.group(1), src, server


def scan_transcript(path, cutoff=0.0, root=None):
    """Return (classes put into IRIS, whether a pass ran, {class: source last put}).

    The third value is what CR-15 falls back to when a class has no file on disk -- it is the
    exact text that reached the namespace, so a judgement made on it is a judgement about what
    actually compiled.

    Matches the JSON keys of genuine tool invocations, never prose: the router's own text
    contains the literal string `Skill(iris-interop-skills:conformance-review)`, so it
    appears in 98.4% of transcripts as loaded context. Counting that as evidence of a
    review is the trap that made this look fine for 206 runs.
    """
    put, reviewed, srcs = set(), False, {}
    files = transcript_set(path)
    opened = 0
    results, events = {}, []          # #157: correlate each put with its outcome
    completed = set()                 # #448: Agent tool_use ids a <task-notification> closed

    for fpath in files:
        try:
            fh = open(fpath, encoding="utf-8", errors="replace")
        except OSError:
            continue
        opened += 1
        with fh:
            for line in fh:
                try:
                    rec = json.loads(line)
                except Exception:
                    continue
                if cutoff:
                    e = _epoch(rec)
                    if e and e < cutoff:
                        continue  # #122: a previous working session, not this one
                if "task-notification>" in line:
                    completed.update(_notified_complete(line))
                msg = rec.get("message") or {}
                content = msg.get("content")
                if not isinstance(content, list):
                    continue
                for block in content:
                    if not isinstance(block, dict):
                        continue
                    if block.get("type") == "tool_result":
                        rid = block.get("tool_use_id")
                        if rid:
                            results[rid] = block
                        continue
                    if block.get("type") != "tool_use":
                        continue
                    tool = str(block.get("name") or "")
                    inp = block.get("input") or {}
                    if not isinstance(inp, dict):
                        continue

                    # Deferred, not decided here: the tool_result arrives LATER in the
                    # transcript, and whether the reviewer actually RAN is in that result.
                    # Same shape as the puts below -- see review_ran().
                    if REVIEWER_AGENT in str(inp.get("subagent_type") or ""):
                        events.append(("review", block.get("id"), None, None))
                    # Loading the skill is synchronous: there is no launch/complete gap to
                    # care about, so this one is decided on sight.
                    if REVIEW_SKILL in str(inp.get("skill") or ""):
                        reviewed = True

                    # #446: remember which .cls files this session wrote -- see _written_defines.
                    if tool in ("Write", "Edit", "MultiEdit"):
                        fp = inp.get("file_path")
                        if isinstance(fp, str) and fp.lower().endswith(".cls"):
                            WRITTEN_PATHS.add(fp)
                            events.append(("save", block.get("id"), fp, None))
                        continue

                    if "iris_doc" not in tool:
                        continue
                    mode = inp.get("mode")

                    if mode == "put":
                        name = str(inp.get("name") or "").strip()
                        content_str = inp.get("content")
                        if not name or not isinstance(content_str, str) or not content_str.strip():
                            continue
                        if GENERATED.search(name):
                            continue
                        srv = inp.get("server")
                        srv = srv.strip() if isinstance(srv, str) and srv.strip() else None
                        events.append(("put", block.get("id"), strip_cls(name),
                                       (content_str, srv)))

                    elif mode == "get":
                        # A get answering NOT_FOUND is positive proof the class is not in the
                        # namespace -- and it is exactly the evidence the CR-12 message asks the
                        # model to produce. Today producing it changes nothing.
                        n = inp.get("name")
                        if isinstance(n, str) and n.strip():
                            events.append(("get", block.get("id"), strip_cls(n.strip()), None))

                    elif mode == "delete":
                        # Staging scratch classes and deleting them afterwards is a legitimate
                        # workflow — it is how the example bank is compile-checked. Without
                        # this, cleaning up correctly looks identical to abandoning work in the
                        # namespace, and the gate fires on the careful case.
                        for n in ([inp.get("name")] + list(inp.get("names") or [])):
                            if isinstance(n, str) and n.strip():
                                events.append(("del", None, strip_cls(n.strip()), None))

    # replay in encounter order so a later delete still cancels an earlier put
    skipped = 0
    for kind, tid, cname, body in events:
        if kind == "del":
            put.discard(cname)
            srcs.pop(cname, None)
        elif kind == "review":
            if review_ran(results.get(tid)) or tid in completed:
                reviewed = True
        elif kind == "get":
            if get_says_absent(results.get(tid)):
                put.discard(cname)
                srcs.pop(cname, None)
        elif kind == "save":
            r = results.get(tid)
            up = None if (r or {}).get("is_error") else uploaded_class(root, cname)
            if up:
                put.add(up[0])
                srcs[up[0]] = up[1]
                PUT_SERVERS.setdefault(up[0], set()).add(up[2])
        elif put_reached_iris(results.get(tid)):
            put.add(cname)
            srcs[cname], srv = body   # last put wins: a re-put is the fix for an earlier one
            PUT_SERVERS.setdefault(cname, set()).add(srv)   # only a put that got there counts
        else:
            skipped += 1

    if not opened:
        _trace("transcript_unreadable", transcript=path, candidates=len(files))
        return put, True, srcs  # cannot read anything -> never block on a hook's blind spot
    _trace("scanned", transcripts=opened, subagents=len(files) - 1, puts=len(put),
           blocked_puts=skipped, reviewed=reviewed)
    return put, reviewed, srcs


def _count_lines(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return sum(1 for _ in fh)
    except OSError:
        return -1


def strip_cls(name):
    return re.sub(r"\.cls$", "", name, flags=re.I)


def _ccr_put_list(ccr, put):
    """In CCR mode, name the documents this session wrote so the human can reconcile them.

    Empty string in the default mode, so the git message is byte-identical to before (#410).
    """
    if not ccr or not put:
        return ""
    listed = "\n".join("  - " + c for c in sorted(put)[:20])
    more = "\n  ... and {} more".format(len(put) - 20) if len(put) > 20 else ""
    return ("\n\n" + iis_scm.MARKER + "CR-12 is skipped in CCR mode: the namespace is the source of "
            "truth, so comparing it against `src/` would ask you to put a stale local copy back. "
            "Instead, these {} document(s) were written into IRIS this session — confirm each one "
            "appears in the CCR uncommitted-changes queue (the queue query in "
            "skills/ccr-workflow/references/probes.md; a new class missing from it was never added "
            "to source control), and undo the check-out on anything not actually changed. This hook "
            "cannot read that queue.\n\n{}{}"
            .format(len(put), listed, more))


def block(rule, reason):
    """Block with a stable leading marker (#162).

    The corpus counts Stop-gate activity from `hook_blocking_error` records (62 across
    49 runs), which says a block happened but not WHICH branch. The marker says which.
    """
    print(json.dumps({"decision": "block",
                      "reason": "[IIS-STOP-" + rule + "] " + reason}))
    sys.exit(0)


def main():
    _trace("invoked")
    try:
        data = read_payload()
    except Exception:
        _trace("bad_stdin")
        return  # never block on a hook bug

    if data.get("stop_hook_active"):
        _trace("stop_hook_active")
        return  # already interrupted once this session; say it once, not in a loop

    transcript = data.get("transcript_path")
    if not transcript:
        _trace("no_transcript_path", keys=sorted(data.keys()))
        return

    cutoff = session_cutoff(transcript)
    root = project_root(data)
    put, reviewed, srcs = scan_transcript(transcript, cutoff, root)
    if not put:
        _trace("no_puts", transcript=transcript,
               exists=os.path.exists(transcript),
               lines=_count_lines(transcript), reviewed=reviewed, cutoff=cutoff)
        return  # this session authored no interop classes; nothing to gate

    # #210: the latch is keyed on the UNRESOLVED CONDITION, per branch -- the orphan SET for
    # CR-12, a fixed sentinel for REVIEW -- not on the body of work. Keying it on the body of
    # work (#122) meant writing one more class changed the key and the gate re-blocked for the
    # same problem, so the more faithfully a student followed a one-component-per-step workbook,
    # the more often the hook stopped them.
    # The CCR list below names only what was put on an instance under CCR.
    ccr_put = set() if iis_scm is None else {
        c for c in put if any(iis_scm.scm_mode(root, s) == iis_scm.CCR
                              for s in (PUT_SERVERS.get(c) or {None}))}

    # #410: CR-12 does not apply under CCR. It asks the namespace and `src/` to agree byte for
    # byte, and there the namespace IS the truth -- "make them agree" is an instruction to put a
    # stale local copy back over the checked-out server version, which is the one outcome CCR
    # users must not be pushed toward.
    #
    # The issue proposed replacing it with a Stop-gate listing of the documents put this session,
    # for the human to reconcile against the CCR uncommitted queue. That listing is here, but it
    # rides on the review block rather than becoming a NEW interruption: a gate that stops every
    # CCR session at the end just to print a list is the kind that gets muted, and the hook cannot
    # query the queue itself so the list is advisory either way.
    # Since 2.0 find_orphans itself leaves out what lives where IRIS is the truth, per instance.
    orphans = find_orphans(root, put)

    # --- #169: the remedy has to be RECOVERABLE, not just mandatory ----------
    #
    # It used to say "write each class to disk with the same content that is in IRIS"
    # -- naming the requirement and never the route. On a TRUE positive that invites a
    # reconstruction from memory, which is not what compiled. On a FALSE positive the
    # only way to comply is to invent source for a class that exists nowhere, which is
    # strictly worse than the orphan CR-12 guards against. Both observed instances were
    # an agent deliberately building a broken class to prove a check can fail, so the
    # misfire selectively punished the discipline we are trying to instil.
    #
    # `iris_doc(mode=get)` answers both halves with one call: it returns the real source
    # when the class is there, and it cannot return source when it is not. So the remedy
    # is unfabricatable by construction -- an agent following it literally cannot produce
    # a file for a class that never existed.
    #
    # This deliberately does NOT say "check first, and skip the gate if absent". Naming
    # the escape route in a denial hands the agent its own bypass (upstream 1.2.7, fork
    # #169/#170). The absence branch is phrased as an OUTCOME of doing the work, and it
    # asks for the tool result rather than an assertion. Note also which way it moves the
    # cheapest escape: today an agent that wants past this gate writes a plausible file,
    # which is undetectable and pollutes the tree; now it has to run a tool and report
    # what came back, which the transcript records. Adversarially this is a strict
    # improvement, not a new hole.
    #
    # The criterion itself already had this right -- conformance-review/SKILL.md CR-12
    # says "iris_doc(mode=get) the namespace-only classes and write them to src/". The
    # fix never propagated to the enforcement message. Same defect, one layer down.
    if orphans:
        claimed = set(_latch_state(transcript).get("CR12_claimed") or [])
        fresh = [c for c in orphans if c not in claimed]
        if not fresh:
            _trace("latched_cr12", orphans=len(orphans))
            return  # every one of these was already asked for; stay silent
        _trace("blocking_orphans", put=len(put), orphans=len(fresh))
        listed = "\n".join(
            "  - {}   ->  iris_doc(mode=get, name=\"{}.cls\")  ->  src/{}.cls".format(
                c, c, c.replace(".", "/"))
            for c in fresh[:15]
        )
        more = "\n  ... and {} more".format(len(fresh) - 15) if len(fresh) > 15 else ""
        latch_record(transcript, "CR12_claimed", sorted(claimed | set(orphans)))
        block(
            "CR12",
            "CR-12 \u2014 {} of the {} class(es) this session wrote into IRIS exist ONLY in the "
            "namespace:\n\n{}{}\n\n"
            "The namespace is not version-controlled, not reviewable, and does not survive the "
            "instance, so this work is already lost \u2014 it just has not been noticed yet.\n\n"
            "RECOVER each one from IRIS \u2014 do not retype it from memory. What is in the "
            "namespace is what actually compiled, and a reconstruction is not it:\n"
            "  1. iris_doc(mode=get, name=\"<Class>.cls\", namespace=\"<NS>\")\n"
            "  2. Write the returned source to src/<Pkg>/<Tipo>/<Name>.cls\n"
            "then stop.\n\n"
            "If mode=get answers that the class is not in the namespace, then it never reached "
            "IRIS, there is nothing to save, and this demand was spurious. Report that tool "
            "result and stop \u2014 do NOT create the file.\n\n"
            "These classes will not be asked for again. If you write NEW classes into IRIS "
            "without a file on disk, those will be.\n\n"
            "(Measured: 16 runs finished with no .cls on disk at all and 12 of them scored as "
            "passes, one at 96.45 \u2014 ground truth is read from the namespace, so saving "
            "nothing still grades green.)".format(len(fresh), len(put), listed, more)
        )

    # --- #331: CR-15, the one criterion worth blocking on -----------------------
    #
    # Ordered after CR-12 and before the review nudge, which is not arbitrary. CR-12 and this
    # are proofs; the review nudge is a nudge. And CR-15 cannot even be evaluated until the
    # class has a file or a recorded put, which CR-12 is what establishes.
    #
    # Latched per unresolved condition and per branch (#210): the key is the SET OF OFFENDING
    # CLASSES, not the body of work, so writing one more unrelated class does not re-raise a
    # problem that has already been named once.
    #
    # The remedy names the two fixes that keep the call's semantics -- override OnResponse, or
    # use a RoutingEngine which has nothing to implement. It deliberately does NOT mention that
    # pResponseRequired=0 also satisfies the criterion. That is a real and documented exemption
    # (it is in conformance-review/SKILL.md, where a person reads it), but naming it inside the
    # denial would hand an agent a one-character way out that silently changes the flow from
    # request/reply to fire-and-forget. Naming the remediation in the denial text is how an
    # agent gets its own bypass (upstream 1.2.7, fork #169/#170).
    offenders = cr15_offenders(root, put, srcs)
    if offenders:
        claimed = set(_latch_state(transcript).get("CR15_claimed") or [])
        fresh = [(c, pth) for c, pth in offenders if c not in claimed]
        if not fresh:
            _trace("latched_cr15", offenders=len(offenders))
            return                      # already named once; stay silent
        _trace("blocking_cr15", put=len(put), offenders=len(fresh))
        listed = "\n".join("  - {}   ({})".format(c, pth) for c, pth in fresh[:15])
        more = "\n  ... and {} more".format(len(fresh) - 15) if len(fresh) > 15 else ""
        latch_record(transcript, "CR15_claimed",
                     sorted(claimed | set(c for c, _ in offenders)))
        block(
            "CR15",
            "CR-15 \u2014 {} hand-written Ens.BusinessProcess class(es) call SendRequestAsync and "
            "override no OnResponse:\n\n{}{}\n\n"
            "Ens.BusinessProcess.OnResponse is `Quit $$$EnsError($$$NotImplemented)`. With "
            "pResponseRequired at its default of 1 the reply IS delivered, the callback IS "
            "invoked, and it is unimplemented \u2014 so every reply terminates the process with "
            "`<Ens>ErrBPTerminated ... ERROR #5003: Not implemented`.\n\n"
            "This is not caught by testing the flow. Measured on this platform: the outbound "
            "operation has already run by the time the reply comes back, so the data arrives, the "
            "production reads green, and the only evidence is in the Event Log.\n\n"
            "Fix each class, then stop:\n"
            "  - override `Method OnResponse(request As Ens.Request, ByRef response As "
            "Ens.Response, callrequest As Ens.Request, callresponse As Ens.Response, "
            "pCompletionKey As %String) As %Status`, or\n"
            "  - replace the hand BP with `EnsLib.MsgRouter.RoutingEngine` plus a business "
            "rule, which has nothing to implement (that is CR-1).\n\n"
            "These classes will not be asked for again.".format(len(fresh), listed, more)
        )

    if not reviewed and not review_warranted(put, srcs):
        _trace("review_not_yet", puts=len(put))
        return  # #449: a message class and its test -- nothing the criteria can judge yet

    if not reviewed:
        if latch_seen(transcript, "REVIEW", REVIEW_SENTINEL):
            _trace("latched_review", puts=len(put))
            return  # said once, and the escape hatch was used
        _trace("blocking_no_review", put=len(put))
        latch_record(transcript, "REVIEW", REVIEW_SENTINEL)
        block(
            "REVIEW",
            "The conformance pass has not run. This session authored {} interop class(es), and "
            "nothing has checked them against the seventeen criteria.\n\n"
            "Run it now:\n"
            "  Agent(subagent_type=\"iris-interop-skills:conformance-reviewer\")\n"
            "    — the full pass; re-verifies tests through the real iris_test rather than "
            "trusting a self-graded [SqlProc], which is CR-7.\n"
            "    It MAY RUN IN THE BACKGROUND whatever you pass. A reviewer that has only been "
            "launched has not reviewed anything yet, and this gate counts the verdict, not the "
            "launch: if you get the \"Async agent launched\" notice, end your turn with one "
            "line, act on the findings when the <task-notification> arrives, and do not declare "
            "done before it — this gate reads that notification as the verdict. (If you set "
            "the flag, send a JSON boolean, run_in_background: false — never the string "
            "\"false\".)\n"
            "  or Skill(iris-interop-skills:conformance-review) to review inline.\n\n"
            "If the criteria genuinely do not apply here, say so and stop again — this will not "
            "fire again for the same classes. It fires again only if you write NEW classes into "
            "IRIS without reviewing them.".format(len(put))
            + _ccr_put_list(bool(ccr_put), ccr_put)
        )


if __name__ == "__main__":
    main()
