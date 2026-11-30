"""B46 Phase 0, Codex Round 1 corrections (implementation revision 2): H1 verified source
binding, H2 GapSession authorization, H3 the active writer's whole lifecycle (real two-process
tests; the owner's LIVE_GAP decision of 2026-11-30 for unscoped standalone placements), H4
record structure and terminal evidence, M1 link uniqueness in recovery, M2 nested publication
failures. Real Windows NTFS; real process kills."""

import json
import os
import shutil
import threading
import uuid
from pathlib import Path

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
    ops_snapshot,  # fmt: skip
    release,
    run_until,
    tree,
)
from test_safe_move import NOTE, STEM, FakeEscape

pytestmark = pytest.mark.skipif(os.name != "nt", reason="B46 is Windows NTFS only")
PDF = "books/doe-2001-test.pdf"
TARGET = f"archive/notes/{STEM}/ch01-intro.md"


@pytest.fixture
def lib(tmp_path):
    lib = make_library(tmp_path)
    with fg.Operations(lib):
        pass
    yield lib
    st.HOOKS.clear()
    fg.HOOKS.clear()


def opsdir(lib) -> Path:
    return ops_dir(lib)  # (the long form: L1)


def records(lib) -> list[str]:
    return sorted(n for n in os.listdir(opsdir(lib)) if fg.parse_record_name(n))


def stable(lib, resolvers=st.RESOLVERS):
    before = (ops_snapshot(lib), tree(lib))
    rep = sm.recover(lib, resolvers)
    assert rep.mutations == 0, rep.messages
    assert (ops_snapshot(lib), tree(lib)) == before
    return rep


def nothing_happened(lib, before_tree):
    assert ops_records(lib) == {}  # no INTENT, no record, no temp
    assert tree(lib) == before_tree  # no destination artifact, no payload moved


# --- H1: verified source binding ----------------------------------------------------------------


def test_h1_naked_outside_library_handle_is_refused(lib, tmp_path):
    outside = tmp_path / "outside.md"
    outside.write_bytes(b"not the library's")
    before = tree(lib)
    src = fg.open_source(str(outside), "file")
    try:
        with sm.placement_session(lib) as sess:
            res = sess.archive_move(src, ["notes", STEM])
    finally:
        src.close()
    assert res.outcome == "refused" and res.reason == "changed"
    assert "wasn't opened by this placement session" in res.detail
    nothing_happened(lib, before)
    assert outside.read_bytes() == b"not the library's"


def test_h1_handle_of_another_library_is_refused(lib, tmp_path):
    other = make_library(tmp_path / "second")
    before = tree(lib)
    with sm.placement_session(other) as sess_other:
        src = sess_other.open_source(other / NOTE)
        # a second session object for `lib` (ARCHIVE_LOCK is per process, so a real second
        # session can't run beside the first in this thread): the binding isn't its own
        with fg.Operations(lib) as ops:
            sess_lib = sm.Session(ops, lib)
            res = sess_lib.archive_move(src, ["notes", STEM])
        sm.close_source(src)
    assert res.outcome == "refused" and res.reason == "changed"
    nothing_happened(lib, before)
    assert (other / NOTE).exists()


def test_h1_stale_session_binding_is_refused(lib):
    before = tree(lib)  # (before the P5 handle: it lets no other opener in)
    with sm.placement_session(lib) as sess:
        src = sess.open_source(lib / NOTE)
    try:
        with sm.placement_session(lib) as sess2:
            res = sess2.archive_move(src, ["notes", STEM])
    finally:
        sm.close_source(src)
    assert res.outcome == "refused" and res.reason == "changed"
    nothing_happened(lib, before)


def test_h1_forged_binding_fields_prove_nothing(lib, tmp_path):
    outside = tmp_path / "outside.md"
    outside.write_bytes(b"x")
    src = fg.open_source(str(outside), "file")
    before = tree(lib)
    try:
        with sm.placement_session(lib) as sess:
            src.home_parts, src.location = ["notes", STEM], str(lib / NOTE)  # caller-supplied
            src.binding = {"session": sess, "location": src.identity.dos_path}  # not issued
            res = sess.archive_move(src, ["notes", STEM])
    finally:
        src.close()
    assert res.outcome == "refused"
    nothing_happened(lib, before)


def test_h1_valid_configured_alias(tmp_path):
    real = make_library(tmp_path / "real")
    shutil.move(real / "notes", tmp_path / "notes-elsewhere")
    os.system(f'mklink /J "{real / "notes"}" "{tmp_path / "notes-elsewhere"}" >nul')
    assert (real / "notes").is_junction()
    with sm.placement_session(real) as sess:
        src = sess.open_source(real / NOTE)
        try:
            res = sess.archive_move(src, ["notes", STEM])
            back = sess.place_by_handle(src, real / "notes" / STEM, "ch01-intro.md")
        finally:
            sm.close_source(src)
    assert res.outcome == "moved" and back.outcome == "moved", (res.detail, back.detail)
    assert (real / NOTE).read_bytes() == b"# Intro\n"


def test_h1_recorded_exceptional_recovery_path_is_bound_to_the_record(lib, monkeypatch,
                                                                     tmp_path):  # fmt: skip
    FakeEscape(monkeypatch, tmp_path / "elsewhere")
    monkeypatch.setitem(fg.HOOKS, "_before_compensate", lambda src, rec: (
        lib / NOTE).write_bytes(b"occupant"))  # fmt: skip
    res = sm.archive_move(lib / NOTE, ["notes", STEM], library=lib)
    monkeypatch.undo()
    assert res.reason == "escaped"
    escaped = tmp_path / "elsewhere" / "ch01-intro.md"
    os.remove(lib / NOTE)
    # another object now sits at the recorded escape path: it is not the record's object
    os.rename(escaped, tmp_path / "real-object.md")
    escaped.write_bytes(b"a stranger")
    rep = sm.recover(lib)
    assert rep.retired == [] and not (lib / NOTE).exists()
    assert escaped.read_bytes() == b"a stranger"
    os.remove(escaped)
    os.rename(tmp_path / "real-object.md", escaped)  # the recorded object is back there
    rep = sm.recover(lib)
    assert len(rep.retired) == 1 and (lib / NOTE).read_bytes() == b"# Intro\n"
    stable(lib)


# --- H2: GapSession authorization -----------------------------------------------------------------


def test_h2_direct_construction_and_forgery_authorize_nothing(lib):
    op = fg.new_op()
    name = f"place-{DOC}-{op}.json"
    with fg.Operations(lib) as ops:
        with pytest.raises(fg.GapOwnership):
            fg.GapSession(ops)
        forged = object.__new__(fg.GapSession)
        forged.ops, forged.owner, forged.open = ops, threading.get_ident(), True
        for call in (lambda: forged.publish(name, {}),
                     lambda: fg.reconcile_remnants(ops, forged, set()),
                     lambda: fg.check_operations(ops, forged, DOC)):  # fmt: skip
            with pytest.raises(fg.GapOwnership):
                call()
        with pytest.raises(fg.GapOwnership):
            fg.check_operations(ops, "not a session", DOC)
    assert not (opsdir(lib) / name).exists()


def test_h2_closed_stale_wrong_folder_and_cross_thread(lib, tmp_path):
    other = make_library(tmp_path / "second")
    with fg.Operations(lib) as ops, fg.Operations(other) as ops2:
        with fg.live_gap(ops) as gap:
            with pytest.raises(fg.GapOwnership):  # wrong operations folder
                fg.reconcile_remnants(ops2, gap, set())
            with pytest.raises(fg.GapOwnership):
                fg.check_operations(ops2, gap, DOC)
            errors = []

            def other_thread():
                for call in (lambda: gap.publish(f"place-{fg.new_op()}.json", {}),
                             lambda: fg.reconcile_remnants(ops, gap, set()),
                             lambda: fg.check_operations(ops, gap, DOC)):  # fmt: skip
                    try:
                        call()
                        errors.append("allowed")
                    except fg.GapOwnership:
                        errors.append("refused")

            t = threading.Thread(target=other_thread)
            t.start()
            t.join(10)
            assert errors == ["refused"] * 3
            # legitimate owned-session operations
            gap.publish(f"place-{DOC}-{fg.new_op()}.json", {"format": 1})
            assert fg.reconcile_remnants(ops, gap, set()).status in ("ok", "missing")
        stale = gap
        with fg.live_gap(ops) as fresh:
            for call in (lambda: stale.publish(f"place-{fg.new_op()}.json", {}),
                         lambda: fg.reconcile_remnants(ops, stale, set())):  # fmt: skip
                with pytest.raises(fg.GapOwnership):  # closed, and not the active session
                    call()
            assert fresh is not stale
        with pytest.raises(fg.GapOwnership):
            stale.authorize()


def test_h2_an_equivalent_operations_object_for_the_same_folder_is_accepted(lib):
    with fg.Operations(lib) as a, fg.Operations(lib) as b, fg.live_gap(a) as gap:
        fg.check_operations(b, gap, DOC)  # same folder, another handle object
        fg.reconcile_remnants(b, gap, set())


# --- H3: the active writer's lifecycle (real second process) -------------------------------------


POINTS = ["_after_intent", "_before_rename", "_before_retire"]


def start_writer(lib, scoped: bool, point: str):
    if scoped:
        return run_until(lib, "place-scoped", point, "", "1", DOC, NOTE, "notes", STEM)
    return run_until(lib, "place", point, "", "1", NOTE, "notes", STEM)


@pytest.mark.parametrize("scoped", [False, True], ids=["unscoped", "scoped"])
@pytest.mark.parametrize("point", POINTS)
def test_h3_recovery_never_processes_an_active_writers_record(lib, scoped, point):
    writer = start_writer(lib, scoped, point)
    (name,) = records(lib)
    held = ops_records(lib)
    out = {}
    t = threading.Thread(target=lambda: out.update(rep=sm.recover(lib)))
    try:
        t.start()
        t.join(1.5)
        assert t.is_alive(), "recovery must wait while the writer owns LIVE_GAP"
        assert ops_records(lib) == held  # the active writer's record is untouched
    finally:
        kill(writer)  # a real process termination
    t.join(60)
    assert not t.is_alive()
    rep = out["rep"]
    if scoped:  # its document was locked when this pass started: left alone, then the next
        assert name in rep.in_progress and records(lib) == [name]
        rep = sm.recover(lib)
    assert rep.retired == [name], rep.messages
    moved = point == "_before_retire"
    assert (lib / TARGET).exists() is moved and (lib / NOTE).exists() is not moved
    assert list(lib.rglob(".myLibrary-guard-*")) == []
    stable(lib)


def test_h3_contention_unscoped_placement_admission_backup_and_recovery(lib, tmp_path):
    writer = run_until(lib, "place", "_before_rename", "", "1", NOTE, "notes", STEM)
    results = {}

    def admission():
        with fg.Operations(lib) as ops:
            with fg.admitted_pdf_open(ops, DOC, str(lib / PDF)) as f:
                results["pdf"] = f.read_all()[:4]

    def backup():
        results["backup"] = st.synthetic_backup(lib, tmp_path / "c.zip").manifest

    def recovery():
        results["recovery"] = sm.recover(lib)

    threads = [threading.Thread(target=f) for f in (admission, backup, recovery)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(1.0)
    try:
        assert all(t.is_alive() for t in threads)  # all three wait on the writer's LIVE_GAP
        assert results == {}
    finally:
        out = release(writer)  # the writer finishes normally
    for t in threads:
        t.join(60)
    assert "RESULT moved" in out
    assert results["pdf"] == b"%PDF"
    assert TARGET in results["backup"] and NOTE not in results["backup"]
    assert results["recovery"].mutations == 0 and records(lib) == []


# --- H4: record structure and terminal evidence -------------------------------------------------


def place_record(lib) -> tuple[str, dict]:
    """A valid FORWARD_ATTEMPTED place- record (a real placement whose last write failed)."""
    from test_safe_move import FailPublication

    mp = pytest.MonkeyPatch()
    FailPublication(mp, state="FORWARD_VERIFIED", outcome=fg.NOT_PUBLISHED)
    sm.archive_move(lib / NOTE, ["notes", STEM], library=lib)
    mp.undo()
    (name,) = records(lib)
    return name, json.loads((opsdir(lib) / name).read_text("utf-8"))


def republish(lib, name, data):
    with fg.Operations(lib) as ops, fg.live_gap(ops) as gap:
        gap.publish(name, data)


@pytest.mark.parametrize("damage", ["attempts-empty", "source-missing", "identity-short",
                                    "comp-missing"])  # fmt: skip
def test_h4_place_record_missing_state_specific_fields(lib, damage):
    name, data = place_record(lib)
    if damage == "attempts-empty":
        data["destination"]["attempts"] = []
    elif damage == "source-missing":
        del data["source"]
    elif damage == "identity-short":
        data["source"]["identity"]["file_id128"] = "abc"
    else:
        data["state"] = "COMPENSATION_INTENT"
    republish(lib, name, data)
    assert fg.validate_record(name, data, "ok") != ""
    rep = sm.recover(lib)
    assert rep.kept == [name] and rep.retired == []
    with fg.Operations(lib) as ops:
        with pytest.raises(fg.NotAdmitted) as e:
            with fg.admitted_pdf_open(ops, DOC2, str(lib / PDF)):
                pass
    assert e.value.reason == "operations-damaged"
    stable(lib)


def committed_removal(lib):
    st.Catalog(lib).put(DOC, {"slug": STEM, "file": PDF, "notes": f"notes/{STEM}/", "title": "T"})
    kill(run_until(lib, "remove", "t3:after_publish:COMMITTED", "", "1", DOC))
    (name,) = records(lib)
    return name, json.loads((opsdir(lib) / name).read_text("utf-8"))


def backup_admitted(lib, tmp_path) -> bool:
    try:
        st.synthetic_backup(lib, tmp_path / f"{uuid.uuid4().hex}.zip", catalog=st.Catalog(lib))
        return True
    except st.BackupRefused:
        return False


def test_h4_valid_retained_committed_removal_is_settled_by_evidence(lib, tmp_path):
    name, data = committed_removal(lib)
    assert fg.validate_record(name, data, "ok") == ""
    assert fg.removal_settled(data, st.Catalog(lib)) is True
    assert backup_admitted(lib, tmp_path)  # retained, but its evidence verifies
    assert fg.removal_settled(data, None) is False  # no catalog: never settled
    rep = st.recover(lib)
    assert rep.retired == [name]


@pytest.mark.parametrize("damage", ["no-tombstone", "tombstone-hash", "row-hash", "no-target",
                                    "item-target-wrong", "item-identity"])  # fmt: skip
def test_h4_incomplete_or_wrong_committed_removal_evidence(lib, tmp_path, damage):
    name, data = committed_removal(lib)
    item = data["items"][0]
    if damage == "no-tombstone":
        del data["tombstone"]
    elif damage == "tombstone-hash":
        data["tombstone"]["sha256"] = "0" * 64
    elif damage == "row-hash":
        data["catalog"]["row"]["title"] = "edited"
    elif damage == "no-target":
        item["target"] = None
    elif damage == "item-target-wrong":
        item["target"] = str(lib / "notes" / STEM)  # (not where the object is)
    else:
        item["identity"]["file_id128"] = "1" * 32
    republish(lib, name, data)
    malformed = damage in ("no-tombstone", "tombstone-hash", "row-hash", "no-target")
    assert bool(fg.validate_record(name, data, "ok")) is malformed
    assert fg.removal_settled(data, st.Catalog(lib)) is False  # never from the state label
    assert not backup_admitted(lib, tmp_path)
    with fg.Operations(lib) as ops:
        with pytest.raises(fg.NotAdmitted) as e:  # the document itself stays closed
            with fg.admitted_pdf_open(ops, DOC, str(lib / "archive" / PDF),
                                      catalog=st.Catalog(lib)):  # fmt: skip
                pass
        assert e.value.reason == ("operations-damaged" if malformed else "unresolved")
        if malformed:  # damage closes every PDF; unverified evidence only its document
            with pytest.raises(fg.NotAdmitted):
                with fg.admitted_pdf_open(ops, DOC2, str(lib / "archive" / PDF)):
                    pass
        else:
            with fg.admitted_pdf_open(ops, DOC2, str(lib / "archive" / PDF)):
                pass
    rep = st.recover(lib)
    assert rep.retired == []  # no unauthorized retirement
    assert records(lib) == [name]


def test_h4_unscoped_validator_check_after_committed_damage_scope(lib, tmp_path):
    """A valid-looking COMMITTED removal whose tombstone isn't in the catalog: the document
    stays closed (scoped veto), other documents' PDFs are served."""
    name, data = committed_removal(lib)
    c = st.Catalog(lib).load()
    c["tombstones"] = []
    (lib / "synthetic-catalog.json").write_text(json.dumps(c), "utf-8")
    with fg.Operations(lib) as ops:
        with pytest.raises(fg.NotAdmitted) as e:
            with fg.admitted_pdf_open(ops, DOC, str(lib / "archive" / PDF),
                                      catalog=st.Catalog(lib)):  # fmt: skip
                pass
        assert e.value.reason == "unresolved"
        with fg.admitted_pdf_open(ops, DOC2, str(lib / "archive" / PDF),
                                  catalog=st.Catalog(lib)):  # fmt: skip
            pass


@pytest.mark.parametrize("entry", [
    {"size": "12"}, {"sha256": "abc"}, {"vol64": 5}, {"verdict": "trust-me"}, "not a dict",
    {"record": None}, {"size": True}, "bad-key",
])  # fmt: skip
def test_h4_malformed_verdict_map_entries_are_refused_without_type_errors(lib, entry):
    good = {"vol64": "0x" + "0" * 16, "file_id128": "0" * 32, "size": 1, "sha256": "0" * 64,
            "verdict": "unpublished-superseded", "record": "place-x.json"}  # fmt: skip
    key = f".place-{fg.new_op()}.json.{uuid.uuid4().hex}.tmp"
    if entry == "bad-key":
        verdicts = {"weird": good}
    elif isinstance(entry, dict):
        verdicts = {key: {**good, **entry}}
    else:
        verdicts = {key: entry}
    with fg.Operations(lib) as ops, fg.live_gap(ops) as gap:
        gap.publish("remnants.json", {"format": 1, "verdicts": verdicts})
        assert fg.read_map(ops) == ({}, "damaged")
        with pytest.raises(fg.NotAdmitted) as e:
            fg.check_operations(ops, gap, DOC)
        assert e.value.reason == "operations-damaged"
        before = (opsdir(lib) / "remnants.json").read_bytes()
        rep = fg.reconcile_remnants(ops, gap, set())
        assert rep.status == "damaged" and not rep.published and not rep.authorizes
    assert (opsdir(lib) / "remnants.json").read_bytes() == before  # never overwritten
    assert sm.recover(lib).retired == []


# --- M1: link uniqueness --------------------------------------------------------------------------


def test_m1_rr4_unlisted_hard_link_keeps_the_record_unresolved(lib, tmp_path):
    kill(run_until(lib, "place", "_after_rename", "", "1", NOTE, "notes", STEM))
    (name,) = records(lib)
    extra = tmp_path / "unlisted-link.md"  # same volume, outside every recorded candidate
    os.link(lib / TARGET, extra)
    rep = sm.recover(lib)
    assert rep.kept == [name] and any("2 links" in m for m in rep.messages)
    assert json.loads((opsdir(lib) / name).read_text("utf-8"))["state"] == "UNRESOLVED"
    stable(lib)
    os.remove(extra)  # uniqueness established again
    rep = sm.recover(lib)
    assert rep.retired == [name] and (lib / TARGET).exists()


def test_m1_compensation_refuses_a_multiply_linked_escaped_object(lib, monkeypatch, tmp_path):
    FakeEscape(monkeypatch, tmp_path / "elsewhere")
    monkeypatch.setitem(fg.HOOKS, "_before_compensate", lambda src, rec: (
        lib / NOTE).write_bytes(b"occupant"))  # fmt: skip
    sm.archive_move(lib / NOTE, ["notes", STEM], library=lib)
    monkeypatch.undo()
    os.remove(lib / NOTE)
    escaped = tmp_path / "elsewhere" / "ch01-intro.md"
    os.link(escaped, tmp_path / "second-link.md")
    rep = sm.recover(lib)
    assert rep.retired == [] and not (lib / NOTE).exists() and escaped.exists()


# --- M2: nested publication failures stop the pass ------------------------------------------------


class FailNestedCompensation:
    """Fail the first publication made inside a compensation's own placement (the one that
    announces its attempted return name)."""

    def __init__(self, monkeypatch, outcome):
        self.outcome, self.fired, self.real = outcome, False, fg._p11_publish
        self.after = 0
        monkeypatch.setattr(fg, "_p11_publish", self)

    def __call__(self, ops, name, data):
        if self.fired:
            self.after += 1
            return self.real(ops, name, data)
        decoded = json.loads(data)
        comp = decoded.get("compensation") if isinstance(decoded, dict) else None
        if isinstance(comp, dict) and comp.get("attempts"):
            self.fired = True
            if self.outcome == fg.PUBLISHED_THEN_FAILED:
                self.real(ops, name, data)
            raise fg.RecordNotWritten(self.outcome, name, "injected", {"removal": "uncertain"})
        return self.real(ops, name, data)


def two_kept_escapes(lib, monkeypatch, tmp_path):
    (lib / "notes" / "two").mkdir()
    (lib / "notes" / "two" / "b.md").write_bytes(b"two")
    sources = [lib / NOTE, lib / "notes" / "two" / "b.md"]
    for i, src in enumerate(sources):
        mp = pytest.MonkeyPatch()
        FakeEscape(mp, tmp_path / f"out{i}")
        mp.setitem(
            fg.HOOKS, "_before_compensate", lambda src, rec, p=src: p.write_bytes(b"occ")
        )  # (p: this test's path)
        res = sm.archive_move(src, ["notes", src.parent.name], library=lib)
        mp.undo()
        assert res.reason == "escaped"
        os.remove(src)
    return sources


@pytest.mark.parametrize("outcome", [fg.NOT_PUBLISHED, fg.PUBLISHED_THEN_FAILED, fg.UNCERTAIN])
def test_m2_nested_publication_failure_stops_the_whole_recovery_pass(
    lib, monkeypatch, tmp_path, outcome
):
    sources = two_kept_escapes(lib, monkeypatch, tmp_path)
    first, second = records(lib)
    map_temp = opsdir(lib) / f".remnants.json.{uuid.uuid4().hex}.tmp"
    map_temp.write_bytes(b"{}")  # pending verdict-map work for this pass
    second_bytes = (opsdir(lib) / second).read_bytes()
    spy = FailNestedCompensation(monkeypatch, outcome)
    rep = sm.recover(lib)
    monkeypatch.undo()
    assert spy.fired and spy.after == 0  # no later publication in that pass
    assert rep.stopped and rep.stop_outcome == outcome
    assert rep.stop_cleanup == {"removal": "uncertain"}  # the evidence came up intact
    assert rep.map is None and rep.retired == []
    assert not (opsdir(lib) / "remnants.json").exists()
    assert (opsdir(lib) / second).read_bytes() == second_bytes  # never touched
    assert not any(s.exists() for s in sources)  # no compensation completed
    rep = sm.recover(lib)  # the next pass resumes from the authoritative records
    assert sorted(rep.retired) == [first, second], rep.messages
    assert all(s.exists() for s in sources)
    stable(lib)


def test_m2_nested_failure_in_a_synthetic_rollback_stops_the_pass(lib, monkeypatch):
    st.Catalog(lib).put(DOC, {"slug": STEM, "file": PDF, "notes": f"notes/{STEM}/", "title": "T"})
    kill(run_until(lib, "remove", "t3:after_move", "", "1", DOC))
    (name,) = records(lib)
    real = fg._p11_publish
    seen = {"n": 0}

    def fail_return(ops, n, data):
        decoded = json.loads(data)
        items = decoded.get("items") or []
        if any(it.get("return", {}).get("destination", {}).get("attempts") for it in items):
            seen["n"] += 1
            raise fg.RecordNotWritten(fg.UNCERTAIN, n, "injected")
        return real(ops, n, data)

    monkeypatch.setattr(fg, "_p11_publish", fail_return)
    rep = st.recover(lib)
    monkeypatch.undo()
    assert seen["n"] == 1 and rep.stopped and rep.stop_outcome == fg.UNCERTAIN
    assert rep.retired == [] and records(lib) == [name]
    rep = st.recover(lib)
    assert rep.retired == [name]
