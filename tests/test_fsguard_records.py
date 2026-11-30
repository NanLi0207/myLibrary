"""B46 Phase 0: P11 publication outcomes, P11o lock ownership (GapSession), DocTxnLock (P13),
cross-process ownership with real process kills, and the static rules G1, G2 and GL4."""

import json
import os
import re
import threading
from pathlib import Path

import fsguard as fg
import platform_services as ps
import pytest
from fsguard_support import DOC, kill, make_library, ops_dir, release, run_until

pytestmark = pytest.mark.skipif(os.name != "nt", reason="B46 is Windows NTFS only")
SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def _record(op, state="INTENT"):
    return {"format": 1, "op": op, "kind": "place", "state": state}


def _temps(ops_dir: Path) -> list[str]:
    return sorted(n for n in os.listdir(ops_dir) if fg.REMNANT_RE.match(n))


@pytest.fixture
def ops(tmp_path):
    lib = make_library(tmp_path)
    with fg.Operations(lib) as o:
        o.lib = lib
        o.dir = ops_dir(lib)
        yield o


# --- P11 lifecycle and outcomes -------------------------------------------------------------------


def test_p11_publishes_whole_record_and_leaves_no_temp(ops):
    op = fg.new_op()
    name = f"place-{op}.json"
    fg.durable_record(ops, name, _record(op))
    fg.durable_record(ops, name, _record(op, "FORWARD_ATTEMPTED"))  # replaces
    assert json.loads((ops.dir / name).read_text("utf-8"))["state"] == "FORWARD_ATTEMPTED"
    assert _temps(ops.dir) == []


def test_p11_failure_while_writing_is_not_published_and_cleaned(ops, monkeypatch):
    op = fg.new_op()
    name = f"place-{op}.json"
    fg.durable_record(ops, name, _record(op))
    before = (ops.dir / name).read_bytes()
    monkeypatch.setitem(fg.HOOKS, "p11:after_write", lambda **c: (_ for _ in ()).throw(
        OSError("disk full")))  # fmt: skip
    with pytest.raises(fg.RecordNotWritten) as e:
        fg.durable_record(ops, name, _record(op, "FORWARD_ATTEMPTED"))
    assert e.value.outcome == fg.NOT_PUBLISHED
    assert e.value.cleanup == {"requested": True, "pending_confirmed": True, "closed": True,
                               "removal": "verified"}  # fmt: skip
    assert (ops.dir / name).read_bytes() == before
    assert _temps(ops.dir) == []


def test_p11_definite_rename_error_verified_unpublished(ops, monkeypatch):
    op = fg.new_op()
    name = f"place-{op}.json"

    def refuse(handle, target, flags):
        raise ps.NativeError("FileRenameInfoEx", 5)

    monkeypatch.setattr(ps.WIN, "set_rename_ex", refuse)
    with pytest.raises(fg.RecordNotWritten) as e:
        fg.durable_record(ops, name, _record(op))
    assert e.value.outcome == fg.NOT_PUBLISHED
    assert e.value.cleanup["removal"] == "verified"
    assert os.listdir(ops.dir) == []


def _order_spy(monkeypatch):
    """Wraps SetFileInformationByHandle's rename and disposition calls, recording their order."""
    calls = []
    real_d, real_r = ps.WIN.set_disposition, ps.WIN.set_rename_ex
    monkeypatch.setattr(
        ps.WIN, "set_disposition", lambda h, d: (calls.append(("disposition", d)), real_d(h, d))[1]
    )
    monkeypatch.setattr(
        ps.WIN, "set_rename_ex", lambda h, t, f: (calls.append(("rename",)), real_r(h, t, f))[1]
    )
    return calls  # fmt: skip


@pytest.mark.parametrize("step", ["p11:after_rename", "p11:after_flush"])
def test_p11_failure_after_replacement_is_published_then_failed(ops, monkeypatch, step):
    """PO2/PO4/PO5's primitive: after step 5 nothing is done to the object; no disposition
    call ever follows the rename; the record at its name holds the intended bytes."""
    op = fg.new_op()
    name = f"place-{op}.json"
    calls = _order_spy(monkeypatch)
    monkeypatch.setitem(fg.HOOKS, step, lambda **c: (_ for _ in ()).throw(OSError("flush")))
    data = _record(op, "FORWARD_ATTEMPTED")
    with pytest.raises(fg.RecordNotWritten) as e:
        fg.durable_record(ops, name, data)
    assert e.value.outcome == fg.PUBLISHED_THEN_FAILED
    assert calls.index(("rename",)) == len(calls) - 1  # no disposition after the rename
    assert (ops.dir / name).read_bytes() == fg.encode(data)
    assert _temps(ops.dir) == []


def test_p11_rename_raising_with_unknown_effect_is_uncertain(ops, monkeypatch):
    """PO6's primitive: step 5 raises (not a Windows answer) and the follow-up queries fail."""
    op = fg.new_op()
    name = f"place-{op}.json"
    calls = _order_spy(monkeypatch)

    def boom(h, t, f):
        calls.append(("rename",))
        monkeypatch.setattr(
            ps.WIN,
            "final_path",
            lambda h, f: (_ for _ in ()).throw(ps.NativeError("GetFinalPathNameByHandleW", 6)),
        )  # (the follow-up queries fail)
        raise RuntimeError("unknown effect")

    monkeypatch.setattr(ps.WIN, "set_rename_ex", boom)
    with pytest.raises(fg.RecordNotWritten) as e:
        fg.durable_record(ops, name, _record(op))
    monkeypatch.undo()
    assert e.value.outcome == fg.UNCERTAIN
    assert calls[-1] == ("rename",)  # no cleanup attempted afterwards
    remnants = _temps(ops.dir)
    assert len(remnants) == 1 and not (ops.dir / name).exists()  # the populated temp is kept


def test_p11_refuses_names_that_are_not_records(ops):
    with pytest.raises(ValueError):
        fg.durable_record(ops, "notes.md", {})


# --- P11o: GapSession (GL2, GL3) ------------------------------------------------------------------


def test_gl2_owner_thread_cannot_acquire_or_publish_pdf_records_again(ops):
    op = fg.new_op()
    pdf_record = f"place-{DOC}-{op}.json"
    with fg.live_gap(ops):
        with pytest.raises(fg.ReentrantGap):
            fg.durable_record(ops, pdf_record, {**_record(op), "doc_id": DOC})
        with pytest.raises(fg.ReentrantGap):
            with fg.live_gap(ops):
                pass
        fg.durable_record(ops, f"place-{op}.json", _record(op))  # not PDF-scoped: allowed
    assert not (ops.dir / pdf_record).exists()


def test_gl3_publish_from_another_thread_or_a_closed_session_is_refused(ops):
    op = fg.new_op()
    name = f"place-{DOC}-{op}.json"
    errors = []
    with fg.live_gap(ops) as gap:
        t = threading.Thread(target=lambda: errors.append(
            pytest.raises(fg.GapOwnership, gap.publish, name, {})))  # fmt: skip
        t.start()
        t.join(10)
    assert len(errors) == 1
    with pytest.raises(fg.GapOwnership):
        gap.publish(name, {**_record(op), "doc_id": DOC})
    assert not (ops.dir / name).exists()


def test_durable_record_takes_the_gap_itself_for_a_pdf_record(ops):
    op = fg.new_op()
    before = fg.GAP_ACQUISITIONS["count"]
    fg.durable_record(ops, f"place-{DOC}-{op}.json", {**_record(op), "doc_id": DOC})
    assert fg.GAP_ACQUISITIONS["count"] == before + 1
    assert not fg.owns_gap(ops)


def test_live_gap_serializes_threads(ops):
    order = []
    inside = threading.Event()
    go = threading.Event()

    def first():
        with fg.live_gap(ops):
            order.append("first in")
            inside.set()
            go.wait(10)
            order.append("first out")

    def second():
        inside.wait(10)
        with fg.live_gap(ops):
            order.append("second in")

    a, b = threading.Thread(target=first), threading.Thread(target=second)
    a.start()
    b.start()
    inside.wait(10)
    go.set()
    a.join(10)
    b.join(10)
    assert order == ["first in", "first out", "second in"]


# --- cross-process ownership, released by a real kill ---------------------------------------------


def test_live_gap_cross_process_ownership_and_release_at_process_death(ops):
    child = run_until(ops.lib, "gap-hold")
    try:
        with pytest.raises(fg.GapTimeout):
            with fg.live_gap(ops, timeout=0.3):
                pass
    finally:
        kill(child)
    with fg.live_gap(ops, timeout=5):  # the OS released the dead owner's byte lock
        pass


def test_live_gap_cross_process_released_normally(ops):
    child = run_until(ops.lib, "gap-hold")
    with pytest.raises(fg.GapTimeout):
        with fg.live_gap(ops, timeout=0.2):
            pass
    release(child)
    with fg.live_gap(ops, timeout=5):
        pass


def test_p13_doc_lock_tells_an_active_owner_from_a_crashed_one(ops):
    child = run_until(ops.lib, "doclock-hold", DOC)
    lock = fg.DocTxnLock(ops, DOC)
    try:
        assert lock.try_acquire() is False  # active
    finally:
        kill(child)
    assert lock.try_acquire() is True  # crashed: granted
    lock.release()


def test_p13_doc_lock_in_process(ops):
    lock = fg.DocTxnLock(ops, DOC)
    lock.acquire()
    other = []
    t = threading.Thread(target=lambda: other.append(fg.DocTxnLock(ops, DOC).try_acquire()))
    t.start()
    t.join(10)
    assert other == [False]
    with pytest.raises(fg.ReentrantLock):
        fg.DocTxnLock(ops, DOC).try_acquire()
    lock.release()
    assert fg.DocTxnLock(ops, DOC).try_acquire() is True
    fg._doc_owner.clear()
    fg._doc_locks.clear()


def test_exception_inside_live_gap_releases_both_locks(ops):
    with pytest.raises(KeyError):
        with fg.live_gap(ops):
            raise KeyError("x")
    assert not fg.owns_gap(ops)
    with fg.live_gap(ops, timeout=1):
        pass


# --- P11 crash windows (real kill) ----------------------------------------------------------------


def test_pc5_killed_before_the_disposition_leaves_an_empty_temp(ops):
    op = fg.new_op()
    name = f"place-{op}.json"
    kill(run_until(ops.lib, "p11", "p11:after_create", name))
    temps = _temps(ops.dir)
    assert len(temps) == 1 and temps[0].startswith(f".{name}.")
    assert (ops.dir / temps[0]).stat().st_size == 0
    assert not (ops.dir / name).exists()


def test_killed_while_the_disposition_is_set_leaves_nothing(ops):
    op = fg.new_op()
    name = f"place-{op}.json"
    kill(run_until(ops.lib, "p11", "p11:after_write", name))
    assert _temps(ops.dir) == [] and not (ops.dir / name).exists()


def test_pr1_killed_after_clearing_the_disposition_leaves_a_populated_temp(ops):
    op = fg.new_op()
    name = f"place-{op}.json"
    fg.durable_record(ops, name, _record(op))
    committed = (ops.dir / name).read_bytes()
    kill(run_until(ops.lib, "p11", "p11:after_clear", name))
    temps = _temps(ops.dir)
    assert len(temps) == 1
    assert json.loads((ops.dir / temps[0]).read_text("utf-8"))["op"] == op
    assert (ops.dir / name).read_bytes() == committed  # never promoted


def test_killed_after_publication_leaves_the_committed_record(ops):
    op = fg.new_op()
    name = f"place-{op}.json"
    kill(run_until(ops.lib, "p11", "p11:after_rename", name))
    assert _temps(ops.dir) == []
    assert json.loads((ops.dir / name).read_text("utf-8"))["op"] == op


# --- static rules ---------------------------------------------------------------------------------


def _calls(pattern: str) -> list[tuple[str, str]]:
    out = []
    for path in sorted(SCRIPTS.glob("*.py")):
        for line in path.read_text("utf-8").splitlines():
            if re.search(pattern, line) and not line.lstrip().startswith("#"):
                out.append((path.name, line.strip()))
    return out


def test_gl4_every_record_publication_goes_through_gap_publish_or_durable_record():
    uses = _calls(r"_p11_publish\(")
    assert [u for u in uses if not u[1].startswith("def ")] == [
        ("fsguard.py", "_p11_publish(self.ops, name, data if isinstance(data, bytes) else "
                       "encode(data))"),
        ("fsguard.py", "_p11_publish(ops, name, data if isinstance(data, bytes) else "
                       "encode(data))"),
    ]  # fmt: skip


def test_g2_handle_renames_only_inside_the_placement_sequence():
    assert [u for u in _calls(r"\bset_rename\(") if "def set_rename" not in u[1]] == [
        ("fsguard.py", "_api().set_rename(src.handle, ps.long_path(target))")]  # fmt: skip
    callers = [u for u in _calls(r"rename_by_handle\(") if not u[1].startswith("def ")]
    assert callers == [("safe_move.py", "fg.rename_by_handle(src, leaf, name)")]
    text = (SCRIPTS / "safe_move.py").read_text("utf-8")
    start = text.index("def _place_locked(")
    end = text.index("\ndef ", start + 1)
    assert "fg.rename_by_handle(src, leaf, name)" in text[start:end]


def test_g1_no_path_rename_replace_or_move_in_the_foundation():
    for name in ("fsguard.py", "safe_move.py"):
        text = (SCRIPTS / name).read_text("utf-8")
        assert not re.search(r"os\.rename\(|os\.replace\(|shutil\.move\(|\.rename\(", text), name
        assert not re.search(r"shutil\.copy|os\.unlink\(|os\.remove\(|rmtree", text), name


def test_preservation_map_lock_is_exclusive_and_not_reentrant(ops):
    with fg.live_gap(ops), fg.preservation_map(ops):  # (the lock order: LIVE_GAP, then this)
        with pytest.raises(fg.ReentrantLock):
            with fg.preservation_map(ops):
                pass
        other = []

        def try_it():
            try:
                with fg.preservation_map(ops, timeout=0.2):
                    other.append("got it")
            except fg.GapTimeout:
                other.append("waited")

        t = threading.Thread(target=try_it)
        t.start()
        t.join(10)
        assert other == ["waited"]
    with fg.preservation_map(ops, timeout=1):
        pass
