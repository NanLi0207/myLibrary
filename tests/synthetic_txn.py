"""Synthetic callers of the B46 Phase 0 foundation (test adapters only; no production code
uses them):

- remove_document / resolve_remove: a document removal with B46 T3's exact order (rev. 10,
  section 4 T3) and its recovery table, over a synthetic catalog (rows + tombstones in one JSON
  file), so the commit boundary, P11 outcomes and catalog-state reconciliation can be tested
  without migrating add_book.remove_book;
- B47-shaped copy- and marks-first-save records with minimal resolvers (RT7);
- synthetic_backup: an inventory that classifies generated names with
  fsguard.classify_generated before any other metadata query, re-inventories vanished names
  (up to three listings) and writes a zip whose manifest the tests compare exactly.
"""

import os
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import fsguard as fg
import safe_io
import safe_move as sm

HOOKS: dict = {}


def hook(point: str, **ctx) -> None:
    if (action := HOOKS.get(point)) is not None:
        action(**ctx)


# --- the synthetic catalog ----------------------------------------------------------------------


digest = fg.digest  # (one definition: the validator checks the same hashes)


class Catalog:
    def __init__(self, library: Path):
        self.path = Path(library) / "synthetic-catalog.json"

    def load(self) -> dict:
        return safe_io.load_json(self.path, {"rows": {}, "tombstones": []})

    def row(self, doc_id: str) -> dict | None:
        return self.load()["rows"].get(doc_id)

    def put(self, doc_id: str, row: dict) -> None:
        safe_io.update_json(self.path, lambda d: d["rows"].__setitem__(doc_id, row),
                            {"rows": {}, "tombstones": []})  # fmt: skip

    def retire(self, doc_id: str, event: str, into: str | None, title: str) -> dict:
        entry = {"doc_id": doc_id, "event": event, "into": into, "title": title,
                 "time": "2026-11-25T00:00:00"}  # fmt: skip
        safe_io.update_json(self.path, lambda d: d["tombstones"].append(entry),
                            {"rows": {}, "tombstones": []})  # fmt: skip
        return entry

    def has_tombstone(self, entry: dict) -> bool:
        return entry in self.load()["tombstones"]

    def unretire(self, entry: dict) -> None:
        safe_io.update_json(self.path, lambda d: d["tombstones"].remove(entry),
                            {"rows": {}, "tombstones": []})  # fmt: skip

    def remove(self, doc_id: str) -> None:
        hook("catalog.remove", doc_id=doc_id)
        safe_io.update_json(self.path, lambda d: d["rows"].pop(doc_id),
                            {"rows": {}, "tombstones": []})  # fmt: skip

    def has(self, doc_id: str) -> bool:
        return doc_id in self.load()["rows"]

    def binds(self, data: dict, root=None) -> bool:
        """The record's candidates are its recorded document's (the synthetic layout; `root`
        is unused: the synthetic fixture has no archive-leaf binding of its own)."""
        rels = places(data["catalog"]["row"])
        keys = [it["key"] for it in data["items"]] + [a["key"] for a in data["absent"]]
        return (
            sorted(keys) == sorted(rels)
            and all([*it["home_parts"], it["name"]] == rels[it["key"]] for it in data["items"])
            and all(a["rel"] == rels[a["key"]] for a in data["absent"])
        )


ITEMS = (("pdf", "file", ["books"]), ("notes", "dir", ["notes"]),
         ("examples", "dir", ["examples"]))  # fmt: skip


def places(row: dict) -> dict[str, list[str]]:
    """Each candidate's place relative to the library (the synthetic layout)."""
    slug = row["slug"]
    return {"pdf": row["file"].split("/"), "notes": ["notes", slug], "examples": ["examples", slug]}


def item_paths(library: Path, row: dict) -> list[tuple[str, str, list[str], Path]]:
    where = {k: library.joinpath(*rel) for k, rel in places(row).items()}
    return [(k, kind, parts, where[k]) for k, kind, parts in ITEMS if where[k].exists()]


def absent_paths(library: Path, row: dict) -> list[dict]:
    """The candidates that aren't there, as a record accounts for them (every remove- record
    accounts for the complete candidate set, as production T3's)."""
    out = []
    for key, kind, _parts in ITEMS:
        rel = places(row)[key]
        if not library.joinpath(*rel).exists():
            out.append({"key": key, "kind": kind, "rel": rel,
                        "source": fg.shown(str(library.joinpath(*rel)))})  # fmt: skip
    return out


@dataclass
class TxnResult:
    outcome: str  # "committed", "rolled-back", "refused", "stopped", "unresolved"
    message: str = ""
    record: str | None = None
    steps: list = field(default_factory=list)
    publish_failure: str | None = None


# --- T3: document removal ---------------------------------------------------------------------


def remove_document(library: Path, doc_id: str, *, event: str = "removed",
                    into: str | None = None) -> TxnResult:  # fmt: skip
    library = Path(library)
    cat = Catalog(library)
    # 1. preflight, read-only
    row = cat.row(doc_id)
    if row is None:
        return TxnResult("refused", "no such document")
    pre = []
    for key, kind, parts, path in item_paths(library, row):
        ev = fg.read_evidence(str(path))
        pre.append((key, kind, parts, path, ev.identity))
        report = sm.check_destination(parts, source_volume=ev.identity.vol64, library=library)
        if not report.ok:
            return TxnResult("refused", f"{key}: {report.reason}: {report.detail}")
    hook("t3:after_preflight", row=row)
    # 2. locks
    with fg.Operations(library) as lock_ops:
        lock = fg.DocTxnLock(lock_ops, doc_id)
        lock.acquire()
        try:
            with sm.placement_session(library) as sess:
                return _remove_locked(sess, cat, doc_id, row, pre, event, into)
        finally:
            lock.release()


def _remove_locked(sess, cat, doc_id, row, pre, event, into) -> TxnResult:
    library, ops = sess.library, sess.ops
    # 3. revalidate under the locks
    now = cat.row(doc_id)
    names = ("file", "notes", "slug")
    if now is None or any(now.get(k) != row.get(k) for k in names):
        return TxnResult("refused", "the document changed while being removed; nothing was "
                         "changed")  # fmt: skip
    current = item_paths(library, now)
    if [c[0] for c in current] != [p[0] for p in pre]:
        return TxnResult("refused", "the document changed while being removed; nothing was "
                         "changed")  # fmt: skip
    sources = []
    try:
        for _key, kind, _parts, path, ident in pre:
            src = sess.open_source(path, kind)
            sources.append(src)
            if not src.identity.same(ident):
                return TxnResult("refused", "the document changed while being removed; "
                                 "nothing was changed")  # fmt: skip
        # 4. INTENT
        op = fg.new_op()
        name = f"remove-{doc_id}-{op}.json"
        data = {
            "format": fg.FORMAT, "op": op, "kind": "remove", "doc_id": doc_id,
            "state": "INTENT", "event": event, "into": into,
            "catalog": {"row": now, "row_sha256": digest(now)},
            "absent": absent_paths(library, now),
            "items": [{"key": key, "kind": kind, "parts": parts,
                       "source": fg.shown(src.identity.dos_path),
                       "home_parts": list(sess.binding_of(src).home_parts), "name": src.name,
                       "identity": src.identity.as_record(), "state": "PENDING",
                       "placement": {}, "return": {}, "target": None}
                      for (key, kind, parts, _p, _i), src in zip(pre, sources, strict=True)],
            "generated": [], "effects": [], "history": [], "overall": ["INTENT"],
        }  # fmt: skip
        rec = fg.RecordCtl(ops, name, data)
        try:
            rec.publish()
        except fg.RecordNotWritten as e:
            return TxnResult("refused", f"INTENT: {e.outcome}", name, publish_failure=e.outcome)
        hook("t3:after_intent", rec=rec)
        # 5. the gap, from before the PDF can move
        with fg.live_gap(ops) as gap:
            rec.gap = gap
            result = _remove_in_gap(sess, cat, rec, sources)
            if result.outcome in ("committed", "rolled-back"):
                try:  # (retirement inside the LIVE_GAP session)
                    fg.retire_if_clean(ops, name, gap)
                except OSError:
                    pass
            rec.gap = None
        result.record = name
        return result
    finally:
        for src in sources:
            sm.close_source(src)


def _overall(rec, state):
    rec.data["overall"].append(state)
    if state == "UNRESOLVED":
        rec.data["previous_state"] = rec.data["state"]
    rec.data["state"] = state
    rec.data["history"].append([state, 0])


def _step(rec, state):
    _overall(rec, state)
    hook(f"t3:before_publish:{state}", rec=rec)
    rec.publish()
    hook(f"t3:after_publish:{state}", rec=rec)


def _remove_in_gap(sess, cat, rec, sources) -> TxnResult:
    data, doc_id = rec.data, rec.data["doc_id"]
    moved = []
    try:
        # 6. tombstone
        _step(rec, "RETIRING")
        try:
            entry = cat.retire(doc_id, data["event"], data["into"], data["catalog"]["row"]
                               .get("title", ""))  # fmt: skip
        except Exception as e:
            return _rollback(sess, cat, rec, sources, moved, f"retire failed: {e}")
        data["tombstone"] = {"entry": entry, "sha256": digest(entry)}
        _step(rec, "RETIRED")
        # 7. moves
        _step(rec, "MOVING")
        for i, (item, src) in enumerate(zip(data["items"], sources, strict=True)):
            item["state"] = "MOVE_ATTEMPTED"
            rec.publish()
            hook("t3:before_move", index=i, rec=rec)
            res = sess.archive_move(src, item["parts"], record=rec.sub(item["placement"]),
                                    gap=rec.gap)  # fmt: skip
            if res.outcome != "moved":
                if res.outcome == "uncertain" or res.reason == "record":
                    return TxnResult("stopped", f"{item['key']}: {res.outcome} {res.reason}: "
                                     f"{res.detail}")  # fmt: skip
                return _rollback(sess, cat, rec, sources, moved,
                                 f"{item['key']}: {res.reason}")  # fmt: skip
            item["state"], item["target"] = "MOVED_VERIFIED", str(res.target)
            moved.append(i)
            rec.publish()
            hook("t3:after_move", index=i, rec=rec)
        # 8.
        _step(rec, "MOVED_ALL")
        # 9. the commit boundary
        _step(rec, "CATALOG_REMOVING")
        # 10.
        try:
            cat.remove(doc_id)
        except Exception as e:
            return TxnResult("stopped", f"the removal was interrupted after its final step "
                             f"began ({e}); myLibrary will finish or report it at the next "
                             "start")  # fmt: skip
        hook("t3:after_catalog_remove", rec=rec)
        _step(rec, "COMMITTED")
        return TxnResult("committed")
    except fg.RecordNotWritten as e:
        # Stop at once: no rollback, no other mutation; recovery reads the authoritative record
        return TxnResult("stopped", f"a record write failed ({e.outcome})",
                         publish_failure=e.outcome)  # fmt: skip


def _rollback(sess, cat, rec, sources, moved, why) -> TxnResult:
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
        if res.reason == "record":  # a failed publication: no further mutation at all
            return TxnResult(
                "stopped",
                f"{item['key']}: a record write failed during the rollback",
                publish_failure=res.observations.get("record_outcome"),
            )
        if res.outcome != "moved":
            item["state"] = "UNRESOLVED"
            _step(rec, "UNRESOLVED")
            return TxnResult("unresolved", f"stays closed: {item['key']} is preserved at "
                             f"{item['target']}, not returned ({res.reason})")  # fmt: skip
        item["state"] = "RETURNED_VERIFIED"
        rec.publish()
    if "tombstone" in data:
        cat.unretire(data["tombstone"]["entry"])
    _step(rec, "ROLLED_BACK")
    return TxnResult("rolled-back", f"nothing was removed ({why})")


# --- T3 recovery ----------------------------------------------------------------------------------


def _item_where(item: dict) -> tuple[str, str | None]:
    """("source" | "target" | "elsewhere" | "none" | "several", path)."""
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
    if not sm.unique_link(ident):  # (M1: another hard link anywhere: not settled)
        return "several", None
    if fg.same_path(where, item["source"]):
        return "source", where
    if item.get("target"):  # a recorded target is the only place that counts as "archived"
        return ("target", where) if fg.same_path(where, item["target"]) else ("elsewhere", where)
    if any(fg.same_path(where, a) for a in attempts):  # (moved, its target not yet recorded)
        return "target", where
    return "elsewhere", where


def resolve_remove(ctx, name: str, data: dict) -> str:
    rec = fg.RecordCtl(ctx.ops, name, data, ctx.gap)
    cat = Catalog(ctx.sess.library)
    where = [_item_where(it) for it in data["items"]]
    # M1: every object the decision rests on is held (P5) and verified again through its
    # handle; an object that can't be is treated as not found. Released before a rollback
    # (which reopens the items through the placement session) and at the end.
    held = []
    for i, (it, (w, p)) in enumerate(zip(data["items"], where, strict=True)):
        if w in ("source", "target"):
            h = sm.hold_verified(p, it["kind"], it["identity"])
            if h is None:
                where[i] = ("none", None)
            else:
                held.append(h)
    try:
        return _decide_remove(ctx, rec, cat, data, where, held)
    finally:
        for h in held:
            h.close()


def _decide_remove(ctx, rec, cat, data, where, held) -> str:
    doc_id = data["doc_id"]
    row = cat.row(doc_id)
    row_ok = row is not None and digest(row) == data["catalog"]["row_sha256"]
    row_absent = row is None
    tomb = data.get("tombstone")
    tomb_ok = bool(tomb) and digest(tomb["entry"]) == tomb["sha256"] and cat.has_tombstone(
        tomb["entry"])  # fmt: skip
    for it, (w, p) in zip(data["items"], where, strict=True):
        if w == "target" and p:
            it["target"] = it.get("target") or p
    at_targets = all(w == "target" for w, _ in where)
    at_sources = all(w == "source" for w, _ in where)
    state = data["state"]
    overall = data.get("overall")
    ever_cr = isinstance(overall, list) and "CATALOG_REMOVING" in overall
    if state == "UNRESOLVED":  # re-evaluated by the rows of the state it came from; never
        # by the rollback rows once CATALOG_REMOVING was durable
        state = data.get("previous_state", "UNRESOLVED")
        if ever_cr and state in ("INTENT", "RETIRING", "RETIRED", "MOVING", "ROLLING_BACK"):
            state = "CATALOG_REMOVING"

    def unresolved() -> str:
        if data["state"] != "UNRESOLVED":
            _overall(rec, "UNRESOLVED")
            rec.publish()
        return "kept"

    def commit_forward(remove_row: bool) -> str:
        if data["state"] not in ("CATALOG_REMOVING",):
            _step(rec, "CATALOG_REMOVING")
        if remove_row:
            cat.remove(doc_id)
        _step(rec, "COMMITTED")
        return "resolved"

    if state == "INTENT":
        if at_sources and not tomb:
            return "resolved"
        state = "MOVING"
    if state == "RETIRING":
        if at_sources and not tomb:
            return "resolved"
        state = "RETIRED"
    if state in ("RETIRED", "MOVING", "ROLLING_BACK"):
        for h in held:  # (the rollback reopens the items through the placement session)
            h.close()
        held.clear()
        return _recover_rollback(ctx, rec, cat, where, tomb, tomb_ok, unresolved)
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
        return "resolved" if row_ok and at_sources else unresolved()
    return unresolved()


def _recover_rollback(ctx, rec, cat, where, tomb, tomb_ok, unresolved) -> str:
    data = rec.data
    if any(w in ("none", "several", "elsewhere") for w, _ in where):
        return unresolved()
    # read-only first: every return must be possible now (a stable pass writes nothing)
    for it, (w, _p) in zip(data["items"], where, strict=True):
        if w == "target" and sm.check_destination_parts(ctx.sess, it["home_parts"], it["name"]):
            return unresolved()
    if tomb and not tomb_ok and cat.row(data["doc_id"]) is None:
        return unresolved()
    if data["state"] != "ROLLING_BACK":
        _step(rec, "ROLLING_BACK")
    for i in reversed(range(len(data["items"]))):
        it, (w, p) = data["items"][i], where[i]
        if w != "target":
            continue
        it["state"] = "RETURN_ATTEMPTED"
        rec.publish()
        try:  # (inside the library: opened, and so bound, by this placement session)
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
        if res.reason == "record":  # (M2: stop the pass; recovery reads the record next time)
            raise fg.RecordNotWritten(res.observations.get("record_outcome") or fg.UNCERTAIN,
                                      rec.name, res.detail,
                                      res.observations.get("record_cleanup"))  # fmt: skip
        if res.outcome != "moved":
            it["state"] = "UNRESOLVED"
            return unresolved()
        it["state"] = "RETURNED_VERIFIED"
        rec.publish()
    if tomb and tomb_ok:
        cat.unretire(tomb["entry"])
    _step(rec, "ROLLED_BACK")
    return "resolved"


# --- B47-shaped records (RT7) -------------------------------------------------------------------


def publish_copy_record(ops, target: Path, state="PUBLISHED_VERIFIED") -> str:
    op = fg.new_op()
    name = f"copy-{op}.json"
    ident = fg.read_evidence(str(target)).identity
    fg.durable_record(ops, name, {"format": fg.FORMAT, "op": op, "kind": "copy",
                                  "state": state, "target": str(target),
                                  "target_identity": ident.as_record()})  # fmt: skip
    return name


def resolve_copy(ctx, name, data) -> str:
    if data["state"] not in ("PUBLISHED_VERIFIED", "CLEANUP_VERIFIED"):
        return "kept"
    found = sm.locate(data["target_identity"], [data["target"]])
    return "resolved" if found else "kept"


def publish_marks_record(ops, doc_id: str, live: Path, state="COMMITTED") -> str:
    name = f"marks-{doc_id}.json"
    ident = fg.read_evidence(str(live)).identity
    with fg.live_gap(ops) as gap:
        gap.publish(
            name,
            {
                "format": fg.FORMAT,
                "op": fg.new_op(),
                "kind": "marks-first-save",
                "doc_id": doc_id,
                "state": state,
                "live": {"path": str(live), "identity": ident.as_record()},
            },
        )
    return name


def resolve_marks(ctx, name, data) -> str:
    if data["state"] != "COMMITTED":
        return "kept"
    live = data["live"]
    return "resolved" if sm.locate(live["identity"], [live["path"]]) else "kept"


RESOLVERS = {"remove": resolve_remove, "copy": resolve_copy, "marks-first-save": resolve_marks}


def recover(library) -> sm.RecoveryReport:
    return sm.recover(library, RESOLVERS)


# --- the synthetic backup ---------------------------------------------------------------------


class BackupRefused(Exception):
    pass


@dataclass
class BackupSummary:
    manifest: list
    excluded_proven: int = 0
    reinventories: list = field(default_factory=list)


def synthetic_backup(library: Path, zip_path: Path, *, catalog=None) -> BackupSummary:
    library = Path(library)
    with fg.Operations(library) as ops:
        with fg.live_gap(ops) as gap:
            try:
                fg.check_operations(ops, gap, None, catalog=catalog)
            except fg.NotAdmitted as e:
                raise BackupRefused(f"operations: {e}") from None
        hook("backup:after_check")  # (the inventory runs without LIVE_GAP)
        summary = BackupSummary([])
        files: list[tuple[str, Path]] = []
        _walk(ops, library, library, files, summary)
    with zipfile.ZipFile(zip_path, "w") as z:
        for rel, path in files:  # (read through P10: a held guard denies plain opens)
            z.writestr(rel, fg.read_evidence(str(path), keep_data=True).data)
    summary.manifest = sorted(rel for rel, _ in files)
    return summary


def _long(path: Path) -> Path:
    import platform_services as ps

    return Path(ps.long_path(str(path)))


def _listing(folder: Path) -> list[str]:
    return sorted(os.listdir(_long(folder)))


def _walk(ops, library: Path, folder: Path, files: list, summary: BackupSummary) -> None:
    names = _listing(folder)
    hook("backup:after_list", folder=folder, names=names)
    i = 0
    while i < len(names):
        name = names[i]
        path = folder / name
        rel = path.relative_to(library).as_posix()
        if rel == ".myLibrary":
            i += 1
            continue
        if fg.is_generated_name(name):  # first, before any other type or metadata question
            c = fg.classify_generated(ops, str(path))
            if c.kind == "proven":
                summary.excluded_proven += 1
            elif c.kind == "refused":
                raise BackupRefused(c.detail)
            elif c.kind == "vanished":
                names = _reinventory(folder, names, name, summary)
                continue  # (the fresh listing no longer has it; i stays)
            elif c.is_dir:
                _walk(ops, library, path, files, summary)
            else:
                files.append((rel, path))
            i += 1
            continue
        if _long(path).is_junction() or _long(path).is_symlink():
            pass  # (links are never followed)
        elif os.path.isdir(_long(path)):
            _walk(ops, library, path, files, summary)
        else:
            files.append((rel, path))
        i += 1


def _reinventory(folder: Path, names: list, vanished: str, summary: BackupSummary) -> list:
    """Up to three fresh listings: go on only if the vanished name is gone from a listing that
    is otherwise unchanged; a folder that keeps changing refuses the backup."""
    for _ in range(3):
        fresh = _listing(folder)
        hook("backup:reinventory", folder=folder, fresh=fresh)
        if vanished not in fresh and set(fresh) == set(names) - {vanished}:
            summary.reinventories.append(f"{folder.name}/{vanished}")
            return fresh
    raise BackupRefused("files changed while backing up; try again")
