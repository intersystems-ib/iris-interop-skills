#!/bin/sh
# Stop gate (iris-interop-skills) — the enforcement point for "before declaring done".
# Blocks at most once per session: when classes were put into IRIS but never saved to disk
# (CR-12), or when the conformance pass never ran. Unlike the other wrappers this one CAN
# block, by design — see hooks/conformance_stop_gate.py and issue #96.
# Thin wrapper: exec the .py so the hook JSON on stdin reaches Python. Resolves the
# interpreter as python3 -> python -> py (Windows has no real `python3`, only a Store stub
# that must be rejected); no-op if none is on PATH, so a machine without Python is never
# gated by a hook it cannot run.
# ${0%/*}, not $(dirname "$0"): a command substitution is a process, and on Git Bash starting
# one is most of what the wrapper costs. Claude Code runs "<root>"/hooks/<name>.sh, so $0 holds
# a '/'; a bare name (sh <name>.sh run from hooks/) falls back to the current directory.
DIR=${0%/*}; [ "$DIR" = "$0" ] && DIR=.
# #451 item 6: the interpreter is resolved (and probed) once per machine, then cached.
PY=
[ -r "$DIR/iis_python.sh" ] && . "$DIR/iis_python.sh"
[ -n "$PY" ] || exit 0
# #447: Windows decodes stdin through the ANSI code page (cp1252) unless told otherwise.
export PYTHONUTF8=1 PYTHONIOENCODING=utf-8
exec "$PY" "$DIR/conformance_stop_gate.py"
