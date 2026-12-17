#!/usr/bin/env python3
"""How every hook reads its payload: as UTF-8 bytes, never through the locale (#447).

NOT A HOOK. `json.load(sys.stdin)` decodes through `sys.stdin`'s text layer, whose encoding is
the LOCALE's -- on Windows the ANSI code page, cp1252. Claude Code writes the payload as UTF-8,
so every non-ASCII character in a put's `content` (n-tilde, accented vowels: Spanish-language
classes are full of them) arrived garbled. Measured in a classroom cohort on Windows Server 2025
(18 students, 224 transcripts, plugin 1.134.0):

  - [IIS-DRIFT] fired on 90 of 104 puts byte-identical to the file on disk when the content had
    non-ASCII characters, against 5 of 124 for pure ASCII -- the disk copy is read as UTF-8, the
    payload was not, so the two never compared equal;
  - the XData well-formedness check crashed on `I-acute`: `'Í'.encode('utf-8')` is
    C3 8D, 0x8D is undefined in cp1252, and the surrogate that stood in for it cannot be
    re-encoded for expat -- so the check was silently skipped on exactly those classes.

Reading the raw bytes and decoding them as UTF-8 here makes the locale irrelevant. The `*.sh`
wrappers also export PYTHONUTF8=1 / PYTHONIOENCODING=utf-8; that is the belt, this is the braces,
and this half holds when a hook is run by hand or by a test harness without the wrapper.

stdout: every hook emits `json.dumps(...)` with the default `ensure_ascii=True`, which is pure
ASCII whatever the console code page, so output needs no change. `utf8_stdout()` is here for any
hook that ever prints raw text.
"""
import json
import sys


def read_payload():
    """The hook's JSON payload, decoded as UTF-8 from the raw bytes on stdin.

    `errors="replace"`: one undecodable byte must cost one character, never the whole hook.
    Raises on malformed JSON exactly as json.load did, so every caller's existing
    `except Exception: return` still means "never block on a hook bug".
    """
    buf = getattr(sys.stdin, "buffer", None)
    if buf is None:                      # stdin replaced by a text-only object (tests, embedding)
        return json.load(sys.stdin)
    return json.loads(buf.read().decode("utf-8", errors="replace"))


def utf8_stdout():
    """Make raw-text prints UTF-8 regardless of the console code page. Never raises."""
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
