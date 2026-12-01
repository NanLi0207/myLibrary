"""B46 Phase 1, batch 1: the production callers on the guarded foundation, with disposable
libraries only. add_book.move_to_archive (F1 refresh templates, F4 incoming duplicates),
add_book.remove_book as B46 T3 (F2: CLI --remove and Refresh's merge retirement, R1), and
add_book.recover_operations before serving. Real Windows NTFS; real process kills."""

import os
import threading
from datetime import date
from pathlib import Path

import add_book
import catalog
import document_removal
import fsguard as fg
import library_jobs
import notes_store
import platform_services as ps
import pytest
from book_meta import Meta
from fsguard_support import junction, kill, run_until, tree
from test_add_book import make_pdf
from test_names_and_repeats import registered, text_pdf
from testlib import id_of, put

pytestmark = pytest.mark.skipif(os.name != "nt", reason="B46 is Windows NTFS only")
SLUG = "doe-2015-x"


def ops(lib: Path) -> list[str]:
    folder = lib / ".myLibrary" / "operations"
    if not folder.exists():
        return []
    return sorted(n for n in os.listdir(folder) if not n.endswith(".lock"))


def bilingual(message: str) -> bool:
    return any("一" <= ch <= "鿿" for ch in message) and " / " in message


@pytest.fixture
def library(tmp_path, monkeypatch):
    """An empty temporary library (as test_names_and_repeats.library): add_book points at it,
    no page building, no search index."""
    for name in ("BOOKS", "PAPERS", "THESES", "EXAMPLES", "NOTES"):
        monkeypatch.setattr(add_book, name, tmp_path / name.lower())
    monkeypatch.setattr(add_book, "CATALOG", tmp_path / "catalog.csv")
    monkeypatch.setattr(add_book, "ARCHIVE", tmp_path / "archive")
    monkeypatch.setattr(add_book, "LIBRARY", tmp_path)
    monkeypatch.setattr(add_book, "PAGE_CACHE", tmp_path / ".cache" / "chapter_pages.json")
    monkeypatch.setattr(library_jobs.library_page, "build", lambda: None)
    monkeypatch.setattr(library_jobs.book_search, "update", lambda: 0)
    monkeypatch.setattr(library_jobs, "_jobs", {})
    yield tmp_path
    fg.HOOKS.clear()


@pytest.fixture
def outside(tmp_path):
    out = tmp_path.parent / f"{tmp_path.name}-outside"
    out.mkdir()
    (out / "sentinel.txt").write_bytes(b"outside, untouched")
    yield out


# --- move_to_archive (the shared single move) -----------------------------------------------------


def test_move_to_archive_keeps_todays_names_and_counts_a_dangling_link_as_taken(library, tmp_path):
    pdf = registered(library, SLUG, text_pdf())
    first = add_book.move_to_archive(pdf)
    assert first == library / "archive" / "books" / pdf.name and first.exists()
    pdf.write_bytes(b"%PDF again")
    second = add_book.move_to_archive(pdf)
    today = date.today().isoformat()
    assert second.name == f"{SLUG}-removed-{today}.pdf"
    gone = tmp_path / "gone"
    gone.mkdir()
    junction(library / "archive" / "books" / f"{SLUG}-removed-{today}-2.pdf", gone)
    gone.rmdir()  # a dangling link at the next name: taken, never followed or replaced
    pdf.write_bytes(b"%PDF third")
    third = add_book.move_to_archive(pdf)
    assert third.name == f"{SLUG}-removed-{today}-3.pdf"
    assert add_book.archive_target(pdf).name == f"{SLUG}-removed-{today}-4.pdf"  # (lexists)
    assert ops(library) == []  # every record retired


def test_move_to_archive_refuses_an_unsafe_archive_before_any_change(library, outside):
    pdf = registered(library, SLUG, text_pdf())
    junction(library / "archive", outside)
    before = tree(library)
    with pytest.raises(add_book.ArchiveMoveRefused) as e:
        add_book.move_to_archive(pdf)
    assert e.value.result.reason == "unsafe-destination"
    assert bilingual(str(e.value)) and "nothing was changed" in str(e.value)
    assert tree(library) == before and tree(outside) == {"sentinel.txt": tree(outside)[
        "sentinel.txt"]} and len(os.listdir(outside)) == 1  # fmt: skip
    assert ops(library) == []


def test_move_to_archive_refuses_a_linked_item(library):
    real = library / "notes" / "real"
    real.mkdir(parents=True)
    (real / "n.md").write_bytes(b"mine")
    junction(library / "notes" / "linked", real)
    with pytest.raises(add_book.ArchiveMoveRefused) as e:
        add_book.move_to_archive(library / "notes" / "linked")
    assert e.value.result.reason == "source-redirected"
    assert "link (or junction)" in str(e.value) and bilingual(str(e.value))
    assert (library / "notes" / "linked").is_junction() and (real / "n.md").read_bytes() == b"mine"
    assert not (library / "archive").exists()


def test_move_to_archive_on_an_unsupported_drive(library, monkeypatch):
    pdf = registered(library, SLUG, text_pdf())

    def refuse(path, api=None, platform=None):
        raise ps.VolumeRefused("unsupported-volume", "file system FAT32")

    monkeypatch.setattr(ps, "bind_local_ntfs", refuse)
    with pytest.raises(add_book.ArchiveMoveRefused) as e:
        add_book.move_to_archive(pdf)
    assert "local NTFS drive" in str(e.value) and "FAT32" in str(e.value)
    assert pdf.exists() and not (library / "archive").exists()


def test_an_unconfirmed_move_is_reported_and_finished_at_the_next_start(library, monkeypatch):
    pdf = registered(library, SLUG, text_pdf())
    real = ps.WIN.set_rename

    def moved_then_lost(handle, target):
        real(handle, target)
        raise RuntimeError("the answer was lost (made by the test)")

    monkeypatch.setattr(ps.WIN, "set_rename", moved_then_lost)
    with pytest.raises(add_book.ArchiveMoveUncertain) as e:
        add_book.move_to_archive(pdf)
    monkeypatch.setattr(ps.WIN, "set_rename", real)  # (only this patch: the library stays)
    assert "next start" in str(e.value) and len(ops(library)) == 1
    done = add_book.recover_operations()
    assert any("finished" in line for line in done), done
    assert ops(library) == [] and (library / "archive" / "books" / pdf.name).exists()
    assert add_book.recover_operations() == []


# --- F1: chapter refresh --------------------------------------------------------------------------


def test_a_refused_template_move_stops_the_refresh(library, outside):
    pdf = library / "books" / "doe-2015-practical-lens-design.pdf"
    pdf.parent.mkdir(parents=True)
    make_pdf(pdf, {"1 Old Title": []})
    add_book.setup_book(pdf, add_book.Book("Practical Lens Design", "Jane Doe", "2015"), Meta())
    notes = library / "notes" / "doe-2015-practical-lens-design"
    old = notes / "ch01-old-title.md"
    assert old.exists()
    make_pdf(pdf, {"1 New Title": []})
    junction(library / "archive", outside)
    with pytest.raises(add_book.ArchiveMoveRefused) as e:
        add_book.refresh_chapters(pdf, dry_run=False)
    assert "the refresh stopped" in str(e.value) and "nothing else was changed" in str(e.value)
    assert old.exists() and not (notes / "ch01-new-title.md").exists()
    assert len(os.listdir(outside)) == 1


# --- F4: an incoming identical copy ---------------------------------------------------------------


def test_an_identical_copy_stays_where_it_is_when_the_archive_is_unsafe(library, outside):
    data = text_pdf()
    registered(library, SLUG, data)
    doc = id_of(library / "catalog.csv", SLUG)
    copy = library / "books" / "incoming.pdf"
    copy.write_bytes(data)
    junction(library / "archive", outside)
    replaced, what = add_book.handle_repeat(copy, Meta(), doc, reason="identical file")
    assert not replaced and copy.read_bytes() == data
    assert "left in books/incoming.pdf" in what and "Delete it yourself" in what
    assert len(os.listdir(outside)) == 1


def test_an_identical_copy_goes_to_the_archive(library):
    data = text_pdf()
    registered(library, SLUG, data)
    doc = id_of(library / "catalog.csv", SLUG)
    copy = library / "books" / "incoming.pdf"
    copy.write_bytes(data)
    replaced, what = add_book.handle_repeat(copy, Meta(), doc, reason="identical file")
    assert not replaced and not copy.exists()
    assert (library / "archive" / "books" / "incoming.pdf").read_bytes() == data
    assert "moved to archive/books/incoming.pdf" in what


# --- T3: removal ----------------------------------------------------------------------------------


def removable(library) -> tuple[str, Path]:
    pdf = registered(library, SLUG, text_pdf())
    (library / "examples" / SLUG).mkdir(parents=True)
    (library / "examples" / SLUG / "ch01_check.py").write_bytes(b"print(1)\n")
    return id_of(library / "catalog.csv", SLUG), pdf


def unchanged(library, doc, pdf):
    assert doc in catalog.load(library / "catalog.csv")
    assert catalog.resolve(library / "catalog.csv", doc)["status"] == "live"
    assert pdf.exists() and (library / "notes" / SLUG / "README.md").exists()
    assert (library / "examples" / SLUG / "ch01_check.py").exists()


def test_a_removal_commits_with_its_exact_layout(library):
    doc, pdf = removable(library)
    add_book.remove_book(doc, dry_run=False, yes=True)
    archive = library / "archive"
    assert (archive / "books" / pdf.name).exists()
    assert (archive / "notes" / SLUG / "README.md").exists()
    assert (archive / "examples" / SLUG / "ch01_check.py").exists()
    assert doc not in catalog.load(library / "catalog.csv")
    assert catalog.resolve(library / "catalog.csv", doc)["status"] == "removed"
    assert ops(library) == [] and notes_store.is_retiring(doc)
    notes_store.end_retiring(doc)


def test_a_removal_is_refused_before_any_change_when_the_archive_is_unsafe(library, outside):
    doc, pdf = removable(library)
    (library / "archive").mkdir()
    junction(library / "archive" / "notes", outside)
    before = tree(library)
    with pytest.raises(document_removal.RemovalRefused) as e:
        add_book.remove_book(doc, dry_run=False, yes=True)
    assert bilingual(str(e.value)) and "nothing was changed" in str(e.value)
    unchanged(library, doc, pdf)
    assert tree(library) == before and ops(library) == []
    assert not notes_store.is_retiring(doc) and len(os.listdir(outside)) == 1


def test_a_removal_waiting_for_another_writer_is_refused_cleanly(library, monkeypatch):
    doc, pdf = removable(library)
    monkeypatch.setattr(fg, "GAP_WAIT", 0.5)
    holder = run_until(library, "doclock-hold", doc)
    try:
        with pytest.raises(document_removal.RemovalRefused) as e:
            add_book.remove_book(doc, dry_run=False, yes=True)
    finally:
        kill(holder)
    assert "another operation on this document" in str(e.value)
    unchanged(library, doc, pdf)
    assert ops(library) == [] and not notes_store.is_retiring(doc)


def crash(library, doc, point, nth=1):
    kill(run_until(library, "addbook-remove", point, "", str(nth), doc))


@pytest.mark.parametrize("nth", [1, 2])
def test_a_removal_killed_between_its_moves_is_rolled_back_at_the_next_start(library, nth):
    doc, pdf = removable(library)
    crash(library, doc, "t3:after_move", nth)
    assert not pdf.exists() and len(ops(library)) == 1
    done = add_book.recover_operations()
    assert any("finished" in line for line in done), done
    unchanged(library, doc, pdf)
    assert ops(library) == [] and add_book.recover_operations() == []


@pytest.mark.parametrize("point", ["t3:after_publish:CATALOG_REMOVING",
                                   "t3:after_catalog_remove"])  # fmt: skip
def test_a_removal_killed_after_its_commit_boundary_is_rolled_forward(library, point):
    doc, pdf = removable(library)
    crash(library, doc, point)
    done = add_book.recover_operations()
    assert any("finished" in line for line in done), done
    assert doc not in catalog.load(library / "catalog.csv")
    assert catalog.resolve(library / "catalog.csv", doc)["status"] == "removed"
    assert (library / "archive" / "books" / pdf.name).exists() and ops(library) == []
    assert add_book.recover_operations() == []


def test_recovery_never_touches_an_active_removal(library):
    doc, pdf = removable(library)
    writer = run_until(library, "addbook-remove", "t3:after_move", "", "1", doc)
    (record,) = ops(library)
    held = (library / ".myLibrary" / "operations" / record).read_bytes()
    out = {}
    t = threading.Thread(target=lambda: out.update(done=add_book.recover_operations()))
    try:
        t.start()
        t.join(1.5)
        assert t.is_alive()  # the writer owns LIVE_GAP (and its document's DocTxnLock)
        assert (library / ".myLibrary" / "operations" / record).read_bytes() == held
    finally:
        kill(writer)
    t.join(60)
    assert any("in progress" in line for line in out["done"]), out["done"]
    done = add_book.recover_operations()  # the writer is gone: now it is rolled back
    assert any("finished" in line for line in done), done
    unchanged(library, doc, pdf)


def test_an_unfinished_removal_stays_closed_to_notes_after_a_restart(library, monkeypatch):
    doc, pdf = removable(library)
    crash(library, doc, "t3:after_move")
    pdf.write_bytes(b"another file at the PDF's place")  # (the return will collide)
    notes_store.end_retiring(doc)  # (a fresh process: nothing closed yet)
    done = add_book.recover_operations()
    assert any("kept" in line or "UNRESOLVED" in line or "can't" in line for line in done), done
    assert notes_store.is_retiring(doc)  # closed again by the start-up recovery
    assert pdf.read_bytes() == b"another file at the PDF's place"
    notes_store.end_retiring(doc)


# --- F2: Refresh's merge retirement ---------------------------------------------------------------


def plain_doc(library, slug: str, data: bytes) -> str:
    pdf = library / "books" / f"{slug}.pdf"
    pdf.parent.mkdir(parents=True, exist_ok=True)
    pdf.write_bytes(data)
    (library / "notes" / slug).mkdir(parents=True, exist_ok=True)
    (library / "notes" / slug / "README.md").write_text(f"# {slug}\n", "utf-8")
    return put(library / "catalog.csv", {"slug": slug, "title": "Same", "type": "book",
                                         "file": f"books/{slug}.pdf"})  # fmt: skip


def test_a_merge_whose_removal_is_refused_keeps_both_entries(library, outside):
    data = text_pdf()
    a = plain_doc(library, "doe-2019-same", data)
    b = plain_doc(library, "doe-2019-same-2", data)
    (library / "archive").mkdir()
    junction(library / "archive" / "books", outside)
    jobs = library_jobs.check_catalog_repeats()
    assert len(jobs) == 1 and jobs[0]["status"] == "error"
    assert "both entries were kept" in jobs[0]["message"]
    assert set(catalog.load(library / "catalog.csv")) == {a, b}
    assert len(os.listdir(outside)) == 1


def test_another_spelling_of_the_library_is_still_the_library(library):
    """An item named through the 8.3 short form of the library's path (or the long form, when
    the library was given short) is the same place: moved, not refused as outside."""
    import ctypes

    buf = ctypes.create_unicode_buffer(1024)
    ctypes.windll.kernel32.GetShortPathNameW(str(library), buf, 1024)
    short = Path(buf.value)
    if str(short).casefold() == str(library).casefold():
        pytest.skip("this folder has no distinct 8.3 short name")
    pdf = registered(library, SLUG, text_pdf())
    moved = add_book.move_to_archive(short / "books" / pdf.name)
    assert moved.exists() and not pdf.exists()


# --- Batch 1 revision 2 (Codex Round 1) ---------------------------------------------------------


def opsdir(library) -> Path:
    return library / ".myLibrary" / "operations"


def record_of(library) -> tuple[str, dict]:
    import json

    (name,) = [n for n in ops(library) if n.startswith("remove-") and n.endswith(".json")]
    return name, json.loads((opsdir(library) / name).read_text("utf-8"))


def tombstone_file(library) -> Path:
    return library / "retired-documents.json"


def stable(library):
    """One more start: no record or catalog change at all."""
    before = ({n: (opsdir(library) / n).read_bytes() for n in ops(library)},
              (library / "catalog.csv").read_bytes(),
              tombstone_file(library).read_bytes() if tombstone_file(library).exists() else b"",
              tree(library))  # fmt: skip
    done = add_book.recover_operations()
    after = ({n: (opsdir(library) / n).read_bytes() for n in ops(library)},
             (library / "catalog.csv").read_bytes(),
             tombstone_file(library).read_bytes() if tombstone_file(library).exists() else b"",
             tree(library))  # fmt: skip
    assert after == before, done
    return done


@pytest.mark.parametrize("change", ["appears", "disappears", "replaced"])
def test_h1_the_complete_item_set_is_revalidated_under_the_locks(library, monkeypatch, change):
    """RC5 through remove_book: between the preflight and the locks an item appears (the
    examples folder, absent at the preflight), disappears, or is replaced by another file."""
    pdf = registered(library, SLUG, text_pdf())
    doc = id_of(library / "catalog.csv", SLUG)
    examples = library / "examples" / SLUG
    if change == "disappears":
        examples.mkdir(parents=True)
        (examples / "ch01_check.py").write_bytes(b"print(1)\n")
    real = notes_store.begin_retiring

    def meanwhile(doc_id):  # (after the preflight, before the locked revalidation)
        if change == "appears":
            examples.mkdir(parents=True)
            (examples / "late.py").write_bytes(b"print('mine')\n")
        elif change == "disappears":
            import shutil

            shutil.rmtree(examples)
        else:
            os.remove(pdf)
            pdf.write_bytes(b"%PDF another file")
        return real(doc_id)

    monkeypatch.setattr(notes_store, "begin_retiring", meanwhile)
    before_catalog = (library / "catalog.csv").read_bytes()
    with pytest.raises(document_removal.RemovalRefused) as e:
        add_book.remove_book(doc, dry_run=False, yes=True)
    assert "changed while being removed" in str(e.value)
    assert (library / "catalog.csv").read_bytes() == before_catalog
    assert not tombstone_file(library).exists() or doc not in catalog.retired(
        library / "catalog.csv")  # fmt: skip
    assert pdf.exists() and not (library / "archive").exists() and ops(library) == []
    if change == "appears":
        assert (examples / "late.py").read_bytes() == b"print('mine')\n"
    assert not notes_store.is_retiring(doc)


def test_h2_a_tombstone_written_then_raising_is_rolled_back_exactly(library, monkeypatch):
    doc, pdf = removable(library)
    real = catalog.retire_exact  # (T3's tombstone write)

    def written_then_raises(*a, **k):
        real(*a, **k)
        raise OSError("the answer was lost (made by the test)")

    monkeypatch.setattr(catalog, "retire_exact", written_then_raises)
    with pytest.raises(document_removal.RemovalRefused):
        add_book.remove_book(doc, dry_run=False, yes=True)
    monkeypatch.setattr(catalog, "retire_exact", real)
    unchanged(library, doc, pdf)  # (no orphan tombstone: status "live")
    assert doc not in catalog.retired(library / "catalog.csv")
    assert ops(library) == [] and not notes_store.is_retiring(doc)


def test_h2_killed_after_the_tombstone_before_retired_is_rolled_back_at_the_next_start(library):
    doc, pdf = removable(library)
    crash(library, doc, "t3:before_publish:RETIRED")
    assert doc in catalog.retired(library / "catalog.csv")  # the tombstone was written
    notes_store.end_retiring(doc)  # (a fresh process)
    done = add_book.recover_operations()
    assert any("finished" in line for line in done), done
    unchanged(library, doc, pdf)
    assert doc not in catalog.retired(library / "catalog.csv") and ops(library) == []
    assert not notes_store.is_retiring(doc)
    assert stable(library) == []


def test_h2_a_changed_tombstone_is_never_undone(library):
    doc, pdf = removable(library)
    crash(library, doc, "t3:before_publish:RETIRED")
    stones = catalog.retired(library / "catalog.csv")
    stones[doc]["title"] = "edited by someone else"
    tombstone_file(library).write_text(__import__("json").dumps(stones), "utf-8")
    add_book.recover_operations()
    name, data = record_of(library)
    assert data["state"] == "UNRESOLVED"
    assert catalog.retired(library / "catalog.csv")[doc]["title"] == "edited by someone else"
    assert pdf.exists()
    stable(library)
    notes_store.end_retiring(doc)


def test_h3_a_damaged_tombstone_file_with_a_matching_backup_authorizes_nothing(library):
    doc, pdf = removable(library)
    crash(library, doc, "t3:after_publish:CATALOG_REMOVING")
    active = tombstone_file(library)
    bak = active.with_name(active.name + ".bak")
    bak.write_bytes(active.read_bytes())  # (a .bak that matches the recorded tombstone)
    active.write_bytes(b"{ damaged")
    damaged_before = sorted(p.name for p in library.glob("retired-documents.json.damaged-*"))
    add_book.recover_operations()
    name, data = record_of(library)
    assert data["state"] == "UNRESOLVED"  # (kept: no roll-forward on fallback evidence)
    assert doc in catalog.load(library / "catalog.csv")  # no catalog removal
    assert active.read_bytes() == b"{ damaged"  # nothing replaced
    assert sorted(p.name for p in library.glob("retired-documents.json.damaged-*")) == \
        damaged_before  # fmt: skip
    notes_store.end_retiring(doc)


def test_h4_an_unexplained_disappearance_keeps_the_veto(library, monkeypatch):
    pdf = registered(library, SLUG, text_pdf())
    doc = id_of(library / "catalog.csv", SLUG)
    with fg.Operations(library) as o:
        op = fg.new_op()
        name = f"place-{op}.json"
        fg.durable_record(o, name, {"format": 1, "op": op, "kind": "place", "state": "INTENT"})
        real = fg.Operations.read

        def vanishes(self, n):  # (deleted without the retirement procedure)
            if n == name and (opsdir(library) / n).exists():
                os.remove(opsdir(library) / n)
            return real(self, n)

        monkeypatch.setattr(fg.Operations, "read", vanishes)
        with pytest.raises(fg.NotAdmitted) as e:
            with fg.admitted_pdf_open(o, doc, str(pdf)):
                pass
    assert e.value.reason == "operations-damaged"


def test_h4_an_unexplained_disappearance_in_recovery_and_classification(library, monkeypatch):
    with fg.Operations(library) as o:
        op = fg.new_op()
        name = f"place-{op}.json"
        fg.durable_record(
            o,
            name,
            {
                "format": 1,
                "op": op,
                "kind": "place",
                "state": "INTENT",
                "generated": [{"name": f".myLibrary-guard-{op}-1", "path": None, "identity": None}],
            },
        )
        guard_like = library / f".myLibrary-guard-{op}-1"
        guard_like.write_bytes(b"")
        real = fg.Operations.read

        def vanishes(self, n):
            if n == name and (opsdir(library) / n).exists():
                os.remove(opsdir(library) / n)
            return real(self, n)

        monkeypatch.setattr(fg.Operations, "read", vanishes)
        assert fg.classify_generated(o, str(guard_like)).kind == "refused"
    with fg.Operations(library) as o:
        fg.durable_record(o, name, {"format": 1, "op": op, "kind": "place", "state": "INTENT"})
    report = __import__("safe_move").recover(library)
    assert name in report.kept and any("vanished" in m for m in report.messages), report


def test_h4_a_genuine_retirement_concurrent_with_admission_is_not_damage(library):
    doc, pdf = removable(library)
    other = registered(library, "roe-2016-y", text_pdf())
    other_doc = id_of(library / "catalog.csv", "roe-2016-y")
    paused, go = threading.Event(), threading.Event()

    def pause(**ctx):
        paused.set()
        go.wait(30)

    fg.HOOKS["t3:after_publish:COMMITTED"] = pause
    t = threading.Thread(target=lambda: add_book.remove_book(doc, dry_run=False, yes=True))
    t.start()
    assert paused.wait(30)
    result = {}

    def admit():
        with fg.Operations(library) as o:
            with fg.admitted_pdf_open(o, other_doc, str(other)) as f:
                result["ok"] = f.read_all()[:4]

    a = threading.Thread(target=admit)
    a.start()
    a.join(0.5)
    assert a.is_alive()  # (waits for the removal's LIVE_GAP)
    go.set()
    t.join(60)
    a.join(60)
    assert result == {"ok": b"%PDF"}  # the retired record was never seen as damage
    notes_store.end_retiring(doc)


def test_h4_an_orphan_remnant_of_a_removal_keeps_its_document_closed(library):
    pdf = registered(library, SLUG, text_pdf())
    doc = id_of(library / "catalog.csv", SLUG)
    with fg.Operations(library):
        pass
    op = fg.new_op()
    (opsdir(library) / f".remove-{doc}-{op}.json.{fg.new_op()}.tmp").write_bytes(b"{}")
    add_book.recover_operations()
    with fg.Operations(library) as o:
        with pytest.raises(fg.NotAdmitted) as e:
            with fg.admitted_pdf_open(o, doc, str(pdf)):
                pass
    assert e.value.reason == "unresolved"


def test_m1_a_verified_rollback_with_a_retained_remnant_reopens_notes_after_restart(library):
    from fsguard_support import Exclusive

    doc, pdf = removable(library)
    crash(library, doc, "t3:after_move", 1)
    name, _ = record_of(library)
    remnant = opsdir(library) / f".{name}.{fg.new_op()}.tmp"
    remnant.write_bytes(b"{}")
    hold = Exclusive(remnant)  # (unreadable: retirement must wait for its verdict)
    try:
        notes_store.end_retiring(doc)  # (a fresh process)
        done = add_book.recover_operations()
        _, data = record_of(library)
        assert data["state"] == "ROLLED_BACK"  # verified, retained for its remnant
        unchanged(library, doc, pdf)
        assert not notes_store.is_retiring(doc)  # restored: notes open
        assert not any("PDF stays closed" in line for line in done), done
    finally:
        hold.close()


def test_reporting_an_escape_returned_is_never_nothing_changed(library, monkeypatch, tmp_path):
    from test_safe_move import FakeEscape

    pdf = registered(library, SLUG, text_pdf())
    (library / "archive" / "books").mkdir(parents=True)  # (no folder created by the move)
    FakeEscape(monkeypatch, tmp_path / "elsewhere")
    with pytest.raises(add_book.ArchiveMoveRefused) as e:
        add_book.move_to_archive(pdf)
    assert e.value.result.reason == "escaped-returned"
    assert "nothing was changed" not in str(e.value)
    assert "returned" in str(e.value) and bilingual(str(e.value))


def test_reporting_uncertain_guard_cleanup_is_never_nothing_changed(library, outside, monkeypatch):
    from fsguard_support import convert_to_junction

    pdf = registered(library, SLUG, text_pdf())
    (library / "archive" / "books").mkdir(parents=True)
    monkeypatch.setitem(fg.HOOKS, "_before_guard", lambda leaf, name: convert_to_junction(
        Path(fg.shown(leaf.final)), outside))  # fmt: skip
    real_close, real_create, leaked = ps.WIN.close_handle, ps.WIN.create_file, []

    def create(p, access, share, disposition, flags):
        h = real_create(p, access, share, disposition, flags)
        if ".myLibrary-guard-" in p and disposition == ps.CREATE_NEW:
            leaked.append(h)
        return h

    def close(h):
        if leaked and h == leaked[0] and "x" not in leaked:
            leaked.append("x")
            raise ps.NativeError("CloseHandle", 6)
        return real_close(h)

    monkeypatch.setattr(ps.WIN, "create_file", create)
    monkeypatch.setattr(ps.WIN, "close_handle", close)
    with pytest.raises(add_book.ArchiveMoveRefused) as e:
        add_book.move_to_archive(pdf)
    monkeypatch.setattr(ps.WIN, "close_handle", real_close)
    real_close(leaked[0])
    assert "nothing was changed" not in str(e.value)
    assert "marker" in str(e.value)


def test_reporting_an_unconfirmed_item_isnt_claimed_at_its_source(library, monkeypatch, capsys):
    doc, pdf = removable(library)
    real = ps.WIN.set_rename

    def lost(handle, target):  # (the PDF's move: its outcome unknown)
        raise RuntimeError("the answer was lost (made by the test)")

    monkeypatch.setattr(ps.WIN, "set_rename", lost)
    with pytest.raises(document_removal.RemovalIncomplete):
        add_book.remove_book(doc, dry_run=False, yes=True)
    monkeypatch.setattr(ps.WIN, "set_rename", real)
    out = capsys.readouterr().out
    pdf_line = [line for line in out.splitlines() if line.strip().startswith("! pdf:")]
    assert pdf_line and "not verified" in pdf_line[0], out
    notes_store.end_retiring(doc)


def arm_publication_failure(state: str, step: str) -> None:
    """The P11 publication announcing `state` fails at `step` (one shot): p11:after_write is
    before the replacement (NOT_PUBLISHED), p11:after_rename after it (PUBLISHED_THEN_FAILED)."""

    def arm(rec):
        def fail(**ctx):
            fg.HOOKS.pop(step, None)
            raise OSError(f"injected at {step}")

        fg.HOOKS[step] = fail

    fg.HOOKS[f"t3:before_publish:{state}"] = arm


@pytest.mark.parametrize("state, step, durable, row_after", [
    ("CATALOG_REMOVING", "p11:after_write", "MOVED_ALL", True),
    ("CATALOG_REMOVING", "p11:after_rename", "CATALOG_REMOVING", True),
    ("COMMITTED", "p11:after_write", "CATALOG_REMOVING", False),
    ("COMMITTED", "p11:after_rename", "COMMITTED", False),
])  # fmt: skip
def test_production_publication_failures_around_the_commit_boundary(
    library, state, step, durable, row_after
):
    doc, pdf = removable(library)
    arm_publication_failure(state, step)
    with pytest.raises(document_removal.RemovalIncomplete):
        add_book.remove_book(doc, dry_run=False, yes=True)
    fg.HOOKS.clear()
    name, data = record_of(library)
    assert data["state"] == durable  # the authoritative record, whichever was durable
    assert (doc in catalog.load(library / "catalog.csv")) is row_after
    assert (library / "archive" / "books" / pdf.name).exists() and not pdf.exists()
    done = add_book.recover_operations()
    assert any("finished" in line for line in done), done
    assert doc not in catalog.load(library / "catalog.csv")
    assert catalog.resolve(library / "catalog.csv", doc)["status"] == "removed"
    assert ops(library) == []
    assert stable(library) == []
    notes_store.end_retiring(doc)


def test_production_a_changed_catalog_row_keeps_the_removal_unresolved(library):
    doc, pdf = removable(library)
    crash(library, doc, "t3:after_publish:MOVED_ALL")
    catalog.set_field(library / "catalog.csv", doc, "title", "edited after the snapshot")
    add_book.recover_operations()
    _, data = record_of(library)
    assert data["state"] == "UNRESOLVED" and "CATALOG_REMOVING" not in data["overall"]
    assert catalog.load(library / "catalog.csv")[doc]["title"] == "edited after the snapshot"
    assert (library / "archive" / "books" / pdf.name).exists()
    stable(library)
    notes_store.end_retiring(doc)


def test_production_a_wrong_archive_target_keeps_the_removal_unresolved(library):
    doc, pdf = removable(library)
    crash(library, doc, "t3:after_publish:CATALOG_REMOVING")
    archived = library / "archive" / "examples" / SLUG
    archived.rename(library / "archive" / "examples" / "moved-elsewhere")
    add_book.recover_operations()
    _, data = record_of(library)
    assert data["state"] == "UNRESOLVED"
    assert doc in catalog.load(library / "catalog.csv")  # no catalog removal
    stable(library)
    notes_store.end_retiring(doc)


def test_a_merge_whose_removal_stops_after_its_commit_boundary_is_reported_unfinished(
    library, monkeypatch
):
    data = text_pdf()
    a = plain_doc(library, "doe-2019-same", data)
    b = plain_doc(library, "doe-2019-same-2", data)
    real = catalog.remove_verified  # (T3's row removal)
    monkeypatch.setattr(catalog, "remove_verified", lambda *a, **k: (_ for _ in ()).throw(
        OSError("disk full (made by the test)")))  # fmt: skip
    jobs = library_jobs.check_catalog_repeats()
    monkeypatch.setattr(catalog, "remove_verified", real)
    assert len(jobs) == 1 and jobs[0]["status"] == "error"
    assert "the removal is unfinished" in jobs[0]["message"]
    assert "next start" in jobs[0]["message"]
    dropped = ({a, b} - set(catalog.load(library / "catalog.csv"))) or {a, b}
    done = add_book.recover_operations()  # the next start finishes it
    assert any("finished" in line for line in done), done
    assert len(catalog.load(library / "catalog.csv")) == 1
    for doc in dropped:
        notes_store.end_retiring(doc)


# --- Batch 1 revision 3 (Codex Round 2) ---------------------------------------------------------


def snapshot(library) -> tuple:
    """Every record, catalog.csv and retired-documents.json (b"<missing>" when absent), and the
    library tree: what one more recovery pass must leave exactly as it is."""

    def raw(p: Path) -> bytes:
        try:
            return p.read_bytes()
        except FileNotFoundError:
            return b"<missing>"

    return ({n: raw(opsdir(library) / n) for n in ops(library)}, raw(library / "catalog.csv"),
            raw(tombstone_file(library)), tree(library))  # fmt: skip


def settled_again(library) -> list[str]:
    before = snapshot(library)
    done = add_book.recover_operations()
    assert snapshot(library) == before, done
    return done


def archived(library, pdf) -> bool:
    archive = library / "archive"
    return ((archive / "books" / pdf.name).exists() and not pdf.exists()
            and (archive / "notes" / SLUG / "README.md").exists()
            and (archive / "examples" / SLUG / "ch01_check.py").exists())  # fmt: skip


# High 1: forward settlement only on a valid catalog that verifiably lacks the row

BAD_CATALOGS = {
    "empty": b"",
    "garbage": b"\xff\xfe\x00not a catalog\x00\r\n\x81\x82",
    "no header": b"\r\n\r\n",
    "header without id": b"slug,title,file\r\ndoe-2015-x,X,books/doe-2015-x.pdf\r\n",
    "ragged row": None,  # (the real header and a row with more cells than it: below)
}


@pytest.mark.parametrize("damage", [*BAD_CATALOGS, "missing", "unreadable"])
def test_r3_an_unverified_catalog_never_settles_a_removal_forward(library, damage):
    from fsguard_support import Exclusive

    doc, pdf = removable(library)
    crash(library, doc, "t3:after_publish:CATALOG_REMOVING")
    name, _ = record_of(library)
    cat = library / "catalog.csv"
    valid = cat.read_bytes()
    stones = tombstone_file(library).read_bytes()
    hold = None
    if damage == "missing":
        cat.unlink()
    elif damage == "unreadable":
        hold = Exclusive(cat)
    elif damage == "ragged row":
        header = valid.splitlines()[0]
        cat.write_bytes(header + b"\r\n" + b"x," * (header.count(b",") + 3) + b"x\r\n")
    else:
        cat.write_bytes(BAD_CATALOGS[damage])
    after_damage = b"<held>" if hold else (cat.read_bytes() if cat.exists() else b"<missing>")
    try:
        assert document_removal.CatalogEvidence(cat).row_status(doc)[0] != "absent"
        done = add_book.recover_operations()
        assert not any("finished" in line for line in done), done
        assert ops(library) == [name]  # the governing record is kept
        _, data = record_of(library)
        assert data["state"] == "UNRESOLVED"
        assert data["previous_state"] == "CATALOG_REMOVING"
        assert tombstone_file(library).read_bytes() == stones  # no retirement, no rollback
        assert archived(library, pdf)  # nothing moved back
        assert notes_store.is_retiring(doc)
        if hold is None:
            now = cat.read_bytes() if cat.exists() else b"<missing>"
            assert now == after_damage  # the invalid evidence is preserved, untouched
            settled_again(library)  # mutation-free
    finally:
        if hold:
            hold.close()
    if damage in ("unreadable", "missing"):
        if damage == "missing":
            cat.write_bytes(valid)
        done = add_book.recover_operations()  # valid evidence again: forward recovery
        assert any("finished" in line for line in done), done
        assert doc not in catalog.load(cat) and ops(library) == []
        assert catalog.resolve(cat, doc)["status"] == "removed"
        settled_again(library)
    notes_store.end_retiring(doc)


def test_r3_a_valid_catalog_without_the_row_settles_forward(library):
    doc, pdf = removable(library)
    crash(library, doc, "t3:after_publish:CATALOG_REMOVING")
    catalog.remove(library / "catalog.csv", doc)  # (as if its own removal had happened)
    done = add_book.recover_operations()
    assert any("finished" in line for line in done), done
    assert ops(library) == [] and archived(library, pdf)
    assert catalog.resolve(library / "catalog.csv", doc)["status"] == "removed"
    assert settled_again(library) == []
    notes_store.end_retiring(doc)


# High 2: a present malformed tombstone entry is never absence

MALFORMED_STONES = {
    "null": None,
    "list": [],
    "string": "removed",
    "number": 7,
    "empty object": {},
    "missing fields": {"event": "removed"},
    "unknown event": {"event": "exploded", "into": "", "date": "2026-01-01", "title": "X",
                      "slug": SLUG, "file": f"books/{SLUG}.pdf"},
    "merged without into": {"event": "merged", "into": "", "date": "2026-01-01", "title": "X",
                            "slug": SLUG, "file": f"books/{SLUG}.pdf"},
    "wrong types": {"event": "removed", "into": "", "date": 20260101, "title": None,
                    "slug": SLUG, "file": f"books/{SLUG}.pdf"},
}  # fmt: skip


def write_stones(library, stones: dict) -> bytes:
    import json

    raw = json.dumps(stones, indent=1, sort_keys=True).encode()
    tombstone_file(library).write_bytes(raw)
    return raw


@pytest.mark.parametrize("value", list(MALFORMED_STONES))
def test_r3_a_malformed_tombstone_entry_refuses_the_removal_before_any_change(library, value):
    doc, pdf = removable(library)
    raw = write_stones(library, {doc: MALFORMED_STONES[value]})
    bak = tombstone_file(library).with_name("retired-documents.json.bak")
    bak.write_bytes(b"{}")  # (a backup that verifiably holds no entry can't stand in for it)
    status = document_removal.CatalogEvidence(library / "catalog.csv").tombstone_status(doc)[0]
    assert status == "damaged"
    before = tree(library)
    with pytest.raises(document_removal.RemovalRefused) as e:
        add_book.remove_book(doc, dry_run=False, yes=True)
    assert "nothing was changed" in str(e.value) and bilingual(str(e.value))
    unchanged(library, doc, pdf)
    assert tombstone_file(library).read_bytes() == raw  # never overwritten or removed
    assert tree(library) == before and ops(library) == []
    assert not notes_store.is_retiring(doc)


@pytest.mark.parametrize("point", ["t3:before_publish:RETIRED", "t3:after_move"])
@pytest.mark.parametrize("value", ["null", "list", "missing fields"])
def test_r3_recovery_never_settles_on_a_malformed_tombstone_entry(library, point, value):
    import json

    doc, pdf = removable(library)
    crash(library, doc, point)
    name, data = record_of(library)
    ours = {k: v for k, v in data["tombstone"]["entry"].items() if k != "doc_id"}
    bak = tombstone_file(library).with_name("retired-documents.json.bak")
    bak.write_text(json.dumps({doc: ours}), "utf-8")  # (a backup that matches exactly)
    raw = write_stones(library, {doc: MALFORMED_STONES[value]})
    cat_before = (library / "catalog.csv").read_bytes()
    where_before = tree(library)
    notes_store.end_retiring(doc)  # (a fresh process)
    done = add_book.recover_operations()
    assert not any("finished" in line for line in done), done
    assert ops(library) == [name]
    assert record_of(library)[1]["state"] == "UNRESOLVED"
    assert tombstone_file(library).read_bytes() == raw  # not overwritten, not removed
    assert (library / "catalog.csv").read_bytes() == cat_before
    assert tree(library) == where_before  # nothing moved back on that evidence
    assert notes_store.is_retiring(doc)
    settled_again(library)
    notes_store.end_retiring(doc)


# Medium: row-only removal (all three candidates verified absent)


def row_only(library) -> str:
    return put(library / "catalog.csv", {"slug": SLUG, "title": "Row only", "type": "book",
                                         "file": f"books/{SLUG}.pdf"})  # fmt: skip


def row_only_paths(library) -> list[Path]:
    return [library / "books" / f"{SLUG}.pdf", library / "notes" / SLUG,
            library / "examples" / SLUG]  # fmt: skip


def test_r3_a_row_only_removal_commits(library):
    doc = row_only(library)
    add_book.remove_book(doc, dry_run=False, yes=True)
    assert doc not in catalog.load(library / "catalog.csv")
    assert catalog.resolve(library / "catalog.csv", doc)["status"] == "removed"
    assert ops(library) == [] and not (library / "archive").exists()
    assert settled_again(library) == []
    notes_store.end_retiring(doc)


def test_r3_a_row_only_record_accounts_for_the_complete_candidate_set(library):
    doc = row_only(library)
    crash(library, doc, "t3:after_publish:RETIRING")
    name, data = record_of(library)
    assert data["items"] == []
    assert sorted(a["key"] for a in data["absent"]) == ["examples", "notes", "pdf"]
    assert fg.validate_record(name, data, "ok") == ""
    add_book.recover_operations()
    notes_store.end_retiring(doc)


@pytest.mark.parametrize("point", ["t3:after_publish:RETIRING", "t3:before_publish:RETIRED",
                                   "t3:after_publish:MOVED_ALL"])  # fmt: skip
def test_r3_an_interrupted_row_only_removal_is_rolled_back_or_forward(library, point):
    doc = row_only(library)
    cat_before = (library / "catalog.csv").read_bytes()
    crash(library, doc, point)
    assert len(ops(library)) == 1
    notes_store.end_retiring(doc)  # (a fresh process)
    done = add_book.recover_operations()
    assert any("finished" in line for line in done), done
    assert ops(library) == []
    if point == "t3:after_publish:MOVED_ALL":  # (forward from MOVED_ALL: everything archived)
        assert doc not in catalog.load(library / "catalog.csv")
        assert catalog.resolve(library / "catalog.csv", doc)["status"] == "removed"
        notes_store.end_retiring(doc)
    else:  # (rolled back: the tombstone verified taken back, the row as it was)
        assert (library / "catalog.csv").read_bytes() == cat_before
        assert catalog.resolve(library / "catalog.csv", doc)["status"] == "live"
        assert not notes_store.is_retiring(doc)
    assert settled_again(library) == []


@pytest.mark.parametrize("point", ["t3:after_publish:CATALOG_REMOVING",
                                   "t3:after_catalog_remove"])  # fmt: skip
def test_r3_a_row_only_removal_after_its_commit_boundary_settles_forward(library, point):
    doc = row_only(library)
    crash(library, doc, point)
    done = add_book.recover_operations()
    assert any("finished" in line for line in done), done
    assert doc not in catalog.load(library / "catalog.csv") and ops(library) == []
    assert catalog.resolve(library / "catalog.csv", doc)["status"] == "removed"
    assert settled_again(library) == []
    notes_store.end_retiring(doc)


@pytest.mark.parametrize("point, which", [
    ("t3:after_publish:RETIRING", 1),  # (notes appear before anything was done)
    ("t3:after_publish:CATALOG_REMOVING", 0),  # (a PDF appears after the commit boundary)
    ("t3:after_catalog_remove", 2),
])  # fmt: skip
def test_r3_an_object_appearing_where_a_row_only_removal_saw_nothing_is_kept(library, point, which):
    doc = row_only(library)
    crash(library, doc, point)
    name, _ = record_of(library)
    path = row_only_paths(library)[which]
    if which == 0:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"%PDF appeared later")
    else:
        path.mkdir(parents=True)
        (path / "mine.md").write_bytes(b"my own work\n")
    cat_before = (library / "catalog.csv").read_bytes()
    stones_before = snapshot(library)[2]
    done = add_book.recover_operations()
    assert not any("finished" in line for line in done), done
    assert ops(library) == [name] and record_of(library)[1]["state"] == "UNRESOLVED"
    assert (library / "catalog.csv").read_bytes() == cat_before
    assert snapshot(library)[2] == stones_before
    assert path.exists() and not (library / "archive").exists()
    settled_again(library)
    notes_store.end_retiring(doc)


def test_r3_an_object_appearing_at_the_row_only_preflight_or_under_the_locks(library, monkeypatch):
    doc = row_only(library)
    notes = row_only_paths(library)[1]
    real = notes_store.begin_retiring

    def meanwhile(doc_id):  # (after the preflight, before the locked revalidation)
        notes.mkdir(parents=True)
        return real(doc_id)

    monkeypatch.setattr(notes_store, "begin_retiring", meanwhile)
    cat_before = (library / "catalog.csv").read_bytes()
    with pytest.raises(document_removal.RemovalRefused) as e:
        add_book.remove_book(doc, dry_run=False, yes=True)
    assert "changed while being removed" in str(e.value)
    assert (library / "catalog.csv").read_bytes() == cat_before and ops(library) == []
    assert not tombstone_file(library).exists() and notes.exists()
    monkeypatch.setattr(notes_store, "begin_retiring", real)
    notes.rmdir()
    # (at the preflight: the PDF appears after remove_book saw nothing there)
    pdf = row_only_paths(library)[0]
    real_exists = fg.exists_no_follow

    def appears(path):
        if Path(path) == pdf and not pdf.exists():
            pdf.parent.mkdir(parents=True, exist_ok=True)
            pdf.write_bytes(b"%PDF late")
        return real_exists(path)

    monkeypatch.setattr(fg, "exists_no_follow", appears)
    with pytest.raises(document_removal.RemovalRefused) as e:
        add_book.remove_book(doc, dry_run=False, yes=True)
    assert "changed while being removed" in str(e.value)
    assert (library / "catalog.csv").read_bytes() == cat_before and ops(library) == []
    assert pdf.read_bytes() == b"%PDF late" and not notes_store.is_retiring(doc)


def test_r3_an_object_appearing_before_the_commit_boundary_rolls_the_removal_back(library):
    doc = row_only(library)
    notes = row_only_paths(library)[1]

    def appear(**ctx):
        notes.mkdir(parents=True)
        (notes / "mine.md").write_bytes(b"my own work\n")

    fg.HOOKS["t3:after_publish:MOVING"] = appear
    cat_before = (library / "catalog.csv").read_bytes()
    with pytest.raises(document_removal.RemovalRefused) as e:
        add_book.remove_book(doc, dry_run=False, yes=True)
    fg.HOOKS.clear()
    assert "appeared during the removal" in str(e.value) and bilingual(str(e.value))
    assert (library / "catalog.csv").read_bytes() == cat_before
    assert catalog.resolve(library / "catalog.csv", doc)["status"] == "live"  # tombstone back
    assert (notes / "mine.md").read_bytes() == b"my own work\n" and ops(library) == []
    assert not notes_store.is_retiring(doc)


def edit_record(library, change) -> str:
    import json

    name, data = record_of(library)
    change(data)
    (opsdir(library) / name).write_text(json.dumps(data), "utf-8")
    return name


CONTRADICTIONS = {
    "one candidate unaccounted": lambda d: d["absent"].pop(),
    "a candidate twice": lambda d: d["absent"].append(d["absent"][0]),
    "no absent list": lambda d: d.pop("absent"),
    "an unknown candidate": lambda d: d["absent"].append({"key": "cover", "source": "x"}),
    "an entry without its place": lambda d: d["absent"].__setitem__(0, {"key": "pdf"}),
    "an entry that isn't an object": lambda d: d["absent"].__setitem__(0, "pdf"),
}


@pytest.mark.parametrize("change", list(CONTRADICTIONS))
def test_r3_an_incomplete_or_contradictory_row_only_record_is_kept(library, change):
    doc = row_only(library)
    crash(library, doc, "t3:after_publish:CATALOG_REMOVING")
    name = edit_record(library, CONTRADICTIONS[change])
    cat_before = (library / "catalog.csv").read_bytes()
    raw = (opsdir(library) / name).read_bytes()
    done = add_book.recover_operations()
    assert not any("finished" in line for line in done), done
    assert any(name in line and "kept" in line for line in done), done
    assert not any("stay closed" in line for line in done), done  # (Low: no PDF veto claimed)
    assert (opsdir(library) / name).read_bytes() == raw  # kept as it is
    assert (library / "catalog.csv").read_bytes() == cat_before
    settled_again(library)
    notes_store.end_retiring(doc)


def test_r3_a_record_claiming_a_moved_item_absent_is_kept(library):
    doc, pdf = removable(library)
    crash(library, doc, "t3:after_publish:CATALOG_REMOVING")
    name = edit_record(library, lambda d: d["absent"].append(
        {"key": "pdf", "source": d["items"][0]["source"]}))  # fmt: skip
    done = add_book.recover_operations()
    assert any(name in line and "kept" in line for line in done), done
    assert doc in catalog.load(library / "catalog.csv") and archived(library, pdf)
    settled_again(library)
    notes_store.end_retiring(doc)


def test_r3_the_startup_messages_claim_no_pdf_veto(library):
    doc = row_only(library)
    crash(library, doc, "t3:after_publish:RETIRING")
    edit_record(library, lambda d: d.__setitem__("state", "NO SUCH STATE"))
    done = add_book.recover_operations()
    assert done and not any("stay closed" in line or "stays closed" in line for line in done)
    notes_store.end_retiring(doc)


# --- Batch 1 revision 4 (Codex Round 3) ---------------------------------------------------------
#
# The evidence-state matrix through the production entry points (remove_book, a real process
# kill, recover_operations): valid present evidence, verified absence, missing, malformed,
# unreadable, fallback-only (.bak), changed and incompletely accounted evidence.

OTHER_ID = "6f1c1a52-3b4c-4d5e-8f60-7a8b9c0d1e2f"
GONE_ID = "0f0e0d0c-0b0a-4908-8706-050403020100"


def other_row_line(library, notes: bytes) -> bytes:
    """A catalog line for an unrelated document, with `notes` put in raw (malformed or not) and
    exactly the header's number of cells."""
    import csv
    import io

    text = (library / "catalog.csv").read_bytes().decode("utf-8-sig")
    header = next(csv.reader(io.StringIO(text)))
    cells = {c: "" for c in header} | {
        "id": OTHER_ID,
        "slug": "other-2000-y",
        "title": "Other",
        "file": "books/other-2000-y.pdf",
        "notes": "@NOTES@",
    }
    out = io.StringIO(newline="")
    csv.writer(out).writerow([cells[c] for c in header])
    return out.getvalue().encode("utf-8").replace(b"@NOTES@", notes)


# Each keeps the cell count right (the malformed field is one cell) unless said otherwise
MALFORMED_CSV = {
    "quote then junk": b'"notes/other/"junk',  # (Codex Round 3's exact reproduction)
    "quote inside an unquoted field": b'notes/ot"her/',
    "space then a quoted field": b' "notes/other/"',
    "NUL in a field": b"notes/oth\x00er/",
    "blank line": b"notes/other/",  # (and an empty line before the row: below)
    "bare CR in a field": b"notes/oth\rer/",  # (splits the row: too few cells)
    "unterminated quote": b'"notes/other/',  # (swallows the rest: too few cells)
}


def malformed_catalog(library, case: str, keep_line: bytes = b"") -> bytes:
    """catalog.csv rewritten as its header, `keep_line` (the document's own line, or none: as
    if its row were gone) and an unrelated row with one malformed field."""
    raw = (library / "catalog.csv").read_bytes()
    header = raw.split(b"\r\n")[0]
    blank = b"\r\n" if case == "blank line" else b""
    other = other_row_line(library, MALFORMED_CSV[case])
    text = header + b"\r\n" + keep_line + blank + other
    (library / "catalog.csv").write_bytes(text)
    return text


def doc_line(library, doc) -> bytes:
    lines = (library / "catalog.csv").read_bytes().split(b"\r\n")
    (line,) = [ln for ln in lines if ln.startswith(doc.encode())]
    return line + b"\r\n"


@pytest.mark.parametrize("case", list(MALFORMED_CSV))
def test_r4_a_malformed_csv_never_settles_a_removal_forward(library, case):
    """High 1: after a real kill at CATALOG_REMOVING, a catalog with the right header and an
    unrelated row whose quoting or bytes are malformed is never evidence that the row is gone."""
    doc, pdf = removable(library)
    crash(library, doc, "t3:after_publish:CATALOG_REMOVING")
    name, _ = record_of(library)
    stones = tombstone_file(library).read_bytes()
    bad = malformed_catalog(library, case)
    status = document_removal.CatalogEvidence(library / "catalog.csv").row_status(doc)[0]
    assert status == "damaged"
    done = add_book.recover_operations()
    assert not any("finished" in line for line in done), done
    assert ops(library) == [name]  # the governing record is kept, not retired
    _, data = record_of(library)
    assert data["state"] == "UNRESOLVED" and data["previous_state"] == "CATALOG_REMOVING"
    assert (library / "catalog.csv").read_bytes() == bad  # the evidence, byte for byte
    assert tombstone_file(library).read_bytes() == stones and archived(library, pdf)
    assert notes_store.is_retiring(doc)
    settled_again(library)  # (one more pass: nothing changes)
    notes_store.end_retiring(doc)


def test_r4_ordinary_catalog_reading_stays_compatible(library):
    """Only transaction evidence is strict: ordinary reading still accepts what it did."""
    doc, _pdf = removable(library)
    malformed_catalog(library, "quote then junk", doc_line(library, doc))
    rows = catalog.load(library / "catalog.csv")
    assert doc in rows and rows[OTHER_ID]["notes"] == "notes/other/junk"


LIVE_CSV_CASES = ["quote then junk", "blank line", "quote inside an unquoted field"]


@pytest.mark.parametrize("case", LIVE_CSV_CASES)
def test_r4_a_malformed_csv_refuses_a_live_removal_before_any_change(library, case):
    doc, pdf = removable(library)
    bad = malformed_catalog(library, case, doc_line(library, doc))
    before = tree(library)
    with pytest.raises(document_removal.RemovalRefused) as e:
        add_book.remove_book(doc, dry_run=False, yes=True)
    assert "nothing was changed" in str(e.value) and bilingual(str(e.value))
    assert (library / "catalog.csv").read_bytes() == bad and tree(library) == before
    assert ops(library) == [] and not tombstone_file(library).exists()
    assert not notes_store.is_retiring(doc)


@pytest.mark.parametrize("point", ["t3:after_publish:MOVED_ALL", "t3:after_publish:RETIRED"])
def test_r4_a_malformed_csv_with_the_row_present_authorizes_neither_direction(library, point):
    """The row is there, but in a catalog that isn't valid: neither forward (MOVED_ALL) nor
    rollback (RETIRED) may rest on it."""
    doc, pdf = removable(library)
    crash(library, doc, point)
    name, _ = record_of(library)
    bad = malformed_catalog(library, "quote then junk", doc_line(library, doc))
    stones, where = tombstone_file(library).read_bytes(), tree(library)
    done = add_book.recover_operations()
    assert not any("finished" in line for line in done), done
    assert ops(library) == [name] and record_of(library)[1]["state"] == "UNRESOLVED"
    assert (library / "catalog.csv").read_bytes() == bad
    assert tombstone_file(library).read_bytes() == stones and tree(library) == where
    settled_again(library)
    notes_store.end_retiring(doc)


def test_r4_the_catalog_row_is_removed_only_from_the_version_validated(library):
    """Analogous to High 1, at the mutation: the catalog turns malformed after the commit
    boundary, before the row's removal. Nothing may rewrite (and so "repair") it: the removal
    stops and its record stays for the next start."""
    doc, pdf = removable(library)

    def malform(**ctx):
        malformed_catalog(library, "quote then junk", doc_line(library, doc))

    fg.HOOKS["t3:after_publish:CATALOG_REMOVING"] = malform
    with pytest.raises(document_removal.RemovalIncomplete):
        add_book.remove_book(doc, dry_run=False, yes=True)
    fg.HOOKS.clear()
    bad = (library / "catalog.csv").read_bytes()
    assert b'"notes/other/"junk' in bad and doc.encode() in bad  # not rewritten
    name, data = record_of(library)
    assert data["state"] == "CATALOG_REMOVING" and archived(library, pdf)
    done = add_book.recover_operations()  # still malformed: kept
    assert not any("finished" in line for line in done), done
    assert (library / "catalog.csv").read_bytes() == bad and ops(library) == [name]
    notes_store.end_retiring(doc)


# High 2: the tombstone file is read, checked and changed only from its active version

DAMAGED_STONE_FILES = {
    "invalid JSON": b'{"broken',
    "duplicate keys": b'{"'
    + GONE_ID.encode()
    + b'": {"event": "removed"}, "'
    + GONE_ID.encode()
    + b'": null}',
    "NaN": b'{"' + GONE_ID.encode() + b'": NaN}',
    "not an object": b"[]",
}


def bak_file(library) -> Path:
    return tombstone_file(library).with_name("retired-documents.json.bak")


@pytest.mark.parametrize("point", ["t3:after_preflight", "t3:after_publish:RETIRING"])
@pytest.mark.parametrize("damage", list(DAMAGED_STONE_FILES))
def test_r4_a_damaged_tombstone_file_is_never_replaced_from_its_backup(library, point, damage):
    """The active file turns damaged after the preflight or after RETIRING, with a valid
    backup that lacks the document's key: nothing is written over it, no row is removed, and
    the record isn't retired."""
    doc, pdf = removable(library)
    raw = DAMAGED_STONE_FILES[damage]

    def damage_now(**ctx):
        tombstone_file(library).write_bytes(raw)
        bak_file(library).write_bytes(b"{}")

    fg.HOOKS[point] = damage_now
    with pytest.raises((document_removal.RemovalRefused, document_removal.RemovalIncomplete)):
        add_book.remove_book(doc, dry_run=False, yes=True)
    fg.HOOKS.clear()
    assert tombstone_file(library).read_bytes() == raw and bak_file(library).read_bytes() == b"{}"
    assert not list(library.glob("retired-documents.json.damaged-*"))  # (no side copies)
    assert doc in catalog.load(library / "catalog.csv") and pdf.exists()
    assert not (library / "archive").exists()
    if point == "t3:after_preflight":  # (refused before anything was announced)
        assert ops(library) == [] and not notes_store.is_retiring(doc)
        return
    name, data = record_of(library)  # kept: never retired on this evidence
    assert data["state"] == "UNRESOLVED" and notes_store.is_retiring(doc)
    done = add_book.recover_operations()
    assert not any("finished" in line for line in done), done
    assert tombstone_file(library).read_bytes() == raw and ops(library) == [name]
    notes_store.end_retiring(doc)


def test_r4_an_entry_appearing_before_the_tombstone_is_published_is_kept(library):
    import json

    doc, pdf = removable(library)
    theirs = {
        doc: {
            "event": "merged",
            "into": OTHER_ID,
            "date": "2026-01-01",
            "title": "someone else's",
            "slug": SLUG,
            "file": f"books/{SLUG}.pdf",
        }
    }
    raw = json.dumps(theirs).encode()
    fg.HOOKS["t3:after_publish:RETIRING"] = lambda **ctx: tombstone_file(library).write_bytes(raw)
    with pytest.raises(document_removal.RemovalIncomplete):
        add_book.remove_book(doc, dry_run=False, yes=True)
    fg.HOOKS.clear()
    assert tombstone_file(library).read_bytes() == raw  # neither replaced nor removed
    assert doc in catalog.load(library / "catalog.csv") and pdf.exists()
    assert record_of(library)[1]["state"] == "UNRESOLVED"
    notes_store.end_retiring(doc)


def race_before_unretire(monkeypatch, mutate) -> None:
    """Change the tombstone file right after the rollback verified it as ours (the second
    "ours" answer: the first is the check after writing it, or the recovery's own reading),
    before it is taken back."""
    real = document_removal._tombstone_now
    seen = {"ours": 0}

    def wrapped(catalog_path, data):
        now = real(catalog_path, data)
        if now == "ours":
            seen["ours"] += 1
            if seen["ours"] == 2:
                mutate(data)
        return now

    monkeypatch.setattr(document_removal, "_tombstone_now", wrapped)


def ours_of(data) -> dict:
    return {k: v for k, v in data["tombstone"]["entry"].items() if k != "doc_id"}


def _damaged_matching_backup(library, data):
    import json

    bak_file(library).write_text(json.dumps({data["doc_id"]: ours_of(data)}), "utf-8")
    tombstone_file(library).write_bytes(b'{"broken')


def _changed_entry(library, data):
    import json

    changed = ours_of(data) | {"title": "edited by someone else"}
    tombstone_file(library).write_text(json.dumps({data["doc_id"]: changed}), "utf-8")


# (damaged, with a backup holding exactly our entry: the backup must not stand in; or another
# valid entry now: it isn't ours to remove)
ROLLBACK_RACES = {"damaged, matching backup": _damaged_matching_backup,
                  "changed entry": _changed_entry}  # fmt: skip


def raced_as_expected(library, race) -> None:
    after = tombstone_file(library).read_bytes()
    if race == "changed entry":
        assert b"edited by someone else" in after
    else:
        assert after == b'{"broken'
        assert not list(library.glob("retired-documents.json.damaged-*"))


@pytest.mark.parametrize("race", list(ROLLBACK_RACES))
def test_r4_a_live_rollback_takes_back_only_the_verified_active_entry(library, monkeypatch, race):
    doc = row_only(library)
    notes = row_only_paths(library)[1]
    fg.HOOKS["t3:after_publish:MOVING"] = lambda **ctx: notes.mkdir(parents=True)  # (rollback)
    race_before_unretire(monkeypatch, lambda d: ROLLBACK_RACES[race](library, d))
    cat_before = (library / "catalog.csv").read_bytes()
    with pytest.raises(document_removal.RemovalIncomplete):
        add_book.remove_book(doc, dry_run=False, yes=True)
    fg.HOOKS.clear()
    raced_as_expected(library, race)
    assert (library / "catalog.csv").read_bytes() == cat_before
    assert record_of(library)[1]["state"] == "UNRESOLVED" and notes_store.is_retiring(doc)
    notes_store.end_retiring(doc)


@pytest.mark.parametrize("race", list(ROLLBACK_RACES))
def test_r4_a_recovery_rollback_takes_back_only_the_verified_active_entry(
    library, monkeypatch, race
):
    doc, pdf = removable(library)
    crash(library, doc, "t3:before_publish:MOVING")  # (RETIRED: recovery rolls back)
    name, _ = record_of(library)
    race_before_unretire(monkeypatch, lambda d: ROLLBACK_RACES[race](library, d))
    cat_before = (library / "catalog.csv").read_bytes()
    notes_store.end_retiring(doc)
    done = add_book.recover_operations()
    assert not any("finished" in line for line in done), done
    raced_as_expected(library, race)
    assert (library / "catalog.csv").read_bytes() == cat_before and pdf.exists()
    assert ops(library) == [name] and record_of(library)[1]["state"] == "UNRESOLVED"
    notes_store.end_retiring(doc)


def test_r4_a_verified_rollback_keeps_every_other_entry(library):
    """Valid creation and exact rollback: only this document's entry comes and goes."""
    import json

    other = {GONE_ID: {"event": "removed", "into": "", "date": "2026-01-01", "title": "Gone",
                       "slug": "gone", "file": "books/gone.pdf"}}  # fmt: skip
    tombstone_file(library).write_text(json.dumps(other), "utf-8")
    doc = row_only(library)
    notes = row_only_paths(library)[1]
    fg.HOOKS["t3:after_publish:MOVING"] = lambda **ctx: notes.mkdir(parents=True)
    with pytest.raises(document_removal.RemovalRefused):
        add_book.remove_book(doc, dry_run=False, yes=True)
    fg.HOOKS.clear()
    assert json.loads(tombstone_file(library).read_text("utf-8")) == other
    assert ops(library) == [] and not notes_store.is_retiring(doc)


# Medium: every candidate bound to the recorded document and library


def test_r4_an_absent_candidate_elsewhere_never_hides_the_real_pdf(library):
    """Codex Round 3's exact reproduction: a row-only removal killed at MOVED_ALL; the
    document's real PDF appears; the record's absent PDF names another (nonexistent) file."""
    doc = row_only(library)
    crash(library, doc, "t3:after_publish:MOVED_ALL")
    pdf = row_only_paths(library)[0]
    pdf.parent.mkdir(parents=True, exist_ok=True)
    pdf.write_bytes(b"%PDF the real one")

    def elsewhere(d):
        (entry,) = [a for a in d["absent"] if a["key"] == "pdf"]
        entry["source"] = str(library / "books" / "something-else.pdf")

    name = edit_record(library, elsewhere)
    raw, cat_before = (opsdir(library) / name).read_bytes(), (library / "catalog.csv").read_bytes()
    done = add_book.recover_operations()
    assert not any("finished" in line for line in done), done
    assert pdf.read_bytes() == b"%PDF the real one"
    assert (library / "catalog.csv").read_bytes() == cat_before
    assert doc in catalog.load(library / "catalog.csv")
    assert ops(library) == [name] and (opsdir(library) / name).read_bytes() == raw
    settled_again(library)
    notes_store.end_retiring(doc)


def _absent(data, key) -> dict:
    return next(a for a in data["absent"] if a["key"] == key)


def _elsewhere(data, key, folder):
    entry = _absent(data, key)
    entry["source"] = entry["source"].rsplit("\\", 2)[0] + f"\\{folder}\\someone-else"
    if "rel" in entry:
        entry["rel"] = [folder, "someone-else"]


ROW_ONLY_MISBINDINGS = {
    "absent PDF of the wrong kind": lambda d: _absent(d, "pdf").__setitem__("kind", "dir"),
    "absent notes of the wrong kind": lambda d: _absent(d, "notes").__setitem__("kind", "file"),
    "absent notes in another folder": lambda d: _elsewhere(d, "notes", "notes"),
    "absent examples elsewhere": lambda d: _absent(d, "examples").__setitem__(
        "source", "C:\\nowhere\\examples\\x"),
    "a duplicate candidate": lambda d: d["absent"].append(dict(d["absent"][0])),
    "an unknown candidate": lambda d: d["absent"].append(
        dict(_absent(d, "pdf"), key="cover")),
    "a missing candidate": lambda d: d["absent"].pop(),
}  # fmt: skip


@pytest.mark.parametrize("change", list(ROW_ONLY_MISBINDINGS))
def test_r4_a_misbound_row_only_record_is_kept_as_it_is(library, change):
    doc = row_only(library)
    crash(library, doc, "t3:after_publish:MOVED_ALL")
    name = edit_record(library, ROW_ONLY_MISBINDINGS[change])
    raw, cat_before = (opsdir(library) / name).read_bytes(), (library / "catalog.csv").read_bytes()
    stones = tombstone_file(library).read_bytes()
    done = add_book.recover_operations()
    assert not any("finished" in line for line in done), done
    assert any(name in line and "kept" in line for line in done), done
    assert (opsdir(library) / name).read_bytes() == raw  # kept as it is
    assert (library / "catalog.csv").read_bytes() == cat_before
    assert tombstone_file(library).read_bytes() == stones
    settled_again(library)
    notes_store.end_retiring(doc)


def partial(library) -> tuple[str, Path]:
    """A document with a PDF and notes but no examples folder: items pdf and notes, examples
    verified absent (a partially populated record)."""
    pdf = registered(library, SLUG, text_pdf())
    return id_of(library / "catalog.csv", SLUG), pdf


def _item(data, key) -> dict:
    return next(it for it in data["items"] if it["key"] == key)


def _pdf_also_absent(data):
    pdf = _item(data, "pdf")
    data["absent"].append({"key": "pdf", "kind": "file", "source": pdf["source"],
                           "rel": ["books", f"{SLUG}.pdf"]})  # fmt: skip


def _pdf_from_elsewhere(data):
    pdf = _item(data, "pdf")
    pdf["source"] = pdf["source"].replace(SLUG, "someone-else")


PARTIAL_MISBINDINGS = {
    "no absent list": lambda d: d.pop("absent"),
    "an empty absent list": lambda d: d.__setitem__("absent", []),
    "examples twice": lambda d: d["absent"].append(dict(d["absent"][0])),
    "the PDF both moved and absent": _pdf_also_absent,
    "the PDF item of the wrong kind": lambda d: _item(d, "pdf").__setitem__("kind", "dir"),
    "the PDF item from another place": _pdf_from_elsewhere,
    "the PDF item under another name": lambda d: _item(d, "pdf").__setitem__(
        "name", "someone-else.pdf"),
    "the notes item from another folder": lambda d: _item(d, "notes").__setitem__(
        "home_parts", ["books"]),
    "the notes item labelled examples": lambda d: _item(d, "notes").__setitem__(
        "key", "examples"),
}  # fmt: skip


@pytest.mark.parametrize("change", list(PARTIAL_MISBINDINGS))
def test_r4_a_misbound_partial_record_is_kept_as_it_is(library, change):
    doc, pdf = partial(library)
    crash(library, doc, "t3:after_publish:CATALOG_REMOVING")
    name = edit_record(library, PARTIAL_MISBINDINGS[change])
    raw, cat_before = (opsdir(library) / name).read_bytes(), (library / "catalog.csv").read_bytes()
    where = tree(library)
    done = add_book.recover_operations()
    assert not any("finished" in line for line in done), done
    assert any(name in line and "kept" in line for line in done), done
    assert (opsdir(library) / name).read_bytes() == raw
    assert (library / "catalog.csv").read_bytes() == cat_before and tree(library) == where
    settled_again(library)
    notes_store.end_retiring(doc)


def test_r4_a_complete_partial_record_settles_forward(library):
    doc, pdf = partial(library)
    crash(library, doc, "t3:after_publish:CATALOG_REMOVING")
    name, data = record_of(library)
    assert [it["key"] for it in data["items"]] == ["pdf", "notes"]
    assert [a["key"] for a in data["absent"]] == ["examples"]
    assert fg.validate_record(name, data, "ok") == ""
    done = add_book.recover_operations()
    assert any("finished" in line for line in done), done
    assert doc not in catalog.load(library / "catalog.csv") and ops(library) == []
    assert (library / "archive" / "books" / pdf.name).exists()
    assert settled_again(library) == []
    notes_store.end_retiring(doc)


@pytest.mark.parametrize("alias", ["books", "notes", "examples"])
def test_r4_a_top_level_alias_is_still_the_documents_place(library, tmp_path, alias):
    """A legitimate library alias (a top-level folder that is a junction elsewhere on the same
    drive) binds like the folder itself: killed after the commit boundary, recovery finishes."""
    real = tmp_path.parent / f"{tmp_path.name}-{alias}"
    real.mkdir()
    junction(library / alias, real)
    doc, pdf = removable(library)
    crash(library, doc, "t3:after_publish:CATALOG_REMOVING")
    done = add_book.recover_operations()
    assert any("finished" in line for line in done), done
    assert doc not in catalog.load(library / "catalog.csv") and ops(library) == []
    assert settled_again(library) == []
    notes_store.end_retiring(doc)


@pytest.mark.parametrize("alias", ["notes", "examples"])
def test_r4_a_top_level_alias_binds_an_absent_candidate(library, tmp_path, alias):
    real = tmp_path.parent / f"{tmp_path.name}-{alias}"
    real.mkdir()
    junction(library / alias, real)
    doc = row_only(library)
    crash(library, doc, "t3:after_publish:MOVED_ALL")
    done = add_book.recover_operations()
    assert any("finished" in line for line in done), done
    assert doc not in catalog.load(library / "catalog.csv") and ops(library) == []
    assert settled_again(library) == []
    notes_store.end_retiring(doc)


def test_r4_an_unreadable_tombstone_file_refuses_a_live_removal_before_any_change(library):
    from fsguard_support import Exclusive

    doc, pdf = removable(library)
    tombstone_file(library).write_bytes(b"{}")
    before = tree(library)  # (taken first: the snapshot reads every file)
    hold = Exclusive(tombstone_file(library))
    try:
        assert (
            document_removal.CatalogEvidence(library / "catalog.csv").tombstone_status(doc)[0]
            == "unreadable"
        )
        with pytest.raises(document_removal.RemovalRefused) as e:
            add_book.remove_book(doc, dry_run=False, yes=True)
    finally:
        hold.close()
    assert "nothing was changed" in str(e.value)
    assert tombstone_file(library).read_bytes() == b"{}" and tree(library) == before
    assert ops(library) == [] and not notes_store.is_retiring(doc)


# The strict readers and exact helpers themselves (helper level, beside the production paths)

GOOD_CSV = {
    "CRLF, as catalog.dumps writes": "id,slug,file,notes\r\n{id},a-2000-x,books/a.pdf,notes/a/\r\n",
    "LF, no final line end": "id,slug,file,notes\n{id},a-2000-x,books/a.pdf,notes/a/",
    "every field quoted (Excel)": '"id","slug","file","notes"\r\n"{id}","a-2000-x","books/a.pdf",'
    '"notes/a/"\r\n',
    "commas, quotes and line ends inside quotes": "id,slug,file,notes,title\r\n{id},a-2000-x,"
    'books/a.pdf,notes/a/,"A, ""B""\r\nC"\r\n',
    "a last empty field": "id,slug,file,notes,extra\r\n{id},a-2000-x,books/a.pdf,notes/a/,",
    "a header only": "id,slug,file,notes\r\n",
}


@pytest.mark.parametrize("case", list(GOOD_CSV))
def test_r4_the_strict_reader_accepts_valid_catalogs(tmp_path, case):
    doc = catalog.new_id()
    path = tmp_path / "catalog.csv"
    path.write_bytes(b"\xef\xbb\xbf" + GOOD_CSV[case].replace("{id}", doc).encode("utf-8"))
    header, rows = catalog.verified_rows(path)
    assert header[:4] == ["id", "slug", "file", "notes"]
    assert rows == ([] if case == "a header only" else catalog.read_rows(path)[1])
    if case.startswith("commas"):
        assert rows[0]["title"] == 'A, "B"\r\nC'


BAD_CSV = {
    "quote then junk": 'id,slug,file,notes\r\n{id},a-2000-x,books/a.pdf,"notes/a/"junk\r\n',
    "quote inside a field": 'id,slug,file,notes\r\n{id},a-2000-x,books/a.pdf,no"tes\r\n',
    "unterminated quote": 'id,slug,file,notes\r\n{id},a-2000-x,books/a.pdf,"notes/a/\r\n',
    "bare CR": "id,slug,file,notes\r{id},a-2000-x,books/a.pdf,notes/a/\r",
    "NUL": "id,slug,file,notes\r\n{id},a-2000-x,books/a.pdf,notes/\x00a/\r\n",
    "empty line": "id,slug,file,notes\r\n\r\n{id},a-2000-x,books/a.pdf,notes/a/\r\n",
    "too many cells": "id,slug,file,notes\r\n{id},a-2000-x,books/a.pdf,notes/a/,x\r\n",
    "too few cells": "id,slug,file,notes\r\n{id},a-2000-x,books/a.pdf\r\n",
    "a column named twice": "id,slug,file,notes,slug\r\n{id},a,books/a.pdf,notes/a/,b\r\n",
    "no notes column": "id,slug,file\r\n{id},a-2000-x,books/a.pdf\r\n",
    "a repeated id": "id,slug,file,notes\r\n{id},a,books/a.pdf,n\r\n{id},b,books/b.pdf,n\r\n",
    "empty": "",
}


@pytest.mark.parametrize("case", list(BAD_CSV))
def test_r4_the_strict_reader_refuses_what_a_lenient_reader_repairs_or_drops(tmp_path, case):
    path = tmp_path / "catalog.csv"
    path.write_bytes(BAD_CSV[case].replace("{id}", catalog.new_id()).encode("utf-8"))
    with pytest.raises(catalog.CatalogUnverified):
        catalog.verified_rows(path)
    path.write_bytes(b"\xff\xfe not UTF-8")
    with pytest.raises(catalog.CatalogUnverified):
        catalog.verified_rows(path)


def test_r4_strict_json_reading_and_the_ordinary_default(tmp_path):
    import safe_io

    path = tmp_path / "x.json"
    path.write_bytes(b'{"a": 1, "a": 2}')
    assert safe_io.peek_json(path) == ({"a": 2}, "ok")  # (ordinary: unchanged)
    assert safe_io.peek_json(path, strict=True) == (None, "damaged")
    path.write_bytes(b'{"a": {"b": 1, "b": 1}}')
    assert safe_io.peek_json(path, strict=True) == (None, "damaged")  # (at any depth)
    for constant in (b"NaN", b"Infinity", b"-Infinity"):
        path.write_bytes(b'{"a": ' + constant + b"}")
        assert safe_io.peek_json(path, strict=True) == (None, "damaged")
    path.write_bytes(b'{"a": [1, 2.5, null, "x"]}')
    assert safe_io.peek_json(path, strict=True) == ({"a": [1, 2.5, None, "x"]}, "ok")


def test_r4_exact_tombstone_changes_and_the_ordinary_default(tmp_path):
    cat = tmp_path / "catalog.csv"
    stones, bak = (
        catalog.retired_path(cat),
        catalog.retired_path(cat).with_name("retired-documents.json.bak"),
    )
    entry = {"event": "removed", "into": "", "date": "2026-01-01", "title": "T", "slug": "s",
             "file": "books/s.pdf"}  # fmt: skip
    doc = catalog.new_id()
    catalog.retire_exact(cat, doc, entry)  # (no file yet: none verified)
    assert catalog.peek_retired_strict(cat) == ({doc: entry}, "ok")
    with pytest.raises(catalog.TombstoneExists):
        catalog.retire_exact(cat, doc, entry)
    with pytest.raises(catalog.TombstoneChanged):
        catalog.unretire_exact(cat, doc, entry | {"title": "other"})
    assert catalog.unretire_exact(cat, doc, entry) == "removed"
    assert catalog.unretire_exact(cat, doc, entry) == "absent"
    # Damaged active file, a backup that would read: neither exact helper touches either
    stones.write_bytes(b'{"broken')
    bak.write_bytes(b"{}")
    for change in (lambda: catalog.retire_exact(cat, doc, entry),
                   lambda: catalog.unretire_exact(cat, doc, entry)):  # fmt: skip
        with pytest.raises(catalog.TombstoneUnverified):
            change()
        assert stones.read_bytes() == b'{"broken' and bak.read_bytes() == b"{}"
    assert not list(tmp_path.glob("*.damaged-*"))
    # The ordinary retire keeps its fallback to the backup (non-transactional callers)
    catalog.retire(cat, doc, "removed", {"title": "T", "slug": "s", "file": "books/s.pdf"})
    assert doc in catalog.peek_retired_strict(cat)[0]


def point_add_book_at(monkeypatch, root: Path) -> None:
    for name in ("BOOKS", "PAPERS", "THESES", "EXAMPLES", "NOTES"):
        monkeypatch.setattr(add_book, name, root / name.lower())
    monkeypatch.setattr(add_book, "CATALOG", root / "catalog.csv")
    monkeypatch.setattr(add_book, "ARCHIVE", root / "archive")
    monkeypatch.setattr(add_book, "LIBRARY", root)


@pytest.mark.parametrize("row_only_removal", [False, True])
def test_r4_another_spelling_of_the_library_binds_the_same_places(
    library, monkeypatch, row_only_removal
):
    """A removal started through the library's 8.3 short spelling stops after its commit
    boundary; the next start, through the long spelling, binds every candidate and finishes."""
    import ctypes

    buf = ctypes.create_unicode_buffer(1024)
    ctypes.windll.kernel32.GetShortPathNameW(str(library), buf, 1024)
    short = Path(buf.value)
    if str(short).casefold() == str(library).casefold():
        pytest.skip("this folder has no distinct 8.3 short name")
    doc = row_only(library) if row_only_removal else removable(library)[0]
    point_add_book_at(monkeypatch, short)
    real = catalog.remove_verified

    def disk_full(*a, **k):
        raise OSError("disk full (made by the test)")

    monkeypatch.setattr(catalog, "remove_verified", disk_full)
    with pytest.raises(document_removal.RemovalIncomplete):
        add_book.remove_book(doc, dry_run=False, yes=True)
    monkeypatch.setattr(catalog, "remove_verified", real)
    point_add_book_at(monkeypatch, library)
    done = add_book.recover_operations()
    assert any("finished" in line for line in done), done
    assert doc not in catalog.load(library / "catalog.csv") and ops(library) == []
    assert settled_again(library) == []
    notes_store.end_retiring(doc)


# --- Batch 1 revision 5 (Codex Round 4) ---------------------------------------------------------
#
# High 1: authoritative operation records and the published verdict map decode strictly (a key
# repeated at any depth, NaN or Infinity is damage); readable malformed remnants keep v10's
# own handling. High 2: an archived item counts as archived only at the exact target its
# durable placement evidence names, on the document's held archive leaf.


def raw_record(library) -> tuple[str, bytes]:
    name, _ = record_of(library)
    return name, (opsdir(library) / name).read_bytes()


def write_raw(library, name: str, text: str) -> bytes:
    raw = text.encode("utf-8")
    (opsdir(library) / name).write_bytes(raw)
    return raw


def _top_dup_state(text: str) -> str:  # (Codex Round 4's exact reproduction)
    return '{"state": "UNRESOLVED", ' + text[1:]


def _nested_dup(text: str) -> str:  # (the first item says MOVE_ATTEMPTED, then MOVED_VERIFIED)
    i = text.index('"items": [{') + len('"items": [{')
    return text[:i] + '"state": "MOVE_ATTEMPTED", ' + text[i:]


AMBIGUOUS_RECORDS = {
    "a repeated top-level state": _top_dup_state,
    "a repeated key in an item": _nested_dup,
    "NaN": lambda t: t[:-1] + ', "extra": NaN}',
    "Infinity": lambda t: t[:-1] + ', "extra": Infinity}',
    "-Infinity": lambda t: t[:-1] + ', "extra": -Infinity}',
}


@pytest.mark.parametrize("case", list(AMBIGUOUS_RECORDS))
def test_r5_an_ambiguous_governing_record_never_settles_a_removal(library, case):
    import json

    doc, pdf = removable(library)
    crash(library, doc, "t3:after_publish:MOVED_ALL")
    name, data = record_of(library)
    raw = write_raw(library, name, AMBIGUOUS_RECORDS[case](json.dumps(data)))
    cat_before, where = (library / "catalog.csv").read_bytes(), tree(library)
    stones = tombstone_file(library).read_bytes()
    done = add_book.recover_operations()
    assert not any("finished" in line for line in done), done
    assert any(name in line and "kept" in line and "damaged" in line for line in done), done
    assert (opsdir(library) / name).read_bytes() == raw  # the authoritative bytes, as they are
    assert (library / "catalog.csv").read_bytes() == cat_before and tree(library) == where
    assert tombstone_file(library).read_bytes() == stones and archived(library, pdf)
    assert notes_store.is_retiring(doc)
    settled_again(library)
    notes_store.end_retiring(doc)


def test_r5_admission_and_provenance_refuse_an_ambiguous_record(library):
    """The same record through P14's validator (its document, another one, the backup's
    check) and the generated-file classification: damage, never a verdict."""
    import json

    doc, pdf = removable(library)
    crash(library, doc, "t3:after_publish:MOVED_ALL")
    name, data = record_of(library)
    made = library / "archive" / "generated.bin"
    made.write_bytes(b"made by a placement")
    ident = fg.read_evidence(str(made)).identity
    entry = {"name": made.name, "identity": ident.as_record(), "path": fg.shown(ident.dos_path)}
    data["generated"] = [entry]
    write_raw(library, name, json.dumps(data))
    evidence = document_removal.CatalogEvidence(library / "catalog.csv")
    with fg.Operations(library) as o:
        assert fg.classify_generated(o, str(made)).kind == "proven"  # (valid: proven)
    # The same evidence, decided by which of two "generated" keys a parser keeps
    text = json.dumps(data)
    raw = write_raw(library, name, '{"generated": [], ' + text[1:])
    with fg.Operations(library) as o:
        assert fg.classify_generated(o, str(made)).kind == "refused"
        for scope in (doc, OTHER_ID, None):
            with fg.live_gap(o) as gap, pytest.raises(fg.NotAdmitted) as e:
                fg.check_operations(o, gap, scope, catalog=evidence)
            assert e.value.reason == "operations-damaged"  # (damage: a global veto)
    assert (opsdir(library) / name).read_bytes() == raw
    notes_store.end_retiring(doc)


MALFORMED_MAPS = {
    "a repeated verdicts key": '{"format": 1, "verdicts": {"x": 1}, "verdicts": {}}',
    "a repeated key in a verdict": None,  # (built below from a valid verdict)
    "NaN": '{"format": 1, "verdicts": {}, "extra": NaN}',
    "Infinity": '{"format": 1, "verdicts": {}, "extra": Infinity}',
}


@pytest.mark.parametrize("case", list(MALFORMED_MAPS))
def test_r5_an_ambiguous_verdict_map_authorizes_no_retirement(library, case):
    import json

    doc, pdf = removable(library)
    crash(library, doc, "t3:after_publish:CATALOG_REMOVING")
    text = MALFORMED_MAPS[case]
    if text is None:
        remnant = f".{record_of(library)[0]}.{'0' * 32}.tmp"
        verdict = {
            "vol64": "0x" + "0" * 16,
            "file_id128": "0" * 32,
            "size": 1,
            "sha256": "0" * 64,
            "verdict": "unpublished-superseded",
            "record": "r",
        }
        inner = json.dumps(verdict)
        text = json.dumps({"format": 1, "verdicts": {remnant: "@V@"}}).replace(
            '"@V@"', '{"size": -1, ' + inner[1:])  # fmt: skip
    mapfile = opsdir(library) / fg.MAP_NAME
    raw = write_raw(library, fg.MAP_NAME, text)
    with fg.Operations(library) as o:
        assert fg.read_map(o)[1] == "damaged"
    name, _ = record_of(library)
    done = add_book.recover_operations()
    assert any("no retirement in this pass" in line for line in done), done
    assert mapfile.read_bytes() == raw  # never republished over
    assert name in ops(library)  # the governing record isn't retired on that map
    with fg.Operations(library) as o, fg.live_gap(o) as gap, pytest.raises(fg.NotAdmitted) as e:
        fg.check_operations(o, gap, OTHER_ID)
    assert e.value.reason == "operations-damaged"
    notes_store.end_retiring(doc)


def test_r5_a_readable_malformed_remnant_keeps_v10s_own_reading(library):
    """Remnant content is read only for its op, as before (not by the strict authoritative
    decoder): an unparseable remnant names no op; a parseable one names the op it shows."""
    o_dir = opsdir(library)
    o_dir.mkdir(parents=True, exist_ok=True)
    rem = o_dir / f".remove-{OTHER_ID}-{'a' * 32}.json.{'b' * 32}.tmp"
    with fg.Operations(library) as o:
        for content, op in ((b"{truncated", None), (b'{"op": "x", "op": "y"}', "y"),
                            (b'{"op": "z", "n": NaN}', "z")):  # fmt: skip
            rem.write_bytes(content)
            assert fg.remnant_evidence(o, rem.name)["content_op"] == op


# High 2: the archived item's exact target, bound to its placement evidence


def _moved_pdf(library, data, to: Path) -> dict:
    """Move the archived PDF to `to` (made by the test, as Codex's probe did) and return the
    record's PDF item."""
    item = next(it for it in data["items"] if it["key"] == "pdf")
    to.parent.mkdir(parents=True, exist_ok=True)
    os.rename(item["target"], to)
    return item


def _target_outside_archive(library, data):  # (Codex Round 4's exact reproduction)
    item = _moved_pdf(library, data, library / "elsewhere" / "kept.pdf")
    item["target"] = str(library / "elsewhere" / "kept.pdf")


def _target_not_the_attempt(library, data):
    to = library / "archive" / "books" / "another-name.pdf"
    item = _moved_pdf(library, data, to)
    item["target"] = item["placement"]["last_verified"] = str(to)


def _attempt_in_the_wrong_folder(library, data):
    """Target, attempt and last verified agree, in archive/notes/ (not the PDF's books/)."""
    to = library / "archive" / "notes" / f"{SLUG}.pdf"
    item = _moved_pdf(library, data, to)
    item["target"] = item["placement"]["last_verified"] = str(to)
    item["placement"]["destination"]["attempts"][-1]["path"] = str(to)


def _destination_of_another_folder(library, data):
    to = library / "archive" / "notes" / f"{SLUG}.pdf"
    item = _moved_pdf(library, data, to)
    item["target"] = item["placement"]["last_verified"] = str(to)
    item["placement"]["destination"]["attempts"][-1]["path"] = str(to)
    item["placement"]["destination"]["parts"] = ["archive", "notes"]


def _a_name_outside_the_policy(library, data):
    to = library / "archive" / "books" / "evil.pdf"
    item = _moved_pdf(library, data, to)
    item["target"] = item["placement"]["last_verified"] = str(to)
    attempt = item["placement"]["destination"]["attempts"][-1]
    attempt["path"], attempt["name"] = str(to), "evil.pdf"


def _pdf(data) -> dict:
    return next(it for it in data["items"] if it["key"] == "pdf")


MISBOUND_TARGETS = {
    "a target outside the archive": _target_outside_archive,
    "a target that isn't the attempted name": _target_not_the_attempt,
    "an attempt in another archive folder": _attempt_in_the_wrong_folder,
    "a destination of another folder": _destination_of_another_folder,
    "a name outside the archive's name policy": _a_name_outside_the_policy,
    "no placement evidence": lambda lib, d: _pdf(d).__setitem__("placement", {}),
    "a target with no attempt": lambda lib, d: _pdf(d)["placement"]["destination"].__setitem__(
        "attempts", []),
    "a target not yet verified": lambda lib, d: _pdf(d)["placement"].__setitem__(
        "state", "FORWARD_ATTEMPTED"),
    "a last verified place elsewhere": lambda lib, d: _pdf(d)["placement"].__setitem__(
        "last_verified", str(lib / "books" / "x.pdf")),
    "a placement of another object": lambda lib, d: _pdf(d)["placement"]["source"].__setitem__(
        "location", str(lib / "books" / "someone-else.pdf")),
}  # fmt: skip


@pytest.mark.parametrize(
    "point", ["t3:after_publish:MOVED_ALL", "t3:after_publish:CATALOG_REMOVING"]
)
@pytest.mark.parametrize("case", list(MISBOUND_TARGETS))
def test_r5_a_misbound_archive_target_never_counts_as_archived(library, point, case):
    import json

    doc, pdf = removable(library)
    crash(library, doc, point)
    name, data = record_of(library)
    MISBOUND_TARGETS[case](library, data)
    raw = write_raw(library, name, json.dumps(data))
    cat_before, where = (library / "catalog.csv").read_bytes(), tree(library)
    stones = tombstone_file(library).read_bytes()
    done = add_book.recover_operations()
    assert not any("finished" in line for line in done), done
    assert any(name in line and "kept" in line for line in done), done
    assert (opsdir(library) / name).read_bytes() == raw  # kept as it is
    assert (library / "catalog.csv").read_bytes() == cat_before
    assert tree(library) == where and tombstone_file(library).read_bytes() == stones
    settled_again(library)
    notes_store.end_retiring(doc)


def test_r5_a_misbound_target_during_the_moves_isnt_rolled_back_from(library):
    """Rollback reads the same evidence: a moved item at a target its placement doesn't name
    isn't moved back from there."""
    import json

    doc, pdf = removable(library)
    crash(library, doc, "t3:after_move")  # (the PDF moved; MOVING: recovery rolls back)
    name, data = record_of(library)
    _target_outside_archive(library, data)
    raw = write_raw(library, name, json.dumps(data))
    where = tree(library)
    done = add_book.recover_operations()
    assert not any("finished" in line for line in done), done
    assert (opsdir(library) / name).read_bytes() == raw and tree(library) == where
    assert (library / "elsewhere" / "kept.pdf").exists() and not pdf.exists()
    settled_again(library)
    notes_store.end_retiring(doc)


def test_r5_a_collision_suffixed_archive_target_settles_forward(library):
    doc, pdf = removable(library)
    taken = library / "archive" / "books" / pdf.name
    taken.parent.mkdir(parents=True)
    taken.write_bytes(b"an earlier removal's PDF")
    crash(library, doc, "t3:after_publish:CATALOG_REMOVING")
    _, data = record_of(library)
    target = Path(_pdf(data)["target"])
    assert target.name == f"{pdf.stem}-removed-{date.today().isoformat()}.pdf"
    done = add_book.recover_operations()
    assert any("finished" in line for line in done), done
    assert doc not in catalog.load(library / "catalog.csv") and ops(library) == []
    assert target.exists() and taken.read_bytes() == b"an earlier removal's PDF"
    assert settled_again(library) == []
    notes_store.end_retiring(doc)


def test_r5_terminal_admission_needs_the_bound_archive_target(library):
    """removal_settled (P14's and the backup's terminal check) on a COMMITTED record: settled
    with its bound evidence; never with a misbound target, even with the identity there."""
    import copy

    doc, pdf = removable(library)
    crash(library, doc, "t3:after_catalog_remove")  # (row gone, still CATALOG_REMOVING)
    _, data = record_of(library)
    data["state"] = "COMMITTED"
    data["overall"].append("COMMITTED")
    evidence = document_removal.CatalogEvidence(library / "catalog.csv")
    with fg.Operations(library) as o:
        assert fg.removal_settled(data, evidence, o.root) is True
        bad = copy.deepcopy(data)
        _target_outside_archive(library, bad)
        assert fg.removal_settled(bad, evidence, o.root) is False
        assert fg.removal_settled(bad, evidence) is False  # (without the root too)
    notes_store.end_retiring(doc)


# --- Batch 1 revision 6 (Codex Round 5) ---------------------------------------------------------
#
# Terminal admission (removal_settled, check_operations) settles a COMMITTED removal only from
# the same held-object evidence recovery uses: each archived object held open (P5) through the
# decision, its recorded identity, its final path at the bound target, and exactly one link.


def committed(library, row_only_removal=False) -> tuple[str, Path | None, str, dict]:
    """A real removal killed right after COMMITTED was published (its record retained)."""
    if row_only_removal:
        doc, pdf = row_only(library), None
    else:
        doc, pdf = removable(library)
    crash(library, doc, "t3:after_publish:COMMITTED")
    name, data = record_of(library)
    assert data["state"] == "COMMITTED"
    return doc, pdf, name, data


def admitted(library, scope, evidence) -> str:
    with fg.Operations(library) as o, fg.live_gap(o) as gap:
        try:
            fg.check_operations(o, gap, scope, catalog=evidence)
        except fg.NotAdmitted as e:
            return e.reason
    return "admitted"


def test_r6_a_second_link_to_an_archived_object_is_never_settled(library):
    """Codex Round 5's exact reproduction: a hard link from the archived PDF back to its old
    name; terminal admission and recovery agree: not settled, nothing changed."""
    doc, pdf, name, data = committed(library)
    archived_pdf = Path(next(it for it in data["items"] if it["key"] == "pdf")["target"])
    os.link(archived_pdf, pdf)  # (two names, one object)
    evidence = document_removal.CatalogEvidence(library / "catalog.csv")
    with fg.Operations(library) as o:
        assert fg.removal_settled(data, evidence, o.root) is False
    assert fg.removal_settled(data, evidence) is False
    assert admitted(library, None, evidence) == "unresolved"  # (the backup's check)
    assert admitted(library, doc, evidence) == "unresolved"  # (its own PDF)
    cat, stones = (library / "catalog.csv").read_bytes(), tombstone_file(library).read_bytes()
    content = archived_pdf.read_bytes()
    done = add_book.recover_operations()
    assert not any("finished" in line for line in done), done
    assert ops(library) == [name] and (library / "catalog.csv").read_bytes() == cat
    assert tombstone_file(library).read_bytes() == stones
    # Recovery's approved way of keeping it: only the state label changes (UNRESOLVED, from
    # COMMITTED); every piece of evidence in the record is exactly as it was
    after = record_of(library)[1]
    labels = ("state", "previous_state", "overall", "history")
    assert after["state"] == "UNRESOLVED" and after["previous_state"] == "COMMITTED"
    assert {k: v for k, v in after.items() if k not in labels} == {
        k: v for k, v in data.items() if k not in labels}  # fmt: skip
    assert archived_pdf.read_bytes() == content and pdf.read_bytes() == content
    assert os.stat(archived_pdf).st_nlink == 2  # both names kept, nothing moved or deleted
    assert admitted(library, None, evidence) == "unresolved"
    settled_again(library)  # (every later pass: byte for byte)
    notes_store.end_retiring(doc)


@pytest.mark.parametrize("row_only_removal", [False, True])
def test_r6_a_valid_retained_committed_record_is_settled(library, row_only_removal):
    doc, pdf, name, data = committed(library, row_only_removal)
    evidence = document_removal.CatalogEvidence(library / "catalog.csv")
    with fg.Operations(library) as o:
        assert fg.removal_settled(data, evidence, o.root) is True
    assert admitted(library, None, evidence) == "admitted"
    done = add_book.recover_operations()
    assert any("finished" in line for line in done), done
    assert ops(library) == [] and settled_again(library) == []
    notes_store.end_retiring(doc)


def test_r6_terminal_admission_holds_each_object_through_the_decision(library, monkeypatch):
    """While removal_settled decides, every archived object stays held (it can't be renamed);
    afterwards nothing stays open, on success, refusal or an exception."""
    doc, pdf, name, data = committed(library)
    target = Path(next(it for it in data["items"] if it["key"] == "pdf")["target"])
    evidence = document_removal.CatalogEvidence(library / "catalog.csv")
    seen = []
    real = evidence.has

    def during(doc_id):  # (inside the decision: the held PDF can't be renamed)
        try:
            os.rename(target, target.with_name("moved-meanwhile.pdf"))
            seen.append("renamed")
        except PermissionError:
            seen.append("held")
        return real(doc_id)

    monkeypatch.setattr(evidence, "has", during)
    assert fg.removal_settled(data, evidence) is True and seen == ["held"]

    def broken(doc_id):
        raise OSError("made by the test")

    monkeypatch.setattr(evidence, "has", broken)
    assert fg.removal_settled(data, evidence) is False
    os.rename(target, target.with_name("free.pdf"))  # (released after both outcomes)
    os.rename(target.with_name("free.pdf"), target)
    monkeypatch.setattr(evidence, "has", real)
    nobody = {"vol64": "0x" + "0" * 16, "file_id128": "0" * 32}
    items = [dict(it, identity=nobody) if it["key"] == "pdf" else it for it in data["items"]]
    data_bad = dict(data, items=items)
    assert fg.removal_settled(data_bad, evidence) is False
    os.rename(target, target.with_name("free.pdf"))  # (released after a refusal too)
    os.rename(target.with_name("free.pdf"), target)
    notes_store.end_retiring(doc)
