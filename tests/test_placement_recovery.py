"""B46 Phase 0: crash points of a placement killed for real (TerminateProcess on the child's
interpreter) and recovery (safe_move.recover): X1-X6, PC6, RR1-RR6, M8g. Each recovery is run
at least twice; the last pass must change nothing (operations folder and tree byte-identical)."""

import json
import os
from pathlib import Path

import fsguard as fg
import pytest
import safe_move as sm
from fsguard_support import DOC, kill, make_library, ops_snapshot, run_until, tree
from test_safe_move import NOTE, STEM, FailPublication, FakeEscape

pytestmark = pytest.mark.skipif(os.name != "nt", reason="B46 is Windows NTFS only")
TARGET = f"archive/notes/{STEM}/ch01-intro.md"


@pytest.fixture
def lib(tmp_path):
    return make_library(tmp_path)


def records(lib) -> list[str]:
    return [n for n in ops_snapshot(lib) if fg.parse_record_name(n)]


def stable(lib) -> sm.RecoveryReport:
    """One more recovery pass that must change nothing at all."""
    before_ops, before_tree = ops_snapshot(lib), tree(lib)
    rep = sm.recover(lib)
    assert rep.mutations == 0, rep.messages
    assert ops_snapshot(lib) == before_ops and tree(lib) == before_tree
    return rep


def crash_place(lib, point, nth=1, match=""):
    kill(run_until(lib, "place", point, match, str(nth), NOTE, "notes", STEM))


def no_guards(root: Path):
    assert list(root.rglob(".myLibrary-guard-*")) == []


# --- X1, X2, M8g ----------------------------------------------------------------------------------


@pytest.mark.parametrize("point", ["_after_guard", "_before_rename"])
def test_x1_killed_before_the_forward_rename(lib, point):
    before = tree(lib)
    crash_place(lib, point)
    no_guards(lib)  # M8g: the OS removed the guard with its process
    (rec,) = records(lib)
    rep = sm.recover(lib)
    assert rep.retired == [rec] and records(lib) == []
    assert (lib / NOTE).read_bytes() == b"# Intro\n"
    assert {k: v for k, v in tree(lib).items() if not k.startswith("archive")} == before
    stable(lib)


def test_x2_killed_immediately_after_the_forward_rename(lib):
    crash_place(lib, "_after_rename")
    no_guards(lib)
    (rec,) = records(lib)
    assert json.loads(ops_snapshot(lib)[rec])["state"] == "FORWARD_ATTEMPTED"
    rep = sm.recover(lib)
    assert rep.retired == [rec]
    assert (lib / TARGET).read_bytes() == b"# Intro\n" and not (lib / NOTE).exists()
    stable(lib)


def test_m8g_killed_while_holding_the_guard_leaves_no_guard(lib):
    crash_place(lib, "_after_guard")
    no_guards(lib)


# --- X3-X6: escapes through a real junction -------------------------------------------------------


def crash_escape(lib, point, nth=1):
    out = lib.parent / "outside"
    out.mkdir(exist_ok=True)
    kill(run_until(lib, "escape", point, "", str(nth), str(out), NOTE, "notes", STEM))
    return out


def test_x3_killed_after_detecting_an_escape(lib):
    out = crash_escape(lib, "_before_compensate")
    (rec,) = records(lib)
    data = json.loads(ops_snapshot(lib)[rec])
    assert data["state"] == "ESCAPE_OBSERVED"
    assert (out / "ch01-intro.md").exists() and not (lib / NOTE).exists()
    rep = sm.recover(lib)
    assert rep.retired == [rec], rep.messages
    assert (lib / NOTE).read_bytes() == b"# Intro\n" and not (out / "ch01-intro.md").exists()
    stable(lib)


def test_x4_killed_during_compensation_before_the_return(lib):
    out = crash_escape(lib, "_before_rename", nth=2)  # the compensation's rename
    (rec,) = records(lib)
    assert json.loads(ops_snapshot(lib)[rec])["state"] == "COMPENSATION_ATTEMPTED"
    rep = sm.recover(lib)
    assert rep.retired == [rec], rep.messages
    assert (lib / NOTE).exists() and not (out / "ch01-intro.md").exists()
    stable(lib)


def test_x4_x5_killed_after_the_return_before_returned_verified(lib):
    out = crash_escape(lib, "_after_rename", nth=2)
    (rec,) = records(lib)
    assert json.loads(ops_snapshot(lib)[rec])["state"] == "COMPENSATION_ATTEMPTED"
    assert (lib / NOTE).exists() and not (out / "ch01-intro.md").exists()
    rep = sm.recover(lib)
    assert rep.retired == [rec]
    data_after = (lib / NOTE).read_bytes()
    assert data_after == b"# Intro\n"
    stable(lib)


@pytest.mark.parametrize("point, nth", [("_before_compensate", 1), ("_before_rename", 1),
                                        ("_after_rename", 1), ("p11:after_clear", 1)])  # fmt: skip
def test_x6_killed_during_recovery_itself(lib, point, nth):
    out = crash_escape(lib, "_before_compensate")
    kill(run_until(lib, "recover", point, "", str(nth)))
    no_guards(lib)
    rep = sm.recover(lib)
    assert records(lib) == [], rep.messages
    assert (lib / NOTE).exists() and not (out / "ch01-intro.md").exists()
    stable(lib)


# --- PC6, RR5 -------------------------------------------------------------------------------------


def test_pc6_killed_after_a_confirmed_mkdir_before_its_record(lib):
    # publications: INTENT, GUARD_BOUND (library root guard), the created folder's record
    kill(run_until(lib, "place", "p11:after_write", "", "3", NOTE, "notes", STEM))
    assert (lib / "archive").is_dir()
    (rec,) = records(lib)
    assert json.loads(ops_snapshot(lib)[rec])["destination"]["planned_dirs"] == [
        "archive", "notes", STEM]  # fmt: skip
    rep = sm.recover(lib)
    assert rep.retired == [rec]
    assert (lib / "archive").is_dir()  # created by this operation or another: never removed
    assert (lib / NOTE).exists()
    stable(lib)


def test_rr5_the_durable_state_lags_the_verified_move(lib, monkeypatch):
    FailPublication(monkeypatch, state="FORWARD_VERIFIED", outcome=fg.NOT_PUBLISHED)
    res = sm.archive_move(lib / NOTE, ["notes", STEM], library=lib)
    monkeypatch.undo()
    assert res.outcome == "uncertain" and res.reason == "record"
    (rec,) = records(lib)
    assert json.loads(ops_snapshot(lib)[rec])["state"] == "FORWARD_ATTEMPTED"
    rep = sm.recover(lib)
    assert rep.retired == [rec] and (lib / TARGET).exists()
    stable(lib)


# --- RR1, RR2 -------------------------------------------------------------------------------------


def escaped_and_kept(lib, monkeypatch, tmp_path):
    FakeEscape(monkeypatch, tmp_path / "elsewhere")
    monkeypatch.setitem(fg.HOOKS, "_before_compensate", lambda src, rec: (
        lib / NOTE).write_bytes(b"occupant"))  # fmt: skip
    res = sm.archive_move(lib / NOTE, ["notes", STEM], library=lib)
    monkeypatch.undo()
    assert res.outcome == "uncertain" and res.reason == "escaped"
    return tmp_path / "elsewhere" / "ch01-intro.md"


def test_rr1_recovery_returns_an_escaped_object(lib, monkeypatch, tmp_path):
    where = escaped_and_kept(lib, monkeypatch, tmp_path)
    os.remove(lib / NOTE)  # the occupant goes away
    rep = sm.recover(lib)
    assert len(rep.retired) == 1 and records(lib) == []
    assert (lib / NOTE).read_bytes() == b"# Intro\n" and not where.exists()
    stable(lib)


def test_rr2_recovery_with_the_original_slot_occupied(lib, monkeypatch, tmp_path):
    where = escaped_and_kept(lib, monkeypatch, tmp_path)
    rep = sm.recover(lib)
    assert rep.retired == [] and len(rep.kept) == 1
    assert any("can't be returned now" in m for m in rep.messages)
    assert where.read_bytes() == b"# Intro\n" and (lib / NOTE).read_bytes() == b"occupant"
    rep2 = stable(lib)
    assert any("can't be returned now" in m for m in rep2.messages)  # reported again


# --- RR3, RR4, RR6 --------------------------------------------------------------------------------


@pytest.mark.parametrize("content", [
    b"\xff\xfe not json", b'{"format": 1, "op": "', b'{"format": 99, "kind": "place"}',
    b'{"format": 1, "kind": "place", "state": "WEIRD", "op": "OPID"}',
    b'{"format": 1, "kind": "place", "state": "INTENT", "op": "' + b"0" * 32 + b'"}',
])  # fmt: skip
def test_rr3_bad_records_are_kept_and_reported(lib, content):
    op = fg.new_op()
    with fg.Operations(lib):
        pass
    path = lib / ".myLibrary" / "operations" / f"place-{op}.json"
    path.write_bytes(content.replace(b"OPID", op.encode()))
    before = tree(lib)
    for _ in range(2):
        rep = sm.recover(lib)
        assert rep.kept == [path.name] and rep.retired == []
        assert any(path.name in m and "kept" in m for m in rep.messages)
    assert path.read_bytes() == content.replace(b"OPID", op.encode())
    assert tree(lib) == before


def test_rr4_object_at_two_places_or_nowhere_is_unresolved(lib):
    crash_place(lib, "_after_rename")
    (rec,) = records(lib)
    os.link(lib / TARGET, lib / NOTE)  # the same object at two candidate places
    rep = sm.recover(lib)
    assert rep.kept == [rec] and json.loads(ops_snapshot(lib)[rec])["state"] == "UNRESOLVED"
    stable(lib)
    os.remove(lib / NOTE)
    os.remove(lib / TARGET)  # nowhere
    rep = sm.recover(lib)
    assert rep.kept == [rec]
    stable(lib)


def test_rr6_recovery_leaves_an_active_writers_record_alone(lib, monkeypatch):
    FailPublication(monkeypatch, state="FORWARD_ATTEMPTED", outcome=fg.PUBLISHED_THEN_FAILED)
    res = sm.archive_move(lib / "books" / "doe-2001-test.pdf", ["books"], library=lib, doc_id=DOC)
    monkeypatch.undo()
    assert res.reason == "record"
    (rec,) = records(lib)
    assert rec.startswith(f"place-{DOC}-")
    holder = run_until(lib, "doclock-hold", DOC)
    try:
        before = ops_snapshot(lib)
        rep = sm.recover(lib)
        assert rep.in_progress == [rec] and rep.mutations == 0
        assert any("in progress" in m for m in rep.messages)
        assert ops_snapshot(lib) == before
    finally:
        kill(holder)
    rep = sm.recover(lib)
    assert rep.retired == [rec]
