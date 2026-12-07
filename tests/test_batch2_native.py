"""B46 Batch 2, native Windows NTFS: N3 (the atomic create-and-open folder helper, R-4) and
R34 (the cross-process catalog-binding lock, R-3). Temporary folders only. Never skipped
except the symlink variant without the privilege (link_policy: fails under
MYLIBRARY_REQUIRE_LINK_TESTS=1)."""

import os
import subprocess
import threading
import time

import fsguard as fg
import platform_services as ps
import pytest
from fsguard_support import PYTHON, child_env
from link_policy import symlink_or_skip


def held(path) -> fg.HeldDir:
    return fg.HeldDir(str(path))


def junction(link, target) -> None:
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True,
                   capture_output=True)  # fmt: skip


# --- N3 ---------------------------------------------------------------------------------------


def test_n3_creates_and_owns_a_new_folder(tmp_path):
    parent = held(tmp_path)
    try:
        owned = fg.OwnedDir.create(parent, "attempt")
        assert owned.identity.is_dir and not owned.identity.reparse
        assert fg.same_path(owned.final, fg.join(parent.final, "attempt"))
        child = fg._open(fg.join(owned.final, "f.tmp"), ps.GENERIC_WRITE | ps.DELETE, 0,
                         ps.CREATE_NEW, ps.FLAG_OPEN_REPARSE_POINT)  # fmt: skip
        with pytest.raises(OSError) as e:  # nobody can rename it while owned
            os.rename(tmp_path / "attempt", tmp_path / "renamed")
        assert e.value.winerror == 32
        assert fg.cleanup_through_handle(owned.take(), owned.final)["removal"] != "verified"
        # (not empty: the folder stays; the handle was consumed: nothing closes it twice)
        assert owned.handle is None and (tmp_path / "attempt").is_dir()
        fg.cleanup_through_handle(child, fg.join(owned.final, "f.tmp"))
        again = fg.OwnedDir.reopen(parent, "attempt", owned.identity.as_record())
        states = fg.cleanup_through_handle(again.take(), again.final)
        assert states["removal"] == "verified" and not (tmp_path / "attempt").exists()
    finally:
        parent.close()


@pytest.mark.parametrize("kind", ["folder", "file", "junction", "dangling-junction"])
def test_n3_an_existing_name_of_any_kind_fails_and_is_never_adopted(tmp_path, kind):
    outside = tmp_path.parent / f"{tmp_path.name}-outside"
    outside.mkdir()
    name = tmp_path / "taken"
    if kind == "folder":
        name.mkdir()
    elif kind == "file":
        name.write_bytes(b"x")
    elif kind == "junction":
        junction(name, outside)
    else:
        gone = tmp_path.parent / f"{tmp_path.name}-gone"
        gone.mkdir()
        junction(name, gone)
        gone.rmdir()
    parent = held(tmp_path)
    try:
        with pytest.raises(fg.FsRefused) as e:
            fg.OwnedDir.create(parent, "taken")
        assert e.value.reason == "exists"
    finally:
        parent.close()
    assert os.listdir(outside) == []
    if kind == "dangling-junction":
        assert not (tmp_path.parent / f"{tmp_path.name}-gone").exists()  # never followed


def test_n3_symlink_at_the_name_fails(tmp_path):
    outside = tmp_path.parent / f"{tmp_path.name}-outside"
    outside.mkdir()
    symlink_or_skip(outside, tmp_path / "taken")
    parent = held(tmp_path)
    try:
        with pytest.raises(fg.FsRefused):
            fg.OwnedDir.create(parent, "taken")
    finally:
        parent.close()
    assert os.listdir(outside) == []


@pytest.mark.parametrize("bad", ["a\\b", "..", ".", "", "x:y"])
def test_n3_only_one_plain_component(tmp_path, bad):
    parent = held(tmp_path)
    try:
        with pytest.raises((ValueError, fg.FsRefused)):
            fg.OwnedDir.create(parent, bad)
    finally:
        parent.close()


def test_n3_a_persistent_parent_held_by_its_creating_handle_is_compatible(tmp_path):
    parent = held(tmp_path)
    try:
        h = ps.create_dir_handle(parent.handle, "persistent", delete_access=False)
        adopted = fg.HeldDir.adopt(h, parent=parent, name="persistent")
        ordinary = held(tmp_path / "persistent")  # an ordinary P3 hold beside it: allowed
        owned = fg.OwnedDir.create(adopted, "attempt")  # and an owned child inside it
        with pytest.raises(OSError):
            os.rename(tmp_path / "persistent", tmp_path / "moved")
        owned.close()
        ordinary.close()
        adopted.close()
    finally:
        parent.close()


def test_n3_reopen_refuses_another_folder_at_the_recorded_name(tmp_path):
    parent = held(tmp_path)
    try:
        owned = fg.OwnedDir.create(parent, "attempt")
        recorded = owned.identity.as_record()
        fg.cleanup_through_handle(owned.take(), owned.final)
        (tmp_path / "attempt").mkdir()  # another folder took the name
        with pytest.raises(fg.FsRefused) as e:
            fg.OwnedDir.reopen(parent, "attempt", recorded)
        assert e.value.reason == "changed"
        assert fg.OwnedDir.reopen(parent, "absent", recorded) is None
    finally:
        parent.close()


CHILD_HOLD = r"""
import os, sys
import fsguard as fg
parent = fg.HeldDir(sys.argv[1])
owned = fg.OwnedDir.create(parent, "orphan")
print("READY", flush=True)
sys.stdin.readline()
"""


def test_n3_process_kill_releases_the_hold_and_keeps_the_orphan(tmp_path):
    proc = subprocess.Popen(
        [PYTHON, "-u", "-c", CHILD_HOLD, str(tmp_path)],
        env=child_env(tmp_path),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert proc.stdout.readline().strip() == "READY", proc.stderr.read()
    with pytest.raises(OSError):
        os.rename(tmp_path / "orphan", tmp_path / "x")  # held by the child
    proc.kill()
    proc.wait(30)
    assert (tmp_path / "orphan").is_dir()  # the pre-INTENT orphan stays (OD-14)
    os.rename(tmp_path / "orphan", tmp_path / "x")  # the hold died with the process


# --- R34: the catalog-binding lock ---------------------------------------------------------


@pytest.fixture
def lib(tmp_path):
    lib = tmp_path / "lib"
    lib.mkdir()
    return lib


def test_r34_reentrant_one_os_acquisition_and_lock_order(lib):
    with fg.Operations(lib) as ops:
        before = fg.BINDING_ACQUISITIONS["count"]
        with fg.binding_lock(ops, 1):
            with fg.binding_lock(ops, 1):  # the owner thread, same library: reentrant
                assert fg.holds_binding_lock()
            assert fg.holds_binding_lock()
            with pytest.raises(fg.LockOrderViolation):  # nothing of the order after it
                with fg.live_gap(ops, 1):
                    pass
            with pytest.raises(fg.LockOrderViolation):
                with fg.preservation_map(ops, 1):
                    pass
            with pytest.raises(fg.LockOrderViolation):
                fg.DocTxnLock(ops, "0b0e6f4e-5b7a-4c1e-9d3a-2f6c8e1a7b44").acquire(1)
        assert fg.BINDING_ACQUISITIONS["count"] == before + 1
        assert not fg.holds_binding_lock()
        with fg.live_gap(ops, 1), fg.binding_lock(ops, 1):  # the right order: fine
            pass
    assert (lib / ".myLibrary" / "catalog-binding.lock").is_file()
    assert not (lib / ".myLibrary" / "operations" / "catalog-binding.lock").exists()


def test_r34_aliases_reach_one_lock_and_a_wait_is_bounded(lib, tmp_path):
    alias = tmp_path / "alias"
    junction(alias, lib)
    got = {}
    with fg.Operations(lib) as ops, fg.binding_lock(ops, 1):

        def other():
            with fg.Operations(alias) as ops2:
                t = time.monotonic()
                try:
                    with fg.binding_lock(ops2, 0.3):
                        got["r"] = "acquired"
                except fg.GapTimeout:
                    got["r"] = "refused"
                got["t"] = time.monotonic() - t

        th = threading.Thread(target=other)
        th.start()
        th.join(10)
    assert got["r"] == "refused" and 0.25 <= got["t"] < 2.0


CHILD_LOCK = r"""
import sys
import fsguard as fg
from pathlib import Path
with fg.Operations(Path(sys.argv[1])) as ops, fg.binding_lock(ops, 5):
    print("READY", flush=True)
    sys.stdin.readline()
"""


def test_r34_another_process_waits_and_a_killed_holder_releases(lib):
    proc = subprocess.Popen([PYTHON, "-u", "-c", CHILD_LOCK, str(lib)], env=child_env(lib),
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True)  # fmt: skip
    assert proc.stdout.readline().strip() == "READY", proc.stderr.read()
    with fg.Operations(lib) as ops:
        with pytest.raises(fg.GapTimeout):
            with fg.binding_lock(ops, 0.3):
                pass
        proc.kill()
        proc.wait(30)
        with fg.binding_lock(ops, 5):  # released by the OS at process death
            pass


def test_r34_a_redirected_or_linked_lock_file_is_refused(lib, tmp_path):
    with fg.Operations(lib):
        pass
    lockfile = lib / ".myLibrary" / "catalog-binding.lock"
    other = tmp_path / "elsewhere.lock"
    other.write_bytes(b"")
    os.link(other, lockfile)  # a second hard link: not one plain file
    with fg.Operations(lib) as ops:
        with pytest.raises(fg.FsRefused):
            with fg.binding_lock(ops, 1):
                pass
    os.remove(lockfile)
    outside = tmp_path / "outside"
    outside.mkdir()
    junction(lockfile, outside)
    with fg.Operations(lib) as ops:
        with pytest.raises(fg.FsRefused):
            with fg.binding_lock(ops, 1):
                pass
    assert os.listdir(outside) == []


def test_r34_the_held_lock_file_cant_be_unlinked_or_replaced(lib, tmp_path):
    with fg.Operations(lib) as ops, fg.binding_lock(ops, 1):
        lockfile = lib / ".myLibrary" / "catalog-binding.lock"
        with pytest.raises(OSError):
            os.remove(lockfile)
        repl = tmp_path / "r.lock"
        repl.write_bytes(b"")
        with pytest.raises(OSError):
            os.replace(repl, lockfile)
