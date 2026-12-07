"""B46 Batch 2 (dormant until Batch 3): page-for-page proof that a rebuilt PDF is the live PDF
with only the intended change, before the replacement transaction may install it.

Two purposes, each matched to myLibrary's actual writer (Round 4 C5, addendum rev. 3 §11):
- OCR (`ocr_pdf`: ReportLab overlay merged by pypdf's writer merge): every page keeps its
  effective geometry, resources, annotations and content operations; an OCR'd page's content is
  `q <original> Q` followed by one overlay `q cm re W n <ReportLab text> Q` whose every
  text-showing operator renders invisibly (Tr 3), with only the overlay's own new fonts added;
- bookmarks (`add_bookmarks`): every page identical; only the planned outline (destinations
  [page, /Fit]) and /PageMode /UseOutlines added.

Objects are compared canonically: indirect references resolved (cycles by first-visit labels),
references to pages as page numbers (so /P and destinations are bound, not dropped), streams by
their decoded bytes and their dictionaries (minus /Length, /Filter, /DecodeParms: equivalent
recompression is allowed), numbers by value. Anything that can't be read and compared
completely is refused (NotVerifiable) before the live PDF is touched: encrypted or malformed
files, unknown operators, unsupported structures. This proves the compared structure equal; it
doesn't claim universal PDF semantic equivalence.
"""

from __future__ import annotations

import hashlib
import io
import json
import re

from pypdf import PdfReader
from pypdf.generic import (
    ArrayObject,
    BooleanObject,
    ByteStringObject,
    ContentStream,
    DictionaryObject,
    FloatObject,
    IndirectObject,
    NameObject,
    NullObject,
    NumberObject,
    StreamObject,
    TextStringObject,
)

STANDARD_14 = {"/Courier", "/Courier-Bold", "/Courier-Oblique", "/Courier-BoldOblique",
               "/Helvetica", "/Helvetica-Bold", "/Helvetica-Oblique", "/Helvetica-BoldOblique",
               "/Times-Roman", "/Times-Bold", "/Times-Italic", "/Times-BoldItalic", "/Symbol",
               "/ZapfDingbats"}  # fmt: skip
SUBSET_RE = re.compile(r"^/[A-Z]{6}\+.+$")
PROCSETS = {"/PDF", "/Text", "/ImageB", "/ImageC", "/ImageI"}
# Every operator a content stream may contain (PDF 32000-1 Annex A); anything else: refused
OPERATORS = {
    "b", "B", "b*", "B*", "BDC", "BI", "BMC", "BT", "BX", "c", "cm", "CS", "cs", "d", "d0", "d1",
    "Do", "DP", "EI", "EMC", "ET", "EX", "f", "F", "f*", "G", "g", "gs", "h", "i", "ID", "j", "J",
    "K", "k", "l", "m", "M", "MP", "n", "q", "Q", "re", "RG", "rg", "ri", "s", "S", "SC", "sc",
    "SCN", "scn", "sh", "T*", "Tc", "Td", "TD", "Tf", "Tj", "TJ", "TL", "Tm", "Tr", "Ts", "Tw",
    "Tz", "v", "w", "W", "W*", "y", "'", '"', "INLINE IMAGE",
}  # fmt: skip
TEXT_SHOW = {"Tj", "TJ", "'", '"'}
OVERLAY_TEXT_OPS = {"Tf", "TL", "Tc", "Tw", "Tz", "Tm", "Td", "TD", "T*", "Tr"} | TEXT_SHOW
INHERITED = ("/Resources", "/MediaBox", "/CropBox", "/Rotate")
PAGE_SKIP = {"/Parent", "/Contents", "/Resources", "/Annots"}
INFO_FREE = {"/Producer", "/ModDate"}


class NotVerifiable(ValueError):
    """The rebuilt PDF couldn't be proven to correspond page for page: nothing may be
    replaced. `page` is the 1-based page where known."""

    def __init__(self, reason: str, page: int | None = None):
        self.reason, self.page = reason, page
        where = f" (page {page})" if page else ""
        super().__init__(f"{reason}{where}")


class _Doc:
    def __init__(self, data: bytes, what: str):
        try:
            self.reader = PdfReader(io.BytesIO(data), strict=False)
            if self.reader.is_encrypted:
                raise NotVerifiable(f"the {what} PDF is encrypted")
            self.pages = list(self.reader.pages)
            self.root = self.reader.trailer["/Root"].get_object()
            info = self.reader.trailer.get("/Info")
            self.info = info.get_object() if info is not None else DictionaryObject()
        except NotVerifiable:
            raise
        except Exception as e:
            raise NotVerifiable(f"the {what} PDF can't be read ({type(e).__name__})") from None
        self.page_index = {}
        for i, p in enumerate(self.pages):
            ref = p.indirect_reference
            if ref is not None:
                self.page_index[(ref.idnum, ref.generation)] = i

    def effective(self, page, key):
        node = page
        for _ in range(64):
            if key in node:
                return node[key]
            parent = node.get("/Parent")
            if parent is None:
                return None
            node = parent.get_object()
        raise NotVerifiable("a page tree too deep to resolve")


class _Canon:
    """Canonical, comparable form of PDF objects within one document: independent of object
    numbering and of how the writer shares or merges identical objects (every reference is
    expanded; a reference back to an object on the current path is a cycle marker by its
    distance; a reference to a page is its page number)."""

    def __init__(self, doc: _Doc, strip: dict | None = None):
        # strip: {object key: names}: those names are left out of that dictionary object (the
        # text layers' fonts the actual writer adds, in place, to a shared /Font dictionary;
        # C5.4, also where a nested form or appearance references that same object)
        self.doc, self.streams, self.strip = doc, {}, strip or {}

    def __call__(self, obj, skip=frozenset()):
        return self.value(obj, skip, ())

    def value(self, obj, skip, path):
        if isinstance(obj, IndirectObject):
            key = (obj.idnum, obj.generation)
            if key in self.doc.page_index:
                return {"page": self.doc.page_index[key]}
            if key in path:
                return {"cycle": len(path) - path.index(key)}
            if len(path) > 200:
                raise NotVerifiable("an object graph too deep to compare")
            if key in self.streams:
                return self.streams[key]
            try:
                target = obj.get_object()
            except Exception:
                raise NotVerifiable("a dangling object reference") from None
            if key in self.strip and isinstance(target, DictionaryObject):
                target = DictionaryObject({k: v for k, v in target.items()
                                           if str(k) not in self.strip[key]})  # fmt: skip
            got = self.value(target, skip, (*path, key))
            if isinstance(target, StreamObject) and "cycle" not in json.dumps(got):
                self.streams[key] = got  # (decoding a shared font or image once)
            return got
        if isinstance(obj, StreamObject):
            try:
                data = obj.get_data()
            except Exception:
                raise NotVerifiable("a stream that can't be decoded") from None
            meta = {k: v for k, v in obj.items() if k not in ("/Length", "/Filter",
                                                              "/DecodeParms")}  # fmt: skip
            return {"stream": hashlib.sha256(data).hexdigest(),
                    "dict": self.value(DictionaryObject(meta), frozenset(), path)}  # fmt: skip
        if isinstance(obj, DictionaryObject):
            return {"d": {str(k): self.value(v, frozenset(), path)
                          for k, v in sorted(obj.items()) if k not in skip}}  # fmt: skip
        if isinstance(obj, ArrayObject):
            return {"a": [self.value(v, frozenset(), path) for v in obj]}
        if isinstance(obj, NameObject):
            return {"n": str(obj)}
        if isinstance(obj, BooleanObject):
            return {"b": bool(obj)}
        if isinstance(obj, NumberObject | FloatObject | int | float):
            return {"#n": _num(obj)}
        if isinstance(obj, ByteStringObject | TextStringObject | str | bytes):
            raw = obj.original_bytes if hasattr(obj, "original_bytes") else (
                obj if isinstance(obj, bytes) else str(obj).encode("utf-8"))  # fmt: skip
            return {"s": raw.hex()}
        if obj is None or isinstance(obj, NullObject):
            return {"null": True}
        raise NotVerifiable(f"an unsupported object ({type(obj).__name__})")


def _num(x) -> str:
    v = float(x)
    return repr(int(v)) if v == int(v) else repr(v)


def _ops(doc: _Doc, page, number: int) -> list:
    """The page's content operations, canonical (operators checked against Annex A)."""
    try:
        contents = page.get_contents()
        if contents is None:
            return []
        operations = ContentStream(contents, doc.reader).operations
    except Exception:
        raise NotVerifiable("its content stream can't be parsed", number) from None
    out = []
    canon = _Canon(doc)
    for operands, operator in operations:
        op = operator.decode("latin-1") if isinstance(operator, bytes) else str(operator)
        if op not in OPERATORS:
            raise NotVerifiable(f"an unknown content operator {op!r}", number)
        if op == "INLINE IMAGE":
            data = operands.get("data", b"")
            settings = operands.get("settings", DictionaryObject())
            out.append((op, {"settings": canon(settings),
                             "data": hashlib.sha256(bytes(data)).hexdigest()}))  # fmt: skip
        else:
            out.append((op, [canon(a) for a in operands]))
    return out


def _resources(doc: _Doc, page):
    res = doc.effective(page, "/Resources")
    return res.get_object() if res is not None else DictionaryObject()


def _page_dict(doc: _Doc, canon: _Canon, page) -> dict:
    """The page's own entries (minus the structural edges and the compared-apart parts) plus
    its effective inherited geometry."""
    own = canon(DictionaryObject({k: v for k, v in page.items() if k not in PAGE_SKIP}))
    inherited = {k: canon(doc.effective(page, k)) for k in INHERITED[1:]}
    return {"own": own, "inherited": inherited}


def _annots(doc: _Doc, canon: _Canon, page, number: int) -> list:
    annots = page.get("/Annots")
    if annots is None:
        return []
    try:
        items = annots.get_object()
    except Exception:
        raise NotVerifiable("its annotations can't be read", number) from None
    return [canon(a) for a in items]


def _ref_key(obj):
    return (obj.idnum, obj.generation) if isinstance(obj, IndirectObject) else None


def _same_root(a: _Doc, b: _Doc, allowed: set[str]) -> None:
    """C5.5: every root entry but /Pages compared (compare or refuse); `allowed` may differ."""
    ca, cb = _Canon(a), _Canon(b)
    keys = (set(a.root) | set(b.root)) - {"/Pages", "/Type"} - allowed
    for k in sorted(keys):
        if ca(a.root.get(k)) != cb(b.root.get(k)):
            raise NotVerifiable(f"the document's {k} changed")
    ia = {k: v for k, v in a.info.items() if k not in INFO_FREE}
    ib = {k: v for k, v in b.info.items() if k not in INFO_FREE}
    if _Canon(a)(DictionaryObject(ia)) != _Canon(b)(DictionaryObject(ib)):
        raise NotVerifiable("the document information changed")


def _digest(parts) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


# --- OCR --------------------------------------------------------------------------------------


def _overlay_fonts(ops: list, box, number: int) -> set[str]:
    """C5.1-C5.3: the overlay grammar of the actual writer; returns the font names it selects."""
    if len(ops) < 6 or ops[-1][0] != "Q":
        raise NotVerifiable("the text layer isn't one isolated block", number)
    (q, cm, re_, w, n), body = ops[:5], ops[5:-1]
    left, bottom, width, height = box
    want_cm = [{"#n": "1"}, {"#n": "0"}, {"#n": "0"}, {"#n": "1"},
               {"#n": _num(left)}, {"#n": _num(bottom)}]  # fmt: skip
    want_re = [{"#n": "0"}, {"#n": "0"}, {"#n": _num(width)}, {"#n": _num(height)}]
    if (q[0], cm[0], re_[0], w[0], n[0]) != ("q", "cm", "re", "W", "n"):
        raise NotVerifiable("the text layer doesn't start with its clip", number)
    if cm[1] != want_cm or re_[1] != want_re:
        raise NotVerifiable("the text layer isn't placed on the page box", number)
    fonts, render, depth, in_text = set(), 0, 0, False
    for op, operands in body:
        if op == "cm" and not in_text:
            if operands != [{"#n": "1"}, {"#n": "0"}, {"#n": "0"}, {"#n": "1"},
                            {"#n": "0"}, {"#n": "0"}]:  # fmt: skip
                raise NotVerifiable("the text layer transforms the page", number)
        elif op == "q" and not in_text:
            depth += 1
        elif op == "Q" and not in_text:
            depth -= 1
            if depth < 0:
                raise NotVerifiable("the text layer's graphics state is unbalanced", number)
        elif op == "BT" and not in_text:
            in_text = True
        elif op == "ET" and in_text:
            in_text = False
        elif in_text and op in OVERLAY_TEXT_OPS:
            if op == "Tr":
                render = int(float(operands[0]["#n"]))
            elif op == "Tf":
                fonts.add(operands[0]["n"])
            elif op in TEXT_SHOW and render != 3:
                raise NotVerifiable("the text layer would show visible text", number)
        else:
            raise NotVerifiable(f"the text layer draws something ({op})", number)
    if in_text or depth:
        raise NotVerifiable("the text layer's text or graphics state is unbalanced", number)
    return fonts


def _font_is_overlay(font) -> bool:
    f = font.get_object()
    base, sub = str(f.get("/BaseFont", "")), str(f.get("/Subtype", ""))
    if sub == "/Type1" and base in STANDARD_14 and "/FontDescriptor" not in f:
        return True
    if sub == "/TrueType" and SUBSET_RE.match(base):
        desc = f.get("/FontDescriptor")
        return desc is not None and "/FontFile2" in desc.get_object()
    return False


def validate_ocr(original: bytes, rebuilt: bytes) -> str:
    """Raise NotVerifiable unless `rebuilt` is `original` with only an invisible OCR text layer
    (the actual writer's); returns the evidence digest."""
    a, b = _Doc(original, "original"), _Doc(rebuilt, "rebuilt")
    if len(a.pages) != len(b.pages):
        raise NotVerifiable("the page count changed")
    _same_root(a, b, set())
    # Pass 1: each page's content and text layer, and the fonts the layers select
    used_all: set[str] = set()
    overlay_font_dicts: set = set()  # (the /Font dictionaries of pages with a text layer)
    layers = []
    for i, (pa, pb) in enumerate(zip(a.pages, b.pages, strict=True)):
        number = i + 1
        oa, ob = _ops(a, pa, number), _ops(b, pb, number)
        wrapped = [("q", []), *oa, ("Q", [])]
        if ob == oa or ob == wrapped:
            used, has_layer = set(), False
        elif ob[: len(wrapped)] == wrapped:
            box = [float(x) for x in pb.mediabox.lower_left] + [
                float(pb.mediabox.width),
                float(pb.mediabox.height),
            ]
            used, has_layer = _overlay_fonts(ob[len(wrapped) :], box, number), True
        else:
            raise NotVerifiable("the page's content was changed or replaced", number)
        used_all |= used
        rb = _resources(b, pb)
        font_ref = _ref_key(rb.raw_get("/Font")) if "/Font" in rb else None
        if has_layer:
            if font_ref is None:
                raise NotVerifiable("the text layer's fonts aren't in a font dictionary", number)
            overlay_font_dicts.add(font_ref)
        layers.append((used, has_layer, font_ref))
    # Each extended /Font dictionary's own added names (Review Round 1 H6: exactly the names
    # that dictionary gained, never a global set): those, and only those, are left out of
    # that dictionary object wherever it is referenced from
    added_by_dict: dict = {}
    for i, (pa, pb) in enumerate(zip(a.pages, b.pages, strict=True)):
        font_ref = layers[i][2]
        if font_ref not in overlay_font_dicts:
            continue
        ra, rb = _resources(a, pa), _resources(b, pb)
        fa = ra["/Font"].get_object() if "/Font" in ra else DictionaryObject()
        gained = {str(n) for n in rb["/Font"].get_object() if n not in fa}
        if added_by_dict.setdefault(font_ref, gained) != gained:
            raise NotVerifiable("a shared font dictionary gained different fonts", i + 1)
    # Pass 2: everything else, compared with that exact per-dictionary normalization
    ca, cb = _Canon(a), _Canon(b, added_by_dict)
    per_page = []
    for i, (pa, pb) in enumerate(zip(a.pages, b.pages, strict=True)):
        number = i + 1
        used, has_layer, font_ref = layers[i]
        if _page_dict(a, ca, pa) != _page_dict(b, cb, pb):
            raise NotVerifiable("the page's geometry or entries changed", number)
        if _annots(a, ca, pa, number) != _annots(b, cb, pb, number):
            raise NotVerifiable("the page's annotations changed", number)
        ra, rb = _resources(a, pa), _resources(b, pb)
        added = _check_resources(a, b, ca, cb, ra, rb, number)
        if has_layer and used - added:
            raise NotVerifiable("the text layer selects a font it didn't add", number)
        per_page.append((added, font_ref, has_layer, i))
    for added, font_ref, has_overlay, i in per_page:
        if added - used_all:
            raise NotVerifiable("a font was added that no text layer uses", i + 1)
        # C5.4: a page without a text layer may show added fonts only through a /Font
        # dictionary it shares (the same object) with a page that has one
        if added and not has_overlay and (font_ref is None or font_ref not in overlay_font_dicts):
            raise NotVerifiable("fonts were added to a page without a text layer", i + 1)
        for name in added:
            font = _resources(b, b.pages[i])["/Font"].get_object()[name]
            if not _font_is_overlay(font):
                raise NotVerifiable(f"the added font {name} isn't the text layer's", i + 1)
    _check_references(a, b, ca, cb)  # (after the annotation counts were proven equal)
    return _digest(["ocr", hashlib.sha256(rebuilt).hexdigest(), sorted(used_all)])


def _check_resources(a, b, ca, cb, ra, rb, number) -> set[str]:
    """Every original resource kept exactly; only /ProcSet's sorted union and new /Font names
    may be added. Returns the added font names."""
    for cat in ra:
        if cat == "/ProcSet":
            continue
        if cat not in rb:
            raise NotVerifiable(f"the page lost its {cat} resources", number)
        da, db = ra[cat].get_object(), rb[cat].get_object()
        if not isinstance(da, DictionaryObject) or not isinstance(db, DictionaryObject):
            if ca(ra[cat]) != cb(rb[cat]):
                raise NotVerifiable(f"the page's {cat} resources changed", number)
            continue
        for name in da:
            if name not in db or ca(da.raw_get(name)) != cb(db.raw_get(name)):
                raise NotVerifiable(f"the page's resource {cat} {name} changed", number)
        if cat != "/Font" and set(db) != set(da):
            raise NotVerifiable(f"the page gained {cat} resources", number)
    for cat in rb:
        if cat not in ra and cat not in ("/Font", "/ProcSet"):
            raise NotVerifiable(f"the page gained {cat} resources", number)
    pa = [str(x) for x in ra.get("/ProcSet", ArrayObject())]
    pb = [str(x) for x in rb.get("/ProcSet", ArrayObject())]
    if pb != pa and not (pb == sorted(set(pb)) and set(pa) <= set(pb)
                         and set(pb) - set(pa) <= PROCSETS):  # fmt: skip
        raise NotVerifiable("the page's /ProcSet changed", number)
    fa = ra["/Font"].get_object() if "/Font" in ra else DictionaryObject()
    fb = rb["/Font"].get_object() if "/Font" in rb else DictionaryObject()
    return {str(n) for n in fb if n not in fa}


DEVICE_SPACES = {"/DeviceGray", "/DeviceRGB", "/DeviceCMYK", "/Pattern"}


def _named_refs(ops: list) -> list[tuple[str, str]]:
    """The (resource category, name) every operator of canonical `ops` refers to."""
    out = []
    for op, operands in ops:
        names = [o["n"] for o in operands if isinstance(o, dict) and "n" in o] if isinstance(
            operands, list) else []  # fmt: skip
        if op == "Tf" and names:
            out.append(("/Font", names[0]))
        elif op == "Do" and names:
            out.append(("/XObject", names[0]))
        elif op == "gs" and names:
            out.append(("/ExtGState", names[0]))
        elif op == "sh" and names:
            out.append(("/Shading", names[0]))
        elif op in ("CS", "cs") and names and names[0] not in DEVICE_SPACES:
            out.append(("/ColorSpace", names[0]))
        elif op in ("SCN", "scn") and names:
            out.append(("/Pattern", names[-1]))
        elif op in ("BDC", "DP") and len(names) > 1:
            out.append(("/Properties", names[1]))
    return out


def _stream_ops(doc: _Doc, stream, number) -> list:
    try:
        operations = ContentStream(stream, doc.reader).operations
    except Exception:
        raise NotVerifiable("a form's content can't be parsed", number) from None
    canon, out = _Canon(doc), []
    for operands, operator in operations:
        op = operator.decode("latin-1") if isinstance(operator, bytes) else str(operator)
        if op not in OPERATORS:
            raise NotVerifiable(f"an unknown content operator {op!r}", number)
        out.append((op, [] if op == "INLINE IMAGE" else [canon(x) for x in operands]))
    return out


def _resolve(res, cat: str, name: str):
    try:
        group = res.get(cat)
        group = group.get_object() if group is not None else None
        if not isinstance(group, DictionaryObject) or name not in group:
            return None
        return group.raw_get(name)
    except Exception:
        return None


def _obj_key(obj):
    """A hashable identity of a PDF object: its reference, else the Python object (direct)."""
    key = _ref_key(obj)
    return key if key is not None else ("direct", id(obj.get_object()))


def _executables(cat: str, ref_a, ref_b, number) -> list:
    """Review Rounds 2 and 3 H6: the content streams a referenced resource executes, each with
    the dictionary that owns its resource context, paired with the rebuilt file's counterparts
    (the same place in the equal resource): (key, stream_a, owner_a, stream_b, owner_b).
    The supported subset and its contexts:
    - Form XObject, soft-mask group form, tiling pattern: the stream's own /Resources (an
      explicit dictionary, even empty), else the context it is used in;
    - Type 3 glyph procedures: the owning **font dictionary's** /Resources (an explicit
      dictionary, even empty), else the context the font is used in; a glyph procedure with
      resources of its own is refused (which context applies isn't established);
    - image XObjects, shading patterns, shadings, colour spaces, marked-content properties and
      non-Type 3 fonts: no content.
    Anything else that could execute content (a PostScript XObject, an unknown XObject,
    pattern or soft-mask kind) is refused: not verifiable, never assumed inert."""
    oa, ob = ref_a.get_object(), ref_b.get_object()
    key = _obj_key(ref_a)
    if cat == "/XObject":
        kind = str(oa.get("/Subtype"))
        if kind == "/Form":
            return [(key, oa, oa, ob, ob)]
        if kind == "/Image":
            return []
        raise NotVerifiable(f"an XObject of kind {kind} can't be verified", number)
    if cat == "/Pattern":
        kind = oa.get("/PatternType")
        if kind == 1 and isinstance(oa, StreamObject):
            return [(key, oa, oa, ob, ob)]
        if kind == 2:
            return []
        raise NotVerifiable("a pattern of an unknown kind can't be verified", number)
    if cat == "/Font":
        if str(oa.get("/Subtype")) != "/Type3":
            return []
        procs_a, procs_b = oa.get("/CharProcs"), ob.get("/CharProcs")
        procs_a = procs_a.get_object() if procs_a is not None else None
        procs_b = procs_b.get_object() if procs_b is not None else None
        if not isinstance(procs_a, DictionaryObject) or not isinstance(procs_b, DictionaryObject):
            raise NotVerifiable("a Type 3 font without glyph procedures", number)
        out = []
        for glyph in procs_a:
            sa = procs_a[glyph].get_object()
            sb = procs_b[glyph].get_object() if glyph in procs_b else None
            if not isinstance(sa, StreamObject) or not isinstance(sb, StreamObject):
                raise NotVerifiable("a Type 3 glyph procedure isn't a stream", number)
            if "/Resources" in sa or "/Resources" in sb:
                raise NotVerifiable("a Type 3 glyph procedure has resources of its own", number)
            out.append(((key, str(glyph)), sa, oa, sb, ob))
        return out
    if cat == "/ExtGState":
        mask_a, mask_b = oa.get("/SMask"), ob.get("/SMask")
        mask_a = mask_a.get_object() if mask_a is not None else None
        mask_b = mask_b.get_object() if mask_b is not None else None
        if mask_a is None or str(mask_a) == "/None":
            return []
        group_a = mask_a.get("/G") if isinstance(mask_a, DictionaryObject) else None
        group_b = mask_b.get("/G") if isinstance(mask_b, DictionaryObject) else None
        group_a = group_a.get_object() if group_a is not None else None
        group_b = group_b.get_object() if group_b is not None else None
        if (isinstance(group_a, StreamObject) and str(group_a.get("/Subtype")) == "/Form"
                and isinstance(group_b, StreamObject)):  # fmt: skip
            return [(key, group_a, group_a, group_b, group_b)]
        raise NotVerifiable("a soft mask that can't be verified", number)
    return []


def _context(owner, inherited, number):
    """The resource context `owner` establishes: its own /Resources when present (an explicit
    dictionary, even an empty one, is that context), else the inherited one."""
    if "/Resources" not in owner:
        return inherited
    res = owner["/Resources"].get_object()
    if not isinstance(res, DictionaryObject):
        raise NotVerifiable("a resource dictionary isn't a dictionary", number)
    return res


def _check_references(a: _Doc, b: _Doc, ca: _Canon, cb: _Canon) -> None:
    """Review Rounds 1-3 H6: every resource reference in the original's executable content
    (each page; each form, tiling pattern cell, Type 3 glyph procedure and soft-mask group it
    uses, recursively; each annotation appearance) resolves in the original, and the same name
    resolves to the same resource in the rebuilt file, each executable under its own effective
    context in each file (_executables, _context). Every use is checked under the context of
    that use (nothing visited elsewhere counts as proof); an executable reached again on its own
    path (a cyclic resource graph) is refused. An unresolved or unverifiable original reference
    is refused (a resource the text layer adds can never make previously unresolved content
    renderable)."""

    def walk(res_a, res_b, ops, number, depth, path):
        if depth > 16:
            raise NotVerifiable("forms nested too deeply to verify", number)
        for cat, name in _named_refs(ops):
            ref_a, ref_b = _resolve(res_a, cat, name), _resolve(res_b, cat, name)
            if ref_a is None:
                raise NotVerifiable(f"the original refers to {cat} {name}, which it doesn't "
                                    "have", number)  # fmt: skip
            if ref_b is None or ca(ref_a) != cb(ref_b):
                raise NotVerifiable(f"{cat} {name} resolves differently now", number)
            # (the rebuilt stream's bytes are proven equal by the canonical comparison above;
            # only its effective context differs, and is the one checked)
            for key, sa, owner_a, _sb, owner_b in _executables(cat, ref_a, ref_b, number):
                if key in path:
                    raise NotVerifiable("a resource uses itself (a cyclic resource graph)", number)
                walk(
                    _context(owner_a, res_a, number),
                    _context(owner_b, res_b, number),
                    _stream_ops(a, sa, number),
                    number,
                    depth + 1,
                    path | {key},
                )

    def appearances(annot):
        ap = annot.get("/AP")
        if ap is None:
            return []
        out = []
        for k in ("/N", "/R", "/D"):
            v = ap.get_object().get(k)
            if v is None:
                continue
            v = v.get_object()
            if isinstance(v, StreamObject):
                out.append(v)
            elif isinstance(v, DictionaryObject):
                out += [s.get_object() for s in v.values()
                        if isinstance(s.get_object(), StreamObject)]  # fmt: skip
        return out

    for i, (pa, pb) in enumerate(zip(a.pages, b.pages, strict=True)):
        number = i + 1
        ra, rb = _resources(a, pa), _resources(b, pb)
        walk(ra, rb, _ops(a, pa, number), number, 0, frozenset())
        annots_a = pa.get("/Annots")
        annots_b = pb.get("/Annots")
        if annots_a is None:
            continue
        for x, y in zip(annots_a.get_object(), annots_b.get_object(), strict=True):
            for sa, sb in zip(appearances(x.get_object()), appearances(y.get_object()),
                              strict=True):  # fmt: skip
                res_a, res_b = sa.get("/Resources"), sb.get("/Resources")
                walk(
                    res_a.get_object() if res_a is not None else DictionaryObject(),
                    res_b.get_object() if res_b is not None else DictionaryObject(),
                    _stream_ops(a, sa, number),
                    number,
                    0,
                    frozenset(),
                )


# --- bookmarks --------------------------------------------------------------------------------


def _outline_items(doc: _Doc, canon: _Canon, parent_ref, parent, visited: set,
                   depth=0) -> list:  # fmt: skip
    """The children of `parent` (the outline root or an item), with the full link structure
    checked (Review Round 1 H6): each child's /Parent is the parent; the first has no /Prev and
    is the parent's /First; each /Prev is the previous child; the last is the parent's /Last;
    no item is reached twice (no cycle, no shared node)."""
    out, prev_ref = [], None
    node = parent.raw_get("/First") if "/First" in parent else None
    if (node is None) != ("/Last" not in parent):
        raise NotVerifiable("an outline entry's first and last children disagree")
    while node is not None:
        if not isinstance(node, IndirectObject) or depth > 32 or len(visited) > 10000:
            raise NotVerifiable("the outline is malformed, too large or nested")
        key = _ref_key(node)
        if key in visited:
            raise NotVerifiable("the outline has a cycle or a shared entry")
        visited.add(key)
        item = node.get_object()
        if _ref_key(item.raw_get("/Parent") if "/Parent" in item else None) != parent_ref:
            raise NotVerifiable("an outline entry's parent link is wrong")
        prev = item.raw_get("/Prev") if "/Prev" in item else None
        if _ref_key(prev) != prev_ref:
            raise NotVerifiable("an outline entry's previous-sibling link is wrong")
        # The actual writer (pypdf add_outline_item): /A << /S /GoTo /D [page /Fit] >>, a
        # leaf's /Count 0, an open parent's /Count = its visible descendants; nothing else
        allowed = {"/Title", "/Parent", "/Prev", "/Next", "/First", "/Last", "/Count", "/A"}
        if set(item) - allowed or "/A" not in item:
            raise NotVerifiable("an outline entry has other actions, styles or destinations")
        action = item["/A"].get_object()
        if set(action) != {"/S", "/D"} or str(action["/S"]) != "/GoTo":
            raise NotVerifiable("an outline entry's action isn't a plain GoTo")
        dest = canon(action.raw_get("/D"))
        title = str(item.get("/Title", ""))
        children = _outline_items(doc, canon, key, item, visited, depth + 1)
        count = item.get("/Count")
        if count is None or int(count) != (_visible(children) if children else 0):
            raise NotVerifiable("an outline entry's open state isn't the planned one")
        out.append({"title": title, "dest": dest, "children": children})
        prev_ref = key
        node = item.raw_get("/Next") if "/Next" in item else None
    if out and _ref_key(parent.raw_get("/Last")) != prev_ref:
        raise NotVerifiable("an outline entry's last-child link is wrong")
    return out


def _visible(items: list) -> int:
    return sum(1 + _visible(it["children"]) for it in items)


def _planned(marks, depth=0) -> list:
    return [{"title": m.title, "dest": {"a": [{"page": m.page}, {"n": "/Fit"}]},
             "children": _planned(m.children, depth + 1)} for m in marks]  # fmt: skip


def validate_bookmarks(original: bytes, rebuilt: bytes, marks) -> str:
    """Raise NotVerifiable unless `rebuilt` is `original` with exactly the planned outline
    (`marks`: add_bookmarks.Mark items) and /PageMode /UseOutlines; returns the evidence
    digest."""
    a, b = _Doc(original, "original"), _Doc(rebuilt, "rebuilt")
    if len(a.pages) != len(b.pages):
        raise NotVerifiable("the page count changed")
    if "/Outlines" in a.root:
        raise NotVerifiable("the original already has an outline")
    _same_root(a, b, {"/Outlines", "/PageMode"})
    if str(b.root.get("/PageMode")) != "/UseOutlines":
        raise NotVerifiable("the bookmarks view isn't set")
    ca, cb = _Canon(a), _Canon(b)
    for i, (pa, pb) in enumerate(zip(a.pages, b.pages, strict=True)):
        number = i + 1
        if _page_dict(a, ca, pa) != _page_dict(b, cb, pb):
            raise NotVerifiable("the page's geometry or entries changed", number)
        if _annots(a, ca, pa, number) != _annots(b, cb, pb, number):
            raise NotVerifiable("the page's annotations changed", number)
        if _ops(a, pa, number) != _ops(b, pb, number):
            raise NotVerifiable("the page's content changed", number)
        if ca(_resources(a, pa)) != cb(_resources(b, pb)):
            raise NotVerifiable("the page's resources changed", number)
    root_ref = b.root.raw_get("/Outlines")
    outlines = root_ref.get_object()
    if not isinstance(root_ref, IndirectObject) or set(outlines) - {"/Type", "/First", "/Last",
                                                                     "/Count"}:  # fmt: skip
        raise NotVerifiable("the outline root has unexpected entries")
    if "/Type" in outlines and str(outlines["/Type"]) != "/Outlines":
        raise NotVerifiable("the outline root isn't an outline")
    got = _outline_items(b, _Canon(b), _ref_key(root_ref), outlines, set())
    if got != _planned(marks):
        raise NotVerifiable("the outline isn't the planned one")
    if int(outlines.get("/Count", 0)) != _visible(got):
        raise NotVerifiable("the outline's count isn't the planned one")
    return _digest(["bookmarks", hashlib.sha256(rebuilt).hexdigest(), _planned(marks)])
