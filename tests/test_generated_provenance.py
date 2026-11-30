"""B46 Phase 0: positive provenance of generated names (fsguard.classify_generated) through a
synthetic backup inventory with exact zip manifests: BK1-BK8. The production backup
(folder_backup.your_files) is not migrated in Phase 0; these are foundation tests."""

import ctypes
import os
import threading
import zipfile

import fsguard as fg
import pytest
import safe_move as sm
import synthetic_txn as st
from fsguard_support import make_library

pytestmark = pytest.mark.skipif(os.name != "nt", reason="B46 is Windows NTFS only")
OP = "0123456789abcdef0123456789abcdef"
NOTE = "notes/doe-2001-test/ch01-intro.md"
BASE = ["books/doe-2001-test.pdf", "examples/doe-2001-test/ch01_check.py",
        "notes/doe-2001-test/README.md", NOTE]  # fmt: skip


@pytest.fixture
def lib(tmp_path):
    lib = make_library(tmp_path)
    with fg.Operations(lib):
        pass
    yield lib
    st.HOOKS.clear()
    fg.HOOKS.clear()  # (an injection that never fired must not leak into the next test)


def backup(lib, tmp_path, name="b.zip") -> tuple[st.BackupSummary, dict]:
    summary = st.synthetic_backup(lib, tmp_path / name)
    with zipfile.ZipFile(tmp_path / name) as z:
        return summary, {n: z.read(n) for n in z.namelist()}


def hidden(path):
    assert ctypes.windll.kernel32.SetFileAttributesW(str(path), 0x2)


def test_bk1_user_file_with_a_guard_name_is_backed_up(lib, tmp_path):
    f = lib / "notes" / f".myLibrary-guard-{OP}-1"
    f.write_bytes(b"")
    hidden(f)
    summary, z = backup(lib, tmp_path)
    assert summary.manifest == sorted(BASE + [f"notes/.myLibrary-guard-{OP}-1"])
    assert z[f"notes/.myLibrary-guard-{OP}-1"] == b"" and summary.excluded_proven == 0


def claiming_record(lib, f, ident) -> dict:
    """A complete, valid place- record whose generated list claims `f` with `ident`."""
    op = fg.new_op()
    return {
        "format": 1, "op": op, "kind": "place", "state": "GUARD_BOUND",
        "source": {"identity": fg.read_evidence(str(lib / NOTE)).identity.as_record(),
                   "kind": "file", "name": "ch01-intro.md", "parts": ["notes", "doe-2001-test"],
                   "location": str(lib / NOTE)},
        "destination": {"parts": ["archive", "notes"], "planned_dirs": [], "guards": [1],
                        "attempts": []},
        "last_verified": str(lib / NOTE), "escapes": [], "compensation": None,
        "generated": [{"name": f.name, "path": str(f), "identity": ident, "state": "bound"}],
    }  # fmt: skip


def test_bk2_incorrect_claims_prove_nothing(lib, tmp_path):
    f = lib / "notes" / f".myLibrary-guard-{OP}-1"
    f.write_bytes(b"")
    other = fg.read_evidence(str(lib / NOTE)).identity
    with fg.Operations(lib) as ops:
        for ident in (other.as_record(), None):
            data = claiming_record(lib, f, ident)
            assert fg.validate_record(f"place-{data['op']}.json", data, "ok") == ""
            fg.durable_record(ops, f"place-{data['op']}.json", data)
    summary, z = backup(lib, tmp_path)
    assert f"notes/{f.name}" in summary.manifest and summary.excluded_proven == 0


def test_bk3_unclaimed_candidate_vanishing_triggers_reinventory(lib, tmp_path):
    f = lib / "notes" / f".myLibrary-tmp-{OP}-1.tmp"
    f.write_bytes(b"x")

    def remove(folder, names):
        if folder == lib / "notes" and f.exists():
            os.remove(f)

    st.HOOKS["backup:after_list"] = remove
    summary, z = backup(lib, tmp_path)
    assert summary.manifest == sorted(BASE)
    assert summary.reinventories == [f"notes/{f.name}"]


def test_bk3b_folder_changing_on_every_listing_refuses(lib, tmp_path):
    f = lib / "notes" / f".myLibrary-tmp-{OP}-1.tmp"
    f.write_bytes(b"x")
    n = {"i": 0}

    def churn():
        n["i"] += 1
        (lib / "notes" / f"new-{n['i']}.md").write_bytes(b"n")

    def vanish_and_churn(folder, names):
        if folder == lib / "notes" and f.exists():
            os.remove(f)
            churn()  # (so the next listing already differs)

    st.HOOKS["backup:after_list"] = vanish_and_churn
    st.HOOKS["backup:reinventory"] = lambda folder, fresh: churn()
    with pytest.raises(st.BackupRefused) as e:
        backup(lib, tmp_path)
    assert "files changed while backing up" in str(e.value)
    assert not (tmp_path / "b.zip").exists()  # nothing published


def test_bk4_directory_with_a_generated_name_is_descended(lib, tmp_path):
    d = lib / "notes" / f".myLibrary-guard-{OP}-2"
    d.mkdir()
    (d / "mine.md").write_bytes(b"user text")
    summary, z = backup(lib, tmp_path)
    assert z[f"notes/{d.name}/mine.md"] == b"user text"


class PausedPlacement:
    """A real placement in another thread, started from the backup's hook after its operations
    check (an unscoped placement owns LIVE_GAP, so it can't be inside the backup's admission
    check; it can be live during the inventory, which runs without the gap) and paused at
    `point` until released."""

    def __init__(self, lib, point: str, *, refuse: bool = False):
        (lib / "archive" / "notes" / "doe-2001-test").mkdir(parents=True)
        (lib / "archive" / "notes" / "doe-2001-test" / "neighbour.md").write_bytes(b"nb")
        self.lib, self.point, self.refuse = lib, point, refuse
        self.paused, self.go, self.out, self.t = threading.Event(), threading.Event(), {}, None

    def start(self, **_):
        def wait(**ctx):
            self.paused.set()
            self.go.wait(30)

        fg.HOOKS[self.point] = wait

        def precheck(src, target):
            if self.refuse:
                raise RuntimeError("refused on purpose")

        self.t = threading.Thread(target=lambda: self.out.update(res=sm.archive_move(
            self.lib / NOTE, ["notes", "doe-2001-test"], library=self.lib,
            precheck=precheck)))  # fmt: skip
        self.t.start()
        assert self.paused.wait(30)

    def release(self):
        self.go.set()
        if self.t is not None:
            self.t.join(30)
        fg.HOOKS.pop(self.point, None)


def guard_files(lib) -> list:
    return list((lib / "archive").rglob(".myLibrary-guard-*"))


def test_bk6_proven_live_guard_is_excluded_and_counted(lib, tmp_path):
    p = PausedPlacement(lib, "_after_guard")
    st.HOOKS["backup:after_check"] = p.start
    try:
        summary, z = backup(lib, tmp_path)
        live = guard_files(lib)
    finally:
        p.release()
    assert len(live) == 1  # the guard was live during the inventory
    assert summary.excluded_proven == 1
    assert summary.manifest == sorted(BASE + ["archive/notes/doe-2001-test/neighbour.md"])
    assert len(z) == len(BASE) + 1
    assert p.out["res"].outcome == "moved"


def test_bk5_proven_guard_vanishing_during_enumeration(lib, tmp_path):
    p = PausedPlacement(lib, "_after_guard", refuse=True)

    def release_placement(folder, names):
        if (folder.name == "doe-2001-test" and folder.parent.name == "notes"
                and folder.parent.parent.name == "archive" and not p.go.is_set()):  # fmt: skip
            assert any(n.startswith(".myLibrary-guard-") for n in names)
            p.release()  # the placement is refused: its guard is closed (removed)

    st.HOOKS["backup:after_check"] = p.start
    st.HOOKS["backup:after_list"] = release_placement
    try:
        summary, z = backup(lib, tmp_path)
    finally:
        p.release()
    assert p.out["res"].reason == "precheck" and guard_files(lib) == []
    assert summary.reinventories and summary.excluded_proven == 0
    assert summary.manifest == sorted(BASE + ["archive/notes/doe-2001-test/neighbour.md"])


def test_bk7_unproven_live_guard_is_backed_up_never_skipped(lib, tmp_path):
    p = PausedPlacement(lib, "_guard_created")
    seen = {}
    st.HOOKS["backup:after_check"] = lambda **c: (p.start(), seen.update(g=guard_files(lib)))
    try:
        summary, z = backup(lib, tmp_path)
    finally:
        p.release()
    (g,) = seen["g"]
    rel = g.relative_to(lib).as_posix()
    assert z[rel] == b"" and summary.excluded_proven == 0  # a zero-byte file, never omitted


def test_bk8_names_that_only_share_the_prefix(lib, tmp_path):
    for name in (".myLibrary-guard-notes.md", ".myLibrary-tmp-x.tmp",
                 f".myLibrary-guard-{OP}-1234"):  # fmt: skip
        (lib / "notes" / name).write_bytes(b"mine")
    summary, z = backup(lib, tmp_path)
    for name in (
        ".myLibrary-guard-notes.md",
        ".myLibrary-tmp-x.tmp",
        f".myLibrary-guard-{OP}-1234",
    ):
        assert z[f"notes/{name}"] == b"mine"
