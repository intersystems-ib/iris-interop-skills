# Sourced, never executed, by every hooks/*.sh wrapper: sets PY to a WORKING Python, or to "".
#
# Resolution is python3 -> python -> py, and a candidate is RUN before it is trusted: Windows
# ships a 0-byte Microsoft Store stub named python3.exe in %LOCALAPPDATA%\Microsoft\WindowsApps.
# `command -v` finds it, exec'ing it prints "Python was not found" and exits non-zero, so taking
# the first name that resolves made every hook fail on a machine with a good python.exe one PATH
# entry away.
#
# #451 item 6: that probe is a whole interpreter start, paid on EVERY hook call before the hook's
# own start -- on the classroom's Windows VMs a hook took a median 1.0-1.2 s and an iris_doc put
# runs five. So the path that passed the probe is cached, KEYED ON THE EXACT $PATH it was resolved
# under: a venv, a pyenv switch or another launcher changes PATH, and a cache that ignored it pinned
# whatever came first elsewhere (measured: it pinned a pyenv shim and DOUBLED the hook's time). A
# different PATH, or a cached file that no longer exists, means probe again. Only a path that just
# passed the probe is ever written, so a stub cannot reach the cache. The PATH comparison is a shell
# string test: the hit costs no process at all.
PY=
_iis_dir="${HOME:-}/.claude/iris-interop-skills"
if [ -n "${HOME:-}" ] && [ -r "$_iis_dir/python-path" ]; then
    { IFS= read -r _iis_key && IFS= read -r PY; } < "$_iis_dir/python-path" || PY=
    [ "$_iis_key" = "PATH=$PATH" ] && [ -n "$PY" ] && [ -f "$PY" ] || PY=
fi
if [ -z "$PY" ]; then
    for _cand in python3 python py; do
        _path=$(command -v "$_cand" 2>/dev/null) || continue
        "$_path" -c '' >/dev/null 2>&1 || continue
        PY=$_path
        break
    done
    # Written to a per-process file then renamed: hooks run in parallel and race on a first call.
    if [ -n "$PY" ] && [ -n "${HOME:-}" ] && mkdir -p "$_iis_dir" 2>/dev/null; then
        printf 'PATH=%s\n%s\n' "$PATH" "$PY" > "$_iis_dir/python-path.$$" 2>/dev/null \
            && mv -f "$_iis_dir/python-path.$$" "$_iis_dir/python-path" 2>/dev/null
        rm -f "$_iis_dir/python-path.$$" 2>/dev/null
    fi
fi
