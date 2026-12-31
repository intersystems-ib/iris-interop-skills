#!/usr/bin/env python3
"""Add the interop layer to a project iris-dev has set up (/iris-interop-skills:init).

    init.py detect    what is there, as JSON; changes nothing
    init.py write     the CLAUDE.md block and the two skill-listing settings; commits nothing

Works on $CLAUDE_PROJECT_DIR, else the current directory. The mode and the source directories are
read through the hooks' own modules, so the block cannot say something the gates do not enforce.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "hooks"))
import iis_runtime  # noqa: E402
import iis_scm  # noqa: E402
import iis_scope  # noqa: E402

BEGIN = ("<!-- iris-interop-skills:begin. Written by /iris-interop-skills:init, which replaces this "
         "block when it runs again; put project notes outside it. -->")
END = "<!-- iris-interop-skills:end -->"
BLOCK = re.compile(r"<!-- iris-interop-skills:begin.*?<!-- iris-interop-skills:end -->", re.S)
SETTINGS = {"skillListingBudgetFraction": 0.03, "skillListingMaxDescChars": 2048}


def die(msg):
    print("init: " + msg, file=sys.stderr)
    sys.exit(1)


def rel(root, path):
    return iis_runtime.shown(root, path)


def dirs(root, server=None):
    return [rel(root, d) for d in iis_runtime.source_dirs(root, server)]


def test_package(root):
    tests = iis_runtime.config(root).get("tests")
    pkg = tests.get("package") if isinstance(tests, dict) else None
    return pkg if isinstance(pkg, str) else ""


def notes(root):
    out = []
    if iis_scm.unrecognised(root):
        out.append(iis_scm.unrecognised(root))
    declared = [rel(root, d) for d in iis_scope.source_roots(root)]
    if os.path.isfile(os.path.join(root, iis_scope.SOURCE_ROOTS_FILE)) and declared != dirs(root):
        out.append(".claude/iis-source-roots (%s) outranks iris-dev's sourceDirs (%s). Delete it "
                   "unless the difference is meant." % (", ".join(declared), ", ".join(dirs(root))))
    if "interop" not in packs(root):
        out.append("iris-dev's config does not list the interop pack: run /iris-dev:bootstrap again "
                   "with it, so the MCP server serves the production tools.")
    return out


def packs(root):
    p = iis_runtime.config(root).get("packs")
    return p if isinstance(p, list) else []


def ready(root):
    return bool(iis_runtime.config(root)) and os.path.isfile(
        os.path.join(root, ".iris-agentic-dev.toml"))


def detect(root):
    print(json.dumps({
        "root": root, "ready": ready(root), "packs": packs(root), "sourceDirs": dirs(root),
        "modes": {k or "project": v for k, v in iis_scm.modes(root).items()},
        "uploadOnSave": {k or "project": iis_scm.uploads(root, k) for k in iis_scm.modes(root)},
        "testPackage": test_package(root), "notes": notes(root) if ready(root) else [],
    }, indent=2))


def how(root, server=None):
    """How a change reaches IRIS, for one IRIS."""
    up = iis_scm.uploads(root, server)
    if iis_scm.is_ccr(root, server):
        return ("IRIS is the source of truth, under CCR: load `iris-interop-skills:ccr-workflow` "
                "before the first change.")
    if not iis_scm.iris_truth(root, server):
        return ("the files are the source of truth. Saving a file uploads and compiles it: no "
                "`iris_doc` put after it." if up else
                "the files are the source of truth. Write the file, then `iris_doc` put the same "
                "text and compile it.")
    if iis_scm.inside(root, server):
        return ("IRIS is the source of truth and its hooks write the local files. Change a class "
                "with `iris_doc` get, then put; never write its file.")
    return ("IRIS is the source of truth. Edit the local copy: saving it uploads and compiles it."
            if up else
            "IRIS is the source of truth. Change a class with `iris_doc` get, then put, then write "
            "the same text to its local copy.")


def block(root):
    def listed(server=None):
        return ", ".join("`%s/`" % d for d in dirs(root, server)) or "the source directories"
    out = [BEGIN, "## Interoperability productions", "",
           "For any production, business service, process or operation, DTL, rule or message class, "
           "load `iris-interop-skills:interop` first; it names the other skills to load.", ""]
    inst = list(iis_runtime.instances(root))
    if inst:
        out.append("- **Several IRIS instances.** Pass `server` on every IRIS tool call:")
        out += ["  - `%s`, classes in %s: %s" % (n, listed(n), how(root, n)) for n in inst]
    else:
        out.append("- **Changing a class:** " + how(root))
    where = "" if inst else " under " + listed()
    out.append("- **Names and places:** `<Package>.<Tipo>.<Name>`, with Tipo one of BS, BP, BO, DT, "
               "RUL or MSG, in `<Package>/<Tipo>/<Name>.cls`" + where + ".")
    pkg = test_package(root)
    out.append("- **Tests:** " + ("in the package `%s`" % pkg if pkg else "in `<Package>.Tests`") +
               ", extending `%UnitTest.TestProduction`, written before the component and run with "
               "`iris_test`.")
    return "\n".join(out + [END])


def newline_of(path):
    """The line ending a file uses, so that writing it back changes only what we add."""
    try:
        with open(path, "rb") as fh:
            return "\r\n" if b"\r\n" in fh.read() else "\n"
    except OSError:
        return "\n"


def write_text(path, text):
    tmp, newline = path + ".tmp", newline_of(path)
    with open(tmp, "w", encoding="utf-8", newline=newline) as fh:
        fh.write(text)
    os.replace(tmp, path)


def write(root):
    if iis_runtime.problem(root):
        die(iis_runtime.problem(root))
    if not ready(root):
        die("iris-dev has not set this project up (.claude/iris-dev.json and .iris-agentic-dev.toml). "
            "Run /iris-dev:bootstrap first, with the interop pack.")
    # Both files are read and checked before either is written.
    spath = os.path.join(root, ".claude", "settings.json")
    conf = {}
    if os.path.isfile(spath):
        try:
            with open(spath, encoding="utf-8-sig") as fh:
                conf = json.load(fh)
        except ValueError:
            die(".claude/settings.json is not valid JSON; nothing was written")
        if not isinstance(conf, dict):
            die(".claude/settings.json is not a JSON object; nothing was written")
    cpath = os.path.join(root, "CLAUDE.md")
    old = ""
    if os.path.isfile(cpath):
        with open(cpath, encoding="utf-8") as fh:
            old = fh.read()
    if old.count("<!-- iris-interop-skills:begin") != len(BLOCK.findall(old)):
        die("CLAUDE.md has an iris-interop-skills block without its end marker (%s); "
            "nothing was written" % END)

    new = block(root)
    if BLOCK.search(old):
        text, what = BLOCK.sub(lambda m: new, old, count=1), "block replaced"
    else:
        text, what = (old.rstrip("\n") + "\n\n" if old.strip() else "") + new + "\n", "block added"
    if text != old:
        write_text(cpath, text)
        print("wrote CLAUDE.md (" + what + ")")
    else:
        print("kept CLAUDE.md (the block is current)")

    missing = {k: v for k, v in SETTINGS.items() if k not in conf}
    if missing:
        conf.update(missing)
        write_text(spath, json.dumps(conf, indent=2, ensure_ascii=False) + "\n")
        print("wrote .claude/settings.json (" + ", ".join(missing) + ")")
    for n in notes(root):
        print("Note: " + n)


def main():
    root = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "detect":
        detect(root)
    elif cmd == "write":
        write(root)
    else:
        print(__doc__, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
