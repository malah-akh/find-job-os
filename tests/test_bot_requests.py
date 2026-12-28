import io
import json
import os
import stat
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import bot_requests


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name) / "agent-data"
        self.patch = patch.object(bot_requests, "DATA", self.data)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = bot_requests.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def queue_lines(self):
        return (self.data / "bot-requests.jsonl").read_text().splitlines()

    def add(self, action="find_jobs", **fields):
        return bot_requests.append(bot_requests.new_request(action, "dashboard", **fields))

    def test_append_writes_one_private_json_line_per_request(self):
        first = self.add()
        second = self.add("apply", job_id="job1", cv_document_id=77, cv_sha256="a" * 64)
        lines = self.queue_lines()
        self.assertEqual([json.loads(line)["id"] for line in lines], [first["id"], second["id"]])
        self.assertEqual(json.loads(lines[1])["status"], "pending")
        self.assertEqual(stat.S_IMODE((self.data / "bot-requests.jsonl").stat().st_mode), 0o600)

    def test_new_request_validates_action_and_requester(self):
        with self.assertRaises(ValueError):
            bot_requests.new_request("submit", "dashboard")
        with self.assertRaises(ValueError):
            bot_requests.new_request("apply", "someone")

    def test_list_and_pending_filter(self):
        a, b = self.add(), self.add("prepare_cv", job_id="job2")
        bot_requests.mark(a["id"], "done")
        code, out, _ = self.cli("list")
        self.assertEqual((code, [r["id"] for r in json.loads(out)]), (0, [a["id"], b["id"]]))
        code, out, _ = self.cli("list", "--pending")
        self.assertEqual([r["id"] for r in json.loads(out)], [b["id"]])

    def test_list_on_empty_queue(self):
        self.assertEqual(self.cli("list", "--pending")[:2], (0, "[]\n"))

    def test_mark_rewrites_atomically_with_history_and_note(self):
        request = self.add()
        code, out, _ = self.cli("mark", request["id"], "claimed", "--note", "grok-scout")
        self.assertEqual(code, 0)
        code, out, _ = self.cli("mark", request["id"], "done", "--note", "3 roles imported")
        item = json.loads(out)
        self.assertEqual(item["status"], "done")
        self.assertEqual([h["status"] for h in item["history"]], ["claimed", "done"])
        self.assertEqual(item["history"][1]["note"], "3 roles imported")
        self.assertEqual(json.loads(self.queue_lines()[0])["status"], "done")
        self.assertEqual(stat.S_IMODE((self.data / "bot-requests.jsonl").stat().st_mode), 0o600)
        self.assertEqual(sorted(p.name for p in self.data.iterdir()), ["bot-requests.jsonl", "bot-requests.lock"])

    def test_claim_is_exclusive_and_finished_requests_are_final(self):
        request = self.add()
        bot_requests.mark(request["id"], "claimed")
        code, _, err = self.cli("mark", request["id"], "claimed")
        self.assertEqual(code, 1)
        self.assertIn("is claimed; it cannot become claimed", err)
        bot_requests.mark(request["id"], "failed", "form needs salary")
        for status in ("claimed", "done"):
            with self.assertRaises(ValueError):
                bot_requests.mark(request["id"], status)

    def test_unknown_id_and_bad_status(self):
        self.add()
        self.assertEqual(self.cli("mark", "nope", "done")[0], 1)
        with self.assertRaises(SystemExit):
            with redirect_stderr(io.StringIO()):
                bot_requests.main(["mark", "x", "submitted"])

    def test_unreadable_lines_are_kept_on_rewrite(self):
        request = self.add()
        with open(self.data / "bot-requests.jsonl", "a") as stream:
            stream.write("{not json\n")
        code, out, err = self.cli("list")
        self.assertEqual(len(json.loads(out)), 1)
        self.assertIn("skipped 1 unreadable line", err)
        bot_requests.mark(request["id"], "claimed")
        self.assertEqual(self.queue_lines()[1], "{not json")

    def test_concurrent_appends_and_rewrites_lose_nothing(self):
        seed = self.add()
        errors = []

        def appender():
            try:
                for _ in range(25):
                    self.add("prepare_cv", job_id="job")
            except Exception as exc:  # pragma: no cover - surfaced below
                errors.append(exc)

        def marker():
            try:
                bot_requests.mark(seed["id"], "claimed")
                for _ in range(10):
                    bot_requests.read()
                bot_requests.mark(seed["id"], "done")
            except Exception as exc:  # pragma: no cover
                errors.append(exc)

        threads = [threading.Thread(target=appender) for _ in range(4)] + [threading.Thread(target=marker)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        records = bot_requests.read()
        self.assertEqual(len(records), 101)
        self.assertEqual(next(r for r in records if r["id"] == seed["id"])["status"], "done")

    def test_reads_lines_written_by_the_dashboard_server(self):
        # Same shape the patched server appends (see vendor test_find_job_os_actions.py).
        server_line = {"id": "11111111-2222-3333-4444-555555555555", "created_at": "2026-10-07T09:00:00+00:00",
                       "action": "apply", "job_id": "c9639ab218e54c1d87ea16283c33482d",
                       "job_title": "Forward Deployed Engineer, Remote", "job_company": "Example Co",
                       "job_url": "https://job-boards.greenhouse.io/exampleco/jobs/1234567",
                       "requested_by": "dashboard", "status": "pending", "instructions": "...",
                       "cv_document_id": 77, "cv_path": "/x/CV.pdf", "cv_sha256": "b" * 64}
        self.data.mkdir(parents=True)
        (self.data / "bot-requests.jsonl").write_text(json.dumps(server_line) + "\n")
        item = bot_requests.mark(server_line["id"], "claimed", "apply bot")
        self.assertEqual((item["cv_document_id"], item["status"]), (77, "claimed"))


class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "agent").mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def prefs(self, value):
        (self.root / "agent/preferences.json").write_text(json.dumps({"dashboard_handoff": value}))

    def mode(self, environ, codex=None):
        with patch.object(bot_requests.binaries, "find", return_value=codex):
            return bot_requests.handoff_mode(environ, self.root)[0]

    def test_auto_uses_codex_only_when_found(self):
        self.assertEqual(self.mode({}, codex=None), "bots")
        self.assertEqual(self.mode({}, codex="/Applications/codex"), "codex")

    def test_preference_bots_wins_even_when_codex_exists(self):
        self.prefs("bots")
        self.assertEqual(self.mode({}, codex="/Applications/codex"), "bots")

    def test_environment_overrides_preferences(self):
        self.prefs("bots")
        self.assertEqual(self.mode({"FIND_JOB_OS_HANDOFF": "codex"}, codex="/x/codex"), "codex")
        self.assertEqual(self.mode({"FIND_JOB_OS_HANDOFF": "codex"}, codex=None), "bots")

    def test_invalid_setting_is_an_error(self):
        with self.assertRaisesRegex(ValueError, "must be one of"):
            self.mode({"FIND_JOB_OS_HANDOFF": "grok"})

    def test_misconfigured_codex_bin_falls_back_to_bots(self):
        error = bot_requests.binaries.MissingProgram("CODEX_BIN=/nope is not an executable file")
        with patch.object(bot_requests.binaries, "find", side_effect=error):
            mode, reason = bot_requests.handoff_mode({}, self.root)
        self.assertEqual(mode, "bots")
        self.assertIn("CODEX_BIN=/nope", reason)

    def test_workspace_preference_is_bots(self):
        prefs = json.loads((Path(__file__).resolve().parents[1] / "agent/preferences.json").read_text())
        self.assertEqual(prefs.get("dashboard_handoff"), "bots")


if __name__ == "__main__":
    unittest.main()
