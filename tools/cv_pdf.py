#!/usr/bin/env python3
"""Export a built CV or cover letter DOCX to its final PDF, and verify the text.

The PDF is the final document: it is what gets attached in Job Tracker and uploaded
to employers. The DOCX is only the editable source. Every builder calls
``export_pdf(path)`` right after ``doc.save(path)``, which writes ``<stem>.pdf`` next
to the DOCX.

Converters, tried in order (programs are resolved by ``binaries.py``):
1. LibreOffice ``soffice`` (``SOFFICE_BIN``, then ``PATH``, then
   ``/Applications/LibreOffice.app``). Matches every PDF the workspace already has.
2. Microsoft Word through AppleScript, on macOS only, when LibreOffice is absent.

The conversion goes to a hidden temporary folder beside the DOCX. A PDF is moved into
place only when its words (``pdftotext``) are exactly the DOCX's words in the same
order; otherwise it is deleted and the next converter is tried. A failed export never
touches an existing ``<stem>.pdf``. Nothing is uploaded or submitted.

Usage: python3 tools/cv_pdf.py FILE.docx [FILE.docx ...]
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import binaries

WORD_APP = Path("/Applications/Microsoft Word.app")
TIMEOUT = 180
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_PARTS = re.compile(r"word/(document|header\d*|footer\d*)\.xml$")

# Word opens the DOCX and saves it as PDF; paths arrive as arguments, never quoted
# into the script.
WORD_SCRIPT = """on run argv
    set inPath to item 1 of argv
    set outPath to item 2 of argv
    tell application "Microsoft Word"
        open (POSIX file inPath as alias)
        set theDoc to active document
        save as theDoc file name outPath file format format PDF
        close theDoc saving no
    end tell
end run"""


class PdfExportError(RuntimeError):
    """No verified PDF could be produced."""


def _words(text):
    text = unicodedata.normalize("NFKC", text).replace("\u00ad", "")
    text = re.sub(r"[\u2022\u25aa\u25cf\u25e6\uf0a7\uf0b7]", " ", text)  # list bullets
    text = re.sub(r"-[ \t]*\n\s*", "-", text)  # a hyphenated word wrapped at its hyphen
    return text.split()


def docx_words(path):
    """Words of the DOCX body, headers and footers, in document order."""
    with zipfile.ZipFile(path) as archive:
        names = sorted((n for n in archive.namelist() if _PARTS.match(n)),
                       key=lambda n: (not n.endswith("document.xml"), n))
        lines = []
        for name in names:
            for paragraph in ET.fromstring(archive.read(name)).iter(_W + "p"):
                text = ""
                for node in paragraph.iter():
                    if node.tag == _W + "t":
                        text += node.text or ""
                    elif node.tag in (_W + "tab", _W + "br", _W + "cr"):
                        text += " "
                lines.append(text)
    return _words("\n".join(lines))


def pdf_word_orders(path, environ=None):
    """The PDF's words in layout order and in reading order (tables can differ)."""
    pdftotext = binaries.require("pdftotext", "verify the PDF text", environ)
    orders = []
    for flags in (["-layout"], []):
        try:
            result = subprocess.run([pdftotext, *flags, str(path), "-"], capture_output=True,
                                    text=True, timeout=TIMEOUT, check=True)
        except (OSError, subprocess.SubprocessError) as exc:
            raise PdfExportError(f"pdftotext could not read {Path(path).name} ({exc})") from None
        orders.append(_words(result.stdout))
    return orders


def _libreoffice(soffice):
    def convert(docx, pdf):
        with tempfile.TemporaryDirectory(prefix="cv_pdf-profile-") as profile:
            subprocess.run([soffice, f"-env:UserInstallation={Path(profile).as_uri()}", "--headless",
                            "--convert-to", "pdf", "--outdir", str(pdf.parent), str(docx)],
                           capture_output=True, timeout=TIMEOUT, check=True)
        produced = pdf.parent / (docx.stem + ".pdf")
        if produced != pdf and produced.is_file():
            produced.replace(pdf)
    return convert


def _word(osascript):
    def convert(docx, pdf):
        subprocess.run([osascript, "-e", WORD_SCRIPT, str(docx), str(pdf)],
                       capture_output=True, timeout=TIMEOUT, check=True)
    return convert


def converters(environ=None, platform=None):
    """Available converters as (name, function(docx, pdf)) pairs, in preference order."""
    found = []
    soffice = binaries.find("soffice", environ)
    if soffice:
        found.append(("LibreOffice", _libreoffice(soffice)))
    if (platform or sys.platform) == "darwin" and WORD_APP.is_dir():
        osascript = binaries.find("osascript", environ)
        if osascript:
            found.append(("Microsoft Word", _word(osascript)))
    return found


def _first_difference(expected, actual):
    for index, (want, got) in enumerate(zip(expected, actual)):
        if want != got:
            return f"word {index + 1}: DOCX {want!r}, PDF {got!r}"
    return f"DOCX has {len(expected)} words, PDF has {len(actual)}"


def export_pdf(docx, environ=None, available=None):
    """Write a verified ``<stem>.pdf`` beside ``docx`` and return its path.

    ``available`` overrides converter discovery (tests pass a stub converter).
    Raises ``PdfExportError`` when no converter exists or none produced matching text.
    """
    docx = Path(docx).resolve(strict=True)
    if docx.suffix.lower() != ".docx":
        raise PdfExportError(f"{docx.name} is not a DOCX file")
    target = docx.with_suffix(".pdf")
    chosen = converters(environ) if available is None else available
    if not chosen:
        raise PdfExportError(
            f"No DOCX-to-PDF converter for {docx.name}: install LibreOffice "
            "(brew install --cask libreoffice) or set SOFFICE_BIN; on macOS, Microsoft Word "
            "is used when LibreOffice is absent. The CV must be a PDF, so nothing was recorded.")
    expected = docx_words(docx)
    problems = []
    work = Path(tempfile.mkdtemp(prefix=".cv_pdf-", dir=docx.parent))
    try:
        for name, convert in chosen:
            produced = work / target.name
            try:
                convert(docx, produced)
            except (OSError, subprocess.SubprocessError) as exc:
                problems.append(f"{name} failed ({exc})")
                continue
            if not produced.is_file():
                problems.append(f"{name} produced no PDF")
                continue
            try:
                orders = pdf_word_orders(produced, environ)
            except PdfExportError as exc:
                produced.unlink()
                problems.append(f"{name}: {exc}")
                continue
            if expected in orders:
                os.replace(produced, target)
                return target
            produced.unlink()
            problems.append(f"{name} PDF text differs from the DOCX ({_first_difference(expected, orders[0])}); "
                            "that PDF was deleted")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    raise PdfExportError(f"Could not make a verified PDF from {docx.name}: " + "; ".join(problems))


def pdf_for(path, environ=None, available=None):
    """The verified PDF to record for ``path``: a PDF is returned as is; for a DOCX, an
    existing sibling PDF with exactly the DOCX's words is reused, otherwise one is
    exported. A sibling whose words differ is never overwritten silently."""
    path = Path(path).resolve(strict=True)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        with path.open("rb") as handle:
            if handle.read(5) != b"%PDF-":
                raise PdfExportError(f"{path.name} is not a PDF file")
        return path
    if suffix != ".docx":
        raise PdfExportError(f"{path.name}: use the PDF (or its DOCX source)")
    sibling = path.with_suffix(".pdf")
    if sibling.is_file():
        if docx_words(path) in pdf_word_orders(sibling, environ):
            return sibling
        raise PdfExportError(
            f"{sibling.name} does not match the text of {path.name}. Re-export it with "
            f"`python3 tools/cv_pdf.py {path}` after checking which version is right.")
    return export_pdf(path, environ, available)


def main(argv=None):
    paths = sys.argv[1:] if argv is None else argv
    if not paths:
        print(__doc__.strip().splitlines()[-1], file=sys.stderr)
        return 2
    code = 0
    for path in paths:
        try:
            print(export_pdf(path))
        except (PdfExportError, binaries.MissingProgram, OSError) as exc:
            print(f"cv_pdf: {exc}", file=sys.stderr)
            code = 1
    return code


if __name__ == "__main__":
    raise SystemExit(main())
