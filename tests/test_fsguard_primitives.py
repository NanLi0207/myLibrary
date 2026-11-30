"""B46 Phase 0: the shared primitives on real Windows NTFS (contract v10, P1-P12), plus the
injected platform answers (M15, M17). Every test uses its own temporary folder."""

import os
import shutil
import threading
from pathlib import Path

import fsguard as fg
import platform_services as ps
import pytest
import safe_move as sm
from fsguard_support import (
    Exclusive,
    convert_to_junction,
    junction,
    make_library,
    ops_dir,
    require_second_volume,  # fmt: skip
)

pytestmark = pytest.mark.skipif(os.name != "nt", reason="B46 is Windows NTFS only")


# --- P1 (N1) ------------------------------------------------------------------------------------


def test_n1_p1_binds_this_volume_as_local_ntfs(tmp_path):
    bound = ps.bind_local_ntfs(tmp_path)
    assert bound.filesystem == "NTFS"
    assert bound.guid_root.startswith("\\\\?\\Volume{")
    assert bound.vol64 == os.stat(tmp_path).st_dev
    assert fg.same_path(bound.root_dos_path, str(tmp_path.resolve()))


class _FakeApi:
    """P1's answers, injected one by one (M15)."""

    def __init__(self, real, **override):
        self.real, self.override = real, override

    def __getattr__(self, name):
        if name in self.override:
            value = self.override[name]
            return value if callable(value) else (lambda *a, **k: value)
        return getattr(self.real, name)


@pytest.mark.parametrize(
    "override, reason",
    [
        ({"volume_info": ("ReFS", 1)}, "unsupported-volume"),
        ({"volume_info": ("FAT32", 1)}, "unsupported-volume"),
        ({"volume_info": ("exFAT", 1)}, "unsupported-volume"),
        ({"drive_type": 4}, "unsupported-volume"),  # remote
        ({"remote_protocol_info": None}, "unsupported-volume"),  # a network answer
        ({"final_path": lambda h, f: "C:\\no-guid"}, "identity-unverifiable"),
    ],
)
def test_m15_p1_refuses_unsupported_or_unverifiable(tmp_path, override, reason):
    api = _FakeApi(ps.WIN, **override)
    with pytest.raises(ps.VolumeRefused) as e:
        ps.bind_local_ntfs(tmp_path, api=api)
    assert e.value.reason == reason


def test_p1_refuses_a_reparse_root_and_non_windows(tmp_path):
    (tmp_path / "t").mkdir()
    junction(tmp_path / "j", tmp_path / "t")
    with pytest.raises(ps.VolumeRefused) as e:
        ps.bind_local_ntfs(tmp_path / "j")
    assert e.value.reason == "unsafe-archive"
    with pytest.raises(ps.VolumeRefused) as e:
        ps.bind_local_ntfs(tmp_path, platform="linux")
    assert e.value.reason == "unsupported-volume"


def test_p1_volume_mapping_change_is_refused(tmp_path):
    calls = {"n": 0}
    real = ps.WIN.file_id_info

    def changing(h):
        calls["n"] += 1
        vol, fid = real(h)
        return (vol, bytes(16 - 1) + b"\x01") if calls["n"] >= 3 else (vol, fid)

    with pytest.raises(ps.VolumeRefused) as e:
        ps.bind_local_ntfs(tmp_path, api=_FakeApi(ps.WIN, file_id_info=changing))
    assert e.value.reason == "identity-unverifiable"


# --- P2, P3, P4a --------------------------------------------------------------------------------


def test_p2_identity_and_p3_held_dir(tmp_path):
    lib = make_library(tmp_path)
    held = fg.HeldDir(str(lib / "notes"))
    try:
        assert held.identity.is_dir and not held.identity.reparse
        assert held.identity.vol64 == os.stat(lib).st_dev
        assert held.identity.file_id[:8] == os.stat(lib / "notes").st_ino.to_bytes(16, "little")[:8]
        with pytest.raises(PermissionError):
            os.rename(lib / "notes", lib / "notes2")  # held: no DELETE sharing (32)
        held.revalidate()
    finally:
        held.close()
    os.rename(lib / "notes", lib / "notes2")  # released


def test_p3_refuses_a_junction_unless_followed(tmp_path):
    (tmp_path / "t").mkdir()
    junction(tmp_path / "j", tmp_path / "t")
    with pytest.raises(fg.FsRefused) as e:
        fg.HeldDir(str(tmp_path / "j"))
    assert e.value.reason == "unsafe-destination"
    followed = fg.HeldDir(str(tmp_path / "j"), follow=True)
    assert fg.same_path(followed.final, str(tmp_path / "t"))
    followed.close()


def test_p4a_preflight_is_read_only_and_finds_missing(tmp_path):
    lib = make_library(tmp_path)
    root = fg.HeldDir(str(lib), follow=True)
    before = sorted(os.listdir(lib))
    plan = fg.preflight_chain(root, ["archive", "notes", "doe-2001-test"])
    assert plan.missing == ["archive", "notes", "doe-2001-test"]
    assert len(plan.held) == 1 and plan.leaf is None
    plan.close()
    assert sorted(os.listdir(lib)) == before  # created nothing
    (lib / "archive" / "notes").mkdir(parents=True)
    plan = fg.preflight_chain(root, ["archive", "notes", "doe-2001-test"])
    assert plan.missing == ["doe-2001-test"] and len(plan.held) == 3
    plan.close()
    root.close()


@pytest.mark.parametrize("part", ["", ".", "..", "a/b", "a\\b", "c:", "x.", "x "])
def test_p4a_refuses_invalid_components(tmp_path, part):
    root = fg.HeldDir(str(tmp_path), follow=True)
    with pytest.raises(fg.FsRefused):
        fg.preflight_chain(root, ["archive", part])
    root.close()


def test_p4a_refuses_a_nested_junction_and_a_file_component(tmp_path):
    lib = make_library(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (lib / "archive").mkdir()
    junction(lib / "archive" / "notes", outside)
    root = fg.HeldDir(str(lib), follow=True)
    with pytest.raises(fg.FsRefused) as e:
        fg.preflight_chain(root, ["archive", "notes", "x"])
    assert e.value.reason == "unsafe-destination"
    (lib / "archive" / "books").write_bytes(b"not a folder")
    with pytest.raises(fg.FsRefused):
        fg.preflight_chain(root, ["archive", "books"])
    root.close()
    assert list(outside.iterdir()) == []


# --- P5, P6, P7 (N2) ------------------------------------------------------------------------------


def _leaf(path: Path) -> fg.HeldDir:
    path.mkdir(parents=True, exist_ok=True)
    return fg.HeldDir(str(path))


def test_n2_p5_p6_p7_move_a_file_by_its_handle(tmp_path):
    lib = make_library(tmp_path)
    pdf = lib / "books" / "doe-2001-test.pdf"
    data = pdf.read_bytes()
    src = fg.open_source(str(pdf), "file")
    dest = _leaf(lib / "archive" / "books")
    try:
        with pytest.raises(PermissionError):
            os.rename(pdf, lib / "books" / "other.pdf")  # others can't rename (32)
        with pytest.raises(PermissionError):
            open(pdf, "ab")  # nor write
        assert src.read_all() == data and len(src.sha256) == 64
        fg.rename_by_handle(src, dest, "doe-2001-test.pdf")
        landed = fg.verify_landed(src, dest, "doe-2001-test.pdf")
        assert landed.same(src.identity)
    finally:
        src.close()
        dest.close()
    assert not pdf.exists()
    assert (lib / "archive" / "books" / "doe-2001-test.pdf").read_bytes() == data


def test_n2_p6_moves_a_non_empty_folder_and_refuses_with_an_open_child(tmp_path):
    lib = make_library(tmp_path)
    notes = lib / "notes" / "doe-2001-test"
    dest = _leaf(lib / "archive" / "notes")
    child = open(notes / "README.md", "rb")  # a child file open elsewhere
    src = fg.open_source(str(notes), "dir")
    try:
        with pytest.raises(fg.FsRefused) as e:
            fg.rename_by_handle(src, dest, "doe-2001-test")
        assert e.value.reason == "busy"  # definite (5)
        assert notes.is_dir()
        child.close()
        fg.rename_by_handle(src, dest, "doe-2001-test")
        fg.verify_landed(src, dest, "doe-2001-test")
    finally:
        child.close()
        src.close()
        dest.close()
    assert sorted(os.listdir(lib / "archive" / "notes" / "doe-2001-test")) == [
        "README.md", "ch01-intro.md"]  # fmt: skip


def test_p6_no_clobber_on_an_existing_name(tmp_path):
    lib = make_library(tmp_path)
    dest = _leaf(lib / "archive" / "books")
    (lib / "archive" / "books" / "taken.pdf").write_bytes(b"theirs")
    src = fg.open_source(str(lib / "books" / "doe-2001-test.pdf"), "file")
    try:
        with pytest.raises(fg.FsRefused) as e:
            fg.rename_by_handle(src, dest, "taken.pdf")
        assert e.value.reason == "exists"
    finally:
        src.close()
        dest.close()
    assert (lib / "archive" / "books" / "taken.pdf").read_bytes() == b"theirs"


@pytest.mark.parametrize("code, kind", [(17, "cross-volume"), (32, "busy"), (5, "busy"),
                                        (183, "exists"), (80, "exists"), (1, None)])  # fmt: skip
def test_m17_p6_error_mapping(tmp_path, monkeypatch, code, kind):
    lib = make_library(tmp_path)
    dest = _leaf(lib / "archive" / "books")
    src = fg.open_source(str(lib / "books" / "doe-2001-test.pdf"), "file")

    def fail(handle, target):
        raise ps.NativeError("FileRenameInfo", code)

    monkeypatch.setattr(ps.WIN, "set_rename", fail)
    try:
        if kind is None:
            with pytest.raises(fg.FsUncertain):
                fg.rename_by_handle(src, dest, "x.pdf")
        else:
            with pytest.raises(fg.FsRefused) as e:
                fg.rename_by_handle(src, dest, "x.pdf")
            assert e.value.reason == kind
    finally:
        src.close()
        dest.close()


def test_p5_refuses_a_leaf_junction_and_a_busy_source(tmp_path):
    lib = make_library(tmp_path)
    target = tmp_path / "t"
    target.mkdir()
    junction(lib / "notes" / "linked", target)
    with pytest.raises(fg.SourceRedirected):
        fg.open_source(str(lib / "notes" / "linked"), "dir")
    pdf = lib / "books" / "doe-2001-test.pdf"
    writer = open(pdf, "r+b")
    try:
        with pytest.raises(fg.FsRefused) as e:
            fg.open_source(str(pdf), "file")
        assert e.value.reason == "busy"
    finally:
        writer.close()


def test_p7_reports_an_escape_read_through_the_handle(tmp_path):
    lib = make_library(tmp_path)
    dest = _leaf(lib / "archive" / "books")
    other = _leaf(lib / "archive" / "other")
    src = fg.open_source(str(lib / "books" / "doe-2001-test.pdf"), "file")
    try:
        fg.rename_by_handle(src, other, "doe-2001-test.pdf")
        with pytest.raises(fg.Escaped) as e:
            fg.verify_landed(src, dest, "doe-2001-test.pdf")
        assert fg.same_path(e.value.observed, str(lib / "archive" / "other" / "doe-2001-test.pdf"))
    finally:
        src.close()
        dest.close()
        other.close()


# --- P9 (N2: 145 while held, removal at close) ----------------------------------------------------


def _rec(ops, n=1):
    op = fg.new_op()
    rec = fg.RecordCtl(ops, f"place-{op}.json", {"format": 1, "op": op, "kind": "place",
                                                  "state": "INTENT"})  # fmt: skip
    rec.plan_generated(fg.guard_name(op, i) for i in range(1, n + 1))
    rec.publish()
    return rec


def test_n2_p9_guard_blocks_junction_conversion_and_goes_at_close(tmp_path):
    lib = make_library(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    leaf = _leaf(lib / "archive" / "notes")
    with fg.Operations(lib) as ops:
        rec = _rec(ops)
        effects = []
        guard = fg.DestGuard(leaf, rec, 1, effects)
        path = lib / "archive" / "notes" / guard.name
        assert path.exists()
        assert convert_to_junction(lib / "archive" / "notes", outside) == 145
        with pytest.raises(PermissionError):
            os.remove(path)  # others can't delete it (32)
        assert rec.generated_entry(guard.name)["identity"] == fg.read_evidence(
            str(path)).identity.as_record()  # fmt: skip
        assert ops.read(rec.name)[0]["state"] == "GUARD_BOUND"
        states = guard.release()
        assert states == {"requested": True, "pending_confirmed": True, "closed": True,
                          "removal": "verified"}  # fmt: skip
        assert not path.exists()
    leaf.close()
    assert list(outside.iterdir()) == []


def test_p9_without_a_guard_the_empty_held_folder_can_be_converted(tmp_path):
    """The control (probe #5/#7): why the guard exists."""
    outside = tmp_path / "outside"
    outside.mkdir()
    leaf = _leaf(tmp_path / "leaf")
    try:
        assert convert_to_junction(tmp_path / "leaf", outside) == 0
    finally:
        leaf.close()


def test_p9_refuses_an_unlisted_guard_name(tmp_path):
    lib = make_library(tmp_path)
    leaf = _leaf(lib / "archive")
    with fg.Operations(lib) as ops:
        rec = _rec(ops, n=1)
        with pytest.raises(RuntimeError):
            fg.DestGuard(leaf, rec, 2, [])
    leaf.close()


# --- P10, P12 -------------------------------------------------------------------------------------


def test_p10_reads_without_taking_access_and_can_be_refused(tmp_path):
    f = tmp_path / "f.bin"
    f.write_bytes(b"abc")
    writer = open(f, "r+b")  # a writer elsewhere doesn't stop P10
    try:
        ev = fg.read_evidence(str(f), keep_data=True)
        assert ev.data == b"abc" and ev.size == 3
    finally:
        writer.close()
    held = Exclusive(f)
    try:
        with pytest.raises(ps.NativeError) as e:
            fg.read_evidence(str(f))
        assert e.value.code == 32
    finally:
        held.close()


def test_p12_stable_open_refuses_writers_and_blocks_new_ones(tmp_path):
    f = tmp_path / "doc.pdf"
    f.write_bytes(b"%PDF data")
    writer = open(f, "r+b")
    with pytest.raises(ps.NativeError) as e:
        with fg.stable_open(str(f)):
            pass
    assert e.value.code == 32
    writer.close()
    with fg.stable_open(str(f)) as s:
        assert s.read_all() == b"%PDF data"
        with pytest.raises(PermissionError):
            open(f, "r+b")  # no new writer while held
        assert open(f, "rb").read() == b"%PDF data"  # readers can


def test_p12_detects_a_change_of_identity_through_the_same_handle(tmp_path, monkeypatch):
    f = tmp_path / "doc.pdf"
    f.write_bytes(b"x")
    real = fg.identity
    calls = {"n": 0}

    def later_bigger(h):
        calls["n"] += 1
        ident = real(h)
        if calls["n"] == 2:
            from dataclasses import replace

            return replace(ident, size=ident.size + 1)
        return ident

    monkeypatch.setattr(fg, "identity", later_bigger)
    with pytest.raises(fg.ChangedWhileReading):
        with fg.stable_open(str(f)):
            pass


# --- real cross-volume refusal -------------------------------------------------------------------


def test_real_cross_volume_handle_rename_is_refused(tmp_path):
    """Mandatory in CI (MYLIBRARY_REQUIRE_CROSS_VOLUME=1, a disposable VHDX): the native
    answer to a handle rename onto another verified NTFS volume."""
    other = require_second_volume(tmp_path)
    try:
        f = tmp_path / "f.bin"
        f.write_bytes(b"x")
        src = fg.open_source(str(f), "file")
        dest = fg.HeldDir(str(other))
        try:
            assert dest.identity.vol64 != src.identity.vol64
            with pytest.raises(fg.FsRefused) as e:
                fg.rename_by_handle(src, dest, "f.bin")
            assert e.value.reason == "cross-volume"
        finally:
            src.close()
            dest.close()
        assert f.read_bytes() == b"x" and list(other.iterdir()) == []
    finally:
        shutil.rmtree(other)


def test_real_cross_volume_placement_refused_before_any_destination_effect(tmp_path):
    """The Phase 0 entry point: a top-level alias (notes/) on another volume; archiving one of
    its notes is refused as cross-volume before INTENT, any folder, guard or rename."""
    other = require_second_volume(tmp_path)
    try:
        lib = make_library(tmp_path)
        shutil.move(lib / "notes", other / "notes")
        junction(lib / "notes", other / "notes")
        before = sorted(p.relative_to(lib).as_posix() for p in lib.rglob("*"))
        note = other / "notes" / "doe-2001-test" / "ch01-intro.md"
        res = sm.archive_move(lib / "notes" / "doe-2001-test" / "ch01-intro.md",
                              ["notes", "doe-2001-test"], library=lib)  # fmt: skip
        assert res.outcome == "refused" and res.reason == "cross-volume"
        assert "different drive" in res.detail and res.effects == []
        assert not (lib / "archive").exists()
        ops = ops_dir(lib)
        assert [n for n in os.listdir(ops) if not n.endswith(".lock")] == []
        assert sorted(p.relative_to(lib).as_posix() for p in lib.rglob("*")
                      if ".myLibrary" not in p.parts) == [
            b for b in before if ".myLibrary" not in b]  # fmt: skip
        assert note.read_bytes() == b"# Intro" + b"\n"
    finally:
        if (tmp_path / "lib" / "notes").is_junction():
            os.rmdir(tmp_path / "lib" / "notes")
        shutil.rmtree(other)


def test_held_dir_survives_concurrent_rename_attempts(tmp_path):
    """M8's primitive: a held component can't be renamed or deleted by another thread."""
    lib = make_library(tmp_path)
    held = fg.HeldDir(str(lib / "notes" / "doe-2001-test"))
    errors = []

    def attack():
        for fn in (lambda: os.rename(lib / "notes" / "doe-2001-test", lib / "notes" / "x"),
                   lambda: os.rmdir(lib / "notes" / "doe-2001-test")):  # fmt: skip
            try:
                fn()
            except OSError as e:
                errors.append(e.winerror)

    t = threading.Thread(target=attack)
    t.start()
    t.join(10)
    held.close()
    assert errors == [32, 32] or errors == [32, 145]
