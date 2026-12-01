"""B46 T3: taking a document out of the library as one document-scoped transaction (B46 rev. 10,
section 4 T3; the shared filesystem-safety contract v10), and its start-up recovery.

Its PDF, notes folder and examples folder move into archive/ through the guarded placement
sequence (safe_move), under one operation record `remove-<doc_id>-<op>.json`, with the exact
catalog evidence (the row and its hash; the tombstone and its hash, recorded before it is
written). The durable publication of CATALOG_REMOVING is the point of no return: before it, a
failure rolls everything back with durable announcements; after it, nothing is rolled back and
recovery finishes or reports it. A failed record write stops everything at once (recovery reads
the authoritative record).

Decisions rest only on authoritative evidence: the catalog row and the tombstone are read
read-only with their status (present, verified absent, damaged, unreadable); a damaged active
file is never replaced by its .bak for a decision. Records are retired only inside the LIVE_GAP
session.

Used by add_book.remove_book (the CLI's --remove and Refresh's merge retirement) and by
add_book.recover_operations (at start, before serving). Windows NTFS only: anything else is
refused before any change.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import catalog
import fsguard as fg
import notes_store
import safe_io
import safe_move as sm

CLOSED = ("它对新的笔记和图片保持关闭，直到问题被解决 / it stays closed to new notes and "
          "images until this is put right")  # fmt: skip
RESTORED_STATES = ("ROLLED_BACK", "INTENT", "RETIRING")  # resolved here: nothing left removed


class RemovalRefused(OSError):
    """Nothing of the document was removed (refused before any change, or every step undone
    and verified): it stays in the library and takes writes again."""


class RemovalIncomplete(OSError):
    """The removal stopped part-way (a step couldn't be confirmed, a return was refused, or it
    was interrupted after its final step began): its record is kept, the document stays
    closed, and myLibrary finishes or reports it at the next start."""


@dataclass
class Item:
    key: str  # "pdf", "notes", "examples"
    kind: str  # "file" or "dir"
    path: Path
    parts: list  # archive/<parts>/
    present: bool = True  # expected to exist (False: must still be absent under the locks)


@dataclass
class Outcome:
    state: str  # "committed", "rolled-back", "stopped", "unresolved"
    message: str = ""
    record: str | None = None
    items: list = field(default_factory=list)


def digest(obj) -> str:
    return fg.digest(obj)


# --- authoritative catalog evidence -------------------------------------------------------------


class CatalogEvidence:
    """The catalog questions T3, its recovery and the validator ask, answered only from the
    active files, read-only: (status, value) with status "present", "absent" (verified),
    "missing" (no catalog file: nothing verified), "damaged" or "unreadable". Never a .bak
    fallback, never a side effect (no damaged copy is written). For the validator (fsguard
    never imports catalog): has() is True unless the row is verified absent;
    has_tombstone(entry) only for a verified, exactly equal tombstone."""

    def __init__(self, catalog_path: Path):
        self.path = Path(catalog_path)

    def row_status(self, doc_id: str) -> tuple[str, dict | None]:
        """A row is verified absent only in an active catalog that is exactly parseable and
        structurally valid (catalog.verified_rows: strict RFC 4180, nothing repaired or
        skipped; a header naming every column T3 compares once; every row with exactly the
        header's cells and a valid, unique id and name). A missing, empty, header-less,
        malformed or unreadable catalog answers "missing", "damaged" or "unreadable", never
        "absent" (ordinary reading, catalog.load, stays as lenient as it was)."""
        try:
            if not safe_io.exists(self.path):
                return "missing", None
            _header, rows = catalog.verified_rows(self.path)
        except FileNotFoundError:
            return "missing", None
        except OSError:
            return "unreadable", None
        except catalog.CatalogUnverified:
            return "damaged", None
        found = [r for r in rows if r["id"] == doc_id]
        return ("present", found[0]) if found else ("absent", None)

    def tombstone_status(self, doc_id: str) -> tuple[str, dict | None]:
        """Key membership decides absence, never the value: a present entry is "present" only
        if it is an object with the tombstone's schema (catalog.tombstone_entry: event,
        into, date, title, slug, file, all text; "merged" exactly when `into` is given; no
        doc_id of its own); any other present value (null included) is "damaged". The file is
        read strictly (catalog.peek_retired_strict: a repeated key or NaN is damage too)."""
        try:
            stones, status = catalog.peek_retired_strict(self.path)
        except OSError:
            return "unreadable", None
        if status == "missing":
            return "absent", None
        if status != "ok":
            return "damaged", None
        if doc_id not in stones:
            return "absent", None
        stone = stones[doc_id]
        if not _valid_tombstone(stone):
            return "damaged", None
        return "present", {"doc_id": doc_id, **stone}

    def why(self, status: str) -> str:
        """For a message: what made a damaged catalog unverifiable (read again, read-only)."""
        if status != "damaged":
            return status
        try:
            catalog.verified_rows(self.path)
        except (OSError, catalog.CatalogUnverified) as e:
            return f"damaged: {e}"
        return status

    def row(self, doc_id: str) -> dict | None:
        status, row = self.row_status(doc_id)
        return row if status == "present" else None

    def has(self, doc_id: str) -> bool:
        return self.row_status(doc_id)[0] != "absent"

    def has_tombstone(self, entry: dict) -> bool:
        status, stone = self.tombstone_status(entry.get("doc_id", ""))
        return status == "present" and stone == entry

    def binds(self, data: dict, root=None) -> bool:
        """For fsguard.removal_settled: the record's candidates are its recorded document's
        (keys, kinds, archive folders, library-relative places, and each archived target the
        one its placement evidence names); with the library's held `root`, also every source
        and archive attempt where those places are now (as the resolver checks)."""
        return not _binding_problem(data) and (root is None or not _places_problem(root, data))


TOMBSTONE_FIELDS = ("event", "into", "date", "title", "slug", "file")


def _valid_tombstone(stone) -> bool:
    return (
        isinstance(stone, dict)
        and "doc_id" not in stone
        and all(isinstance(stone.get(k), str) for k in TOMBSTONE_FIELDS)
        and stone["event"] in ("merged", "removed")
        and (stone["event"] == "merged") == bool(stone["into"])
        and bool(stone["date"])
    )


def _stored(data) -> dict:
    """The recorded tombstone as the file stores it (keyed by its id, without a doc_id)."""
    return {k: v for k, v in data["tombstone"]["entry"].items() if k != "doc_id"}


def _say(zh: str, en: str) -> str:
    return f"{zh} / {en}"


# --- the candidate set, bound to the document --------------------------------------------------

_PDF_FILE = re.compile(r"(books|papers|theses)/[^/\\]+\.pdf", re.IGNORECASE)


def candidate_places(row: dict) -> list[tuple[str, str, list[str]]]:
    """(key, kind, place relative to the library) for a document's complete candidate set, from
    its catalog row alone, the one derivation for removing, validating and recovering: its PDF
    (`file`: books/, papers/ or theses/<name>.pdf, as add_book.library_pdf), its notes folder
    (`notes`, notes_store.notes_dir's rule) and its examples folder (examples/<slug>, as
    add_book.examples_dir_of). Raises ValueError (NoteError, FsRefused for an unsafe name) for a
    row that names no proper place."""
    if (
        not isinstance(row.get("slug"), str)
        or not row["slug"]
        or not all(isinstance(row.get(k, ""), str) for k in ("file", "notes"))
    ):  # (a record's row is exact evidence, but only its digest was checked)
        raise ValueError("the entry has no proper name, file or notes folder")
    file = row.get("file") or ""
    if not _PDF_FILE.fullmatch(file):
        raise ValueError(f"the entry {row.get('slug', '?')} has no PDF file recorded")
    places = [("pdf", "file", file.split("/")),
              ("notes", "dir", list(notes_store.notes_dir(Path(), row).parts)),
              ("examples", "dir", ["examples", row.get("slug") or ""])]  # fmt: skip
    for _key, _kind, rel in places:
        for part in rel:
            fg.check_part(part)
    return places


def candidates(library: Path, row: dict) -> list[Item]:
    """The complete candidate set as Items (present still to be decided by the caller), with
    their archive folders (archive/<the place's own folder>/) as remove_book always used."""
    return [Item(key, kind, Path(library).joinpath(*rel), [rel[-2]])
            for key, kind, rel in candidate_places(row)]  # fmt: skip


def _same_parts(a, b) -> bool:
    """Library-relative places compared as Windows compares names (as fg.same_path)."""
    if not (isinstance(a, list) and isinstance(b, list)) or len(a) != len(b):
        return False
    return all(fg.same_path(x, y) for x, y in zip(a, b, strict=True))


def _binding_problem(data) -> str:
    """Empty if the record accounts for exactly the recorded document's candidates (its row is
    exact evidence: fsguard checked row_sha256): every moved item with its key's kind, its
    archive folder, and its place (home_parts and name) the row's; every absent entry with its
    key's kind and place the row's; each key once. Otherwise why the record names something
    else (it is then kept and nothing is decided from it)."""
    try:
        expected = {key: (kind, rel) for key, kind, rel in candidate_places(data["catalog"]["row"])}
    except (ValueError, fg.FsRefused) as e:
        return f"its catalog row names no proper place ({e})"
    seen = []
    for it in data["items"]:
        kind, rel = expected.get(it["key"], (None, None))
        if kind is None or it["kind"] != kind or not _same_parts(it["parts"], [rel[-2]]) \
                or not _same_parts([*it["home_parts"], it["name"]], rel):  # fmt: skip
            return f"its {it['key']} item isn't this document's {it['key']}"
        if problem := _placement_problem(it, ["archive", rel[-2]]):
            return problem
        seen.append(it["key"])
    for a in data["absent"]:
        kind, rel = expected.get(a["key"], (None, None))
        if kind is None or a["kind"] != kind or not _same_parts(a["rel"], rel):
            return f"its absent {a['key']} isn't this document's {a['key']}"
        seen.append(a["key"])
    if sorted(seen) != sorted(expected):
        return "its candidates aren't exactly this document's"
    return ""


def _archive_name(name: str, original: str) -> bool:
    """A name sm.removed_names gives `original` (the name itself, <stem>-removed-<date>
    <suffix>, or -2 ... -999 after the date): the only names an archive move attempts."""
    stem, suffix = os.path.splitext(original)
    numbered = r"(?:-(?:[2-9]|[1-9][0-9]|[1-9][0-9]{2}))?"
    pattern = re.escape(stem) + r"-removed-\d{4}-\d{2}-\d{2}" + numbered + re.escape(suffix)
    return name == original or bool(re.fullmatch(pattern, name))


def _placement_problem(it: dict, destination: list[str]) -> str:
    """Empty if a moved item's durable placement evidence is its own and names its target: the
    placement's source is the item (place, name, identity, kind); its destination is the
    document's archive folder; every attempted name is one the archive's name policy gives and
    its path ends in it; a verified move (MOVED_VERIFIED) has a FORWARD_VERIFIED placement whose
    last attempt and last verified place are exactly the target; any target (one recovery
    observed included) is the last attempt; a return goes only to the item's own source. Where
    the attempts are is checked on the held archive leaf (_places_problem)."""
    key, pl, target = it["key"], it["placement"], it.get("target")
    if not pl:
        return "" if target is None and it["state"] in ("PENDING", "MOVE_ATTEMPTED") else (
            f"its {key} item has no placement evidence for its state")  # fmt: skip
    src, dest = pl["source"], pl["destination"]
    if not (fg.same_path(src["location"], it["source"]) and src["name"] == it["name"]
            and src["identity"] == it["identity"] and src["kind"] == it["kind"]):  # fmt: skip
        return f"its {key} item's placement is of another object"
    if not _same_parts(dest["parts"], destination):
        return f"its {key} item's placement isn't into this document's archive folder"
    attempts = dest["attempts"]
    names = [a["name"] for a in attempts]
    if len(set(names)) != len(names) or not all(
        _archive_name(a["name"], it["name"]) and os.path.basename(fg.shown(a["path"])) == a["name"]
        for a in attempts
    ):
        return f"its {key} item's attempted names aren't the archive's"
    last = attempts[-1]["path"] if attempts else None
    verified = (
        pl["state"] == "FORWARD_VERIFIED" and last and fg.same_path(pl["last_verified"], last)
    )
    if it["state"] == "MOVED_VERIFIED" and not (verified and target and fg.same_path(target, last)):
        return f"its {key} item's target isn't the one its placement verified"
    if target is not None and not (last and fg.same_path(target, last)):
        return f"its {key} item's target isn't its placement's last attempt"
    rt = it["return"]
    if rt and not (
        rt["source"]["identity"] == it["identity"]
        and _same_parts(rt["destination"]["parts"], it["home_parts"])
        and all(a["name"] == it["name"] and fg.same_path(a["path"], it["source"])
                for a in rt["destination"]["attempts"])
    ):  # fmt: skip
        return f"its {key} item's return isn't to its own place"
    return ""


def _place(root, rel: list[str]) -> tuple[str | None, bool]:
    """(final path, whether something is there) of a library-relative place, read through the
    library's held root: the top-level folder followed when it is an alias, as open_source
    follows it, nothing below it. A place below a missing folder is verified absent (its path
    then continues from the deepest folder there); an unanswered question gives (None, True):
    never taken for absence."""
    try:
        chain = fg.preflight_chain(root, rel[:-1], follow_first=rel[0] in sm.ALIASES)
    except OSError, fg.FsRefused:
        return None, True
    try:
        base = chain.held[-1].final
        if chain.missing:
            return fg.shown(fg.join(base, "\\".join([*chain.missing, rel[-1]]))), False
        return fg.shown(fg.join(base, rel[-1])), fg.exists_no_follow(fg.join(base, rel[-1]))
    finally:
        chain.close()


def _places_problem(root, data) -> str:
    """Empty if every recorded source is where the document's place is now, through the held
    library root (a source recorded elsewhere, even a nonexistent one, binds nothing)."""
    for it in data["items"]:
        where, _ = _place(root, [*it["home_parts"], it["name"]])
        if where is None or not fg.same_path(where, it["source"]):
            return f"its {it['key']} item's recorded source isn't this document's place"
        # Every attempted archive name (the target among them) on the document's archive leaf,
        # read through the held root (archive/ itself is never an alias)
        dest = (it["placement"] or {}).get("destination") or {}
        for a in dest.get("attempts", []):
            where, _ = _place(root, [*dest["parts"], a["name"]])
            if where is None or not fg.same_path(where, a["path"]):
                return f"its {it['key']} item's archive attempt isn't on this document's archive"
    for a in data["absent"]:
        where, _ = _place(root, a["rel"])
        if where is None or not fg.same_path(where, a["source"]):
            return f"its absent {a['key']}'s recorded place isn't this document's"
    return ""


# --- the transaction ----------------------------------------------------------------------------


def remove(library: Path, catalog_path: Path, doc_id: str, row: dict, items: list[Item], *,
           event: str, into: str = "", pdf_lock_path: Path | None = None) -> Outcome:  # fmt: skip
    """B46 T3 in its exact order. `items` is the complete candidate set (PDF, notes, examples),
    each with whether it exists. The caller holds FILING. Raises RemovalRefused when nothing
    changed (the document stays open); returns the Outcome otherwise (committed, rolled back,
    or stopped/unresolved with the document kept closed)."""
    library = Path(library)
    evidence = CatalogEvidence(catalog_path)
    # 1. Preflight, read-only (no locks): presence, identities, every archive destination
    pre = []
    for item in items:
        if not item.present:
            if fg.exists_no_follow(str(item.path)):
                raise RemovalRefused(_changed())
            pre.append((item, None))
            continue
        try:
            ev = fg.read_evidence(str(item.path))
        except (OSError, fg.FsRefused) as e:
            raise RemovalRefused(_say(f"无法读取 {item.path.name}，什么都没有改动",
                                      f"{item.path.name} can't be read ({e}): nothing was "
                                      "changed")) from None  # fmt: skip
        report = sm.check_destination(item.parts, source_volume=ev.identity.vol64,
                                      library=library)  # fmt: skip
        if not report.ok:
            raise RemovalRefused(_refusal_text(item, report.reason, report.detail))
        pre.append((item, ev.identity))
    fg.hook("t3:after_preflight")
    # 2. Locks: (FILING, the caller's) -> DocTxnLock -> the notes' write admission and the
    # PDF's lock -> placement_session (ARCHIVE_LOCK, critical())
    with fg.Operations(library) as lock_ops:
        doc_lock = fg.DocTxnLock(lock_ops, doc_id)
        try:
            doc_lock.acquire()
        except fg.GapTimeout:
            raise RemovalRefused(_say("这份文档的另一项操作正在进行，请稍后再试：什么都没有改动",
                                      "another operation on this document is running; try "
                                      "again later: nothing was changed")) from None  # fmt: skip
        try:
            # FA-03: no write is admitted into its notes from now; those admitted before are
            # published first (called holding no note lock, as begin_retiring requires)
            try:
                notes_store.begin_retiring(doc_id)
            except TimeoutError as e:
                raise RemovalRefused(_say("一次笔记写入没有完成，什么都没有移动",
                                          f"{e}")) from None  # fmt: skip
            outcome, progress = None, {"intent": False}
            try:
                with safe_io.lock_for(pdf_lock_path or library / row.get("file", "")):
                    with sm.placement_session(library) as sess:
                        outcome = _locked(sess, evidence, catalog_path, doc_id, row, pre,
                                          event, into, progress)  # fmt: skip
            finally:
                # Writes are admitted again only if nothing was ever announced, or everything
                # was undone and verified; otherwise the document stays closed
                if (outcome is None and not progress["intent"]) or (
                    outcome is not None and outcome.state == "rolled-back"
                ):
                    notes_store.end_retiring(doc_id)
            return outcome
        finally:
            doc_lock.release()


def _locked(sess, evidence, catalog_path, doc_id, row, pre, event, into, progress) -> Outcome:
    # 3. Revalidate under the locks: the row, the whole item set (presence and absence), the
    # identities, and that no tombstone exists yet for this document
    status, now = evidence.row_status(doc_id)
    if status in ("missing", "damaged", "unreadable"):
        raise RemovalRefused(_say("catalog.csv 无法核实：什么都没有改动",
                                  f"catalog.csv can't be verified ({evidence.why(status)}): "
                                  "nothing was changed"))  # fmt: skip
    if status != "present" or any(now.get(k) != row.get(k) for k in ("file", "notes", "slug")):
        raise RemovalRefused(_changed())
    # The items are exactly the document's candidate set (candidate_places of the row just
    # verified), each still present or absent as at the preflight, read through the held root
    try:
        expected = {key: (kind, rel) for key, kind, rel in candidate_places(now)}
    except ValueError, fg.FsRefused:
        raise RemovalRefused(_changed()) from None
    lib = Path(sess.library)
    if sorted(item.key for item, _ in pre) != sorted(expected) or any(
        item.kind != expected[item.key][0]
        or not fg.same_path(str(item.path), str(lib.joinpath(*expected[item.key][1])))
        for item, _ in pre
    ):
        raise RemovalRefused(_changed())
    places = {}
    for item, _ident in pre:
        where, there = _place(sess.root, expected[item.key][1])
        if where is None or there != item.present:
            raise RemovalRefused(_changed())
        places[item.key] = where
    if evidence.tombstone_status(doc_id)[0] != "absent":
        raise RemovalRefused(_say("这份文档的墓碑记录无法核实为不存在：什么都没有改动",
                                  "its tombstone file can't be verified to hold no entry for it: "
                                  "nothing was changed"))  # fmt: skip
    present = [(item, ident) for item, ident in pre if item.present]
    sources = []
    try:
        for item, ident in present:
            try:
                src = sess.open_source(item.path, item.kind)
            except fg.SourceRedirected as e:
                raise RemovalRefused(_refusal_text(item, "source-redirected", e.detail)) from None
            except (OSError, fg.FsRefused) as e:
                raise RemovalRefused(_refusal_text(item, getattr(e, "reason", "changed"),
                                                   str(e))) from None  # fmt: skip
            sources.append(src)
            if not src.identity.same(ident):
                raise RemovalRefused(_changed())
        # 4. INTENT (with the tombstone it will write, before anything is written)
        op = fg.new_op()
        name = f"remove-{doc_id}-{op}.json"
        day = date.today().isoformat()
        tomb = {"doc_id": doc_id, **catalog.tombstone_entry(event, now, into, day)}
        data = {
            "format": fg.FORMAT, "op": op, "kind": "remove", "doc_id": doc_id,
            "state": "INTENT", "event": event, "into": into,
            "catalog": {"row": now, "row_sha256": digest(now)},
            "tombstone": {"entry": tomb, "sha256": digest(tomb)},
            "absent": [{"key": item.key, "kind": item.kind, "rel": expected[item.key][1],
                        "source": places[item.key]}
                       for item, _ in pre if not item.present],
            "items": [{"key": item.key, "kind": item.kind, "parts": list(item.parts),
                       "source": fg.shown(src.identity.dos_path),
                       "home_parts": list(sess.binding_of(src).home_parts), "name": src.name,
                       "identity": src.identity.as_record(), "state": "PENDING",
                       "placement": {}, "return": {}, "target": None}
                      for (item, _i), src in zip(present, sources, strict=True)],
            "generated": [], "effects": [], "history": [], "overall": ["INTENT"],
        }  # fmt: skip
        # The record must bind as recovery will check it (nothing is announced otherwise)
        if problem := _binding_problem(data) or _places_problem(sess.root, data):
            raise RemovalRefused(_say("移除记录与这份文档不一致：什么都没有改动",
                                      f"the removal's record doesn't match the document "
                                      f"({problem}): nothing was changed"))  # fmt: skip
        rec = fg.RecordCtl(sess.ops, name, data)
        progress["intent"] = True  # (from here a failed write may still have published it)
        try:
            rec.publish()  # (durable_record: a PDF-scoped record takes LIVE_GAP itself)
        except fg.RecordNotWritten as e:
            return Outcome("stopped", _stopped(f"INTENT: {e.outcome}"), name)
        except fg.GapTimeout:  # (LIVE_GAP never acquired: nothing was published)
            progress["intent"] = False
            raise RemovalRefused(_busy()) from None
        # 5. LIVE_GAP from before the PDF can move; every later write is gap.publish, and the
        # record is retired inside this session (readers holding LIVE_GAP never see it go)
        try:
            gap_cm = fg.live_gap(sess.ops)
            gap = gap_cm.__enter__()
        except fg.GapTimeout:  # (INTENT is durable; the next start resolves it: nothing moved)
            return Outcome("stopped", _stopped("LIVE_GAP wasn't free in time; nothing moved"),
                           name, _items(data, name))  # fmt: skip
        try:
            rec.gap = gap
            outcome = _in_gap(sess, catalog_path, rec, sources)
            if outcome.state in ("committed", "rolled-back"):
                try:
                    fg.retire_if_clean(sess.ops, name, gap)  # (with remnants: recovery's)
                except OSError:
                    pass
            rec.gap = None
        finally:
            gap_cm.__exit__(None, None, None)
        outcome.record = name
        return outcome
    finally:
        for src in sources:
            sm.close_source(src)


def _overall(rec, state: str) -> None:
    rec.data["overall"].append(state)
    if state == "UNRESOLVED":
        rec.data["previous_state"] = rec.data["state"]
    rec.data["state"] = state
    rec.data["history"].append([state, 0])


def _step(rec, state: str) -> None:
    _overall(rec, state)
    fg.hook(f"t3:before_publish:{state}", rec=rec)
    rec.publish()
    fg.hook(f"t3:after_publish:{state}", rec=rec)


def _tombstone_now(catalog_path, data) -> str:
    """ "ours" (verified exactly the recorded one), "absent" (verified), or "other" (another
    entry, damaged or unreadable: nothing may be done to it)."""
    status, stone = CatalogEvidence(catalog_path).tombstone_status(data["doc_id"])
    if status == "absent":
        return "absent"
    if status == "present" and stone == data["tombstone"]["entry"]:
        return "ours"
    return "other"


def _in_gap(sess, catalog_path, rec, sources) -> Outcome:
    data, doc_id = rec.data, rec.data["doc_id"]
    moved: list[int] = []
    try:
        # 6. The tombstone (recorded above; never a moment without an answer for its id)
        _step(rec, "RETIRING")
        try:  # (exactly the recorded entry, only while the active file verifiably has none)
            catalog.retire_exact(catalog_path, doc_id, _stored(data))
        except Exception as e:
            return _rollback(sess, catalog_path, rec, sources, moved, f"tombstone: {e}")
        if _tombstone_now(catalog_path, data) != "ours":  # (written, but not as recorded)
            _step(rec, "UNRESOLVED")
            return Outcome("unresolved", _say(
                f"写入的墓碑与记录不一致，什么都没有移动；{CLOSED}",
                "the tombstone written isn't the one recorded; nothing was moved"),
                items=_items(data, rec.name))  # fmt: skip
        _step(rec, "RETIRED")
        # 7. The moves
        _step(rec, "MOVING")
        for i, (item, src) in enumerate(zip(data["items"], sources, strict=True)):
            item["state"] = "MOVE_ATTEMPTED"
            rec.publish()
            fg.hook("t3:before_move", index=i, rec=rec)
            res = sess.archive_move(src, item["parts"], record=rec.sub(item["placement"]),
                                    gap=rec.gap, name_policy=sm.removed_names)  # fmt: skip
            if res.outcome != "moved":
                if res.outcome == "uncertain" or res.reason == "record":
                    return Outcome("stopped", _stopped(
                        f"{item['key']}: {res.reason}: {res.detail}"),
                        items=_items(data, rec.name))  # fmt: skip
                return _rollback(
                    sess,
                    catalog_path,
                    rec,
                    sources,
                    moved,
                    _refusal_text(_as_item(item), res.reason, res.detail, unchanged=False),
                )
            item["state"], item["target"] = "MOVED_VERIFIED", str(res.target)
            moved.append(i)
            rec.publish()
            fg.hook("t3:after_move", index=i, rec=rec)
        if appeared := _appeared(sess.root, data):  # (a candidate verified absent is there now)
            what = ", ".join(appeared)
            return _rollback(sess, catalog_path, rec, sources, moved, _say(
                f"{what} 在移除过程中出现了，没有动它",
                f"{what} appeared during the removal and was left as it is"))  # fmt: skip
        # 8.
        _step(rec, "MOVED_ALL")
        # 9. The commit boundary
        _step(rec, "CATALOG_REMOVING")
        # 10. The row, from the version validated (read, checked, compared and written under
        # the catalog's lock); anything else stops here and the next start decides
        try:
            done = _remove_row(catalog_path, data)
        except (OSError, catalog.CatalogError) as e:
            done = str(e)
        if done != "removed":
            return Outcome("stopped", _after_final(f"catalog.csv: {done}"),
                           items=_items(data, rec.name))  # fmt: skip
        fg.hook("t3:after_catalog_remove", rec=rec)
        _step(rec, "COMMITTED")
        return Outcome("committed", items=_items(data, rec.name))
    except fg.RecordNotWritten as e:
        # Stop at once: no rollback, no other mutation; recovery reads the authoritative record
        return Outcome(
            "stopped",
            _stopped(f"the operation record couldn't be written ({e.outcome})"),
            items=_items(data, rec.name),
        )


def _rollback(sess, catalog_path, rec, sources, moved, why: str) -> Outcome:
    data = rec.data
    _step(rec, "ROLLING_BACK")
    for i in reversed(moved):
        item, src = data["items"][i], sources[i]
        item["state"] = "RETURN_ATTEMPTED"
        rec.publish()
        res = sess.place_by_handle(
            src,
            sess.library.joinpath(*item["home_parts"]),
            item["name"],
            record=rec.sub(item["return"]),
            gap=rec.gap,
        )
        if res.reason == "record":
            return Outcome("stopped", _stopped(f"{item['key']}: the record couldn't be "
                                               "written during the rollback"),
                           items=_items(data, rec.name))  # fmt: skip
        if res.outcome != "moved":
            item["state"] = "UNRESOLVED"
            _step(rec, "UNRESOLVED")
            return Outcome("unresolved", _say(
                f"移除失败，{item['key']} 保留在 {item['target']}，没有放回原处；{CLOSED}",
                f"the removal failed ({why}); {item['key']} is preserved at {item['target']}, "
                f"not returned ({res.reason}: {res.detail}); nothing was overwritten"),
                items=_items(data, rec.name))  # fmt: skip
        item["state"] = "RETURNED_VERIFIED"
        rec.publish()
    # Only the verified tombstone of this transaction is taken back; anything else stays
    now = _tombstone_now(catalog_path, data)
    if now == "ours":
        try:  # (compare-and-remove on the active file, under its lock)
            catalog.unretire_exact(catalog_path, data["doc_id"], _stored(data))
        except Exception as e:
            now = f"error: {e}"
        else:
            now = _tombstone_now(catalog_path, data)
    if now != "absent":
        _step(rec, "UNRESOLVED")
        return Outcome(
            "unresolved",
            _say(
                f"移除失败，已移动的都已放回，但它的墓碑没有被核实地撤回；{CLOSED}",
                f"the removal failed ({why}); everything moved was put back, but its tombstone "
                f"couldn't be verified as taken back ({now})",
            ),
            items=_items(data, rec.name),
        )
    _step(rec, "ROLLED_BACK")
    undone = "（已移动的都已放回并核实）" if moved else ""
    return Outcome("rolled-back", _say(f"没有移除任何东西{undone}：{why}",
                                       f"nothing was removed: {why}"
                                       + (" (everything moved was put back, verified)"
                                          if moved else "")))  # fmt: skip


def _appeared(root, data) -> list[str]:
    """The candidates the record verified absent that exist now, at the document's own place
    read through the held root (never the recorded string alone; an unknown answer counts as
    there)."""
    return [a["key"] for a in data["absent"] if _place(root, a["rel"])[1]]


def _remove_row(catalog_path, data) -> str:
    """catalog.remove_verified for exactly the recorded row: "removed", "absent" or "changed"
    (raises CatalogUnverified / OSError with nothing written)."""
    recorded = data["catalog"]["row_sha256"]
    return catalog.remove_verified(catalog_path, data["doc_id"],
                                   lambda row: digest(row) == recorded)  # fmt: skip


def _items(data, record: str) -> list[str]:
    """One line per item: a verified place, or plainly that it isn't verified (its last
    verified place and the record that keeps the evidence); a candidate that wasn't there
    is said so."""
    out = [f"{a['key']}: wasn't there (nothing to move)" for a in data.get("absent", [])]
    for it in data["items"]:
        state = it["state"]
        if state == "MOVED_VERIFIED":
            out.append(f"{it['key']}: in the archive at {it.get('target')} (verified)")
        elif state in ("PENDING", "RETURNED_VERIFIED"):
            out.append(f"{it['key']}: at {it['source']} (verified)")
        else:
            slot = it.get("return") if state == "RETURN_ATTEMPTED" else it.get("placement")
            last = (slot or {}).get("last_verified") or it["source"]
            out.append(f"{it['key']}: location not verified ({state}); last verified at "
                       f"{last}; record .myLibrary/operations/{record}")  # fmt: skip
    return out


def _as_item(it: dict) -> Item:
    return Item(it["key"], it["kind"], Path(it["source"]), it["parts"])


def _busy() -> str:
    return _say(
        "PDF 正在被提供或备份，请稍后再试：什么都没有改动",
        "the PDF is being served or backed up; try again later: nothing was changed",
    )


def _changed() -> str:
    return _say("移除期间文档发生了变化，什么都没有改动",
                "the document changed while being removed; nothing was changed")  # fmt: skip


def _stopped(why: str) -> str:
    return _say(f"移除中途停止（{why}）；myLibrary 会在下次启动时完成或报告它；{CLOSED}",
                f"the removal stopped ({why}); myLibrary will finish or report it at the next "
                "start")  # fmt: skip


def _after_final(why: str) -> str:
    return _say(f"移除在最后一步开始之后被中断（{why}）；myLibrary 会在下次启动时完成或报告它",
                f"the removal was interrupted after its final step began ({why}); myLibrary "
                "will finish or report it at the next start")  # fmt: skip


def _refusal_text(item: Item, reason: str, detail: str, unchanged: bool = True) -> str:
    """A refused item's bilingual message; `unchanged`: refused before anything was announced
    (so "nothing was changed" is true)."""
    name = item.path.name
    if reason == "source-redirected":
        return _say(
            f"{name} 是指向别处的链接（或联接），所以 myLibrary 不会把它移进归档：什么都没有改动",
            f"{name} is a link (or junction) to another place, so myLibrary won't move "
            "it into the archive: nothing was changed. Remove the link yourself if you "
            "no longer need it, or move the real files into the library first",
        )
    if reason == "cross-volume":
        return _say(
            f"{name} 与书库的 archive/ 不在同一个驱动器上，无法安全移动：什么都没有改动",
            f"{name} is on a different drive than the library's archive/, so it can't "
            "be moved there safely: nothing was changed",
        )
    if reason in ("unsupported-volume", "identity-unverifiable"):
        return _say(
            f"移除文档需要书库位于本地 NTFS 驱动器上（{detail}），因为它的文件要移进 "
            "archive/：什么都没有改动",
            f"Removing a document needs the library on a local NTFS drive ({detail}), "
            "because its files move into archive/: nothing was changed",
        )
    tail_zh, tail_en = ("：什么都没有改动", ": nothing was changed") if unchanged else ("", "")
    return _say(
        f"{name} 无法移进归档（{reason}）{tail_zh}",
        f"{name} can't be moved into the archive ({reason}: {detail}){tail_en}",
    )


# --- recovery (start-up) --------------------------------------------------------------------------


def make_resolver(catalog_path: Path):
    """The recovery of remove- records for safe_move.recover (B46 T3's recovery table)."""

    def resolve(ctx, name: str, data: dict) -> str:
        return _resolve(ctx, name, data, Path(catalog_path))

    return resolve


def _item_where(item: dict) -> tuple[str, str | None]:
    """("source" | "target" | "elsewhere" | "none" | "several", path), by identity with
    containment; another hard link anywhere counts as "several" (M1)."""
    pl, rt = item.get("placement") or {}, item.get("return") or {}
    attempts = [a["path"] for a in (pl.get("destination") or {}).get("attempts", [])]
    back = [a["path"] for a in (rt.get("destination") or {}).get("attempts", [])]
    escapes = list(pl.get("escapes", [])) + list(rt.get("escapes", []))
    cands = [item["source"], item.get("target"), *attempts, *back, *escapes]
    found = sm.locate_with_identity(item["identity"], [c for c in cands if c])
    if len(found) > 1:
        return "several", None
    if not found:
        return "none", None
    where, ident = found[0]
    if not sm.unique_link(ident):
        return "several", None
    if fg.same_path(where, item["source"]):
        return "source", where
    if item.get("target"):  # a recorded target is the only place that counts as "archived"
        return ("target", where) if fg.same_path(where, item["target"]) else ("elsewhere", where)
    if attempts and fg.same_path(where, attempts[-1]):  # (only where the move last went)
        return "target", where
    return "elsewhere", where


def _resolve(ctx, name: str, data: dict, catalog_path: Path) -> str:
    # Before anything is read or decided: every candidate the record accounts for must be this
    # document's (key, kind, place), its recorded sources where those places are now. A record
    # that names anything else is kept exactly as it is (as fsguard's validator keeps damage)
    if problem := _binding_problem(data) or _places_problem(ctx.sess.root, data):
        ctx.report.messages.append(f"{name}: kept as it is ({problem}); not acted on")
        return "kept"
    rec = fg.RecordCtl(ctx.ops, name, data, ctx.gap)
    where = [_item_where(it) for it in data["items"]]
    held = []  # M1: every object the decision rests on is held and verified again
    for i, (it, (w, p)) in enumerate(zip(data["items"], where, strict=True)):
        if w in ("source", "target"):
            h = sm.hold_verified(p, it["kind"], it["identity"])
            if h is None:
                where[i] = ("none", None)
            else:
                held.append(h)
    appeared = _appeared(ctx.sess.root, data)
    try:
        return _decide(ctx, rec, catalog_path, data, where, held, appeared)
    finally:
        for h in held:
            h.close()


def _decide(ctx, rec, catalog_path, data, where, held, appeared) -> str:
    evidence = CatalogEvidence(catalog_path)
    doc_id = data["doc_id"]
    row_status, row = evidence.row_status(doc_id)
    row_ok = row_status == "present" and digest(row) == data["catalog"]["row_sha256"]
    row_absent = row_status == "absent"  # (verified absent; damaged or unreadable is neither)
    tomb = _tombstone_now(catalog_path, data) if data.get("tombstone") else "other"
    tomb_ok = tomb == "ours"
    for it, (w, p) in zip(data["items"], where, strict=True):
        if w == "target" and p:
            it["target"] = it.get("target") or p
    at_targets = all(w == "target" for w, _ in where)
    at_sources = all(w == "source" for w, _ in where)
    state = data["state"]
    overall = data.get("overall")
    ever_cr = isinstance(overall, list) and "CATALOG_REMOVING" in overall
    if state == "UNRESOLVED":  # the rows of the state it came from; never the rollback rows
        state = data.get("previous_state", "UNRESOLVED")  # once CATALOG_REMOVING was durable
        if ever_cr and state in ("INTENT", "RETIRING", "RETIRED", "MOVING", "ROLLING_BACK"):
            state = "CATALOG_REMOVING"

    def unresolved() -> str:
        if data["state"] != "UNRESOLVED":
            _overall(rec, "UNRESOLVED")
            rec.publish()
        return "kept"

    def commit_forward(remove_row: bool) -> str:
        if data["state"] != "CATALOG_REMOVING":
            _step(rec, "CATALOG_REMOVING")
        if remove_row:  # (from the version validated, under the catalog's lock)
            try:
                done = _remove_row(catalog_path, data)
            except OSError, catalog.CatalogError:
                done = "unverified"
            if done != "removed":
                return unresolved()
        _step(rec, "COMMITTED")
        return "resolved"

    if appeared and state not in ("COMMITTED", "ROLLED_BACK"):
        # Something now stands where the record verified nothing: neither direction may act
        # on that place (once settled, a later object there belongs to later work)
        return unresolved()
    if state in ("INTENT", "RETIRING"):
        # Nothing happened only if the tombstone is verified absent and every item is at its
        # source; a tombstone that is verified ours is taken back like RETIRED's
        if at_sources and tomb == "absent" and row_ok:
            return "resolved"
        state = "RETIRED" if state == "RETIRING" else "MOVING"
    if state in ("RETIRED", "MOVING", "ROLLING_BACK"):
        for h in held:  # (the rollback reopens the items through the placement session)
            h.close()
        held.clear()
        return _recover_rollback(ctx, rec, catalog_path, where, tomb, row_ok, unresolved)
    if state == "MOVED_ALL":
        return commit_forward(True) if row_ok and tomb_ok and at_targets else unresolved()
    if state == "CATALOG_REMOVING":
        if tomb_ok and at_targets and row_absent:
            return commit_forward(False)
        if tomb_ok and at_targets and row_ok:
            return commit_forward(True)
        return unresolved()
    if state == "COMMITTED":
        return "resolved" if row_absent and tomb_ok and at_targets else unresolved()
    if state == "ROLLED_BACK":
        return "resolved" if row_ok and at_sources and tomb == "absent" else unresolved()
    return unresolved()


def _recover_rollback(ctx, rec, catalog_path, where, tomb, row_ok, unresolved) -> str:
    data = rec.data
    if any(w in ("none", "several", "elsewhere") for w, _ in where):
        return unresolved()
    if tomb == "other" or not row_ok:  # (another, damaged or unreadable tombstone; the row)
        return unresolved()
    for it, (w, _p) in zip(data["items"], where, strict=True):  # read-only first
        if w == "target" and sm.check_destination_parts(ctx.sess, it["home_parts"], it["name"]):
            return unresolved()
    if data["state"] != "ROLLING_BACK":
        _step(rec, "ROLLING_BACK")
    for i in reversed(range(len(data["items"]))):
        it, (w, p) = data["items"][i], where[i]
        if w != "target":
            continue
        it["state"] = "RETURN_ATTEMPTED"
        rec.publish()
        try:
            src = ctx.sess.open_source(p, it["kind"])
        except OSError, fg.FsRefused:
            return unresolved()
        try:
            if not src.identity.matches(it["identity"]) or not sm.unique_link(src.identity):
                return unresolved()
            it["return"] = {}
            res = ctx.sess.place_by_handle(src, ctx.sess.library.joinpath(*it["home_parts"]),
                                           it["name"], record=rec.sub(it["return"]),
                                           gap=ctx.gap)  # fmt: skip
        finally:
            sm.close_source(src)
        if res.reason == "record":
            raise fg.RecordNotWritten(res.observations.get("record_outcome") or fg.UNCERTAIN,
                                      rec.name, res.detail,
                                      res.observations.get("record_cleanup"))  # fmt: skip
        if res.outcome != "moved":
            it["state"] = "UNRESOLVED"
            return unresolved()
        it["state"] = "RETURNED_VERIFIED"
        rec.publish()
    if _tombstone_now(catalog_path, data) == "ours":  # (only this transaction's, verified)
        try:  # (compare-and-remove on the active file, under its lock)
            catalog.unretire_exact(catalog_path, data["doc_id"], _stored(data))
        except Exception:
            return unresolved()
    if _tombstone_now(catalog_path, data) != "absent":
        return unresolved()
    _step(rec, "ROLLED_BACK")
    return "resolved"


def unfinished_documents(library: Path, resolved: list[str]) -> list[str]:
    """Documents whose removal is unfinished after a recovery pass: a remove- record still
    there that wasn't resolved as restored (rolled back, or nothing ever happened). A record
    retained only for a remnant after a verified rollback doesn't close its document's notes
    (the remnant keeps its own veto)."""
    folder = Path(library) / ".myLibrary" / "operations"
    out = []
    try:
        names = (
            [p.name for p in safe_io._os_path(folder).iterdir()] if safe_io.exists(folder) else []
        )
    except OSError:
        return []
    for name in names:
        parsed = fg.parse_record_name(name)
        if not parsed or parsed.kind != "remove":
            continue
        try:
            data, status = safe_io.peek_json(folder / name, strict=True)  # (as Operations.read)
        except OSError:
            data, status = None, "unreadable"
        state = data.get("state") if status == "ok" and isinstance(data, dict) else None
        if name in resolved and state in RESTORED_STATES:
            continue
        out.append(parsed.doc_id)
    return out
