"""B46 Batch 2 implementation revision 2: regressions for Codex Implementation Review Round 2,
H5 (one-use, transaction-established staged-source authority), H1 (a directory that can't be
inspected is never "reoccupied") and H6 (executable resources outside forms and appearances).
Temporary libraries with invented files only."""

import hashlib
import io
import os

import fsguard as fg
import pdf_replacement as pr
import platform_services as ps
import pytest
import safe_move as sm
from fsguard_support import kill, lp
from test_batch2_kill import run_until
from test_batch2_rev1 import attempt_dir
from test_pdf_replacement_txn import NAME, ORIGINAL, rebuilt, record, records, recover, register

STAGED = b"%PDF-1.4 staged\n"


@pytest.fixture
def lib(tmp_path):
    lib = tmp_path / "lib"
    (lp(lib) / "books").mkdir(parents=True)
    (lp(lib) / "books" / NAME).write_bytes(ORIGINAL)
    register(lib)
    yield lib
    for k in [k for k in fg.HOOKS if k.startswith(("replace:", "_"))]:
        fg.HOOKS.pop(k, None)


# --- H5 -------------------------------------------------------------------------------------------

OP = "a" * 32
SHA = hashlib.sha256(STAGED).hexdigest()


def staged(lib, extra: str | None = None):
    st = pr.Staging(lib, OP)
    files = {}
    for name in ["output.pdf"] + ([extra] if extra else []):
        f = pr.StagedFile.create(st.dir, name)
        f.write(STAGED)
        files[name] = (f.identity, f.path)
        f.close()
    return st, files


def dest(lib):
    return (str(lib / "books"), "installed.pdf")


def establish(st, ident, lib, op=OP):
    d = dest(lib)
    return sm.StagedAuthority.establish(st.dir, op=op, expect_identity=ident.as_record(),
                                        expect_sha256=SHA, dest_dir=d[0],
                                        dest_name=d[1])  # fmt: skip


def issue(sess, st, files, name="output.pdf"):
    """Establish the attempt's one authority (expecting `name`'s identity) and issue it."""
    auth = establish(st, files[name][0], sess.library)
    return sess.open_staged(auth), auth


def controller(sess, st, src, *, op=OP):
    """A replacement record controller (never published here) matching the staged copy, with a
    fresh install item."""
    data = {
        "transaction": "replace", "op": op, "generated": [], "effects": [], "history": [],
        "items": [{"role": "preserve", "ordinal": 1}, {"role": "install", "ordinal": 1}],
        "live_slot": {"folder": "books", "name": "installed.pdf"},
        "replacement": {"identity": src.identity.as_record(), "sha256": SHA,
                        "origin": {"attempt": op, "dir_identity": st.dir.identity.as_record(),
                                   "path": fg.shown(fg.join(st.dir.final, "output.pdf"))}},
    }  # fmt: skip
    rec = fg.RecordCtl(sess.ops, f"place-{op}.json", data)
    return rec, data["items"][-1]


def unheld(path) -> bool:
    try:
        os.rename(path, str(path) + ".x")
        os.rename(str(path) + ".x", path)
        return True
    except OSError:
        return False


def closing(src):
    if src.handle is not None:
        sm.close_source(src)


def test_h5_the_bound_authority_admits_exactly_one_install(lib):
    st, files = staged(lib)
    try:
        with sm.placement_session(lib) as sess:
            src, auth = issue(sess, st, files)
            try:
                rec, item = controller(sess, st, src)
                auth.bind(rec, item)
                res = sess.place_by_handle(src, *dest(lib), record=rec.sub(item))
                assert res.outcome == "moved" and auth.state == "consumed"
                again = sess.place_by_handle(src, str(lib / "books"), "again.pdf",
                                             record=rec.sub(item))  # fmt: skip
                assert again.outcome == "refused"
                assert not (lp(lib) / "books" / "again.pdf").exists()
            finally:
                closing(src)
        assert (lp(lib) / "books" / "installed.pdf").read_bytes() == STAGED
    finally:
        st.close()


def test_h5_no_reissuance_after_the_first_source_is_closed(lib):
    st, files = staged(lib)
    try:
        with sm.placement_session(lib) as sess:
            src, auth = issue(sess, st, files)
            sm.close_source(src)
            assert auth.state == "revoked"
            with pytest.raises(fg.FsRefused):
                sess.open_staged(auth)  # the same authority
            with pytest.raises(fg.FsRefused):
                issue(sess, st, files)  # a new one for the same attempt
        assert unheld(lp(files["output.pdf"][1]))
    finally:
        st.close()


def test_h5_a_different_child_with_its_own_valid_hash_is_refused(lib):
    st, files = staged(lib, extra="other.pdf")
    try:
        with sm.placement_session(lib) as sess:
            with pytest.raises(fg.FsRefused):  # only output.pdf is approved
                issue(sess, st, files, "other.pdf")
            assert st.dir.authority.state == "revoked"
        assert unheld(lp(files["other.pdf"][1])) and unheld(lp(files["output.pdf"][1]))
    finally:
        st.close()


def test_h5_a_same_operation_controller_with_another_destination_is_refused(lib):
    st, files = staged(lib)
    try:
        (lp(lib) / "elsewhere").mkdir()
        with sm.placement_session(lib) as sess:
            src, auth = issue(sess, st, files)
            try:
                rec, item = controller(sess, st, src)
                auth.bind(rec, item)
                for where, name in ((str(lib / "elsewhere"), "installed.pdf"),
                                    (str(lib / "books"), "other-name.pdf")):  # fmt: skip
                    res = sess.place_by_handle(src, where, name, record=rec.sub(item))
                    assert res.outcome == "refused" and res.record is None
                assert os.listdir(lp(lib) / "elsewhere") == []
                assert sorted(os.listdir(lp(lib) / "books")) == [NAME]
                assert rec.data["items"][-1] == {"role": "install", "ordinal": 1}  # no effects
            finally:
                closing(src)
    finally:
        st.close()
    # a record naming another destination can't be bound at all
    st2 = pr.Staging(lib, "b" * 32)
    f = pr.StagedFile.create(st2.dir, "output.pdf")
    f.write(STAGED)
    ident = f.identity
    f.close()
    try:
        with sm.placement_session(lib) as sess:
            auth = establish(st2, ident, lib, op="b" * 32)
            src = sess.open_staged(auth)
            try:
                rec, item = controller(sess, st2, src, op="b" * 32)
                rec.data["live_slot"]["folder"] = "elsewhere"
                with pytest.raises(fg.FsRefused):
                    auth.bind(rec, item)
                assert auth.state == "revoked"
            finally:
                closing(src)
    finally:
        st2.close()


def test_h5_a_same_operation_controller_with_another_record_or_item_is_refused(lib):
    st, files = staged(lib)
    try:
        with sm.placement_session(lib) as sess:
            src, auth = issue(sess, st, files)
            try:
                rec, item = controller(sess, st, src)
                auth.bind(rec, item)
                other_rec, other_item = controller(sess, st, src)  # same op, another record
                second = {"role": "install", "ordinal": 2}  # same record, another item
                rec.data["items"].append(second)
                for r, i in ((other_rec, other_item), (rec, second), (rec, rec.data["items"][0])):
                    res = sess.place_by_handle(src, *dest(lib), record=r.sub(i))
                    assert res.outcome == "refused" and res.record is None
                assert not (lp(lib) / "books" / "installed.pdf").exists()
                assert auth.state == "bound"  # (refused before consumption: still the one use)
            finally:
                closing(src)
            with pytest.raises(fg.FsRefused):  # closed: binding again is refused
                auth.bind(rec, item)
    finally:
        st.close()


def test_h5_no_second_issuance_or_binding_while_the_first_is_active(lib):
    st, files = staged(lib)
    try:
        with sm.placement_session(lib) as sess:
            src, auth = issue(sess, st, files)
            try:
                with pytest.raises(fg.FsRefused):
                    sess.open_staged(auth)
                with pytest.raises(fg.FsRefused):
                    issue(sess, st, files)
                rec, item = controller(sess, st, src)
                auth.bind(rec, item)
                with pytest.raises(fg.FsRefused):
                    auth.bind(*controller(sess, st, src))
                assert auth.state == "revoked"  # a misuse ends it
                res = sess.place_by_handle(src, *dest(lib), record=rec.sub(item))
                assert res.outcome == "refused"
            finally:
                closing(src)
    finally:
        st.close()


@pytest.mark.parametrize("end", ["transfer", "placement", "session"])
def test_h5_no_reuse_after_transfer_placement_or_session_end(lib, end):
    st, files = staged(lib)
    try:
        with sm.placement_session(lib) as sess:
            src, auth = issue(sess, st, files)
            rec, item = controller(sess, st, src)
            auth.bind(rec, item)
            if end == "transfer":
                fg._close(sm.transfer_source(src))
                assert auth.state == "revoked" and sess.binding_of(src) is None
            elif end == "placement":
                res = sess.place_by_handle(src, *dest(lib), record=rec.sub(item))
                assert res.outcome == "moved" and auth.state == "consumed"
        if end == "session":
            assert auth.state == "revoked"
        with sm.placement_session(lib) as sess2:
            with pytest.raises(fg.FsRefused):
                sess2.open_staged(auth)
            with pytest.raises(fg.FsRefused):
                issue(sess2, st, files)
            if end == "session":
                res = sess2.place_by_handle(src, *dest(lib), record=rec.sub(item))
                assert res.outcome == "refused"
        closing(src)
        if end != "placement":
            assert unheld(lp(files["output.pdf"][1]))
    finally:
        st.close()


# --- H1 -------------------------------------------------------------------------------------------


def _dir_authorized(lib):
    kill(run_until(lib, "txn", "replace:before_delete", "", 2))  # the folder authorized
    data = record(lib)
    entry = next(e for e in data["cleanup"] if e["kind"] == "dir")
    assert entry["state"] == "authorized"
    return attempt_dir(lib)


def test_h1_a_folder_that_cant_be_inspected_is_never_reoccupied(lib):
    folder = _dir_authorized(lib)
    blocker = fg._open(
        str(folder), ps.FILE_LIST_DIRECTORY, 0, ps.OPEN_EXISTING, ps.FLAG_BACKUP_SEMANTICS
    )  # (no sharing: inspection is refused)
    try:
        for _ in range(2):
            recover(lib)
        data = record(lib)  # not retired
        entry = next(e for e in data["cleanup"] if e["kind"] == "dir")
        assert entry["state"] == "authorized"  # never "reoccupied" from a failed look
        assert data["state"] == "UNRESOLVED"
        before = (fg.PUBLICATIONS["count"], data)
        recover(lib)
        assert (fg.PUBLICATIONS["count"], record(lib)) == before  # stable while busy
    finally:
        fg._close(blocker)
    for _ in range(2):
        recover(lib)  # released: authorized resumption
    assert records(lib) == [] and not folder.exists()
    assert (lp(lib) / "books" / NAME).read_bytes() == rebuilt(ORIGINAL)
    before = fg.PUBLICATIONS["count"]
    recover(lib)
    assert fg.PUBLICATIONS["count"] == before


def test_h1_a_folder_whose_identity_cant_be_read_is_never_reoccupied(lib, monkeypatch):
    folder = _dir_authorized(lib)
    real = fg.identity

    def failing(h):
        ident = real(h)
        if ident.is_dir and fg.same_path(ident.dos_path, ps.long_path(str(folder))):
            raise ps.NativeError("GetFileInformationByHandleEx", 5)
        return ident

    monkeypatch.setattr(fg, "identity", failing)
    for _ in range(2):
        recover(lib)
    data = record(lib)
    assert next(e for e in data["cleanup"] if e["kind"] == "dir")["state"] == "authorized"
    before = fg.PUBLICATIONS["count"]
    recover(lib)
    assert fg.PUBLICATIONS["count"] == before
    monkeypatch.setattr(fg, "identity", real)
    for _ in range(2):
        recover(lib)
    assert records(lib) == [] and not folder.exists()


def test_h1_a_verified_absent_folder_after_authorization_settles(lib):
    folder = _dir_authorized(lib)
    for f in os.listdir(folder):
        os.remove(folder / f)
    os.rmdir(folder)
    for _ in range(2):
        recover(lib)
    assert records(lib) == []


def test_h1_a_verified_different_folder_settles_as_reoccupied_and_is_left(lib):
    folder = _dir_authorized(lib)
    for f in os.listdir(folder):
        os.remove(folder / f)
    os.rmdir(folder)
    folder.mkdir()
    (folder / "theirs.txt").write_bytes(b"someone else's")
    for _ in range(2):
        recover(lib)
    assert records(lib) == []  # verified reoccupation is final
    assert (folder / "theirs.txt").read_bytes() == b"someone else's"


# --- H6 -------------------------------------------------------------------------------------------


def _ocr_input_with(executable: str, font_name: str) -> bytes:
    """A page that paints with a tiling pattern, or shows text in a Type 3 font, whose own
    content selects `font_name` through the page's shared /Font dictionary."""
    from pypdf import PdfWriter
    from pypdf.generic import (
        ArrayObject,
        DecodedStreamObject,
        DictionaryObject,
        FloatObject,
        NameObject,
        NumberObject,
    )
    from test_pdf_correspondence import _input

    base = _input(None, image=False, form=False, annot=False)
    w = PdfWriter(clone_from=io.BytesIO(base))
    page = w.pages[0]
    res = page["/Resources"].get_object()
    fonts_ref = res.raw_get("/Font")
    inner = DictionaryObject({NameObject("/Font"): fonts_ref})
    body = f"BT {font_name} 8 Tf 1 1 Td (x) Tj ET".encode()

    def nums(*v):
        return ArrayObject([NumberObject(x) for x in v])

    content = DecodedStreamObject()
    if executable == "pattern":
        pat = DecodedStreamObject()
        for k, v in {"/Type": NameObject("/Pattern"), "/PatternType": NumberObject(1),
                     "/PaintType": NumberObject(1), "/TilingType": NumberObject(1),
                     "/BBox": nums(0, 0, 10, 10), "/XStep": NumberObject(10),
                     "/YStep": NumberObject(10), "/Resources": inner}.items():  # fmt: skip
            pat[NameObject(k)] = v
        pat.set_data(body)
        res[NameObject("/Pattern")] = DictionaryObject({NameObject("/P1"): w._add_object(pat)})
        content.set_data(page.get_contents().get_data()
                         + b"\nq /Pattern cs /P1 scn 0 0 50 50 re f Q\n")  # fmt: skip
    elif executable in ("softmask", "postscript", "pattern-kind-3"):
        form = DecodedStreamObject()
        for k, v in {"/Type": NameObject("/XObject"), "/Subtype": NameObject("/Form"),
                     "/BBox": nums(0, 0, 50, 50), "/Resources": inner}.items():  # fmt: skip
            form[NameObject(k)] = v
        form.set_data(body)
        if executable == "softmask":
            mask = DictionaryObject({NameObject("/S"): NameObject("/Luminosity"),
                                     NameObject("/G"): w._add_object(form)})  # fmt: skip
            gs = DictionaryObject({NameObject("/Type"): NameObject("/ExtGState"),
                                   NameObject("/SMask"): mask})  # fmt: skip
            res[NameObject("/ExtGState")] = DictionaryObject(
                {NameObject("/GS1"): w._add_object(gs)}
            )
            extra = b"\nq /GS1 gs 0 0 50 50 re f Q\n"
        elif executable == "postscript":
            form[NameObject("/Subtype")] = NameObject("/PS")
            res[NameObject("/XObject")] = DictionaryObject({NameObject("/PS1"):
                                                            w._add_object(form)})  # fmt: skip
            extra = b"\nq /PS1 Do Q\n"
        else:
            form[NameObject("/PatternType")] = NumberObject(3)
            res[NameObject("/Pattern")] = DictionaryObject({NameObject("/P1"):
                                                            w._add_object(form)})  # fmt: skip
            extra = b"\nq /Pattern cs /P1 scn 0 0 50 50 re f Q\n"
        content.set_data(page.get_contents().get_data() + extra)
    else:
        proc = DecodedStreamObject()
        proc.set_data(b"5 0 d0 " + body)
        t3 = DictionaryObject()
        for k, v in {"/Type": NameObject("/Font"), "/Subtype": NameObject("/Type3"),
                     "/FontBBox": nums(0, 0, 10, 10),
                     "/FontMatrix": ArrayObject([FloatObject(0.1), NumberObject(0),
                                                 NumberObject(0), FloatObject(0.1),
                                                 NumberObject(0), NumberObject(0)]),
                     "/CharProcs": DictionaryObject({NameObject("/a"): w._add_object(proc)}),
                     "/Encoding": DictionaryObject({NameObject("/Differences"): ArrayObject(
                         [NumberObject(97), NameObject("/a")])}),
                     "/FirstChar": NumberObject(97), "/LastChar": NumberObject(97),
                     "/Widths": nums(5), "/Resources": inner}.items():  # fmt: skip
            t3[NameObject(k)] = v
        fonts_ref.get_object()[NameObject("/T3")] = w._add_object(t3)
        content.set_data(page.get_contents().get_data() + b"\nBT /T3 12 Tf 20 20 Td (a) Tj ET\n")
    page[NameObject("/Contents")] = w._add_object(content)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


@pytest.fixture
def ocr_boxes(monkeypatch):
    import ocr_pdf

    monkeypatch.setattr(ocr_pdf, "ocr_boxes",
                        lambda path, i, document=None: [[60, 90, 140, 105, "Hello"]] if i == 0
                        else [])  # fmt: skip


def _ocr(tmp_path, data):
    import ocr_pdf

    src, dst = tmp_path / "in.pdf", tmp_path / "out.pdf"
    src.write_bytes(data)
    ocr_pdf.add_text_layer(src, dst)
    return dst.read_bytes()


@pytest.mark.parametrize("executable", ["pattern", "type3", "softmask"])
def test_h6_an_executable_resource_newly_resolvable_is_refused(tmp_path, ocr_boxes, executable):
    from pdf_correspondence import NotVerifiable, validate_ocr

    original = _ocr_input_with(executable, "/F1-0")  # unresolved in the original
    rebuilt_pdf = _ocr(tmp_path, original)  # the text layer adds /F1-0 to the shared dict
    with pytest.raises(NotVerifiable):
        validate_ocr(original, rebuilt_pdf)


@pytest.mark.parametrize("executable", ["pattern", "type3", "softmask"])
def test_h6_an_executable_resource_that_resolves_is_accepted(tmp_path, ocr_boxes, executable):
    from pdf_correspondence import validate_ocr

    original = _ocr_input_with(executable, "/F1")
    validate_ocr(original, _ocr(tmp_path, original))


@pytest.mark.parametrize("executable", ["postscript", "pattern-kind-3"])
def test_h6_executable_content_outside_the_supported_subset_is_refused(tmp_path, ocr_boxes,
                                                                     executable):  # fmt: skip
    from pdf_correspondence import NotVerifiable, validate_ocr

    original = _ocr_input_with(executable, "/F1")  # even when every name resolves
    with pytest.raises(NotVerifiable, match="can't be verified"):
        validate_ocr(original, _ocr(tmp_path, original))
