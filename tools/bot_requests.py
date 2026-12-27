#!/usr/bin/env python3
"""Queue of dashboard/Telegram requests for the user's bots (no Codex needed).

Requests live one JSON object per line in 05_tracker/agent-data/bot-requests.jsonl.
The dashboard server appends to it (see tools/dashboard-actions.patch); bots read and
update it with this CLI:

    python3 tools/bot_requests.py list [--pending]
    python3 tools/bot_requests.py mark ID claimed|done|failed [--note TEXT]

An `apply` request is only the user's authorization for one job and, when present, one
exact CV (cv_document_id/cv_path/cv_sha256). Nothing in this file submits anything;
the bot doing the work follows agent/WORKFLOW.md and records outcomes with
tools/job_agent.py.

Every writer holds an exclusive flock on bot-requests.lock: appends write one line,
updates rewrite the whole file to a temporary file and rename it over the queue.
"""
import argparse
import fcntl
import json
import os
import sys
import tempfile
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import binaries

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "05_tracker/agent-data"
QUEUE_NAME = "bot-requests.jsonl"
LOCK_NAME = "bot-requests.lock"
ACTIONS = ("find_jobs", "prepare_cv", "apply", "message", "answer_blocker")
OPEN = ("pending", "claimed")
TRANSITIONS = {"pending": {"claimed", "done", "failed"}, "claimed": {"done", "failed"}}
HANDOFFS = ("auto", "bots", "codex")


def now():
    return datetime.now(timezone.utc).isoformat()


def queue_path(data=None):
    return Path(data or DATA) / QUEUE_NAME


@contextmanager
def locked(data=None):
    data = Path(data or DATA)
    data.mkdir(parents=True, exist_ok=True)
    with open(data / LOCK_NAME, "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def _parse(lines):
    """Return (records, raw) where raw keeps unparseable lines for faithful rewrites."""
    parsed = []
    for line in lines:
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except ValueError:
            item = None
        parsed.append((item if isinstance(item, dict) else None, line))
    return parsed


def read(data=None):
    path = queue_path(data)
    if not path.is_file():
        return []
    parsed = _parse(path.read_text(encoding="utf-8").splitlines())
    bad = sum(1 for item, _ in parsed if item is None)
    if bad:
        print(f"Warning: skipped {bad} unreadable line(s) in {path}", file=sys.stderr)
    return [item for item, _ in parsed if item is not None]


def append(record, data=None):
    """Append one complete request line under the queue lock."""
    line = (json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8")
    with locked(data):
        fd = os.open(queue_path(data), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(fd, line)
            os.fsync(fd)
        finally:
            os.close(fd)
    return record


def new_request(action, requested_by, **fields):
    if action not in ACTIONS:
        raise ValueError(f"Unknown action {action}")
    if requested_by not in ("dashboard", "telegram"):
        raise ValueError("requested_by must be dashboard or telegram")
    return {"id": str(uuid.uuid4()), "created_at": now(), "action": action, "job_id": None,
            "requested_by": requested_by, "status": "pending", **fields}


def mark(request_id, status, note=None, data=None):
    """Move one request to claimed/done/failed by atomically rewriting the queue."""
    if status not in ("claimed", "done", "failed"):
        raise ValueError("Status must be claimed, done or failed")
    path = queue_path(data)
    with locked(data):
        if not path.is_file():
            raise ValueError("No bot requests yet")
        parsed = _parse(path.read_text(encoding="utf-8").splitlines())
        matches = [item for item, _ in parsed if item and item.get("id") == request_id]
        if not matches:
            raise ValueError(f"No request with id {request_id}")
        item = matches[0]
        current = item.get("status")
        if status not in TRANSITIONS.get(current, set()):
            raise ValueError(f"Request {request_id} is {current}; it cannot become {status}")
        stamp = now()
        item["status"] = status
        item["updated_at"] = stamp
        entry = {"status": status, "at": stamp}
        if note:
            entry["note"] = note
        item.setdefault("history", []).append(entry)
        lines = [json.dumps(item, ensure_ascii=False) if item is not None else raw
                 for item, raw in parsed]
        fd, temp = tempfile.mkstemp(prefix=".bot-requests.", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write("\n".join(lines) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.chmod(temp, 0o600)
            os.replace(temp, path)
        except BaseException:
            Path(temp).unlink(missing_ok=True)
            raise
    return item


def handoff_mode(environ=None, root=None):
    """Return (mode, reason): where dashboard and Telegram requests go.

    FIND_JOB_OS_HANDOFF, else agent/preferences.json "dashboard_handoff", else auto.
    auto (and an explicit codex that cannot run) means Codex when its CLI is found,
    otherwise the bot queue.
    """
    environ = os.environ if environ is None else environ
    root = Path(root or ROOT)
    setting = environ.get("FIND_JOB_OS_HANDOFF", "").strip().lower()
    source = "FIND_JOB_OS_HANDOFF"
    if not setting:
        try:
            prefs = json.loads((root / "agent/preferences.json").read_text())
            setting = str(prefs.get("dashboard_handoff") or "").strip().lower()
            source = "agent/preferences.json dashboard_handoff"
        except (OSError, ValueError):
            setting = ""
    setting = setting or "auto"
    if setting not in HANDOFFS:
        raise ValueError(f"{source} must be one of {', '.join(HANDOFFS)}, not {setting!r}")
    if setting == "bots":
        return "bots", f"{source}=bots"
    try:
        codex = binaries.find("codex", environ)
    except binaries.MissingProgram as exc:
        return "bots", f"{exc}; using the bot queue"
    if codex:
        return "codex", f"Codex CLI at {codex}"
    if setting == "codex":
        return "bots", f"{source}=codex but the Codex CLI was not found; using the bot queue"
    return "bots", "Codex CLI not found; using the bot queue"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("list", help="print requests as a JSON array")
    p.add_argument("--pending", action="store_true", help="only pending requests")
    p = sub.add_parser("mark", help="set a request to claimed, done or failed")
    p.add_argument("id")
    p.add_argument("status", choices=["claimed", "done", "failed"])
    p.add_argument("--note")
    args = parser.parse_args(argv)
    try:
        if args.command == "list":
            records = read()
            if args.pending:
                records = [r for r in records if r.get("status") == "pending"]
            result = records
        else:
            result = mark(args.id, args.status, args.note)
    except (OSError, ValueError) as exc:
        print(f"Bot requests: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
