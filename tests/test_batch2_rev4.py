"""B46 Batch 2 implementation revision 4: the admission-to-pin race (Codex Implementation Review
Round 4). Two real threads, ordered by events (bounded waits only): a concurrent close or
transfer of the attempt folder's creating hold, at the boundary between the staged authority's
admission and the ownership pin. Exactly two outcomes are legal: the release wins (the authority
is revoked and the placement refuses before any publication or effect) or the pin wins (the
release is refused while the placement depends on the hold). Temporary libraries only."""

import os
import threading

import fsguard as fg
import pytest
import safe_move as sm
from fsguard_support import lp
from test_batch2_rev2 import STAGED, controller, dest, issue, staged, unheld
from test_pdf_replacement_txn import NAME, ORIGINAL, register

WAIT = 10.0  # (a bound on every wait: a stuck thread fails the test, it never hangs it)


@pytest.fixture
def lib(tmp_path):
    lib = tmp_path / "lib"
    (lp(lib) / "books").mkdir(parents=True)
    (lp(lib) / "books" / NAME).write_bytes(ORIGINAL)
    register(lib)
    yield lib
    for k in [k for k in fg.HOOKS if k.startswith(("replace:", "staged:", "_"))]:
        fg.HOOKS.pop(k, None)


class Releaser:
    """A second thread that releases the attempt's creating hold (close, or transfer: take
    and close the taken handle) when told to, and reports what happened."""

    def __init__(self, attempt, how: str):
        self.attempt, self.how = attempt, how
        self.go, self.started, self.done = threading.Event(), threading.Event(), threading.Event()
        self.result = None
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self):
        try:
            assert self.go.wait(WAIT), "never told to release"
            self.started.set()
            if self.how == "close":
                self.attempt.close()
            else:
                fg._close(self.attempt.take())
            self.result = "released"
        except fg.FsRefused as e:
            self.result = e.reason
        except BaseException as e:  # (reported, never lost in the thread)
            self.result = f"error: {e!r}"
        finally:
            self.done.set()

    def finish(self):
        self.go.set()  # (a thread never told to go still ends)
        self.thread.join(WAIT)
        assert not self.thread.is_alive(), "the releasing thread didn't end"


class Spy:
    """Every record publication and every rename after the start of the placement."""

    def __init__(self, monkeypatch):
        self.publications, self.renames = [], []
        real_pub, real_rename = fg._p11_publish, fg.rename_by_handle

        def pub(ops, rec, data):
            self.publications.append(rec)
            return real_pub(ops, rec, data)

        def rename(*a, **k):
            self.renames.append(a[1:])
            return real_rename(*a, **k)

        monkeypatch.setattr(fg, "_p11_publish", pub)
        monkeypatch.setattr(fg, "rename_by_handle", rename)


def bound(sess, st, files):
    src, auth = issue(sess, st, files)
    rec, item = controller(sess, st, src)
    auth.bind(rec, item)
    return src, auth, rec, item


def refused_without_effect(lib, files, rec, res, spy, auth):
    assert res.outcome == "refused" and res.record is None, res
    assert spy.publications == [] and spy.renames == []  # no publication, no effect
    assert sorted(os.listdir(lp(lib) / "books")) == [NAME]
    assert (lp(lib) / "books" / NAME).read_bytes() == ORIGINAL
    assert os.path.exists(lp(files["output.pdf"][1]))  # the source still in its attempt
    assert rec.data["items"][-1] == {"role": "install", "ordinal": 1}
    assert auth.state == "revoked"  # never consumed


def not_revivable(sess, auth, rec, item):
    with pytest.raises(fg.FsRefused):
        sess.open_staged(auth)
    with pytest.raises(fg.FsRefused):
        auth.bind(rec, item)
    assert auth.state == "revoked"


# --- Round 4's reproduction: a release right after a successful admission ---------------------


@pytest.mark.parametrize("how", ["close", "transfer"])
def test_rev4_release_right_after_admission(lib, monkeypatch, how):
    """The real admits() returns true; then the other thread releases the hold. On the
    reviewed Revision 3 code the release succeeded and the placement moved anyway (hold None,
    moved, consumed). Now the release can't run inside the admission-to-pin transition: it
    waits, and then refuses because the placement has pinned the hold."""
    st, files = staged(lib)
    releaser = Releaser(st.dir, how)
    real_admits = sm.StagedAuthority.admits

    def admits(self, *a):
        ok = real_admits(self, *a)
        if ok:
            releaser.go.set()
            assert releaser.started.wait(WAIT)
            # the release ran to its end here only if nothing holds it off (the defect)
            releaser.done.wait(1.0)
        return ok

    monkeypatch.setattr(sm.StagedAuthority, "admits", admits)
    try:
        with sm.placement_session(lib) as sess:
            src, auth, rec, item = bound(sess, st, files)
            seen = {}

            def at_rename(**_):
                seen.setdefault("handle", st.dir.handle)

            fg.HOOKS["_before_rename"] = at_rename
            try:
                res = sess.place_by_handle(src, *dest(lib), record=rec.sub(item))
            finally:
                fg.HOOKS.pop("_before_rename", None)
                sm.close_source(src) if src.handle is not None else None
        releaser.finish()
        # The release began only after admission succeeded, so the only legal outcome is the
        # pin's: the hold continuously held through the effect, the release refused
        if res.outcome == "moved":
            assert seen["handle"] is not None, "moved after the creating hold was released"
        assert res.outcome == "moved" and auth.state == "consumed", res
        assert releaser.result == "busy" and st.dir.handle is not None
    finally:
        releaser.finish()
        st.close()


# --- close or transfer wins: before the admission-to-pin transition ----------------------------


@pytest.mark.parametrize("how", ["close", "transfer"])
def test_rev4_release_wins_before_the_pin(lib, monkeypatch, how):
    st, files = staged(lib)
    releaser = Releaser(st.dir, how)
    try:
        with sm.placement_session(lib) as sess:
            src, auth, rec, item = bound(sess, st, files)

            def before_admission(**_):  # (at the boundary: the release runs to its end first)
                releaser.go.set()
                assert releaser.done.wait(WAIT)

            fg.HOOKS["staged:before_admission"] = before_admission
            spy = Spy(monkeypatch)
            res = sess.place_by_handle(src, *dest(lib), record=rec.sub(item))
            monkeypatch.undo()
            fg.HOOKS.pop("staged:before_admission", None)
            assert releaser.result == "released" and st.dir.handle is None
            refused_without_effect(lib, files, rec, res, spy, auth)
            not_revivable(sess, auth, rec, item)
            sm.close_source(src)
        releaser.finish()
        assert unheld(lp(files["output.pdf"][1]))  # every handle released
    finally:
        releaser.finish()
        st.close()


# --- the pin wins: a concurrent close or transfer is refused through the effect ---------------


@pytest.mark.parametrize("how", ["close", "transfer"])
def test_rev4_pin_wins_against_a_concurrent_release(lib, monkeypatch, how):
    st, files = staged(lib)
    releaser = Releaser(st.dir, how)
    try:
        with sm.placement_session(lib) as sess:
            src, auth, rec, item = bound(sess, st, files)
            seen = {}

            def admitted(**_):  # inside the transition: the release is started, and waits
                releaser.go.set()
                assert releaser.started.wait(WAIT)

            def at_rename(**_):  # the effect still ahead: the release has been refused
                assert releaser.done.wait(WAIT)
                seen["handle"], seen["pinned"] = st.dir.handle, st.dir.pinned

            fg.HOOKS["staged:admitted"] = admitted
            fg.HOOKS["_before_rename"] = at_rename
            spy = Spy(monkeypatch)
            res = sess.place_by_handle(src, *dest(lib), record=rec.sub(item))
            monkeypatch.undo()
            for k in ("staged:admitted", "_before_rename"):
                fg.HOOKS.pop(k, None)
            assert res.outcome == "moved" and auth.state == "consumed"
            assert releaser.result == "busy"  # refused while the placement depended on it
            assert seen == {"handle": st.dir.handle, "pinned": True} and seen["handle"]
            assert len(spy.renames) == 1  # exactly one authorized placement
            assert not st.dir.pinned  # released after the effect
            sm.close_source(src)
        releaser.finish()
        assert (lp(lib) / "books" / "installed.pdf").read_bytes() == STAGED
        st.dir.close()  # later, legitimate cleanup works
        assert st.dir.handle is None
    finally:
        releaser.finish()
        st.close()


def test_rev4_an_exception_after_the_pin_releases_it(lib):
    st, files = staged(lib)
    try:
        with sm.placement_session(lib) as sess:
            src, auth, rec, item = bound(sess, st, files)

            def boom(**_):
                assert st.dir.pinned
                raise RuntimeError("injected after the pin")

            fg.HOOKS["staged:admitted"] = boom
            try:
                with pytest.raises(RuntimeError, match="injected"):
                    sess.place_by_handle(src, *dest(lib), record=rec.sub(item))
            finally:
                fg.HOOKS.pop("staged:admitted", None)
            assert not st.dir.pinned and auth.state == "consumed"  # one use, spent
            assert sorted(os.listdir(lp(lib) / "books")) == [NAME]  # nothing moved
            sm.close_source(src)
        st.dir.close()  # the pin was released: cleanup works
        assert st.dir.handle is None
    finally:
        st.close()
