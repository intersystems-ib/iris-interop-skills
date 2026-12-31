#!/bin/sh
# /iris-interop-skills:init -- see init.py. Finds a working Python the way the hooks do.
DIR=${0%/*}; [ "$DIR" = "$0" ] && DIR=.
HOOKS=$DIR/../../../hooks
PY=
[ -r "$HOOKS/iis_python.sh" ] && . "$HOOKS/iis_python.sh"
[ -n "$PY" ] || { echo "init: no working Python (python3, python or py) on PATH" >&2; exit 1; }
export PYTHONUTF8=1 PYTHONIOENCODING=utf-8
exec "$PY" "$DIR/init.py" "$@"
