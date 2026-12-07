"""B46 Batch 2, H4: the production boundary. R22: nothing in production can reach the dormant
replacement code (direct or indirect references). R23: production start-up with mixed records
keeps replacement records exactly as they are (no publication, no new remnant verdict), puts
an unknown discriminator on the damage path, and resolves standalone records as before."""

import ast
import json
import os
import re
from pathlib import Path

import add_book
import catalog
import fsguard as fg
import pytest
import safe_move as sm
from fsguard_support import kill, lp, ops_dir, run_until
from test_b46_phase1 import library  # noqa: F401 (the T3 tests' library fixture)
from test_pdf_replacement_txn import NAME, ORIGINAL, _occupy_install, register, run

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
DORMANT = {  # name -> the modules allowed to mention it
    "pdf_replacement": {"pdf_replacement.py"},
    "binding_lock": {"fsguard.py", "pdf_replacement.py"},
    "create_dir_handle": {"platform_services.py", "fsguard.py", "pdf_replacement.py"},
    "open_staged": {"safe_move.py", "pdf_replacement.py"},
    "text_layer_bytes": {"ocr_pdf.py", "pdf_replacement.py"},
    "bookmarked_bytes": {"add_bookmarks.py", "pdf_replacement.py"},
    "patch_verified": {"catalog.py", "pdf_replacement.py"},
    "OwnedDir": {"fsguard.py", "pdf_replacement.py", "safe_move.py"},
}


def test_r22_no_production_reference_to_the_dormant_code():
    offenders = []
    for path in sorted(SCRIPTS.glob("*.py")):
        text = path.read_text("utf-8")
        tree = ast.parse(text)
        names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
        attrs = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
        imports = set()
        for n in ast.walk(tree):
            if isinstance(n, ast.Import):
                imports |= {a.name for a in n.names} | {a.asname for a in n.names if a.asname}
            elif isinstance(n, ast.ImportFrom):
                imports |= {n.module or ""} | {a.name for a in n.names}
        strings = {n.value for n in ast.walk(tree)
                   if isinstance(n, ast.Constant) and isinstance(n.value, str)}  # fmt: skip
        for name, allowed in DORMANT.items():
            if path.name in allowed:
                continue
            used = name in names | attrs | imports or any(name in s for s in strings)
            if used:
                offenders.append(f"{path.name}: {name}")
    assert offenders == []


def test_r22_production_recovery_registers_no_replacement_resolver():
    src = (SCRIPTS / "add_book.py").read_text("utf-8")
    body = src[src.index("def _recover_archive_operations") : src.index("def _recover_renames")]
    assert '"replace"' not in body and "pdf_replacement" not in body
    assert re.search(r'safe_move\.recover\(LIBRARY, \{"remove": ', body)


# --- R23 ----------------------------------------------------------------------------------------


@pytest.fixture
def lib(tmp_path, monkeypatch):
    lib = tmp_path / "lib"
    (lp(lib) / "books").mkdir(parents=True)
    (lp(lib) / "books" / NAME).write_bytes(ORIGINAL)
    (lp(lib) / "notes" / "x").mkdir(parents=True)
    (lp(lib) / "notes" / "x" / "old.md").write_bytes(b"# an old template\n")
    monkeypatch.setattr(add_book, "LIBRARY", lib)
    monkeypatch.setattr(add_book, "CATALOG", lib / "catalog.csv")
    yield lib
    for k in [k for k in fg.HOOKS if k.startswith(("replace:", "_"))]:
        fg.HOOKS.pop(k, None)


def test_r23_production_start_up_with_mixed_records(lib):
    # a valid replacement record (resolvable by its own resolver, if it were registered)
    register(lib)
    _occupy_install(lib, then_free=False)
    assert run(lib).kind == "unresolved"
    fg.HOOKS.clear()
    os.remove(lp(lib) / "books" / NAME)  # (the occupant gone: its resolver could finish now)
    (repl,) = [n for n in os.listdir(ops_dir(lib)) if n.startswith("place-")]
    data = json.loads((ops_dir(lib) / repl).read_bytes())
    # an unknown discriminator, and a remnant of the replacement record
    other_op = "e" * 32
    bad = dict(data, op=other_op, transaction="other")
    bad.pop("doc_id", None)
    (ops_dir(lib) / f"place-{other_op}.json").write_bytes(json.dumps(bad).encode())
    remnant = f".{repl}.{'d' * 32}.tmp"
    (ops_dir(lib) / remnant).write_bytes(b"{}")
    # a standalone placement interrupted after its rename (resolvable as before)
    child = run_until(lib, "place", "_after_rename", "", "1", "notes/x/old.md", "notes", "x")
    kill(child)
    standalone = sorted(
        n
        for n in os.listdir(ops_dir(lib))
        if n.startswith("place-") and n not in (repl, f"place-{other_op}.json")
    )
    assert len(standalone) == 1
    snapshot = {n: (ops_dir(lib) / n).read_bytes() for n in (repl, f"place-{other_op}.json",
                                                             remnant)}  # fmt: skip
    before = fg.PUBLICATIONS["count"]

    out = add_book._recover_archive_operations()  # the production start-up path

    for n, b in snapshot.items():  # replacement records and their remnant: byte for byte
        assert (ops_dir(lib) / n).read_bytes() == b, n
    assert not (lp(lib) / "books" / NAME).exists()  # nothing returned or installed
    assert standalone[0] not in os.listdir(ops_dir(lib))  # the standalone one: retired
    assert any(sm.REPLACEMENT_KEPT in m and repl in m for m in out)
    assert any("unknown transaction" in m for m in out)
    verdicts, _status = fg.read_map(fg.Operations(lib))
    assert remnant not in verdicts  # no verdict on a replacement record's behalf
    # (the standalone resolution and retirement publish; nothing for the replacement records)
    assert fg.PUBLICATIONS["count"] - before <= 3
    again = fg.PUBLICATIONS["count"]
    add_book._recover_archive_operations()
    assert fg.PUBLICATIONS["count"] == again  # stable
    assert catalog.load(lib / "catalog.csv")


def test_r23_a_malformed_replacement_record_first_doesnt_stop_t3_and_standalone(library):  # noqa: F811 (the imported fixture)
    """Review Round 1 H4: a malformed replacement record ordered before a resolvable standalone
    placement and a resolvable T3 removal, through the real production start-up path."""
    from test_b46_phase1 import crash, removable, unchanged

    lib = library
    (lp(lib) / "notes" / "x").mkdir(parents=True)
    (lp(lib) / "notes" / "x" / "a.md").write_bytes(b"# a\n")
    (lp(lib) / "notes" / "x" / "b.md").write_bytes(b"# b\n")
    # an earlier valid, matching remnant verdict (a standalone record's remnant)
    kill(run_until(lib, "place", "_after_rename", "", "1", "notes/x/a.md", "notes", "x"))
    (first,) = [n for n in os.listdir(ops_dir(lib)) if n.startswith("place-")]
    kept_remnant = f".{first}.{'1' * 32}.tmp"
    (ops_dir(lib) / kept_remnant).write_bytes(b"{}")
    add_book._recover_archive_operations()
    with fg.Operations(lib) as o:
        verdicts, _ = fg.read_map(o)
    assert kept_remnant in verdicts
    # now: a T3 removal and a standalone placement interrupted, and a malformed replacement
    doc, pdf = removable(lib)
    crash(lib, doc, "t3:after_move", 1)
    kill(run_until(lib, "place", "_after_rename", "", "1", "notes/x/b.md", "notes", "x"))
    malformed = f"place-{'0' * 32}.json"  # (sorts before every other record)
    body = {"format": 1, "op": "0" * 32, "kind": "place", "transaction": "replace",
            "purpose": [], "state": "INTENT", "items": "nope"}  # fmt: skip
    (ops_dir(lib) / malformed).write_bytes(json.dumps(body).encode())
    mal_remnant = f".{malformed}.{'2' * 32}.tmp"
    (ops_dir(lib) / mal_remnant).write_bytes(b"{}")
    names = sorted(n for n in os.listdir(ops_dir(lib)) if fg.parse_record_name(n))
    assert names[0] == malformed and any(n.startswith("remove-") for n in names)
    before = (ops_dir(lib) / malformed).read_bytes()

    out = add_book._recover_archive_operations()  # the production start-up path

    assert (ops_dir(lib) / malformed).read_bytes() == before  # preserved, byte for byte
    assert any(malformed in m and "kept as it is" in m for m in out)  # the damage report
    unchanged(lib, doc, pdf)  # the T3 removal: rolled back and finished
    rest = [n for n in os.listdir(ops_dir(lib)) if fg.parse_record_name(n)]
    assert rest == [malformed]  # T3 and standalone records retired; the malformed one kept
    with fg.Operations(lib) as o:
        verdicts, _ = fg.read_map(o)
    assert kept_remnant in verdicts  # the earlier matching verdict stays effective
    assert mal_remnant not in verdicts  # no verdict on the malformed record's behalf
