#!/usr/bin/env python3
"""Start/check the existing Job Tracker app and back up its local database."""
import argparse
import hashlib
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen

import binaries
import bot_requests

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "vendor/job-tracker"
DATA = ROOT / "05_tracker/agent-data"
URL = "http://127.0.0.1:3456"


def healthy():
    try:
        with urlopen(URL + "/health", timeout=2) as res:
            body = json.load(res)
        expected = (APP / "VERSION").read_text().strip()
        return body.get("status") == "ok" and body.get("version") == expected
    except (OSError, ValueError):
        return False


def warn(message):
    print("Warning: " + message, file=sys.stderr)


PATCH = ROOT / "tools/dashboard-actions.patch"
# Earlier versions of the patch, kept so an older applied version can be replaced.
PATCH_HISTORY = ROOT / "tools/dashboard-actions-history"
BUILD_STAMP = DATA / "state/dashboard-web-build.json"


def _sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def _git_apply(git, patch, *flags):
    return subprocess.run([git, "apply", *flags, str(patch)], cwd=APP, capture_output=True, text=True)


def _current_build():
    return {"patch": _sha256(PATCH), "index": _sha256(APP / "apps/web/dist/index.html")}


def _build_tools():
    purpose = "rebuild the dashboard web UI after updating the local patch"
    pnpm = binaries.require("pnpm", purpose)
    node = binaries.require("node", purpose)
    if not (APP / "node_modules").is_dir():
        raise binaries.MissingProgram("vendor/job-tracker/node_modules is missing; run "
                                      "`pnpm install --frozen-lockfile --ignore-scripts` there first.")
    return pnpm, node


def _build_web(pnpm, node):
    env = dict(os.environ, PATH=str(Path(node).parent) + os.pathsep + os.environ.get("PATH", ""))
    try:
        subprocess.run([pnpm, "run", "build:web"], cwd=APP, env=env, check=True)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise RuntimeError(f"The patch was applied, but the web build failed ({exc}). Fix the build "
                           "environment, then run `pnpm run build:web` in vendor/job-tracker before "
                           "restarting; the dashboard would otherwise serve the old UI.") from None
    BUILD_STAMP.parent.mkdir(parents=True, exist_ok=True)
    BUILD_STAMP.write_text(json.dumps(_current_build()))


def _applied_previous(git):
    for older in sorted(PATCH_HISTORY.glob("*.patch"), reverse=True):
        if _git_apply(git, older, "--reverse", "--check").returncode == 0:
            return older
    return None


def _warn_if_build_unconfirmed():
    try:
        recorded = json.loads(BUILD_STAMP.read_text())
    except (OSError, ValueError):
        recorded = None
    if recorded != _current_build():
        warn("could not confirm that the dashboard web build matches tools/dashboard-actions.patch. "
             "If the buttons still mention Codex, run `pnpm run build:web` in vendor/job-tracker "
             "and restart.")


def prepare_dashboard_actions():
    """Keep the local extension applied to the ignored upstream checkout.

    Already current: nothing to do. Pristine checkout: apply and rebuild. An older
    version from tools/dashboard-actions-history applied: reverse it, apply the
    current patch and rebuild; if that fails, the older version is restored.
    """
    if not APP.is_dir():
        return
    git = shutil.which("git")
    if not git:
        raise RuntimeError("git not found; it is needed to check tools/dashboard-actions.patch "
                           "against vendor/job-tracker. Install git and retry.")
    if _git_apply(git, PATCH, "--reverse", "--check").returncode == 0:
        _warn_if_build_unconfirmed()
        return
    previous = None
    forward = _git_apply(git, PATCH, "--check")
    if forward.returncode != 0:
        previous = _applied_previous(git)
        if previous is None:
            raise RuntimeError("tools/dashboard-actions.patch is neither applied to nor cleanly "
                               "applicable to vendor/job-tracker, and no earlier version from "
                               "tools/dashboard-actions-history is applied; the checkout differs from "
                               "the pinned revision in agent/upstream.json "
                               "(https://github.com/malah-akh/job-tracker). Nothing was changed. "
                               "git said: " + (forward.stderr.strip() or "no details"))
    # Resolve the build tools before touching the checkout, so a missing tool cannot
    # leave a new patch applied with a stale web build.
    try:
        pnpm, node = _build_tools()
    except binaries.MissingProgram as exc:
        raise RuntimeError(f"{exc} Nothing was changed.") from None
    if previous is not None:
        removed = _git_apply(git, previous, "--reverse")
        if removed.returncode != 0:
            raise RuntimeError(f"Could not remove the older dashboard patch {previous.name}: "
                               + removed.stderr.strip())
    applied = _git_apply(git, PATCH)
    if applied.returncode != 0:
        detail = applied.stderr.strip()
        if previous is not None:
            restored = _git_apply(git, previous)
            detail += (f" The older version {previous.name} was restored." if restored.returncode == 0
                       else f" Restoring {previous.name} also failed: {restored.stderr.strip()}")
        raise RuntimeError("Could not apply tools/dashboard-actions.patch: " + detail)
    if previous is not None:
        print(f"Updated the dashboard extension (replaced {previous.name}); rebuilding the web UI.",
              file=sys.stderr)
    _build_web(pnpm, node)


def handoff_for_server():
    """Return (mode, codex path or None) for the dashboard buttons and say where they go."""
    try:
        mode, reason = bot_requests.handoff_mode()
    except ValueError as exc:
        raise RuntimeError(str(exc)) from None
    codex = None
    if mode == "codex":
        codex = binaries.find("codex")
    else:
        print("Dashboard buttons will queue requests for your bots in "
              f"05_tracker/agent-data/bot-requests.jsonl ({reason}).", file=sys.stderr)
    return mode, codex


def poppler_path(path):
    """Return PATH for the server so its PDF preview finds pdfinfo/pdftoppm.

    The patched server honours PDFINFO_BIN/PDFTOPPM_BIN itself, then PATH, Homebrew
    folders and the old Codex runtime folder. An explicit PDFINFO_BIN/PDFTOPPM_BIN is
    also exposed through a small folder of symlinks placed first on PATH (kept for
    servers running an older version of the patch); otherwise PATH is unchanged.
    """
    shim = DATA / "state/bin"
    links = {}
    for name in ("pdfinfo", "pdftoppm"):
        variable = binaries.PROGRAMS[name][0]
        try:
            found = binaries.find(name)
        except binaries.MissingProgram as exc:
            warn(f"{exc}. Dashboard CV preview will be unavailable.")
            continue
        if not found:
            warn(f"{name} not found (install poppler or set {variable}). "
                 "Dashboard CV preview will be unavailable.")
        elif os.environ.get(variable, "").strip():
            links[name] = found
    for name in ("pdfinfo", "pdftoppm"):
        link = shim / name
        if name not in links and link.is_symlink():
            link.unlink()
    if not links:
        return path
    shim.mkdir(parents=True, exist_ok=True)
    for name, target in links.items():
        link = shim / name
        if link.is_symlink() or link.exists():
            link.unlink()
        link.symlink_to(target)
    return str(shim) + os.pathsep + path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["start", "stop", "restart", "status", "backup"])
    args = parser.parse_args()
    if args.action == "status":
        online = healthy()
        print(json.dumps({"running": online, "url": URL, "data": str(DATA)}))
        return 0 if online else 1
    DATA.mkdir(parents=True, exist_ok=True)
    if args.action in ("stop", "restart"):
        if healthy():
            lock = json.loads((DATA / "state/server.lock").read_text())
            pid = int((DATA / "server.pid").read_text())
            if lock.get("pid") != pid or lock.get("database") != str(DATA / "jobtracker.db"):
                raise RuntimeError("Cannot verify this workspace owns the running server")
            command = subprocess.check_output(["/bin/ps", "-p", str(pid), "-o", "command="], text=True)
            if "uvicorn app.main:app" not in command or str(APP / "apps/api/.venv/bin/python") not in command:
                raise RuntimeError("Server PID no longer belongs to this dashboard")
            os.kill(pid, signal.SIGTERM)
            for _ in range(40):
                if not healthy():
                    break
                time.sleep(0.25)
            else:
                raise RuntimeError("Server has not stopped; refusing to force termination")
        if args.action == "stop":
            print("Dashboard stopped")
            return 0
    if args.action == "backup":
        source = DATA / "jobtracker.db"
        if not source.is_file():
            raise RuntimeError("No database to back up")
        folder = DATA / "backups"
        folder.mkdir(exist_ok=True)
        target = folder / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + ".sqlite")
        # SQLite's online-backup API takes a consistent snapshot, including WAL data.
        with sqlite3.connect(source.as_uri() + "?mode=ro", uri=True) as src:
            with sqlite3.connect(target) as dst:
                src.backup(dst)
                if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise RuntimeError("Backup integrity check failed")
        os.chmod(target, 0o600)
        print(target)
        return 0
    thread_id = os.environ.get("CODEX_THREAD_ID")
    if thread_id:
        (DATA / "codex-thread-id").write_text(thread_id)
    prepare_dashboard_actions()
    if healthy():
        print(URL)
        return 0
    python = APP / "apps/api/.venv/bin/python"
    if not python.exists() or not (APP / "apps/web/dist/index.html").is_file():
        raise RuntimeError("Dashboard dependencies/build missing; clone https://github.com/malah-akh/job-tracker "
                           "and follow agent/README.md")
    env = dict(os.environ)
    env.update({
        "JOB_TRACKER_PROFILE": "source",
        "JOB_TRACKER_APP_DIR": str(APP),
        "JOB_TRACKER_DATA_DIR": str(DATA),
        "JOB_TRACKER_CONFIG_DIR": str(DATA),
        "JOB_TRACKER_STATE_DIR": str(DATA / "state"),
        "JOB_TRACKER_CONFIG_FILE": str(DATA / "config.env"),
        "DB_PATH": str(DATA / "jobtracker.db"),
        "WEB_DIST_PATH": str(APP / "apps/web/dist"),
        "SCRIPTS_OUTPUT_DIR": str(DATA / "logs"),
        "FIND_JOB_OS_ROOT": str(ROOT),
        "PATH": poppler_path(env.get("PATH", "")),
    })
    mode, codex = handoff_for_server()
    env["FIND_JOB_OS_HANDOFF"] = mode
    if codex:
        env["CODEX_BIN"] = codex
    else:
        env.pop("CODEX_BIN", None)
    log_path = DATA / "server.log"
    with log_path.open("ab") as log:
        process = subprocess.Popen([str(python), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "3456"],
                                   cwd=APP / "apps/api", env=env, stdin=subprocess.DEVNULL,
                                   stdout=log, stderr=log, start_new_session=True)
    for _ in range(40):
        if process.poll() is not None:
            raise RuntimeError(f"Server exited; inspect {log_path}")
        if healthy():
            (DATA / "server.pid").write_text(str(process.pid))
            print(URL)
            return 0
        time.sleep(0.25)
    raise RuntimeError(f"Server has not become healthy; inspect {log_path} before restarting")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, sqlite3.Error, subprocess.SubprocessError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
