"""B46 Batch 2 implementation revision 3: regressions for Codex Implementation Review Round 3.
High 1: a staged-authority binding refusal rolls back through a legal record. High 2: a bound
authority depends on the attempt folder's continuously held ownership. High 3: Type 3 glyph
procedures are checked under their owning font's resource context; cyclic resources are
refused. Temporary libraries with invented files only."""

import io
import json
import os

import fsguard as fg
import pytest
import safe_move as sm
from fsguard_support import lp, ops_dir
from test_batch2_rev2 import SHA, STAGED, closing, controller, dest, issue, staged, unheld
from test_pdf_replacement_txn import NAME, ORIGINAL, live_or_none, records, recover, register, run


@pytest.fixture
def lib(tmp_path):
    lib = tmp_path / "lib"
    (lp(lib) / "books").mkdir(parents=True)
    (lp(lib) / "books" / NAME).write_bytes(ORIGINAL)
    register(lib)
    yield lib
    for k in [k for k in fg.HOOKS if k.startswith(("replace:", "_"))]:
        fg.HOOKS.pop(k, None)


# --- High 1 -----------------------------------------------------------------------------------


def refuse_binding(monkeypatch):
    def refused(self, rec, item):
        self.revoke()
        raise fg.FsRefused("changed", "injected binding refusal")

    monkeypatch.setattr(sm.StagedAuthority, "bind", refused)


def refuse_admission(monkeypatch):
    monkeypatch.setattr(sm.StagedAuthority, "admits", lambda self, *a: False)


def validated_publications(monkeypatch) -> list[dict]:
    """Every replacement-record publication, each checked by the authoritative validator."""
    real, seen = fg._p11_publish, []

    def spy(ops, rec, data):
        if rec.startswith("place-"):
            d = json.loads(data)
            assert fg.validate_record(rec, d, "ok") == "", (rec, d)
            seen.append(d)
        return real(ops, rec, data)

    monkeypatch.setattr(fg, "_p11_publish", spy)
    return seen


def staging(lib) -> list[str]:
    st = lp(lib) / ".cache" / "replacement-staging"
    return sorted(os.listdir(st)) if st.exists() else []


@pytest.mark.parametrize("refusal", [refuse_binding, refuse_admission],
                         ids=["binding", "admission"])  # fmt: skip
def test_high1_a_refused_install_rolls_back_through_legal_records(lib, monkeypatch, refusal):
    before = fg.read_evidence(str(lp(lib) / "books" / NAME)).identity.key
    refusal(monkeypatch)
    pubs = validated_publications(monkeypatch)
    renames = []
    real_rename = fg.rename_by_handle

    def watch(*a, **k):
        renames.append(a[1:])
        return real_rename(*a, **k)

    monkeypatch.setattr(fg, "rename_by_handle", watch)
    out = run(lib)
    assert out.kind == "rolled_back", out
    assert pubs and all("install" not in [i["role"] for i in d["items"]] for d in pubs)
    assert len(renames) == 2  # the preserve and the return only: no install placement
    assert pubs[-1]["state"] == "ROLLED_BACK"
    assert live_or_none(lib) == ORIGINAL  # the exact original object and bytes
    assert fg.read_evidence(str(lp(lib) / "books" / NAME)).identity.key == before
    assert records(lib) == [] and staging(lib) == []  # cleaned up and retired
    n = fg.PUBLICATIONS["count"]
    recover(lib)
    assert fg.PUBLICATIONS["count"] == n


@pytest.mark.parametrize("outcome", ["NOT_PUBLISHED", "PUBLISHED_THEN_FAILED", "UNCERTAIN"])
def test_high1_a_failed_rollback_publication_recovers_from_the_prior_state(lib, monkeypatch,
                                                                           outcome):  # fmt: skip
    """The rollback item's first publication fails: no further move, every durable record
    legal, and recovery restores the original from the prior authoritative state."""
    before = fg.read_evidence(str(lp(lib) / "books" / NAME)).identity.key
    refuse_binding(monkeypatch)
    real = fg._p11_publish

    def failing(ops, rec, data):
        if rec.startswith("place-"):
            d = json.loads(data)
            if any(i["role"] == "rollback" for i in d["items"]):
                if outcome != "NOT_PUBLISHED":
                    real(ops, rec, data)
                raise fg.RecordNotWritten(outcome, rec, "injected")
        return real(ops, rec, data)

    monkeypatch.setattr(fg, "_p11_publish", failing)
    out = run(lib)
    assert out.kind == "unresolved" and out.reason == "record"
    monkeypatch.undo()
    (name,) = records(lib)
    data = json.loads((ops_dir(lib) / name).read_bytes())
    assert fg.validate_record(name, data, "ok") == ""
    assert live_or_none(lib) is None  # nothing moved after the failure
    pubs = validated_publications(monkeypatch)
    for _ in range(3):
        recover(lib)
    assert pubs  # (each one validated under its real name by the spy)
    assert live_or_none(lib) == ORIGINAL and records(lib) == [] and staging(lib) == []
    assert fg.read_evidence(str(lp(lib) / "books" / NAME)).identity.key == before
    n = fg.PUBLICATIONS["count"]
    recover(lib)
    assert fg.PUBLICATIONS["count"] == n


# --- High 2 -----------------------------------------------------------------------------------


def nothing_placed(lib, files, rec):
    assert sorted(os.listdir(lp(lib) / "books")) == [NAME]
    assert rec.data["items"][-1] == {"role": "install", "ordinal": 1}  # no INTENT, no effect
    assert os.path.exists(lp(files["output.pdf"][1]))  # still in its attempt


def test_high2_closing_the_attempt_after_binding_refuses_the_placement(lib):
    """Round 3's reproduction: issue, bind, close the attempt hold, place."""
    st, files = staged(lib)
    try:
        with sm.placement_session(lib) as sess:
            src, auth = issue(sess, st, files)
            try:
                rec, item = controller(sess, st, src)
                auth.bind(rec, item)
                st.dir.close()
                assert auth.state == "revoked"
                res = sess.place_by_handle(src, *dest(lib), record=rec.sub(item))
                assert res.outcome == "refused" and res.record is None
                nothing_placed(lib, files, rec)
            finally:
                closing(src)
        assert unheld(lp(files["output.pdf"][1]))
    finally:
        st.close()


@pytest.mark.parametrize("when", ["after-issuance", "transfer-after-binding"])
def test_high2_releasing_the_attempt_ends_the_authority(lib, when):
    st, files = staged(lib)
    try:
        with sm.placement_session(lib) as sess:
            src, auth = issue(sess, st, files)
            try:
                rec, item = controller(sess, st, src)
                if when == "after-issuance":
                    st.dir.close()
                    with pytest.raises(fg.FsRefused):
                        auth.bind(rec, item)
                else:
                    auth.bind(rec, item)
                    fg._close(st.dir.take())  # the hold handed elsewhere
                assert auth.state == "revoked"
                res = sess.place_by_handle(src, *dest(lib), record=rec.sub(item))
                assert res.outcome == "refused"
                nothing_placed(lib, files, rec)
            finally:
                closing(src)
    finally:
        st.close()


def test_high2_reopening_the_same_folder_revives_nothing(lib):
    st, files = staged(lib)
    try:
        with sm.placement_session(lib) as sess:
            src, auth = issue(sess, st, files)
            try:
                st.dir.close()
                parent = fg.HeldDir(fg.shown(st.dir.parent_final))
                reopened = fg.OwnedDir.reopen(parent, st.dir.name, st.dir.identity.as_record())
                parent.close()
                try:
                    assert reopened is not None and reopened.authority is None
                    with pytest.raises(fg.FsRefused):  # a reopened hold never issues
                        sm.StagedAuthority.establish(
                            reopened,
                            op=st.dir.name,
                            expect_identity=files["output.pdf"][0].as_record(),
                            expect_sha256=SHA,
                            dest_dir=dest(lib)[0],
                            dest_name=dest(lib)[1],
                        )
                    st.dir = reopened  # (even put in the attempt's place)
                    rec, item = controller(sess, st, src)
                    with pytest.raises(fg.FsRefused):
                        auth.bind(rec, item)
                    res = sess.place_by_handle(src, *dest(lib), record=rec.sub(item))
                    assert res.outcome == "refused"
                    nothing_placed(lib, files, rec)
                finally:
                    reopened.close()
            finally:
                closing(src)
    finally:
        st.close()


def test_high2_the_attempt_cant_be_released_during_the_placement(lib):
    """Admitted and consumed, the ownership is pinned until the placement's effect is done:
    closing or transferring it in between is refused (no check-then-use gap)."""
    st, files = staged(lib)
    tried = []
    try:
        with sm.placement_session(lib) as sess:
            src, auth = issue(sess, st, files)
            try:
                rec, item = controller(sess, st, src)
                auth.bind(rec, item)

                def release(**_):
                    for attempt in (st.dir.close, st.dir.take):
                        try:
                            attempt()
                            tried.append("released")
                        except fg.FsRefused as e:
                            tried.append(e.reason)

                fg.HOOKS["_before_rename"] = release
                res = sess.place_by_handle(src, *dest(lib), record=rec.sub(item))
                fg.HOOKS.pop("_before_rename")
                assert res.outcome == "moved"
                assert tried == ["busy", "busy"]
                assert st.dir.handle is not None and not st.dir.pinned  # held, unpinned after
            finally:
                closing(src)
        assert (lp(lib) / "books" / "installed.pdf").read_bytes() == STAGED
    finally:
        fg.HOOKS.pop("_before_rename", None)
        st.close()


def test_high2_session_end_and_ordinary_install(lib):
    st, files = staged(lib)
    try:
        with sm.placement_session(lib) as sess:
            src, auth = issue(sess, st, files)
            rec, item = controller(sess, st, src)
            auth.bind(rec, item)
        assert auth.state == "revoked"  # the session ended
        with sm.placement_session(lib) as sess2:
            assert sess2.place_by_handle(src, *dest(lib), record=rec.sub(item)).outcome == (
                "refused")  # fmt: skip
        closing(src)
    finally:
        st.close()
    # the ordinary transaction: continuous ownership, one install
    assert run(lib).kind == "committed"


# --- High 3 -----------------------------------------------------------------------------------


def _t3_input(font_resources: str, glyph_font: str, also_in_form: bool = False) -> bytes:
    """A page showing text in a Type 3 font whose glyph procedure selects `glyph_font`. The
    font's /Resources: "empty" (explicit, empty), "own" (its own /Font dictionary holding
    /F1, distinct from the page's), "shared" (the page's /Font dictionary), "absent". With
    `also_in_form`, a form XObject (its own resources: the Type 3 font only) also uses it."""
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

    w = PdfWriter(clone_from=io.BytesIO(_input(None, image=False, form=False, annot=False)))
    page = w.pages[0]
    res = page["/Resources"].get_object()
    fonts_ref = res.raw_get("/Font")

    def nums(*v):
        return ArrayObject([NumberObject(x) for x in v])

    proc = DecodedStreamObject()
    proc.set_data(f"5 0 d0 BT {glyph_font} 8 Tf 1 1 Td (x) Tj ET".encode())
    t3 = DictionaryObject()
    for k, v in {"/Type": NameObject("/Font"), "/Subtype": NameObject("/Type3"),
                 "/FontBBox": nums(0, 0, 10, 10),
                 "/FontMatrix": ArrayObject([FloatObject(0.1), NumberObject(0), NumberObject(0),
                                             FloatObject(0.1), NumberObject(0), NumberObject(0)]),
                 "/CharProcs": DictionaryObject({NameObject("/a"): w._add_object(proc)}),
                 "/Encoding": DictionaryObject({NameObject("/Differences"): ArrayObject(
                     [NumberObject(97), NameObject("/a")])}),
                 "/FirstChar": NumberObject(97), "/LastChar": NumberObject(97),
                 "/Widths": nums(5)}.items():  # fmt: skip
        t3[NameObject(k)] = v
    if font_resources == "empty":
        t3[NameObject("/Resources")] = DictionaryObject()
    elif font_resources == "own":
        own = DictionaryObject({NameObject("/F1"): fonts_ref.get_object().raw_get("/F1")})
        t3[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): own})
    elif font_resources == "shared":
        t3[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): fonts_ref})
    t3_ref = w._add_object(t3)
    fonts_ref.get_object()[NameObject("/T3")] = t3_ref
    extra = b"\nBT /T3 12 Tf 20 20 Td (a) Tj ET\n"
    if also_in_form:
        form = DecodedStreamObject()
        for k, v in {"/Type": NameObject("/XObject"), "/Subtype": NameObject("/Form"),
                     "/BBox": nums(0, 0, 50, 50),
                     "/Resources": DictionaryObject({NameObject("/Font"): DictionaryObject(
                         {NameObject("/T3"): t3_ref})})}.items():  # fmt: skip
            form[NameObject(k)] = v
        form.set_data(b"BT /T3 12 Tf 5 5 Td (a) Tj ET")
        res[NameObject("/XObject")] = DictionaryObject({NameObject("/X1"): w._add_object(form)})
        extra += b"q /X1 Do Q\n"
    content = DecodedStreamObject()
    content.set_data(page.get_contents().get_data() + extra)
    page[NameObject("/Contents")] = w._add_object(content)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def _cyclic_input() -> bytes:
    """A form XObject whose own resources name itself, and which draws itself."""
    from pypdf import PdfWriter
    from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject
    from pypdf.generic import NumberObject as N
    from test_pdf_correspondence import _input

    w = PdfWriter(clone_from=io.BytesIO(_input(None, image=False, form=False, annot=False)))
    page = w.pages[0]
    form = DecodedStreamObject()
    form.set_data(b"q /X1 Do Q")
    ref = w._add_object(form)
    for k, v in {"/Type": NameObject("/XObject"), "/Subtype": NameObject("/Form"),
                 "/BBox": ArrayObject([N(0), N(0), N(10), N(10)]),
                 "/Resources": DictionaryObject({NameObject("/XObject"): DictionaryObject(
                     {NameObject("/X1"): ref})})}.items():  # fmt: skip
        form[NameObject(k)] = v
    res = page["/Resources"].get_object()
    res[NameObject("/XObject")] = DictionaryObject({NameObject("/X1"): ref})
    content = DecodedStreamObject()
    content.set_data(page.get_contents().get_data() + b"\nq /X1 Do Q\n")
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


REFUSED = [
    ("empty", "/F1", False),  # Round 3's reproduction: resolves only through the page
    ("own", "/F1-0", False),  # unresolved in the font's own context; added only to the page's
    ("shared", "/F1-0", False),  # unresolved originally; the text layer adds it there
    ("absent", "/F1", True),  # the page's use resolves; the form's use (its context) doesn't
]
ACCEPTED = [("own", "/F1", False), ("shared", "/F1", False), ("absent", "/F1", False)]


REFUSED_IDS = [f"{r[0]}-{r[1]}-{'form' if r[2] else 'page'}" for r in REFUSED]


@pytest.mark.parametrize("font_resources,glyph_font,also_in_form", REFUSED, ids=REFUSED_IDS)
def test_high3_a_glyph_is_checked_under_its_own_context(tmp_path, ocr_boxes, font_resources,
                                                        glyph_font, also_in_form):  # fmt: skip
    from pdf_correspondence import NotVerifiable, validate_ocr

    original = _t3_input(font_resources, glyph_font, also_in_form)
    with pytest.raises(NotVerifiable, match="doesn't have"):
        validate_ocr(original, _ocr(tmp_path, original))


@pytest.mark.parametrize("font_resources,glyph_font,also_in_form", ACCEPTED,
                         ids=[f"{r[0]}-{r[1]}" for r in ACCEPTED])  # fmt: skip
def test_high3_a_glyph_resolving_in_its_context_is_accepted(tmp_path, ocr_boxes, font_resources,
                                                            glyph_font, also_in_form):  # fmt: skip
    from pdf_correspondence import validate_ocr

    original = _t3_input(font_resources, glyph_font, also_in_form)
    validate_ocr(original, _ocr(tmp_path, original))


def test_high3_a_cyclic_resource_graph_is_refused(tmp_path, ocr_boxes):
    from pdf_correspondence import NotVerifiable, validate_ocr

    original = _cyclic_input()
    with pytest.raises(NotVerifiable, match="cyclic"):
        validate_ocr(original, _ocr(tmp_path, original))


def test_high3_a_glyph_procedure_with_its_own_resources_is_refused(tmp_path, ocr_boxes):
    from pdf_correspondence import NotVerifiable, validate_ocr
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import DictionaryObject, NameObject

    w = PdfWriter(clone_from=PdfReader(io.BytesIO(_t3_input("own", "/F1"))))
    t3 = w.pages[0]["/Resources"]["/Font"]["/T3"].get_object()
    t3["/CharProcs"]["/a"].get_object()[NameObject("/Resources")] = DictionaryObject()
    buf = io.BytesIO()
    w.write(buf)
    original = buf.getvalue()
    with pytest.raises(NotVerifiable, match="resources of its own"):
        validate_ocr(original, _ocr(tmp_path, original))
