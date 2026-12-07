"""B51 and B52: the OCR job, the bookmarks CLI and the post-OCR chapter refresh find a document by
its UUID (the job's own id, or the catalog row whose `file` is the PDF), never by the PDF's
file name. Every registered document here has a UUID unlike its file stem."""

import argparse
import io
import json
import sys

import add_book
import add_bookmarks
import catalog
import library_jobs
import library_page
import ocr_pdf
import pytest
from reportlab.pdfgen import canvas


def _pdf(text: str = "An invented page.") -> bytes:
    out = io.BytesIO()
    c = canvas.Canvas(out)
    c.drawString(72, 720, text)
    c.showPage()
    c.save()
    return out.getvalue()


@pytest.fixture
def lib(tmp_path, monkeypatch):
    for name in ("BOOKS", "PAPERS", "THESES", "EXAMPLES", "NOTES"):
        monkeypatch.setattr(add_book, name, tmp_path / name.lower())
    monkeypatch.setattr(add_book, "CATALOG", tmp_path / "catalog.csv")
    monkeypatch.setattr(add_book, "ARCHIVE", tmp_path / "archive")
    monkeypatch.setattr(add_book, "LIBRARY", tmp_path)
    monkeypatch.setattr(add_book, "PAGE_CACHE", tmp_path / ".cache" / "chapter_pages.json")
    monkeypatch.setattr(library_jobs, "_jobs", {})
    monkeypatch.setattr(library_jobs.library_page, "build", lambda: None)
    monkeypatch.setattr(library_jobs.book_search, "update", lambda: 0)
    (tmp_path / "books").mkdir()
    return tmp_path


def _register(lib, slug: str) -> tuple[str, object]:
    pdf = lib / "books" / f"{slug}.pdf"
    pdf.write_bytes(_pdf())
    doc = catalog.add(lib / "catalog.csv", {"slug": slug, "file": f"books/{slug}.pdf",
                                            "title": slug, "type": "book"})  # fmt: skip
    assert doc != slug and doc != pdf.stem  # a UUID, unlike the file's name
    return doc, pdf


def _seed_cache(lib, entries: dict) -> None:
    (lib / ".cache").mkdir(exist_ok=True)
    (lib / ".cache" / "chapter_pages.json").write_text(json.dumps(entries), "utf-8")


def _cache(lib) -> dict:
    return json.loads((lib / ".cache" / "chapter_pages.json").read_text("utf-8"))


# --- B51 ----------------------------------------------------------------------------------------


def test_b51_ocr_job_drops_its_own_documents_cache_entry(lib, monkeypatch):
    doc, pdf = _register(lib, "doe-2015-scan")
    other, _ = _register(lib, "roe-2016-other")
    _seed_cache(lib, {doc: {"1": 3}, other: {"1": 7}, pdf.stem: {"1": 9}})
    monkeypatch.setattr(library_jobs.ocr_pdf, "make_searchable", lambda path, progress: path)
    monkeypatch.setattr(library_jobs.add_book, "refresh_chapters", lambda pdf, dry_run: None)
    job = {"id": "b51job", "kind": "ocr", "status": "working", "doc_id": doc, "done": 0,
           "total": 0, "message": ""}  # fmt: skip
    library_jobs._jobs[job["id"]] = job
    library_jobs._ocr(job, pdf)
    cache = _cache(lib)
    assert doc not in cache  # the document's own entry is gone
    assert cache[other] == {"1": 7}  # an unrelated document's entry is kept
    assert cache[pdf.stem] == {"1": 9}  # a key that only looks like the file name is untouched


def _run_bookmarks_cli(monkeypatch, pdf) -> list:
    written = []
    monkeypatch.setattr(add_bookmarks, "plan_bookmarks",
                        lambda p: [add_bookmarks.Mark("1 Basics", 0)])  # fmt: skip
    monkeypatch.setattr(add_bookmarks, "write_bookmarks", lambda p, marks: written.append(p))
    monkeypatch.setattr(library_page, "build", lambda: None)
    monkeypatch.setattr(sys, "argv", ["add_bookmarks.py", str(pdf), "--yes"])
    add_bookmarks.main()
    return written


def test_b51_bookmarks_cli_drops_the_registered_documents_entry(lib, monkeypatch):
    doc, pdf = _register(lib, "doe-2015-bookless")
    other, _ = _register(lib, "roe-2016-other")
    _seed_cache(lib, {doc: {"1": 3}, other: {"1": 7}})
    assert _run_bookmarks_cli(monkeypatch, pdf) == [pdf]
    cache = _cache(lib)
    assert doc not in cache and cache[other] == {"1": 7}


def test_b51_bookmarks_cli_on_an_unregistered_pdf_drops_nothing(lib, monkeypatch):
    other, _ = _register(lib, "roe-2016-other")
    loose = lib / "books" / "loose-scan.pdf"
    loose.write_bytes(_pdf())
    _seed_cache(lib, {other: {"1": 7}, "loose-scan": {"1": 2}})
    before = (lib / ".cache" / "chapter_pages.json").read_bytes()
    assert _run_bookmarks_cli(monkeypatch, loose) == [loose]
    assert (lib / ".cache" / "chapter_pages.json").read_bytes() == before


# --- B52 ----------------------------------------------------------------------------------------


def _scans_args():
    return argparse.Namespace(no_ocr=False, ocr=True, dry_run=False)


def test_b52_chapters_refreshed_for_the_registered_document_only(lib, monkeypatch):
    doc, pdf = _register(lib, "doe-2015-scanned")
    loose = lib / "books" / "loose-scan.pdf"
    loose.write_bytes(_pdf())
    refreshed = []
    monkeypatch.setattr(add_book, "library_pdfs", lambda: [pdf, loose])
    monkeypatch.setattr(add_book, "needs_ocr", lambda p: True)
    monkeypatch.setattr(add_book, "PdfReader", lambda p: type("R", (), {"pages": [1]})())
    monkeypatch.setattr(add_book, "make_searchable", lambda p: lib / "archive" / "books" / p.name)
    monkeypatch.setattr(add_book, "refresh_chapters",
                        lambda p, dry_run: refreshed.append(p))  # fmt: skip
    add_book._ocr_asked.clear()
    add_book.check_remaining_scans(_scans_args())
    assert refreshed == [pdf]  # the registered one, found by its file; never the loose scan


def test_b52_unregistered_scan_is_not_refreshed(lib, monkeypatch):
    loose = lib / "books" / "loose-scan.pdf"
    loose.write_bytes(_pdf())
    refreshed = []
    monkeypatch.setattr(add_book, "library_pdfs", lambda: [loose])
    monkeypatch.setattr(add_book, "needs_ocr", lambda p: True)
    monkeypatch.setattr(add_book, "PdfReader", lambda p: type("R", (), {"pages": [1]})())
    monkeypatch.setattr(add_book, "make_searchable", lambda p: lib / "archive" / "books" / p.name)
    monkeypatch.setattr(add_book, "refresh_chapters",
                        lambda p, dry_run: refreshed.append(p))  # fmt: skip
    add_book._ocr_asked.clear()
    add_book.check_remaining_scans(_scans_args())
    assert refreshed == []


def test_document_of_pdf_uses_the_catalog_file_binding(lib):
    doc, pdf = _register(lib, "doe-2015-x")
    assert add_book.document_of_pdf(pdf) == doc
    assert add_book.document_of_pdf(lib / "books" / "nobody.pdf") is None
    assert add_book.document_of_pdf(lib.parent / "outside.pdf") is None
    assert ocr_pdf  # (imported for the OCR helpers the other tests stub)
