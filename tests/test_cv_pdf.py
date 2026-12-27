import ast
import hashlib
import io
import os
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import binaries
import cv_pdf
import job_agent

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    '</Types>')
RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
    '</Relationships>')


def make_docx(path, *paragraphs):
    """A minimal real DOCX; each paragraph is a list of runs, "\t" marks a tab."""
    body = ""
    for runs in paragraphs:
        body += "<w:p>" + "".join(
            "<w:r><w:tab/></w:r>" if run == "\t" else f'<w:r><w:t xml:space="preserve">{run}</w:t></w:r>'
            for run in ([runs] if isinstance(runs, str) else runs)) + "</w:p>"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", CONTENT_TYPES)
        archive.writestr("_rels/.rels", RELS)
        archive.writestr("word/document.xml", f'<w:document xmlns:w="{W}"><w:body>{body}</w:body></w:document>')
    return path


def stub_converter(text=None, calls=None):
    """Writes a fake PDF holding the DOCX's own words, or `text` when given."""
    def convert(docx, pdf):
        if calls is not None:
            calls.append((docx, pdf))
        words = " ".join(cv_pdf.docx_words(docx)) if text is None else text
        pdf.write_bytes(b"%PDF-1.7\n" + words.encode())
    return convert


def fake_pdf_words(path, environ=None):
    words = cv_pdf._words(Path(path).read_bytes()[len(b"%PDF-1.7\n"):].decode())
    return [words, words]


def executable(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


class Workspace(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()  # macOS: /var -> /private/var
        self.docx = make_docx(self.root / "CV.docx", "Sample Candidate",
                              ["Solutions ", "Engineer", "\t", "2024–Present"], "• Led on-premises rollouts")
        words = patch.object(cv_pdf, "pdf_word_orders", side_effect=fake_pdf_words)
        words.start()
        self.addCleanup(words.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def leftovers(self):
        return [p.name for p in self.root.iterdir() if p.name.startswith(".cv_pdf-")]


class DocxTextTests(unittest.TestCase):
    def test_runs_tabs_and_bullets_become_words(self):
        with tempfile.TemporaryDirectory() as tmp:
            docx = make_docx(Path(tmp) / "a.docx", ["Lead", "\t", "Jul 2024"], "• one-two")
            self.assertEqual(cv_pdf.docx_words(docx), ["Lead", "Jul", "2024", "one-two"])

    def test_word_wrapped_at_its_hyphen_is_one_word(self):
        self.assertEqual(cv_pdf._words("including on-\n   premises install"), ["including", "on-premises", "install"])


class ExportTests(Workspace):
    def test_writes_verified_pdf_beside_the_docx(self):
        calls = []
        pdf = cv_pdf.export_pdf(self.docx, available=[("stub", stub_converter(calls=calls))])
        self.assertEqual(pdf, self.docx.with_suffix(".pdf"))
        self.assertTrue(pdf.read_bytes().startswith(b"%PDF-"))
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.leftovers(), [])

    def test_text_mismatch_deletes_the_pdf_and_keeps_the_old_one(self):
        old = self.docx.with_suffix(".pdf")
        old.write_bytes(b"%PDF-1.7\nprevious version")
        with self.assertRaisesRegex(cv_pdf.PdfExportError, "differs from the DOCX.*deleted"):
            cv_pdf.export_pdf(self.docx, available=[("stub", stub_converter("Sample Candidate Invented"))])
        self.assertEqual(old.read_bytes(), b"%PDF-1.7\nprevious version")
        self.assertEqual(self.leftovers(), [])

    def test_falls_back_to_the_next_converter(self):
        def broken(docx, pdf):
            raise subprocess.CalledProcessError(1, "soffice")
        word_calls = []
        pdf = cv_pdf.export_pdf(self.docx, available=[
            ("LibreOffice", broken), ("Bad", stub_converter("wrong words")),
            ("Microsoft Word", stub_converter(calls=word_calls))])
        self.assertTrue(pdf.is_file())
        self.assertEqual(len(word_calls), 1)

    def test_no_converter_is_a_clear_refusal(self):
        with self.assertRaisesRegex(cv_pdf.PdfExportError, "install LibreOffice.*SOFFICE_BIN"):
            cv_pdf.export_pdf(self.docx, available=[])
        self.assertFalse(self.docx.with_suffix(".pdf").exists())

    def test_unreadable_pdf_is_deleted_and_the_next_converter_tried(self):
        calls = []
        def unreadable(docx, pdf):
            pdf.write_bytes(b"not really a pdf")
        def words(path, environ=None):
            if Path(path).read_bytes() == b"not really a pdf":
                raise cv_pdf.PdfExportError("pdftotext could not read CV.pdf")
            return fake_pdf_words(path)
        with patch.object(cv_pdf, "pdf_word_orders", side_effect=words):
            pdf = cv_pdf.export_pdf(self.docx, available=[("Broken", unreadable), ("Good", stub_converter(calls=calls))])
        self.assertTrue(pdf.read_bytes().startswith(b"%PDF-"))
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.leftovers(), [])

    def test_converter_that_writes_nothing_is_reported(self):
        with self.assertRaisesRegex(cv_pdf.PdfExportError, "produced no PDF"):
            cv_pdf.export_pdf(self.docx, available=[("stub", lambda docx, pdf: None)])

    def test_only_docx_is_exported(self):
        other = self.root / "CV.txt"
        other.write_text("x")
        with self.assertRaises(cv_pdf.PdfExportError):
            cv_pdf.export_pdf(other, available=[("stub", stub_converter())])


class PdfForTests(Workspace):
    def test_pdf_is_used_as_is_but_must_really_be_a_pdf(self):
        pdf = self.root / "Final.pdf"
        pdf.write_bytes(b"%PDF-1.7\nx")
        self.assertEqual(cv_pdf.pdf_for(pdf, available=[]), pdf)
        fake = self.root / "Renamed.pdf"
        fake.write_bytes(self.docx.read_bytes())
        with self.assertRaisesRegex(cv_pdf.PdfExportError, "not a PDF"):
            cv_pdf.pdf_for(fake, available=[])

    def test_matching_sibling_pdf_is_reused_without_converting(self):
        sibling = cv_pdf.export_pdf(self.docx, available=[("stub", stub_converter())])
        before = sibling.read_bytes()
        calls = []
        self.assertEqual(cv_pdf.pdf_for(self.docx, available=[("stub", stub_converter(calls=calls))]), sibling)
        self.assertEqual(calls, [])
        self.assertEqual(sibling.read_bytes(), before)

    def test_stale_sibling_pdf_is_refused_not_overwritten(self):
        sibling = self.docx.with_suffix(".pdf")
        sibling.write_bytes(b"%PDF-1.7\nan older CV")
        with self.assertRaisesRegex(cv_pdf.PdfExportError, "does not match"):
            cv_pdf.pdf_for(self.docx, available=[("stub", stub_converter())])
        self.assertEqual(sibling.read_bytes(), b"%PDF-1.7\nan older CV")

    def test_unreadable_sibling_pdf_is_a_clear_refusal(self):
        sibling = self.docx.with_suffix(".pdf")
        sibling.write_bytes(b"%PDF-1.7\nbroken")
        failing = patch.object(cv_pdf, "pdf_word_orders", side_effect=cv_pdf.PdfExportError("pdftotext could not read CV.pdf"))
        with failing, self.assertRaisesRegex(cv_pdf.PdfExportError, "could not read"):
            cv_pdf.pdf_for(self.docx, available=[("stub", stub_converter())])
        self.assertEqual(sibling.read_bytes(), b"%PDF-1.7\nbroken")

    def test_docx_without_sibling_is_exported(self):
        self.assertEqual(cv_pdf.pdf_for(self.docx, available=[("stub", stub_converter())]),
                         self.docx.with_suffix(".pdf"))


class ConverterDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_libreoffice_first_then_word_on_macos(self):
        soffice = executable(self.root / "bin/soffice")
        osascript = executable(self.root / "bin/osascript")
        word = self.root / "Microsoft Word.app"
        word.mkdir()
        env = {"PATH": str(self.root / "bin")}
        with patch.object(cv_pdf, "WORD_APP", word), \
                patch.dict(binaries.PROGRAMS, {"osascript": ("OSASCRIPT_BIN", osascript, True)}):
            self.assertEqual([n for n, _ in cv_pdf.converters(env, "darwin")], ["LibreOffice", "Microsoft Word"])
            self.assertEqual([n for n, _ in cv_pdf.converters(env, "linux")], ["LibreOffice"])
            soffice.unlink()
            with patch.dict(binaries.PROGRAMS, {"soffice": ("SOFFICE_BIN", self.root / "none", True)}), \
                    patch.dict(binaries.EXTRA_FALLBACKS, {"soffice": []}):
                self.assertEqual([n for n, _ in cv_pdf.converters(env, "darwin")], ["Microsoft Word"])
                self.assertEqual(cv_pdf.converters(env, "linux"), [])

    def test_soffice_lookup_order_env_then_path_then_app(self):
        app = executable(self.root / "LibreOffice.app/Contents/MacOS/soffice")
        on_path = executable(self.root / "bin/soffice")
        chosen = executable(self.root / "custom/soffice")
        with patch.dict(binaries.PROGRAMS, {"soffice": ("SOFFICE_BIN", app, True)}), \
                patch.dict(binaries.EXTRA_FALLBACKS, {"soffice": []}):
            self.assertEqual(binaries.find("soffice", {"PATH": str(on_path.parent), "SOFFICE_BIN": str(chosen)}), str(chosen))
            self.assertEqual(binaries.find("soffice", {"PATH": str(on_path.parent)}), str(on_path))
            self.assertEqual(binaries.find("soffice", {"PATH": ""}), str(app))

    def test_libreoffice_command_uses_a_private_profile(self):
        seen = []
        def run(args, **kwargs):
            seen.append(args)
            Path(args[args.index("--outdir") + 1], "CV.pdf").write_bytes(b"%PDF-1.7\n")
        with patch.object(cv_pdf.subprocess, "run", side_effect=run):
            cv_pdf._libreoffice("/opt/soffice")(self.root / "CV.docx", self.root / "CV.pdf")
        args = seen[0]
        self.assertEqual(args[0], "/opt/soffice")
        self.assertTrue(args[1].startswith("-env:UserInstallation=file://"))
        self.assertEqual(args[2:7], ["--headless", "--convert-to", "pdf", "--outdir", str(self.root)])
        self.assertTrue((self.root / "CV.pdf").is_file())

    def test_word_receives_paths_as_arguments_not_inside_the_script(self):
        seen = []
        with patch.object(cv_pdf.subprocess, "run", side_effect=lambda args, **kw: seen.append(args)):
            cv_pdf._word("/usr/bin/osascript")(Path('/x/My "CV".docx'), Path('/x/My "CV".pdf'))
        args = seen[0]
        self.assertEqual(args[:2], ["/usr/bin/osascript", "-e"])
        self.assertNotIn("My", args[2])
        self.assertIn("format PDF", args[2])
        self.assertEqual(args[3:], ['/x/My "CV".docx', '/x/My "CV".pdf'])


class BuilderTests(unittest.TestCase):
    def test_every_builder_exports_a_pdf_after_each_save(self):
        builders = sorted(TOOLS.glob("build_*.py"))
        # The starter ships no build_*.py scripts; any you add must export a PDF.
        for builder in builders:
            tree = ast.parse(builder.read_text())
            saves, exports = [], []
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "save":
                    saves.append((node.lineno, ast.unparse(node.args[0])))
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "export_pdf":
                    exports.append((node.lineno, ast.unparse(node.args[0])))
            self.assertTrue(saves, builder.name)
            for line, target in saves:
                self.assertTrue(any(l in (line, line + 1) and t == target for l, t in exports),
                                f"{builder.name}:{line} saves {target} without export_pdf({target})")


class AttachTests(Workspace):
    def run_cli(self, *argv, documents=()):
        calls = []
        def fake_api(path, data=None, method=None):
            calls.append((path, data))
            if path == "/jobs/job1":
                return {"id": "job1", "documents": list(documents), "events": []}
            if path == "/jobs/job1/documents":
                return {"id": 99, **data}
            raise AssertionError(path)
        out, err = io.StringIO(), io.StringIO()
        with patch.object(job_agent, "api", side_effect=fake_api), \
                patch.object(sys, "argv", ["job_agent.py", *argv]), redirect_stdout(out), redirect_stderr(err):
            code = job_agent.main()
        return code, calls, err.getvalue()

    def recorded(self, calls):
        return [data for path, data in calls if path == "/jobs/job1/documents"]

    def test_docx_is_exported_and_only_the_pdf_is_recorded(self):
        with patch.object(cv_pdf, "converters", return_value=[("stub", stub_converter())]):
            for command, kind in (("attach-cv", "cv"), ("attach-cover-letter", "cover_letter")):
                code, calls, err = self.run_cli(command, "job1", str(self.docx))
                self.assertEqual(code, 0, err)
                [data] = self.recorded(calls)
                pdf = self.docx.with_suffix(".pdf").resolve()
                self.assertEqual(data["type"], kind)
                self.assertEqual(data["content"], "Prepared locally; not submitted.\n"
                                 f"File: {pdf}\nSHA256: {hashlib.sha256(pdf.read_bytes()).hexdigest()}")
                self.assertNotIn(".docx", data["content"])

    def test_without_a_converter_nothing_is_recorded(self):
        with patch.object(cv_pdf, "converters", return_value=[]):
            code, calls, err = self.run_cli("attach-cv", "job1", str(self.docx))
        self.assertEqual(code, 1)
        self.assertEqual(calls, [])
        self.assertIn("not recorded", err)
        self.assertIn("install LibreOffice", err)

    def test_pdf_is_recorded_as_before(self):
        pdf = self.root / "CV_final.pdf"
        pdf.write_bytes(b"%PDF-1.7\nreviewed")
        with patch.object(cv_pdf, "converters", side_effect=AssertionError("no conversion needed")):
            code, calls, err = self.run_cli("attach-cv", "job1", str(pdf))
        self.assertEqual(code, 0, err)
        self.assertIn(f"File: {pdf.resolve()}\n", self.recorded(calls)[0]["content"])

    def test_existing_identical_record_is_not_duplicated(self):
        pdf = self.root / "CV_final.pdf"
        pdf.write_bytes(b"%PDF-1.7\nreviewed")
        content = f"Prepared locally; not submitted.\nFile: {pdf.resolve()}\nSHA256: {hashlib.sha256(pdf.read_bytes()).hexdigest()}"
        code, calls, _ = self.run_cli("attach-cv", "job1", str(pdf), documents=[{"id": 5, "type": "cv", "content": content}])
        self.assertEqual(code, 0)
        self.assertEqual(self.recorded(calls), [])

    def test_other_file_types_are_refused(self):
        notes = self.root / "CV.md"
        notes.write_text("x")
        code, calls, err = self.run_cli("attach-cv", "job1", str(notes))
        self.assertEqual(code, 1)
        self.assertEqual(calls, [])


@unittest.skipUnless(binaries.find("soffice") and binaries.find("pdftotext"), "LibreOffice and poppler not installed")
class RealConversionTests(unittest.TestCase):
    def test_pdftotext_failure_becomes_a_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            broken = Path(tmp) / "Broken.pdf"
            broken.write_bytes(b"%PDF-1.7\nnot a real pdf")
            with self.assertRaisesRegex(cv_pdf.PdfExportError, "could not read Broken.pdf"):
                cv_pdf.pdf_word_orders(broken)

    def test_libreoffice_round_trip_keeps_every_word(self):
        with tempfile.TemporaryDirectory() as tmp:
            docx = make_docx(Path(tmp) / "Real_CV.docx", "Sample Candidate",
                             ["Principal Pre Sales AI Engineer", "\t", "Mar 2026–Sep 2026"],
                             "• Led discovery, integration-oriented design and on-premises installs")
            pdf = cv_pdf.export_pdf(docx)
            self.assertTrue(pdf.read_bytes().startswith(b"%PDF-"))
            self.assertIn(cv_pdf.docx_words(docx), cv_pdf.pdf_word_orders(pdf))


if __name__ == "__main__":
    unittest.main()
