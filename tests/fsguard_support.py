"""Helpers for the B46 Phase 0 foundation tests: synthetic libraries in temporary folders,
exact tree snapshots (directories, files and their bytes), junctions and in-place reparse
conversion of an existing folder (FSCTL_SET_REPARSE_POINT, as an attacker would), handles that
deny reading, and a child process that blocks at a named hook point so the test can kill it
for real (TerminateProcess)."""

import _winapi
import ctypes
import hashlib
import os
import struct
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

HERE = Path(__file__).resolve().parent


def lp(path) -> Path:
    r"""The \\?\ form of a path for the fixtures' own file I/O: a test library under a long
    temporary folder has record and remnant paths past Windows' 260-character limit (L1)."""
    import platform_services as ps

    return Path(ps.long_path(str(path)))


def ops_dir(lib) -> Path:
    """The library's operations folder, in the long form (for listing and reading)."""
    return lp(Path(lib) / ".myLibrary" / "operations")


SCRIPTS = HERE.parent / "scripts"
DOC = "0b0e6f4e-5b7a-4c1e-9d3a-2f6c8e1a7b44"
DOC2 = "7d1c2e3f-4a5b-4c6d-8e7f-9a0b1c2d3e4f"


def make_library(root: Path) -> Path:
    """A small synthetic library: a PDF, a notes folder with two notes, an examples folder."""
    lib = root / "lib"
    long = lp(lib)
    (long / "books").mkdir(parents=True)
    (long / "books" / "doe-2001-test.pdf").write_bytes(b"%PDF-1.4 synthetic\n")
    (long / "notes" / "doe-2001-test").mkdir(parents=True)
    (long / "notes" / "doe-2001-test" / "README.md").write_bytes(b"# Test\n")
    (long / "notes" / "doe-2001-test" / "ch01-intro.md").write_bytes(b"# Intro\n")
    (long / "examples" / "doe-2001-test").mkdir(parents=True)
    (long / "examples" / "doe-2001-test" / "ch01_check.py").write_bytes(b"print(1)\n")
    return lib


def tree(root: Path, *, skip_ops: bool = True) -> dict:
    """{relative path: "dir" | "link" | sha256 of the bytes} for everything under root,
    without following links (a junction is listed as "link", not descended)."""
    out = {}
    root = lp(root)
    for dirpath, dirnames, filenames in os.walk(root):
        rel = Path(dirpath).relative_to(root)
        keep = []
        for d in dirnames:
            p = Path(dirpath) / d
            key = (rel / d).as_posix()
            if skip_ops and key == ".myLibrary":
                continue
            if p.is_junction() or p.is_symlink():
                out[key] = "link"
            else:
                out[key] = "dir"
                keep.append(d)
        dirnames[:] = keep
        for f in filenames:
            p = Path(dirpath) / f
            key = (rel / f).as_posix()
            out[key] = "link" if p.is_symlink() else hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def ops_snapshot(lib: Path) -> dict:
    """The operations folder byte for byte (lock files included)."""
    ops = ops_dir(lib)
    if not ops.exists():
        return {}
    # (lock files hold no content, and a byte-locked one can't be read: their size only)
    return {n: (ops / n).stat().st_size if n.endswith(".lock") else (ops / n).read_bytes()
            for n in sorted(os.listdir(ops))}  # fmt: skip


def junction(link: Path, target: Path) -> None:
    _winapi.CreateJunction(str(target), str(link))


_k = ctypes.WinDLL("kernel32", use_last_error=True)
_k.CreateFileW.restype = wintypes.HANDLE
_k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                           wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]  # fmt: skip
_k.DeviceIoControl.restype = wintypes.BOOL
_k.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                               wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                               wintypes.LPVOID]  # fmt: skip
_k.CloseHandle.argtypes = [wintypes.HANDLE]
INVALID = ctypes.c_void_p(-1).value


def convert_to_junction(folder: Path, target: Path) -> int:
    """Turn an existing folder into a junction to `target` in place, through a new handle
    (FSCTL_SET_REPARSE_POINT), as another process could. Returns 0 on success, else the
    Windows error code (145: the folder isn't empty)."""
    h = _k.CreateFileW(str(lp(folder)), 0x40000000 | 0x100, 7, None, 3,
                       0x02000000 | 0x00200000, None)  # fmt: skip
    if h in (None, INVALID):
        return ctypes.get_last_error()
    try:
        sub = ("\\??\\" + str(target)).encode("utf-16-le")
        prt = str(target).encode("utf-16-le")
        path_buffer = sub + b"\0\0" + prt + b"\0\0"
        data = struct.pack("<HHHH", 0, len(sub), len(sub) + 2, len(prt)) + path_buffer
        buf = struct.pack("<IHH", 0xA0000003, len(data), 0) + data
        out = wintypes.DWORD()
        ok = _k.DeviceIoControl(h, 0x000900A4, buf, len(buf), None, 0, ctypes.byref(out), None)
        return 0 if ok else ctypes.get_last_error()
    finally:
        _k.CloseHandle(h)


class Exclusive:
    """A handle on a file that denies every sharing (reads by others fail with 32)."""

    def __init__(self, path: Path, share: int = 0):
        self.h = _k.CreateFileW(str(lp(path)), 0x80000000, share, None, 3, 0, None)
        if self.h in (None, INVALID):
            raise OSError(ctypes.get_last_error(), "couldn't hold", str(path))

    def close(self):
        if self.h:
            _k.CloseHandle(self.h)
            self.h = None


# The interpreter itself, never the venv's python.exe: on Windows that is a launcher that starts
# the real interpreter as a second process, so killing it would leave the real child running
# (and holding its handles and locks). The child needs only the standard library.
PYTHON = getattr(sys, "_base_executable", sys.executable)


def child_env(lib: Path) -> dict:
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([str(SCRIPTS), str(HERE)])
    env["FSGUARD_CHILD_LIBRARY"] = str(lib)
    # The venv's packages (pypdf, ...) for a child that imports production modules: added by
    # the child itself with site.addsitedir (still one process, so a kill is real)
    import site

    env["FSGUARD_CHILD_SITE"] = os.pathsep.join(site.getsitepackages())
    return env


def run_until(lib: Path, scenario: str, *args: str, timeout: float = 60) -> subprocess.Popen:
    """Start tests/fsguard_child.py with a scenario; return once it printed READY (it then
    blocks at its hook point)."""
    proc = subprocess.Popen(
        [PYTHON, "-u", str(HERE / "fsguard_child.py"), scenario,
         *args], env=child_env(lib), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True,
    )  # fmt: skip
    deadline = time.monotonic() + timeout
    line = ""
    while time.monotonic() < deadline:
        line = proc.stdout.readline()
        if line.strip() == "READY":
            return proc
        if not line and proc.poll() is not None:
            break
    proc.kill()
    out, err = proc.communicate(timeout=10)
    raise AssertionError(f"child never got READY (last {line!r}): {out}\n{err}")


def kill(proc: subprocess.Popen) -> None:
    """A real process kill (TerminateProcess on the Python process itself)."""
    proc.kill()
    proc.wait(timeout=30)
    for stream in (proc.stdout, proc.stderr):
        if stream:
            stream.close()


def release(proc: subprocess.Popen, timeout: float = 120) -> str:
    """Let a blocked child go on (it reads one line from stdin) and wait for it to finish."""
    out, err = proc.communicate("GO" + os.linesep, timeout=timeout)
    assert proc.returncode == 0, err
    return out


def run_to_end(lib: Path, scenario: str, *args: str, timeout: float = 120) -> str:
    done = subprocess.run(
        [PYTHON, "-u", str(HERE / "fsguard_child.py"), scenario, *args],
        env=child_env(lib), capture_output=True, text=True, timeout=timeout,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    return done.stdout


def ops_records(lib: Path) -> dict:
    """The operations folder's records and temps (lock files, which hold no content and are
    created on a lock's first use, left out)."""
    return {n: v for n, v in ops_snapshot(lib).items() if not n.endswith(".lock")}


def second_volume(here: Path):
    """A fresh folder on another verified local NTFS volume, or None. Never trusted from a
    drive letter: both places are bound with P1 (bind_local_ntfs) and must differ in vol64
    and volume GUID. $MYLIBRARY_CROSS_VOLUME_ROOT names the place to use (CI provisions a
    disposable VHDX for it); without it, other fixed drive letters are probed."""
    import string
    import uuid

    import platform_services as ps

    mine = ps.bind_local_ntfs(here)
    configured = os.environ.get("MYLIBRARY_CROSS_VOLUME_ROOT")
    roots = (
        [Path(configured)]
        if configured
        else [Path(f"{c}:\\") for c in string.ascii_uppercase if Path(f"{c}:\\").exists()]
    )
    for root in roots:
        try:
            theirs = ps.bind_local_ntfs(root)
        except OSError:
            continue
        if theirs.vol64 == mine.vol64 or theirs.guid_root == mine.guid_root:
            continue
        folder = root / f"myLibrary-xvol-{uuid.uuid4().hex[:12]}"
        try:
            folder.mkdir()
        except OSError:
            continue
        return folder
    return None


def require_second_volume(here: Path):
    """second_volume(), or: fail under MYLIBRARY_REQUIRE_CROSS_VOLUME=1 (the mandatory CI
    gate), else skip with the reason (the gate stays open)."""
    import pytest

    folder = second_volume(here)
    if folder is None:
        why = ("no second writable, verified local NTFS volume"
               + (f" at $MYLIBRARY_CROSS_VOLUME_ROOT={os.environ['MYLIBRARY_CROSS_VOLUME_ROOT']}"
                  if os.environ.get("MYLIBRARY_CROSS_VOLUME_ROOT") else ""))  # fmt: skip
        if os.environ.get("MYLIBRARY_REQUIRE_CROSS_VOLUME") == "1":
            pytest.fail(f"MYLIBRARY_REQUIRE_CROSS_VOLUME=1, but {why}: the mandatory real "
                        "cross-volume gate can't run", pytrace=False)  # fmt: skip
        pytest.skip(f"NOT EXECUTED: {why}; the real cross-volume gate stays open")
    return folder
