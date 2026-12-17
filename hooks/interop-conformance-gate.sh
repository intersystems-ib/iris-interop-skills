#!/bin/sh
# PreToolUse conformance GATE for iris_doc|iris_compile (iris-interop-skills) — BLOCKS a write/compile
# that violates a hard naming/superclass convention (non-standard .Tipo. segment, or a BS/BO that
# extends the adapter directly), forcing a fix before the class lands. Thin wrapper: exec the .py so
# the hook JSON on stdin reaches Python. Resolves python3 -> python -> py (Windows has no real `python3`, only a Store stub that must be rejected);
# if no interpreter is on PATH, exit 0 (allow) — never block legitimate work on a missing interpreter.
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
exec "$PY" "$DIR/interop_conformance_gate.py"
