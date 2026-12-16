#!/bin/sh
# UserPromptSubmit topic router (iris-interop-skills) — match the user prompt against the
# trigger vocabulary the skill frontmatters publish and name the two or three skills that
# actually apply, instead of the three fixed ones SessionStart names before the task is known.
# Thin wrapper: exec the .py so the hook JSON on stdin reaches Python. Resolves the interpreter
# as python3 -> python -> py (Windows has no real `python3`, only a Store stub that must be rejected); no-op if none is on PATH. Advisory only.
PY=
for _cand in python3 python py; do
    _path=$(command -v "$_cand" 2>/dev/null) || continue
    # Being on PATH is not the same as working. Windows ships a 0-byte Microsoft Store
    # stub named python3.exe in %LOCALAPPDATA%\Microsoft\WindowsApps: `command -v` finds
    # it, exec'ing it prints "Python was not found" and exits non-zero. Taking the first
    # name that resolves made every hook fail on a machine that had a perfectly good
    # python.exe one PATH entry away. Run the candidate before trusting it.
    "$_path" -c '' >/dev/null 2>&1 || continue
    PY=$_path
    break
done
[ -n "$PY" ] || exit 0
DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
# #447: Windows decodes stdin through the ANSI code page (cp1252) unless told otherwise.
export PYTHONUTF8=1 PYTHONIOENCODING=utf-8
exec "$PY" "$DIR/interop_route.py"
