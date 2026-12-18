#!/usr/bin/env python3
"""Small local API adapter for the upstream Job Tracker, not an auto-apply bot."""
import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

import binaries
import cv_pdf

BASE = "http://127.0.0.1:3456/api"
FIT_SCORE_KEY = "agent_fit_score"


def fit_score_from_note(text):
    """Read the agent's 0–10 rating from a review note, if one is present."""
    if not re.search(r"\b(fit|assessment|score)\b", text, re.IGNORECASE):
        return None
    scores = re.findall(r"(?<!\d)(10|[0-9])\s*/\s*10\b", text)
    return int(scores[-1]) if scores else None


def latest_fit_score(events):
    for event in reversed(events):
        if event.get("event") != "note" or event.get("meta", {}).get("title") != "Agent review":
            continue
        score = fit_score_from_note(event["meta"].get("note", ""))
        if score is not None:
            return score
    return None


def save_fit_score(job_id, score, detail=None):
    detail = detail or api("/jobs/" + job_id)
    meta = detail.get("meta") or {}
    if meta.get(FIT_SCORE_KEY) == score:
        return False
    api("/jobs/" + job_id, {"meta": {**meta, FIT_SCORE_KEY: score}}, "PATCH")
    return True


def backfill_fit_scores(dry_run=False):
    result = []
    for job in api("/jobs"):
        detail = api("/jobs/" + job["id"])
        score = latest_fit_score(detail["events"])
        if score is None or detail.get("meta", {}).get(FIT_SCORE_KEY) == score:
            continue
        if not dry_run:
            save_fit_score(job["id"], score, detail)
        result.append({"job_id": job["id"], "company": job["company"], "title": job["title"], "score": score})
    return result


def api(path, data=None, method=None):
    req = Request(BASE + path, data=None if data is None else json.dumps(data).encode(),
                  headers={"Content-Type": "application/json"}, method=method)
    with urlopen(req, timeout=20) as res:
        body = res.read()
        return json.loads(body) if body else None


def validated_listing(item):
    value = dict(item)
    for key in ("platform", "platform_id", "title", "company", "url"):
        if not isinstance(value.get(key), str) or not value[key].strip():
            raise ValueError(f"Listing requires {key}")
    url = urlsplit(value["url"])
    if url.scheme != "https" or not url.hostname:
        raise ValueError("Listing URL must be HTTPS")
    if value["platform"] == "linkedin":
        if url.hostname not in ("www.linkedin.com", "linkedin.com"):
            raise ValueError("LinkedIn listing must use linkedin.com")
        if url.path.rstrip("/") != f'/jobs/view/{value["platform_id"]}':
            raise ValueError("LinkedIn URL and job ID disagree")
        value["url"] = f'https://www.linkedin.com/jobs/view/{value["platform_id"]}/'
    value["via"] = "codex_import"
    return value


def import_jobs(path):
    rows = json.loads(Path(path).read_text())
    if not isinstance(rows, list):
        raise ValueError("Import file must be a JSON array")
    # Validate the entire batch before the first write.
    rows = [validated_listing(row) for row in rows]
    result = []
    for row in rows:
        query = urlencode({"platform": row["platform"], "platform_id": row["platform_id"]})
        try:
            old = api("/listings/lookup?" + query)
        except HTTPError as exc:
            if exc.code != 404:
                raise
            old = None
        if old:
            # Preserve human edits; add only missing observations on refresh.
            detail = api("/jobs/" + old["job_id"])
            existing = next(x for x in detail["listings"] if x["id"] == old["listing_id"])
            meta = {**row.get("meta", {}), **existing.get("meta", {})}
            payload = {"meta": meta}
            for key in ("url", "title", "company", "apply_type"):
                if not existing.get(key) and row.get(key):
                    payload[key] = row[key]
            saved = api("/listings/" + old["listing_id"], payload, "PATCH")
        else:
            saved = api("/listings", row)
            if row.get("meta", {}).get("source_status") == "saved":
                api("/events", {"job_id": saved["job_id"], "events": [{"event": "seen", "meta": {"source": "LinkedIn saved jobs; fit not yet assessed"}}]})
        result.append({"title": row["title"], "company": row["company"], **saved, "existing": bool(old)})
    return result


def event_timestamp(value, now=None):
    """Normalize --date to the tracker's UTC ISO format (what the server writes itself).

    A bare date means 12:00 UTC that day. A timestamp needs a UTC offset or Z.
    Event order is a string sort on this field, so the format must match the server's.
    """
    value = (value or "").strip()
    now = now or datetime.now(timezone.utc)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        moment = datetime.fromisoformat(value + "T12:00:00+00:00")
    else:
        try:
            moment = datetime.fromisoformat(value.replace("Z", "+00:00").replace("z", "+00:00"))
        except ValueError:
            raise ValueError("--date must be YYYY-MM-DD or an ISO timestamp such as 2026-10-05T09:30:00Z") from None
        if moment.tzinfo is None:
            raise ValueError("--date timestamp needs a UTC offset or Z, e.g. 2026-10-05T09:30:00+01:00")
    moment = moment.astimezone(timezone.utc)
    if moment > now + timedelta(minutes=5):
        raise ValueError("--date is in the future")
    return moment.isoformat()


STATUS_EVENTS = {"seen", "to_apply", "applied", "in_process", "offered", "skipped", "closed",
                 "withdrawn", "rejected", "ghosted"}


def latest_status_ts(events):
    """Timestamp of the newest status-setting event (organic or correction), if any."""
    stamps = [e["ts"] for e in events if e.get("ts") and
              (e.get("event") in STATUS_EVENTS or str(e.get("event", "")).startswith("corrected:"))]
    return max(stamps, key=lambda ts: datetime.fromisoformat(ts.replace("Z", "+00:00"))) if stamps else None


def check_backdate(detail, ts):
    """Refuse a date that the tracker would log but not project as the current status."""
    latest = latest_status_ts(detail.get("events", []))
    if latest and datetime.fromisoformat(ts) < datetime.fromisoformat(latest.replace("Z", "+00:00")):
        raise ValueError(f"--date {ts} is earlier than this job's latest status event ({latest}); "
                         "the tracker would log it without changing the status. Use a later date, "
                         "or record the history as a note.")


def document_fields(document):
    return dict(line.split(": ", 1) for line in (document.get("content") or "").splitlines() if ": " in line)


def applied_cv(detail, cv_path=None, document_id=None):
    """Resolve the CV used for an application to one of this job's attached CV records.

    The file must exist and still match the SHA-256 recorded when it was attached.
    """
    cvs = [d for d in detail.get("documents", []) if d.get("type") == "cv"]
    if document_id is not None:
        matches = [d for d in cvs if d.get("id") == document_id]
        if not matches:
            raise ValueError(f"Document {document_id} is not a CV attached to this job")
    else:
        wanted = Path(cv_path).expanduser().resolve()
        matches = [d for d in cvs if document_fields(d).get("File")
                   and Path(document_fields(d)["File"]).resolve() == wanted]
        if not matches:
            hint = " (CVs are attached as PDFs; pass the PDF that was submitted)" if wanted.suffix.lower() == ".docx" else ""
            raise ValueError(f"{wanted} is not attached to this job as a CV; run attach-cv first{hint}")
    document = matches[-1]
    fields = document_fields(document)
    file, expected = fields.get("File"), fields.get("SHA256", "")
    if not file or not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise ValueError(f"CV record {document['id']} has no file path and SHA-256")
    path = Path(file)
    if not path.is_file():
        raise ValueError(f"CV file for record {document['id']} is missing: {path}")
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    if actual != expected:
        raise ValueError(f"CV file changed since it was attached (recorded {expected}, now {actual}); "
                         "attach the version that was actually submitted")
    return {"cv_document_id": document["id"], "cv_path": str(path), "cv_sha256": expected}


def status_payload(job_id, status, evidence, ts=None, cv=None):
    if not evidence or not evidence.strip():
        raise ValueError("A status update needs observed evidence or a user decision")
    meta = {"source": "codex", "note": evidence}
    if cv:
        if status != "applied":
            raise ValueError("--cv/--document-id can only be recorded with status applied")
        meta.update(cv)
    payload = {"job_id": job_id, "events": [{"event": status, "meta": meta}]}
    if ts:
        payload["ts"] = ts
    return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    p = sub.add_parser("show"); p.add_argument("job_id")
    p = sub.add_parser("import"); p.add_argument("file")
    p = sub.add_parser("note"); p.add_argument("job_id"); p.add_argument("text")
    p = sub.add_parser("backfill-scores"); p.add_argument("--dry-run", action="store_true")
    p = sub.add_parser("status"); p.add_argument("job_id")
    p.add_argument("status", choices=["seen", "to_apply", "applied", "in_process", "offered", "skipped", "closed", "withdrawn", "rejected", "ghosted"])
    p.add_argument("--evidence", required=True)
    p.add_argument("--date", help="when it happened: YYYY-MM-DD (stored as 12:00 UTC) or ISO timestamp with offset")
    which_cv = p.add_mutually_exclusive_group()
    which_cv.add_argument("--cv", help="applied only: path of the attached CV that was submitted")
    which_cv.add_argument("--document-id", type=int, help="applied only: id of the attached CV record that was submitted")
    p = sub.add_parser("correct"); p.add_argument("job_id")
    p.add_argument("status", choices=["new", "seen", "to_apply", "applied", "in_process", "offered", "skipped", "closed", "withdrawn", "rejected", "ghosted"])
    p.add_argument("--reason", required=True)
    p = sub.add_parser("attach-cv", help="record the CV PDF (a DOCX is exported to PDF first)")
    p.add_argument("job_id"); p.add_argument("file")
    p = sub.add_parser("attach-cover-letter", help="record the cover letter PDF (a DOCX is exported to PDF first)")
    p.add_argument("job_id"); p.add_argument("file")
    args = parser.parse_args()
    try:
        if args.command == "list":
            result = api("/jobs")
        elif args.command == "show":
            result = api("/jobs/" + args.job_id)
        elif args.command == "import":
            result = import_jobs(args.file)
        elif args.command == "backfill-scores":
            result = backfill_fit_scores(args.dry_run)
        elif args.command == "status":
            wants_cv = args.cv is not None or args.document_id is not None
            if wants_cv and args.status != "applied":
                raise ValueError("--cv/--document-id can only be recorded with status applied")
            ts = event_timestamp(args.date) if args.date else None
            cv = None
            if ts or wants_cv:
                detail = api("/jobs/" + args.job_id)
                if ts:
                    check_backdate(detail, ts)
                if wants_cv:
                    cv = applied_cv(detail, args.cv, args.document_id)
            result = api("/events", status_payload(args.job_id, args.status, args.evidence, ts, cv))
            if result["status"] != args.status:
                raise ValueError(f'Status preserved as {result["status"]}; requested transition was not permitted')
        elif args.command == "correct":
            if not args.reason.strip():
                raise ValueError("A correction needs a reason")
            result = api("/jobs/" + args.job_id + "/corrections", {"status": args.status, "reason": args.reason})
        elif args.command == "note":
            result = api("/events", {"job_id": args.job_id, "events": [{"event": "note", "meta": {"title": "Agent review", "note": args.text}}]})
            score = fit_score_from_note(args.text)
            if score is not None:
                save_fit_score(args.job_id, score)
        else:
            source = Path(args.file).resolve(strict=True)
            if source.suffix.lower() not in (".pdf", ".docx"):
                raise ValueError("Use the PDF (or the DOCX it is exported from)")
            # The PDF is the final document; a DOCX is never recorded, only exported.
            file = cv_pdf.pdf_for(source)
            if file != source:
                print(f"Recording {file.name} (verified PDF of {source.name})", file=sys.stderr)
            document_type = "cv" if args.command == "attach-cv" else "cover_letter"
            digest = hashlib.sha256(file.read_bytes()).hexdigest()
            content = f"Prepared locally; not submitted.\nFile: {file}\nSHA256: {digest}"
            detail = api("/jobs/" + args.job_id)
            existing = next((d for d in detail["documents"] if d["type"] == document_type and d["content"] == content), None)
            result = existing or api("/jobs/" + args.job_id + "/documents", {"type": document_type, "provided": False, "content": content})
        print(json.dumps(result, indent=2))
    except (cv_pdf.PdfExportError, binaries.MissingProgram) as exc:
        print(f"Job Tracker: not recorded. {exc}", file=sys.stderr)
        return 1
    except (HTTPError, URLError, ValueError, OSError) as exc:
        print(f"Job Tracker: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
