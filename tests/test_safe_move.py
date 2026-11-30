"""B46 Phase 0: the guarded placement sequence (safe_move._place_locked) on real Windows NTFS
with deterministic fault injection: M1-M17, CP1-CP6, RL1, G1b/G1c, PC1-PC4, X7, I1, I3. Every
test asserts the exact library tree, the outside sentinel bytes, the MoveResult and that
collision files are preserved; an autouse check finds no guard left anywhere (M8g)."""

import json
import os
import shutil
import threading
from pathlib import Path

import fsguard as fg
import platform_services as ps
import pytest
import safe_io
import safe_move as sm
from fsguard_support import convert_to_junction, junction, make_library, ops_records, tree
from link_policy import symlink_or_skip

pytestmark = pytest.mark.skipif(os.name != "nt", reason="B46 is Windows NTFS only")
NOTE = "notes/doe-2001-test/ch01-intro.md"
STEM = "doe-2001-test"


@pytest.fixture(autouse=True)
def no_guard_left_m8g(tmp_path):
    yield
    left = [p for p in tmp_path.rglob(".myLibrary-guard-*")]
    assert left == [], f"guards left behind: {left}"


@pytest.fixture
def lib(tmp_path):
    lib = make_library(tmp_path)
    out = tmp_path / "outside"
    out.mkdir()
    (out / "sentinel.txt").write_bytes(b"outside, untouched")
    return lib


def outside(lib: Path) -> dict:
    return tree(lib.parent / "outside")


SENTINEL = {"sentinel.txt": __import__("hashlib").sha256(b"outside, untouched").hexdigest()}


def move(lib, rel=NOTE, parts=("notes", STEM), **kw) -> sm.MoveResult:
    return sm.archive_move(lib / rel, list(parts), library=lib, **kw)


def expected_after_note_move(before: dict, name="ch01-intro.md") -> dict:
    after = {k: v for k, v in before.items() if k != NOTE}
    after.update({"archive": "dir", "archive/notes": "dir", f"archive/notes/{STEM}": "dir",
                  f"archive/notes/{STEM}/{name}": before[NOTE]})  # fmt: skip
    return after


def assert_unchanged(lib, before, res, reason):
    assert res.outcome == "refused", (res.reason, res.detail)
    assert res.reason == reason, res.detail
    assert tree(lib) == before
    assert outside(lib) == SENTINEL


# --- M1, M2, M2b ------------------------------------------------------------------------------


def test_m1_moves_a_file_creating_nested_folders(lib):
    before = tree(lib)
    res = move(lib)
    assert res.outcome == "moved", res.detail
    assert res.created_dirs == [Path(lib / "archive"), Path(lib / "archive" / "notes"),
                                Path(lib / "archive" / "notes" / STEM)]  # fmt: skip
    assert fg.same_path(str(res.target), str(lib / "archive" / "notes" / STEM / "ch01-intro.md"))
    assert tree(lib) == expected_after_note_move(before)
    assert res.record is None and ops_records(lib) == {}  # retired at once
    assert all(e.recorded for e in res.effects if e.kind in ("created-dir", "moved"))
    assert outside(lib) == SENTINEL


def test_m1_moves_a_non_empty_folder(lib):
    before = tree(lib)
    res = move(lib, f"notes/{STEM}", ["notes"])
    assert res.outcome == "moved", res.detail
    after = {
        k.replace(f"notes/{STEM}", f"archive/notes/{STEM}", 1)
        if k.startswith(f"notes/{STEM}")
        else k: v
        for k, v in before.items()
    }
    after.update({"archive": "dir", "archive/notes": "dir"})  # fmt: skip
    assert tree(lib) == after


def test_m2_existing_target_and_dangling_link_take_the_next_name(lib, tmp_path):
    dest = lib / "archive" / "notes" / STEM
    dest.mkdir(parents=True)
    (dest / "ch01-intro.md").write_bytes(b"older")
    gone = tmp_path / "gone"
    gone.mkdir()
    junction(dest / "ch01-intro-2.md", gone)
    gone.rmdir()  # a dangling link at the second name
    before = tree(lib)
    res = move(lib)
    assert res.outcome == "moved"
    assert res.target.name == "ch01-intro-3.md"
    assert (dest / "ch01-intro.md").read_bytes() == b"older"
    assert (dest / "ch01-intro-2.md").is_junction()
    after = {k: v for k, v in before.items() if k != NOTE}
    after[f"archive/notes/{STEM}/ch01-intro-3.md"] = before[NOTE]
    assert tree(lib) == after


def test_m2b_concurrent_collision_takes_the_next_name(lib, monkeypatch):
    made = []

    def take(plan, src, target, guard):
        if not made:
            Path(fg.shown(target)).write_bytes(b"theirs")
            made.append(target)

    monkeypatch.setitem(fg.HOOKS, "_before_rename", take)
    res = move(lib)
    assert res.outcome == "moved" and res.target.name == "ch01-intro-2.md"
    assert (lib / "archive" / "notes" / STEM / "ch01-intro.md").read_bytes() == b"theirs"
    assert len(res.observations["collisions"]) == 1


# --- M3-M6: unsafe destinations ---------------------------------------------------------------


def test_m3_archive_junction_refused_before_any_mutation(lib):
    junction(lib / "archive", lib.parent / "outside")
    before = tree(lib)
    assert_unchanged(lib, before, move(lib), "unsafe-destination")
    assert ops_records(lib) == {}


def test_m3_archive_symlink_refused(lib):
    symlink_or_skip(lib.parent / "outside", lib / "archive")
    before = tree(lib)
    assert_unchanged(lib, before, move(lib), "unsafe-destination")


@pytest.mark.parametrize("nested", ["archive/books", "archive/notes", f"archive/notes/{STEM}"])
def test_m4_nested_junction_refused(lib, nested):
    (lib / nested).parent.mkdir(parents=True, exist_ok=True)
    junction(lib / nested, lib.parent / "outside")
    before = tree(lib)
    parts = ["books"] if nested == "archive/books" else ["notes", STEM]
    rel = "books/doe-2001-test.pdf" if nested == "archive/books" else NOTE
    assert_unchanged(lib, before, move(lib, rel, parts), "unsafe-destination")


def test_m5_nested_symlink_refused(lib):
    (lib / "archive").mkdir()
    symlink_or_skip(
        lib.parent / "outside",
        lib / "archive" / "notes",
    )
    before = tree(lib)
    assert_unchanged(lib, before, move(lib), "unsafe-destination")


def test_m6_dangling_component_refused(lib, tmp_path):
    (lib / "archive").mkdir()
    gone = tmp_path / "gone"
    gone.mkdir()
    junction(lib / "archive" / "notes", gone)
    gone.rmdir()
    before = tree(lib)
    assert_unchanged(lib, before, move(lib), "unsafe-destination")


# --- M7, M8, M8b-M8f, M8h ----------------------------------------------------------------------


def test_m7_parent_replaced_before_its_hold(lib, monkeypatch):
    (lib / "archive" / "notes").mkdir(parents=True)

    def swap(path):
        if path.endswith("\\archive\\notes") and (lib / "archive" / "notes").is_dir():
            os.rename(lib / "archive" / "notes", lib / "archive" / "moved-away")
            junction(lib / "archive" / "notes", lib.parent / "outside")

    monkeypatch.setitem(fg.HOOKS, "_before_hold", swap)
    res = move(lib)
    assert res.outcome == "refused" and res.reason == "unsafe-destination"
    assert res.created_dirs == []
    assert outside(lib) == SENTINEL
    assert (lib / NOTE).exists()


def test_m8_held_components_cannot_be_renamed_or_deleted(lib, monkeypatch):
    (lib / "archive" / "notes" / STEM).mkdir(parents=True)
    errors = []

    def attack(plan, src, target, guard):
        for p in ("archive", "archive/notes", f"archive/notes/{STEM}"):
            for fn in (
                lambda p=p: os.rename(lib / p, lib / (p + "-x")),
                lambda p=p: os.rmdir(lib / p),
            ):
                try:
                    fn()
                    errors.append(("allowed", p))
                except OSError as e:
                    errors.append(e.winerror)

    monkeypatch.setitem(fg.HOOKS, "_before_rename", attack)
    res = move(lib)
    assert res.outcome == "moved"
    assert all(e in (32, 145) for e in errors), errors  # 145: a non-empty folder
    assert (lib / "archive" / "notes" / STEM / "ch01-intro.md").exists()


def test_m8b_unguarded_leaf_converted_before_revalidation_is_refused(lib, monkeypatch):
    """With the guard suppressed (injection), revalidate_all catches the conversion."""
    done = []

    def convert(plan, src, target, guard):
        if not done:
            guard.release()  # the injected suppression
            assert convert_to_junction(lib / "archive" / "notes" / STEM,
                                       lib.parent / "outside") == 0  # fmt: skip
            done.append(1)

    monkeypatch.setitem(fg.HOOKS, "_before_revalidate", convert)
    res = move(lib)
    assert res.outcome == "refused" and res.reason == "unsafe-destination"
    assert (lib / NOTE).exists()
    assert outside(lib) == SENTINEL


def test_m8c_conversion_attempted_while_guarded_fails_145(lib, monkeypatch):
    codes = []
    monkeypatch.setitem(
        fg.HOOKS,
        "_before_rename",
        lambda plan, src, target, guard: codes.append(
            convert_to_junction(lib / "archive" / "notes" / STEM, lib.parent / "outside")
        ),
    )
    before = tree(lib)
    res = move(lib)
    assert codes == [145]
    assert res.outcome == "moved"
    assert tree(lib) == expected_after_note_move(before)
    assert outside(lib) == SENTINEL  # byte-identical, no new entries


class FakeEscape:
    """A wrapped P7 that moves the object outside (a temporary folder of the test) through its
    handle and reports Escaped, `times` times; afterwards the real P7."""

    def __init__(self, monkeypatch, where: Path, times: int = 1, move_it: bool = True):
        self.where, self.left, self.move_it = where, times, move_it
        self.real = fg.verify_landed
        monkeypatch.setattr(fg, "verify_landed", self)

    def __call__(self, src, leaf, name):
        if self.left <= 0:
            return self.real(src, leaf, name)
        self.left -= 1
        self.count = getattr(self, "count", 0) + 1
        folder = self.where if self.count == 1 else self.where.with_name(
            f"{self.where.name}-{self.count}")  # fmt: skip
        folder.mkdir(exist_ok=True)
        target = folder / src.name
        if self.move_it:
            ps.WIN.set_rename(src.handle, ps.long_path(target))
        raise fg.Escaped(str(target))


def test_m8d_tripwire_return_verified(lib, monkeypatch, tmp_path):
    FakeEscape(monkeypatch, tmp_path / "elsewhere")
    before = tree(lib)
    res = move(lib)
    assert res.outcome == "refused" and res.reason == "escaped-returned"
    assert res.exposure == [tmp_path / "elsewhere" / "ch01-intro.md"]
    assert "was visible at" in res.detail and "returned to its place (verified)" in res.detail
    assert "can't prove that nothing read or copied it" in res.detail
    assert (lib / NOTE).read_bytes() == b"# Intro\n"
    after = dict(before)
    after.update({"archive": "dir", "archive/notes": "dir", f"archive/notes/{STEM}": "dir"})
    assert tree(lib) == after
    assert ops_records(lib) == {}


def test_m8d_tripwire_with_a_failing_return_is_uncertain(lib, monkeypatch, tmp_path):
    FakeEscape(monkeypatch, tmp_path / "elsewhere")
    monkeypatch.setitem(fg.HOOKS, "_before_compensate", lambda src, rec: (
        lib / NOTE).write_bytes(b"occupant"))  # fmt: skip
    res = move(lib)
    assert res.outcome == "uncertain" and res.reason == "escaped"
    assert "recovery is incomplete" in res.detail and "may still be there" in res.detail
    assert res.record is not None and Path(res.record).exists()


def test_m8e_leaf_converted_between_hold_and_guard(lib, monkeypatch):
    leaf = lib / "archive" / "notes" / STEM
    leaf.mkdir(parents=True)

    def convert(leaf, name):
        assert convert_to_junction(Path(fg.shown(leaf.final)), lib.parent / "outside") == 0

    monkeypatch.setitem(fg.HOOKS, "_before_guard", convert)
    res = move(lib)
    assert res.outcome == "refused" and res.reason == "unsafe-destination"
    assert "an empty marker file was created" in res.detail and "verified" in res.detail
    outside_guard = [e for e in res.effects if e.kind == "guard-outside"]
    assert len(outside_guard) == 1 and json.loads(outside_guard[0].detail)["removal"] == "verified"
    assert (lib / NOTE).exists()
    assert outside(lib) == SENTINEL


def test_m8f_parent_conversion_while_a_child_is_created_fails(lib, monkeypatch):
    (lib / "archive").mkdir()
    codes = []

    def convert(parent, path):
        if path.endswith("\\archive\\notes"):
            codes.append(convert_to_junction(lib / "archive", lib.parent / "outside"))

    monkeypatch.setitem(fg.HOOKS, "_before_mkdir", convert)
    res = move(lib)
    assert codes == [145]
    assert res.outcome == "moved"
    assert outside(lib) == SENTINEL


def test_m8h_retargeted_library_link_lands_in_the_held_real_folder(tmp_path, monkeypatch):
    real = make_library(tmp_path / "r1")
    other = tmp_path / "r2"
    other.mkdir()
    link = tmp_path / "link"
    junction(link, real)

    def retarget(plan, src, target, guard):
        os.rmdir(link)  # removes the junction itself
        junction(link, other)

    monkeypatch.setitem(fg.HOOKS, "_before_rename", retarget)
    res = sm.archive_move(link / NOTE, ["notes", STEM], library=link)
    assert res.outcome == "moved", res.detail
    assert (real / "archive" / "notes" / STEM / "ch01-intro.md").exists()
    assert list(other.iterdir()) == []


# --- M9-M17 -------------------------------------------------------------------------------------


def test_m9_identity_mismatch_after_the_hold(lib, monkeypatch):
    from dataclasses import replace

    real = fg.OpenedSource.current
    monkeypatch.setattr(fg.OpenedSource, "current", lambda self: replace(
        real(self), file_id=b"\x01" * 16))  # fmt: skip
    before = tree(lib)
    assert_unchanged(lib, before, move(lib), "changed")


def test_m10_source_cannot_be_replaced_at_the_last_moment(lib, monkeypatch):
    errors = []

    def attack(plan, src, target, guard):
        for fn in (lambda: os.rename(lib / NOTE, lib / "x.md"), lambda: os.remove(lib / NOTE),
                   lambda: open(lib / NOTE, "ab")):  # fmt: skip
            try:
                fn()
                errors.append("allowed")
            except OSError as e:
                errors.append(e.winerror or e.errno)  # (open() reports errno 13 only)

    monkeypatch.setitem(fg.HOOKS, "_before_rename", attack)
    res = move(lib)
    assert errors == [32, 32, 13]
    assert res.outcome == "moved"
    assert (lib / "archive" / "notes" / STEM / "ch01-intro.md").read_bytes() == b"# Intro\n"


def test_m11_leaf_junction_source_is_refused(lib, tmp_path):
    target = tmp_path / "real-notes"
    target.mkdir()
    (target / "n.md").write_bytes(b"keep")
    junction(lib / "notes" / "linked", target)
    before = tree(lib)
    res = sm.archive_move(lib / "notes" / "linked", ["notes"], library=lib)
    assert res.outcome == "refused" and res.reason == "source-redirected"
    assert "won't move it into the archive: nothing was changed" in res.detail
    assert tree(lib) == before and not (lib / "archive").exists()
    assert (target / "n.md").read_bytes() == b"keep" and (lib / "notes" / "linked").is_junction()


def test_m11_leaf_symlink_source_is_refused(lib, tmp_path):
    (tmp_path / "t.md").write_bytes(b"keep")
    symlink_or_skip(tmp_path / "t.md", lib / "notes" / "l.md")
    res = sm.archive_move(lib / "notes" / "l.md", ["notes"], library=lib)
    assert res.reason == "source-redirected" and not (lib / "archive").exists()


def test_m12_redirect_below_a_top_level_folder(lib, tmp_path):
    real = tmp_path / "elsewhere"
    real.mkdir()
    (real / "ch01.md").write_bytes(b"t")
    junction(lib / "notes" / "other-stem", real)
    res = sm.archive_move(lib / "notes" / "other-stem" / "ch01.md", ["notes", "x"], library=lib)
    assert res.outcome == "refused" and res.reason == "source-redirected"
    assert (real / "ch01.md").exists()


def test_m13_configured_aliases_still_work(tmp_path):
    real = make_library(tmp_path / "real")
    shutil.move(real / "notes", tmp_path / "notes-elsewhere")
    junction(real / "notes", tmp_path / "notes-elsewhere")  # notes/ alias, same volume
    root_link = tmp_path / "lib-link"
    junction(root_link, real)  # the library root itself through a link
    res = sm.archive_move(root_link / NOTE, ["notes", STEM], library=root_link)
    assert res.outcome == "moved", res.detail
    assert (real / "archive" / "notes" / STEM / "ch01-intro.md").exists()


@pytest.mark.parametrize("moves_first", [False, True])
def test_m14_unexpected_rename_failure_is_uncertain(lib, monkeypatch, moves_first):
    real = ps.WIN.set_rename

    def odd(handle, target):
        if moves_first:
            real(handle, target)
        raise RuntimeError("unexpected")

    monkeypatch.setattr(ps.WIN, "set_rename", odd)
    res = move(lib)
    assert res.outcome == "uncertain" and res.reason == "uncertain"
    assert "recovery is incomplete" in res.detail
    assert any(e.kind == "rename" and not e.confirmed for e in res.effects)
    data = json.loads(Path(res.record).read_text("utf-8"))
    assert data["state"] == "UNRESOLVED"


def test_m15_unsupported_volume_refused_before_mutation(lib, monkeypatch):
    def refuse(path, api=None, platform=None):
        raise ps.VolumeRefused("unsupported-volume", "file system FAT32")

    monkeypatch.setattr(ps, "bind_local_ntfs", refuse)
    before = tree(lib)
    res = move(lib)
    assert_unchanged(lib, before, res, "unsupported-volume")
    assert "FAT32" in res.detail and "nothing was changed" in res.detail


def test_m16_frozen_library_refused(lib, monkeypatch):
    monkeypatch.setattr(safe_io, "_frozen", [os.path.normcase(os.path.realpath(lib))])
    before = tree(lib)
    res = move(lib)
    assert res.outcome == "refused"
    assert tree(lib) == before and not (lib / ".myLibrary").exists()


def test_m17_injected_source_volume_is_cross_volume(lib, monkeypatch):
    real = ps.bind_local_ntfs

    def other_volume(path, api=None, platform=None):
        from dataclasses import replace

        return replace(real(path), vol64=1)

    monkeypatch.setattr(ps, "bind_local_ntfs", other_volume)
    before = tree(lib)
    res = move(lib)
    assert_unchanged(lib, before, res, "cross-volume")
    assert "different drive" in res.detail


def test_m17_mapped_17_from_the_rename(lib, monkeypatch):
    monkeypatch.setattr(ps.WIN, "set_rename", lambda h, t: (_ for _ in ()).throw(
        ps.NativeError("FileRenameInfo", 17)))  # fmt: skip
    res = move(lib)
    assert res.outcome == "refused" and res.reason == "cross-volume"
    assert (lib / NOTE).exists() and ops_records(lib) == {}  # REFUSED_UNMOVED, retired


# --- compensation: CP1-CP6 ---------------------------------------------------------------------


@pytest.fixture
def solo(lib):
    (lib / "notes" / "solo").mkdir()
    (lib / "notes" / "solo" / "only.md").write_bytes(b"only")
    return "notes/solo/only.md"


def test_cp1_original_slot_redirected_before_compensation(lib, solo, monkeypatch, tmp_path):
    FakeEscape(monkeypatch, tmp_path / "elsewhere")
    trap = tmp_path / "trap"
    trap.mkdir()
    monkeypatch.setitem(fg.HOOKS, "_before_compensate", lambda src, rec: convert_to_junction(
        lib / "notes" / "solo", trap))  # fmt: skip
    res = sm.archive_move(lib / solo, ["notes", "solo"], library=lib)
    assert res.outcome == "uncertain" and res.reason == "escaped"
    assert res.last_verified == tmp_path / "elsewhere" / "only.md"
    assert res.observations["compensation"]["reason"] == "unsafe-destination"
    assert "recovery is incomplete" in res.detail
    data = json.loads(Path(res.record).read_text("utf-8"))
    assert data["state"] == "UNRESOLVED" and data["escapes"] == [str(res.last_verified)]
    assert list(trap.iterdir()) == []  # no rename into the junction
    assert (tmp_path / "elsewhere" / "only.md").read_bytes() == b"only"


def test_cp2_original_slot_occupied_before_compensation(lib, monkeypatch, tmp_path):
    FakeEscape(monkeypatch, tmp_path / "elsewhere")
    monkeypatch.setitem(fg.HOOKS, "_before_compensate", lambda src, rec: (
        lib / NOTE).write_bytes(b"occupant"))  # fmt: skip
    res = move(lib)
    assert res.outcome == "uncertain" and res.reason == "escaped"
    assert res.observations["compensation"]["reason"] == "exists"
    assert (lib / NOTE).read_bytes() == b"occupant"
    assert Path(res.record).exists()


class CountRenames:
    def __init__(self, monkeypatch):
        self.n = 0
        self.real = fg.rename_by_handle
        monkeypatch.setattr(fg, "rename_by_handle", self)

    def __call__(self, *a):
        self.n += 1
        return self.real(*a)


def test_cp3_guard_acquisition_fails_during_compensation(lib, monkeypatch, tmp_path):
    FakeEscape(monkeypatch, tmp_path / "elsewhere")
    renames = CountRenames(monkeypatch)
    real = ps.WIN.create_file
    phase = {"comp": False}
    monkeypatch.setitem(fg.HOOKS, "_before_compensate", lambda src, rec: phase.update(comp=True))

    def create(path, *a):
        if phase["comp"] and ".myLibrary-guard-" in path:
            raise ps.NativeError("CreateFileW", 5, path)
        return real(path, *a)

    monkeypatch.setattr(ps.WIN, "create_file", create)
    res = move(lib)
    assert res.outcome == "uncertain" and res.reason == "escaped"
    assert renames.n == 1  # only the original forward rename: no fallback
    assert Path(res.record).exists()


def test_cp4_uncertain_compensation_after_a_confirmed_escape(lib, monkeypatch, tmp_path):
    FakeEscape(monkeypatch, tmp_path / "elsewhere")
    real = ps.WIN.set_rename
    n = {"c": 0}

    def second_raises(h, t):  # 1: the forward rename, 2: the injected escape, 3: the return
        n["c"] += 1
        if n["c"] == 3:
            raise RuntimeError("lost")
        return real(h, t)

    monkeypatch.setattr(ps.WIN, "set_rename", second_raises)
    res = move(lib)
    assert res.outcome == "uncertain" and res.reason == "escaped"
    assert res.last_verified == tmp_path / "elsewhere" / "ch01-intro.md"
    kinds = [(e.kind, e.confirmed) for e in res.effects]
    assert ("moved", True) in kinds and ("rename", False) in kinds
    assert Path(res.record).exists()


def test_cp5_successful_guarded_compensation(lib, solo, monkeypatch, tmp_path):
    FakeEscape(monkeypatch, tmp_path / "elsewhere")
    res = sm.archive_move(lib / solo, ["notes", "solo"], library=lib)
    assert res.outcome == "refused" and res.reason == "escaped-returned"
    assert res.exposure == [tmp_path / "elsewhere" / "only.md"]
    assert fg.same_path(str(res.last_verified), str(lib / solo))
    assert (lib / solo).read_bytes() == b"only"
    assert "returned to its place (verified)" in res.detail


def test_cp6_no_recursion_when_the_compensation_escapes_too(lib, monkeypatch, tmp_path):
    FakeEscape(monkeypatch, tmp_path / "elsewhere", times=2)
    modes = []
    real = sm._place_locked

    def count(*a, **k):
        modes.append(k["mode"])
        return real(*a, **k)

    monkeypatch.setattr(sm, "_place_locked", count)
    res = move(lib)
    assert modes == ["place", "compensate"]
    assert res.outcome == "uncertain" and res.reason == "escaped"
    assert len(res.exposure) == 2


# --- RL1, G1b, G1c ------------------------------------------------------------------------------


def test_rl1_reentrant_placement_from_a_precheck(lib):
    seen = []

    def precheck(src, target):
        try:
            sm.archive_move(lib / "books" / "doe-2001-test.pdf", ["books"], library=lib)
        except sm.ReentrantPlacement as e:
            seen.append(e)
            raise

    out = []
    t = threading.Thread(target=lambda: out.append(move(lib, precheck=precheck)))
    t.start()
    t.join(20)
    assert not t.is_alive(), "deadlock"
    res = out[0]
    assert len(seen) == 1
    assert res.outcome == "refused" and res.reason == "precheck"
    assert (lib / NOTE).exists() and (lib / "books" / "doe-2001-test.pdf").exists()


def test_g1b_redirect_before_guard_verification_with_failing_cleanup(lib, monkeypatch):
    leaf = lib / "archive" / "notes" / STEM
    leaf.mkdir(parents=True)
    monkeypatch.setitem(fg.HOOKS, "_before_guard", lambda leaf, name: convert_to_junction(
        Path(fg.shown(leaf.final)), lib.parent / "outside"))  # fmt: skip
    leaked = []
    real_close, real_create = ps.WIN.close_handle, ps.WIN.create_file

    def create(p, access, share, disposition, flags):
        h = real_create(p, access, share, disposition, flags)
        if ".myLibrary-guard-" in p and disposition == ps.CREATE_NEW:
            leaked.append(h)
        return h

    def close(h):
        if leaked and h == leaked[0] and "refused" not in leaked:
            leaked.append("refused")
            raise ps.NativeError("CloseHandle", 6)
        return real_close(h)

    renames = CountRenames(monkeypatch)
    monkeypatch.setattr(ps.WIN, "create_file", create)
    monkeypatch.setattr(ps.WIN, "close_handle", close)
    res = move(lib)
    monkeypatch.undo()
    real_close(leaked[0])  # (the test's own cleanup of the deliberately leaked handle)
    assert res.outcome == "refused" and res.reason == "unsafe-destination"
    eff = [e for e in res.effects if e.kind == "guard-outside"][0]
    states = json.loads(eff.detail)
    assert states["requested"] is True and states["closed"] is False
    assert states["removal"] == "uncertain"
    assert "outside" in res.detail and "unchanged" not in res.detail
    assert renames.n == 0


def test_g1c_redirect_with_normal_cleanup(lib, monkeypatch):
    leaf = lib / "archive" / "notes" / STEM
    leaf.mkdir(parents=True)
    monkeypatch.setitem(fg.HOOKS, "_before_guard", lambda leaf, name: convert_to_junction(
        Path(fg.shown(leaf.final)), lib.parent / "outside"))  # fmt: skip
    res = move(lib)
    assert res.reason == "unsafe-destination"
    assert "an empty marker file was created at" in res.detail
    assert "removal is verified" in res.detail
    assert outside(lib) == SENTINEL


# --- PC1-PC4, X7 ------------------------------------------------------------------------------


class FailPublication:
    """Fail the nth P11 publication (or the one announcing `state`) with an outcome; a
    PUBLISHED_THEN_FAILED one really publishes first."""

    def __init__(self, monkeypatch, *, nth=None, state=None, outcome=fg.NOT_PUBLISHED):
        self.nth, self.state, self.outcome, self.n = nth, state, outcome, 0
        self.real = fg._p11_publish
        monkeypatch.setattr(fg, "_p11_publish", self)

    def __call__(self, ops, name, data):
        self.n += 1
        decoded = json.loads(data)
        hit = (self.nth == self.n) or (self.state and decoded.get("state") == self.state)
        if hit:
            self.nth, self.state = -1, None
            if self.outcome == fg.PUBLISHED_THEN_FAILED:
                self.real(ops, name, data)
            raise fg.RecordNotWritten(self.outcome, name, "injected")
        return self.real(ops, name, data)


class Spy:
    def __init__(self, monkeypatch):
        self.mkdirs, self.guards = [], []
        real_mkdir, real_create = os.mkdir, ps.WIN.create_file

        def mkdir(p, *a):
            if os.sep + ".myLibrary" not in p:  # (the operations folder must exist for any record)
                self.mkdirs.append(p)
            return real_mkdir(p, *a)

        def create(p, access, share, disposition, flags):
            if ".myLibrary-guard-" in p and disposition == ps.CREATE_NEW:
                self.guards.append(p)
            return real_create(p, access, share, disposition, flags)

        monkeypatch.setattr(fg.os, "mkdir", mkdir)
        monkeypatch.setattr(ps.WIN, "create_file", create)
        self.renames = CountRenames(monkeypatch)  # fmt: skip


def test_pc1_intent_failure_changes_nothing(lib, monkeypatch):
    spy = Spy(monkeypatch)
    FailPublication(monkeypatch, nth=1)
    before = tree(lib)
    res = move(lib)
    assert res.outcome == "refused" and res.reason == "record"
    assert spy.mkdirs == [] and spy.guards == [] and spy.renames.n == 0
    assert tree(lib) == before


def test_pc2_record_failure_after_a_confirmed_mkdir(lib, monkeypatch):
    spy = Spy(monkeypatch)
    FailPublication(monkeypatch, nth=3)  # INTENT, GUARD_BOUND (parent), the folder's record
    res = move(lib)
    assert res.outcome == "refused" and res.reason == "record"
    created = [e for e in res.effects if e.kind == "created-dir"]
    assert len(created) == 1 and created[0].confirmed and not created[0].recorded
    assert res.created_dirs == [lib / "archive"]
    assert len(spy.guards) == 1 and spy.renames.n == 0
    assert (lib / "archive").is_dir() and not (lib / "archive" / "notes").exists()


def test_pc3_guard_bound_failure_closes_the_guard(lib, monkeypatch):
    (lib / "archive" / "notes" / STEM).mkdir(parents=True)
    spy = Spy(monkeypatch)
    FailPublication(monkeypatch, nth=2)
    res = move(lib)
    assert res.outcome == "refused" and res.reason == "record"
    guard = [e for e in res.effects if e.kind == "guard"]
    assert guard and json.loads(guard[-1].detail)["removal"] == "verified"
    assert spy.renames.n == 0 and (lib / NOTE).exists()


def test_pc4_preflight_on_a_redirected_chain_changes_nothing(lib):
    (lib / "archive").mkdir()
    junction(lib / "archive" / "notes", lib.parent / "outside")
    before = tree(lib)
    assert_unchanged(lib, before, move(lib), "unsafe-destination")
    assert ops_records(lib) == {}


@pytest.mark.parametrize("outcome", [fg.NOT_PUBLISHED, fg.PUBLISHED_THEN_FAILED, fg.UNCERTAIN])
@pytest.mark.parametrize("state", ["INTENT", "FORWARD_ATTEMPTED"])
def test_x7_record_failure_before_the_rename_means_no_rename(lib, monkeypatch, state, outcome):
    spy = Spy(monkeypatch)
    FailPublication(monkeypatch, state=state, outcome=outcome)
    res = move(lib)
    assert res.outcome == "refused" and res.reason == "record"
    assert res.observations["record_outcome"] == outcome
    assert spy.renames.n == 0 and (lib / NOTE).exists()


@pytest.mark.parametrize("outcome", [fg.NOT_PUBLISHED, fg.PUBLISHED_THEN_FAILED, fg.UNCERTAIN])
def test_x7_record_failure_at_compensation_intent_means_no_compensation(
    lib, monkeypatch, tmp_path, outcome
):
    FakeEscape(monkeypatch, tmp_path / "elsewhere")
    modes = []
    real = sm._place_locked
    monkeypatch.setattr(
        sm, "_place_locked", lambda *a, **k: (modes.append(k["mode"]), real(*a, **k))[1]
    )
    FailPublication(monkeypatch, state="COMPENSATION_INTENT", outcome=outcome)
    res = move(lib)
    assert modes == ["place"]  # no compensation attempted
    assert res.outcome == "uncertain" and res.reason == "record"
    assert (tmp_path / "elsewhere" / "ch01-intro.md").exists()


# --- I1, I3: installs through place_by_handle ----------------------------------------------------


def test_i1_install_destination_attacked_while_guarded(lib, monkeypatch, tmp_path):
    new = lib / "books" / "incoming.pdf"
    new.write_bytes(b"%PDF new")
    (lib / "books" / "slot").mkdir()
    codes = []
    monkeypatch.setitem(fg.HOOKS, "_before_rename", lambda plan, src, target, guard: codes.append(
        convert_to_junction(lib / "books" / "slot", lib.parent / "outside")))  # fmt: skip
    res = sm.place_by_handle(new, lib / "books" / "slot", "doe.pdf", library=lib)
    assert codes == [145] and res.outcome == "moved"
    assert (lib / "books" / "slot" / "doe.pdf").read_bytes() == b"%PDF new"


def test_i1_install_destination_redirected_before_its_guard(lib, monkeypatch):
    new = lib / "books" / "incoming.pdf"
    new.write_bytes(b"%PDF new")
    (lib / "books" / "slot").mkdir()
    monkeypatch.setitem(fg.HOOKS, "_before_guard", lambda leaf, name: convert_to_junction(
        Path(fg.shown(leaf.final)), lib.parent / "outside"))  # fmt: skip
    res = sm.place_by_handle(new, lib / "books" / "slot", "doe.pdf", library=lib)
    assert res.outcome == "refused" and res.reason == "unsafe-destination"
    assert new.read_bytes() == b"%PDF new" and outside(lib) == SENTINEL


def test_i3_tripwire_during_an_install_reports_exposure(lib, monkeypatch, tmp_path):
    new = lib / "books" / "incoming.pdf"
    new.write_bytes(b"%PDF new")
    FakeEscape(monkeypatch, tmp_path / "elsewhere")
    res = sm.place_by_handle(new, lib / "books", "doe-2002.pdf", library=lib)
    assert res.reason == "escaped-returned" and res.exposure
    assert "was visible at" in res.detail
    assert new.read_bytes() == b"%PDF new"


def test_check_destination_is_read_only(lib):
    before = tree(lib)
    rep = sm.check_destination(["notes", STEM], library=lib)
    assert rep.ok and rep.missing == ["archive", "notes", STEM]
    junction(lib / "archive", lib.parent / "outside")
    rep = sm.check_destination(["notes"], library=lib)
    assert not rep.ok and rep.reason == "unsafe-destination"
    del before
