"""B46 Batch 2, R5-R7, R27: the replacement transaction (and its recovery) killed for real
(TerminateProcess) at each durable boundary; recovery (the replacement resolver registered by
the test) then settles it, and a further pass changes nothing (zero publications)."""

import os
import subprocess
import time

import fsguard as fg
import pytest
from fsguard_support import HERE, PYTHON, child_env, kill, lp, ops_dir
from test_pdf_replacement_txn import (
    NAME,
    ORIGINAL,
    archived,
    live_or_none,
    rebuilt,
    records,
    recover,
    register,
    staging,
)


def run_until(lib, mode, point, match="", nth=1):
    proc = subprocess.Popen(
        [PYTHON, "-u", str(HERE / "batch2_child.py"), mode, point, match, str(nth)],
        env=child_env(lib),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        line = proc.stdout.readline()
        if line.strip() == "READY":
            return proc
        if not line and proc.poll() is not None:
            break
    proc.kill()
    out, err = proc.communicate(timeout=10)
    raise AssertionError(f"child never got READY at {point}: {out}\n{err}")


@pytest.fixture
def lib(tmp_path):
    lib = tmp_path / "lib"
    (lp(lib) / "books").mkdir(parents=True)
    (lp(lib) / "books" / NAME).write_bytes(ORIGINAL)
    register(lib)
    return lib


def settle(lib) -> list:
    reports = [recover(lib) for _ in range(2)]
    before = fg.PUBLICATIONS["count"]
    reports.append(recover(lib))
    assert fg.PUBLICATIONS["count"] == before, reports[-1].messages  # stable
    return reports


ORIGINAL_BACK = ORIGINAL
CASES = [  # (mode, point, match, nth, expected live bytes)
    ("txn", "_after_intent", "", 1, ORIGINAL),
    ("txn", "_before_rename", "", 1, ORIGINAL),  # preserve announced, not renamed
    ("txn", "_after_rename", "", 1, ORIGINAL),  # preserved, not verified: rollback first
    ("txn", "replace:after_preserve", "", 1, ORIGINAL),
    ("txn", "_before_rename", "", 2, ORIGINAL),  # install announced, not renamed
    ("txn", "_after_rename", "", 2, None),  # installed, not verified: completed
    ("txn", "replace:after_installed", "", 1, None),
    ("txn", "replace:settling", "", 1, None),
    ("txn", "replace:before_delete", "", 1, None),  # cleanup authorized, nothing deleted
    ("txn", "replace:after_delete", "", 1, None),  # deleted, result not recorded
    ("txn", "replace:before_terminal", "", 1, None),
    ("txn", "replace:before_retire", "", 1, None),
    ("rollback", "_before_rename", "", 3, ORIGINAL),  # R27: the return announced, not done
    ("rollback", "_after_rename", "", 2, ORIGINAL),  # returned, not verified
]


@pytest.mark.parametrize("mode,point,match,nth,expected", CASES,
                         ids=[f"{c[0]}-{c[1]}-{c[3]}" for c in CASES])  # fmt: skip
def test_r5_r6_killed_at_each_boundary_then_recovered_stably(
    lib, mode, point, match, nth, expected
):
    proc = run_until(lib, mode, point, match, nth)
    kill(proc)
    settle(lib)
    want = rebuilt(ORIGINAL) if expected is None else expected
    assert live_or_none(lib) == want
    holders = [b for b in [live_or_none(lib), *archived(lib).values()] if b == ORIGINAL]
    assert len(holders) == 1  # the original exists exactly once
    assert records(lib) == []  # settled and retired
    assert staging(lib) == []  # every staged object accounted for and removed


def test_killed_before_intent_leaves_only_an_orphan_attempt_folder(lib):
    proc = run_until(lib, "txn", "replace:before_intent")
    kill(proc)
    settle(lib)
    assert live_or_none(lib) == ORIGINAL and records(lib) == [] and archived(lib) == {}
    assert len(staging(lib)) == 1  # retained, never deleted without a record (OD-14)


@pytest.mark.parametrize("point,nth", [("_after_rename", 1), ("_before_rename", 1),
                                       ("_after_intent", 1)])  # fmt: skip
def test_r7_recovery_itself_killed_then_completed(lib, point, nth):
    proc = run_until(lib, "txn", "_after_rename", "", 1)  # preserved, not verified
    kill(proc)
    rec = run_until(lib, "recover", point, "", nth)  # the rollback, killed inside recovery
    kill(rec)
    settle(lib)
    assert live_or_none(lib) == ORIGINAL and records(lib) == []
    assert archived(lib) == {} and staging(lib) == []


def test_r18_recovery_leaves_an_active_writer_alone(lib):
    proc = run_until(lib, "txn", "replace:after_installed")  # holds DocTxnLock and LIVE_GAP
    try:
        before = {n: (ops_dir(lib) / n).read_bytes() for n in records(lib)}
        with pytest.raises(fg.GapTimeout):
            old = fg.GAP_WAIT
            fg.GAP_WAIT = 0.5
            try:
                recover(lib)
            finally:
                fg.GAP_WAIT = old
        assert {n: (ops_dir(lib) / n).read_bytes() for n in records(lib)} == before
    finally:
        out, err = proc.communicate("GO" + os.linesep, timeout=120)
    assert "RESULT committed" in out, err
    assert live_or_none(lib) == rebuilt(ORIGINAL) and records(lib) == []
