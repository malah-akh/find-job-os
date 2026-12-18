import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import binaries
import dashboard


def executable(folder, name):
    path = Path(folder) / name
    path.write_text("#!/bin/sh\n")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


class ResolverTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "path").mkdir()
        (self.root / "legacy").mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def programs(self, name, legacy, prefer_path, extra=()):
        programs = patch.dict(binaries.PROGRAMS, {name: (name.upper() + "_BIN", legacy, prefer_path)})
        fallbacks = patch.dict(binaries.EXTRA_FALLBACKS, {name: list(extra)})
        class Both:
            def __enter__(self):
                programs.start(); fallbacks.start()
            def __exit__(self, *exc):
                fallbacks.stop(); programs.stop()
        return Both()

    def test_homebrew_folder_is_a_last_resort(self):
        brew = executable(self.root, "pnpm")
        with self.programs("pnpm", self.root / "legacy/pnpm", False, [self.root / "nope", brew]):
            self.assertEqual(binaries.find("pnpm", {"PATH": ""}), str(brew))
        on_path = executable(self.root / "path", "pnpm")
        with self.programs("pnpm", self.root / "legacy/pnpm", False, [brew]):
            self.assertEqual(binaries.find("pnpm", {"PATH": str(self.root / "path")}), str(on_path))

    def test_environment_variable_wins(self):
        chosen = executable(self.root, "custom-codex")
        legacy = executable(self.root / "legacy", "codex")
        executable(self.root / "path", "codex")
        env = {"CODEX_BIN": str(chosen), "PATH": str(self.root / "path")}
        with self.programs("codex", legacy, False):
            self.assertEqual(binaries.find("codex", env), str(chosen))

    def test_existing_mac_location_beats_path_so_mac_behaviour_is_unchanged(self):
        legacy = executable(self.root / "legacy", "codex")
        executable(self.root / "path", "codex")
        with self.programs("codex", legacy, False):
            self.assertEqual(binaries.find("codex", {"PATH": str(self.root / "path")}), str(legacy))

    def test_path_is_used_when_mac_location_is_absent(self):
        on_path = executable(self.root / "path", "pnpm")
        with self.programs("pnpm", self.root / "legacy/pnpm", False):
            self.assertEqual(binaries.find("pnpm", {"PATH": str(self.root / "path")}), str(on_path))

    def test_poppler_keeps_path_before_old_runtime(self):
        legacy = executable(self.root / "legacy", "pdfinfo")
        on_path = executable(self.root / "path", "pdfinfo")
        with self.programs("pdfinfo", legacy, True):
            self.assertEqual(binaries.find("pdfinfo", {"PATH": str(self.root / "path")}), str(on_path))
            self.assertEqual(binaries.find("pdfinfo", {"PATH": str(self.root / "empty")}), str(legacy))

    def test_missing_program_has_actionable_message(self):
        with self.programs("node", self.root / "legacy/node", False):
            self.assertIsNone(binaries.find("node", {"PATH": ""}))
            with self.assertRaisesRegex(binaries.MissingProgram, "set NODE_BIN"):
                binaries.require("node", "build", {"PATH": ""})

    def test_misconfigured_environment_variable_is_an_error(self):
        with self.programs("codex", self.root / "legacy/codex", False):
            with self.assertRaisesRegex(binaries.MissingProgram, "CODEX_BIN=.* is not an executable"):
                binaries.find("codex", {"CODEX_BIN": str(self.root / "nope"), "PATH": ""})


class DashboardLauncherTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "app").mkdir()
        self.app = patch.object(dashboard, "APP", self.root / "app")
        self.data = patch.object(dashboard, "DATA", self.root / "data")
        self.app.start(); self.data.start()

    def tearDown(self):
        self.app.stop(); self.data.stop()
        self.tmp.cleanup()

    def test_explicit_poppler_is_exposed_to_server_through_path(self):
        target = executable(self.root, "pdfinfo-24")
        def fake_find(name):
            return str(target) if name == "pdfinfo" else "/usr/bin/pdftoppm"
        with patch.dict(os.environ, {"PDFINFO_BIN": str(target)}), \
                patch.object(dashboard.binaries, "find", side_effect=fake_find):
            path = dashboard.poppler_path("/usr/bin")
        shim = self.root / "data/state/bin"
        self.assertEqual(path, str(shim) + os.pathsep + "/usr/bin")
        self.assertEqual(os.readlink(shim / "pdfinfo"), str(target))
        self.assertFalse((shim / "pdftoppm").exists())

    def test_default_poppler_leaves_path_unchanged(self):
        with patch.dict(os.environ, {}, clear=False), \
                patch.object(dashboard.binaries, "find", return_value="/usr/bin/pdfinfo"):
            os.environ.pop("PDFINFO_BIN", None); os.environ.pop("PDFTOPPM_BIN", None)
            self.assertEqual(dashboard.poppler_path("/usr/bin"), "/usr/bin")


if __name__ == "__main__":
    unittest.main()
