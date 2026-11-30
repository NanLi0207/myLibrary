"""B46 Phase 0: the foundation under a synthetic document-removal transaction (tests/
synthetic_txn.py: B46 T3's exact order and recovery table over a synthetic catalog). Covers
PO1-PO7, RC1-RC8, RC6e-RC6h, RM1-RM8, GL1, I2 and T3a-T3d as foundation tests. These are NOT
the production removal's integration tests (add_book.remove_book is not migrated in Phase 0)."""

import json
import os
import shutil
import threading
import zipfile

import fsguard as fg
import platform_services as ps
import pytest
import safe_move as sm
import synthetic_txn as st
from fsguard_support import DOC, kill, make_library, ops_dir, ops_snapshot, release, run_until, tree

pytestmark = pytest.mark.skipif(os.name != "nt", reason="B46 is Windows NTFS only")
PDF, NOTES, EXAMPLES = "books/doe-2001-test.pdf", "notes/doe-2001-test", "examples/doe-2001-test"
ROW = {"slug": "doe-2001-test", "file": PDF, "notes": "notes/doe-2001-test/", "title": "Test"}
ARCHIVED = ("archive/books/doe-2001-test.pdf", "archive/notes/doe-2001-test",
            "archive/examples/doe-2001-test")  # fmt: skip


@pytest.fixture
def lib(tmp_path):
    lib = make_library(tmp_path)
    st.Catalog(lib).put(DOC, dict(ROW))
    with fg.Operations(lib):
        pass
    yield lib
    st.HOOKS.clear()
    fg.HOOKS.clear()  # (an injection that never fired must not leak into the next test)


def cat(lib) -> dict:
    return st.Catalog(lib).load()


def records(lib) -> list[str]:
    return [n for n in ops_snapshot(lib) if fg.parse_record_name(n)]


def record(lib) -> dict:
    (name,) = records(lib)
    return json.loads(ops_snapshot(lib)[name])


def recover(lib) -> sm.RecoveryReport:
    return st.recover(lib)


def stable(lib) -> sm.RecoveryReport:
    before = (ops_snapshot(lib), tree(lib), cat(lib))
    rep = recover(lib)
    assert rep.mutations == 0, rep.messages
    assert (ops_snapshot(lib), tree(lib), cat(lib)) == before
    return rep


def committed_state(lib):
    assert DOC not in cat(lib)["rows"]
    assert [t["doc_id"] for t in cat(lib)["tombstones"]] == [DOC]
    for rel in ARCHIVED:
        assert (lib / rel).exists(), rel
    for rel in (PDF, NOTES, EXAMPLES):
        assert not (lib / rel).exists(), rel


def open_state(lib, before_tree=None):
    assert cat(lib)["rows"][DOC] == ROW and cat(lib)["tombstones"] == []
    for rel in (PDF, NOTES, EXAMPLES):
        assert (lib / rel).exists(), rel
    if before_tree is not None:
        assert {k: v for k, v in tree(lib).items() if not k.startswith("archive")} == before_tree


def admitted(lib) -> bool | str:
    with fg.Operations(lib) as ops:
        try:
            with fg.admitted_pdf_open(ops, DOC, str(lib / ARCHIVED[0]),
                                      catalog=st.Catalog(lib)):  # fmt: skip
                return True
        except fg.NotAdmitted as e:
            return e.reason
        except FileNotFoundError:
            return "missing"


def backup_refused(lib, tmp_path) -> bool:
    try:
        st.synthetic_backup(lib, tmp_path / "b.zip", catalog=st.Catalog(lib))
        return False
    except st.BackupRefused:
        return True


def arm_p11(monkeypatch, at_state: str, step: str):
    """Make the P11 publication of `at_state` fail at a step: one shot, armed by T3's own
    announcement hook so only that publication fails."""

    def arm(rec):
        def fail(**ctx):
            fg.HOOKS.pop(step, None)
            raise OSError(f"injected at {step}")

        fg.HOOKS[step] = fail

    st.HOOKS[f"t3:before_publish:{at_state}"] = arm


# --- T3a / RM7, GL1 ------------------------------------------------------------------------------


def test_t3a_rm7_successful_removal(lib):
    res = st.remove_document(lib, DOC)
    assert res.outcome == "committed", res.message
    committed_state(lib)
    assert records(lib) == []  # retired
    stable(lib)


def test_gl1_one_gap_acquisition_per_session_and_publications_through_it(lib, monkeypatch):
    seen = {"gap": 0, "durable_pdf": 0}
    real_live, real_durable = fg.live_gap, fg.durable_record

    def counting_live(ops, timeout=None):
        seen["gap"] += 1
        return real_live(ops, timeout)

    def counting_durable(ops, name, data):
        if fg.needs_gap(name):
            seen["durable_pdf"] += 1
        return real_durable(ops, name, data)

    monkeypatch.setattr(fg, "live_gap", counting_live)
    monkeypatch.setattr(fg, "durable_record", counting_durable)
    out = []
    t = threading.Thread(target=lambda: out.append(st.remove_document(lib, DOC)))
    t.start()
    t.join(60)
    assert not t.is_alive(), "deadlock"
    assert out[0].outcome == "committed"
    # INTENT through durable_record (which takes the gap itself), then one session for
    # steps 6-10 in which every publication is gap.publish (durable_record would raise)
    assert seen == {"gap": 2, "durable_pdf": 1}


# --- PO1-PO7 / RC1, RC7 ----------------------------------------------------------------------


def test_po1_rc7_failure_before_the_catalog_removing_replacement(lib, monkeypatch):
    arm_p11(monkeypatch, "CATALOG_REMOVING", "p11:after_write")
    removed = []
    st.HOOKS["catalog.remove"] = lambda doc_id: removed.append(doc_id)
    res = st.remove_document(lib, DOC)
    assert res.outcome == "stopped" and res.publish_failure == fg.NOT_PUBLISHED
    assert removed == []  # catalog.remove never called
    assert record(lib)["state"] == "MOVED_ALL"  # the authoritative record
    assert [n for n in os.listdir(ops_dir(lib)) if n.endswith(".tmp")] == []
    assert admitted(lib) == "unresolved"
    st.HOOKS.clear()
    rep = recover(lib)  # rolls forward
    assert len(rep.retired) == 1
    committed_state(lib)
    stable(lib)


def test_po2_rc7_failure_after_the_catalog_removing_replacement(lib, monkeypatch):
    arm_p11(monkeypatch, "CATALOG_REMOVING", "p11:after_rename")
    calls = []
    real_d, real_r = ps.WIN.set_disposition, ps.WIN.set_rename_ex
    monkeypatch.setattr(
        ps.WIN, "set_disposition", lambda h, d: (calls.append("d"), real_d(h, d))[1]
    )
    monkeypatch.setattr(
        ps.WIN, "set_rename_ex", lambda h, t, f: (calls.append("r"), real_r(h, t, f))[1]
    )
    removed = []
    st.HOOKS["catalog.remove"] = lambda doc_id: removed.append(doc_id)
    res = st.remove_document(lib, DOC)
    assert res.outcome == "stopped" and res.publish_failure == fg.PUBLISHED_THEN_FAILED
    assert calls[-1] == "r"  # no disposition through the former temp handle after step 5
    assert removed == [] and record(lib)["state"] == "CATALOG_REMOVING"
    st.HOOKS.clear()
    monkeypatch.undo()
    rep = recover(lib)  # row present, all verified: catalog.remove, COMMITTED, retired
    assert len(rep.retired) == 1
    committed_state(lib)
    stable(lib)


@pytest.mark.parametrize(
    "step, outcome",
    [("p11:after_write", fg.NOT_PUBLISHED), ("p11:after_rename", fg.PUBLISHED_THEN_FAILED)],
)
def test_po3_po4_rc1_committed_write_fails(lib, monkeypatch, tmp_path, step, outcome):
    arm_p11(monkeypatch, "COMMITTED", step)
    res = st.remove_document(lib, DOC)
    assert res.outcome == "stopped" and res.publish_failure == outcome
    expected = "CATALOG_REMOVING" if outcome == fg.NOT_PUBLISHED else "COMMITTED"
    assert record(lib)["state"] == expected
    assert DOC not in cat(lib)["rows"] and cat(lib)["tombstones"]  # no rollback, no unretire
    for rel in ARCHIVED:
        assert (lib / rel).exists()
    assert backup_refused(lib, tmp_path) is (expected == "CATALOG_REMOVING")
    st.HOOKS.clear()
    rep = recover(lib)
    assert len(rep.retired) == 1
    committed_state(lib)
    stable(lib)


def test_po6_unknown_effect_at_publication_is_uncertain(lib, monkeypatch):
    def arm(rec):
        def boom(h, t, f):
            monkeypatch.setattr(ps.WIN, "set_rename_ex", real)
            raise RuntimeError("unknown effect")

        monkeypatch.setattr(ps.WIN, "set_rename_ex", boom)

    real = ps.WIN.set_rename_ex
    st.HOOKS["t3:before_publish:CATALOG_REMOVING"] = arm
    res = st.remove_document(lib, DOC)
    assert res.outcome == "stopped" and res.publish_failure == fg.UNCERTAIN
    assert record(lib)["state"] == "MOVED_ALL"
    temps = [n for n in os.listdir(ops_dir(lib)) if n.endswith(".tmp")]
    assert len(temps) == 1  # no cleanup: the populated temp is a remnant
    st.HOOKS.clear()
    rep = recover(lib)  # decides from the authoritative record
    assert len(rep.retired) == 1 and rep.map.published
    committed_state(lib)
    stable(lib)


def crash_remove(lib, point, nth=1, match=""):
    kill(run_until(lib, "remove", point, match, str(nth), DOC))


@pytest.mark.parametrize("damage", ["item-missing", "tombstone-missing", "row-present"])
def test_po7_committed_with_inconsistent_evidence(lib, tmp_path, damage):
    crash_remove(lib, "t3:after_publish:COMMITTED")
    assert record(lib)["state"] == "COMMITTED"
    if damage == "item-missing":
        shutil.move(lib / ARCHIVED[2], tmp_path / "moved-away")
    elif damage == "tombstone-missing":
        c = cat(lib)
        c["tombstones"] = []
        (lib / "synthetic-catalog.json").write_text(json.dumps(c), "utf-8")
    else:
        st.Catalog(lib).put(DOC, dict(ROW))
    rep = recover(lib)
    assert rep.retired == [] and record(lib)["state"] == "UNRESOLVED"
    assert admitted(lib) in ("unresolved", "missing") and backup_refused(lib, tmp_path)
    stable(lib)


# --- RC2-RC6, RC6e-RC6h, RC8 ----------------------------------------------------------------------


def test_rc2_killed_immediately_after_catalog_remove(lib):
    crash_remove(lib, "t3:after_catalog_remove")
    assert record(lib)["state"] == "CATALOG_REMOVING" and DOC not in cat(lib)["rows"]
    assert len(recover(lib).retired) == 1
    committed_state(lib)
    stable(lib)
    stable(lib)


def test_rc3_rm3_killed_after_catalog_removing_before_catalog_remove(lib):
    crash_remove(lib, "t3:after_publish:CATALOG_REMOVING")
    assert DOC in cat(lib)["rows"]
    assert len(recover(lib).retired) == 1
    committed_state(lib)
    assert len(cat(lib)["tombstones"]) == 1  # the row removed once
    stable(lib)


def test_rc4_catalog_remove_raises(lib):
    st.HOOKS["catalog.remove"] = lambda doc_id: (_ for _ in ()).throw(OSError("csv locked"))
    res = st.remove_document(lib, DOC)
    assert res.outcome == "stopped" and "next start" in res.message
    assert record(lib)["state"] == "CATALOG_REMOVING" and DOC in cat(lib)["rows"]
    for rel in ARCHIVED:
        assert (lib / rel).exists()  # no rollback
    st.HOOKS.clear()
    assert len(recover(lib).retired) == 1
    committed_state(lib)
    stable(lib)


@pytest.mark.parametrize("change", ["row-file", "examples-gone", "notes-gone", "pdf-replaced"])
def test_rc5_changed_between_preflight_and_the_locks(lib, change):
    def mutate(row):
        if change == "row-file":
            st.Catalog(lib).put(DOC, {**ROW, "file": "books/other.pdf"})
        elif change == "examples-gone":
            shutil.rmtree(lib / EXAMPLES)
        elif change == "notes-gone":
            shutil.rmtree(lib / NOTES)
        else:
            os.remove(lib / PDF)
            (lib / PDF).write_bytes(b"%PDF another file")

    st.HOOKS["t3:after_preflight"] = mutate
    res = st.remove_document(lib, DOC)
    after_tree, after_cat = tree(lib), cat(lib)
    assert res.outcome == "refused" and "nothing was changed" in res.message
    assert records(lib) == [] and after_cat["tombstones"] == []
    assert not (lib / "archive").exists()
    assert tree(lib) == after_tree and cat(lib) == after_cat


def test_rc5_examples_folder_created_between_preflight_and_the_locks(tmp_path):
    lib = make_library(tmp_path)
    shutil.rmtree(lib / EXAMPLES)
    st.Catalog(lib).put(DOC, dict(ROW))
    st.HOOKS["t3:after_preflight"] = lambda row: (lib / EXAMPLES).mkdir()
    try:
        res = st.remove_document(lib, DOC)
    finally:
        st.HOOKS.clear()
    assert res.outcome == "refused" and not (lib / "archive").exists()


@pytest.mark.parametrize("damage", ["row-absent-item-elsewhere", "tombstone-missing",
                                    "tombstone-other-event", "row-changed"])  # fmt: skip
def test_rc6_inconsistent_evidence_at_catalog_removing(lib, tmp_path, damage):
    crash_remove(lib, "t3:after_publish:CATALOG_REMOVING")
    c = cat(lib)
    if damage == "row-absent-item-elsewhere":
        del c["rows"][DOC]
        shutil.move(lib / ARCHIVED[1], tmp_path / "elsewhere")
    elif damage == "tombstone-missing":
        c["tombstones"] = []
    elif damage == "tombstone-other-event":
        c["tombstones"][0]["event"] = "merged"
    else:
        c["rows"][DOC]["title"] = "Edited"
    (lib / "synthetic-catalog.json").write_text(json.dumps(c), "utf-8")
    snapshot = (tree(lib), cat(lib))
    rep = recover(lib)
    assert rep.retired == [] and record(lib)["state"] == "UNRESOLVED"
    assert (tree(lib), cat(lib)) == snapshot  # no rollback, no unretire, no move
    assert backup_refused(lib, tmp_path)
    stable(lib)


@pytest.mark.parametrize("damage", ["row-edited", "tombstone-other-event",
                                    "tombstone-other-into", "tombstone-missing"])  # fmt: skip
def test_rc6e_rc6f_rc6h_moved_all_with_changed_catalog_evidence(lib, damage):
    crash_remove(lib, "t3:after_publish:MOVED_ALL")
    c = cat(lib)
    if damage == "row-edited":
        c["rows"][DOC]["title"] = "Edited after the snapshot"
    elif damage == "tombstone-other-event":
        c["tombstones"][0]["event"] = "merged"
    elif damage == "tombstone-other-into":
        c["tombstones"][0]["into"] = "someone-else"
    else:
        c["tombstones"] = []
    (lib / "synthetic-catalog.json").write_text(json.dumps(c), "utf-8")
    snapshot = (tree(lib), cat(lib))
    rep = recover(lib)
    data = record(lib)
    assert rep.retired == [] and data["state"] == "UNRESOLVED"
    assert "CATALOG_REMOVING" not in data["overall"]
    assert (tree(lib), cat(lib)) == snapshot  # row unchanged, no returns, no unretire
    stable(lib)  # RC6h: the second pass changes nothing


def test_rc6g_rc6h_fully_verified_moved_all_rolls_forward(lib):
    crash_remove(lib, "t3:after_publish:MOVED_ALL")
    rep = recover(lib)
    assert len(rep.retired) == 1
    committed_state(lib)
    assert len(cat(lib)["tombstones"]) == 1
    stable(lib)


def test_rc8_record_failure_during_moving_then_recovery_rolls_back(lib, monkeypatch):
    def arm(index, rec):
        if index == 1:
            fg.HOOKS["p11:after_write"] = lambda **c: (
                fg.HOOKS.pop("p11:after_write"),
                (_ for _ in ()).throw(OSError("x")),
            )

    st.HOOKS["t3:before_move"] = arm
    res = st.remove_document(lib, DOC)
    fg.HOOKS.pop("p11:after_write", None)
    assert res.outcome == "stopped"
    assert (lib / ARCHIVED[0]).exists() and DOC in cat(lib)["rows"]  # no rollback in-process
    rep = recover(lib)
    assert len(rep.retired) == 1
    open_state(lib)
    stable(lib)


# --- RM1-RM6, RM8; T3b-T3d; I2 -------------------------------------------------------------------


@pytest.mark.parametrize("index", [0, 1])
def test_rm1_rm2_killed_between_the_moves(lib, index):
    before = {k: v for k, v in tree(lib).items()}
    crash_remove(lib, "t3:after_move", nth=index + 1)
    assert record(lib)["state"] == "MOVING"
    rep = recover(lib)
    assert len(rep.retired) == 1, rep.messages
    open_state(lib, before)
    stable(lib)


def test_rm6_killed_during_recovery_of_rm1(lib):
    crash_remove(lib, "t3:after_move", nth=1)
    kill(run_until(lib, "recover", "_before_rename", "", "1"))
    rep = recover(lib)
    assert records(lib) == [], rep.messages
    open_state(lib)
    stable(lib)


def test_t3b_t3d_second_move_refused_rolls_back(lib):
    child = open(lib / NOTES / "README.md", "rb")  # a file in the notes folder is open
    try:
        res = st.remove_document(lib, DOC)
    finally:
        child.close()
    assert res.outcome == "rolled-back" and "notes: busy" in res.message
    open_state(lib)
    assert records(lib) == []


def test_t3c_rm4_partial_rollback_collides(lib, tmp_path):
    child = open(lib / NOTES / "README.md", "rb")
    st.HOOKS["t3:before_publish:ROLLING_BACK"] = lambda rec: (lib / PDF).write_bytes(b"taker")
    try:
        res = st.remove_document(lib, DOC)
    finally:
        child.close()
    assert res.outcome == "unresolved" and "stays closed" in res.message
    assert "preserved at" in res.message and "not returned" in res.message
    assert record(lib)["state"] == "UNRESOLVED"
    assert (lib / ARCHIVED[0]).exists() and (lib / PDF).read_bytes() == b"taker"
    assert admitted(lib) == "unresolved" and backup_refused(lib, tmp_path)
    stable(lib)


def test_i2_rollback_destination_attacked_before_its_guard(lib):
    from fsguard_support import convert_to_junction

    child = open(lib / NOTES / "README.md", "rb")
    outside = lib.parent / "outside"
    outside.mkdir()
    done = []

    def attack(leaf, name):  # only the return into books/ (the rollback), now empty
        if not done and fg.same_path(leaf.final, str(lib / "books")):
            done.append(convert_to_junction(lib / "books", outside))

    fg.HOOKS["_before_guard"] = attack
    try:
        res = st.remove_document(lib, DOC)
    finally:
        child.close()
        fg.HOOKS.pop("_before_guard", None)
    assert done == [0]  # the held, empty books/ was turned into a junction before the guard
    assert res.outcome == "unresolved" and "not returned" in res.message
    assert list(outside.iterdir()) == []  # the guard landed there, detected, removed
    assert (lib / ARCHIVED[0]).exists()


def test_rm5_backup_in_another_thread_waits_for_the_removal(lib, tmp_path):
    child = run_until(lib, "remove", "t3:after_move", "", "1", DOC)  # holds LIVE_GAP
    out = {}
    t = threading.Thread(
        target=lambda: out.update(
            summary=st.synthetic_backup(lib, tmp_path / "rm5.zip", catalog=st.Catalog(lib))
        )
    )
    t.start()
    t.join(1.0)
    assert t.is_alive()  # the backup waits on LIVE_GAP
    release(child)
    t.join(60)
    names = set(zipfile.ZipFile(tmp_path / "rm5.zip").namelist())
    catalog = json.loads(zipfile.ZipFile(tmp_path / "rm5.zip").read("synthetic-catalog.json"))
    assert DOC not in catalog["rows"] and ARCHIVED[0] in names  # consistent: document gone
    assert PDF not in names


def test_rm8_malformed_record_after_a_crash(lib, tmp_path):
    crash_remove(lib, "t3:after_move", nth=1)
    (name,) = records(lib)
    (ops_dir(lib) / name).write_bytes(b'{"format": 1, "kind": "rem')
    rep = recover(lib)
    assert rep.kept == [name]
    with fg.Operations(lib) as ops:
        with pytest.raises(fg.NotAdmitted) as e:
            with fg.admitted_pdf_open(ops, "11111111-2222-4333-8444-555555555555",
                                      str(lib / ARCHIVED[0])):  # fmt: skip
                pass
    assert e.value.reason == "operations-damaged"  # all PDFs closed
    assert (lib / NOTES / "README.md").read_bytes() == b"# Test\n"  # browsing works
    stable(lib)
