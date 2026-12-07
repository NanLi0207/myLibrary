"""B46 Batch 2, R35-R37: the page-correspondence proof against myLibrary's actual PDF writers.

Positive cases run the real project writers: ocr_pdf.add_text_layer (ReportLab overlay merged by
pypdf; deterministic OCR boxes injected at the OCR boundary, the Windows Arial TrueType path) and
add_bookmarks.write_bookmarks (its replacement boundary intercepted). Negative controls change
exactly one rendering-relevant thing each. All inputs are invented and built here."""

import io
import sys

import add_bookmarks
import ocr_pdf
import pytest
from pdf_correspondence import NotVerifiable, validate_bookmarks, validate_ocr
from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import FreeText
from pypdf.generic import ArrayObject, NameObject, NumberObject, TextStringObject
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

BOXES = {
    0: [
        [60, 90, 140, 105, "Hello"],
        [150, 90, 230, 105, "Wörld"],
        [60, 130, 120, 145, "αβγ"],
    ],  # fmt: skip
    2: [[60, 200, 160, 215, "Searchable"]],
}


def _input(tmp_path, *, rotated=False, image=True, form=True, annot=True) -> bytes:
    """Four pages: text, an image, a nested form XObject, a page without OCR boxes; a shared
    font dictionary; optionally a rotated last page and an annotation."""
    out = io.BytesIO()
    c = canvas.Canvas(out, pagesize=(300, 400))
    c.setFont("Helvetica", 12)
    c.drawString(50, 300, "Scanned page one")
    c.showPage()
    c.setFont("Helvetica", 12)
    c.drawString(50, 300, "Page two")
    if image:
        img = Image.new("L", (8, 8), 128)
        c.drawImage(ImageReader(img), 50, 50, 40, 40)
    c.showPage()
    if form:
        c.beginForm("logo")
        c.rect(10, 10, 30, 30)
        c.endForm()
    c.setFont("Helvetica", 12)
    c.drawString(50, 300, "Page three")
    if form:
        c.doForm("logo")
    c.showPage()
    c.setFont("Helvetica", 12)
    c.drawString(50, 300, "Page four without boxes")
    c.showPage()
    c.save()
    w = PdfWriter(clone_from=io.BytesIO(out.getvalue()))
    if rotated:
        w.pages[3].rotate(90)
    if annot:
        w.add_annotation(0, FreeText(text="my note", rect=(10, 10, 120, 40)))
    data = io.BytesIO()
    w.write(data)
    return data.getvalue()


@pytest.fixture
def ocr_env(tmp_path, monkeypatch):
    monkeypatch.setattr(ocr_pdf, "ocr_boxes", lambda path, i, document=None: BOXES.get(i, []))
    return tmp_path


def _ocr(tmp_path, data: bytes) -> bytes:
    src, dst = tmp_path / "in.pdf", tmp_path / "out.pdf"
    src.write_bytes(data)
    ocr_pdf.add_text_layer(src, dst)  # the actual project writer
    return dst.read_bytes()


# --- R35: OCR positive ------------------------------------------------------------------------


@pytest.mark.skipif(sys.platform != "win32", reason="the Windows font path")
def test_r35_real_ocr_writer_output_passes_and_is_searchable(ocr_env):
    original = _input(ocr_env, rotated=True)
    rebuilt = _ocr(ocr_env, original)
    assert ocr_pdf._font_name() == "OCRText"  # the Windows Arial TrueType path was used
    fonts = {
        str(f.get_object().get("/BaseFont"))
        for f in PdfReader(io.BytesIO(rebuilt)).pages[0]["/Resources"]["/Font"].values()
    }
    assert any(b.endswith("+ArialMT") for b in fonts)  # a TrueType subset, as emitted
    text = PdfReader(io.BytesIO(rebuilt)).pages[0].extract_text()
    assert "Hello" in text and "Wörld" in text and "αβγ" in text  # searchable now
    assert "Searchable" in PdfReader(io.BytesIO(rebuilt)).pages[2].extract_text()
    digest = validate_ocr(original, rebuilt)
    assert len(digest) == 64


def test_r35_inherited_resources_and_unrotated_input(ocr_env):
    original = _input(ocr_env, image=False, form=False, annot=False)
    w = PdfWriter(clone_from=io.BytesIO(original))
    shared = w.pages[0]["/Resources"]
    for p in w.pages:  # resources inherited from the page tree instead of each page
        del p[NameObject("/Resources")]
    w._root_object["/Pages"].get_object()[NameObject("/Resources")] = shared
    data = io.BytesIO()
    w.write(data)
    original = data.getvalue()
    validate_ocr(original, _ocr(ocr_env, original))


def test_r35_dormant_adapter_matches_the_real_writer(ocr_env):
    original = _input(ocr_env)
    (ocr_env / "live.pdf").write_bytes(original)
    rebuilt = ocr_pdf.text_layer_bytes(original, ocr_env / "live.pdf")
    validate_ocr(original, rebuilt)
    real = _ocr(ocr_env, original)
    for a, b in zip(PdfReader(io.BytesIO(real)).pages, PdfReader(io.BytesIO(rebuilt)).pages,
                    strict=True):  # fmt: skip
        assert a.get_contents().get_data() == b.get_contents().get_data()


# --- R36: bookmarks positive ------------------------------------------------------------------


MARKS = [add_bookmarks.Mark("1 Basics", 0, [add_bookmarks.Mark("1.1 Rays", 1)]),
         add_bookmarks.Mark("2 Lenses", 2)]  # fmt: skip


def _bookmarked(tmp_path, monkeypatch, data: bytes) -> bytes:
    pdf = tmp_path / "live.pdf"
    pdf.write_bytes(data)
    monkeypatch.setattr(add_bookmarks, "OUTPUT_DIR", tmp_path / "out")
    captured = {}

    def intercept(live, new, keep, *, source):  # the legacy replacement boundary
        captured["bytes"] = new.read_bytes()

    monkeypatch.setattr(add_bookmarks, "replace_pdf", intercept)
    add_bookmarks.write_bookmarks(pdf, MARKS)  # the actual project writer
    return captured["bytes"]


def test_r36_real_bookmark_writer_output_passes(tmp_path, monkeypatch):
    original = _input(tmp_path)
    rebuilt = _bookmarked(tmp_path, monkeypatch, original)
    validate_bookmarks(original, rebuilt, MARKS)
    r = PdfReader(io.BytesIO(rebuilt))
    assert [o.title for o in r.outline if not isinstance(o, list)] == ["1 Basics", "2 Lenses"]
    assert all(o["/Type"] == "/Fit" for o in r.outline if not isinstance(o, list))
    adapter = add_bookmarks.bookmarked_bytes(original, MARKS)
    validate_bookmarks(original, adapter, MARKS)


# --- R37: negative controls -------------------------------------------------------------------


def _edit(data: bytes, change) -> bytes:
    w = PdfWriter(clone_from=io.BytesIO(data))
    change(w)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def _refused(fn, *args):
    with pytest.raises(NotVerifiable) as e:
        fn(*args)
    return e.value


def test_r37_swapped_same_size_pages(ocr_env):
    original = _input(ocr_env, image=False, form=False, annot=False)

    def swap(w):
        pages = w._root_object["/Pages"].get_object()["/Kids"]
        pages[0], pages[1] = pages[1], pages[0]

    assert _refused(validate_ocr, original, _edit(_ocr(ocr_env, original), swap))


def test_r37_changed_resource_with_identical_operations(ocr_env):
    original = _input(ocr_env)

    def base(w):
        font = w.pages[1]["/Resources"]["/Font"]["/F1"].get_object()
        font[NameObject("/BaseFont")] = NameObject("/Courier")

    e = _refused(validate_ocr, original, _edit(_ocr(ocr_env, original), base))
    assert e.page is not None


def test_r37_image_decode_changed_with_identical_samples(ocr_env):
    original = _input(ocr_env)

    def decode(w):
        for obj in w.pages[1]["/Resources"]["/XObject"].values():
            img = obj.get_object()
            if img.get("/Subtype") == "/Image":
                img[NameObject("/Decode")] = ArrayObject([NumberObject(1), NumberObject(0)])

    _refused(validate_ocr, original, _edit(_ocr(ocr_env, original), decode))


def test_r37_nested_form_changed(ocr_env):
    original = _input(ocr_env)

    def form(w):
        from pypdf.generic import DecodedStreamObject

        xobjects = w.pages[2]["/Resources"]["/XObject"]
        for name, obj in list(xobjects.items()):
            f = obj.get_object()
            if f.get("/Subtype") == "/Form":  # the same dictionary, other drawing
                new = DecodedStreamObject()
                for k, v in f.items():
                    if k not in ("/Filter", "/Length", "/DecodeParms"):
                        new[NameObject(k)] = v
                new.set_data(b"0 0 50 50 re f")
                xobjects[NameObject(name)] = w._add_object(new)

    _refused(validate_ocr, original, _edit(_ocr(ocr_env, original), form))


def test_r37_annotation_altered_with_the_same_count(ocr_env):
    original = _input(ocr_env)

    def annot(w):
        a = w.pages[0]["/Annots"][0].get_object()
        a[NameObject("/Contents")] = TextStringObject("someone else's note")

    _refused(validate_ocr, original, _edit(_ocr(ocr_env, original), annot))


def test_r37_visible_overlay(ocr_env, monkeypatch):
    import reportlab.pdfgen.textobject as to

    monkeypatch.setattr(to.PDFTextObject, "setTextRenderMode",
                        lambda self, mode: self._code.append("0 Tr"))  # fmt: skip
    original = _input(ocr_env)
    e = _refused(validate_ocr, original, _ocr(ocr_env, original))
    assert "visible" in e.reason


def test_r37_overlay_that_draws(ocr_env, monkeypatch):
    def drawing(width, height, boxes):  # the real overlay's text, plus a filled rectangle
        buffer = io.BytesIO()
        page = canvas.Canvas(buffer, pagesize=(width, height))
        text = page.beginText()
        text.setTextRenderMode(3)
        text.setTextOrigin(10, 10)
        text.textOut("hidden ")
        page.drawText(text)
        page.rect(0, 0, 10, 10, fill=1)
        page.showPage()
        page.save()
        buffer.seek(0)
        return PdfReader(buffer).pages[0]

    monkeypatch.setattr(ocr_pdf, "text_overlay", drawing)
    original = _input(ocr_env)
    _refused(validate_ocr, original, _ocr(ocr_env, original))


def test_r37_extra_page_key_and_added_outline(ocr_env):
    original = _input(ocr_env)
    rebuilt = _ocr(ocr_env, original)
    _refused(validate_ocr, original,
             _edit(rebuilt, lambda w: w.pages[0].__setitem__(NameObject("/Foo"),
                                                              NameObject("/Bar"))))  # fmt: skip
    _refused(validate_ocr, original, _edit(rebuilt, lambda w: w.add_outline_item("x", 0)))


def test_r37_bookmark_with_another_view(tmp_path, monkeypatch):
    from pypdf.generic import Fit

    original = _input(tmp_path)

    def xyz(w):
        w.add_outline_item("1 Basics", 0, fit=Fit.xyz(0, 0, 1))
        w.page_mode = "/UseOutlines"

    _refused(validate_bookmarks, original, _edit(original, xyz),
             [add_bookmarks.Mark("1 Basics", 0)])  # fmt: skip


def test_r37_encrypted_and_malformed(ocr_env):
    original = _input(ocr_env)
    rebuilt = _ocr(ocr_env, original)

    def encrypt(w):
        w.encrypt("pw")

    assert "encrypted" in _refused(validate_ocr, original, _edit(rebuilt, encrypt)).reason
    _refused(validate_ocr, original, rebuilt[: len(rebuilt) // 2])
    _refused(validate_ocr, b"not a pdf", rebuilt)


# --- Implementation Review Round 1, H6 ---------------------------------------------------------


def _with_form_referring_to(data: bytes, font_name: str) -> bytes:
    """Page 1 draws a form whose content selects `font_name` through the page's own (shared)
    /Font dictionary."""
    from pypdf.generic import DecodedStreamObject, DictionaryObject

    w = PdfWriter(clone_from=io.BytesIO(data))
    page = w.pages[0]
    res = page["/Resources"].get_object()
    form = DecodedStreamObject()
    form[NameObject("/Type")] = NameObject("/XObject")
    form[NameObject("/Subtype")] = NameObject("/Form")
    form[NameObject("/BBox")] = ArrayObject(
        [NumberObject(0), NumberObject(0), NumberObject(300), NumberObject(400)]
    )
    form[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): res.raw_get("/Font")})
    form.set_data(f"BT {font_name} 12 Tf 10 10 Td (x) Tj ET".encode())
    xobjects = DictionaryObject({NameObject("/Fx"): w._add_object(form)})
    res[NameObject("/XObject")] = xobjects
    content = DecodedStreamObject()
    content.set_data(page.get_contents().get_data() + b"\nq /Fx Do Q\n")
    page[NameObject("/Contents")] = w._add_object(content)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def test_h6_a_form_reference_the_original_couldnt_resolve_is_refused(ocr_env):
    # the form selects /F1-0, which the original doesn't have; the text layer then adds a
    # font under exactly that name to the shared dictionary: the form would become renderable
    original = _with_form_referring_to(_input(ocr_env, image=False, form=False), "/F1-0")
    rebuilt = _ocr(ocr_env, original)
    assert "/F1-0" in PdfReader(io.BytesIO(rebuilt)).pages[0]["/Resources"]["/Font"]
    e = _refused(validate_ocr, original, rebuilt)
    assert "doesn't have" in e.reason


def test_h6_a_form_reference_that_resolves_is_accepted(ocr_env):
    original = _with_form_referring_to(_input(ocr_env, image=False, form=False), "/F1")
    validate_ocr(original, _ocr(ocr_env, original))


def test_h6_changed_inherited_font_resolution_is_refused(ocr_env):
    original = _input(ocr_env, image=False, form=False, annot=False)
    w = PdfWriter(clone_from=io.BytesIO(original))
    shared = w.pages[0]["/Resources"]
    for p in w.pages:
        del p[NameObject("/Resources")]
    w._root_object["/Pages"].get_object()[NameObject("/Resources")] = shared
    data = io.BytesIO()
    w.write(data)
    original = data.getvalue()
    rebuilt = _ocr(ocr_env, original)

    def courier(w):
        from pypdf.generic import DictionaryObject

        res = DictionaryObject()
        fonts = DictionaryObject(w.pages[1]["/Resources"]["/Font"].get_object())
        font = DictionaryObject(fonts["/F1"].get_object())
        font[NameObject("/BaseFont")] = NameObject("/Courier")
        fonts[NameObject("/F1")] = w._add_object(font)
        res[NameObject("/Font")] = fonts
        w.pages[1][NameObject("/Resources")] = res  # (its own: no longer the inherited one)

    _refused(validate_ocr, original, _edit(rebuilt, courier))


def test_h6_an_appearance_resource_change_is_refused(ocr_env):
    from pypdf.generic import DecodedStreamObject, DictionaryObject

    original = _input(ocr_env, image=False, form=False)
    w = PdfWriter(clone_from=io.BytesIO(original))
    annot = w.pages[0]["/Annots"][0].get_object()
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    ap = DecodedStreamObject()
    ap[NameObject("/Type")] = NameObject("/XObject")
    ap[NameObject("/Subtype")] = NameObject("/Form")
    ap[NameObject("/BBox")] = ArrayObject(
        [NumberObject(0), NumberObject(0), NumberObject(110), NumberObject(30)]
    )
    ap[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/Helv"): w._add_object(font)})}
    )
    ap.set_data(b"BT /Helv 9 Tf 2 2 Td (my note) Tj ET")
    annot[NameObject("/AP")] = DictionaryObject({NameObject("/N"): w._add_object(ap)})
    data = io.BytesIO()
    w.write(data)
    original = data.getvalue()
    rebuilt = _ocr(ocr_env, original)
    validate_ocr(original, rebuilt)  # (an appearance that resolves: accepted)

    def change(w):
        n = w.pages[0]["/Annots"][0].get_object()["/AP"]["/N"].get_object()
        f = n["/Resources"]["/Font"]["/Helv"].get_object()
        f[NameObject("/BaseFont")] = NameObject("/Courier")

    _refused(validate_ocr, original, _edit(rebuilt, change))


@pytest.mark.skipif(sys.platform != "win32", reason="the Windows font path")
def test_h6_a_truetype_subset_transition_passes(ocr_env, monkeypatch):
    # more than 256 distinct glyphs: ReportLab moves on to a second subset of the same font
    chars = [
        chr(c)
        for c in list(range(0x21, 0x7F))
        + list(range(0x100, 0x180))
        + list(range(0x391, 0x3CA))
        + list(range(0x410, 0x450))
    ]
    words = ["".join(chars[i : i + 12]) for i in range(0, len(chars), 12)]
    boxes = [[20, 20 + 12 * k, 290, 30 + 12 * k, w] for k, w in enumerate(words)]
    monkeypatch.setattr(
        ocr_pdf, "ocr_boxes", lambda path, i, document=None: boxes if i == 0 else []
    )
    original = _input(ocr_env, image=False, form=False, annot=False)
    rebuilt = _ocr(ocr_env, original)
    fonts = PdfReader(io.BytesIO(rebuilt)).pages[0]["/Resources"]["/Font"]
    subsets = sorted(
        {
            str(f.get_object().get("/BaseFont"))
            for f in fonts.values()
            if "+" in str(f.get_object().get("/BaseFont"))
        }
    )
    used = [n for n in fonts if str(fonts[n].get_object().get("/BaseFont")).endswith("ArialMT")]
    if len(used) < 2:
        pytest.skip(f"ReportLab emitted one subset here ({subsets}); no transition to test")
    validate_ocr(original, rebuilt)
    assert ocr_pdf._font_name() == "OCRText"


def _outline_edit(tmp_path, monkeypatch, change) -> tuple[bytes, bytes]:
    original = _input(tmp_path)
    rebuilt = _bookmarked(tmp_path, monkeypatch, original)

    def edit(w):
        root = w._root_object["/Outlines"].get_object()
        change(w, root)

    return original, _edit(rebuilt, edit)


@pytest.mark.parametrize("case", ["parent", "last", "prev", "cycle", "root-key", "first-last"])
def test_h6_inconsistent_outline_structure_is_refused(tmp_path, monkeypatch, case):
    def change(w, root):
        first = root["/First"].get_object()
        second = first["/Next"].get_object()
        if case == "parent":
            child = first["/First"].get_object()
            child[NameObject("/Parent")] = root.indirect_reference or w._root_object.raw_get(
                "/Outlines"
            )
        elif case == "last":
            root[NameObject("/Last")] = root.raw_get("/First")
        elif case == "prev":
            del second[NameObject("/Prev")]
        elif case == "cycle":
            second[NameObject("/Next")] = root.raw_get("/First")
        elif case == "root-key":
            root[NameObject("/Extra")] = NameObject("/Yes")
        else:
            del first[NameObject("/Last")]

    original, bad = _outline_edit(tmp_path, monkeypatch, change)
    _refused(validate_bookmarks, original, bad, MARKS)
