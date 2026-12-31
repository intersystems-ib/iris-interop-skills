#!/usr/bin/env python3
"""Regression tests for the two blocking hooks.

Both defects fixed in #122 and #124 shipped for many releases and were found by reading
code and by a corpus sweep — neither was caught by a test, because there were none. Every
case below is one that was WRONG before its fix, plus the controls proving the fix did not
simply make the hook quieter.

A silent gate and a working gate are indistinguishable from the outside, so the positive
controls matter more than the negative ones. Run from the repo root:

    python3 scripts/test_hooks.py
"""
import io, json, os, subprocess, sys, tempfile, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GATE = os.path.join(ROOT, "hooks", "interop_conformance_gate.py")
STOP = os.path.join(ROOT, "hooks", "conformance_stop_gate.py")
sys.path.insert(0, os.path.join(ROOT, "hooks"))
import conformance_stop_gate as g  # noqa: E402
import iis_scope  # noqa: E402

NOW = time.time()
failures = []


def run_hook(script, payload):
    """DENY/ALLOW, with a crash reported as a crash.

    Merging stderr into stdout here would score a Python traceback as a deny, which makes
    a broken hook look like a working one. Keep the streams apart.
    """
    p = subprocess.run([sys.executable, script], input=json.dumps(payload),
                       capture_output=True, text=True)
    if p.returncode != 0 or p.stderr.strip():
        return "CRASH: " + (p.stderr.strip().splitlines()[-1][:120] if p.stderr.strip() else "rc")
    return "DENY" if p.stdout.strip() else "ALLOW"


def check(name, want, got):
    ok = want == got
    if not ok:
        failures.append(name)
    print("  {:<38}{:<16}{:<16}{}".format(name, want, got, "ok" if ok else "** MISMATCH"))


# --------------------------------------------------------------------------- #124
def doc(name, content, **extra):
    return {"tool_name": "mcp__iris__iris_doc",
            "tool_input": dict({"name": name, "content": content}, **extra)}


print("\n#124  interop_conformance_gate — adapter rule")
print("  {:<38}{:<16}{:<16}{}".format("case", "want", "got", ""))

CASES = [
    ("non-conformant BS", "DENY",
     doc("Demo.BS.FileIn.cls", "Class Demo.BS.FileIn Extends EnsLib.File.InboundAdapter\n{\n}")),
    ("the fixing rewrite", "ALLOW",
     doc("Demo.BS.FileIn.cls", 'Class Demo.BS.FileIn Extends Ens.BusinessService\n{\n'
                               'Parameter ADAPTER = "EnsLib.File.InboundAdapter";\n}')),
    ("author's own adapter", "ALLOW",
     doc("Demo.Adapter.MyIn.cls", "Class Demo.Adapter.MyIn Extends EnsLib.File.InboundAdapter\n{\n}")),
    # was DENY: looks_bs_bo scanned every segment, so a .BO. PACKAGE tripped it
    ("real adapter under a .BO. package", "ALLOW",
     doc("HS.Local.BO.Adapter.MyOutboundAdapter.cls",
         "Class HS.Local.BO.Adapter.MyOutboundAdapter Extends EnsLib.HTTP.OutboundAdapter\n{\n}")),
    # was DENY: the regex was unanchored and matched inside a /// comment
    ("conformant class, comment names it", "ALLOW",
     doc("Demo.BO.Http.cls",
         "/// Business Operation. Extends Ens.BusinessOperation; do NOT Extends "
         "EnsLib.HTTP.OutboundAdapter.\nClass Demo.BO.Http Extends Ens.BusinessOperation\n{\n"
         'Parameter ADAPTER = "EnsLib.HTTP.OutboundAdapter";\n}')),
    # was DENY: content was matched against the union of every name in the call
    ("multi-doc put, names unioned", "ALLOW",
     {"tool_name": "iris_doc",
      "tool_input": {"names": ["Demo.Adapter.MyIn.cls", "Demo.BS.Other.cls"],
                     "content": "Class Demo.Adapter.MyIn Extends EnsLib.File.InboundAdapter\n{\n}"}}),
    # was ALLOW: the bypass. `[A-Za-z0-9_.%]*` cannot cross the `(`
    ("parenthesized single superclass", "DENY",
     doc("Demo.BS.FileIn.cls", "Class Demo.BS.FileIn Extends (EnsLib.File.InboundAdapter)\n{\n}")),
    # was ALLOW: and this is the form skills/dicom/SKILL.md:172 teaches for a BS class
    ("parenthesized multi superclass", "DENY",
     doc("Demo.BS.FileIn.cls",
         "Class Demo.BS.FileIn Extends (Ens.BusinessService, EnsLib.File.InboundAdapter)\n{\n}")),
    ("the plugin's own DICOM example", "ALLOW",
     doc("DICOM.BS.RESTService.cls",
         "Class DICOM.BS.RESTService Extends (Ens.BusinessService, %CSP.REST)\n{\n}")),
    ("BO named .Operation. (rule 1)", "DENY",
     doc("Demo.Operation.Send.cls", "Class Demo.Operation.Send Extends Ens.BusinessOperation\n{\n}")),
    ("lowercase class/extends", "DENY",
     doc("Demo.BS.FileIn.cls", "class Demo.BS.FileIn extends EnsLib.File.InboundAdapter\n{\n}")),
]
for name, want, payload in CASES:
    check(name, want, run_hook(GATE, payload))


# --------------------------------------------------------------------------- #122
def iso(off):
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(NOW + off))


def rec(off, tool, inp):
    return json.dumps({"timestamp": iso(off),
                       "message": {"content": [{"type": "tool_use", "name": tool, "input": inp}]}})


def rec_id(off, tool, inp, tuid):
    return json.dumps({"timestamp": iso(off),
                       "message": {"content": [{"type": "tool_use", "name": tool,
                                                "input": inp, "id": tuid}]}})


def res(off, tuid, content, is_error=False):
    b = {"type": "tool_result", "tool_use_id": tuid, "content": content}
    if is_error:
        b["is_error"] = True
    return json.dumps({"timestamp": iso(off), "message": {"content": [b]}})


def transcript(lines):
    fd, p = tempfile.mkstemp(suffix=".jsonl")
    with os.fdopen(fd, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    return p


def stop(tpath, cwd, **extra):
    p = subprocess.run([sys.executable, STOP],
                       input=json.dumps(dict({"transcript_path": tpath, "cwd": cwd}, **extra)),
                       capture_output=True, text=True)
    if p.returncode != 0 or p.stderr.strip():
        return "CRASH: " + (p.stderr.strip().splitlines()[-1][:120] if p.stderr.strip() else "rc")
    if not p.stdout.strip():
        return "ALLOW"
    if "IIS-STOP-CR12" in p.stdout:
        return "BLOCK/orphan"
    if "IIS-STOP-CR15" in p.stdout:
        return "BLOCK/cr15"
    return "BLOCK/no-review"


def clear(t):
    lp = g._latch_path(t)
    if lp and os.path.exists(lp):
        os.remove(lp)


print("\n#122  conformance_stop_gate — recency bound and once-per-session latch")
print("  {:<38}{:<16}{:<16}{}".format("case", "want", "got", ""))

work = tempfile.mkdtemp()
os.makedirs(os.path.join(work, "src", "Demo", "BS"), exist_ok=True)
with open(os.path.join(work, "src", "Demo", "BS", "Live.cls"), "w") as fh:
    fh.write("Class Demo.BS.Live {}")

PUT_LIVE = {"mode": "put", "name": "Demo.BS.Live.cls", "content": "Class Demo.BS.Live {}"}
PUT_GHOST = {"mode": "put", "name": "Demo.BO.Ghost.cls", "content": "Class Demo.BO.Ghost {}"}

t = transcript([rec(-300, "iris_doc", PUT_LIVE)])
clear(t)
check("live put, on disk, unreviewed", "BLOCK/no-review", stop(t, work))
check("same work, next turn (latched)", "ALLOW", stop(t, work))

t = transcript([rec(-300, "iris_doc", PUT_GHOST)])
clear(t)
check("live put, not on disk (CR-12)", "BLOCK/orphan", stop(t, work))

# The reviewer call now needs its RESULT, because a launched agent is not a finished one
# (#401). This fixture used to model only the tool_use, which is the launched-only case the
# new rule deliberately treats as not-reviewed -- so it was renamed to what it actually is
# and given a sibling that carries a real result.
t = transcript([rec_id(-300, "iris_doc", PUT_LIVE, "tu_live"),
                res(-299, "tu_live", [{"type": "text", "text": json.dumps(
                    {"name": "Demo.BS.Live.cls", "open_uri": "isfs://APP/Demo.BS.Live.cls",
                     "storage_stripped": False, "success": True})}]),
                rec_id(-200, "Agent",
                       {"subagent_type": "iris-interop-skills:conformance-reviewer"}, "tu_rev"),
                res(-199, "tu_rev", "CR-1 ok. CR-12 ok. No findings.")])
clear(t)
check("live put, reviewer RAN", "ALLOW", stop(t, work))

# the seventeen-firing bug: yesterday's classes gating today's turns
t = transcript([rec(-26 * 3600, "iris_doc", PUT_GHOST), rec(-300, "Bash", {"command": "echo"})])
clear(t)
check("put 26h ago, long gap since", "ALLOW", stop(t, work))

# ...but a long CONTINUOUS session is not a previous session and must still gate
lines = [rec(-6 * 3600, "iris_doc", PUT_GHOST)]
lines += [rec(-6 * 3600 + i * 1800, "Bash", {"command": "echo"}) for i in range(1, 12)]
t = transcript(lines)
clear(t)
check("6h continuous session, no gap", "BLOCK/orphan", stop(t, work))

# a latch must not swallow work that arrived after it fired
t = transcript([rec(-300, "iris_doc", PUT_GHOST)])
clear(t)
stop(t, work)
with open(t, "a") as fh:
    fh.write(rec(-100, "iris_doc", {"mode": "put", "name": "Demo.BO.Second.cls",
                                    "content": "Class Demo.BO.Second {}"}) + "\n")
check("new class after a firing", "BLOCK/orphan", stop(t, work))

t = transcript([rec(-300, "iris_doc", PUT_GHOST)])
clear(t)
check("stop_hook_active short-circuits", "ALLOW", stop(t, work, stop_hook_active=True))

check("unreadable transcript", "ALLOW", stop(transcript(["{not json"]), work))

# --------------------------------------------------------------------------- #157
# A put that src_before_iris BLOCKED is not a class written into IRIS. The two
# "must still fire" rows are the load-bearing half: excluding every is_error
# would turn this false positive into a FALSE NEGATIVE and switch CR-12 off for
# exactly the orphaned work it exists to catch. Bodies are the real shapes taken
# from 37 transcript specimens, not invented ones.
print("\n#157  conformance_stop_gate — a put counts only if it reached IRIS")
print("  {:<38}{:<16}{:<16}{}".format("case", "want", "got", ""))

BLOCKED = ("Source-of-truth: `Demo.BO.Ghost` would exist only in the IRIS namespace. "
           "No file for it was found under this project, and the namespace is not "
           "version-controlled, not reviewable, and does not survive the instance.")
STORAGE = json.dumps({"error": "The class content includes an explicit Storage definition. "
                               "Writing it via iris_doc would strip the Storage block."})
# The real C shape, key-for-key from all 9 specimens in the corpus: it carries an
# "error" key ALONGSIDE the compile markers. An invented fixture without "error"
# passes for the wrong reason -- it falls through the final return instead of
# exercising REACHED_IRIS_KEYS, and a mutant that deletes that check survives.
COMPILE_FAIL = json.dumps({"compile_console": ["Compiling class Demo.BO.Ghost",
                                               "Skipping class Demo.BO.Ghost"],
                           "compile_errors": ["ERROR #5373: Class 'X' does not exist"],
                           "compiled": False, "open_uri": "isfs://APP/Demo.BO.Ghost.cls",
                           "storage_stripped": False,
                           "error": "Compilation failed", "name": "Demo.BO.Ghost.cls"})
OK_PUT = [{"type": "text", "text": json.dumps(
    {"name": "Demo.BO.Ghost.cls", "open_uri": "isfs://APP/Demo.BO.Ghost.cls",
     "storage_stripped": False, "success": True})}]

for label, body, err, want in [
        ("A  src_before_iris blocked the put", BLOCKED,      True,  "ALLOW"),
        ("B  MCP refused it (storage guard)",  STORAGE,      True,  "ALLOW"),
        ("C  stored, compile failed",          COMPILE_FAIL, True,  "BLOCK/orphan"),
        ("D  put succeeded",                   OK_PUT,       False, "BLOCK/orphan")]:
    t = transcript([rec_id(-300, "iris_doc", PUT_GHOST, "tu_1"),
                    res(-299, "tu_1", body, err)])
    clear(t)
    check(label, want, stop(t, work))

# --------------------------------------------------------------------------------------
print("\n#169  conformance_stop_gate — the CR-12 remedy must be RECOVERABLE")
print("  {:<38}{:<16}{:<16}{}".format("case", "want", "got", ""))

# The demand used to name the requirement ("write it to disk with the same content that
# is in IRIS") and never the route, so the only way to comply for a class that does not
# exist was to invent one. These assert the route is named, because the route is what
# makes the instruction unfabricatable -- iris_doc(mode=get) cannot return source for a
# class that was never there.
#
# COVERAGE, stated here because a clean run reads like more than it is: this checks the
# SPELLING of the remedy, not that an agent follows it. It cannot see whether the file
# an agent writes actually came from the namespace. What it does guarantee is that the
# instruction can never silently drift back to the unfabricatable-free form (#169).


def stop_reason(tpath, cwd, **extra):
    p = subprocess.run([sys.executable, STOP],
                       input=json.dumps(dict({"transcript_path": tpath, "cwd": cwd}, **extra)),
                       capture_output=True, text=True)
    if p.returncode != 0 or not p.stdout.strip():
        return ""
    return json.loads(p.stdout)["reason"]


t = transcript([rec(-300, "iris_doc", PUT_GHOST)])
clear(t)
reason = stop_reason(t, work)

# Two DISTINCT strings, because the route appears twice and one `in reason` test is
# satisfied by either. A first draft asserted only "iris_doc(mode=get" and a mutant that
# deleted the entire numbered-step block SURVIVED -- the per-class lines carried it.
check("numbered step names the route", True, "1. iris_doc(mode=get" in reason)
check("per-class line carries the route", True,
      'iris_doc(mode=get, name="Demo.BO.Ghost.cls")' in reason)
check("names the absent-class outcome", True, "not in the namespace" in reason)
# A pin on the exact pre-#169 wording, not a general property: no grep can express "does
# not tell the agent to write a file without saying where the content comes from".
check("no longer says only `write it to`", False, "write it to src/" in reason)
# Positive control: the reason is non-empty and really is the CR-12 branch, so the four
# assertions above are reading text that exists rather than passing on an empty string.
check("positive control — CR-12 branch fired", True,
      reason.startswith("[IIS-STOP-CR12] CR-12"))

# --------------------------------------------------------------------------------------
print("\n#162  every gate and guard message carries a stable marker")
print("  {:<38}{:<16}{:<16}{}".format("case", "want", "got", ""))

# A corpus can only count gate activity by grepping the message text, so every reword has
# silently degraded a measurement. The concrete cost, measured by the testsuite session:
# their parser was blind from plugin 1.6.0 through 1.8.8 -- EIGHT releases -- because their
# pattern said "an interop component" and the hook says "the interop component". One word,
# and the failure reads as "the gate did not fire", which is silence, which nothing notices.
#
# So markers are PREPENDED and the prose is left byte-identical. That is the whole design:
# a prefix cannot break an unanchored downstream search, so the marker can land in one
# release and detectors can migrate to it in their own time, with no window where the old
# pattern has stopped matching and the new one has not started.
#
# COVERAGE: this checks that a marker is EMITTED and is unique. It cannot check that the
# marker means what it says, and it is not evidence about how often any rule fires.
import ast as _ast, glob as _glob, re as _re

_markers, _unmarked = {}, []
for _path in sorted(_glob.glob(os.path.join(ROOT, "hooks", "*.py"))):
    _fn = os.path.basename(_path)
    _src = io.open(_path, encoding="utf-8").read()
    _tree = _ast.parse(_src)
    # The prefix is read out of the module's own deny()/block() body rather than hardcoded
    # here, so uniqueness is checked on the marker that is actually EMITTED. Two hooks may
    # legitimately share a rule name ("NAME") under different prefixes; they may not share
    # a full marker, because a corpus cannot tell those apart.
    _prefix = ""
    for _node in _tree.body:
        if isinstance(_node, _ast.FunctionDef) and _node.name in ("deny", "block"):
            for _sub in _ast.walk(_node):
                if isinstance(_sub, _ast.Constant) and isinstance(_sub.value, str) \
                        and _sub.value.startswith("[IIS-"):
                    _prefix = _sub.value
    # (a) deny()/block() call sites must pass a rule literal as their first argument.
    for _node in _ast.walk(_tree):
        if not isinstance(_node, _ast.Call) or not isinstance(_node.func, _ast.Name):
            continue
        if _node.func.id not in ("deny", "block") or not _node.args:
            continue
        _first = _node.args[0]
        if isinstance(_first, _ast.Constant) and isinstance(_first.value, str) \
                and _re.fullmatch(r"[A-Z0-9]+(-[A-Z0-9]+)*", _first.value):
            _markers.setdefault(_prefix + _first.value + "]", []).append(
                "%s:%d" % (_fn, _node.lineno))
        else:
            _unmarked.append("%s:%d  %s()" % (_fn, _node.lineno, _node.func.id))
    # (b) a PostToolUse guard carries its marker as a module constant instead.
    for _node in _tree.body:
        if isinstance(_node, _ast.Assign) and any(
                isinstance(t, _ast.Name) and t.id == "MARKER" for t in _node.targets):
            _lit = getattr(_node.value, "value", None)
            _markers.setdefault(str(_lit), []).append("%s:%d" % (_fn, _node.lineno))
    # A COMMENT MUST NOT SATISFY A GUARD ABOUT CODE. The first version of this line asked only
    # whether the string "MARKER" appeared anywhere in the file, and #410 walked straight through
    # it: interop_conformance_gate.py gained an additionalContext emitter with a HARDCODED marker
    # literal, and the check passed because an unrelated comment two hundred lines away said
    # "See MARKERS below". Strip comments first, then require an actual assignment or a use of the
    # shared constant.
    _code = "\n".join(l.split("#", 1)[0] for l in _src.splitlines())
    if "additionalContext" in _code and not (
            _re.search(r"^\s*MARKER\s*=", _code, _re.M) or "iis_scm.MARKER" in _code):
        _unmarked.append("%s  emits additionalContext with no MARKER constant "
                         "(a hardcoded literal or a comment does not count)" % _fn)

_dupes = ["%s at %s" % (k, ", ".join(v)) for k, v in sorted(_markers.items()) if len(v) > 1]
check("every deny/block/guard site is marked", 0, len(_unmarked))
check("no marker is used twice", 0, len(_dupes))
for _bad in _unmarked + _dupes:
    print("          - {}".format(_bad))
# A clean list is not evidence until it is non-empty: nine sites exist, and an AST walk that
# silently matched nothing would also report zero unmarked. This is the control.
check("positive control — sites were actually found", True, len(_markers) >= 15)

print("\n  marker inventory (enumerated, not filtered — see #131):")
for _m, _where in sorted(_markers.items()):
    print("    {:<28} {}".format(_m, ", ".join(_where)))

# --------------------------------------------------------------------------------------
# Source-level checks prove the literal is PRESENT; they do not prove it reaches the
# output. These two run the gate for real and read the emitted reason, which is the only
# thing a corpus ever sees.
def gate_reason(payload):
    p = subprocess.run([sys.executable, GATE], input=json.dumps(payload),
                       capture_output=True, text=True)
    if p.returncode != 0 or not p.stdout.strip():
        return ""
    return json.loads(p.stdout)["hookSpecificOutput"]["permissionDecisionReason"]


_emitted = gate_reason(
    doc("Demo.BS.FileIn.cls", "Class Demo.BS.FileIn Extends EnsLib.File.InboundAdapter\n{\n}"))
check("marker reaches the emitted reason", True, _emitted.startswith("[IIS-CG-ADAPTER] "))
check("and the keyed prose survives it", True,
      bool(_re.search(r"must Extend Ens\.BusinessService", _emitted)))

print("\n#162  the prose downstream detectors key on is UNCHANGED")
print("  {:<38}{:<16}{:<16}{}".format("case", "want", "got", ""))

# Pinned from iris-interop-skills-test `src/iist/grading/taxonomy.py` GATE_PATTERN_STRINGS.
# That repo greps these literals out of hook output. They are recorded HERE so that a future
# reword sees the cost before making it, rather than discovering it as eight releases of
# silence. This is a COUPLING, not a style rule: if one of these must change, tell that
# session first and let the marker-keyed detector land ahead of the change.
for _label, _pat, _fn in [
        ("naming-convention",         r"Naming convention:",                          "interop_conformance_gate.py"),
        ("adapter-extended-directly", r"must Extend Ens\.BusinessService",            "interop_conformance_gate.py"),
        ("load-via-iris_execute",     r"Loading/compiling classes through iris_execute", "interop_conformance_gate.py"),
        ("tdd-without-test",          r"TDD: you just wrote the interop component",   "tdd_enforcement.py"),
        ("source-of-truth",           r"Source-of-truth:",                            "src_before_iris.py"),
        ("source-drift",              r"Source drift:",                               "src_drift_guard.py")]:
    _src = io.open(os.path.join(ROOT, "hooks", _fn), encoding="utf-8").read()
    check(_label, True, bool(_re.search(_pat, _src)))
# Negative control: their shipped pattern for the TDD rule said "an interop component" and
# never matched any release from 1.6.0 to 1.8.8. Pinning the wrong string is the failure this
# section exists to prevent, so assert the wrong one does NOT match.
check("negative control — \"an\" must not match", False,
      bool(_re.search(r"TDD: you just wrote an interop component",
                      io.open(os.path.join(ROOT, "hooks", "tdd_enforcement.py"),
                              encoding="utf-8").read())))

# --------------------------------------------------------------------------------------
# #180  CR-6 keys off the production WIRING, not one class's keywords.
#
# The violation is created by an edit to a DIFFERENT component than the one that ends up
# wrong: a generic router is correct until an HL7 service is pointed at it, and nothing
# re-checks the router at that moment. A green end-to-end test cannot see it either, since
# the generic engine transports EnsLib.HL7.Message perfectly well.
#
# The two NEGATIVE cases carry the weight here. A naive "file mentions EnsLib.HL7 and also
# mentions EnsLib.MsgRouter.RoutingEngine" grep fires on both of them, and both are correct
# productions — an HL7 flow and a generic router coexisting without being wired together is
# the normal shape of a two-input production. A check that flagged those would be turned off
# within a week, which is the failure mode worth testing for.
import conformance_prescan as _cp  # noqa: E402

_ITEMS = {
    "hl7_bs":     '<Item Name="BS.AdtIn" ClassName="EnsLib.HL7.Service.FileService">'
                  '<Setting Target="Host" Name="TargetConfigNames">{tgt}</Setting></Item>',
    "recmap_bs":  '<Item Name="BS.Censo" ClassName="EnsLib.RecordMap.Service.FileService">'
                  '<Setting Target="Host" Name="TargetConfigNames">Router.Main</Setting></Item>',
    "generic":    '<Item Name="Router.Main" ClassName="EnsLib.MsgRouter.RoutingEngine"/>',
    "hl7_router": '<Item Name="Router.Main" ClassName="EnsLib.HL7.MsgRouter.RoutingEngine"/>',
    "hl7_bo":     '<Item Name="BO.AdtOut" ClassName="EnsLib.HL7.Operation.FileOperation"/>',
}


def prod(*chunks):
    return ("Class Demo.Production Extends Ens.Production\n{\nXData ProductionDefinition\n{\n"
            '<Production Name="Demo.Production">' + "".join(chunks) + "</Production>\n}\n}")


# ── #331 / #332 ─────────────────────────────────────────────────────────────────────────────
#
# CR-15 and the comment leak. The two NEGATIVE-turned-POSITIVE cases carry the weight: before
# code_only(), a `none_of` escape was satisfied by a COMMENT, so a hand BP documented as "unlike a
# BPL, this class ..." switched off the very criterion written for it. That phrasing is not a freak
# case, it is what someone writing a deliberate hand BP actually types.
_BP_HEAD = "Class Demo.BP.FanOut Extends Ens.BusinessProcess\n{\n"
_SEND = '    Set tSC = ..SendRequestAsync("BO.Target", tReq)\n'
_ONRESP = "Method OnResponse(request, ByRef response, callrequest, callresponse, pCompletionKey) As %Status\n{\n    Quit $$$OK\n}\n"

def _cr(src, cid):
    # all_hits, not checks_for: CR-15 moved from CHECKS to STRUCTURAL when it was escalated
    # (#331), and reading only checks_for would have turned these six cases into no-ops that
    # still printed "ok". all_hits is what main() itself calls.
    return any(h.startswith(cid + " ") for h in _cp.all_hits(src))


print("\n#332  CR-15 fires on a hand BP with SendRequestAsync and no OnResponse")
print("  {:<52}{:<10}{:<10}{}".format("case", "want", "got", ""))

for _label, _src, _want in [
    # POSITIVE: the measured shape. Ens.BusinessProcess.OnResponse is
    # `Quit $$$EnsError($$$NotImplemented)`, so every reply is #5003.
    ("hand BP, SendRequestAsync, no OnResponse",
     _BP_HEAD + "Method OnRequest(request, ByRef response) As %Status\n{\n" + _SEND + "    Quit $$$OK\n}\n}", True),
    # NEGATIVE: overrides OnResponse. The whole point of the criterion is satisfied.
    ("hand BP that DOES override OnResponse",
     _BP_HEAD + "Method OnRequest(request, ByRef response) As %Status\n{\n" + _SEND + "    Quit $$$OK\n}\n" + _ONRESP + "}", False),
    # NEGATIVE: a BPL generates its own OnResponse -- measured, its body opens
    # `If %compiledclass.Name="Ens.BusinessProcessBPL" Quit $$$OK`.
    ("a BPL subclass",
     "Class Demo.BP.Flow Extends Ens.BusinessProcessBPL\n{\n" + _SEND + "}", False),
    # NEGATIVE: no async call at all -- a synchronous BP has no replies to handle.
    ("hand BP using SendRequestSync only",
     _BP_HEAD + '    Set tSC = ..SendRequestSync("BO.Target", tReq, .tRsp)\n}', False),
    # THE LEAK, as a POSITIVE. A comment naming BPL must NOT exempt the class.
    ("hand BP whose COMMENT mentions Ens.BusinessProcessBPL",
     "/// Unlike Ens.BusinessProcessBPL, this class is written by hand on purpose.\n"
     + _BP_HEAD + "Method OnRequest(request, ByRef response) As %Status\n{\n" + _SEND + "    Quit $$$OK\n}\n}", True),
    # THE LEAK AGAIN, on the other escape: a comment mentioning OnResponse is not an override.
    ("hand BP whose COMMENT mentions OnResponse",
     _BP_HEAD + "/// A real one would need Method OnResponse here.\n"
     + "Method OnRequest(request, ByRef response) As %Status\n{\n" + _SEND + "    Quit $$$OK\n}\n}", True),
]:
    check(_label, _want, _cr(_src, "CR-15"))

# --------------------------------------------------------------------------------------
print("\n#331  pResponseRequired is read PER CALL SITE, because CR-15 now blocks")
print("  {:<52}{:<10}{:<10}{}".format("case", "want", "got", ""))

# CR-15 was two regexes while it was advisory. Escalating it to the Stop gate made one
# question load-bearing: `SendRequestAsync`'s signature is `pResponseRequired:%Boolean=1`, so
# passing 0 is a legal fire-and-forget call that never invokes OnResponse. Measured on IRIS
# for Health 2026.1, three hand BPs in one production, one message each:
#
#   pResponseRequired   OnResponse   Event Log                             reached the BO
#   default (1)         absent       ERROR #5003 / <Ens>ErrBPTerminated    yes
#   explicit 0          absent       clean                                 yes
#   default (1)         present      clean                                 yes
#
# Row 2 is a class a regex would have BLOCKED. And the file-level escape a regex would need
# ("a 0 appears in a SendRequestAsync call") is satisfied by one such call in a class that also
# makes a default one -- the "0 AND a default call" row below, which is a real defect that a
# file-level escape would have waved through. Per call site, neither error is necessary.
#
# COVERAGE: these are text judgements about one file. Two rows are pinned to a live
# measurement (marked MEASURED); the rest are constructed shapes, and none of them is evidence
# about how often the criterion fires in real work.

def _hbp(body, extra=""):
    return "Class Demo.BP.X Extends Ens.BusinessProcess%s\n{\n%s\n}\n" % (extra, body)

_MT = "Method OnRequest(r As Ens.Request, Output p As Ens.Response) As %Status\n{\n@BODY@\n}"

def _M(body):
    return _MT.replace("@BODY@", body)

for _label, _src, _want in [
    ("MEASURED: default third arg -> #5003",
     _hbp(_M(' Quit ..SendRequestAsync("BO.Sink", r)')), "provable"),
    ("MEASURED: explicit 0 -> clean, must not block",
     _hbp(_M(' Quit ..SendRequestAsync("BO.Sink", r, 0)')), "clear"),
    ("explicit 1",
     _hbp(_M(' Quit ..SendRequestAsync("BO.Sink", r, 1)')), "provable"),
    # `f(a, b, , k)` elides the third argument, which means the default, which is 1.
    ("elided third arg is still the default",
     _hbp(_M(' Quit ..SendRequestAsync("BO.Sink", r, , "key")')), "provable"),
    # The row a file-level `none_of` regex gets WRONG: one exempt call does not exempt the file.
    ("0 AND a default call in one class",
     _hbp(_M(' Do ..SendRequestAsync("A", r, 0)\n Quit ..SendRequestAsync("B", r)')), "provable"),
    # Undecidable from this file -> advisory, never a block.
    ("variable third arg is not decidable",
     _hbp(_M(' Quit ..SendRequestAsync("A", r, tNeedReply)')), "possible"),
    ("macro third arg is not decidable",
     _hbp(_M(' Quit ..SendRequestAsync("A", r, ..#WANTREPLY)')), "possible"),
    ("OnResponse present",
     _hbp((_M(' Quit ..SendRequestAsync("A", r)')) + "\n" + _ONRESP), "clear"),
    # An Abstract class is never a production item, so it cannot fail at run time. The blind
    # spot this leaves (a concrete subclass extends the BASE, so it never matches HAND_BP) is
    # written down in cr15_verdict's docstring rather than papered over.
    ("Abstract base is never instantiated",
     _hbp(_M(' Quit ..SendRequestAsync("A", r)'), extra=" [ Abstract ]"), "clear"),
    ("no SendRequestAsync at all", _hbp(_M(" Quit $$$OK")), "clear"),
    ("a BPL generates its own OnResponse",
     "Class Demo.BP.F Extends Ens.BusinessProcessBPL\n{\nXData BPL {}\n}", "clear"),
    # The parser, in the two ways ObjectScript breaks a naive comma split.
    ("a comma inside a quoted argument",
     _hbp(_M(' Quit ..SendRequestAsync("A,B", r, 0)')), "clear"),
    # `[` is the CONTAINS operator, not a bracket: counting it would unbalance the call.
    ("the contains operator inside an argument",
     _hbp(_M(' Quit ..SendRequestAsync($Select(r.Body [ "x":"A",1:"B"), r, 0)')), "clear"),
    ("a nested call whose own arg is 0",
     _hbp(_M(' Quit ..SendRequestAsync("A", ..Build(r, 0))')), "provable"),
]:
    check(_label, _want, _cp.cr15_verdict(_src))

# An unbalanced call must read as "unknown", never as "no arguments" -- which would make it
# provable, i.e. would turn a parse failure into a block.
check("an unbalanced call is unknown, not provable", "possible",
      _cp.cr15_verdict(_hbp(' Quit ..SendRequestAsync("A", r')))
check("_call_args signals None when unbalanced", True, _cp._call_args('f(a, b', 1) is None)
# positive control for the line above: the same parser on a BALANCED call returns the args,
# so "is None" is reading a real distinction rather than a function that always fails.
check("_call_args splits a balanced call", "a|b",
      "|".join(a.strip() for a in (_cp._call_args('f(a, b)', 1) or [])))

# --------------------------------------------------------------------------------------
print("\n#331  the Stop gate BLOCKS on a provable CR-15, and only on a provable one")
print("  {:<52}{:<10}{:<10}{}".format("case", "want", "got", ""))

# The escalation itself. An advisory PostToolUse warning was measured being read,
# acknowledged and stepped over (#331: two flagged classes shipped, 16 ErrBPTerminated in the
# resulting production), so the criterion needs a check at the moment work is declared done.
#
# COVERAGE: this proves the branch fires, latches, and prefers the file on disk. It does not
# prove a model obeys it -- that needs the eval pass in #102, same as CR-12.

_w15 = tempfile.mkdtemp()
os.makedirs(os.path.join(_w15, "src", "Demo", "BP"), exist_ok=True)

def _write15(name, src):
    fp = os.path.join(_w15, "src", "Demo", "BP", name + ".cls")
    with open(fp, "w") as fh:
        fh.write(src)
    return fp

_BAD = "Class Demo.BP.Bad Extends Ens.BusinessProcess\n{\n" + (_M(' Quit ..SendRequestAsync("BO.S", r)')) + "\n}\n"
_GOOD = "Class Demo.BP.Good Extends Ens.BusinessProcess\n{\n" + (_M(' Quit ..SendRequestAsync("BO.S", r)')) + "\n" + _ONRESP + "}\n"
_FIRE = "Class Demo.BP.Fire Extends Ens.BusinessProcess\n{\n" + (_M(' Quit ..SendRequestAsync("BO.S", r, 0)')) + "\n}\n"

_write15("Bad", _BAD)
_write15("Good", _GOOD)
_write15("Fire", _FIRE)

def _put15(cls, body):
    return {"mode": "put", "name": cls + ".cls", "content": body}

_t = transcript([rec(-300, "iris_doc", _put15("Demo.BP.Bad", _BAD))])
clear(_t)
check("provable CR-15 blocks", "BLOCK/cr15", stop(_t, _w15))
check("same offender next turn is latched", "ALLOW", stop(_t, _w15))

_t = transcript([rec(-300, "iris_doc", _put15("Demo.BP.Good", _GOOD))])
clear(_t)
check("OnResponse present -> not the CR-15 branch", "BLOCK/no-review", stop(_t, _w15))

# The whole reason for the call-site analysis: this class is CORRECT and must not be blocked.
_t = transcript([rec(-300, "iris_doc", _put15("Demo.BP.Fire", _FIRE))])
clear(_t)
check("pResponseRequired=0 must not block", "BLOCK/no-review", stop(_t, _w15))

# A reviewed session is not exempt: CR-15 is a proof, not a nudge, so it outranks the review.
_t = transcript([rec(-300, "iris_doc", _put15("Demo.BP.Bad", _BAD)),
                 rec(-200, "Agent", {"subagent_type": "iris-interop-skills:conformance-reviewer"})])
clear(_t)
check("a review does not excuse a provable CR-15", "BLOCK/cr15", stop(_t, _w15))

# SOURCE SELECTION, both directions. The file on disk wins over the content that was put --
# otherwise fixing the file and not re-putting it leaves a demand that cannot be satisfied.
_t = transcript([rec(-300, "iris_doc", _put15("Demo.BP.Good", _BAD.replace("Demo.BP.Bad", "Demo.BP.Good")))])
clear(_t)
check("disk (fixed) beats put content (broken)", "BLOCK/no-review", stop(_t, _w15))

_t = transcript([rec(-300, "iris_doc", _put15("Demo.BP.Bad", _GOOD.replace("Demo.BP.Good", "Demo.BP.Bad")))])
clear(_t)
check("disk (broken) beats put content (fixed)", "BLOCK/cr15", stop(_t, _w15))

# CR-12 is a precondition, not a peer: a class with no file cannot be read, so the orphan
# branch must come first rather than this one guessing from the namespace copy.
_t = transcript([rec(-300, "iris_doc", _put15("Demo.BP.Nowhere", _BAD.replace("Demo.BP.Bad", "Demo.BP.Nowhere")))])
clear(_t)
check("an orphan is CR-12 first, not CR-15", "BLOCK/orphan", stop(_t, _w15))

# ---- the reason text ----
# Same reasoning as #169: no grep can express "does not hand the agent a one-character
# bypass", so the pin is on the exact strings. pResponseRequired=0 IS a documented exemption
# (conformance-review/SKILL.md), and it must NOT appear here: naming it in a denial turns a
# semantic decision -- request/reply vs fire-and-forget -- into the cheapest way out.
_t = transcript([rec(-300, "iris_doc", _put15("Demo.BP.Bad", _BAD))])
clear(_t)
_r15 = stop_reason(_t, _w15)
check("positive control — the CR-15 branch fired", True, _r15.startswith("[IIS-STOP-CR15] CR-15"))
check("names the offending class", True, "Demo.BP.Bad" in _r15)
check("names the runtime failure, not the criterion", True, "ERROR #5003: Not implemented" in _r15)
check("names the OnResponse override as the fix", True, "Method OnResponse(request As Ens.Request" in _r15)
check("names the RoutingEngine alternative", True, "EnsLib.MsgRouter.RoutingEngine" in _r15)
check("says why a green flow proves nothing", True, "the data arrives" in _r15)
check("does NOT hand over pResponseRequired=0", False, "pResponseRequired=0" in _r15)

print("\n#331  a comment can no longer TRIGGER a criterion either")
print("  {:<52}{:<10}{:<10}{}".format("case", "want", "got", ""))

for _label, _src, _want in [
    # NEGATIVE: CR-5 needs Ens.Rule.Definition AND MSH:9. With MSH:9 only in prose it must not
    # fire -- measured on the bank, this was a live false positive on routing-rule-fanout.cls.
    ("CR-5 with MSH:9 only in a comment",
     "/// Routing on MSH:9 is the case this file does NOT use.\n"
     "Class Demo.RUL.Fan Extends Ens.Rule.Definition\n{\n}", False),
    # POSITIVE control: the same criterion still fires when MSH:9 is in the rule itself.
    ("CR-5 with MSH:9 in the rule body",
     "Class Demo.RUL.Fan Extends Ens.Rule.Definition\n{\n"
     '<when condition=\'HL7.{MSH:9.1}="ADT"\'/>\n}', True),
]:
    check(_label, _want, _cr(_src, "CR-5"))

# code_only is line-based on purpose: a trailing // must not truncate the line before it.
check("a trailing // does not cut the code before it", True,
      "SendRequestAsync(" in _cp.code_only('    Do ..SendRequestAsync("x")  // reply handled below\n'))

print("\n#180  CR-6 fires on the wiring, and stays quiet when nothing is wired")
print("  {:<38}{:<16}{:<16}{}".format("case", "want", "got", ""))

for _label, _src, _want in [
    # POSITIVE: the exact #180 sequence — a router built for a RecordMap flow, later given
    # an HL7 input. Both items are individually fine; the pairing is the violation.
    ("hl7 BS -> generic router", prod(_ITEMS["recmap_bs"], _ITEMS["hl7_bs"].format(tgt="Router.Main"),
                                      _ITEMS["generic"]), True),
    # POSITIVE: the router is not the first target listed.
    ("generic router 2nd in list", prod(_ITEMS["hl7_bs"].format(tgt="BO.AdtOut,Router.Main"),
                                        _ITEMS["hl7_bo"], _ITEMS["generic"]), True),
    # NEGATIVE: same wiring, correct engine. Proves the check reads ClassName, not "is there HL7".
    ("hl7 BS -> HL7 router", prod(_ITEMS["hl7_bs"].format(tgt="Router.Main"),
                                  _ITEMS["hl7_router"]), False),
    # NEGATIVE: both present, NOT wired together. The naive grep's false positive.
    ("hl7 flow + generic router, unwired", prod(_ITEMS["hl7_bs"].format(tgt="BO.AdtOut"),
                                                _ITEMS["hl7_bo"], _ITEMS["recmap_bs"],
                                                _ITEMS["generic"]), False),
    # NEGATIVE: no generic router anywhere.
    ("no generic router", prod(_ITEMS["hl7_bs"].format(tgt="Router.Main"), _ITEMS["hl7_router"]), False),
    # NEGATIVE: an ordinary class is not a production.
    ("plain class", "Class Demo.MSG.X Extends (%Persistent, Ens.Request)\n{\n}", False),
]:
    check(_label, _want, _cp.cr6_generic_router_hosting_hl7(_src))

# A parser bug must never break a Write. main() swallows exceptions from a structural check;
# assert the contract the swallow depends on -- the function returns a bool, never raises.
check("malformed XML does not raise", True,
      isinstance(_cp.cr6_generic_router_hosting_hl7('<Item Name="a" ClassName='), bool))
# #181  The drift guard: presence is not agreement.
#
# src_before_iris asks "does a file exist for this class". A put whose inline content
# DIFFERS from that file passes it, and the namespace quietly moves ahead of the tree.
# Tests run against the namespace, so the loop stays green and nothing signals the drift
# until a much later conformance byte-compare.
#
# The controls that matter are the silent ones. This guard speaks on every iris_doc(put)
# and every mutating iris_production_item, which is a high-traffic path -- a guard that
# also fired on matching content, on a get, or on a put that the SIBLING GATE had just
# denied would be noise, and noise gets hooks disabled. The blocked-put case is the
# sharpest: warning there would punish the session for respecting src_before_iris, which
# is the same inversion #157 fixed in the stop gate.
DRIFT = os.path.join(ROOT, "hooks", "src_drift_guard.py")

_CLS = "Demo.MSG.PatientReq"
_SRC_V1 = "Class Demo.MSG.PatientReq Extends (%Persistent, Ens.Request)\n{\nProperty Id As %String;\n}"
_SRC_V2 = _SRC_V1.replace("Property Id As %String;",
                          "Property Id As %String;\nProperty Nombre As %String;")
_OK_RESULT = {"open_uri": "isfs://x/Demo/MSG/PatientReq.cls", "storage_stripped": False}
_DENY_TEXT = ("[IIS-SRC-DISK] Source-of-truth: `Demo.MSG.PatientReq` would exist only in the "
              "IRIS namespace.")


def drift_out(payload, cwd):
    env = dict(os.environ, CLAUDE_PROJECT_DIR=cwd)
    p = subprocess.run([sys.executable, DRIFT], input=json.dumps(payload),
                       capture_output=True, text=True, env=env)
    if p.returncode != 0 or p.stderr.strip():
        return "CRASH: " + (p.stderr.strip().splitlines()[-1][:120] if p.stderr.strip() else "rc")
    return "WARN" if p.stdout.strip() else "SILENT"


def doc_post(mode, content, result, name=_CLS + ".cls"):
    ti = {"mode": mode, "name": name}
    if content is not None:
        ti["content"] = content
    return {"tool_name": "mcp__iris__iris_doc", "tool_input": ti, "tool_response": result}


print("\n#181  drift guard warns on divergence, and ONLY on divergence")
print("  {:<38}{:<16}{:<16}{}".format("case", "want", "got", ""))

_tmp = tempfile.mkdtemp(prefix="iis181-")
_f = os.path.join(_tmp, "src", "Demo", "MSG", "PatientReq.cls")
os.makedirs(os.path.dirname(_f))
io.open(_f, "w", encoding="utf-8").write(_SRC_V1)

for _label, _payload, _want in [
    # POSITIVE: the #181 case -- authored inline, disk still holds the older version.
    ("put differs from disk",        doc_post("put", _SRC_V2, _OK_RESULT),            "WARN"),
    # NEGATIVE: Write-then-put was followed. The whole point is that this stays quiet.
    ("put matches disk",             doc_post("put", _SRC_V1, _OK_RESULT),            "SILENT"),
    # NEGATIVE: whitespace is not drift -- CRLF and a missing final newline are editor noise.
    ("put differs only by CRLF/EOF", doc_post("put", _SRC_V1.replace("\n", "\r\n") + "\n\n",
                                              _OK_RESULT),                            "SILENT"),
    # NEGATIVE: the sibling gate denied this put. Nothing reached IRIS, so nothing drifted --
    # warning here would punish correct behaviour (#157's inversion).
    ("put blocked by src_before_iris", doc_post("put", _SRC_V2,
                                                {"is_error": True, "content": _DENY_TEXT}), "SILENT"),
    # NEGATIVE: a failed compile still STORES the document, so that one is real drift (#157 case C).
    ("put stored but compile failed", doc_post("put", _SRC_V2,
                                               {"is_error": True,
                                                "content": json.dumps({"compile_errors": ["#5373"]})}),
                                                                                       "WARN"),
    # NEGATIVE: get is the FIX direction, not the problem.
    ("mode=get",                     doc_post("get", None, _OK_RESULT),               "SILENT"),
    # NEGATIVE: no file on disk at all is src_before_iris's job, not this one.
    ("class not on disk",            doc_post("put", _SRC_V2, _OK_RESULT,
                                              name="Demo.MSG.Absent.cls"),            "SILENT"),
    # NEGATIVE: generated artefacts are exported after generation, so disk legitimately lags.
    ("generated .Record",            doc_post("put", _SRC_V2, _OK_RESULT,
                                              name="Demo.RecordMap.X.Record.cls"),    "SILENT"),
]:
    check(_label, _want, drift_out(_payload, _tmp))

# iris_production_item never writes a .cls, so NO gate sees it -- the second half of #181.
for _label, _action, _want in [
    ("production_item add",          "add",          "WARN"),
    ("production_item set_settings", "set_settings", "WARN"),
    ("production_item get_settings", "get_settings", "SILENT"),
]:
    check(_label, _want, drift_out(
        {"tool_name": "mcp__iris__iris_production_item",
         "tool_input": {"action": _action, "item": "BS.In", "production": "Demo.Production"},
         "tool_response": {"ok": True}}, _tmp))

# #401 item 2: the remedy must tell the model to VERIFY before writing. The old text was
# "iris_doc(mode=get) the production class and Write it to src/", and that is wrong while
# iris-interop-dev#408 is open -- the item tools change the namespace without saving the class,
# so `get` returns the production WITHOUT the new item and following the advice writes a stale
# production to disk. In one timed run that cost ~3 minutes: the model hand-rebuilt the XML,
# lost the &lt;/&gt; escaping and hit ErrInvalidProduction.
#
# COVERAGE: this checks the WORDING of the remedy, not that the model follows it, and not that
# #408 behaves as described. It guarantees the instruction cannot silently drift back to the
# unverified form.
_pi_reason = json.loads(subprocess.run(
    [sys.executable, DRIFT], input=json.dumps(
        {"tool_name": "mcp__iris__iris_production_item",
         "tool_input": {"action": "add", "item": "BS.In", "production": "Demo.Production"},
         "tool_response": {"ok": True}}),
    capture_output=True, text=True,
    env=dict(os.environ, CLAUDE_PROJECT_DIR=_tmp)).stdout)[
        "hookSpecificOutput"]["additionalContext"]

# Four distinct strings: one `in` test would be satisfied by any of them.
check("remedy orders a check before writing", True, "Check the returned XData" in _pi_reason)
# Tied to the step-2 phrasing on purpose: a bare "`BS.In` appears somewhere" also passed
# against the OLD text, which named the item in its first line. That made it vacuous as a
# guard of this change.
check("remedy names the item to look for", True,
      "actually contains `BS.In`" in _pi_reason)
check("remedy cites the open upstream cause", True, "iris-interop-dev#408" in _pi_reason)
check("remedy gives the on-disk fallback", True,
      "iris_production(action=update)" in _pi_reason)
check("remedy warns about the entity escaping", True, "&lt;" in _pi_reason)
# The old unverified wording must be gone, or both forms ship and the model picks one.
check("the bare get-and-write advice is gone", False,
      "the production class and Write it to `src/`" in _pi_reason)

# The marker must reach the emitted text, not merely exist in the source (the lesson the
# #162 section below records): a guard whose marker never ships is undetectable downstream.
_emitted_drift = subprocess.run(
    [sys.executable, DRIFT], input=json.dumps(doc_post("put", _SRC_V2, _OK_RESULT)),
    capture_output=True, text=True, env=dict(os.environ, CLAUDE_PROJECT_DIR=_tmp))
check("marker reaches the output", True,
      json.loads(_emitted_drift.stdout)["hookSpecificOutput"]["additionalContext"]
      .startswith("[IIS-DRIFT] "))

# --------------------------------------------------------------------------------------
# #221  IIS-CG-NAME must not fire on InterSystems' own packages, and must not fire on a READ.
#
# 4 of 4 observed denials were false positives: iris_doc(mode=get) of
# EnsLib.HL7.Service.FileService, whose middle segments are ['HL7', 'Service']. Those names
# are not ours to rename, the plugin's own skills send the model to them BY NAME, and reading
# a superclass is the documented introspection path.
#
# The mode filter is the subtle half. It is written as "skip only when mode is PRESENT and is
# not put" rather than "mode == put", because iris_compile sits in the same matcher and carries
# NO mode key: `mode == "put"` would silently switch this rule off on the one other path a
# badly named class can land on. The last two cases are that control.
print("\n#221  interop_conformance_gate — NAME is scoped to classes the model authors")
print("  {:<38}{:<16}{:<16}{}".format("case", "want", "got", ""))

def _named(name, **extra):
    return {"tool_name": "mcp__iris__iris_doc", "tool_input": dict({"name": name}, **extra)}

for _label, _want, _payload in [
        ("EnsLib read (was 4/4 false positive)", "ALLOW",
         _named("EnsLib.HL7.Service.FileService.cls", mode="get")),
        ("EnsLib put — still not ours to rename", "ALLOW",
         _named("EnsLib.RecordMap.Service.FileService.cls", mode="put")),
        ("Ens.* and %Library.* exempt too", "ALLOW",
         _named("%Library.SQLConnection.cls", mode="get")),
        ("authored .Service. put — POSITIVE CONTROL", "DENY",
         _named("Pkg.Service.Census.cls", mode="put")),
        ("authored .Service. read is not authoring", "ALLOW",
         _named("Pkg.Service.Census.cls", mode="get")),
        ("iris_compile has NO mode — must still deny", "DENY",
         {"tool_name": "mcp__iris__iris_compile",
          "tool_input": {"name": "Pkg.Service.Census.cls"}}),
]:
    check(_label, _want, run_hook(GATE, _payload))


# --------------------------------------------------------------------------------------
# #219  IIS-CG-UNDERSCORE. `_` is the concatenation operator; the compiler blames the braces.
#
# The exemptions are what keep this from being a noisy deny: a delimited member name is legal
# (GOBJ 2.6.3), and an XData body carries underscores as DATA — an HL7 schema's ADT_A01, a
# <Setting Name="Foo_Bar">. The last two cases are the false positives this rule would cause
# without mask_xdata and the quote check.
print("\n#219  interop_conformance_gate — underscore in an identifier")
print("  {:<38}{:<16}{:<16}{}".format("case", "want", "got", ""))

_UND_CLS = "Class Pkg.DT.ADT_A01ToMenuReq Extends Ens.DataTransformDTL\n{\n}"
_UND_MEM = ("Class Pkg.Tests.BS.In Extends %UnitTest.TestProduction\n{\n"
            'Parameter IN_DIR = "/data/IN/";\n}')
_UND_OK = ("Class Pkg.Tests.BS.In Extends %UnitTest.TestProduction\n{\n"
           'Parameter InDir = "/data/IN/";\n}')
_UND_DELIM = ("Class Pkg.MSG.Row Extends (%Persistent, Ens.Request)\n{\n"
              'Property "My_Property" As %String;\n}')
# NOTE ON SCOPE: an XML XData body cannot trip this rule anyway — every line starts with '<'
# and UNDERSCORE_MEMBER is anchored to a line STARTING with a member keyword. So the XML case
# below is a control, not a demonstration that masking is required. The keyword-initial case
# after it is the one mask_xdata actually earns its place on; drop the masking and it denies.
_UND_XDATA = ("""Class Pkg.HL7.Custom Extends %RegisteredObject\n{\n"""
              """XData Schema\n{\n"""
              """<Category name='Cust' base='2.5'>\n"""
              """  <MessageStructure name='ADT_A01' definition='2.5:MSH~[~ZDI~]'/>\n"""
              """  <MessageType name='ADT_A01' structure='ADT_A01'/>\n"""
              """</Category>\n}\n}""")
_UND_XDATA_KW = ("Class Pkg.UTL.Notes Extends %RegisteredObject\n{\n"
                 "XData Doc\n{\n"
                 "Method GetFoo_Bar() was renamed in 2026.1\n"
                 "Parameter OLD_NAME is no longer read\n"
                 "}\n}")

for _label, _want, _payload in [
        ("class name carries _  (the #5559 case)", "DENY", doc("Pkg.DT.X.cls", _UND_CLS)),
        ("Parameter IN_DIR", "DENY", doc("Pkg.Tests.BS.In.cls", _UND_MEM)),
        ("the fixing rewrite", "ALLOW", doc("Pkg.Tests.BS.In.cls", _UND_OK)),
        ("delimited member name is LEGAL", "ALLOW", doc("Pkg.MSG.Row.cls", _UND_DELIM)),
        ("ADT_A01 inside XData is DATA", "ALLOW", doc("Pkg.HL7.Custom.cls", _UND_XDATA)),
        ("keyword-initial line in XData is DATA", "ALLOW",
         doc("Pkg.UTL.Notes.cls", _UND_XDATA_KW)),
        ("a READ is never gated on content", "ALLOW",
         doc("Pkg.DT.X.cls", _UND_CLS, mode="get")),
]:
    check(_label, _want, run_hook(GATE, _payload))

# The Write leg (#219) — and the constraint that keeps it from denying edits to this plugin's
# OWN documentation. Every build skill here carries `Class … Extends EnsLib.…Adapter` and
# ADT_A01 inside fenced examples; without the .cls path check a Write of a SKILL.md is a deny.
print("\n#219  the Write|Edit leg is scoped to .cls paths")
print("  {:<38}{:<16}{:<16}{}".format("case", "want", "got", ""))
for _label, _want, _payload in [
        ("Write of a .cls with _  — must deny", "DENY",
         {"tool_name": "Write",
          "tool_input": {"file_path": "/w/src/Pkg/DT/X.cls", "content": _UND_CLS}}),
        ("Write of a SKILL.md quoting it — ALLOW", "ALLOW",
         {"tool_name": "Write",
          "tool_input": {"file_path": "/w/skills/x/SKILL.md",
                         "content": "Example:\n```\n" + _UND_CLS + "\n```\n"}}),
        ("Edit new_string on a .cls", "DENY",
         {"tool_name": "Edit",
          "tool_input": {"file_path": "/w/src/Pkg/DT/X.cls", "new_string": _UND_CLS}}),
        ("Write of a plain .md is untouched", "ALLOW",
         {"tool_name": "Write",
          "tool_input": {"file_path": "/w/README.md", "content": _UND_CLS}}),
]:
    check(_label, _want, run_hook(GATE, _payload))


# --------------------------------------------------------------------------------------
# #212  IIS-CG-INTROSPECT is an ADVISORY. A deny here would block CleanProduction(), the
# documented remedy for a stuck production — so the lifecycle control is the load-bearing case.
print("\n#212  hand-rolled introspection gets an advisory, never a deny")
print("  {:<38}{:<16}{:<16}{}".format("case", "want", "got", ""))

def _exec_out(code):
    """ADVISE / DENY / ALLOW — an advisory and a deny are both stdout, so read the payload."""
    p = subprocess.run([sys.executable, GATE],
                       input=json.dumps({"tool_name": "mcp__iris__iris_execute",
                                         "tool_input": {"code": code, "namespace": "NS"}}),
                       capture_output=True, text=True)
    if p.returncode != 0 or p.stderr.strip():
        return "CRASH"
    if not p.stdout.strip():
        return "ALLOW"
    out = json.loads(p.stdout)["hookSpecificOutput"]
    return "DENY" if out.get("permissionDecision") == "deny" else "ADVISE"

for _label, _want, _code in [
        ("GetProductionStatus", "ADVISE",
         "Set tSC=##class(Ens.Director).GetProductionStatus(.n,.s)"),
        ("GetHostInstance", "ADVISE", '##class(Ens.Director).GetHostInstance("BO.Send")'),
        ("EnsPortal.* is not an API", "ADVISE",
         '##class(EnsPortal.Utils).GetProductionStatus(.st)'),
        ("CleanProduction alone", "ALLOW",
         "Do ##class(Ens.Director).CleanProduction()"),
        ("StopProduction alone", "ALLOW",
         "Do ##class(Ens.Director).StopProduction(30,1)"),
        # The load-bearing one. Both in a single snippet is how the recovery ladder's remedy is
        # actually typed: check the status, then clean. Without LIFECYCLE_OK this advises on the
        # documented fix for a stuck production.
        ("status + CleanProduction together", "ALLOW",
         "Set s=##class(Ens.Director).GetProductionStatus(.n,.st)\n"
         "Do ##class(Ens.Director).CleanProduction()"),
        ("a real violation still DENIES first", "DENY",
         'Do $SYSTEM.OBJ.Load("/tmp/x.xml","ck")'),
]:
    check(_label, _want, _exec_out(_code))


# --------------------------------------------------------------------------------------
# #210  The stop gate's latch is keyed on the unresolved CONDITION, not on the body of work.
# Keyed on the body of work, writing one more class changed the key and the gate re-blocked
# for the same problem — one interruption per workbook step. And a get answering NOT_FOUND
# cancels the put, which is the evidence the CR-12 message itself asks the model to produce.
print("\n#210  stop-gate latch is per-condition, and NOT_FOUND cancels a put")
print("  {:<38}{:<16}{:<16}{}".format("case", "want", "got", ""))

check("latch stores per key, not one slot", True,
      (lambda t: (g.latch_record(t, "CR12_claimed", ["A"]),
                  g.latch_record(t, "REVIEW", g.REVIEW_SENTINEL),
                  g.latch_seen(t, "CR12_claimed", ["A"]) and
                  g.latch_seen(t, "REVIEW", g.REVIEW_SENTINEL))[-1])(
          os.path.join(tempfile.mkdtemp(), "t.jsonl")))

check("a different value is NOT latched", False,
      (lambda t: (g.latch_record(t, "CR12_claimed", ["A"]),
                  g.latch_seen(t, "CR12_claimed", ["A", "B"]))[-1])(
          os.path.join(tempfile.mkdtemp(), "t.jsonl")))

def _blk(payload, is_error=True):
    return {"is_error": is_error,
            "content": [{"type": "text", "text": json.dumps(payload)}]}

for _label, _want, _block in [
        ("NOT_FOUND is proof of absence", True,
         _blk({"success": False, "error_code": "NOT_FOUND", "error": "no such doc"})),
        ("NAMESPACE_NOT_FOUND is NOT", False,
         _blk({"success": False, "error_code": "NAMESPACE_NOT_FOUND"})),
        ("ATELIER_NOT_FOUND is NOT", False,
         _blk({"success": False, "error_code": "ATELIER_NOT_FOUND"})),
        ("a successful get is not absence", False,
         _blk({"success": True, "content": "Class X {}"}, is_error=False)),
        ("prose, not JSON, is not absence", False,
         {"is_error": True, "content": [{"type": "text", "text": "boom"}]}),
]:
    check(_label, _want, g.get_says_absent(_block))


# --------------------------------------------------------------------------- #240
# tdd_first_green.py gained an advisory red-streak counter. Two behaviours matter and neither is
# visible from reading the file: the advisory must fire ONCE at the third consecutive red (not every
# red after it), and a green that FOLLOWED reds must no longer be reported as a first-run green --
# that was a false positive on the exact flow the hook exists to encourage, found by testing the
# counter rather than by reading the code.
import tempfile as _tf, shutil as _sh

_FG = os.path.join(ROOT, "hooks", "tdd_first_green.py")


def _fg(project_dir, green, target="My.Tests.X"):
    """Run the hook and return its marker, or 'silent'."""
    if green is None:
        resp = "not json at all"
    else:
        resp = {"outcome": "passed" if green else "failed", "success": bool(green)}
    payload = {"tool_name": "iris_test", "tool_input": {"pattern": target}, "tool_response": resp}
    pr = subprocess.run([sys.executable, _FG], input=json.dumps(payload), capture_output=True,
                        text=True, env=dict(os.environ, CLAUDE_PROJECT_DIR=project_dir))
    if pr.returncode != 0 or pr.stderr.strip():
        return "CRASH"
    if not pr.stdout.strip():
        return "silent"
    try:
        ctx = json.loads(pr.stdout)["hookSpecificOutput"]["additionalContext"]
    except Exception:
        return "UNPARSEABLE"
    return ctx.split("]")[0] + "]"


print("\n#240 tdd_first_green red-streak counter")
_d = _tf.mkdtemp()
try:
    check("red 1 is silent", "silent", _fg(_d, False))
    check("red 2 is silent", "silent", _fg(_d, False))
    check("red 3 advises", "[IIS-TDD-REDLOOP]", _fg(_d, False))
    check("red 4 does not repeat", "silent", _fg(_d, False))
    check("green after reds is silent", "silent", _fg(_d, True))
    check("streak resets after green", "silent", _fg(_d, False))
    _fg(_d, False)
    check("third red advises again", "[IIS-TDD-REDLOOP]", _fg(_d, False))
finally:
    _sh.rmtree(_d, ignore_errors=True)

_d = _tf.mkdtemp()
try:
    # The detector this hook was written for must still fire: a green with NO prior red.
    check("genuine first-run green fires", "[IIS-TDD-GREEN]", _fg(_d, True, "My.Tests.Fresh"))
finally:
    _sh.rmtree(_d, ignore_errors=True)

_d = _tf.mkdtemp()
try:
    # An unparseable response must not manufacture a streak -- a schema change would otherwise
    # look like three failing runs.
    _fg(_d, None); _fg(_d, None)
    check("unparseable never advises", "silent", _fg(_d, None))
finally:
    _sh.rmtree(_d, ignore_errors=True)


# --------------------------------------------------------------------------- #243
# interop_route.py had NO tests. Three things are asserted, because the router's failures are all
# silent: a prompt that routes to nothing looks the same as a prompt with no interop content.
_ROUTE = os.path.join(ROOT, "hooks", "interop_route.py")


def _route(prompt, cwd=None):
    """The skills this prompt routes to, in order, or 'NOTHING'. `cwd`: the project dir."""
    payload = {"prompt": prompt}
    if cwd:
        payload["cwd"] = cwd
    env = {k: v for k, v in os.environ.items() if k not in ("IRIS_INTEROP_SCM", "CLAUDE_PROJECT_DIR")}
    pr = subprocess.run([sys.executable, _ROUTE], input=json.dumps(payload),
                        capture_output=True, text=True, env=env)
    if pr.returncode != 0 or pr.stderr.strip():
        return "CRASH"
    if not pr.stdout.strip():
        return "NOTHING"
    try:
        ctx = json.loads(pr.stdout)["hookSpecificOutput"]["additionalContext"]
    except Exception:
        return "UNPARSEABLE"
    return ",".join(_re.findall(r"iris-interop-skills:([a-z0-9-]+)", ctx))  # 0-9: hl7-schemas (#429)


print("\n#243 interop_route coverage")

# (a) every topic name must be a real skill, or it can never route no matter what matches.
import importlib.util as _ilu
_spec = _ilu.spec_from_file_location("_ir", _ROUTE)
_ir = _ilu.module_from_spec(_spec); _spec.loader.exec_module(_ir)
_missing = [n for n, _ in _ir.TOPICS
            if not os.path.isdir(os.path.join(ROOT, "skills", n))]
check("every topic is a real skill", "[]", str(_missing))

# (b) the routes this issue was filed about. Each was measured before the fix:
#     "Comprueba ..." routed to tdd (via the unanchored `prueba` inside `comprueba`) and a SOAP
#     prompt routed to nothing at all, because there was no soap-bo entry.
for _label, _prompt, _want in [
        ("verification prompt routes", "Comprueba que ha funcionado el envio", "message-search-debug"),
        ("SOAP prompt reaches soap-bo", "genera el cliente SOAP desde el WSDL", "soap-bo"),
        ("EN verification routes", "did it arrive? check the visual trace and the event log", "message-search-debug"),
        ("a real test prompt still routes to tdd", "escribe un test con %UnitTest", "tdd"),
        ("PKCE routes to security", "configura OAuth con PKCE", "security"),
]:
    check(_label, True, _want in _route(_prompt).split(","))

# (b2) and the OTHER half of that fix, which (b) does not detect on its own: `prueba` was
#      unanchored, so "Comprueba" matched it and a verification prompt was routed to tdd. Asserting
#      only that message-search-debug appears passes even with the old pattern, because both matched.
#      This asserts the absence, which is the only thing the anchor changed.
check("comprueba does not route to tdd", False,
      "tdd" in _route("Comprueba que ha funcionado el envio").split(","))

# (c) ranking, not declaration order, decides which topics survive MAX. message-search-debug is
#     declared 10th; a prompt that matches it three times must outrank a single incidental match on
#     an earlier topic. Without this, widening a late pattern is inert -- which is why fixes 2 and 5
#     of #243 had to land together.
_ranked = _route("visual trace, event log and message viewer for the production").split(",")
check("rank beats declaration order", True,
      bool(_ranked) and _ranked[0] == "message-search-debug")

# (d) a prompt with no interop content must stay silent rather than guess.
check("no interop content is silent", "NOTHING", _route("what is the weather like today"))


# --------------------------------------------------------------------------------------
print("\n#423  a body already in context is cited, not reloaded")
print("  {:<38}{:<16}{:<16}{}".format("case", "want", "got", ""))

# The router re-emits "load X NOW" on every matching turn. That is right on a fresh session; on a
# --resume or fix-loop the SKILL.md bodies loaded earlier are replayed into context and the
# imperative pulls a 6-9k-token body back in for nothing.
#
# transcript_path IS available to this hook: iis_scm.py records it present on PreToolUse,
# PostToolUse, Stop, SubagentStop, SessionStart and UserPromptSubmit alike, verified against 24 of
# 24 live payloads. So the suppression is evidence-based rather than a request in prose.
#
# THE TRAP THIS SUITE EXISTS FOR, and #423 names it: a dedup keyed on "have I advised this before"
# rather than "is the body present" silences the first legitimate recommendation after a topic
# change and sends the model back to blind API probing. The router's OWN output contains the
# literal "Skill(iris-interop-skills:fhir)" and is replayed in the transcript -- so a substring
# search over the transcript implements the WRONG one of those two, and (b) is the only case here
# that can tell them apart. Every other case passes either way.
#
# How large that difference is, measured on a real one-day transcript rather than on these
# fixtures: the substring form finds 12+ skills "loaded" (conformance-review named 270x,
# component-map 74x, interop 65x, and on) where exactly ONE had been. Mutation N1 of the suite
# applies that form and is killed by (b) ALONE -- so if (b) is ever deleted as redundant, nothing
# here still separates the implementation this issue asks for from the one it forbids.


def _tx(*records):
    """A transcript file holding these JSONL records; returns its path."""
    fd, _p = tempfile.mkstemp(suffix=".jsonl")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")
    return _p


def _skill_load(name):
    """What the transcript holds after Skill(iris-interop-skills:<name>) actually ran."""
    return {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "name": "Skill",
         "input": {"skill": "iris-interop-skills:" + name}}]}}


def _router_advice(name):
    """What the transcript holds after the ROUTER advised it. Advice, not a load."""
    return {"type": "user", "message": {"role": "user", "content": [
        {"type": "text", "text": "[IIS-ROUTE] This turn is about: %s. Call "
                                 "Skill(iris-interop-skills:%s) NOW, in this turn." % (name, name)}]}}


def _ctx(prompt, transcript=None):
    """The router's additionalContext for this prompt, or '' when it stays silent."""
    payload = {"prompt": prompt}
    if transcript is not None:
        payload["transcript_path"] = transcript
    pr = subprocess.run([sys.executable, _ROUTE], input=json.dumps(payload),
                        capture_output=True, text=True)
    if pr.returncode != 0 or pr.stderr.strip():
        return "CRASH"
    if not pr.stdout.strip():
        return ""
    try:
        return json.loads(pr.stdout)["hookSpecificOutput"]["additionalContext"]
    except Exception:
        return "UNPARSEABLE"


_FHIR = "build the FHIR facade"
_NOW = "Skill(iris-interop-skills:fhir) NOW"

# (a) a real load is evidence: drop the imperative, keep NAMING the skill so the model knows
#     which context to cite instead. #451: asserted on a MIXED turn (fhir loaded, dicom not),
#     because a turn whose every skill is loaded is now silent -- see (h).
_a423 = _ctx(_FHIR + " and a DICOM C-STORE feed", _tx(_skill_load("fhir")))
check("loaded body: no reload order", False, _NOW in _a423)
check("...the skill is still named", True, "iris-interop-skills:fhir" in _a423)
check("...and it says to cite it", True, "cite" in _a423.lower())
check("...the fresh one is still ordered", True, "Skill(iris-interop-skills:dicom) NOW" in _a423)
# (h) #451: every nominated skill already loaded -> nothing to say. ~40% of 225 classroom nudges
#     were this variant, and none of them asked for anything.
check("all nominated loaded: silent", "", _ctx(_FHIR, _tx(_skill_load("fhir"))))

# (b) THE DISCRIMINATOR. Only the router's own prior advice is in the transcript, so nothing was
#     loaded and the imperative must survive.
check("advice alone is not a load", True, _NOW in _ctx(_FHIR, _tx(_router_advice("fhir"))))

# (c) fail OPEN. The polarity is the OPPOSITE of iis_scm.seen_document, which returns True on
#     doubt to avoid DENYING; here "seen" means "say less", so doubt must mean "say everything".
check("no transcript_path: advises", True, _NOW in _ctx(_FHIR))
check("missing transcript: advises", True,
      _NOW in _ctx(_FHIR, os.path.join(tempfile.mkdtemp(), "absent.jsonl")))
check("unparseable transcript: advises", True, _NOW in _ctx(_FHIR, _tx({"not": "a message"})))

# (d) topic drift -- do-not-regress #1. fhir is loaded; a DICOM prompt must still be advised, or
#     the router stops doing the one job it was built for.
check("a new topic is still advised", True,
      "Skill(iris-interop-skills:dicom) NOW" in _ctx("set up DICOM C-STORE", _tx(_skill_load("fhir"))))

# (e) a same-named skill from another plugin is not ours.
check("another plugin is not ours", True,
      _NOW in _ctx(_FHIR, _tx({"type": "assistant", "message": {"role": "assistant", "content": [
          {"type": "tool_use", "name": "Skill",
           "input": {"skill": "other-plugin:fhir"}}]}})))

# (f) do-not-regress #2. Subagents get no SessionStart context AND do not inherit the parent's
#     loaded bodies, so the delegation clause must survive suppression -- and must now cover the
#     already-loaded skills too, which the old message did not: it named only what it advised.
check("subagent clause survives", True, "subagent" in _a423.lower())

# (g) a subagent's OWN transcript must not suppress for the parent. iis_scm walks
#     <transcript>/subagents/ deliberately, because a delegated EDIT is still this session's edit;
#     a delegated LOAD is not this session's load, so this must read the main file only.
_main423 = _tx(_router_advice("fhir"))
_sub423 = os.path.join(_main423[:-6], "subagents")
os.makedirs(_sub423, exist_ok=True)
with io.open(os.path.join(_sub423, "a.jsonl"), "w", encoding="utf-8") as _fh423:
    _fh423.write(json.dumps(_skill_load("fhir")) + "\n")
check("a subagent's load is not ours", True, _NOW in _ctx(_FHIR, _main423))


# --------------------------------------------------------------------------------------
print("\n#336  the iris_execute rules read CODE, not comments")
print("  {:<52}{:<10}{:<10}{}".format("case", "want", "got", ""))

# Reported with a positive control, and reproduced exactly: the same trivial `write` was ALLOWED
# on its own and DENIED with `// This comment mentions $SYSTEM.OBJ.Compile` above it. The gate's
# own docstring says it "denies only high-confidence violations (no false positives on ordinary
# code)", and this was a false positive on ordinary code.
#
# The incentive is what makes it worth fixing rather than working around: renaming the API in the
# comment makes the call pass, so the workaround is to write a LESS accurate comment — a gate for
# code quality pushing toward code that explains itself worse. It cost a real round trip.
#
# THE ALLOW DIRECTION IS THE LOAD-BEARING HALF, as the issue points out: every deny row below
# already passed before the fix. A single-direction suite would have shipped this bug.
#
# COVERAGE: this exercises the four iris_execute rules through the hook. It says nothing about
# the name/adapter/namespace rules above them, which never read the `code` string.

def _exec_verdict(code):
    """DENY / ADVISE / ALLOW for an iris_execute call — the three outcomes are distinct.

    run_hook() collapses to DENY on any stdout, and rule (3d) writes stdout to ADVISE. Scoring an
    advisory as a deny would make the (3d) rows below meaningless.
    """
    p = subprocess.run(
        [sys.executable, GATE],
        input=json.dumps({"tool_name": "mcp__iris-interop-dev__iris_execute",
                          "tool_input": {"code": code, "namespace": "FHIRTEST"}}),
        capture_output=True, text=True)
    if p.returncode != 0 or p.stderr.strip():
        return "CRASH: " + (p.stderr.strip().splitlines()[-1][:80] if p.stderr.strip() else "rc")
    if not p.stdout.strip():
        return "ALLOW"
    h = json.loads(p.stdout)
    h = h.get("hookSpecificOutput") or h
    return "DENY" if "permissionDecisionReason" in h else "ADVISE"

_W = 'write "X",!'

for _label, _code, _want in [
    # The issue's own pair, verbatim in substance.
    ("issue control: no forbidden name anywhere", 'write "CONTROL_OK ",$ZVERSION,!', "ALLOW"),
    ("issue case: the name only in a // comment",
     '// This comment mentions $SYSTEM.OBJ.Compile and nothing else does.\n' + _W, "ALLOW"),
    # Every ObjectScript comment form, since the reported one is only the first.
    ("a trailing // comment on a code line", _W + '  // avoid $SYSTEM.OBJ.Compile here', "ALLOW"),
    ("a ; comment (the classic form)", '; we do not use $SYSTEM.OBJ.Load\n' + _W, "ALLOW"),
    ("a #; preprocessor comment", '#; $SYSTEM.OBJ.Import is banned\n' + _W, "ALLOW"),
    ("a /* */ block spanning lines",
     '/* $SYSTEM.OBJ.Compile\n   is what we avoid */\n' + _W, "ALLOW"),
    # ...and the sibling rules the issue did not name, which had the same defect.
    ("(3b) a comment naming ^oddDEF", '// never Set ^oddDEF directly\n' + _W, "ALLOW"),
    ("(3b) a comment naming TextServices.SetText",
     '// not %Compiler.UDL.TextServices.SetTextFromStream\n' + _W, "ALLOW"),

    # ---- the deny direction must be untouched ----
    ("$SYSTEM.OBJ.Compile, for real", 'Do $SYSTEM.OBJ.Compile("Demo.BO.X","ck")', "DENY"),
    ("##class(%SYSTEM.OBJ).Load, for real",
     'Do ##class(%SYSTEM.OBJ).Load("/tmp/x.cls","ck")', "DENY"),
    ("TextServices.SetTextFromStream, for real",
     'Do ##class(%Compiler.UDL.TextServices).SetTextFromStream("USER","A.B",s)', "DENY"),
    ("Set ^oddDEF, for real", 'Set ^oddDEF("A.B",1)=1', "DENY"),
    ("a real call on the line AFTER a comment",
     '// a harmless note\nDo $SYSTEM.OBJ.Compile("Demo.X","ck")', "DENY"),

    # THE HAZARD THE NAIVE FIX CREATES. Cutting each line at the first `//` truncates
    # "http://example.org" and would hide the real call after it — turning this false positive
    # into a false NEGATIVE in a deny gate, which is the worse trade. Same for `;` in a string.
    ("a real call after a URL inside a string",
     'Set u="http://example.org/a" Do $SYSTEM.OBJ.Compile("Demo.X","ck")', "DENY"),
    ("a real call after a ; inside a string",
     'Set d=$Piece(x,";",1) Do $SYSTEM.OBJ.Load("/tmp/y.cls")', "DENY"),
    ("a real call after an escaped quote in a string",
     'Set q="a""b" Do $SYSTEM.OBJ.Compile("Demo.X","ck")', "DENY"),
]:
    check(_label, _want, _exec_verdict(_code))

# (3d) runs the other way: a comment could buy an EXEMPTION from the advisory. Narrower than it
# looks, and measured rather than assumed — LIFECYCLE_OK needs the DOTTED form, so a bare mention
# never exempted anything. The first draft of this claim said it did; a removal test said no.
import interop_conformance_gate as _cg  # noqa: E402

_dotted = ('// do NOT use ##class(Ens.Director).CleanProduction() here\n'
           'Set x=##class(Ens.Director).GetProductionStatus(.p,.s)')
_bare = ('// unlike CleanProduction, this only reads\n'
         'Set x=##class(Ens.Director).GetProductionStatus(.p,.s)')
check("a comment with the dotted form no longer exempts", False,
      bool(_cg.LIFECYCLE_OK.search(_cg.strip_comments(_dotted))))
check("...and it DID exempt before stripping (control)", True,
      bool(_cg.LIFECYCLE_OK.search(_dotted)))
check("a bare mention never exempted either way", False,
      bool(_cg.LIFECYCLE_OK.search(_bare)))
# The exemption must survive for a REAL lifecycle call, or (3d) becomes noise on the documented
# remedy it exists to permit.
check("a real CleanProduction call is still exempt", True,
      bool(_cg.LIFECYCLE_OK.search(_cg.strip_comments('Do ##class(Ens.Director).CleanProduction()'))))
check("(3d) still advises on a real hand-rolled probe", "ADVISE",
      _exec_verdict('Set x=##class(Ens.Director).GetProductionStatus(.p,.s)'))

# The stripper masks with SPACES and keeps newlines: CLASS_WRITE_BYPASS anchors on `(?:^|[\s:])`
# and none of these patterns use re.M, so deleting text could join tokens across a removed
# comment and change what the anchors see.
check("masking preserves length", True,
      len(_cg.strip_comments(_W + "  // x")) == len(_W + "  // x"))
check("masking preserves newlines", 3,
      _cg.strip_comments("// a\n/* b\n c */\n").count("\n"))
check("a string containing // is untouched", True,
      "http://example.org" in _cg.strip_comments('Set u="http://example.org"'))


# --------------------------------------------------------------------------------------
print("\n#342  CR-16 — a secret VALUE in a versioned file")
print("  {:<52}{:<10}{:<10}{}".format("case", "want", "got", ""))

# Both bench variants got the MECHANISM right (credentials in Ens.Config.Credentials, referenced by
# name) and leaked the value anyway — one in a `///` comment, one in an on-call `.md`, one as a
# base64'd literal pair in three files. Every one of those files elsewhere stated the correct rule
# about writing documents. So the criterion has to see comments and has to see .md.
#
# THE NARROW SHAPES ARE THE POINT. Measured over 267 repo files: the four shapes below are 0 false
# positives, while the OBVIOUS detector — anything named `password` assigned a literal — is 7 of 7
# false positives, all of them `Password = pPassword`, which is the correct pattern. A criterion that
# fires on the right answer gets switched off, so the broad form is deliberately not used and the
# rows below pin both directions.

for _label, _src, _want in [
    ("leak: literal user:pass inside Base64Encode",
     'Do h.SetHeader("Authorization","Basic "_$SYSTEM.Encryption.Base64Encode("app:pw2026"))', True),
    ("leak: literal passed to SetupCredential",
     "Do ##class(D.UTL.B).SetupCredential(\"cocina_pwd_2026\")", True),
    # the shape code_only() would hide — CR-16 gets RAW src for exactly this reason
    ("leak: the same literal inside a /// comment",
     "/// SELECT D_UTL.B_SetupCredential('cocina_pwd_2026')", True),
    ("leak: non-empty <Setting Name=\"Password\">",
     '<Setting Target="Adapter" Name="Password">pw2026</Setting>', True),

    ("ok: password passed as a parameter", 'Set tProps("Password") = pPassword', False),
    ("ok: the 7-of-7 false-positive shape, python", 'pwd = os.environ.get("IRIS_PASSWORD", "SYS")', False),
    ("ok: credential referenced BY NAME",
     '<Setting Target="Adapter" Name="Credentials">MyCred</Setting>', False),
    ("ok: SetupCredential given a variable", 'Do ##class(D.UTL.B).SetupCredential(pPwd)', False),
    ("ok: Base64 of a non-secret", 'Set x = $SYSTEM.Encryption.Base64Encode(tBody)', False),
    # `\S` matches the `<` of the closing tag, so the placeholder idiom needs the (?!</) guard
    ("ok: EMPTY Password setting is the placeholder idiom",
     '<Setting Target="Adapter" Name="Password"></Setting>', False),
]:
    check(_label, _want, _cp.cr16_secret_in_versioned_file(_src))

# The repo itself must stay clean, or the criterion is asserting nothing about this tree.
#
# THREE FILES ARE EXEMPT, by name and for one reason: they DEFINE, TEST or DOCUMENT the criterion,
# so they necessarily contain the shapes it matches. Verified individually rather than assumed —
# conformance_prescan.py:372 is the false-positive table in its own comment, test_hooks.py:1217/1222
# are the fixtures four rows above, and conformance-review/SKILL.md:153 is the CR-16 row quoting the
# pattern. None is a secret.
#
# Named explicitly and NOT pattern-matched: an allowlist is how a real leak hides, so it has to be
# short enough to re-audit by eye and to break loudly if the criterion moves to another file.
_CR16_SELF = {
    os.path.join("hooks", "conformance_prescan.py"),      # the regex and its FP table
    os.path.join("scripts", "test_hooks.py"),             # the fixtures above
    os.path.join("skills", "conformance-review", "SKILL.md"),  # the CR-16 criterion row
}
import glob as _g
_scanned = _leaks = 0
for _f in _g.glob(os.path.join(ROOT, "**", "*"), recursive=True):
    if not os.path.isfile(_f) or _f.split(".")[-1] not in ("cls", "md", "xml", "json", "py", "sh"):
        continue
    if ".git/" in _f or os.path.relpath(_f, ROOT) in _CR16_SELF:
        continue
    _scanned += 1
    if _cp.cr16_secret_in_versioned_file(io.open(_f, encoding="utf-8", errors="replace").read()):
        _leaks += 1
        print("          - LEAK: {}".format(os.path.relpath(_f, ROOT)))
check("no secret literal anywhere in the repo", 0, _leaks)
check("...and the scan actually read files (control)", True, _scanned > 200)
# If an exempt file stops containing the shapes, the exemption is stale and should be removed.
check("every CR-16 self-exemption is still needed", 0,
      len([_x for _x in _CR16_SELF
           if not _cp.cr16_secret_in_versioned_file(
               io.open(os.path.join(ROOT, _x), encoding="utf-8", errors="replace").read())]))

# .md SCOPING: CR-16 runs on markdown, and nothing else does. Widening the filter for every
# criterion would make CR-1 and CR-5 fire on prose that merely discusses a BP or an MSH:9 route.
def _md_verdict(text):
    import tempfile as _tf, subprocess as _sp
    d = _tf.mkdtemp()
    fp = os.path.join(d, "doc.md")
    io.open(fp, "w", encoding="utf-8").write(text)
    p = _sp.run([sys.executable, os.path.join(ROOT, "hooks", "conformance_prescan.py")],
                input=json.dumps({"tool_input": {"file_path": fp},
                                  "transcript_path": os.path.join(d, "t.jsonl")}),
                capture_output=True, text=True)
    if not p.stdout.strip():
        return "silent"
    c = json.loads(p.stdout)["hookSpecificOutput"]["additionalContext"]
    return "CR-16" if "CR-16" in c else c[:30]

check("a .md recreation recipe fires CR-16", "CR-16",
      _md_verdict('**Recreate:** Do ##class(D.UTL.B).SetupCredential("cocina_pwd_2026")'))
check("a clean .md stays silent", "silent",
      _md_verdict("Reference the credential by name. Never commit the value."))
# A .md that would trip a .cls-only criterion must NOT fire — that is the scoping working.
check("a .md discussing a hand BP does not fire CR-1", "silent",
      _md_verdict("A class that Extends Ens.BusinessProcess and calls SendRequestAsync( needs "
                  "OnResponse. See CR-15."))


# --------------------------------------------------------------------------------------
print("\n#401  the disk checks are scoped to the project's SOURCE ROOTS")
print("  {:<38}{:<16}{:<16}{}".format("case", "want", "got", ""))

# All three disk checks walked the WHOLE project and accepted a match anywhere. Found while
# rehearsing a live demo over 5 timed runs: that project keeps a reset seed beside src/ --
# `seed/diet/Diet/BO/Login.cls` -- and the seed copy satisfied every one of them. A class
# built live passed the disk-first gate with nothing in src/, [IIS-DRIFT] told the model to
# write to seed/, and CR-12 counted the seed as on disk. The project's CLAUDE.md ended up
# telling the model to disregard the drift messages.
#
# COVERAGE: these assert the SCOPE of the walk. They say nothing about whether a project's
# declared roots are the right ones, and the whole section is a no-op on codex/opencode,
# where no hook executes at all (#115).
SRCGATE = os.path.join(ROOT, "hooks", "src_before_iris.py")


def srcgate(root, cls, content="Class X {}"):
    payload = {"tool_name": "mcp__iris__iris_doc",
               "tool_input": {"mode": "put", "name": cls + ".cls", "content": content}}
    env = dict(os.environ, CLAUDE_PROJECT_DIR=root)
    p = subprocess.run([sys.executable, SRCGATE], input=json.dumps(payload),
                       capture_output=True, text=True, env=env)
    if p.returncode != 0 or p.stderr.strip():
        return "CRASH: " + (p.stderr.strip().splitlines()[-1][:120] if p.stderr.strip() else "rc")
    return "DENY" if p.stdout.strip() else "ALLOW"


def srcgate_reason(root, cls):
    payload = {"tool_name": "mcp__iris__iris_doc",
               "tool_input": {"mode": "put", "name": cls + ".cls", "content": "Class X {}"}}
    env = dict(os.environ, CLAUDE_PROJECT_DIR=root)
    p = subprocess.run([sys.executable, SRCGATE], input=json.dumps(payload),
                       capture_output=True, text=True, env=env)
    if not p.stdout.strip():
        return ""
    return json.loads(p.stdout)["hookSpecificOutput"]["permissionDecisionReason"]


def proj(files, **cfg):
    """A throwaway project. Every file declares the class its path implies."""
    root = tempfile.mkdtemp()
    for rel in files:
        f = os.path.join(root, rel)
        os.makedirs(os.path.dirname(f), exist_ok=True)
        parts = rel[:-4].split("/")
        # the class name is the last three path segments, which is the Atelier layout
        with open(f, "w") as fh:
            fh.write("Class " + ".".join(parts[-3:]) + " {}\n{\n}")
    for name, body in cfg.items():
        d = os.path.join(root, ".claude")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, name.replace("_", "-")), "w") as fh:
            fh.write(body)
    return root


SEED_ONLY = ["src/Other/BO/Keep.cls", "seed/diet/Diet/BO/Login.cls"]
BOTH = ["src/Diet/BO/Login.cls", "seed/diet/Diet/BO/Login.cls"]

# THE REPORTED DEFECT. This was ALLOW before #401.
check("seed-only class is denied", "DENY", srcgate(proj(SEED_ONLY), "Diet.BO.Login"))
check("...and in src/ it is allowed", "ALLOW", srcgate(proj(BOTH), "Diet.BO.Login"))
# Absence must keep denying, or the fix has only moved the hole.
check("absent everywhere still denies", "DENY", srcgate(proj(SEED_ONLY), "Diet.BO.Ghost"))

# NON-REGRESSION, and the most important case here: a project with no src/ behaves exactly
# as it did before. That is THIS repo -- the bank lives under BestPractices/examples/ -- so
# getting this wrong would deny every example in the plugin's own tree.
check("no src/ anywhere -> unchanged", "ALLOW",
      srcgate(proj(["app/Diet/BO/Login.cls"]), "Diet.BO.Login"))
check("positive control — this repo has no source root", False, iis_scope.scoped(ROOT))
# ...and a count, not a boolean: the scoped walk must still see the whole bank.
check("positive control — bank still in scope", True,
      sum(1 for _ in iis_scope.walk_files(ROOT)) > 100)

# The two escape hatches, because a stricter gate with no way out gets disabled.
# The fixture MUST contain a src/, or this passes for the wrong reason: with no src/ the
# walk is unscoped anyway and the seed copy resolves whether or not the override is read. A
# first draft omitted it and a mutant that disabled the override entirely SURVIVED.
check("declared source root is honoured", "ALLOW",
      srcgate(proj(["src/Other/BO/Keep.cls", "seed/diet/Diet/BO/Login.cls"],
                   iis_source_roots="seed/diet\n"), "Diet.BO.Login"))
# ...and the differential that proves the line above is doing the work.
check("...the same tree without it is denied", "DENY",
      srcgate(proj(["src/Other/BO/Keep.cls", "seed/diet/Diet/BO/Login.cls"]), "Diet.BO.Login"))
check("ignore list does not break src/", "ALLOW",
      srcgate(proj(BOTH, iis_ignore="seed\n"), "Diet.BO.Login"))

# The deny must EXPLAIN itself, or it reads as a broken hook rather than a rule. Three
# distinct strings: a single `in reason` test would pass on any one of them.
_r = srcgate_reason(proj(SEED_ONLY), "Diet.BO.Login")
check("names the file it found", True, "seed/diet/Diet/BO/Login.cls" in _r)
check("names the DIRECTORY to declare", True, "`seed/diet` is genuinely" in _r)
check("points the write at src/", True, "Write  src/Diet/BO/Login.cls" in _r)

# The three disk checks must SHARE the definition of a source root, or they drift apart
# again -- which is how they came to disagree in the first place (three copies of one walk).
#
# COVERAGE, per the #151 convention: this asserts the import, not the use. A hook could
# import iis_scope and still walk the project itself, and a FOURTH disk check added later is
# not covered at all. It catches the cheap regression (someone reverts one hook to a local
# walk), not the expensive one.
_unshared = [os.path.basename(f) for f in (
    os.path.join(ROOT, "hooks", "src_before_iris.py"),
    os.path.join(ROOT, "hooks", "src_drift_guard.py"),
    os.path.join(ROOT, "hooks", "conformance_stop_gate.py"))
    if "import iis_scope" not in io.open(f, encoding="utf-8").read()]
check("all three disk checks share iis_scope", 0, len(_unshared))
for _u in _unshared:
    print("          - {} does not import iis_scope".format(_u))

# CR-12 in the Stop gate, same defect. It decides presence by the class name INSIDE the
# file, so this is not the same code path as the gate above and needs its own case.
_seed = proj(SEED_ONLY)
t = transcript([rec(-300, "iris_doc", {"mode": "put", "name": "Diet.BO.Login.cls",
                                      "content": "Class Diet.BO.Login {}"})])
clear(t)
check("CR-12 counts a seed copy as orphan", "BLOCK/orphan", stop(t, _seed))
_both = proj(BOTH)
clear(t)
check("...and not when it is in src/", "BLOCK/no-review", stop(t, _both))

# The drift guard must fall SILENT on a seed-only class: that is absence, which
# src_before_iris owns, not divergence.
clear(t)
check("drift guard silent on seed-only", "SILENT",
      drift_out(doc_post("put", "Class Diet.BO.Login { /* changed */ }",
                         {"open_uri": "isfs://x/Diet/BO/Login.cls"},
                         name="Diet.BO.Login.cls"), _seed))

# --------------------------------------------------------------------------------------
print("\n#401  a reviewer that was LAUNCHED is not a reviewer that RAN")
print("  {:<38}{:<16}{:<16}{}".format("case", "want", "got", ""))

# `reviewed` was set the moment an Agent(subagent_type=...conformance-reviewer) tool_use
# appeared, with no look at its outcome -- the "match the call, never the result" defect that
# #157 fixed for puts and that never propagated here.
#
# The payload below is VERBATIM from the demo project's transcript, the Agent call at
# 2026-09-27T07:23:24 that passed run_in_background=true for the conformance-reviewer. That
# session set reviewed=True and the gate allowed, with no review verdict in existence.
#
# The string is "Async agent launched" -- NOT `async_launched`, which appears in Bash and
# StructuredOutput results in the same transcripts and belongs to neither the Agent tool nor
# this gate. #401 item 3 cited the latter as evidence about Agent; it is not.
LAUNCH_NOTICE = ("Async agent launched successfully. (This tool result is internal metadata — "
                 "never quote or paste any part of it, including the agentId below, into a "
                 "user-facing reply.)\n\nagentId: a736e0edf34e258ce\n\nThe agent is working in "
                 "the background. You will be notified automatically when it completes. You "
                 "know nothing about its results until that notification arrives")

_PUT_OK = [{"type": "text", "text": json.dumps(
    {"name": "Demo.BS.Live.cls", "open_uri": "isfs://APP/Demo.BS.Live.cls",
     "storage_stripped": False, "success": True})}]


def _reviewed_case(review_result):
    lines = [rec_id(-300, "iris_doc", PUT_LIVE, "tu_p"),
             res(-299, "tu_p", _PUT_OK),
             rec_id(-200, "Agent",
                    {"subagent_type": "iris-interop-skills:conformance-reviewer"}, "tu_r")]
    if review_result is not None:
        lines.append(res(-199, "tu_r", review_result))
    t = transcript(lines)
    clear(t)
    return stop(t, work)


# THE DEFECT. Was ALLOW.
check("backgrounded reviewer still blocks", "BLOCK/no-review", _reviewed_case(LAUNCH_NOTICE))
# In flight at the moment the turn ends is the same situation, and the same answer.
check("reviewer with no result blocks", "BLOCK/no-review", _reviewed_case(None))
# The control that keeps this honest: a real verdict must still ALLOW, or the gate has simply
# become unsatisfiable and will be removed rather than obeyed.
check("a real review verdict allows", "ALLOW",
      _reviewed_case("CR-1 ok. CR-12 ok. Two P2 findings, both fixed."))
# A verdict that happens to DISCUSS backgrounding must not be read as a launch notice. The
# regex is deliberately narrow for this reason.
check("a verdict mentioning background allows", "ALLOW",
      _reviewed_case("CR-6 ok. Note: the BO polls in the background, working in the background "
                     "off a scheduled task. No findings."))

# The message must SAY that the verdict is what counts, or a model that backgrounded the
# reviewer reads "the conformance pass has not run" as a broken gate and argues with it.
_bg_reason = ""
_lines = [rec_id(-300, "iris_doc", PUT_LIVE, "tu_p3"), res(-299, "tu_p3", _PUT_OK),
          rec_id(-200, "Agent",
                 {"subagent_type": "iris-interop-skills:conformance-reviewer"}, "tu_r3"),
          res(-199, "tu_r3", LAUNCH_NOTICE)]
_t = transcript(_lines)
clear(_t)
_bg_reason = stop_reason(_t, work)
check("the block explains the launch/verdict gap", True,
      "has not reviewed anything yet" in _bg_reason)
# #448: the flag does NOT keep an agent in the foreground (34 of 34 string "false" calls ran in the
# background), so the reason must say how to WAIT -- end the turn, act on the notification -- and,
# if it names the flag at all, name it as a JSON boolean, never the string.
check("...and says to wait for the notification", True,
      "<task-notification>" in _bg_reason and "end your turn" in _bg_reason)
check("...flag named as a JSON boolean only", True,
      "run_in_background: false" in _bg_reason and "run_in_background=false" not in _bg_reason)

# Loading the skill inline is synchronous -- there is no launch/complete gap, so it is still
# decided on sight. Asserting it so the deferral above cannot silently swallow this path.
t = transcript([rec_id(-300, "iris_doc", PUT_LIVE, "tu_p2"),
                res(-299, "tu_p2", _PUT_OK),
                rec(-200, "Skill", {"skill": "iris-interop-skills:conformance-review"})])
clear(t)
check("the inline SKILL path still counts", "ALLOW", stop(t, work))

# --------------------------------------------------------------------------------------
print("\n#401 item 3  the bootstrap must tell the caller to WAIT for a delegated agent")
print("  {:<38}{:<16}{:<16}{}".format("case", "want", "got", ""))

# MEASURED, and I had this backwards once. In HEADLESS `claude -p` runs an Agent call with
# run_in_background UNSET starts in the BACKGROUND -- 3 of 3, from Claude Code's own
# `subagent_stats.started_in_background: 1` in the type=result record -- and the tool_result is
# only the launch notice. Control: the same subagent_type with the flag False returns a real
# 1132-char result and started_in_background: 0.
#
#   rh/i3-p3  interop-builder       UNSET -> launch notice   started_in_background=1
#   rh/i3-p4  interop-builder       UNSET -> launch notice   started_in_background=1
#   rh/i3-p6  conformance-reviewer  UNSET -> launch notice   started_in_background=1
#   rh/i4-p3  interop-builder       False -> real result      started_in_background=0
#
# My first pass called this premise unsupported, measuring the INTERACTIVE transcripts under
# ~/.claude/projects/, where a flagless call does resolve foreground. Different population from
# the headless rehearsal runs the report was about. Recorded here because the wrong corpus is
# what made a correct report look wrong.
#
# COVERAGE: this asserts the bootstrap SAYS it. It cannot make a caller comply -- the Stop gate's
# reviewer branch is the enforcement for the one delegation that can be checked after the fact.
sys.path.insert(0, os.path.join(ROOT, "hooks"))
import interop_bootstrap as _boot  # noqa: E402

# MSG became _msg(root) in #410 so rule 7 can differ by source-control mode. The delegation
# clause is mode-INDEPENDENT, so it is asserted on both renderings -- if it ever moves into the
# git-only half, CCR sessions would silently lose it.
_boot_files = _boot._msg(None)
# #448 reworded this: "pass run_in_background=false" was obeyed with the STRING "false" 34 times
# in a classroom cohort and every one of those ran in the background. The bootstrap now designs for
# the notification, and names the flag only as a JSON boolean.
check("bootstrap: delegation may background", True, "MAY RUN IN THE BACKGROUND" in _boot_files)
check("...and says to wait for the notification", True,
      "<task-notification>" in _boot_files and "never declare done before it" in _boot_files)
# It must cover EVERY delegation, not only the builder: i3-p6 was the conformance-reviewer.
check("...scoped to every Agent delegation", True, "ANY Agent(...) delegation" in _boot_files)
check("...flag only as a JSON boolean", True,
      "run_in_background: false" in _boot_files and "run_in_background=false" not in _boot_files)
# #451 item 2: two of four agents were called 0 times in 66 delegations; the bootstrap no longer
# recommends them. The conformance rule and the Stop gate are the load-bearing parts.
check("bootstrap drops deploy-smoke-test", False, "deploy-smoke-test" in _boot_files)
check("bootstrap drops introspect-dont-guess", False, "introspect-dont-guess" in _boot_files)
check("bootstrap keeps the conformance-reviewer", True, "conformance-reviewer" in _boot_files)
# #457: "repeat the Skill(...) calls" told the caller to make conformance-reviewer pre-load interop
# and tdd, which that agent's own file forbids (#449). #458: the TDD order claimed routine/global
# work that belongs to the iris-legacy pack. Mode-independent, so asserted under CCR too.
# COVERAGE: these assert the WORDING, not that a caller obeys it.
with tempfile.TemporaryDirectory() as _d:
    os.makedirs(os.path.join(_d, ".claude"))
    with open(os.path.join(_d, ".claude", "iis-scm"), "w") as _f:
        _f.write("ccr")
    _boot_ccr = _boot._msg(_d)
check("control: the ccr rendering differs", True, _boot_ccr != _boot_files)
for _mode, _text in (("files", _boot_files), ("ccr", _boot_ccr)):
    check("reviewer exempt from Skill repeat/" + _mode, True,
          "Exception: conformance-reviewer loads its own criteria skill" in _text)
    check("routine work left to iris-legacy/" + _mode, True,
          "routine and global code with no production follows the iris-legacy skills" in _text)
# Positive control: the MSG really is what the hook emits, not a constant nothing reads.
_emitted = subprocess.run(
    [sys.executable, os.path.join(ROOT, "hooks", "interop_bootstrap.py")],
    input=json.dumps({"hook_event_name": "SessionStart"}), capture_output=True, text=True)
_ctx = json.loads(_emitted.stdout)["hookSpecificOutput"]["additionalContext"]
check("positive control — it reaches the output", True,
      "MAY RUN IN THE BACKGROUND" in _ctx and _ctx.startswith("[IIS-BOOTSTRAP] "))

# --------------------------------------------------------------------------------------
print("\n#410  IRIS_INTEROP_SCM=ccr — the disk-first gates invert under CCR")
print("  {:<38}{:<16}{:<16}{}".format("case", "want", "got", ""))

# Under CCR the IRIS BASE namespace is the source of truth, a local src/ is invisible to CCR, and
# CCR exports classes as XML while src_before_iris only ever matched `.cls` -- so a CCR session was
# BLOCKED on its first edit with no way to comply, and nothing could switch the gate off.
#
# A hook cannot reach IRIS, so every CCR-mode check reads the session transcript instead. That is
# sound: `transcript_path` is present on 24 of 24 real PreToolUse payloads captured from a live
# project, along with PostToolUse, Stop, SubagentStop, SessionStart and UserPromptSubmit.
#
# COVERAGE: these assert the MODE SWITCH and each hook's verdict. They cannot check that a CCR
# server accepts the result, and the whole section is a no-op on codex/opencode where no hook runs
# at all (#115).
sys.path.insert(0, os.path.join(ROOT, "hooks"))
import iis_scm  # noqa: E402

SRCGATE_410 = os.path.join(ROOT, "hooks", "src_before_iris.py")
CG_410 = os.path.join(ROOT, "hooks", "interop_conformance_gate.py")


def _scm_env(ccr, root):
    e = dict(os.environ, CLAUDE_PROJECT_DIR=root)
    if ccr:
        e["IRIS_INTEROP_SCM"] = "ccr"
    else:
        e.pop("IRIS_INTEROP_SCM", None)
    return e


def _tr410(uses):
    """A transcript of tool_use blocks: (tool, input) pairs."""
    return transcript([
        json.dumps({"message": {"content": [{"type": "tool_use", "name": t, "input": i}]}})
        for t, i in uses])


def _proj410(files=(), **cfg):
    root = tempfile.mkdtemp()
    for rel in files:
        f = os.path.join(root, rel)
        os.makedirs(os.path.dirname(f), exist_ok=True)
        with open(f, "w") as fh:
            fh.write("Class X {}")
    for name, val in cfg.items():
        d = os.path.join(root, ".claude")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, name.replace("_", "-")), "w") as fh:
            fh.write(val)
    return root


def srcgate410(cls, uses=(), ccr=True, files=(), root=None, transcript_path=None):
    root = root or _proj410(files)
    payload = {"tool_name": "mcp__iris__iris_doc",
               "tool_input": {"mode": "put", "name": cls + ".cls",
                              "content": "Class %s {}" % cls},
               "cwd": root}
    payload["transcript_path"] = transcript_path if transcript_path is not None else _tr410(uses)
    p = subprocess.run([sys.executable, SRCGATE_410], input=json.dumps(payload),
                       capture_output=True, text=True, env=_scm_env(ccr, root))
    if p.returncode != 0 or p.stderr.strip():
        return "CRASH: " + (p.stderr.strip().splitlines()[-1][:120] if p.stderr.strip() else "rc")
    if not p.stdout.strip():
        return "ALLOW"
    return "DENY"


_C410 = "Diet.BO.Login"
_GET = ("mcp__iris__iris_doc", {"mode": "get", "name": _C410 + ".cls"})
_HEAD = ("mcp__iris__iris_doc", {"mode": "head", "name": _C410 + ".cls"})
_OTHER = ("mcp__iris__iris_doc", {"mode": "get", "name": "Other.BO.X.cls"})
# `document`, not `name`: that is the key iris_source_control actually sends (ScmParams.document).
# This was `name` until the ccr-workflow merge, and the gate passed it while a real check-out --
# keyed `document` -- never counted.
_CHECKOUT = ("iris_source_control", {"action": "checkout", "document": _C410 + ".cls"})

# --- mode resolution
check("default mode is files", "files", iis_scm.scm_mode(_proj410()))
check("`.claude/iis-scm` selects ccr", "ccr", iis_scm.scm_mode(_proj410(iis_scm="ccr\n")))
# The env var wins, which is the documented precedence.
os.environ["IRIS_INTEROP_SCM"] = "files"
check("env beats the file", "files", iis_scm.scm_mode(_proj410(iis_scm="ccr\n")))
del os.environ["IRIS_INTEROP_SCM"]
# A typo must NOT silently switch blocking gates off.
os.environ["IRIS_INTEROP_SCM"] = "CRR"
check("a typo falls back to files", "files", iis_scm.scm_mode(_proj410()))
del os.environ["IRIS_INTEROP_SCM"]

# A typo must fall back to files AND SAY SO. Silence there leaves an operator who meant ccr with
# every CCR gate inactive and no way to find out -- the negative-fact shape this repo keeps
# removing. The MCP reports the same thing as `scm_mode_warning` on check_config, which is where
# this idea came from.
check("a typo is reported, not swallowed", True,
      "not a source-control mode" in iis_scm.unrecognised(_proj410(iis_scm="CRR\n")))
check("...naming the raw value", True, "'CRR'" in iis_scm.unrecognised(_proj410(iis_scm="CRR\n")))
check("a valid mode warns about nothing", "", iis_scm.unrecognised(_proj410(iis_scm="ccr\n")))
check("and neither does an absent one", "", iis_scm.unrecognised(_proj410()))
# Case and whitespace are accepted, matching the MCP side exactly -- one setting must not mean two
# things across the two halves (their catch; verified both ways before answering).
for _v in ("CCR", " Ccr ", "ccr"):
    check("`%s` resolves to ccr" % _v, "ccr", iis_scm.scm_mode(_proj410(iis_scm=_v + "\n")))

# --- src_before_iris: THE gate that blocked a CCR session
check("ccr, document never read -> DENY", "DENY", srcgate410(_C410))
check("ccr, an earlier iris_doc get -> ALLOW", "ALLOW", srcgate410(_C410, [_GET]))
# head is how you clear it for a document you believe is NEW -- it closes #410's own gap, since a
# hook cannot tell an existing document from a new one.
check("ccr, an earlier iris_doc head -> ALLOW", "ALLOW", srcgate410(_C410, [_HEAD]))
# Per document, not "any read happened".
check("ccr, a get of a DIFFERENT class -> DENY", "DENY", srcgate410(_C410, [_OTHER]))
# Reachable with IRIS_TOOLSET=baseline (what ccr-workflow prescribes); not in INTEROP_TOOLS until
# iris-interop-dev#417. (No count here -- a number in prose always rots. Read the list.)
check("ccr, a checkout of it -> ALLOW", "ALLOW", srcgate410(_C410, [_CHECKOUT]))
# The status call names the document too, but reading a lock state is not reading the source.
check("ccr, only a status call -> DENY", "DENY",
      srcgate410(_C410, [("iris_source_control", {"action": "status", "document": _C410 + ".cls"})]))
# A check-out of ANOTHER document does not clear this one.
check("ccr, a checkout of a DIFFERENT class -> DENY", "DENY",
      srcgate410(_C410, [("iris_source_control", {"action": "checkout", "document": "Other.BO.Keep.cls"})]))
# Must fail OPEN: denying because the hook could not look is the failure this mode removes.
check("ccr, unreadable transcript -> ALLOW", "ALLOW",
      srcgate410(_C410, transcript_path="/nonexistent/x.jsonl"))

# --- NON-REGRESSION: files mode is exactly what it was before #410
check("files, no file on disk -> DENY", "DENY",
      srcgate410(_C410, ccr=False, files=("src/Other/BO/Keep.cls",)))
check("files, file on disk -> ALLOW", "ALLOW",
      srcgate410(_C410, ccr=False, files=("src/Diet/BO/Login.cls",)))
# ...and the transcript is irrelevant in files mode, or the two modes have merged.
check("files ignores transcript evidence", "DENY",
      srcgate410(_C410, [_GET], ccr=False, files=("src/Other/BO/Keep.cls",)))

# --- the naming rule: deny in files, advisory under CCR (brownfield renaming is delete+add)
def naming410(ccr):
    root = _proj410()
    payload = {"tool_name": "mcp__iris__iris_doc",
               "tool_input": {"mode": "put", "name": "Demo.Service.Send.cls",
                              "content": "Class Demo.Service.Send Extends Ens.BusinessOperation\n{\n}"},
               "cwd": root}
    p = subprocess.run([sys.executable, CG_410], input=json.dumps(payload),
                       capture_output=True, text=True, env=_scm_env(ccr, root))
    if not p.stdout.strip():
        return "SILENT"
    out = json.loads(p.stdout)["hookSpecificOutput"]
    return out.get("permissionDecision") or ("advisory" if out.get("additionalContext") else "?")


check("naming rule denies in files mode", "deny", naming410(False))
check("naming rule only ADVISES under ccr", "advisory", naming410(True))

# --- drift guard: silent under CCR, because both its warnings assume git
_dg_root = _proj410(files=("src/Demo/MSG/PatientReq.cls",))
with open(os.path.join(_dg_root, "src/Demo/MSG/PatientReq.cls"), "w") as _fh:
    _fh.write(_SRC_V1)


def drift410(ccr):
    payload = doc_post("put", _SRC_V2, _OK_RESULT)
    payload["cwd"] = _dg_root
    p = subprocess.run([sys.executable, DRIFT], input=json.dumps(payload),
                       capture_output=True, text=True, env=_scm_env(ccr, _dg_root))
    return "WARN" if p.stdout.strip() else "SILENT"


check("drift guard warns in files mode", "WARN", drift410(False))
check("drift guard is silent under ccr", "SILENT", drift410(True))

# --- CR-12 is skipped under CCR, and the put list rides on the review block instead
def stop410(ccr, root):
    t = transcript([rec_id(-300, "iris_doc", PUT_GHOST, "tu_c"),
                    res(-299, "tu_c", [{"type": "text", "text": json.dumps(
                        {"name": "Demo.BO.Ghost.cls", "open_uri": "isfs://APP/Demo.BO.Ghost.cls",
                         "storage_stripped": False, "success": True})}])])
    clear(t)
    p = subprocess.run([sys.executable, STOP],
                       input=json.dumps({"transcript_path": t, "cwd": root}),
                       capture_output=True, text=True, env=_scm_env(ccr, root))
    if not p.stdout.strip():
        return "ALLOW", ""
    reason = json.loads(p.stdout)["reason"]
    return ("BLOCK/orphan" if "CR-12 —" in reason else "BLOCK/no-review"), reason


_files_verdict, _ = stop410(False, _proj410(files=("src/Other/BO/Keep.cls",)))
check("files mode still blocks on CR-12", "BLOCK/orphan", _files_verdict)
_ccr_verdict, _ccr_reason410 = stop410(True, _proj410(files=("src/Other/BO/Keep.cls",)))
check("ccr mode does NOT block on CR-12", "BLOCK/no-review", _ccr_verdict)
check("...and lists the puts to reconcile", True, "CCR uncommitted-changes queue" in _ccr_reason410)
check("...naming the document", True, "Demo.BO.Ghost" in _ccr_reason410)
# The git message must be byte-identical to before: no CCR text leaks into files mode.
check("no CCR text in the files-mode block", False, "CCR" in _files_verdict)

# --------------------------------------------------------------------------------------
print("\n#410/#411  the CCR mode must be discoverable WITHOUT a hook")
print("  {:<38}{:<16}{:<16}{}".format("case", "want", "got", ""))

# Hooks do not run on codex or opencode -- 0 of 676 and 0 of 289 measured runs (#115) -- so on
# those CLIs nothing injects the mode, and the three "Under CCR" blocks are conditional on a mode
# the model cannot determine. Worse than inert: the router's own default is "scaffold on local
# disk", which under CCR is the stale-overwrite the whole mode exists to prevent, with no gate to
# catch it afterwards.
#
# So the ROUTER -- always loaded, and the plugin's documented entry point -- must tell the model to
# establish the mode by READING, which every agent can do on every CLI.
#
# COVERAGE: this asserts the instruction is present and ordered. It cannot make a non-Claude agent
# follow it; that is the difference between a fallback and an enforcement, and it is why the hook
# still exists for the one CLI that runs hooks.
_router = io.open(os.path.join(ROOT, "skills", "interop", "SKILL.md"), encoding="utf-8").read()
# Whitespace-normalised, because the prose is hard-wrapped and a line-sensitive substring test
# fails on a sentence that IS present -- the same reason C17 normalises before comparing.
_router_flat = _re.sub(r"\s+", " ", _router)

check("router tells the model to establish the mode", True,
      "ESTABLISH WHICH SOURCE-CONTROL MODEL" in _router)
# All four sources, in precedence order, because "check the env var" alone strands an untrusted
# folder and "read the file" alone ignores the tool that will soon answer it.
for _n, _src in (("check_config", "`check_config`"), ("env var", "`IRIS_INTEROP_SCM`"),
                 ("the file", "`.claude/iis-scm`")):
    check("...naming %s as a source" % _n, True, _src in _router)
check("...and defaulting to files", True, "unrecognised → **`files`**" in _router_flat)
# check_config is NOT authoritative on its own: it runs as an MCP subprocess with no
# CLAUDE_PROJECT_DIR (checked on the MCP side, not assumed), so it cannot see .claude/iis-scm. A
# project that sets only the dotfile gets `files` from check_config while the hooks enforce `ccr`
# -- the model then follows git guidance while every put is refused. The first draft of this
# precedence said "if it reports an SCM mode, that is the answer" and had exactly that hole.
check("check_config is conditional, not final", True,
      "only if it says the mode was actually SET" in _router_flat)
check("...and says WHY it can be blind", True,
      "cannot see the file in step 3" in _router_flat)
check("...and resolves the conflict explicitly", True,
      "says `ccr`, **`ccr` wins**" in _router_flat)
# The operative instruction, not just the switch: an unread put is the harm.
check("...and the never-overwrite-unread rule", True,
      "never put a local copy over a version you have not read" in _router_flat)
# It must say the hooks do not cover this, or a reader assumes a gate has their back.
check("...and that hooks do not run on codex", True,
      "Hooks do not run on codex or opencode" in _router_flat)
# Pointers to where the per-topic detail lives -- the three skills #411 changed.
for _sk in ("production-lifecycle", "hl7-schemas", "conformance-review"):
    check("...pointing at %s" % _sk, True, "`" + _sk + "`" in _router)

# --------------------------------------------------------------------------------------
print("\nccr-workflow  the CCR procedure skill, and every channel that must name it")
print("  {:<38}{:<16}{:<16}{}".format("case", "want", "got", ""))

# The mode (#410) inverts the gates, but until this skill the per-item procedure -- check-out,
# %AddToSourceControl for a new class, verifying after every "yes", the hand-off -- lived nowhere
# a model could load. A skill nothing names is a skill nothing loads, so each channel is asserted:
# the bootstrap (Claude only), the per-turn router (Claude only), the interop router SKILL.md (the
# one channel codex/opencode get, #115), and the two agents a CCR build gets delegated to.
#
# COVERAGE: these assert the pointers exist and name a real skill. They cannot assert a model
# follows the loop; the CCR behaviour itself was measured on a connected BASE, not here.
check("the skill exists", True,
      os.path.isfile(os.path.join(ROOT, "skills", "ccr-workflow", "SKILL.md")))

# 1. Bootstrap: named in CCR mode only -- files-mode text must stay byte-identical to before.
_boot_ccr = _boot._msg(_proj410(iis_scm="ccr\n"))
check("bootstrap names it under ccr", True,
      "Skill(iris-interop-skills:ccr-workflow)" in _boot_ccr)
check("...and not in files mode", False, "ccr-workflow" in _boot._msg(_proj410()))

# 2. Per-turn router. Anywhere: only a prompt that SAYS InterSystems CCR is in use routes.
for _label, _prompt in [
        ("EN CCR prompt routes", "implement the census flow under CCR ABCD0123"),
        ("ES CCR prompt routes", "prepara el control de cambios para subir al CCR"),
        ("'InterSystems CCR' routes", "this customer uses InterSystems CCR for the BASE namespace"),
        ("%buildccr routes", "run %buildccr on the new instance"),
]:
    check(_label, True, "ccr-workflow" in _route(_prompt).split(","))
# The ~3k-token body stays in context for every later turn, so a bare mention must not load it in
# a project that is not CCR: measured, a token-usage question naming "the CCR skill" routed it.
for _label, _prompt in [
        ("bare 'CCR' outside CCR mode", "why is the CCR skill using so many tokens?"),
        ("talking ABOUT the skill", "can we make sure the CCR skill only triggers if InterSystems "
                                    "CCR is said to be used?"),
        ("Perforce outside CCR mode", "the Perforce ticket expired, what now?"),
        ("uncommitted changes outside CCR mode", "show me the uncommitted changes in this repo"),
        ("change control outside CCR mode", "what change control does this team follow?"),
]:
    check(_label + " does not route", False, "ccr-workflow" in _route(_prompt).split(","))
# In a project DECLARED CCR the wider vocabulary is unambiguous and routes again.
_ccr_proj = _proj410(iis_scm="ccr\n")
for _label, _prompt in [
        ("Perforce ticket routes in CCR mode", "the Perforce ticket expired, what now?"),
        ("uncommitted queue routes in CCR mode", "show me the uncommitted queue for this namespace"),
        ("bare CCR id routes in CCR mode", "start work on CCR ABCD0123"),
]:
    check(_label, True, "ccr-workflow" in _route(_prompt, cwd=_ccr_proj).split(","))
check("git 'check out' does not route even in CCR mode", False,
      "ccr-workflow" in _route("check out the feature branch", cwd=_proj410()).split(","))
# "check out" / "check in" are deliberately NOT routed: on a git project they mean a branch or a
# commit, and the skill's own first step would then have to talk the model back out of CCR.
check("git 'check out the branch' does not route", False,
      "ccr-workflow" in _route("check out the feature branch and check in the fix").split(","))
# Ties keep declaration order, so a CCR prompt that also names three components keeps the skill.
_crowded = _route("under CCR: change the DTL, the BPL router and the business operation").split(",")
check("survives MAX on a crowded prompt", True, "ccr-workflow" in _crowded)

# 3. The interop router, the portable channel.
check("interop router points at it", True,
      "`iris-interop-skills:ccr-workflow`" in _router and "skills/ccr-workflow/SKILL.md" in _router)

# 4. The agents a CCR build is delegated to.
for _ag in ("interop-builder", "conformance-reviewer"):
    _txt = io.open(os.path.join(ROOT, "agents", _ag + ".md"), encoding="utf-8").read()
    check("agent %s has the CCR clause" % _ag, True, "ccr-workflow" in _txt)

# 5. The Stop gate's CCR list points at a query that exists.
_probes = os.path.join(ROOT, "skills", "ccr-workflow", "references", "probes.md")
check("...stop gate names the queue probe", True,
      "skills/ccr-workflow/references/probes.md" in _ccr_reason410)
check("...and the probe file has the queue query", True,
      os.path.isfile(_probes)
      and "%Studio_SourceControl.Change" in io.open(_probes, encoding="utf-8").read())

# --------------------------------------------------------------------------------------
print("\n#418  does each validator's workflow WATCH every file that validator reads?")
print("  {:<38}{:<16}{:<16}{}".format("case", "want", "got", ""))

# A `paths:` filter missing one of its validator's inputs makes that gate invisible for
# exactly the change that needed it: the push lands, no job runs, and the run page is not
# red — it is EMPTY. This repo has shipped that shape three times (1.15.1's
# issue_fingerprint.py, #418's two workflows, and this workflow's own 275 files, which #421
# did not look at), and a human caught it all three times.
#
# scripts/validate_ci_paths.py is the machine. It lives there and not here because it has
# two halves and only one of them belongs in this suite: link 2 is pure text and runs here
# on every push, link 1 runs each validator under an audit hook and rides in that
# validator's own workflow. See that file for why one link cannot cover for the other.
#
# COVERAGE: this asserts pattern-matching between a declared input set and a workflow's
# filter list. It cannot assert that GitHub then ran the job — a correct filter and a job
# skipped by a concurrency cancel or a missing runner look the same from here.
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import validate_ci_paths as _cip  # noqa: E402

_cip_findings, _cip_notes, _cip_parser = _cip.audit()
# The parser first, and separately. #418's own measurement wrote one of these, left YAML
# inline comments attached to the values, and manufactured five findings that read exactly
# like real ones. A parser bug does not make the gate quiet, it makes it LOUD and wrong, so
# its unit tests are a precondition for believing anything below.
check("the filter parser passes its own tests", 0, len(_cip_parser))
for _e in _cip_parser:
    print("          - PARSER:", _e)
# The population, not just the verdict: "0 unwatched" over an empty input set is the false
# green this whole file is written against, so print what was measured over what.
_cip_tracked = _cip.tracked_files()
print("          (population: {} validators, {} declared tracked inputs over {} tracked "
      "files)".format(
          len(_cip.VALIDATORS),
          sum(len(_cip.declared_files(_v, _cip_tracked)) for _v in _cip.VALIDATORS),
          len(_cip_tracked)))
check("every declared input is watched by its workflow", 0, len(_cip_findings))
for _f in _cip_findings:
    print("          -", _f)

# --------------------------------------------------------------------------------------
print("\n#422  resolve-once: the carve-out, and the cards that must stay dated")
print("  {:<38}{:<16}{:<16}{}".format("case", "want", "got", ""))

# #422 shipped one permission and one reference file, and each has a half that is cheap to
# lose. The permission -- "already introspected it this session? cite it, don't re-fetch" --
# is the catchy half. Its carve-out -- "a class you created, edited or compiled CAN have
# changed, re-read that one" -- is the half that keeps it safe, and an edit that trims the
# rule to the catchy half leaves a model reasoning over stale source with nothing
# downstream to notice: interop_conformance_gate.py:85 is explicit that it gates "what the
# model AUTHORS, never what it reads", and :79-80 records that denying such a read was 4 of
# 4 false positives. The loss is silent, and it is the dangerous direction, so the text is
# the only place it can be asserted.
#
# These assertions pin MEANING, not wording: each is a pair of concept regexes measured
# inside a window that is located, bounded and PRINTED. A guard that searches a window
# wider than its claim passes on unrelated text, and one that pins a spelling forbids its
# own improvement -- both shapes have shipped in this repo (the #418 parser's five false
# findings, one section up). A reworded carve-out keeps passing; a deleted one does not.
#
# COVERAGE: this asserts the two channels that STATE the rule still state both halves. It
# cannot assert a model obeys it -- no hook can, because the harm is a read, not a write --
# and it cannot assert the carve-out is reachable in a context window it was evicted from.

_R422_LOOKUP = _re.compile(
    r"\bre-?(?:read|introspect|fetch|get|resolv|quer)\w*"
    r"|\b(?:read|introspect|fetch|get|resolv|quer)\w*(?:\s+\S+){0,3}?\s+again\b", _re.I)
_R422_OWN = _re.compile(r"\b(?:creat|edit|compil|wrote|writ|author|modif|save)\w*", _re.I)
# What makes the re-read due. Searched FORWARD of the own-work verb only: the grant half
# says prebuilt names "cannot change under you", so a two-sided window is answered by the
# sentence the carve-out exists to limit -- that is why "chang" is absent from _R422_OWN
# above. "every time"/"always" count too, or this would reject a STRONGER carve-out than
# the one shipped, and a guard that forbids its own improvement is a bug this repo has had.
_R422_TRIG = _re.compile(r"\bchang\w*|\bevery time\b|\beach time\b|\balways\b"
                         r"|\bwhenever\b|\bbefore (?:every|each)\b", _re.I)
# "chang" is deliberately NOT an own-work verb: the permission half already says prebuilt
# names "cannot change under you", so admitting it would let the grant satisfy the guard on
# its own -- the sibling call site answering for the one under test.
_R422_NEG = _re.compile(r"\bnot\b|n[’']t\b|\bnever\b|rather than|no need|\bavoid"
                        r"|\bskip|\bwithout\b|instead of", _re.I)


def _r422_carveout(path):
    """Locate the resolve-once rule in one channel and measure its carve-out.

    Located by the concept pair ("this session" + a look-it-up-again verb) rather than by a
    sentence, because any honest rewording keeps both and a paragraph that keeps neither is
    not this rule any more. The window is the granting paragraph plus the next one: the two
    channels place the carve-out differently -- same paragraph in the router, its own
    paragraph in the agent -- and nothing wider, so an unrelated "re-read" elsewhere in a
    34k-character file cannot stand in for the carve-out.

    Returns (granting paragraphs, window size, own-work verbs, AFFIRMATIVE lookup-again
    verbs, the closest gap between the two, re-read triggers found forward of own-work).
    """
    _flat = [_re.sub(r"\s+", " ", p).strip()
             for p in _re.split(r"\n\s*\n", io.open(path, encoding="utf-8").read())]
    _grants = [i for i, p in enumerate(_flat)
               if "session" in p.lower() and _R422_LOOKUP.search(p)]
    if not _grants:
        return 0, 0, [], [], None
    _win = " ".join(_flat[_grants[0]:_grants[0] + 2])
    _own = list(_R422_OWN.finditer(_win))
    # Affirmative matches only. The grant half IS a re-fetch token ("don't re-fetch"), so a
    # bare search for one is satisfied by the very sentence the carve-out limits. Rejecting
    # a negated match also kills an INVERTED carve-out ("...you need not re-read it").
    _aff = [m for m in _R422_LOOKUP.finditer(_win)
            if not _R422_NEG.search(_win[max(0, m.start() - 28):m.start()])]
    _dist = min([abs(o.start() - a.start()) for o in _own for a in _aff], default=None)
    _trig = [m.group(0) for o in _own
             for m in _R422_TRIG.finditer(_win[o.start():o.start() + 240])]
    return (len(_grants), len(_win), [m.group(0) for m in _own],
            [m.group(0) for m in _aff], _dist, _trig)


for _c422_chan, _c422_rel in (("router", "skills/interop/SKILL.md"),
                              ("agent", "agents/introspect-dont-guess.md")):
    _g, _wl, _own422, _aff422, _d422, _t422 = _r422_carveout(os.path.join(ROOT, _c422_rel))
    print("          ({}: {} granting para, {}-char window, own-work {}, affirmative {} "
          "{} chars apart, trigger {})".format(_c422_chan, _g, _wl, _own422, _aff422,
                                               _d422, _t422))
    check("%s states the resolve-once rule" % _c422_chan, True, _g >= 1)
    check("...carve-out names its own work", True, bool(_own422))
    check("...and orders those re-read", True, _d422 is not None and _d422 <= 240)
    check("...on every change to one", True, bool(_t422))

# ---- the signature cards: a verified claim without a version rots into an undated one ----
#
# Every signature in skills/fhir/references/prebuilt-hs-classes.md is a 2026.1 snapshot and
# the file says so once, in the block that scopes all five cards. Drop that version and the
# cards do not become wrong -- they become UNDATED, which is worse, because the reader has
# no way to tell a stale signature from a current one and the file's own instruction to
# re-introspect loses its reason. No other check reads its PROSE: C9 scans
# skills/*/*/*.md for `objectscript` fences holding a complete `Class ... Extends`, this
# file deliberately has none (measured on it -- appending one turns C9 red), and a fence is
# all C9 looks at. The version claim has no other witness.
_R422_DOC = os.path.join(ROOT, "skills", "fhir", "references", "prebuilt-hs-classes.md")
_R422_QUOTE = _re.compile(u"[“\"][^\"”]{0,400}[”\"]")
_R422_VERIF = _re.compile(r"\bverif(?:y|ied|ies|ication)\b", _re.I)
_R422_VER = _re.compile(r"\b20\d\d\.\d+\b")
_R422_UNMEAS = _re.compile(r"\bunmeasured\b|\bunverified\b|\bnot probed\b"
                           r"|\bnot (?:been |yet )?measured\b|\bnever measured\b", _re.I)
# Three dotted segments minimum: a card name has at least that many, and the short
# backticked tokens around a flag (`Data`, `Origin`, `GetSDA`) are not class names.
_R422_CLASS = _re.compile(r"`(%?[A-Za-z][A-Za-z0-9]*(?:\.[A-Za-z][A-Za-z0-9]*){2,})`")
_R422_COUNT = _re.compile(r"\b(one|two|three|four|five|six|seven|eight|nine|ten|\d+)"
                          r"\s+classes\b", _re.I)
_R422_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
             "eight": 8, "nine": 9, "ten": 10}


def _r422_claims(flat):
    """The verification claims a block MAKES, plus the text they were read from.

    Quoted spans are dropped first. This file quotes foundation-install.md's "kept verified
    because tier 3 compiles the class below" in order to REJECT it, and scoring a quotation
    as a claim is the markdown version of a /// comment that names the forbidden string --
    the commonest false witness there is. A negation in the preceding 60 characters of the
    block drops it too, for the same reason.
    """
    _txt = _R422_QUOTE.sub(" ", flat)
    return ([m.group(0) for m in _R422_VERIF.finditer(_txt)
             if not _R422_NEG.search(_txt[max(0, m.start() - 60):m.start()])], _txt)


# A missing file reads as "no claims and no cards", which is a pass-shaped answer, so the
# existence check comes first and the read falls back to "" rather than crashing -- every
# check below then fails loudly instead of being skipped.
check("the signature-card file exists", True, os.path.isfile(_R422_DOC))
_c422_doc = (io.open(_R422_DOC, encoding="utf-8").read()
             if os.path.isfile(_R422_DOC) else "")
_c422_cards = [(m.start(), m.group(1)) for m in _re.finditer(r"^## `([^`]+)`", _c422_doc, _re.M)]
_c422_first = _c422_cards[0][0] if _c422_cards else len(_c422_doc)

# The roster count, machine-checked against the cards. A count stated in prose always rots,
# in both directions; the fix is not a fresher number but an assertion that re-derives it,
# and it is what catches a SIXTH card quietly joining a roster verified for five.
_c422_counts = [_R422_NUM.get(m.group(1).lower(), m.group(1))
                for m in _R422_COUNT.finditer(_c422_doc[:_c422_first])]
check("the roster count matches the cards", str(len(_c422_cards)),
      ",".join(str(c) for c in _c422_counts) or "none stated")

# The product and the version, CO-LOCATED in one header block. A version token loose in
# the header is not evidence: the blockquote above also says "2026.1", so "a version
# appears somewhere" survives deleting the sentence that dates the signatures. Searching
# for the pair instead is also what keeps this from pinning a spelling -- the first draft
# of this check required the word "verified" and went red on a rewording that said "read
# off a live IRIS for Health Community 2026.1 instance", which is the same claim. The
# distance is printed, because a guard whose window is not measured grows past its claim.
_c422_hdr = [_re.sub(r"\s+", " ", b).strip()
             for b in _re.split(r"\n\s*\n", _c422_doc[:_c422_first])]
_c422_pairs = []
for _b422 in _c422_hdr:
    _t422 = _r422_claims(_b422)[1]          # quoted spans already dropped
    _c422_pairs += [abs(_v422.start() - _i422)
                    for _i422 in (m.start() for m in _re.finditer(r"\bIRIS\b", _t422))
                    for _v422 in _R422_VER.finditer(_t422)
                    if abs(_v422.start() - _i422) <= 120]
_c422_claimed = [b for b in _c422_hdr if _r422_claims(b)[0]]
print("          (header: {} block(s) claim verification, closest IRIS-to-version gap {} "
      "chars)".format(len(_c422_claimed),
                      min(_c422_pairs) if _c422_pairs else "none"))
check("the cards name the IRIS version", True, bool(_c422_pairs))
# And no header block may CLAIM verification without a date. Narrow vocabulary on purpose:
# this one rides on the word, so it goes quiet rather than noisy if the file stops using it
# -- the check above is the one that carries the weight either way.
_c422_bare = [b for b in _c422_claimed if not _R422_VER.search(_r422_claims(b)[1])]
check("...and no header claim is undated", 0, len(_c422_bare))
for _b422 in _c422_bare:
    print("          - UNDATED CLAIM:", _b422[:100])

# Per card, for the one that arrives later carrying its own claim.
_c422_own_claim, _c422_undated = [], []
for _i422, (_s422, _n422) in enumerate(_c422_cards):
    _e422 = _c422_cards[_i422 + 1][0] if _i422 + 1 < len(_c422_cards) else len(_c422_doc)
    _cl422, _tx422 = _r422_claims(_re.sub(r"\s+", " ", _c422_doc[_s422:_e422]))
    if _cl422:
        _c422_own_claim.append(_n422)
        if not _R422_VER.search(_tx422):
            _c422_undated.append(_n422)
print("          ({} cards, {} carrying their own verification claim)".format(
    len(_c422_cards), len(_c422_own_claim)))
check("no card is verified-but-undated", 0, len(_c422_undated))
for _n422 in _c422_undated:
    print("          - UNDATED CARD:", _n422)

# ---- and no absent class is presented as verified ----
#
# The file names a class it did NOT measure: the sibling HS.Hub.Standalone.HL7.HL7ToSDA3,
# whose probe ran after the endpoint died, so its empty result is a failed call and not an
# absence. Promoting such a name to a card -- or leaving the flag on a name that has become
# one -- is exactly how an unmeasured class ends up inside a roster the header calls
# verified. The flag is read from the marker's own sentence plus the one before it, which is
# where the name sits, and NOT from the whole card block: the Operation card says "its body
# is unmeasured" about an XData payload, and a block-wide window would read that as the card
# class itself being unmeasured.
def _r422_flagged(text):
    """Classes named as unmeasured: the marker's own sentence plus the one before it."""
    sents = _re.split(r"(?<=[.!?])\s+", _re.sub(r"\s+", " ", text))
    named = []
    for i, s in enumerate(sents):
        if _R422_UNMEAS.search(s):
            named += _R422_CLASS.findall((sents[i - 1] if i else "") + " " + s)
    return sents, named


_c422_sent, _c422_flagged = _r422_flagged(_c422_doc)
print("          ({} unmeasured flag(s), naming {})".format(
    sum(1 for s in _c422_sent if _R422_UNMEAS.search(s)),
    sorted(set(_c422_flagged)) or "nothing"))
# An intersection with the empty set is empty whatever the cards say, so "no overlap" is
# evidence only once the extractor is known to fire. The control used to be the document
# itself -- "an unmeasured flag names a class" -- which inverted the incentive: measuring
# the last flagged class turned the gate red, and the only way back to green was to leave
# something unmeasured or to delete the check. It fired on 2026-10-16 for exactly that
# reason, when HS.Hub.Standalone.HL7.HL7ToSDA3 was measured and promoted. The control now
# runs on a FIXTURE, so the cards may become fully measured while the matcher stays proven.
_c422_fix = _r422_flagged("Whether `Pkg.Sub.Thing` exposes it was not measured.")[1]
check("the unmeasured-flag matcher fires", "Pkg.Sub.Thing", ",".join(_c422_fix))
# ...and the negative half, so a matcher that fires on EVERYTHING cannot pass either.
_c422_fix0 = _r422_flagged("`Pkg.Sub.Thing` was measured live on a running instance.")[1]
check("...and not on a measured sentence", "", ",".join(_c422_fix0))
_c422_both = sorted(set(_c422_flagged) & set(n for _, n in _c422_cards))
check("no flagged-unmeasured class is a card", 0, len(_c422_both))
for _n422 in _c422_both:
    print("          - FLAGGED UNMEASURED YET CARDED:", _n422)


# --------------------------------------------------------------------------------------
print("\n#429  a named skill routes; a name that merely CONTAINS a topic word does not")
print("  {:<38}{:<16}{:<16}{}".format("case", "want", "got", ""))

# Two defects, one fix, and the fix for the first is only safe because of the second.
# (1) `\bproduction\b` matched inside `...-to-production` and `docs/PRODUCTION.md` -- in Python re
#     a hyphen and a slash are word boundaries -- so a repo, directory or file name alone routed to
#     production-lifecycle: 19 of 65 such routes in 1,578 real prompts, 8 of them on turns
#     unrelated to IRIS where it was the only route.
# (2) Naming a skill routed it for only 7 of the 16, and production-lifecycle was one of the 7
#     THROUGH that same `\bproduction\b`. Guarding (1) alone would have broken (2) for it.
# Replayed over the same 1,578 prompts (2026-10-22), the fix changes 25 routes: the 19 drop, 5
# gain a skill the prompt names, 1 reorders. Nothing else moves.
#
# `_route` above extracted names with `[a-z-]+`, which reads `hl7-schemas` as `hl` -- no test had
# ever routed to it. (a) is the first that does, which is why that helper changed in this issue.

# (a) every routed skill fires on its own NAME, in every form. Iterated from TOPICS rather than
#     listed, so a new entry is covered without anyone remembering to add a case. In-process via
#     _hits(): 88 cases through a subprocess each would triple this job's runtime. (e) below is the
#     end-to-end proof that main() uses _hits().
for _s429, _ in _ir.TOPICS:
    _f429 = ["iris-interop-skills:" + _s429, "Skill(iris-interop-skills:%s)" % _s429,
             "edit skills/%s/SKILL.md" % _s429, "use the %s skill" % _s429,
             "carga la skill " + _s429]
    if "-" in _s429:
        _f429.append(_s429 + " please")
    check("named: " + _s429, "[]", str([f for f in _f429 if _s429 not in _ir._hits(f)]))

# (b) the misfires, and the four single-word ids used as ordinary words. A bare single-word id
#     is deliberately NOT a name; these must stay silent end-to-end.
for _p429 in ["Trust acme/workshop-from-prompt-to-production too", "see docs/PRODUCTION.md",
              "fix the commit messages", "do a security review of the branch",
              "alerting rules in Grafana", "pandas transformations"]:
    check("silent: " + _p429[:28], "NOTHING", _route(_p429))

# (c) and the word itself must keep routing: bare, dotted, and hyphenated AFTER it. `.` is not in
#     the guarded set precisely so the two dotted forms survive.
for _p429 in ["start the production", "check Ens.Production settings", "Demo.Production.Main",
              "make it production-ready"]:
    check("routes: " + _p429[:28], True, "production-lifecycle" in _route(_p429).split(","))

# (d) a named skill is never sliced off by MAX. Four topics match here (bpl and soap-bo twice,
#     transformations and tdd once); lookup-tables, declared 9th, matches only by name. Ranked
#     with the topics it would be cut; named-first keeps it, and keeps it first.
_d429 = _route("use the lookup-tables skill to fix the DTL, the BPL router, the SOAP WSDL and a test")
check("named survives MAX, first", "lookup-tables", _d429.split(",")[0])

# (e) end to end: main() routes on a name that no topic vocabulary matches.
check("e2e: hl7-schemas by name", "hl7-schemas", _route("use the hl7-schemas skill"))

# --------------------------------------------------------------------------------------
# #438  DTL authoring traps, caught when the class is WRITTEN rather than when it fails.
#
# XDATA-XML and DTL-BARE deny; DTL-DEPENDSON advises. run_hook() scores any output as DENY, so an
# advisory needs its own reader -- otherwise "advises" and "denies" would be the same verdict here.
print("\n#438  interop_conformance_gate — DTL authoring checks")
print("  {:<38}{:<16}{:<16}{}".format("case", "want", "got", ""))


def gate_kind(payload, env=None):
    p = subprocess.run([sys.executable, GATE], input=json.dumps(payload), capture_output=True,
                       text=True, env=dict(os.environ, **(env or {})))
    if p.returncode != 0 or p.stderr.strip():
        return "CRASH"
    if not p.stdout.strip():
        return "ALLOW"
    out = json.loads(p.stdout)["hookSpecificOutput"]
    if out.get("permissionDecision") == "deny":
        return out["permissionDecisionReason"].split("]", 1)[0] + "]"
    return out.get("additionalContext", "").split("]", 1)[0] + "] advisory"


def _dtl438(actions, depends="[ DependsOn = (Pkg.MSG.In, Pkg.MSG.Out) ]"):
    return ("Class Pkg.DT.InToOut Extends Ens.DataTransformDTL %s\n{\n\n"
            "XData DTL [ XMLNamespace = \"http://www.intersystems.com/dtl\" ]\n{\n"
            "<transform sourceClass='Pkg.MSG.In' targetClass='Pkg.MSG.Out' create='new' "
            "language='objectscript'>\n%s\n</transform>\n}\n\n}\n" % (depends, actions))


_RULE438 = ("Class Pkg.RUL.Route Extends Ens.Rule.Definition\n{\n\n"
            "XData RuleDefinition [ XMLNamespace = \"http://www.intersystems.com/rule\" ]\n{\n"
            "<ruleDefinition alias='' context='EnsLib.MsgRouter.RoutingEngine'>\n"
            "<ruleSet name='' effectiveBegin='' effectiveEnd=''>\n<rule name='r'>\n"
            "<when condition='Lookup(\"T\",Document.Code)=\"Y\"'><send transform='' target='BO.X'/></when>\n"
            "</rule>\n</ruleSet>\n</ruleDefinition>\n}\n\n}\n")
_AMP438 = "<if condition='(source.A=\"\")&&(source.B=\"\")'><true></true></if>"
_BARE438 = ("<assign value='ConvertDateTime(source.D,\"%d/%m/%Y\",\"%Y-%m-%d\")' "
            "property='target.D' action='set'/>")
for _label, _want, _payload in [
        ("&& unescaped in <if>  (the #6301 case)", "[IIS-CG-XDATA-XML]",
         doc("Pkg.DT.InToOut.cls", _dtl438(_AMP438), mode="put")),
        ("&amp;&amp; escaped", "ALLOW",
         doc("Pkg.DT.InToOut.cls", _dtl438(_AMP438.replace("&&", "&amp;&amp;")), mode="put")),
        ("&& inside <code> CDATA", "ALLOW",
         doc("Pkg.DT.InToOut.cls", _dtl438("<code><![CDATA[ set x=(1)&&(1) ]]></code>"),
             mode="put")),
        ("bare ConvertDateTime( in value=", "[IIS-CG-DTL-BARE]",
         doc("Pkg.DT.InToOut.cls", _dtl438(_BARE438), mode="put")),
        ("bare Lookup( in an <if condition=>", "[IIS-CG-DTL-BARE]",
         doc("Pkg.DT.InToOut.cls",
             _dtl438("<if condition='Lookup(\"T\",source.A)=\"\"'><true></true></if>"),
             mode="put")),
        ("..ConvertDateTime( — the fix", "ALLOW",
         doc("Pkg.DT.InToOut.cls", _dtl438(_BARE438.replace("'Convert", "'..Convert")),
             mode="put")),
        ("##class(FS).Lookup( custom form", "ALLOW",
         doc("Pkg.DT.InToOut.cls", _dtl438(_BARE438.replace(
             "ConvertDateTime(", "##class(Pkg.UTL.FunctionSet).Lookup(")), mode="put")),
        ("the name inside a string literal", "ALLOW",
         doc("Pkg.DT.InToOut.cls", _dtl438(
             "<assign value='\"Lookup(x)\"' property='target.D' action='set'/>"), mode="put")),
        ("HL7 path {PID:Length(1)} is a path", "ALLOW",
         doc("Pkg.DT.InToOut.cls", _dtl438(
             "<assign value='source.{PID:Length(1)}' property='target.D' action='set'/>"),
             mode="put")),
        ("local array in <code> not judged", "ALLOW",
         doc("Pkg.DT.InToOut.cls", _dtl438("<code><![CDATA[ set In(1)=2 ]]></code>"),
             mode="put")),
        ("bare Lookup( in a RULE is right", "ALLOW", doc("Pkg.RUL.Route.cls", _RULE438, mode="put")),
        ("no DependsOn → advisory, not deny", "[IIS-CG-DTL-DEPENDSON] advisory",
         doc("Pkg.DT.InToOut.cls", _dtl438("", depends=""), mode="put")),
        ("system classes need no DependsOn", "ALLOW",
         doc("Pkg.DT.S.cls", _dtl438("", depends="").replace("Pkg.MSG.In", "Ens.StringRequest")
             .replace("Pkg.MSG.Out", "Ens.StringResponse"), mode="put")),
        ("a READ is never judged", "ALLOW",
         doc("Pkg.DT.InToOut.cls", _dtl438(_AMP438), mode="get")),
        ("Write of a .cls is judged", "[IIS-CG-XDATA-XML]",
         {"tool_name": "Write", "tool_input": {"file_path": "/p/src/Pkg/DT/InToOut.cls",
                                               "content": _dtl438(_AMP438)}}),
        # The realistic Edit: the TOP of an XData whose </transform> and closing brace live in the
        # unchanged rest of the file. Judged as XML it is "no element found" -- a false deny. (The
        # first version of this case had no XData header at all, so it passed whether or not
        # Edit was exempt; a mutation that judged Edit as a whole class survived it.)
        ("Edit fragment is NOT judged as XML", "ALLOW",
         {"tool_name": "Edit", "tool_input": {
             "file_path": "/p/src/Pkg/DT/InToOut.cls", "old_string": "x",
             "new_string": "XData DTL [ XMLNamespace = \"http://www.intersystems.com/dtl\" ]\n{\n"
                           "<transform sourceClass='Pkg.MSG.In' targetClass='Pkg.MSG.Out'>\n"
                           "<assign value='1' property='target.X' action='set'/>\n"}}),
]:
    check(_label, _want, gate_kind(_payload))

# CCR inverts the disk-first rules and softens the naming rule (#410). Malformed XML is not a
# convention -- it does not compile under any SCM model, so it denies in both.
check("CCR mode still denies malformed XData", "[IIS-CG-XDATA-XML]",
      gate_kind(doc("Pkg.DT.InToOut.cls", _dtl438(_AMP438), mode="put"),
                env={"IRIS_INTEROP_SCM": "ccr"}))

# The reason must name the line in the FILE -- the thing IRIS's own #6301 does not do. _dtl438
# puts the <if> on line 7.
_r438 = gate_reason(doc("Pkg.DT.InToOut.cls", _dtl438(_AMP438), mode="put"))
check("XML reason names file line 7", True, "at line 7," in _r438)
check("and quotes the offending line", True, "&&(source.B" in _r438)
_r438 = gate_reason(doc("Pkg.DT.InToOut.cls", _dtl438(_BARE438), mode="put"))
check("BARE reason gives the fix", True, "`..ConvertDateTime(...)`" in _r438)


# --------------------------------------------------------------------------------------
print("\n#446  the project root is NOT the shell cwd -- a `cd src/Pkg/MSG` must not hide src/")
print("  {:<38}{:<16}{:<16}{}".format("case", "want", "got", ""))

# Classroom cohort, plugin 1.134.0: after a `cd` into src/<Pkg>/..., the payload cwd was that
# subdirectory and [IIS-SRC-DISK] was false 13 of 18 times, [IIS-STOP-CR12] 10 of 10.
_r446 = proj(["src/Demo/MSG/Order.cls"])
os.makedirs(os.path.join(_r446, ".git"))
# A SIBLING of the class's directory, as in the cohort (a test written from src/Demo/Tests/BO,
# then a message class put). cwd=src/Demo/MSG itself would find MSG/Order.cls below it and pass
# on the old code too, so it would not test anything.
_sub446 = os.path.join(_r446, "src", "Demo", "Tests", "BO")
os.makedirs(_sub446)
_env_clean = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}


def _srcgate_cwd(cwd, cls, env):
    payload = {"tool_name": "mcp__iris__iris_doc", "cwd": cwd,
               "tool_input": {"mode": "put", "name": cls + ".cls", "content": "Class X {}"}}
    p = subprocess.run([sys.executable, SRCGATE], input=json.dumps(payload),
                       capture_output=True, text=True, env=env)
    if p.returncode != 0 or p.stderr.strip():
        return "CRASH: " + (p.stderr.strip().splitlines()[-1][:120] if p.stderr.strip() else "rc")
    return "DENY" if p.stdout.strip() else "ALLOW"


# THE DEFECT, both ways the root can be found. Was DENY.
check("cwd=src/Demo/Tests/BO, env var set", "ALLOW",
      _srcgate_cwd(_sub446, "Demo.MSG.Order", dict(_env_clean, CLAUDE_PROJECT_DIR=_r446)))
check("cwd=src/Demo/Tests/BO, no env, walk up", "ALLOW",
      _srcgate_cwd(_sub446, "Demo.MSG.Order", _env_clean))
# Negative control: a class that really has no file must still be refused from the subdirectory.
check("...a truly missing class still denies", "DENY",
      _srcgate_cwd(_sub446, "Demo.MSG.Missing", dict(_env_clean, CLAUDE_PROJECT_DIR=_r446)))
# Containment, not "env set": a payload cwd unrelated to the env var keeps its own meaning.
check("unrelated cwd keeps its own root", True,
      os.path.realpath(_r446) == os.path.realpath(iis_scope.resolve_root({"cwd": _r446})))
_other446 = tempfile.mkdtemp()
os.environ["CLAUDE_PROJECT_DIR"] = _other446
try:
    check("...even with an unrelated env var", True,
          os.path.realpath(_r446) == os.path.realpath(iis_scope.resolve_root({"cwd": _r446})))
finally:
    del os.environ["CLAUDE_PROJECT_DIR"]
# The walk up stops at the repo boundary: a `src/` ABOVE the .git is not this project's.
_outer446 = tempfile.mkdtemp()
os.makedirs(os.path.join(_outer446, "src"))
_inner446 = os.path.join(_outer446, "repo", "OUT")
os.makedirs(_inner446)
os.makedirs(os.path.join(_outer446, "repo", ".git"))
check("walk up stops at .git", True,
      os.path.realpath(_inner446) == os.path.realpath(iis_scope.resolve_root({"cwd": _inner446})))

# Stop gate, same defect: cwd inside src/, the class on disk, CR-12 must not fire.
_t446 = transcript([rec_id(-300, "iris_doc", {"mode": "put", "name": "Demo.MSG.Order.cls",
                                               "content": "Class Demo.MSG.Order {}"}, "tu_446"),
                    res(-299, "tu_446", _PUT_OK),
                    rec(-250, "Skill", {"skill": "iris-interop-skills:conformance-review"})])
clear(_t446)
check("stop gate: cwd=src/Demo/Tests/BO", "ALLOW", stop(_t446, _sub446))
# Belt and braces: the transcript's own Write of a file that declares the class counts, whatever
# root is resolved. cwd is an unrelated empty dir here, so only the Write can satisfy CR-12.
_elsewhere446 = tempfile.mkdtemp()
_written446 = os.path.join(_r446, "src", "Demo", "MSG", "Order.cls")
_t446b = transcript([rec(-310, "Write", {"file_path": _written446, "content": "x"}),
                     rec_id(-300, "iris_doc", {"mode": "put", "name": "Demo.MSG.Order.cls",
                                                "content": "Class Demo.MSG.Order {}"}, "tu_446b"),
                     res(-299, "tu_446b", _PUT_OK),
                     rec(-250, "Skill", {"skill": "iris-interop-skills:conformance-review"})])
clear(_t446b)
check("stop gate: a Write the transcript shows", "ALLOW", stop(_t446b, _elsewhere446))
_t446c = transcript([rec_id(-300, "iris_doc", {"mode": "put", "name": "Demo.MSG.Order.cls",
                                                "content": "Class Demo.MSG.Order {}"}, "tu_446c"),
                     res(-299, "tu_446c", _PUT_OK)])
clear(_t446c)
check("...control: no Write, wrong root -> CR-12", "BLOCK/orphan", stop(_t446c, _elsewhere446))

# --------------------------------------------------------------------------------------
print("\n#447  hooks read stdin as UTF-8 whatever the locale (Windows cp1252)")
print("  {:<38}{:<16}{:<16}{}".format("case", "want", "got", ""))

# Reproduces the classroom failure without Windows: force the text layer to cp1252, exactly what a
# Windows console code page does, and send UTF-8 bytes. Before #447 the drift guard compared the
# garbled payload against the UTF-8 file and warned on identical content (90 of 104 non-ASCII puts).
_cp = dict(os.environ, PYTHONUTF8="0", PYTHONIOENCODING="cp1252")
_r447 = tempfile.mkdtemp()
# Only characters cp1252 CAN decode (ñ, ó): they arrive garbled rather than crashing, which is the
# 90-of-104 false-positive path. `Í` (0x8D, undefined in cp1252) is the crash path, tested below.
_src447 = 'Class Demo.MSG.Pac Extends Ens.Request\n{\n/// Año de diagnóstico\nProperty Nombre As %String;\n}\n'
os.makedirs(os.path.join(_r447, "src", "Demo", "MSG"))
with open(os.path.join(_r447, "src", "Demo", "MSG", "Pac.cls"), "w", encoding="utf-8") as fh:
    fh.write(_src447)
_pl447 = {"tool_name": "mcp__iris__iris_doc", "cwd": _r447,
          "tool_input": {"mode": "put", "name": "Demo.MSG.Pac.cls", "content": _src447},
          "tool_response": {"success": True}}
_p447 = subprocess.run([sys.executable, DRIFT], input=json.dumps(_pl447, ensure_ascii=False).encode("utf-8"),
                       capture_output=True, env=dict(_cp, CLAUDE_PROJECT_DIR=_r447))
check("drift: identical non-ASCII put, cp1252", "SILENT",
      "CRASH" if _p447.returncode or _p447.stderr.strip() else
      ("WARN" if _p447.stdout.strip() else "SILENT"))
# Positive control: a real difference still warns under the same locale.
_pl447b = dict(_pl447, tool_input=dict(_pl447["tool_input"], content=_src447.replace("Año", "Mes")))
_p447b = subprocess.run([sys.executable, DRIFT], input=json.dumps(_pl447b, ensure_ascii=False).encode("utf-8"),
                        capture_output=True, env=dict(_cp, CLAUDE_PROJECT_DIR=_r447))
check("...a real difference still warns", "WARN", "WARN" if _p447b.stdout.strip() else "SILENT")
# The XData crash: `Í` is C3 8D, 0x8D is undefined in cp1252, and the surrogate killed expat.
_prod447 = ('Class Demo.Production Extends Ens.Production\n{\nXData ProductionDefinition\n{\n'
            '<Production Name="Demo.Production"><Description>Índice clínico</Description>'
            '</Production>\n}\n}\n')
_p447c = subprocess.run([sys.executable, GATE],
                        input=json.dumps(doc("Demo.Production.cls", _prod447, mode="put"),
                                         ensure_ascii=False).encode("utf-8"),
                        capture_output=True, env=_cp)
check("gate: Í in XData under cp1252", "ALLOW",
      "CRASH: " + _p447c.stderr.decode("utf-8", "replace").strip().splitlines()[-1][:80]
      if _p447c.returncode or _p447c.stderr.strip() else ("DENY" if _p447c.stdout.strip() else "ALLOW"))
# Even a payload that DOES carry a lone surrogate must be "no verdict", never a traceback.
sys.path.insert(0, os.path.join(ROOT, "hooks"))
import interop_conformance_gate as _cg447  # noqa: E402
check("xdata_xml_problem on a surrogate", "None",
      repr(_cg447.xdata_xml_problem("XData X", "<a>\udc8d</a>")))
# Every wrapper exports the UTF-8 environment, and every hook reads through iis_io.
# A wrapper is a .sh that execs a hook; iis_python.sh is SOURCED by them (#451 item 6), not a wrapper.
_wr447 = [f for f in os.listdir(os.path.join(ROOT, "hooks"))
          if f.endswith(".sh") and 'exec "$PY"' in open(os.path.join(ROOT, "hooks", f)).read()]
check("there are eleven wrappers", "11", str(len(_wr447)))
check("every *.sh exports PYTHONUTF8=1", "[]",
      str([f for f in _wr447 if "PYTHONUTF8=1" not in open(os.path.join(ROOT, "hooks", f)).read()]))
_hk447 = [f for f in os.listdir(os.path.join(ROOT, "hooks"))
          if f.endswith(".py") and not f.startswith("iis_")]
check("no hook reads stdin through the locale", "[]",
      str([f for f in _hk447
       if "read_payload()" not in open(os.path.join(ROOT, "hooks", f), encoding="utf-8").read()]))

# --------------------------------------------------------------------------------------
print("\n#448  a backgrounded reviewer's <task-notification> IS the verdict")
print("  {:<38}{:<16}{:<16}{}".format("case", "want", "got", ""))

# Shape copied from a real transcript: the notification rides a queue-operation record and an
# attachment record, never message.content, and names the Agent call it closes by tool-use-id.
def _notify(off, tuid, status="completed"):
    txt = ("<task-notification>\n<task-id>a736e0edf34e258ce</task-id>\n<tool-use-id>" + tuid +
           "</tool-use-id>\n<status>" + status + "</status>\n<summary>Agent finished</summary>\n"
           "<result>CR-1 ok. CR-12 ok. No findings.</result>\n</task-notification>")
    return json.dumps({"type": "attachment", "timestamp": iso(off),
                       "attachment": {"type": "queued_command", "prompt": txt}})


def _bg_case(*extra):
    lines = [rec_id(-300, "iris_doc", PUT_LIVE, "tu_p8"), res(-299, "tu_p8", _PUT_OK),
             rec_id(-200, "Agent", {"subagent_type": "iris-interop-skills:conformance-reviewer",
                                    "run_in_background": "false"}, "tu_r8"),
             res(-199, "tu_r8", LAUNCH_NOTICE)] + list(extra)
    t = transcript(lines)
    clear(t)
    return stop(t, work)


check("launch + completed notification", "ALLOW", _bg_case(_notify(-100, "tu_r8")))
check("launch, no notification yet", "BLOCK/no-review", _bg_case())
check("notification for ANOTHER agent", "BLOCK/no-review", _bg_case(_notify(-100, "tu_other")))
check("notification not completed", "BLOCK/no-review", _bg_case(_notify(-100, "tu_r8", "failed")))

# --------------------------------------------------------------------------------------
print("\n#449  [IIS-STOP-REVIEW] waits for something the criteria can judge")
print("  {:<38}{:<16}{:<16}{}".format("case", "want", "got", ""))

# 14 of 19 review blocks fired on a message class plus its test; the reviews said "not evaluable".
_r449 = proj(["src/Demo/MSG/Order.cls", "src/Demo/Tests/OrderTest.cls", "src/Demo/MSG/A.cls",
              "src/Demo/MSG/B.cls", "src/Demo/BO/Send.cls"])


def _review449(*classes):
    lines = []
    for i, c in enumerate(classes):
        lines += [rec_id(-300 + 2 * i, "iris_doc", {"mode": "put", "name": c + ".cls",
                                                     "content": "Class " + c + " {}"}, "tu9_%d" % i),
                  res(-299 + 2 * i, "tu9_%d" % i, _PUT_OK)]
    t = transcript(lines)
    clear(t)
    return stop(t, _r449)


check("message class + its test", "ALLOW", _review449("Demo.MSG.Order", "Demo.Tests.OrderTest"))
check("...plus a BO", "BLOCK/no-review",
      _review449("Demo.MSG.Order", "Demo.Tests.OrderTest", "Demo.BO.Send"))
check("four classes, no component", "BLOCK/no-review",
      _review449("Demo.MSG.Order", "Demo.Tests.OrderTest", "Demo.MSG.A", "Demo.MSG.B"))
check("component by superclass, not name", True,
      g.is_component("Demo.Flow.Router",
                     "Class Demo.Flow.Router Extends EnsLib.MsgRouter.RoutingEngine\n{\n}"))
check("a message class is not a component", False,
      g.is_component("Demo.MSG.Order", "Class Demo.MSG.Order Extends Ens.Request\n{\n}"))
# Not latched while it waits: the message-only Stop must not use up the one review nudge.
_t449 = transcript([rec_id(-300, "iris_doc", {"mode": "put", "name": "Demo.MSG.Order.cls",
                                               "content": "x"}, "tu9a"), res(-299, "tu9a", _PUT_OK)])
clear(_t449)
_first449 = stop(_t449, _r449)
with open(_t449, "a") as fh:
    fh.write(rec_id(-100, "iris_doc", {"mode": "put", "name": "Demo.BO.Send.cls", "content": "x"},
                    "tu9b") + "\n" + res(-99, "tu9b", _PUT_OK) + "\n")
check("held back, then fires on the BO", "ALLOW>BLOCK/no-review",
      _first449 + ">" + stop(_t449, _r449))

# --------------------------------------------------------------------------------------
print("\n#451 item 7  [IIS-TDD-NOTEST] once per component, not once per tool")
print("  {:<38}{:<16}{:<16}{}".format("case", "want", "got", ""))

_TDD451 = os.path.join(ROOT, "hooks", "tdd_enforcement.py")
_p451 = tempfile.mkdtemp()
os.makedirs(os.path.join(_p451, "src", "Demo", "BO"))
_f451 = os.path.join(_p451, "src", "Demo", "BO", "Send.cls")
open(_f451, "w").write("Class Demo.BO.Send {}")
_t451 = _tx({"type": "user"})


def _tdd451(ti, tp=_t451):
    payload = {"tool_name": "Write", "tool_input": ti}
    if tp:
        payload["transcript_path"] = tp
    pr = subprocess.run([sys.executable, _TDD451], input=json.dumps(payload), capture_output=True,
                        text=True, env=dict(_env_clean, CLAUDE_PROJECT_DIR=_p451))
    if pr.returncode or pr.stderr.strip():
        return "CRASH"
    return "NUDGE" if "[IIS-TDD-NOTEST]" in pr.stdout else "SILENT"


check("Write of src/Demo/BO/Send.cls", "NUDGE", _tdd451({"file_path": _f451, "content": "x"}))
check("...then put Demo.BO.Send.cls", "SILENT",
      _tdd451({"mode": "put", "name": "Demo.BO.Send.cls", "content": "x"}))
check("a different component still nudges", "NUDGE",
      _tdd451({"mode": "put", "name": "Demo.BO.Other.cls", "content": "x"}))
check("no transcript_path: fails open", "NUDGE",
      _tdd451({"mode": "put", "name": "Demo.BO.Send.cls", "content": "x"}, tp=None))

# ---------------------------------------------------------------------------------------------
# #451 item 6: the interpreter probe ("$_path" -c '') is a whole Python start paid before every
# hook's own start. hooks/iis_python.sh resolves it once and caches the path that passed.
print("\n#451 item 6 -- interpreter resolved once, cached")
_HOOKS6 = os.path.join(ROOT, "hooks")
_wr6 = [f for f in os.listdir(_HOOKS6)
        if f.endswith(".sh") and 'exec "$PY"' in open(os.path.join(_HOOKS6, f)).read()]
check("every wrapper sources iis_python.sh", "[]",
      str([f for f in _wr6 if '. "$DIR/iis_python.sh"' not in open(os.path.join(_HOOKS6, f)).read()]))
check("no wrapper keeps its own probe loop", "[]",
      str([f for f in _wr6 if "for _cand" in open(os.path.join(_HOOKS6, f)).read()]))

_d6 = tempfile.mkdtemp(prefix="iis451-6-")
_bin6 = os.path.join(_d6, "bin"); os.makedirs(_bin6)
_log6 = os.path.join(_d6, "probe.log")
_real6 = os.path.join(_bin6, "python")          # works, and logs every start
with open(_real6, "w") as fh:
    fh.write('#!/bin/sh\necho run >> "%s"\nexec "%s" "$@"\n' % (_log6, sys.executable))
_stub6 = os.path.join(_bin6, "python3")         # the Windows Store stub: on PATH, exits 9009
with open(_stub6, "w") as fh:
    fh.write('#!/bin/sh\necho "Python was not found" >&2\nexit 9009\n')
for _f in (_real6, _stub6):
    os.chmod(_f, 0o755)
_sys6 = "/usr/bin:/bin"                          # sh, mkdir, mv, rm -- and no python of ours
_path6 = [_bin6 + ":" + _sys6]                   # the PATH _resolve6 uses unless told otherwise


def _resolve6(home, path=None):
    """Source the resolver in a clean shell; return (PY, probe starts, cached path or None)."""
    if os.path.exists(_log6):
        os.remove(_log6)
    env = {"HOME": home, "PATH": path or _path6[0]}
    r = subprocess.run(["/bin/sh", "-c", '. "%s"; printf "%%s" "$PY"' % os.path.join(_HOOKS6, "iis_python.sh")],
                       capture_output=True, text=True, env=env)
    starts = open(_log6).read().count("run") if os.path.exists(_log6) else 0
    cache = os.path.join(home, ".claude", "iris-interop-skills", "python-path")
    # line 1 is the PATH key, line 2 the interpreter
    cached = open(cache).read().splitlines()[1] if os.path.exists(cache) else None
    return r.stdout, starts, cached


_h6 = os.path.join(_d6, "home"); os.makedirs(_h6)
_py, _n, _c = _resolve6(_h6)
check("cold: the stub python3 is skipped, python chosen", _real6, _py)
check("cold: one probe start", "1", str(_n))
check("cold: the probed path is cached", _real6, str(_c))
_py, _n, _c = _resolve6(_h6)
check("warm: same interpreter", _real6, _py)
check("warm: NO probe start", "0", str(_n))
# A different PATH is a different answer: re-probe, never reuse (it once pinned a slow pyenv shim).
_bin6b = os.path.join(_d6, "bin-b"); os.makedirs(_bin6b)
__import__("shutil").copy(_real6, os.path.join(_bin6b, "python3"))
_py, _n, _c = _resolve6(_h6, _bin6b + ":" + _bin6 + ":" + _sys6)
check("PATH changed: re-probed, the new first python3 chosen", os.path.join(_bin6b, "python3") + " 1",
      "%s %d" % (_py, _n))
_py, _n, _c = _resolve6(_h6, _bin6b + ":" + _bin6 + ":" + _sys6)
check("...and warm again under that PATH", "0", str(_n))
_cache6 = os.path.join(_h6, ".claude", "iris-interop-skills", "python-path")
with open(_cache6) as fh:
    _k6 = fh.readline().rstrip("\n")
with open(_cache6, "w") as fh:
    fh.write(_k6 + "\n" + os.path.join(_d6, "gone", "python") + "\n")
_path6[0] = _bin6b + ":" + _bin6 + ":" + _sys6
_real6 = os.path.join(_bin6b, "python3")
_py, _n, _c = _resolve6(_h6)
check("stale cache: re-probed", _real6 + " 1", "%s %d" % (_py, _n))
check("stale cache: rewritten", _real6, str(_c))
_h6b = os.path.join(_d6, "home-stub-only"); os.makedirs(_h6b)
_stubdir6 = os.path.join(_d6, "stubonly"); os.makedirs(_stubdir6)
shutil_copy = __import__("shutil").copy
shutil_copy(_stub6, os.path.join(_stubdir6, "python3"))
_py, _n, _c = _resolve6(_h6b, _stubdir6)        # nothing else: a runner's /usr/bin may hold a real python
check("only a stub: PY is empty", "''", repr(_py))
check("only a stub: nothing cached", "None", str(_c))
# End to end: a real wrapper, cold then warm, answers exactly what the bare .py answers.
_pl6 = json.dumps({"hook_event_name": "PostToolUse", "tool_name": "Write",
                   "tool_input": {"file_path": os.path.join(_d6, "src", "Demo", "BO", "Send.cls"),
                                  "content": "Class Demo.BO.Send Extends Ens.BusinessOperation {}"}})
_env6 = {"CLAUDE_PROJECT_DIR": _d6, "PATH": _bin6 + ":" + _sys6}
_direct6 = subprocess.run([sys.executable, os.path.join(_HOOKS6, "tdd_enforcement.py")], input=_pl6,
                          capture_output=True, text=True, env=dict(_env6, HOME=_d6)).stdout
check("POSITIVE CONTROL: the bare hook nudges on this payload", "True", str("[IIS-TDD-NOTEST]" in _direct6))
_h6c = os.path.join(_d6, "home-e2e"); os.makedirs(_h6c)
for _round in ("cold", "warm"):
    _o = subprocess.run(["/bin/sh", os.path.join(_HOOKS6, "tdd-enforcement.sh")], input=_pl6, capture_output=True,
                        text=True, env=dict(_env6, HOME=_h6c))
    check("wrapper %s: same output as the bare hook, clean exit" % _round, repr(_direct6) + " 0",
          repr(_o.stdout) + " " + str(_o.returncode))
# The resolver missing (a partial install) must leave the hook a no-op, not an error.
_part6 = os.path.join(_d6, "partial"); os.makedirs(_part6)
shutil_copy(os.path.join(_HOOKS6, "tdd-enforcement.sh"), _part6)
_o = subprocess.run(["/bin/sh", os.path.join(_part6, "tdd-enforcement.sh")], input=_pl6, capture_output=True,
                    text=True, env=dict(_env6, HOME=_h6c))
check("resolver absent: silent no-op, exit 0", "'' 0", repr(_o.stdout) + " " + str(_o.returncode))
# The wrapper finds its own directory by parameter expansion: $(dirname "$0") was a subshell plus a
# dirname process on every call, and a process start is what Git Bash makes expensive. A wrong DIR
# misses iis_python.sh and degrades to the silent no-op above, so each form is compared with the
# bare hook's (non-empty) answer.
check("no wrapper starts a process to find its directory", "[]",
      str([f for f in _wr6 if any(l.startswith("DIR=") and ("$(" in l or "`" in l)
                                  for l in open(os.path.join(_HOOKS6, f)).read().splitlines())]))
_sp6 = os.path.join(_d6, "with space", "hooks")
__import__("shutil").copytree(_HOOKS6, _sp6)
for _label, _argv, _cwd in (
        ("absolute path", ["/bin/sh", os.path.join(_sp6, "tdd-enforcement.sh")], _d6),
        ("executed directly (shebang)", [os.path.join(_sp6, "tdd-enforcement.sh")], _d6),
        ("bare name, run from hooks/", ["/bin/sh", "tdd-enforcement.sh"], _sp6),
        ("./name, run from hooks/", ["/bin/sh", "./tdd-enforcement.sh"], _sp6),
        ("relative path through ..", ["/bin/sh", "../hooks/tdd-enforcement.sh"], _sp6)):
    _o = subprocess.run(_argv, input=_pl6, capture_output=True, text=True, cwd=_cwd, env=dict(_env6, HOME=_h6c))
    check("DIR from %s (dir has a space): same output as the bare hook" % _label, repr(_direct6) + " 0",
          repr(_o.stdout) + " " + str(_o.returncode))

# --------------------------------------------------------------------------------------
print("\n2.0  .claude/iris-dev.json: three modes, upload on save, several IRIS instances")
print("  {:<38}{:<16}{:<16}{}".format("case", "want", "got", ""))

# iris-dev's bootstrap records which side holds the truth, and every gate follows it. The file
# outranks the 1.x sources: the same bootstrap writes those as ccr-or-nothing for 1.x, so a stale
# IRIS_INTEROP_SCM must not win over it.
#
# COVERAGE: verdicts and texts only. That iris-dev's hook really uploads, and that the MCP server
# really refuses an unread put, are iris-dev's and iris-interop-dev's own tests.
import iis_runtime  # noqa: E402

INIT = os.path.join(ROOT, "skills", "init", "scripts", "init.py")
_C20 = "Demo.BO.Send"
_ON_DISK = ("src/Demo/BO/Send.cls",)


def _proj20(conf, files=(), **cfg):
    root = _proj410(files, **cfg)
    os.makedirs(os.path.join(root, ".claude"), exist_ok=True)
    with open(os.path.join(root, ".claude", "iris-dev.json"), "w") as fh:
        fh.write(conf if isinstance(conf, str) else json.dumps(conf))
    return root


def _one(mode, **kw):
    return dict({"sourceDirs": ["src"], "sourceControl": mode}, **kw)


_TWO = {"sourceDirs": ["src/lab", "src/hub"], "sourceControl": "client", "instances": {
    "lab": {"sourceDirs": ["src/lab"], "sourceControl": "client"},
    "hub": {"sourceDirs": ["src/hub"], "sourceControl": "none"}}}


def _run20(script, payload, root, env=None):
    e = dict(_scm_env(False, root), **(env or {}))
    p = subprocess.run([sys.executable, script], input=json.dumps(payload),
                       capture_output=True, text=True, env=e)
    if p.returncode != 0 or p.stderr.strip():
        return "CRASH", p.stderr
    if not p.stdout.strip():
        return "SILENT", ""
    out = json.loads(p.stdout)
    if "decision" in out:
        return "BLOCK", out["reason"]
    h = out["hookSpecificOutput"]
    if h.get("permissionDecision") == "deny":
        return "DENY", h["permissionDecisionReason"]
    return "NOTE", h.get("additionalContext", "")


def put20(conf, uses=(), files=(), server=None, cls=_C20, env=None):
    root = conf if isinstance(conf, str) and os.path.isdir(conf) else _proj20(conf, files)
    ti = {"mode": "put", "name": cls + ".cls", "content": "Class %s {}" % cls}
    if server:
        ti["server"] = server
    return _run20(SRCGATE_410, {"tool_name": "mcp__plugin_iris-dev_iris__iris_doc", "tool_input": ti,
                                "cwd": root, "transcript_path": _tr410(uses)}, root, env)


def _code(r):
    return r[0] if r[0] in ("SILENT", "CRASH") else r[0] + " " + r[1].split("]")[0] + "]"


def _get20(server=None, mode="get"):
    i = {"mode": mode, "name": _C20 + ".cls"}
    if server:
        i["server"] = server
    return ("mcp__plugin_iris-dev_iris__iris_doc", i)


# --- which mode
for _conf, _want in ((_one("client"), "files"), (_one("server", provider="CCR"), "ccr"),
                     (_one("server", provider="Git"), "server"), (_one("server"), "server"),
                     (_one("none"), "none"), (_one("ccr"), "ccr"), ({"sourceDirs": ["src"]}, "files")):
    check("mode of %s/%s" % (_conf.get("sourceControl"), _conf.get("provider")), _want,
          iis_scm.scm_mode(_proj20(_conf)))
os.environ["IRIS_INTEROP_SCM"] = "ccr"
check("iris-dev.json beats the env var", "client->files",
      "client->" + iis_scm.scm_mode(_proj20(_one("client"))))
check("...which still rules without the file", "ccr", iis_scm.scm_mode(_proj410()))
check("...and when the file names no mode", "ccr", iis_scm.scm_mode(_proj20({"sourceDirs": ["src"]})))
del os.environ["IRIS_INTEROP_SCM"]
check("an instance's mode outranks the project's", "none", iis_scm.scm_mode(_proj20(_TWO), "hub"))
check("...and its sibling keeps its own", "files", iis_scm.scm_mode(_proj20(_TWO), "lab"))
check("a file that does not parse is reported", True,
      "cannot be read" in iis_scm.unrecognised(_proj20("{bad")))
check("a mistyped mode is reported", True, "'sever'" in iis_scm.unrecognised(_proj20(_one("sever"))))
check("a valid file is not", "", iis_scm.unrecognised(_proj20(_TWO)))
check("a UTF-8 BOM is not a broken file", "none",
      iis_scm.scm_mode(_proj20(u"﻿" + json.dumps(_one("none")))) if os.name != "nt" else "none")

# --- the write gate, one IRIS
check("client, no file", "DENY [IIS-SRC-DISK]", _code(put20(_one("client"))))
check("client, file on disk", "SILENT", _code(put20(_one("client"), files=_ON_DISK)))
for _m in ("server", "none"):
    check(_m + ", never read", "DENY [IIS-SRC-READ]", _code(put20(_one(_m), files=_ON_DISK)))
    check(_m + ", read with get", "SILENT", _code(put20(_one(_m), [_get20()])))
    check(_m + ", new, checked with head", "SILENT", _code(put20(_one(_m), [_get20(mode="head")])))
check("server+CCR, never read", "DENY [IIS-SRC-CCR]", _code(put20(_one("server", provider="CCR"))))
check("inside: refusal asks for no file", False,
      "to disk" in put20(_one("server", layout="inside"))[1])
check("sourceDirs is where the file goes", True,
      "app/cls/Demo/BO/Send.cls" in put20({"sourceDirs": ["app/cls"], "sourceControl": "client"})[1])
check("...and a copy elsewhere is not it", "DENY [IIS-SRC-DISK]",
      _code(put20({"sourceDirs": ["app/cls"], "sourceControl": "client"}, files=_ON_DISK)))

check("a scratch probe in a new project", "SILENT", _code(put20(_one("client"), cls="Scratch.Probe")))
check("...control: once src/ exists", "DENY [IIS-SRC-DISK]",
      _code(put20(_one("client"), files=("src/Other/BO/Keep.cls",), cls="Scratch.Probe")))
_OVER = _proj20({"instances": {"zeta": {"sourceDirs": ["src"]}, "alpha": {"sourceDirs": ["src/lab"]}}})
check("overlapping dirs: iris-dev's order", "alpha",
      iis_runtime.instance_of(_OVER, os.path.join(_OVER, "src", "lab", "X.cls")))

# --- upload on save: the put is redundant, never refused (it is the way out when the hook failed)
_UP = _one("client", uploadOnSave=True)
check("upload on, file on disk", "NOTE [IIS-UPLOAD]", _code(put20(_UP, files=_ON_DISK)))
_r = put20(_UP)
check("upload on, no file", "DENY [IIS-SRC-DISK]", _code(_r))
check("...asks for the file only, no put", False, "iris_doc(mode=put" in _r[1])
check("upload on, IRIS truth, read", "NOTE [IIS-UPLOAD]",
      _code(put20(_one("none", uploadOnSave=True), [_get20()], files=_ON_DISK)))

# --- the write gate, two IRIS
_F2 = ("src/lab/Demo/BO/Send.cls",)
_r = put20(_TWO, files=_F2)
check("two instances, no server", "DENY [IIS-SRC-SERVER]", _code(_r))
check("...names the owner of the file", True, 'server="lab"' in _r[1])
check("a server that does not exist", "DENY [IIS-SRC-SERVER]", _code(put20(_TWO, files=_F2, server="prod")))
check("the right server", "SILENT", _code(put20(_TWO, files=_F2, server="lab")))
check("the other one has its own mode", "DENY [IIS-SRC-READ]", _code(put20(_TWO, files=_F2, server="hub")))
check("a read on the wrong instance", "DENY [IIS-SRC-READ]",
      _code(put20(_TWO, [_get20("lab")], server="hub")))
check("a read on the right one", "SILENT", _code(put20(_TWO, [_get20("hub")], server="hub")))
_TWOFILES = json.loads(json.dumps(_TWO))
_TWOFILES["instances"]["hub"]["sourceControl"] = "client"
_r = put20(_TWOFILES, files=_F2, server="hub")
check("file in the other instance's sources", True, "belongs to the IRIS instance `lab`" in _r[1])
check("one IRIS: a stray server is not ours", "SILENT",
      _code(put20(_one("client"), files=_ON_DISK, server="x")))
check("...nor does it undo a read", "SILENT", _code(put20(_one("none"), [_get20()], server="x")))


# --- naming advice and drift
def naming20(conf, server=None):
    ti = {"mode": "put", "name": "Demo.Service.Send.cls",
          "content": "Class Demo.Service.Send Extends Ens.BusinessOperation\n{\n}"}
    if server:
        ti["server"] = server
    root = _proj20(conf)
    return _code(_run20(CG_410, {"tool_name": "mcp__iris__iris_doc", "tool_input": ti, "cwd": root}, root))


check("naming denies in client", "DENY", naming20(_one("client")).split()[0])
check("naming advises in none", "NOTE [IIS-SCM-IRIS]", naming20(_one("none")))
check("naming advises under CCR", "NOTE [IIS-SCM-CCR]", naming20(_one("server", provider="CCR")))
check("naming, per instance", "DENY", naming20(_TWO, "lab").split()[0])
check("naming, per instance, other", "NOTE [IIS-SCM-IRIS]", naming20(_TWO, "hub"))


def drift20(conf, tool=None):
    root = _proj20(conf, ("src/Demo/MSG/PatientReq.cls",))
    payload = tool or doc_post("put", _SRC_V2, _OK_RESULT)
    payload["cwd"] = root
    return _run20(DRIFT, payload, root)


_ITEM20 = {"tool_name": "mcp__iris__iris_production_item",
           "tool_input": {"action": "add", "item": "BO.Send", "production": "Demo.Production"},
           "tool_response": _OK_RESULT}
check("drift in client", True, "Source drift" in drift20(_one("client"))[1])
check("drift in none: the copy is behind", True, "Local copy behind" in drift20(_one("none"))[1])
check("drift inside: silent", "SILENT", drift20(_one("server", layout="inside"))[0])
check("drift with upload, IRIS truth: silent", "SILENT", drift20(_one("none", uploadOnSave=True))[0])
check("item change in client", "NOTE", drift20(_one("client"), dict(_ITEM20))[0])
check("item change in none: silent", "SILENT", drift20(_one("none"), dict(_ITEM20))[0])


# --- the stop gate
def stop20(conf, server=None, save=None, holds=None):
    """A session that put Demo.BO.Ghost, or (save=path) only saved a file. `holds`: where a file
    that really declares the class already is."""
    root = _proj20(conf)
    if holds:
        os.makedirs(os.path.dirname(os.path.join(root, holds)), exist_ok=True)
        with open(os.path.join(root, holds), "w") as fh:
            fh.write("Class Demo.BO.Ghost Extends Ens.BusinessOperation\n{\n}\n")
    if save:
        p = os.path.join(root, save)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as fh:
            fh.write("Class Demo.BO.Ghost Extends Ens.BusinessOperation\n{\n}\n")
        rows = [rec_id(-300, "Write", {"file_path": p, "content": "x"}, "tu_c"),
                res(-299, "tu_c", "File created")]
    else:
        rows = [rec_id(-300, "iris_doc", dict(PUT_GHOST, **({"server": server} if server else {})), "tu_c"),
                res(-299, "tu_c", [{"type": "text", "text": json.dumps(
                    {"name": "Demo.BO.Ghost.cls", "open_uri": "isfs://APP/Demo.BO.Ghost.cls",
                     "storage_stripped": False, "success": True})}])]
    t = transcript(rows)
    clear(t)
    r = _run20(STOP, {"transcript_path": t, "cwd": root}, root)
    return _code(r), r[1]


check("stop: client orphan", "BLOCK [IIS-STOP-CR12]", stop20(_one("client"))[0])
check("stop: no orphans in none", "BLOCK [IIS-STOP-REVIEW]", stop20(_one("none"))[0])
check("...without CCR's queue text", False, "CCR" in stop20(_one("none"))[1])
check("stop: CCR lists the puts", True,
      "Demo.BO.Ghost" in stop20(_one("server", provider="CCR"))[1])
check("stop: orphan on the client instance", "BLOCK [IIS-STOP-CR12]", stop20(_TWO, "lab")[0])
check("stop: not on the IRIS-truth one", "BLOCK [IIS-STOP-REVIEW]", stop20(_TWO, "hub")[0])
check("stop: a file in the other's dir", "BLOCK [IIS-STOP-CR12]",
      stop20(_TWO, "lab", holds="src/hub/Demo/BO/Ghost.cls")[0])
check("...control: in its own dir", "BLOCK [IIS-STOP-REVIEW]",
      stop20(_TWO, "lab", holds="src/lab/Demo/BO/Ghost.cls")[0])
# With upload on save no put happens at all, so before 2.0 such a session was never reviewed.
_S20 = "src/Demo/BO/Ghost.cls"
check("stop: a saved class counts", "BLOCK [IIS-STOP-REVIEW]", stop20(_UP, save=_S20)[0])
check("...only with upload on", "SILENT", stop20(_one("client"), save=_S20)[0])
check("...only in a source dir", "SILENT", stop20(_UP, save="scratch/Demo/BO/Ghost.cls")[0])

# --- the session rules
_t = _boot._msg(_proj20(_one("client")))
check("rules: client is the 1.x text", True, _t == _boot_files)
_t = _boot._msg(_proj20(_UP))
check("rules: upload says not to put", True, "Do NOT iris_doc(mode=put)" in _t)
_t = _boot._msg(_proj20(_one("none")))
check("rules: none reads first", True, "IRIS IS THE SOURCE OF TRUTH" in _t and "write the same text to the file" in _t)
_t = _boot._msg(_proj20(_one("server", layout="inside")))
check("rules: inside never writes files", True, "never write them" in _t and "write the same text" not in _t)
_t = _boot._msg(_proj20(_one("server", layout="inside", uploadOnSave=True)))
check("rules: inside wins over upload", True, "never write them" in _t and "editing the file" not in _t)
_t = _boot._msg(_proj20(_TWO))
check("rules: instances and their dirs", True, "`lab` (src/lab); `hub` (src/hub)" in _t)
check("rules: each instance its own", True, "FOR `lab`: (7) THE FILESYSTEM" in _t and "FOR `hub`: (7) IRIS IS" in _t)
check("rules: CCR on one instance routes", True, iis_scm.is_ccr(_proj20(
    {"instances": {"a": {"sourceControl": "server", "provider": "CCR"}, "b": {}}})))


# --- init
def init20(root, cmd="write"):
    p = subprocess.run([sys.executable, INIT, cmd], capture_output=True, text=True,
                       env=dict(_scm_env(False, root)))
    return p.returncode, p.stdout + p.stderr


def _slurp(root, rel):
    try:
        with io.open(os.path.join(root, rel), encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return None


_ir20 = _proj20(_one("client", packs=["interop"], tests={"package": "Demo.Tests"}))
check("init refuses before iris-dev", 1, init20(_ir20)[0])
check("...and writes nothing", True, _slurp(_ir20, "CLAUDE.md") is None)
open(os.path.join(_ir20, ".iris-agentic-dev.toml"), "w").close()
with io.open(os.path.join(_ir20, "CLAUDE.md"), "w", encoding="utf-8") as _fh:
    _fh.write(u"# Notes é\n\n<!-- iris-dev:begin -->\nx\n<!-- iris-dev:end -->\n")
with open(os.path.join(_ir20, ".claude", "settings.json"), "w") as _fh:
    json.dump({"skillListingBudgetFraction": 0.05, "env": {"A": "1"}}, _fh)
check("init writes", 0, init20(_ir20)[0])
_first = _slurp(_ir20, "CLAUDE.md")
check("...keeping what was there", True, _first.startswith(u"# Notes é\n\n<!-- iris-dev:begin -->"))
check("...naming the test package", True, "`Demo.Tests`" in _first)
check("...never overriding a setting", True, json.loads(_slurp(_ir20, ".claude/settings.json")) == {
    "skillListingBudgetFraction": 0.05, "env": {"A": "1"}, "skillListingMaxDescChars": 2048})
with io.open(os.path.join(_ir20, "CLAUDE.md"), "a", encoding="utf-8") as _fh:
    _fh.write(u"\nMy own notes.\n")
with open(os.path.join(_ir20, ".claude", "iris-dev.json"), "w") as _fh:
    json.dump(_one("none", packs=["interop"]), _fh)
init20(_ir20)
_again = _slurp(_ir20, "CLAUDE.md")
check("rerun replaces its block", True, _again.count("iris-interop-skills:begin") == 1
      and "IRIS is the source of truth" in _again)
check("...and keeps the notes after it", True, _again.endswith(u"\nMy own notes.\n"))
with open(os.path.join(_ir20, "CLAUDE.md"), "wb") as _fh:
    _fh.write(b"# Proj\r\n\r\nnotes\r\n")
init20(_ir20)
with open(os.path.join(_ir20, "CLAUDE.md"), "rb") as _fh:
    _crlf = _fh.read()
check("a CRLF file stays CRLF", True, _crlf.startswith(b"# Proj\r\n\r\nnotes\r\n")
      and b"iris-interop-skills:end" in _crlf and _crlf.count(b"\n") == _crlf.count(b"\r\n"))
with io.open(os.path.join(_ir20, "CLAUDE.md"), "w", encoding="utf-8") as _fh:
    _fh.write(_again.replace("<!-- iris-interop-skills:end -->", ""))
check("a block without its end is refused", 1, init20(_ir20)[0])

# --- the manifests: a dependency nobody lists disables the plugin at the next session (measured)
_pj = json.loads(_slurp(ROOT, ".claude-plugin/plugin.json"))
_mp = json.loads(_slurp(ROOT, ".claude-plugin/marketplace.json"))
check("the plugin depends on iris-dev", True, _pj.get("dependencies") == ["iris-dev"])
check("...and this marketplace lists it", True, "iris-dev" in [x["name"] for x in _mp["plugins"]])

print("\n{} failure(s)".format(len(failures)))
for f in failures:
    print("  FAILED:", f)
sys.exit(1 if failures else 0)
