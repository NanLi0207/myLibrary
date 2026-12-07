"""B46 Batch 2 implementation revision 1: regressions for Codex Implementation Review Round 1,
findings H1 (unexplained cleanup absence, handle ownership), H2 (UNRESOLVED{SETTLING} validity),
H4 (total malformed-record recognition) and H5 (attempt-bound staged sources). Temporary
libraries with invented files only."""

import copy
import json
import os

import fsguard as fg
import pdf_replacement as pr
import platform_services as ps
import pytest
import safe_move as sm
from fsguard_support import kill, lp, ops_dir
from test_batch2_kill import run_until
from test_pdf_replacement_txn import (
    NAME,
    ORIGINAL,
    _occupy_install,
    rebuilt,
    record,
    records,
    recover,
    register,
    run,
    staging,
)


@pytest.fixture
def lib(tmp_path):
    lib = tmp_path / "lib"
    (lp(lib) / "books").mkdir(parents=True)
    (lp(lib) / "books" / NAME).write_bytes(ORIGINAL)
    register(lib)
    yield lib
    for k in [k for k in fg.HOOKS if k.startswith(("replace:", "_"))]:
        fg.HOOKS.pop(k, None)


def attempt_dir(lib):
    (only,) = staging(lib)
    return lp(lib) / ".cache" / "replacement-staging" / only


def unresolved_record(lib) -> tuple[str, dict]:
    _occupy_install(lib, then_free=False)
    assert run(lib).kind == "unresolved"
    fg.HOOKS.clear()
    (name,) = records(lib)
    return name, record(lib)


# --- H4: malformed authoritative records are damage, never an exception -----------------------


MALFORMED = [
    ("purpose", []), ("purpose", None), ("state", {}), ("scope", []), ("scope", {"kind": []}),
    ("live_slot", []), ("live_slot", {"folder": [], "name": 1, "path": None}),
    ("original", []), ("original", {"identity": [], "size": "x", "sha256": 1, "evidence": 1}),
    ("replacement", {"identity": None}), ("archive", []),
    ("archive", {"parts": "books", "stamp": [], "path": 1, "name": 2}),
    ("items", {}), ("items", [[]]), ("items", [None]), ("items", [{"role": [], "ordinal": "x"}]),
    ("reconcile", []), ("reconcile", {"catalog": []}), ("cleanup", {}), ("cleanup", [1, 2, 3]),
    ("cleanup", [{"kind": []}, {}, {}]), ("generated", {}), ("generated", [1]),
    ("generated", [{"name": [], "owner": []}]), ("history", {}), ("effects", 3),
    ("source_fingerprint", []), ("outcome", []), ("phase", []), ("unresolved", []),
    ("live", []), ("op", []), ("format", []), ("transaction", []),
]  # fmt: skip


def test_h4_every_malformed_value_is_damage_not_an_exception(lib):
    name, data = unresolved_record(lib)
    for key, value in MALFORMED:
        bad = copy.deepcopy(data)
        bad[key] = value
        problem = fg.validate_record(name, bad, "ok")  # (must not raise)
        assert isinstance(problem, str) and problem, (key, value)
    for path, value in [
        (("items", 0, "destination"), []),
        (("items", 0, "source"), None),
        (("items", 0, "destination", "attempts"), [None]),
        (("live_slot", "path"), ["x"]),
        (("replacement", "origin"), []),
        (("unresolved",), {"reason": []}),
    ]:
        bad = copy.deepcopy(data)
        node = bad
        for p in path[:-1]:
            node = node[p]
        node[path[-1]] = value
        problem = fg.validate_record(name, bad, "ok")
        assert isinstance(problem, str) and problem, path


def test_h4_a_malformed_replacement_record_doesnt_stop_production_recovery(lib, monkeypatch):
    import add_book

    name, data = unresolved_record(lib)
    bad_name = f"place-{'0' * 32}.json"
    bad = dict(data, op="0" * 32, purpose=[])
    bad.pop("doc_id", None)
    (ops_dir(lib) / bad_name).write_bytes(json.dumps(bad).encode())
    monkeypatch.setattr(add_book, "LIBRARY", lib)
    monkeypatch.setattr(add_book, "CATALOG", lib / "catalog.csv")
    before = (ops_dir(lib) / bad_name).read_bytes()
    out = add_book._recover_archive_operations()  # (must not raise)
    assert (ops_dir(lib) / bad_name).read_bytes() == before
    assert any(bad_name in m and "kept as it is" in m for m in out)


# --- H2: UNRESOLVED{SETTLING} is a valid, recoverable record ----------------------------------


def _settling_unresolved(lib, monkeypatch):
    real = pr._cleanup_result
    calls = {"n": 0}

    def uncertain_once(handle, entry):
        calls["n"] += 1
        if calls["n"] == 1:  # the first cleanup deletion's result is uncertain (handle closed)
            fg._close(handle)
            return "uncertain"
        return real(handle, entry)

    monkeypatch.setattr(pr, "_cleanup_result", uncertain_once)
    out = run(lib)
    monkeypatch.setattr(pr, "_cleanup_result", real)
    assert out.kind == "unresolved", out.message
    (name,) = records(lib)
    return name, record(lib)


def test_h2_unresolved_settling_round_trip(lib, monkeypatch):
    name, data = _settling_unresolved(lib, monkeypatch)
    assert (data["state"], data["phase"], data["outcome"]) == ("UNRESOLVED", "SETTLING", "commit")
    assert fg.validate_record(name, data, "ok") == ""  # 1. it passes its own validator
    # 5. a valid unresolved record of one document isn't a global damage veto
    binding = pr.CatalogBinding(lib / "catalog.csv")
    with fg.Operations(lib) as ops, fg.live_gap(ops) as gap:
        fg.check_operations(ops, gap, "11111111-2222-4333-8444-555555555555", catalog=binding)
    # 2. unchanged decisive evidence (the snapshot held without sharing): no writes at all
    snap = attempt_dir(lib) / "snapshot.pdf"
    blocker = fg._open(str(snap), ps.GENERIC_READ, 0, ps.OPEN_EXISTING, 0)
    try:
        recover(lib)
        before = (fg.PUBLICATIONS["count"], (ops_dir(lib) / name).read_bytes())
        recover(lib)
        assert (fg.PUBLICATIONS["count"], (ops_dir(lib) / name).read_bytes()) == before
    finally:
        fg._close(blocker)
    # 3. the evidence restored: authorized resumption settles and retires
    recover(lib)
    assert records(lib) == [] and staging(lib) == []
    assert (lp(lib) / "books" / NAME).read_bytes() == rebuilt(ORIGINAL)


def test_h2_outcome_on_an_unresolved_record_is_bound_to_settling(lib, monkeypatch):
    name, data = _settling_unresolved(lib, monkeypatch)
    for phase in ("INTENT", "INSTALLING", "INSTALLED", "ROLLING_BACK"):
        bad = dict(copy.deepcopy(data), phase=phase)
        assert fg.validate_record(name, bad, "ok"), phase  # 4. damage, not accepted
    bad = dict(copy.deepcopy(data), outcome="rollback")  # (items don't fit a rollback)
    assert fg.validate_record(name, bad, "ok")
    bad = copy.deepcopy(data)
    del bad["outcome"]
    assert fg.validate_record(name, bad, "ok")


# --- H1: unexplained absence stays unresolved; handles never leak -------------------------------


def _killed_in_settling(lib, point="replace:settling", nth=1):
    kill(run_until(lib, "txn", point, "", nth))
    (name,) = records(lib)
    return name


def test_h1_a_staged_object_missing_before_authorization_stays_unresolved(lib):
    _killed_in_settling(lib)
    os.remove(attempt_dir(lib) / "snapshot.pdf")  # gone, never authorized for deletion
    for _ in range(3):
        recover(lib)
    data = record(lib)
    assert (data["state"], data["phase"]) == ("UNRESOLVED", "SETTLING")
    snap = next(e for e in data["cleanup"] if e["kind"] == "snapshot")
    assert snap["state"] in ("planned", "missing_unexplained")  # never authorized afterwards
    before = fg.PUBLICATIONS["count"]
    recover(lib)
    assert fg.PUBLICATIONS["count"] == before  # stable


def test_h1_absence_after_durable_authorization_is_accounted(lib):
    _killed_in_settling(lib, "replace:before_delete", 1)  # snapshot authorized, not deleted
    os.remove(attempt_dir(lib) / "snapshot.pdf")
    for _ in range(3):
        recover(lib)
    assert records(lib) == [] and staging(lib) == []


def test_h1_a_reoccupied_file_name_is_reported_and_left(lib):
    _killed_in_settling(lib, "replace:before_delete", 1)
    snap = attempt_dir(lib) / "snapshot.pdf"
    os.remove(snap)
    snap.write_bytes(b"someone else's file")
    for _ in range(3):
        recover(lib)
    assert snap.read_bytes() == b"someone else's file"  # never touched
    data_or_none = record(lib) if records(lib) else None
    assert data_or_none is None or data_or_none["state"] in ("UNRESOLVED", "COMMITTED")


def test_h1_a_reoccupied_folder_name_is_reported_and_left(lib):
    _killed_in_settling(lib, "replace:before_delete", 2)  # (snapshot done; the folder authorized)
    folder = attempt_dir(lib)
    for f in os.listdir(folder):
        os.remove(folder / f)
    os.rmdir(folder)
    folder.mkdir()
    (folder / "keep.txt").write_bytes(b"someone else's")
    for _ in range(3):
        recover(lib)
    assert (folder / "keep.txt").read_bytes() == b"someone else's"
    if records(lib):
        entry = next(e for e in record(lib)["cleanup"] if e["kind"] == "dir")
        assert entry["state"] != "removed_verified"


@pytest.mark.parametrize("outcome", ["NOT_PUBLISHED", "PUBLISHED_THEN_FAILED", "UNCERTAIN"])
@pytest.mark.parametrize("target", ["snapshot", "dir"])
def test_h1_authorization_failure_releases_the_held_handle(lib, monkeypatch, outcome, target):
    _killed_in_settling(lib)
    real = fg._p11_publish

    def failing(ops, name, data):
        if name.startswith("place-"):
            decoded = json.loads(data)
            entry = next(e for e in decoded["cleanup"] if e["kind"] == target)
            if entry["state"] == "authorized":
                if outcome != "NOT_PUBLISHED":
                    real(ops, name, data)
                raise fg.RecordNotWritten(outcome, name, "injected")
        return real(ops, name, data)

    monkeypatch.setattr(fg, "_p11_publish", failing)
    rep = recover(lib)  # (the pass stops at the failed write: safe_move reports it)
    monkeypatch.setattr(fg, "_p11_publish", real)
    assert rep.stopped and rep.stop_outcome == outcome
    entry_path = attempt_dir(lib) / "snapshot.pdf" if target == "snapshot" else attempt_dir(lib)
    assert entry_path.exists()  # nothing deleted after the failed authorization
    folder = attempt_dir(lib)
    probe = folder / "snapshot.pdf" if target == "snapshot" else folder
    if probe.exists():  # no lingering hold: it can be renamed (and put back)
        os.rename(probe, str(probe) + ".x")
        os.rename(str(probe) + ".x", probe)
    for _ in range(3):
        recover(lib)
    assert records(lib) == [] or record(lib)["state"] == "UNRESOLVED"


def test_h1_an_identity_query_failure_closes_the_handle(lib, monkeypatch):
    _killed_in_settling(lib)
    real = fg.identity
    snap = str(attempt_dir(lib) / "snapshot.pdf")
    state = {"fail": True}

    def failing(handle):
        ident = real(handle)
        if state["fail"] and fg.same_path(ident.dos_path, ps.long_path(snap)):
            raise ps.NativeError("GetFileInformationByHandleEx", 5)
        return ident

    monkeypatch.setattr(fg, "identity", failing)
    try:
        recover(lib)
    except ps.NativeError:
        pass
    monkeypatch.setattr(fg, "identity", real)
    os.rename(snap, snap + ".x")  # no lingering handle
    os.rename(snap + ".x", snap)
    for _ in range(3):
        recover(lib)
    assert records(lib) == []


# --- H5: a staged source is bound to its attempt and to the install ------------------------------


def _staged(lib):
    """A real attempt with its staged output, and a placement session."""
    st = pr.Staging(lib, "a" * 32)
    out = pr.StagedFile.create(st.dir, "output.pdf")
    out.write(b"%PDF-1.4 staged\n")
    ident, path = out.identity, out.path
    out.close()
    return st, ident, path


def _issue(sess, st, name="output.pdf", **kw):
    """(Revision 2: issuance goes through the attempt's one StagedAuthority; the child is
    always output.pdf, so a "child" case expects another child's identity instead.)"""
    if name != "output.pdf":
        kw["expect_identity"] = fg.read_evidence(str(lp(st.dir.final) / name)).identity.as_record()
    auth = sm.StagedAuthority.establish(st.dir, dest_dir=str(sess.library / "books"),
                                        dest_name="x.pdf", **kw)  # fmt: skip
    return sess.open_staged(auth)


def _kw(ident, sha=None, op="a" * 32):
    import hashlib

    return {
        "op": op,
        "expect_identity": ident.as_record(),
        "expect_sha256": sha or hashlib.sha256(b"%PDF-1.4 staged\n").hexdigest(),
    }


def _unheld(path) -> bool:
    try:
        os.rename(path, str(path) + ".x")
        os.rename(str(path) + ".x", path)
        return True
    except OSError:
        return False


def test_h5_a_staged_source_can_only_be_installed_by_its_replacement(lib):
    st, ident, path = _staged(lib)
    try:
        with sm.placement_session(lib) as sess:
            src = _issue(sess, st, **_kw(ident))
            try:
                res = sess.archive_move(src, ["elsewhere"])  # an unrelated standalone placement
                assert res.outcome == "refused"
                assert not (lp(lib) / "archive" / "elsewhere").exists()
            finally:
                sm.close_source(src)
    finally:
        st.close()


@pytest.mark.parametrize("case", ["op", "child", "identity", "hash", "links", "closed-attempt"])
def test_h5_issuance_refuses_and_leaks_nothing(lib, case):
    st, ident, path = _staged(lib)
    kw, name = _kw(ident), "output.pdf"
    if case == "op":
        kw["op"] = "b" * 32
    elif case == "child":
        (lp(st.dir.final) / "other.pdf").write_bytes(b"x")
        name = "other.pdf"
    elif case == "identity":
        kw["expect_identity"] = fg.read_evidence(str(lp(lib) / "books" / NAME)).identity.as_record()
    elif case == "hash":
        kw["expect_sha256"] = "0" * 64
    elif case == "links":
        os.link(lp(path), lp(lib) / "second-link.pdf")
    try:
        with sm.placement_session(lib) as sess:
            if case == "closed-attempt":
                st.dir.close()
            with pytest.raises((fg.FsRefused, FileNotFoundError)):
                _issue(sess, st, name, **kw)
        assert _unheld(lp(path))  # the refused object isn't held by a leaked handle
    finally:
        st.close()


def test_h5_use_after_transfer_or_close_and_from_another_session_is_refused(lib):
    st, ident, path = _staged(lib)
    try:
        with sm.placement_session(lib) as sess:
            src = _issue(sess, st, **_kw(ident))
            sm.close_source(src)  # closed: the binding is gone
            assert sess.binding_of(src) is None
        with sm.placement_session(lib) as sess1:
            with pytest.raises(fg.FsRefused):  # (revision 2: one authority per attempt, ever)
                _issue(sess1, st, **_kw(ident))
        assert _unheld(lp(path))
    finally:
        st.close()


# --- H3: held authority before any reconstruction or move --------------------------------------


def _preserved_not_verified(lib):
    """A real crash after the preserve rename: FORWARD_ATTEMPTED, the original in the archive."""
    kill(run_until(lib, "txn", "_after_rename", "", 1))
    (name,) = records(lib)
    data = record(lib)
    assert data["items"][0]["state"] == "FORWARD_ATTEMPTED"
    archived = lp(data["items"][0]["destination"]["attempts"][-1]["path"])
    assert archived.read_bytes() == ORIGINAL
    return name, data, archived


def _nothing_reconstructed(lib, name, data):
    now = record(lib)
    assert now["items"][0]["state"] == "FORWARD_ATTEMPTED"  # no history from probes
    assert not (lp(lib) / "books" / NAME).exists()  # nothing returned, nothing installed
    return now


@pytest.mark.parametrize("change", ["identity", "links", "moved"])
def test_h3_changed_evidence_before_recovery_reconstructs_nothing(lib, change):
    name, data, archived = _preserved_not_verified(lib)
    if change == "identity":  # another file, same bytes, at the recorded attempt
        os.remove(archived)
        archived.write_bytes(ORIGINAL)
    elif change == "links":
        os.link(archived, lp(lib) / "second-link.pdf")
    else:
        os.rename(archived, str(archived) + ".moved")
    for _ in range(2):
        recover(lib)
    _nothing_reconstructed(lib, name, data)
    before = fg.PUBLICATIONS["count"]
    recover(lib)
    assert fg.PUBLICATIONS["count"] == before  # stable


def test_h3_the_held_object_cant_be_swapped_and_a_new_link_is_detected(lib):
    name, data, archived = _preserved_not_verified(lib)
    tried = []

    def adversary(recovery, which, path):
        if which != "original":
            return
        for attempt in (lambda: os.rename(path_l, path_l + ".x"),
                        lambda: os.replace(lp(lib) / "books", path_l)):  # fmt: skip
            try:
                attempt()
                tried.append("succeeded")
            except OSError:
                tried.append("refused")
        os.link(path_l, lp(lib) / "late-link.pdf")  # a second link after the hold

    path_l = str(archived)
    fg.HOOKS["replace:recovery_held"] = adversary
    recover(lib)
    fg.HOOKS.pop("replace:recovery_held")
    assert tried == ["refused", "refused"]  # the P5 hold excluded rename and replacement
    _nothing_reconstructed(lib, name, data)  # the late link: the hold's recheck refused it


def test_h3_a_missing_durable_attempt_is_damage_and_nothing_moves(lib):
    name, data, archived = _preserved_not_verified(lib)
    bad = copy.deepcopy(data)
    bad["items"][0]["destination"]["attempts"] = []
    (ops_dir(lib) / name).write_bytes(json.dumps(bad).encode())
    rep = recover(lib)
    assert name in rep.kept and archived.read_bytes() == ORIGINAL
    assert not (lp(lib) / "books" / NAME).exists()


def test_h3_the_rollback_source_is_rechecked_at_the_move(lib):
    name, data, archived = _preserved_not_verified(lib)
    tried = []

    def at_return(recovery, src):
        try:
            os.replace(lp(lib) / "books" / ".." / "catalog.csv", archived)
            tried.append("replaced")
        except OSError:
            tried.append("refused")

    fg.HOOKS["replace:before_return"] = at_return
    for _ in range(3):
        recover(lib)
    fg.HOOKS.pop("replace:before_return")
    assert tried[0] == "refused"  # the held source can't be replaced before its move
    assert (lp(lib) / "books" / NAME).read_bytes() == ORIGINAL  # the bound object returned
    assert records(lib) == [] and staging(lib) == []


def test_h3_a_link_added_before_the_move_stops_the_return(lib):
    name, data, archived = _preserved_not_verified(lib)

    def at_return(recovery, src):
        if not (lp(lib) / "late.pdf").exists():
            os.link(archived, lp(lib) / "late.pdf")

    fg.HOOKS["replace:before_return"] = at_return
    recover(lib)
    fg.HOOKS.pop("replace:before_return")
    assert not (lp(lib) / "books" / NAME).exists()  # not moved: two links can't be settled
    assert archived.read_bytes() == ORIGINAL
    assert record(lib)["state"] == "UNRESOLVED"


def test_h5_a_foreign_session_cant_place_a_staged_source(lib):
    st, ident, path = _staged(lib)
    try:
        with sm.placement_session(lib) as sess:
            src = _issue(sess, st, **_kw(ident))
            try:
                foreign = sm.Session(sess.ops, lib)  # a session that didn't issue it
                assert foreign.binding_of(src) is None
                res = sm.MoveResult("refused")
                sm._place_locked(foreign, src, ["books"], iter([NAME]), mode="place", rec=None,
                                 gap=None, precheck=None, result=res, doc_id=None)  # fmt: skip
                assert res.outcome == "refused"
                assert "opened by this placement session" in res.detail
            finally:
                sm.close_source(src)
    finally:
        st.close()
    assert _unheld(lp(path))


def test_h5_a_redirected_staged_name_is_refused(lib, tmp_path):
    import subprocess

    st, ident, path = _staged(lib)
    try:
        outside = tmp_path / "outside"
        outside.mkdir()
        subprocess.run(["cmd", "/c", "mklink", "/J", str(lp(st.dir.final) / "linked.pdf"),
                        str(outside)], check=True, capture_output=True)  # fmt: skip
        with sm.placement_session(lib) as sess:
            with pytest.raises((fg.FsRefused, fg.SourceRedirected)):
                _issue(sess, st, "linked.pdf", **_kw(ident))
        assert os.listdir(outside) == []
    finally:
        st.close()
