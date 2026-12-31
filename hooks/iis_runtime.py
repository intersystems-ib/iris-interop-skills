#!/usr/bin/env python3
"""What iris-dev's bootstrap recorded about this project: `.claude/iris-dev.json` (2.0).

One reader, shared by iis_scm (which side holds the truth) and iis_scope (where the sources are),
so the two cannot disagree about the same file. Read, never written: the file is iris-dev's.
Its keys are documented in iris-dev's docs/packs.md. The ones used here:

    sourceDirs      directories holding the ObjectScript, relative to the project root
    sourceControl   client | server | none
    provider        CCR, or another server-side provider's name
    layout          separate (a local copy) | inside (the folder IRIS's hooks export to)
    uploadOnSave    true when iris-dev's hook sends each saved source file to IRIS
    instances       {name: {sourceDirs, sourceControl, provider}}: several IRIS instances. A value
                    of the instance outranks the project's. A file belongs to the instance whose
                    sourceDirs hold it, and the IRIS tools name it in their `server` argument.

ABSENT OR UNREADABLE IS {}: every caller then behaves as 1.x did, on a project without iris-dev.
`problem()` tells an unreadable file apart from an absent one, so the bootstrap can say so.
"""
import json
import os

CONF_FILE = os.path.join(".claude", "iris-dev.json")


def _read(root):
    """(config, problem). A missing file is not a problem; one that does not parse is."""
    if not root:
        return {}, ""
    try:
        with open(os.path.join(root, CONF_FILE), encoding="utf-8-sig") as fh:
            conf = json.load(fh)
    except (FileNotFoundError, NotADirectoryError):
        return {}, ""
    except (OSError, ValueError) as e:
        return {}, "%s cannot be read (%s), so the interop hooks ignore it." % (
            CONF_FILE.replace(os.sep, "/"), type(e).__name__)
    if not isinstance(conf, dict):
        return {}, "%s is not a JSON object, so the interop hooks ignore it." % (
            CONF_FILE.replace(os.sep, "/"))
    return conf, ""


def config(root):
    return _read(root)[0]


def problem(root):
    return _read(root)[1]


def instances(root):
    """{name: settings} for a project with several IRIS instances, else {}."""
    inst = config(root).get("instances")
    if not isinstance(inst, dict):
        return {}
    return {str(k): (v if isinstance(v, dict) else {}) for k, v in inst.items()}


def _dirs(value):
    return [d for d in value if isinstance(d, str) and d.strip()] if isinstance(value, list) else []


def source_dirs(root, server=None):
    """The declared source directories, absolute; those of `server` when it names an instance."""
    inst = instances(root)
    rel = _dirs(inst[server].get("sourceDirs")) if server in inst else _dirs(
        config(root).get("sourceDirs"))
    return [os.path.normpath(os.path.join(root, d)) for d in rel]


def setting(root, key, server=None):
    """A setting of the instance `server`, else the project's, else None."""
    own = instances(root).get(server) or {}
    return own[key] if own.get(key) is not None else config(root).get(key)


def _inside(child, parent):
    try:
        child, parent = os.path.realpath(child), os.path.realpath(parent)
        return os.path.commonpath([child, parent]) == parent
    except ValueError:
        return False                                 # different drives on Windows


def shown(root, path):
    """`path` relative to the project, for a message; as it is when it lies on another drive."""
    try:
        return os.path.relpath(path, root).replace(os.sep, "/")
    except ValueError:
        return path.replace(os.sep, "/")


def in_source_dirs(root, path, server=None):
    return any(_inside(path, d) for d in source_dirs(root, server))


def instance_of(root, path):
    """The instance whose source directories hold `path`, or None. In name order, as iris-dev's own
    hooks look (`jq keys`), so that overlapping directories give both the same answer."""
    for name in sorted(instances(root)):
        if in_source_dirs(root, path, name):
            return name
    return None


def server_of(root, tool_input):
    """The instance a tool call is about: its `server` argument, or the owner of its file."""
    ti = tool_input if isinstance(tool_input, dict) else {}
    named = ti.get("server")
    if isinstance(named, str) and named.strip():
        return named.strip()
    path = ti.get("file_path")
    if isinstance(path, str) and path:
        return instance_of(root, path if os.path.isabs(path) else os.path.join(root, path))
    return None
