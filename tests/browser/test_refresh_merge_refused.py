"""B46 Phase 1 batch 1: ⟳ Refresh on the library page merges an identical copy, but its removal
(B46 T3) is refused because archive/books is a junction to another place. The page tells the
user that both entries were kept; both stay in the library; nothing is moved or written
outside. A real server, a real browser, a synthetic library only."""

import _winapi
import json

from catalog import load
from playwright.sync_api import expect


def test_a_refused_merge_removal_is_reported_and_both_entries_stay(
    library, server_factory, page, tmp_path
):
    kept = library.add_book("doe-2020-optics-test", "Optics test")
    dropped = library.add_book("doe-2020-optics-test-copy", "Optics test (copy)")
    library.add_notes(kept, ["Basics"], {"ch01-basics.md": b"# Basics\n\nKept notes.\n"})
    library.add_notes(dropped, ["Basics"], {})  # (no work in the copy: Refresh merges it)
    assert library.pdf(kept).read_bytes() == library.pdf(dropped).read_bytes()
    (library.root / ".cache").mkdir(exist_ok=True)
    (library.root / ".cache" / "subjects_tried.json").write_text(
        json.dumps([kept, dropped]), encoding="utf-8"
    )  # (Refresh asks nothing online)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "sentinel.txt").write_bytes(b"untouched")
    (library.root / "archive").mkdir(exist_ok=True)
    _winapi.CreateJunction(str(outside), str(library.root / "archive" / "books"))
    server = server_factory()
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(server.base + "/")
    page.wait_for_load_state("load")
    page.locator("#refreshLibrary").click()
    # (nothing new to add: the toast says a repeat needs checking; its line is in History)
    expect(page.locator("#toast")).to_contain_text("repeat(s) to check, see History",
                                                   timeout=30_000)  # fmt: skip
    page.reload()
    page.wait_for_load_state("load")
    jobs = page.locator("#jobs")
    expect(jobs).to_contain_text("1 problem", timeout=30_000)
    page.locator("[data-history]").click()
    expect(jobs).to_contain_text("both entries were kept")
    expect(jobs).to_contain_text("couldn't be merged away")
    assert set(load(library.catalog)) == {kept, dropped}  # both entries stay
    assert library.pdf(dropped).exists() and library.pdf(kept).exists()
    assert sorted(p.name for p in outside.iterdir()) == ["sentinel.txt"]
    assert (outside / "sentinel.txt").read_bytes() == b"untouched"
    assert not errors, errors
