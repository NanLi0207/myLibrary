"""B46 Batch 2: the dormant T1/T2 replacement transaction and its recovery, in-process
(R1-R4, R8, R10, R11, R13, R17, R25, R28, R29 logic, R33). Every library is a temporary one with
invented files; the recovery resolver is registered explicitly here (it isn't in production)."""

import copy
import io
import json
import os
import subprocess

import catalog
import fsguard as fg
import pdf_correspondence as pc
import pdf_replacement as pr
import platform_services as ps
import pytest
import safe_move as sm
from fsguard_support import lp, ops_dir
from reportlab.pdfgen import canvas

NAME = "doe-2001-scan.pdf"
ORIGINAL = b"%PDF-1.4 invented original\n%%EOF\n"


def rebuilt(data: bytes) -> bytes:
    return data + b"%rebuilt\n"


def ok(_a, _b) -> str:
    return "a" * 64


@pytest.fixture
def lib(tmp_path):
    lib = tmp_path / "lib"
    (lp(lib) / "books").mkdir(parents=True)
    (lp(lib) / "books" / NAME).write_bytes(ORIGINAL)
    return lib


def register(lib) -> str:
    return catalog.add(lib / "catalog.csv", {"slug": NAME[:-4], "file": f"books/{NAME}",
                                             "title": "Scan", "type": "book"})  # fmt: skip


def unregistered(lib) -> None:
    catalog.add(lib / "catalog.csv", {"slug": "other-2002-x", "file": "books/other-2002-x.pdf",
                                      "title": "Other", "type": "book"})  # fmt: skip


def run(lib, **kw) -> pr.Outcome:
    kw.setdefault("compute", rebuilt)
    kw.setdefault("validate", ok)
    return pr.replace_live_pdf(lib, lib / "catalog.csv", lib / "books" / NAME, "ocr",
                               stamp=1700000000, **kw)  # fmt: skip


def records(lib) -> list[str]:
    folder = ops_dir(lib)
    return sorted(n for n in os.listdir(folder) if n.startswith("place-")) if folder.exists() \
        else []  # fmt: skip


def record(lib) -> dict:
    (name,) = records(lib)
    return json.loads((ops_dir(lib) / name).read_bytes())


def staging(lib) -> list[str]:
    folder = lp(lib) / ".cache" / "replacement-staging"
    return sorted(os.listdir(folder)) if folder.exists() else []


def recover(lib):
    return sm.recover(lib, {"replace": pr.make_resolver(lib / "catalog.csv")})


def live(lib) -> bytes:
    return (lp(lib) / "books" / NAME).read_bytes()


def archived(lib) -> dict:
    folder = lp(lib) / "archive" / "books"
    return {n: (folder / n).read_bytes() for n in os.listdir(folder)} if folder.exists() else {}


@pytest.fixture(autouse=True)
def no_hooks():
    yield
    for k in [k for k in fg.HOOKS if k.startswith(("replace:", "_"))]:
        fg.HOOKS.pop(k, None)


# --- R1: the normal paths ---------------------------------------------------------------------


@pytest.mark.parametrize("scoped", [True, False])
def test_r1_commit_installs_preserves_cleans_and_retires(lib, scoped):
    register(lib) if scoped else unregistered(lib)
    out = run(lib)
    assert out.kind == "committed", out.message
    assert live(lib) == rebuilt(ORIGINAL)
    assert archived(lib) == {NAME: ORIGINAL}  # the purpose's first archive name
    assert out.archive_path.endswith(f"archive\\books\\{NAME}")
    assert records(lib) == []  # retired at once (no remnant)
    assert staging(lib) == []  # every staged object removed through its owned handle
    assert set(out.timings) >= {"pre_gap_p5", "gap_hold", "binding_hold", "archive_hold"}


def _pdf() -> bytes:
    out = io.BytesIO()
    c = canvas.Canvas(out, pagesize=(300, 400))
    c.drawString(50, 300, "A scanned page")
    c.showPage()
    c.save()
    return out.getvalue()


def test_r1_real_ocr_adapter_commits_searchable_text(lib, monkeypatch):
    import ocr_pdf
    from pypdf import PdfReader

    (lp(lib) / "books" / NAME).write_bytes(_pdf())
    register(lib)
    monkeypatch.setattr(
        ocr_pdf, "ocr_boxes", lambda p, i, document=None: [[50, 90, 140, 105, "Searchable"]]
    )
    out = pr.ocr_adapter(lib, lib / "catalog.csv", lib / "books" / NAME)
    assert out.kind == "committed", out.message
    assert "Searchable" in PdfReader(io.BytesIO(live(lib))).pages[0].extract_text()
    assert pr.describe(out).startswith("已替换 (Replaced)")


# --- R2/R3: archive names and unsafe destinations ---------------------------------------------


def test_r2_an_existing_archive_name_is_left_and_the_next_one_used(lib):
    register(lib)
    (lp(lib) / "archive" / "books").mkdir(parents=True)
    (lp(lib) / "archive" / "books" / NAME).write_bytes(b"an earlier, unrelated file")
    out = run(lib)
    assert out.kind == "committed"
    got = archived(lib)
    assert got[NAME] == b"an earlier, unrelated file"  # untouched
    assert got["doe-2001-scan-scan-1700000000.pdf"] == ORIGINAL


def test_r3_a_junctioned_archive_is_refused_before_anything(lib, tmp_path):
    register(lib)
    outside = tmp_path / "outside"
    outside.mkdir()
    (lp(lib) / "archive").mkdir()
    subprocess.run(["cmd", "/c", "mklink", "/J", str(lib / "archive" / "books"), str(outside)],
                   check=True, capture_output=True)  # fmt: skip
    out = run(lib)
    assert out.kind == "unchanged", out.message
    assert live(lib) == ORIGINAL and os.listdir(outside) == [] and records(lib) == []
    assert staging(lib) == []  # (refused before INTENT: its staging removed)


# --- refusals before INTENT -------------------------------------------------------------------


def test_unverifiable_copy_is_refused_and_its_staging_removed(lib):
    register(lib)

    def bad(_a, _b):
        raise pc.NotVerifiable("the page's content was changed or replaced", 2)

    out = run(lib, validate=bad)
    assert (out.kind, out.reason, out.page) == ("unchanged", "not-verifiable", 2)
    assert "left as it is" in out.message
    assert live(lib) == ORIGINAL and records(lib) == [] and staging(lib) == []


def test_marks_saved_meanwhile_refuses(lib):
    register(lib)

    def marks_meanwhile(data):
        (lp(lib) / "books" / NAME).write_bytes(ORIGINAL + b"%marks\n")
        return rebuilt(data)

    out = run(lib, compute=marks_meanwhile)
    assert (out.kind, out.reason) == ("unchanged", "pdf-changed")
    assert live(lib) == ORIGINAL + b"%marks\n" and records(lib) == []


def test_a_pdf_outside_the_pdf_folders_is_refused(lib):
    (lp(lib) / "notes").mkdir()
    (lp(lib) / "notes" / "x.pdf").write_bytes(ORIGINAL)
    out = pr.replace_live_pdf(lib, lib / "catalog.csv", lib / "notes" / "x.pdf", "ocr",
                              compute=rebuilt, validate=ok)  # fmt: skip
    assert (out.kind, out.reason) == ("unchanged", "outside")


def test_an_unfinished_operation_on_the_document_refuses(lib):
    doc = register(lib)
    ops_dir(lib).mkdir(parents=True)
    other = f"remove-{doc}-{'b' * 32}.json"
    (ops_dir(lib) / other).write_bytes(b"{}")
    out = run(lib)
    assert out.kind == "unchanged" and other in out.message


# --- R8: collisions and rollback --------------------------------------------------------------


def _occupy_install(lib, then_free: bool):
    slot = str(lib / "books" / NAME)
    state = {"n": 0}

    def at_rename(src, target, **_):
        if fg.same_path(target, fg.join(fg.shown(fg.HeldDir(str(lib), follow=True).final),
                                        "books", NAME)) and state["n"] == 0:  # fmt: skip
            state["n"] = 1
            (lp(lib) / "books" / NAME).write_bytes(b"someone else's file")

    fg.HOOKS["_before_rename"] = at_rename
    if then_free:
        fg.HOOKS["replace:before_rollback"] = lambda **_: os.remove(lp(slot))


def test_r8_install_refused_is_rolled_back_by_handle(lib):
    register(lib)
    _occupy_install(lib, then_free=True)
    out = run(lib)
    assert out.kind == "rolled_back", out.message
    assert live(lib) == ORIGINAL and archived(lib) == {} and records(lib) == []
    assert staging(lib) == []


def test_r8_rollback_collision_is_never_forced(lib):
    register(lib)
    _occupy_install(lib, then_free=False)
    out = run(lib)
    assert out.kind == "unresolved"
    assert live(lib) == b"someone else's file"  # untouched
    assert archived(lib) == {NAME: ORIGINAL}  # preserved
    data = record(lib)
    assert (data["state"], data["phase"]) == ("UNRESOLVED", "ROLLING_BACK")
    # recovery: still occupied: no write at all on repeated passes (C2)
    recover(lib)
    before = fg.PUBLICATIONS["count"]
    rep = recover(lib)
    assert fg.PUBLICATIONS["count"] == before and rep.retired == []
    # the occupant goes: recovery returns the original (B2c), settles, retires
    os.remove(lp(lib) / "books" / NAME)
    rep = recover(lib)
    assert live(lib) == ORIGINAL and records(lib) == [], rep.messages


# --- R25: a sub-placement's returned escape never retires the parent ------------------------------


def test_r25_preserve_escape_returned_keeps_the_parent(lib, monkeypatch):
    register(lib)
    real = fg.verify_landed
    seen = {}

    def escaped_once(src, leaf, name):
        landed = real(src, leaf, name)
        if not seen:
            seen["at"] = fg.shown(landed.dos_path)
            raise fg.Escaped(seen["at"])
        return landed

    monkeypatch.setattr(fg, "verify_landed", escaped_once)
    snapshots = []
    fg.HOOKS["replace:settling"] = lambda txn, **_: snapshots.append(
        copy.deepcopy(record(lib)))  # fmt: skip
    out = run(lib)
    assert out.kind == "unchanged", out.message  # the original returned, nothing replaced
    (data,) = snapshots  # the parent still existed, in SETTLING, after the compensation
    preserve = data["items"][0]
    assert preserve["state"] == "RETURNED_VERIFIED" and preserve["escapes"] == [seen["at"]]
    owners = {(g["owner"]["role"], g["owner"]["ordinal"]) for g in data["generated"]}
    assert owners == {("preserve", 1)}  # its guards, compensation's included, are its own
    assert live(lib) == ORIGINAL and records(lib) == []


# --- R4: every publication fails once (three outcomes); recovery is stable ------------------------


def _count_publications(lib) -> int:
    register(lib)
    before = fg.PUBLICATIONS["count"]
    assert run(lib).kind == "committed"
    return fg.PUBLICATIONS["count"] - before


@pytest.mark.parametrize("outcome", ["NOT_PUBLISHED", "PUBLISHED_THEN_FAILED", "UNCERTAIN"])
def test_r4_any_failed_publication_stops_and_recovery_settles_stably(
    tmp_path, outcome, monkeypatch
):
    total = _count_publications(_fresh(tmp_path / "count"))
    assert total >= 6
    for n in range(1, total + 1):
        lib = _fresh(tmp_path / f"{outcome}-{n}")
        register(lib)
        real = fg._p11_publish
        calls = {"n": 0}

        def failing(ops, name, data, n=n, real=real, calls=calls):
            calls["n"] += 1
            if calls["n"] == n and name.startswith("place-"):
                if outcome != "NOT_PUBLISHED":
                    real(ops, name, data)
                raise fg.RecordNotWritten(outcome, name, "injected")
            return real(ops, name, data)

        monkeypatch.setattr(fg, "_p11_publish", failing)
        out = run(lib)
        monkeypatch.setattr(fg, "_p11_publish", real)
        assert out.kind in ("unresolved", "unchanged", "committed", "rolled_back"), out
        # no object is ever lost: the original is live or archived, exactly once
        holders = [b for b in [live_or_none(lib), *archived(lib).values()] if b == ORIGINAL]
        assert len(holders) == 1, (n, out)
        for _ in range(2):
            recover(lib)
        before = fg.PUBLICATIONS["count"]
        rep = recover(lib)
        assert fg.PUBLICATIONS["count"] == before, (n, rep.messages)  # stable
        assert records(lib) == [] or record(lib)["state"] in (
            "UNRESOLVED",
            "COMMITTED",
            "ROLLED_BACK",
            "REFUSED_UNMOVED",
        )
        assert live_or_none(lib) in (ORIGINAL, rebuilt(ORIGINAL)), (n, rep.messages)


def _fresh(root):
    lib = root / "lib"
    (lp(lib) / "books").mkdir(parents=True)
    (lp(lib) / "books" / NAME).write_bytes(ORIGINAL)
    return lib


def live_or_none(lib):
    p = lp(lib) / "books" / NAME
    return p.read_bytes() if p.exists() else None


# --- R10 / R23 basics: structure ----------------------------------------------------------------


def _record_after_rollback_collision(lib) -> tuple[str, dict]:
    register(lib)
    _occupy_install(lib, then_free=False)
    run(lib)
    (name,) = records(lib)
    return name, record(lib)


def test_r10_structural_damage_is_invalid_and_never_standalone(lib):
    name, data = _record_after_rollback_collision(lib)
    assert fg.validate_record(name, data, "ok") == ""
    for mutate, why in [
        (lambda d: d.__setitem__("transaction", "other"), "unknown transaction"),
        (lambda d: d["items"].append({"role": "install", "ordinal": 2}), "role cardinality"),
        (lambda d: d["replacement"].__setitem__("identity", d["original"]["identity"]),
         "identities are equal"),
        (lambda d: d["generated"][0].pop("owner"), "owning item"),
        (lambda d: d.__setitem__("extra", 1), "replacement keys"),
    ]:  # fmt: skip
        bad = copy.deepcopy(data)
        mutate(bad)
        assert why in fg.validate_record(name, bad, "ok")


def test_r10_bad_archive_grammar_is_invalid(lib):
    name, data = _record_after_rollback_collision(lib)
    bad = copy.deepcopy(data)
    bad["items"][0]["destination"]["attempts"][-1]["name"] = "elsewhere.pdf"
    assert "archive grammar" in fg.validate_record(name, bad, "ok")


# --- R28 / C1: authorized history only --------------------------------------------------------


class _Probe(pr._Recovery):
    """The recovery's evidence rules on a crafted item (holds released after each call)."""

    def __init__(self, data):
        self.data = data

    def _reconstruct(self, item, which, *, move=False):
        from contextlib import ExitStack

        with ExitStack() as self.step:
            self.held = {}
            return super()._reconstruct(item, which, move=move)[0]


def _probe(lib, item, *, archive=None) -> _Probe:
    slot = fg.shown(fg.join(fg.HeldDir(str(lib), follow=True).final, "books", NAME))
    ident = fg.read_evidence(str(lp(lib) / "books" / NAME)).identity.as_record()
    data = {"live_slot": {"path": slot}, "archive": {"path": archive},
            "original": {"identity": ident},
            "replacement": {"origin": {"path": None}, "identity": ident},
            "items": [item], "generated": []}  # fmt: skip
    return _Probe(data)


def test_r28_an_object_at_a_destination_without_an_authorized_attempt_isnt_reconstructed(lib):
    (lp(lib) / "archive" / "books").mkdir(parents=True)
    os.replace(lp(lib) / "books" / NAME, lp(lib) / "archive" / "books" / NAME)
    target = fg.shown(fg.join(fg.HeldDir(str(lib), follow=True).final, "archive", "books", NAME))
    (lp(lib) / "books" / NAME).write_bytes(b"x")  # (the slot path must exist for the probe)
    p = _probe(lib, {"role": "preserve", "ordinal": 1, "state": "GUARD_BOUND",
                     "source": {"location": None}, "destination": {"attempts": []}},
               archive=target)  # fmt: skip
    p.data["original"]["identity"] = fg.read_evidence(
        str(lp(lib) / "archive" / "books" / NAME)).identity.as_record()  # fmt: skip
    assert p._reconstruct(p.data["items"][0], "original") is None  # (GUARD_BOUND: no rename)
    p.data["items"][0]["state"] = "FORWARD_ATTEMPTED"
    p.data["items"][0]["destination"]["attempts"] = [{"name": NAME, "path": target}]
    assert p._reconstruct(p.data["items"][0], "original") == "FORWARD_VERIFIED"


def test_c1_compensation_needs_its_exact_durable_attempt(lib):
    slot = fg.shown(fg.join(fg.HeldDir(str(lib), follow=True).final, "books", NAME))
    escape = slot + ".escaped"
    item = {"role": "preserve", "ordinal": 1, "state": "COMPENSATION_ATTEMPTED",
            "source": {"location": slot}, "destination": {"attempts": []},
            "escapes": [escape], "compensation": {"target": slot, "attempts": []}}  # fmt: skip
    p = _probe(lib, item)
    # back at its source, but no return attempt was ever durable: not a completed return;
    # nothing authorizes a reconstruction (C1.1 (a): COMPENSATION_ATTEMPTED alone)
    assert p._reconstruct(item, "original") is None
    item["compensation"]["attempts"] = [{"name": NAME, "path": slot}]
    assert p._reconstruct(item, "original") == "RETURNED_VERIFIED"  # (b), at its target
    os.replace(lp(lib) / "books" / NAME, lp(slot + ".escaped"))
    assert p._reconstruct(item, "original") is None  # (b) but still escaped: no second try
    item["compensation"]["attempts"] = []
    assert p._reconstruct(item, "original") == "compensate"  # (a): a first compensation


# --- R33: P14 handoff on a retained, settled replacement record -----------------------------------


def _retained_commit(lib, monkeypatch) -> tuple[str, dict]:
    doc = register(lib)

    def remnant(txn, **_):  # an associated remnant keeps the record (verdict needed)
        name = txn.rec.name
        (ops_dir(lib) / f".{name}.{'c' * 32}.tmp").write_bytes(b"")

    fg.HOOKS["replace:before_retire"] = remnant
    assert run(lib).kind == "committed"
    fg.HOOKS.pop("replace:before_retire")
    monkeypatch.setattr(fg, "retire_record",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("held")))  # fmt: skip
    recover(lib)  # (the remnant gets its verdict; retirement refused here)
    monkeypatch.undo()
    return doc, record(lib)


def test_r33_admitted_bytes_are_the_hashed_bytes(lib, monkeypatch):
    doc, data = _retained_commit(lib, monkeypatch)
    assert data["state"] == "COMMITTED"
    binding = pr.CatalogBinding(lib / "catalog.csv")
    path = str(lp(lib) / "books" / NAME)
    real = fg.stable_open
    tried = {}

    def write_during_handoff(p):  # an in-place write between the predicate and P14's open
        try:
            with open(lp(lib) / "books" / NAME, "r+b") as f:
                f.write(b"X")
            tried["write"] = "succeeded"
        except OSError as e:
            tried["write"] = f"refused {e.winerror}"
        return real(p)

    monkeypatch.setattr(fg, "stable_open", write_during_handoff)
    with fg.Operations(lib) as ops:
        with fg.admitted_pdf_open(ops, doc, path, catalog=binding) as f:
            assert f.read_all() == rebuilt(ORIGINAL)
    assert tried["write"].startswith("refused")  # the predicate's P12 hold excluded it


def test_r33_a_different_occupant_at_the_second_open_is_refused(lib, monkeypatch):
    doc, _data = _retained_commit(lib, monkeypatch)
    binding = pr.CatalogBinding(lib / "catalog.csv")
    path = str(lp(lib) / "books" / NAME)
    real = fg.stable_open

    def swap_then_open(p):  # the path changed and another file took the name
        try:
            os.replace(lp(lib) / "books" / NAME, lp(lib) / "books" / "moved.pdf")
        except OSError:
            pass
        else:
            (lp(lib) / "books" / NAME).write_bytes(rebuilt(ORIGINAL))
        return real(p)

    monkeypatch.setattr(fg, "stable_open", swap_then_open)
    with fg.Operations(lib) as ops:
        with pytest.raises((fg.NotAdmitted, FileNotFoundError, OSError)):
            with fg.admitted_pdf_open(ops, doc, path, catalog=binding):
                pass


def test_r13_one_predicate_for_admission_and_recovery(lib, monkeypatch):
    doc, data = _retained_commit(lib, monkeypatch)
    binding = pr.CatalogBinding(lib / "catalog.csv")
    with _root(lib) as root:
        assert fg.replacement_settled(data, binding, root)
        os.replace(lp(lib) / "archive" / "books" / NAME, lp(lib) / "archive" / "x.pdf")
        assert not fg.replacement_settled(data, binding, root)  # (R11: archive evidence gone)


class _root:
    def __init__(self, lib):
        self.lib = lib

    def __enter__(self):
        self.h = fg.HeldDir(str(self.lib), follow=True)
        return self.h

    def __exit__(self, *exc):
        self.h.close()


def test_od8_an_unsettled_unscoped_replacement_vetoes_the_backup(lib):
    unregistered(lib)
    _occupy_install(lib, then_free=False)
    run(lib)
    binding = pr.CatalogBinding(lib / "catalog.csv")
    with fg.Operations(lib) as ops, fg.live_gap(ops) as gap:
        with pytest.raises(fg.NotAdmitted) as e:
            fg.check_operations(ops, gap, None, catalog=binding)
    assert e.value.reason == "unresolved"


def test_native_volume_is_ntfs(lib):
    bound = ps.bind_local_ntfs(str(lib))
    assert bound.filesystem == "NTFS"
