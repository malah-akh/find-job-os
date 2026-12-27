"""Locate external programs without hardcoding one computer's layout.

Lookup order for every program:
1. its environment variable (for example ``CODEX_BIN``), when set;
2. the location this workspace used on the original development Mac, when it exists there;
3. ``PATH`` (``shutil.which``);
4. common Homebrew/local install folders (``/opt/homebrew/bin``, ``/usr/local/bin``),
   for launches whose ``PATH`` lacks them.

Step 2 comes before step 3 so the Mac keeps using the exact same binaries even if
another copy (say a Homebrew ``pnpm`` or an npm ``codex``) is also on ``PATH``.
Programs whose original lookup already preferred ``PATH`` (poppler) keep that
order: environment variable, ``PATH``, then the old Mac fallback. LibreOffice's
``soffice`` and ``osascript`` (for the Microsoft Word fallback in ``cv_pdf.py``) use
the same PATH-first order, with the macOS app/system location as the fallback.
"""
import os
import shutil
from pathlib import Path

_CODEX_RUNTIME = Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies"

# name: (environment variable, legacy macOS location, prefer PATH over legacy)
PROGRAMS = {
    "codex": ("CODEX_BIN", Path("/Applications/ChatGPT.app/Contents/Resources/codex"), False),
    "pnpm": ("PNPM_BIN", _CODEX_RUNTIME / "bin/fallback/pnpm", False),
    "node": ("NODE_BIN", _CODEX_RUNTIME / "node/bin/node", False),
    "pdfinfo": ("PDFINFO_BIN", _CODEX_RUNTIME / "bin/override/pdfinfo", True),
    "pdftoppm": ("PDFTOPPM_BIN", _CODEX_RUNTIME / "bin/override/pdftoppm", True),
    "pdftotext": ("PDFTOTEXT_BIN", _CODEX_RUNTIME / "bin/override/pdftotext", True),
    "soffice": ("SOFFICE_BIN", Path("/Applications/LibreOffice.app/Contents/MacOS/soffice"), True),
    "osascript": ("OSASCRIPT_BIN", Path("/usr/bin/osascript"), True),
}

# Last-resort install locations, checked after PATH. Codex has none on purpose.
EXTRA_FALLBACKS = {
    name: [Path(folder) / name for folder in ("/opt/homebrew/bin", "/usr/local/bin")]
    for name in ("pnpm", "node", "pdfinfo", "pdftoppm", "pdftotext", "soffice")
}


class MissingProgram(RuntimeError):
    """A required external program could not be found."""


def _executable(path):
    return path.is_file() and os.access(path, os.X_OK)


def find(name, environ=None):
    """Return the absolute path of ``name`` as a string, or None if unavailable.

    An environment variable that names a missing or non-executable file is an
    explicit misconfiguration, so it raises instead of silently falling back.
    """
    environ = os.environ if environ is None else environ
    variable, legacy, prefer_path = PROGRAMS[name]
    configured = environ.get(variable, "").strip()
    if configured:
        candidate = Path(configured).expanduser()
        if not candidate.is_absolute():
            located = shutil.which(configured, path=environ.get("PATH"))
            candidate = Path(located) if located else candidate
        if not _executable(candidate):
            raise MissingProgram(f"{variable}={configured} is not an executable file")
        return str(candidate)
    on_path = shutil.which(name, path=environ.get("PATH"))
    if prefer_path and on_path:
        return on_path
    if _executable(legacy):
        return str(legacy)
    if on_path:
        return on_path
    return next((str(path) for path in EXTRA_FALLBACKS.get(name, []) if _executable(path)), None)


def require(name, purpose, environ=None):
    """Like ``find`` but raise ``MissingProgram`` with an actionable message."""
    found = find(name, environ)
    if not found:
        variable = PROGRAMS[name][0]
        raise MissingProgram(f"{name} not found; it is needed to {purpose}. "
                             f"Install it or set {variable} to its full path.")
    return found
