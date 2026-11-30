"""B46 Phase 0, Codex Round 2 corrections (implementation revision 3): H1 the exact
session-issued handle binding, H2 a record controller paired with another library's gap, H3
reverse lock acquisition at the public placement entry points (deterministic two threads), H4
malformed state fields, M1 recovery evidence held through settlement. Real Windows NTFS."""

import json
import os
import threading
import time

import fsguard as fg
import pytest
import safe_move as sm
import synthetic_txn as st
from fsguard_support import (
    DOC,
    DOC2,
    kill,
    make_library,
    ops_dir,
    ops_records,
    ops_snapshot,
    run_until,  # fmt: skip
    tree,
)
from test_safe_move import NOTE, STEM

pytestmark = pytest.mark.skipif(os.name != "nt", reason="B46 is Windows NTFS only")
PDF = "books/doe-2001-test.pdf"
TARGET = f"archive/notes/{STEM}/ch01-intro.md"
README = f"notes/{STEM}/README.md"


@pytest.fixture
def lib(tmp_path):
    lib = make_library(tmp_path)
    with fg.Operations(lib):
        pass
    yield lib
    fg.HOOKS.clear()
    st.HOOKS.clear()


def records(lib) -> list[str]:
    return sorted(n for n in os.listdir(ops_dir(lib)) if fg.parse_record_name(n))


def stable(lib):
    before = (ops_snapshot(lib), tree(lib))
    rep = sm.recover(lib, st.RESOLVERS)
    assert rep.mutations == 0, rep.messages
    assert (ops_snapshot(lib), tree(lib)) == before
    return rep


# --- H1: the exact handle the session issued ----------------------------------------------------


def test_h1_caller_created_source_binding_instance_is_refused(lib, tmp_path):
    outside = tmp_path / "outside.md"
    outside.write_bytes(b"not the library's")
    before = tree(lib)
    src = fg.open_source(str(outside), "file")
    try:
        with sm.placement_session(lib) as sess:
            # a real SourceBinding, made by the caller with plausible fields
            src.binding = sm.SourceBinding(sess, src.identity.dos_path, ["notes", STEM], src.name)
            res = sess.archive_move(src, ["notes", STEM])
    finally:
        src.close()
    assert res.outcome == "refused" and res.reason == "changed"
    assert ops_records(lib) == {} and tree(lib) == before
    assert outside.read_bytes() == b"not the library's"


def test_h1_legitimate_binding_transplanted_to_another_handle_is_refused(lib, tmp_path):
    outside = tmp_path / "outside.md"
    outside.write_bytes(b"outside")
    before = tree(lib)
    stranger = fg.open_source(str(outside), "file")
    try:
        with sm.placement_session(lib) as sess:
            legit = sess.open_source(lib / README)
            try:
                issued = sess.binding_of(legit)
                assert isinstance(issued, sm.SourceBinding)  # the real, issued instance
                stranger.binding = issued  # transplanted onto another handle's object
                res = sess.archive_move(stranger, ["notes", STEM])
                sess._issued[stranger.handle] = issued  # even under the other handle
                res_registry = sess.archive_move(stranger, ["notes", STEM])
                del sess._issued[stranger.handle]
                other = sess.open_source(lib / NOTE)
                try:
                    sess._issued[other.handle] = issued  # onto another library handle
                    res2 = sess.archive_move(other, ["notes", STEM])
                finally:
                    sm.close_source(other)
            finally:
                sm.close_source(legit)
    finally:
        stranger.close()
    assert res.outcome == res_registry.outcome == res2.outcome == "refused"
    assert ops_records(lib) == {} and tree(lib) == before
    assert outside.read_bytes() == b"outside"


def test_h1_issued_binding_still_works_and_follows_its_handle(lib):
    with sm.placement_session(lib) as sess:
        src = sess.open_source(lib / NOTE)
        try:
            out = sess.archive_move(src, ["notes", STEM])
            back = sess.place_by_handle(src, lib / "notes" / STEM, "ch01-intro.md")
        finally:
            sm.close_source(src)
    assert out.outcome == "moved" and back.outcome == "moved"
    assert (lib / NOTE).read_bytes() == b"# Intro\n"


# --- H2: the controller, the session and the placement must be one library -----------------------


def test_h2_controller_paired_with_another_librarys_gap_is_refused(lib, tmp_path):
    other = make_library(tmp_path / "second")
    with fg.Operations(other):
        pass
    op = fg.new_op()
    name = f"place-{DOC}-{op}.json"
    data = {"format": 1, "op": op, "kind": "place", "state": "INTENT", "doc_id": DOC}
    before = (ops_records(lib), ops_records(other))
    with fg.Operations(lib) as ops_a, fg.Operations(other) as ops_b:
        with fg.live_gap(ops_b) as gap_b:
            rec = fg.RecordCtl(ops_a, name, data, gap_b)
            with pytest.raises(fg.GapOwnership):
                rec.publish()
    assert (ops_records(lib), ops_records(other)) == before  # neither library changed


def test_h2_placement_with_another_librarys_gap_or_record_is_refused_before_intent(lib, tmp_path):
    other = make_library(tmp_path / "second")
    with fg.Operations(other):
        pass
    before = (ops_records(lib), ops_records(other), tree(lib), tree(other))
    with sm.placement_session(lib) as sess, fg.Operations(other) as ops_b:
        src = sess.open_source(lib / NOTE)
        try:
            with fg.live_gap(ops_b) as gap_b:  # (ARCHIVE_LOCK, then LIVE_GAP: in order)
                res = sess.archive_move(src, ["notes", STEM], gap=gap_b)
            op = fg.new_op()
            rec_b = fg.RecordCtl(ops_b, f"place-{op}.json", {"format": 1, "op": op,
                                 "kind": "place", "state": "INTENT"})  # fmt: skip
            res2 = sess.archive_move(src, ["notes", STEM], record=rec_b)
        finally:
            sm.close_source(src)
    assert res.outcome == "refused" and res2.outcome == "refused"
    assert (ops_records(lib), ops_records(other), tree(lib), tree(other)) == before


# --- H3: the lock order at the public entry points ------------------------------------------------


def test_h3_reverse_acquisition_is_rejected_without_waiting(lib, monkeypatch):
    """Deterministic two threads: B holds ARCHIVE_LOCK (paused in its preflight, before it
    needs LIVE_GAP); A holds LIVE_GAP and calls the public entry point. A must be rejected at
    once, before trying ARCHIVE_LOCK (which B holds); then B completes normally."""
    monkeypatch.setattr(fg, "GAP_WAIT", 5.0)  # (bounds the deadlock the old code had)
    (lib / "notes" / "a.md").write_bytes(b"a")
    b_in, b_go = threading.Event(), threading.Event()

    def pause_b(path):
        if not b_in.is_set():
            b_in.set()
            b_go.wait(30)

    fg.HOOKS["_before_hold"] = pause_b
    out = {}
    tb = threading.Thread(target=lambda: out.update(b=sm.archive_move(
        lib / NOTE, ["notes", STEM], library=lib)))  # fmt: skip
    tb.start()
    assert b_in.wait(30)
    fg.HOOKS.pop("_before_hold")
    results = []

    def thread_a():
        with fg.Operations(lib) as ops, fg.live_gap(ops) as gap:
            for kwargs in ({"gap": gap}, {}):  # an explicit gap, and a merely owned one
                start = time.monotonic()
                try:
                    sm.archive_move(lib / "notes" / "a.md", ["notes"], library=lib, **kwargs)
                    results.append(("returned", time.monotonic() - start))
                except fg.LockOrderViolation:
                    results.append(("rejected", time.monotonic() - start))
            for call in (lambda: sm.place_by_handle(lib / "notes" / "a.md", lib / "books",
                                                    "a.md", library=lib),
                         lambda: sm.recover(lib)):  # fmt: skip
                try:
                    call()
                    results.append(("returned", 0))
                except fg.LockOrderViolation:
                    results.append(("rejected", 0))

    ta = threading.Thread(target=thread_a)
    ta.start()
    ta.join(5)
    alive = ta.is_alive()
    b_go.set()
    tb.join(60)
    ta.join(60)
    assert not alive, "the gap owner waited for ARCHIVE_LOCK (reverse acquisition)"
    assert [r[0] for r in results] == ["rejected"] * 4
    assert all(r[1] < 1.0 for r in results)
    assert out["b"].outcome == "moved"
    assert (lib / "notes" / "a.md").read_bytes() == b"a"


def test_h3_reuse_inside_a_placement_session_that_took_the_locks_in_order(lib):
    with sm.placement_session(lib) as sess, fg.live_gap(sess.ops) as gap:
        src = sess.open_source(lib / NOTE)
        try:
            res = sess.archive_move(src, ["notes", STEM], gap=gap)
        finally:
            sm.close_source(src)
    assert res.outcome == "moved", res.detail


def test_h3_doc_lock_is_never_taken_under_archive_lock_or_live_gap(lib):
    with sm.placement_session(lib) as sess:
        # the public entry point refuses first (this thread already holds ARCHIVE_LOCK)
        with pytest.raises(sm.ReentrantPlacement):
            sm.archive_move(lib / NOTE, ["notes", STEM], library=lib, doc_id=DOC)
        with pytest.raises(fg.LockOrderViolation):
            fg.DocTxnLock(sess.ops, DOC).try_acquire()  # (ARCHIVE_LOCK is held here)
    with fg.Operations(lib) as ops, fg.live_gap(ops):
        with pytest.raises(fg.LockOrderViolation):
            fg.DocTxnLock(ops, DOC).acquire(timeout=1)
    assert ops_records(lib) == {}


# --- H4: malformed state fields ------------------------------------------------------------------


def remove_record_after_commit(lib):
    st.Catalog(lib).put(DOC, {"slug": STEM, "file": PDF, "notes": f"notes/{STEM}/", "title": "T"})
    kill(run_until(lib, "remove", "t3:after_publish:COMMITTED", "", "1", DOC))
    (name,) = records(lib)
    return name, json.loads((ops_dir(lib) / name).read_text("utf-8"))


@pytest.mark.parametrize("where, bad", [("top", []), ("top", {}), ("top", 7), ("top", None),
                                        ("item", []), ("placement", ["FORWARD_VERIFIED"]),
                                        ("placement", {"x": 1})])  # fmt: skip
def test_h4_malformed_state_fields_are_refused_in_admission_and_recovery(lib, tmp_path, where, bad):
    name, data = remove_record_after_commit(lib)
    if where == "top":
        data["state"] = bad
    elif where == "item":
        data["items"][0]["state"] = bad
    else:
        data["items"][0]["placement"]["state"] = bad
    with fg.Operations(lib) as ops, fg.live_gap(ops) as gap:
        gap.publish(name, data)
    stored = (ops_dir(lib) / name).read_bytes()
    problem = fg.validate_record(name, data, "ok")  # controlled: a reason, no exception
    assert isinstance(problem, str) and problem
    with fg.Operations(lib) as ops:
        for doc in (DOC, DOC2):
            with pytest.raises(fg.NotAdmitted) as e:
                with fg.admitted_pdf_open(ops, doc, str(lib / "archive" / PDF),
                                          catalog=st.Catalog(lib)):  # fmt: skip
                    pass
            assert e.value.reason == "operations-damaged"  # malformed: every PDF closed
    with pytest.raises(st.BackupRefused):
        st.synthetic_backup(lib, tmp_path / "b.zip", catalog=st.Catalog(lib))
    before = tree(lib)
    rep = sm.recover(lib, st.RESOLVERS)
    assert rep.kept == [name] and rep.retired == [] and rep.mutations == 0
    assert (ops_dir(lib) / name).read_bytes() == stored and tree(lib) == before


@pytest.mark.parametrize("bad", [[], {"a": 1}, 3])
def test_h4_malformed_place_record_state(lib, bad):
    op = fg.new_op()
    name = f"place-{op}.json"
    with fg.Operations(lib) as ops:
        fg.durable_record(ops, name, {"format": 1, "op": op, "kind": "place", "state": bad})
    assert fg.validate_record(name, json.loads((ops_dir(lib) / name).read_text("utf-8")), "ok")
    rep = sm.recover(lib)
    assert rep.kept == [name] and rep.mutations == 0


# --- M1: recovery evidence held through settlement -----------------------------------------------


def crashed_after_rename(lib) -> str:
    kill(run_until(lib, "place", "_after_rename", "", "1", NOTE, "notes", STEM))
    (name,) = records(lib)
    return name


def test_m1_object_replaced_between_enumeration_and_settlement_is_not_settled(lib, tmp_path):
    name = crashed_after_rename(lib)

    def replace(name, where):
        os.rename(lib / TARGET, tmp_path / "moved-away.md")
        (lib / TARGET).write_bytes(b"an impostor at the same path")

    fg.HOOKS["recovery:after_locate"] = replace
    rep = sm.recover(lib)
    fg.HOOKS.pop("recovery:after_locate")
    data = json.loads((ops_dir(lib) / name).read_text("utf-8"))
    assert rep.retired == [] and data["state"] != "FORWARD_VERIFIED"
    assert (lib / TARGET).read_bytes() == b"an impostor at the same path"


def test_m1_hard_link_added_between_enumeration_and_settlement(lib, tmp_path):
    name = crashed_after_rename(lib)
    fg.HOOKS["recovery:after_locate"] = lambda name, where: os.link(
        lib / TARGET, tmp_path / "late-link.md"
    )
    rep = sm.recover(lib)
    fg.HOOKS.pop("recovery:after_locate")
    assert rep.retired == [] and records(lib) == [name]
    os.remove(tmp_path / "late-link.md")
    assert sm.recover(lib).retired == [name]


def test_m1_the_held_object_cannot_change_while_settling(lib, tmp_path):
    name = crashed_after_rename(lib)
    errors = []

    def attack(where):
        for fn in (lambda: os.rename(lib / TARGET, tmp_path / "x.md"),
                   lambda: open(lib / TARGET, "ab")):  # fmt: skip
            try:
                fn()
                errors.append("allowed")
            except OSError as e:
                errors.append(e.winerror or e.errno)

    fg.HOOKS["recovery:before_settle_publish"] = attack
    rep = sm.recover(lib)
    fg.HOOKS.pop("recovery:before_settle_publish")
    assert errors == [32, 13]  # held: no rename, no writer
    assert rep.retired == [name] and (lib / TARGET).read_bytes() == b"# Intro\n"
    stable(lib)


def test_h3_live_gap_is_never_taken_under_preservation_map(lib):
    with fg.Operations(lib) as ops:
        with fg.preservation_map(ops):
            with pytest.raises(fg.LockOrderViolation):
                with fg.live_gap(ops, timeout=1):
                    pass
            with pytest.raises(fg.LockOrderViolation):
                sm.archive_move(lib / NOTE, ["notes", STEM], library=lib)
        with fg.live_gap(ops, timeout=1), fg.preservation_map(ops, timeout=1):
            pass  # (the approved order)
    assert ops_records(lib) == {}
