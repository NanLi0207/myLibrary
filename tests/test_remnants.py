"""B46 Phase 0: record remnants, the verdict map remnants.json, the retirement procedure and
PDF admission (contract v10: "Record remnants", "The verdict map", "Retirement procedure",
P14, scoped validator): RV1-RV9, PR2-PR7, RT1-RT7 (with RT6b, RT6c), an existing verdict after
legitimate retirement, convergence and a final mutation-free pass. Crash cases kill the child
interpreter for real."""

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
    Exclusive,
    kill,
    make_library,
    ops_dir,
    ops_snapshot,
    release,
    run_until,  # fmt: skip
    tree,
)
from test_safe_move import NOTE, STEM, FailPublication

pytestmark = pytest.mark.skipif(os.name != "nt", reason="B46 is Windows NTFS only")
PDF = "books/doe-2001-test.pdf"


@pytest.fixture
def lib(tmp_path):
    lib = make_library(tmp_path)
    with fg.Operations(lib):
        pass
    return lib


def opsdir(lib) -> Path:
    return ops_dir(lib)  # (the long form: L1)


def records(lib) -> list[str]:
    return sorted(n for n in os.listdir(opsdir(lib)) if fg.parse_record_name(n))


def remnants(lib) -> list[str]:
    return sorted(n for n in os.listdir(opsdir(lib)) if fg.REMNANT_RE.match(n))


def verdict_map(lib) -> dict:
    path = opsdir(lib) / "remnants.json"
    return json.loads(path.read_text("utf-8"))["verdicts"] if path.exists() else {}


def make_remnant(lib, record_name: str, content: bytes) -> Path:
    path = opsdir(lib) / f".{record_name}.{uuid.uuid4().hex}.tmp"
    path.write_bytes(content)
    return path


def recover(lib) -> sm.RecoveryReport:
    return st.recover(lib)


def stable(lib) -> sm.RecoveryReport:
    before_ops, before_tree = ops_snapshot(lib), tree(lib)
    rep = recover(lib)
    assert rep.mutations == 0, rep.messages
    assert ops_snapshot(lib) == before_ops and tree(lib) == before_tree
    return rep


def admitted(lib, doc=DOC, rel=PDF) -> bool | str:
    with fg.Operations(lib) as ops:
        try:
            with fg.admitted_pdf_open(ops, doc, str(lib / rel)) as f:
                assert f.read_all()
            return True
        except fg.NotAdmitted as e:
            return e.reason


def backup_refused(lib, tmp_path) -> bool:
    try:
        st.synthetic_backup(lib, tmp_path / f"b-{uuid.uuid4().hex}.zip")
        return False
    except st.BackupRefused:
        return True


def terminal_with_remnant(lib, monkeypatch, *, doc=DOC, content=None) -> tuple[str, Path]:
    """A placement (of a note, scoped to `doc`) that reaches FORWARD_VERIFIED while a remnant
    of its record exists, so run-time retirement leaves the record to recovery."""
    made = {}

    def plant(plan, src, target):
        (name,) = records(lib)
        data = json.loads((opsdir(lib) / name).read_text("utf-8"))
        body = content if content is not None else fg.encode({**data, "state": "FORWARD_VERIFIED"})
        made["name"], made["remnant"] = name, make_remnant(lib, name, body)

    monkeypatch.setitem(fg.HOOKS, "_after_rename", plant)
    res = sm.archive_move(lib / NOTE, ["notes", STEM], library=lib, doc_id=doc)
    monkeypatch.delitem(fg.HOOKS, "_after_rename")
    assert res.outcome == "moved" and res.observations.get("retirement") == "left to recovery"
    assert records(lib) == [made["name"]]
    return made["name"], made["remnant"]


# --- RV1, RV2, RV6, RV8, RV9; existing verdict after retirement -----------------------------------


def test_rv1_rv2_unreadable_remnant_then_readable(lib, monkeypatch, tmp_path):
    name, rem = terminal_with_remnant(lib, monkeypatch)
    hold = Exclusive(rem)
    try:
        rep = recover(lib)
        assert rem.name in [m.split(":")[0] for m in rep.messages if "pending evidence" in m]
        assert rep.retired == [] and not (opsdir(lib) / "remnants.json").exists()
        assert records(lib) == [name]  # RT4: the record is retained in its terminal state
        assert admitted(lib) == "unresolved" and backup_refused(lib, tmp_path)
        rep = recover(lib)  # repeated passes: no map write
        assert not (opsdir(lib) / "remnants.json").exists() and rep.retired == []
    finally:
        hold.close()
    rep = recover(lib)  # RV2 / RT5: one pass verifies, publishes one verdict, retires
    assert rep.map.published and rep.retired == [name]
    entry = verdict_map(lib)[rem.name]
    ev = fg.read_evidence(str(rem))
    assert entry["sha256"] == ev.sha256 and entry["size"] == ev.size
    assert entry["file_id128"] == ev.identity.file_id.hex()
    assert entry["verdict"] == "unpublished-superseded" and entry["record"] == name
    assert admitted(lib) is True  # veto lifted
    stable(lib)  # RV8: no write, no new temp; the existing verdict stays valid without its record
    assert rem.exists()  # retained, never deleted


def test_existing_verdict_stays_valid_after_retirement_until_the_remnant_changes(lib, monkeypatch):
    name, rem = terminal_with_remnant(lib, monkeypatch)
    recover(lib)
    assert records(lib) == [] and rem.name in verdict_map(lib)
    for _ in range(2):
        stable(lib)
        assert admitted(lib) is True
    rem.write_bytes(rem.read_bytes() + b" ")  # RV6 / PR6: changed after its verdict
    assert admitted(lib) == "unresolved"
    rep = recover(lib)
    assert rep.map.published and rem.name not in verdict_map(lib)  # the stale entry dropped
    assert rem.name in rep.map.unverdicted  # no governing record any more: no new verdict
    assert admitted(lib) == "unresolved"
    stable(lib)


def test_rv9_permanently_unreadable_remnant_over_five_passes(lib, monkeypatch):
    name, rem = terminal_with_remnant(lib, monkeypatch)
    hold = Exclusive(rem)
    try:
        before = ops_snapshot_skip(lib, rem)
        for _ in range(5):
            rep = recover(lib)
            assert rep.mutations == 0 and rep.retired == []
            assert any("pending evidence" in m for m in rep.messages)
            assert ops_snapshot_skip(lib, rem) == before
    finally:
        hold.close()


def ops_snapshot_skip(lib, skip: Path) -> dict:
    """The operations folder without the held remnant and without lock files: a document's
    lock file is created the first time recovery takes that lock (it must be: a missing lock
    file can't be taken for "free"); it is a permitted name, not a recovery artifact."""
    return {n: v for n, v in ops_snapshot_names(lib).items()
            if n != skip.name and not n.endswith(".lock")}  # fmt: skip


def ops_snapshot_names(lib) -> dict:
    d = opsdir(lib)
    out = {}
    for n in sorted(os.listdir(d)):
        try:
            out[n] = (d / n).read_bytes()
        except PermissionError:
            out[n] = "unreadable"
    return out


# --- RV3, RV4, RV5, RV7, PR7: the map's own lifecycle ---------------------------------------------


def test_rv3_killed_inside_the_map_publication(lib, monkeypatch):
    name, rem = terminal_with_remnant(lib, monkeypatch)
    kill(run_until(lib, "recover", "p11:after_clear", "remnants.json", "1"))
    maps = [r for r in remnants(lib) if r.startswith(".remnants.json.")]
    assert len(maps) == 1 and not (opsdir(lib) / "remnants.json").exists()
    assert admitted(lib, DOC2) == "operations-damaged"  # a map temp vetoes every PDF
    rep = recover(lib)  # verdicts it (and the earlier remnant) through the published map
    assert rep.map.published and set(verdict_map(lib)) == {rem.name, maps[0]}
    assert rep.retired == [name]
    assert admitted(lib, DOC2) is True
    stable(lib)


def test_rv4_failure_after_the_map_replacement(lib, monkeypatch):
    name, rem = terminal_with_remnant(lib, monkeypatch)

    def fail_after(name, tmp):
        if name == "remnants.json":
            raise OSError("flush failed")

    monkeypatch.setitem(fg.HOOKS, "p11:after_rename", fail_after)
    rep = recover(lib)
    monkeypatch.delitem(fg.HOOKS, "p11:after_rename")
    assert rep.map.outcome == fg.PUBLISHED_THEN_FAILED  # RT3: no retirement in this pass
    assert rep.retired == [] and records(lib) == [name]
    assert [r for r in remnants(lib) if r.startswith(".remnants.json.")] == []  # no cleanup
    map_bytes = (opsdir(lib) / "remnants.json").read_bytes()
    rep = recover(lib)
    assert not rep.map.published and rep.retired == [name]  # already current: no map write
    assert (opsdir(lib) / "remnants.json").read_bytes() == map_bytes
    stable(lib)


@pytest.mark.parametrize("point, match", [("map:before_publish", ""),
                                          ("p11:after_rename", "remnants.json")])  # fmt: skip
def test_rv7_pr7_recovery_killed_during_reconciliation(lib, monkeypatch, point, match):
    name, rem = terminal_with_remnant(lib, monkeypatch)
    kill(run_until(lib, "recover", point, match, "1"))
    rep = recover(lib)
    assert records(lib) == [] and rep.retired == [name]
    assert list(verdict_map(lib)) == [rem.name]  # one entry, no duplicate
    stable(lib)


def test_rv5_two_processes_update_the_map_without_losing_a_verdict(lib, monkeypatch, tmp_path):
    name1, rem1 = terminal_with_remnant(lib, monkeypatch)
    child = run_until(lib, "recover", "map:before_publish", "", "1")  # holds LIVE_GAP
    # meanwhile a second governing record with its remnant appears
    (lib / "notes" / "two").mkdir()
    (lib / "notes" / "two" / "n.md").write_bytes(b"two")
    made = {}

    def plant(plan, src, target):
        name = [n for n in records(lib) if n != name1][0]
        made["n"] = name
        made["r"] = make_remnant(lib, name, b"{}")

    monkeypatch.setitem(fg.HOOKS, "_after_rename", plant)
    out = {}
    t = threading.Thread(target=lambda: out.update(
        res=sm.archive_move(lib / "notes" / "two" / "n.md", ["notes", "two"], library=lib,
                            doc_id=DOC2)))  # fmt: skip
    t.start()  # (its INTENT is PDF-scoped: it waits for the child's LIVE_GAP)
    t.join(1.0)
    assert t.is_alive()  # serialized by LIVE_GAP
    release(child)
    t.join(30)
    monkeypatch.delitem(fg.HOOKS, "_after_rename")
    assert list(verdict_map(lib)) == [rem1.name]
    second = []
    t2 = threading.Thread(target=lambda: second.append(recover(lib)))
    t2.start()
    t2.join(60)
    assert set(verdict_map(lib)) == {rem1.name, made["r"].name}  # no lost update
    stable(lib)


# --- PR2-PR5 --------------------------------------------------------------------------------------


def test_pr2_complete_unpublished_record_is_never_promoted(lib, monkeypatch):
    FailPublication(monkeypatch, state="FORWARD_VERIFIED", outcome=fg.NOT_PUBLISHED)
    sm.archive_move(lib / NOTE, ["notes", STEM], library=lib)
    monkeypatch.undo()
    (name,) = records(lib)
    committed = json.loads((opsdir(lib) / name).read_text("utf-8"))
    assert committed["state"] == "FORWARD_ATTEMPTED"
    rem = make_remnant(lib, name, fg.encode({**committed, "state": "FORWARD_VERIFIED",
                                             "note": "never promoted"}))  # fmt: skip
    rep = recover(lib)
    assert rep.retired == [name] and rem.name in verdict_map(lib)
    assert rem.exists() and b"never promoted" in rem.read_bytes()
    stable(lib)


def test_pr3_unpublished_record_inconsistent_with_the_committed_one(lib, monkeypatch):
    name, rem = terminal_with_remnant(lib, monkeypatch, content=fg.encode(
        {"format": 1, "op": fg.new_op(), "kind": "place", "state": "INTENT"}))  # fmt: skip
    for _ in range(2):
        rep = recover(lib)
        assert rem.name in rep.map.unverdicted and records(lib) == [name]
    assert admitted(lib) == "unresolved"
    stable(lib)


def test_pr4_malformed_readable_temp_with_a_valid_governing_record(lib, monkeypatch):
    name, rem = terminal_with_remnant(lib, monkeypatch, content=b"\x00\x01 not json")
    rep = recover(lib)
    assert rep.retired == [name]
    assert verdict_map(lib)[rem.name]["size"] == len(b"\x00\x01 not json")
    stable(lib)


def test_pr5_unknown_scope_vetoes_every_pdf(lib, tmp_path):
    rem = opsdir(lib) / f".weird-thing.json.{uuid.uuid4().hex}.tmp"
    rem.write_bytes(b"{}")
    for _ in range(2):
        rep = recover(lib)
        assert rem.name in rep.map.unverdicted
    assert (
        admitted(lib, DOC) == "operations-damaged" and admitted(lib, DOC2) == "operations-damaged"
    )
    assert backup_refused(lib, tmp_path)
    assert (lib / NOTE).read_bytes() == b"# Intro\n"  # browsing works: nothing else is touched
    stable(lib)


# --- RT1-RT3: crash points of the retirement procedure --------------------------------------------


def test_rt1_killed_after_resolution_before_the_verdict_publication(lib, monkeypatch):
    name, rem = terminal_with_remnant(lib, monkeypatch)
    kill(run_until(lib, "recover", "map:before_publish", "", "1"))
    assert records(lib) == [name] and not (opsdir(lib) / "remnants.json").exists()
    rep = recover(lib)
    assert rep.map.published and rep.retired == [name]
    stable(lib)


def test_rt2_killed_after_the_verdict_publication_before_retirement(lib, monkeypatch):
    name, rem = terminal_with_remnant(lib, monkeypatch)
    kill(run_until(lib, "recover", "p11:after_flush", "remnants.json", "1"))
    assert records(lib) == [name] and rem.name in verdict_map(lib)
    map_bytes = (opsdir(lib) / "remnants.json").read_bytes()
    rep = recover(lib)
    assert not rep.map.published and rep.retired == [name]
    assert (opsdir(lib) / "remnants.json").read_bytes() == map_bytes
    stable(lib)


# --- RT6, RT6b, RT6c: remnants without a governing record -----------------------------------------


def remove_temp(lib, doc, items, state="INTENT") -> Path:
    op = fg.new_op()
    record = f"remove-{doc}-{op}.json"
    return make_remnant(
        lib,
        record,
        fg.encode(
            {"format": 1, "op": op, "kind": "remove", "doc_id": doc, "state": state, "items": items}
        ),
    )


def notes_item(lib):
    ident = fg.read_evidence(str(lib / "notes" / STEM)).identity
    return {
        "key": "notes",
        "kind": "dir",
        "source": str(lib / "notes" / STEM),
        "identity": ident.as_record(),
        "parts": ["notes"],
        "state": "PENDING",
    }


def test_rt6_codex_counterexample(lib, tmp_path):
    rem = remove_temp(lib, DOC, [notes_item(lib)])  # the manifest omits the PDF and its target
    shutil.move(lib / PDF, tmp_path / "pdf-gone.pdf")  # the live PDF is missing
    before_tree = tree(lib)
    rep = recover(lib)
    assert rem.name in rep.map.unverdicted and verdict_map(lib) == {}
    assert rem.exists() and rep.retired == []
    assert admitted(lib) == "unresolved"  # the PDF route answers 503 for the document
    assert backup_refused(lib, tmp_path)
    assert tree(lib) == before_tree  # catalog, PDF location, notes, archive untouched
    for _ in range(2):  # second and third passes: no mutation, no record, temp or map write
        stable(lib)
    assert records(lib) == [] and remnants(lib) == [rem.name]


def test_rt6b_apparently_complete_first_write_temp(lib, tmp_path):
    rem = remove_temp(lib, DOC, [notes_item(lib)])
    rep = recover(lib)
    assert rem.name in rep.map.unverdicted and any(rem.name in m for m in rep.messages)
    assert admitted(lib) == "unresolved" and admitted(lib, DOC2) is True
    stable(lib)


def test_rt6c_unreadable_later_state_and_unknown_scope(lib, tmp_path):
    a = remove_temp(lib, DOC, [notes_item(lib)])
    b = remove_temp(lib, DOC2, [notes_item(lib)], state="MOVED_ALL")
    hold = Exclusive(a)
    try:
        rep = recover(lib)
        assert a.name in rep.map.pending and b.name in rep.map.unverdicted
        assert admitted(lib, DOC2) == "unresolved"
        assert verdict_map(lib) == {}
        rep = recover(lib)
        assert rep.mutations == 0
    finally:
        hold.close()
    assert admitted(lib, DOC) == "unresolved" and admitted(lib, DOC2) == "unresolved"
    c = opsdir(lib) / f".mystery.{uuid.uuid4().hex}.tmp"
    c.write_bytes(b"")
    rep = recover(lib)
    assert c.name in rep.map.unverdicted
    other = "11111111-2222-4333-8444-555555555555"
    assert admitted(lib, other) == "operations-damaged"  # (c) every PDF
    stable(lib)


# --- RT7: the same retirement rule for copy-, marks- and an S4 refresh placement ------------------


def test_rt7_retirement_waits_for_remnant_verdicts_for_every_record_kind(lib, monkeypatch):
    with fg.Operations(lib) as ops:
        copy = st.publish_copy_record(ops, lib / NOTE)
        marks = st.publish_marks_record(ops, DOC, lib / PDF)
    calls = []
    res = sm.archive_move(
        lib / "examples" / STEM / "ch01_check.py",
        ["examples", STEM],
        library=lib,
        precheck=lambda s, t: calls.append(t),
    )  # S4-style
    assert res.outcome == "moved" and calls  # (retired at once: it had no remnant)
    held = []
    for record in (copy, marks):
        rem = make_remnant(lib, record, b"{}")
        held.append(Exclusive(rem))
    try:
        rep = recover(lib)
        assert rep.retired == [] and set(records(lib)) == {copy, marks}
    finally:
        for h in held:
            h.close()
    rep = recover(lib)
    assert set(rep.retired) == {copy, marks} and records(lib) == []
    stable(lib)


def test_rt7_s4_refresh_placement_with_a_remnant(lib, monkeypatch):
    name, rem = terminal_with_remnant(lib, monkeypatch, doc=None)
    hold = Exclusive(rem)
    try:
        assert recover(lib).retired == []
    finally:
        hold.close()
    assert recover(lib).retired == [name]
    stable(lib)


# --- the scoped validator and P14 -----------------------------------------------------------------


def test_p14_admits_without_records_and_refuses_a_changed_occupant(lib):
    assert admitted(lib) is True
    with fg.Operations(lib) as ops:
        other = fg.read_evidence(str(lib / NOTE)).identity
        with pytest.raises(fg.NotAdmitted) as e:
            with fg.admitted_pdf_open(ops, DOC, str(lib / PDF), expect=other):
                pass
        assert e.value.reason == "changed"


def test_validator_malformed_record_closes_every_pdf(lib, tmp_path):
    (opsdir(lib) / f"remove-{DOC}-{fg.new_op()}.json").write_bytes(b"{truncated")
    assert admitted(lib, DOC) == "operations-damaged"
    assert admitted(lib, DOC2) == "operations-damaged"
    assert backup_refused(lib, tmp_path)
    (opsdir(lib) / "stray.txt").write_bytes(b"x")
    assert admitted(lib, DOC2) == "operations-damaged"


def test_validator_scoped_record_closes_only_its_document(lib, monkeypatch):
    FailPublication(monkeypatch, state="FORWARD_ATTEMPTED", outcome=fg.PUBLISHED_THEN_FAILED)
    sm.archive_move(lib / NOTE, ["notes", STEM], library=lib, doc_id=DOC)
    monkeypatch.undo()
    assert admitted(lib, DOC) == "unresolved" and admitted(lib, DOC2) is True


def test_validator_terminal_record_admits_only_the_allowed_occupant(lib):
    with fg.Operations(lib) as ops:
        live = fg.read_evidence(str(lib / PDF)).identity
        st.publish_marks_record(ops, DOC, lib / PDF)
    assert admitted(lib, DOC) is True
    with fg.Operations(lib) as ops:
        name = f"marks-{DOC}.json"
        data, _ = ops.read(name)
        data["live"]["identity"] = {**live.as_record(), "file_id128": "00" * 16}
        with fg.live_gap(ops) as gap:
            gap.publish(name, data)
    assert admitted(lib, DOC) == "unresolved"


def test_p14_waits_for_live_gap(lib):
    order = []
    inside, go = threading.Event(), threading.Event()

    def holder():
        with fg.Operations(lib) as ops, fg.live_gap(ops):
            inside.set()
            go.wait(10)
            order.append("gap released")

    t = threading.Thread(target=holder)
    t.start()
    inside.wait(10)
    reader = threading.Thread(target=lambda: order.append(("admitted", admitted(lib))))
    reader.start()
    reader.join(0.5)
    assert reader.is_alive()  # the route waits on LIVE_GAP
    go.set()
    t.join(10)
    reader.join(10)
    assert order == ["gap released", ("admitted", True)]


def test_pr1_killed_in_the_populated_temp_window_then_verdict(lib):
    """PR1 end to end: a real placement killed after clearing the disposition of its
    FORWARD_ATTEMPTED temp (publications: INTENT, GUARD_BOUND, FORWARD_ATTEMPTED)."""
    (lib / "archive" / "notes" / STEM).mkdir(parents=True)
    kill(run_until(lib, "place", "p11:after_clear", "", "3", NOTE, "notes", STEM))
    (name,) = records(lib)
    (rem,) = remnants(lib)
    assert json.loads((opsdir(lib) / name).read_text("utf-8"))["state"] == "GUARD_BOUND"
    assert json.loads((opsdir(lib) / rem).read_text("utf-8"))["state"] == "FORWARD_ATTEMPTED"
    rep = recover(lib)
    assert rep.retired == [name] and verdict_map(lib)[rem]["verdict"] == "unpublished-superseded"
    assert (lib / NOTE).exists() and (opsdir(lib) / rem).exists()  # the temp is kept
    stable(lib)
