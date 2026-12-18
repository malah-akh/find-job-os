"""Upgrade path for tools/dashboard-actions.patch, exercised with real `git apply`."""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack, redirect_stderr
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import dashboard

GIT = shutil.which("git")


def make_patch(folder, before, after, name):
    """Return a git-format patch turning `before` file contents into `after`."""
    repo = folder / ("repo-" + name)
    repo.mkdir()
    run = lambda *a: subprocess.run(["git", *a], cwd=repo, check=True, capture_output=True)
    run("init", "-q")
    for path, text in before.items():
        (repo / path).write_text(text)
    run("add", "-A")
    run("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base")
    for path, text in after.items():
        target = repo / path
        if text is None:
            target.unlink()
        else:
            target.write_text(text)
    run("add", "-A")
    diff = subprocess.run(["git", "diff", "--cached"], cwd=repo, check=True, capture_output=True, text=True).stdout
    out = folder / f"{name}.patch"
    out.write_text(diff)
    return out


@unittest.skipUnless(GIT, "git is required")
class UpgradeTests(unittest.TestCase):
    PRISTINE = {"main.py": "def run():\n    return 'upstream'\n", "App.tsx": "export const label = 'Run';\n"}
    OLD = {"main.py": "def run():\n    return 'codex'\n"}
    NEW = {"main.py": "def run():\n    return 'bots'\n", "bot_queue.py": "QUEUE = 'bot-requests.jsonl'\n"}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.app = root / "vendor/job-tracker"
        self.app.mkdir(parents=True)
        (self.app / "node_modules").mkdir()
        for name, text in self.PRISTINE.items():
            (self.app / name).write_text(text)
        history = root / "history"
        history.mkdir()
        self.old_patch = make_patch(root, self.PRISTINE, self.OLD, "old")
        shutil.copy(self.old_patch, history / "2026-09-27-codex-buttons.patch")
        self.new_patch = make_patch(root, self.PRISTINE, self.NEW, "new")
        self.stamp = root / "data/state/dashboard-web-build.json"
        self.builds = []
        self.stack = ExitStack()
        for name, value in {"APP": self.app, "PATCH": self.new_patch, "PATCH_HISTORY": history,
                            "BUILD_STAMP": self.stamp}.items():
            self.stack.enter_context(patch.object(dashboard, name, value))
        self.stack.enter_context(patch.object(dashboard.binaries, "require", side_effect=lambda n, p: f"/fake/{n}"))
        self.stack.enter_context(patch.object(dashboard.subprocess, "run", side_effect=self.fake_run))

    def tearDown(self):
        self.stack.close()
        self.tmp.cleanup()

    real_run = staticmethod(subprocess.run)

    def fake_run(self, args, **kwargs):
        if args[0] == "/fake/pnpm":  # the web build
            self.builds.append(args)
            (self.app / "apps/web/dist").mkdir(parents=True, exist_ok=True)
            (self.app / "apps/web/dist/index.html").write_text(f"build {len(self.builds)}")
            return subprocess.CompletedProcess(args, 0)
        return self.real_run(args, **kwargs)

    def main_py(self):
        return (self.app / "main.py").read_text()

    def apply(self, patch_file):
        self.real_run(["git", "apply", str(patch_file)], cwd=self.app, check=True)

    def prepare(self):
        err = io.StringIO()
        with redirect_stderr(err):
            dashboard.prepare_dashboard_actions()
        return err.getvalue()

    def test_pristine_checkout_gets_new_patch_and_build(self):
        self.prepare()
        self.assertIn("'bots'", self.main_py())
        self.assertTrue((self.app / "bot_queue.py").exists())
        self.assertEqual(len(self.builds), 1)
        self.assertEqual(json.loads(self.stamp.read_text())["patch"], dashboard._sha256(self.new_patch))

    def test_older_applied_patch_is_replaced_and_rebuilt(self):
        self.apply(self.old_patch)  # what the Mac has today
        message = self.prepare()
        self.assertIn("Updated the dashboard extension (replaced 2026-09-27-codex-buttons.patch)", message)
        self.assertIn("'bots'", self.main_py())
        self.assertTrue((self.app / "bot_queue.py").exists())
        self.assertEqual(len(self.builds), 1)
        # Second start: already current, nothing rebuilt, no warning.
        self.assertEqual(self.prepare(), "")
        self.assertEqual(len(self.builds), 1)

    def test_current_patch_with_unconfirmed_build_only_warns(self):
        self.apply(self.new_patch)
        message = self.prepare()
        self.assertIn("could not confirm that the dashboard web build matches", message)
        self.assertEqual(self.builds, [])

    def test_missing_node_modules_changes_nothing(self):
        self.apply(self.old_patch)
        (self.app / "node_modules").rmdir()
        with self.assertRaisesRegex(RuntimeError, "node_modules is missing.*Nothing was changed"):
            self.prepare()
        self.assertIn("'codex'", self.main_py())
        self.assertFalse((self.app / "bot_queue.py").exists())

    def test_missing_pnpm_changes_nothing(self):
        self.apply(self.old_patch)
        missing = dashboard.binaries.MissingProgram("pnpm not found.")
        with patch.object(dashboard.binaries, "require", side_effect=missing):
            with self.assertRaisesRegex(RuntimeError, "pnpm not found. Nothing was changed"):
                self.prepare()
        self.assertIn("'codex'", self.main_py())

    def test_failed_new_patch_restores_older_version(self):
        self.apply(self.old_patch)
        real_apply = dashboard._git_apply

        def failing(git, patch_file, *flags):
            if patch_file == self.new_patch and not flags:
                return subprocess.CompletedProcess([], 1, "", "error: simulated conflict")
            return real_apply(git, patch_file, *flags)

        with patch.object(dashboard, "_git_apply", side_effect=failing):
            with self.assertRaisesRegex(RuntimeError, "simulated conflict.*was restored"):
                self.prepare()
        self.assertIn("'codex'", self.main_py())
        self.assertEqual(self.builds, [])

    def test_unknown_local_edits_are_refused_untouched(self):
        (self.app / "main.py").write_text("def run():\n    return 'hand edited'\n")
        with self.assertRaisesRegex(RuntimeError, "neither applied to nor cleanly applicable.*Nothing was changed"):
            self.prepare()
        self.assertIn("hand edited", self.main_py())
        self.assertEqual(self.builds, [])

    def test_failed_build_is_reported_with_next_step(self):
        def broken(args, **kwargs):
            if args[0] == "/fake/pnpm":
                raise subprocess.CalledProcessError(1, args)
            return self.real_run(args, **kwargs)

        with patch.object(dashboard.subprocess, "run", side_effect=broken):
            with self.assertRaisesRegex(RuntimeError, "web build failed.*pnpm run build:web"):
                self.prepare()
        self.assertFalse(self.stamp.exists())


class RealPatchFilesTests(unittest.TestCase):
    def test_current_patch_exists_and_history_is_optional(self):
        self.assertTrue(dashboard.PATCH.is_file(), "tools/dashboard-actions.patch is missing")
        # Earlier patch versions may be kept in tools/dashboard-actions-history/ for upgrades.
        for older in dashboard.PATCH_HISTORY.glob("*.patch"):
            self.assertNotEqual(dashboard._sha256(older), dashboard._sha256(dashboard.PATCH))

    def test_current_patch_never_submits_applications(self):
        text = dashboard.PATCH.read_text()
        self.assertIn("bot-requests.jsonl", text)
        self.assertIn("Nothing has been submitted yet.", text)


class HandoffForServerTests(unittest.TestCase):
    def test_bots_mode_has_no_codex_and_says_where_requests_go(self):
        err = io.StringIO()
        with patch.object(dashboard.bot_requests, "handoff_mode", return_value=("bots", "preferences")), \
                patch.object(dashboard.binaries, "find") as find, redirect_stderr(err):
            self.assertEqual(dashboard.handoff_for_server(), ("bots", None))
        find.assert_not_called()
        self.assertIn("bot-requests.jsonl", err.getvalue())

    def test_codex_mode_passes_the_resolved_cli(self):
        with patch.object(dashboard.bot_requests, "handoff_mode", return_value=("codex", "found")), \
                patch.object(dashboard.binaries, "find", return_value="/x/codex"):
            self.assertEqual(dashboard.handoff_for_server(), ("codex", "/x/codex"))

    def test_invalid_setting_stops_the_launcher(self):
        with patch.object(dashboard.bot_requests, "handoff_mode", side_effect=ValueError("bad value")):
            with self.assertRaisesRegex(RuntimeError, "bad value"):
                dashboard.handoff_for_server()


if __name__ == "__main__":
    unittest.main()
