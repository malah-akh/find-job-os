import hashlib
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import job_agent


class AgentTests(unittest.TestCase):
    def test_url_and_id_must_match(self):
        item = {"platform": "linkedin", "platform_id": "123", "title": "Engineer", "company": "Example", "url": "https://www.linkedin.com/jobs/view/456/"}
        with self.assertRaises(ValueError):
            job_agent.validated_listing(item)

    def test_tracking_parameters_do_not_change_identity(self):
        item = {"platform": "linkedin", "platform_id": "123", "title": "Engineer", "company": "Example", "url": "https://www.linkedin.com/jobs/view/123/?trackingId=test"}
        self.assertEqual(job_agent.validated_listing(item)["url"], "https://www.linkedin.com/jobs/view/123/")

    def test_status_requires_evidence(self):
        with self.assertRaises(ValueError):
            job_agent.status_payload("a", "applied", " ")

    def test_fit_score_uses_latest_agent_review_and_ignores_other_notes(self):
        events = [
            {"event": "note", "meta": {"title": "Agent review", "note": "Provisional fit 7/10"}},
            {"event": "note", "meta": {"title": "Personal note", "note": "I rate it 10/10"}},
            {"event": "note", "meta": {"title": "Agent review", "note": "After source check, assessment: 6/10"}},
        ]
        self.assertEqual(job_agent.latest_fit_score(events), 6)
        self.assertIsNone(job_agent.fit_score_from_note("No fit score assigned yet"))

    def test_save_fit_score_preserves_other_job_metadata(self):
        detail = {"meta": {"owner": "Jane", "agent_fit_score": 5}}
        with patch.object(job_agent, "api", return_value={}) as api:
            self.assertTrue(job_agent.save_fit_score("job1", 8, detail))
        api.assert_called_once_with(
            "/jobs/job1", {"meta": {"owner": "Jane", "agent_fit_score": 8}}, "PATCH"
        )

    def test_backfill_dry_run_does_not_write(self):
        detail = {
            "meta": {},
            "events": [
                {"event": "note", "meta": {"title": "Agent review", "note": "Fit 8/10"}}
            ],
        }
        with patch.object(job_agent, "api", side_effect=[[{"id": "job1", "company": "Example", "title": "Engineer"}], detail]) as api:
            self.assertEqual(job_agent.backfill_fit_scores(dry_run=True)[0]["score"], 8)
        self.assertEqual(api.call_count, 2)

    def test_refresh_preserves_edits_and_does_not_reset_status(self):
        calls = []
        def fake_api(path, data=None, method=None):
            calls.append((path, data, method))
            if path.startswith("/listings/lookup"):
                return {"job_id": "job1", "listing_id": "listing1"}
            if path == "/jobs/job1":
                return {"status": "applied", "listings": [{"id": "listing1", "title": "Edited title", "company": "Example", "url": "https://www.linkedin.com/jobs/view/123/", "apply_type": "easy_apply", "meta": {"location": "Human correction"}}]}
            return {"job_id": "job1", "listing_id": "listing1"}
        item = [{"platform": "linkedin", "platform_id": "123", "title": "Original title", "company": "Example", "url": "https://www.linkedin.com/jobs/view/123/", "meta": {"source_status": "saved", "location": "Old location"}}]
        with patch.object(job_agent.Path, "read_text", return_value=job_agent.json.dumps(item)), patch.object(job_agent, "api", side_effect=fake_api):
            result = job_agent.import_jobs("unused.json")
        self.assertTrue(result[0]["existing"])
        writes = [c for c in calls if c[1] is not None]
        self.assertEqual(len(writes), 1)
        self.assertEqual(writes[0][1]["meta"]["location"], "Human correction")
        self.assertNotIn("title", writes[0][1])
        self.assertFalse(any(c[0] == "/events" for c in calls))


class StatusDateAndCvTests(unittest.TestCase):
    NOW = datetime(2026, 10, 7, 9, 0, tzinfo=timezone.utc)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cv = Path(self.tmp.name) / "CV.pdf"
        self.cv.write_bytes(b"%PDF reviewed cv")
        self.sha = hashlib.sha256(self.cv.read_bytes()).hexdigest()
        self.detail = {
            "id": "job1", "status": "to_apply",
            "events": [{"event": "created", "ts": "2026-09-20T08:00:00+00:00"},
                       {"event": "to_apply", "ts": "2026-09-24T06:08:52.088128+00:00"},
                       {"event": "note", "ts": "2026-10-06T10:00:00+00:00"}],
            "documents": [
                {"id": 7, "type": "cover_letter", "content": f"Prepared locally; not submitted.\nFile: {self.cv}\nSHA256: {self.sha}"},
                {"id": 8, "type": "cv", "content": f"Prepared locally; not submitted.\nFile: {self.cv}\nSHA256: {self.sha}"},
            ],
        }

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *argv, posted=None):
        calls = []
        def fake_api(path, data=None, method=None):
            calls.append((path, data, method))
            if path == "/jobs/job1":
                return self.detail
            if path == "/events":
                return posted or {"status": data["events"][0]["event"], "hidden": False, "starred": False}
            raise AssertionError(path)
        out, err = io.StringIO(), io.StringIO()
        with patch.object(job_agent, "api", side_effect=fake_api), patch.object(sys, "argv", ["job_agent.py", *argv]), \
                redirect_stdout(out), redirect_stderr(err):
            code = job_agent.main()
        return code, calls, err.getvalue()

    def test_date_only_becomes_noon_utc_in_server_format(self):
        self.assertEqual(job_agent.event_timestamp("2026-09-30", self.NOW), "2026-09-30T12:00:00+00:00")

    def test_timestamps_are_normalized_to_utc(self):
        self.assertEqual(job_agent.event_timestamp("2026-10-05T09:30:00Z", self.NOW), "2026-10-05T09:30:00+00:00")
        self.assertEqual(job_agent.event_timestamp("2026-10-05T10:30:00+01:00", self.NOW), "2026-10-05T09:30:00+00:00")

    def test_bad_naive_or_future_dates_are_refused(self):
        for value in ("30/09/2026", "2026-10-05T09:30:00", "2026-10-08"):
            with self.assertRaises(ValueError):
                job_agent.event_timestamp(value, self.NOW)

    def test_status_with_date_sends_top_level_ts(self):
        code, calls, _ = self.run_cli("status", "job1", "rejected", "--date", "2026-09-30", "--evidence", "Rejection email")
        self.assertEqual(code, 0)
        payload = calls[-1][1]
        self.assertEqual(payload["ts"], "2026-09-30T12:00:00+00:00")
        self.assertEqual(payload["events"][0]["meta"], {"source": "codex", "note": "Rejection email"})

    def test_date_before_latest_status_event_is_refused_before_writing(self):
        code, calls, err = self.run_cli("status", "job1", "applied", "--date", "2026-09-23", "--evidence", "x")
        self.assertEqual(code, 1)
        self.assertIn("earlier than this job's latest status event", err)
        self.assertFalse(any(c[0] == "/events" for c in calls))

    def test_notes_do_not_block_backdating(self):
        code, calls, _ = self.run_cli("status", "job1", "applied", "--date", "2026-10-01", "--evidence", "x")
        self.assertEqual(code, 0)

    def test_applied_with_cv_path_records_document_and_hash(self):
        code, calls, _ = self.run_cli("status", "job1", "applied", "--cv", str(self.cv), "--evidence", "Confirmation seen")
        self.assertEqual(code, 0)
        payload = calls[-1][1]
        self.assertNotIn("ts", payload)
        self.assertEqual(payload["events"][0]["meta"], {
            "source": "codex", "note": "Confirmation seen",
            "cv_document_id": 8, "cv_path": str(self.cv), "cv_sha256": self.sha})

    def test_applied_with_document_id(self):
        code, calls, _ = self.run_cli("status", "job1", "applied", "--document-id", "8", "--evidence", "ok")
        self.assertEqual(code, 0)
        self.assertEqual(calls[-1][1]["events"][0]["meta"]["cv_document_id"], 8)

    def test_unattached_cv_or_cover_letter_id_is_refused(self):
        other = Path(self.tmp.name) / "Other.pdf"
        other.write_bytes(b"other")
        for argv in (("--cv", str(other)), ("--document-id", "7"), ("--document-id", "99")):
            code, calls, err = self.run_cli("status", "job1", "applied", *argv, "--evidence", "ok")
            self.assertEqual(code, 1, argv)
            self.assertFalse(any(c[0] == "/events" for c in calls))

    def test_changed_cv_file_is_refused(self):
        self.cv.write_bytes(b"%PDF edited after attach")
        code, calls, err = self.run_cli("status", "job1", "applied", "--cv", str(self.cv), "--evidence", "ok")
        self.assertEqual(code, 1)
        self.assertIn("changed since it was attached", err)
        self.assertFalse(any(c[0] == "/events" for c in calls))

    def test_cv_only_with_applied_and_evidence_still_required(self):
        code, calls, err = self.run_cli("status", "job1", "rejected", "--cv", str(self.cv), "--evidence", "no")
        self.assertEqual(code, 1)
        self.assertEqual(calls, [])
        with self.assertRaises(ValueError):
            job_agent.status_payload("job1", "applied", " ", cv={"cv_document_id": 8})

    def test_refused_transition_is_still_reported(self):
        code, _, err = self.run_cli("status", "job1", "applied", "--evidence", "ok",
                                    posted={"status": "rejected", "hidden": False, "starred": False})
        self.assertEqual(code, 1)
        self.assertIn("Status preserved as rejected", err)


if __name__ == "__main__":
    unittest.main()
