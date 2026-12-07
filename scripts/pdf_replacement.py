"""B46 Phase 1 Batch 2 (DORMANT until Batch 3): the T1/T2 live-PDF replacement transaction, its
staging, cleanup and recovery, per addendum rev. 3 and the Round 4 required corrections.

No production module calls this one (tests/test_batch2_isolation.py pins that); production OCR,
bookmarks and the better-copy replacement still use their legacy paths, whose risks stay open
until Batch 3 activates this (gates A1-A14). Its recovery resolver is registered only by tests
(production start-up keeps replacement records as they are and reports them).

The transaction, for one live PDF in books/, papers/ or theses/:
- stage: an attempt folder created and owned (OwnedDir, C4), the live PDF's bytes snapshotted
  through a stable handle, the replacement computed from them and proven page for page
  (pdf_correspondence), written to a staged file;
- mutate, holding (in order) FILING, the document's DocTxnLock (registered documents), the
  PDF's lock, a placement session (ARCHIVE_LOCK), the two P5 handles (live and staged, hashed
  through themselves), LIVE_GAP and the catalog-binding lock, after a recheck of everything
  under them: INTENT (the preserve item), the guarded archive move, INSTALLING (the install
  item), the guarded install, INSTALLED, the T1 catalog patch, SETTLING (cleanup, each
  deletion announced, done through its owned handle, its result recorded), the terminal state
  after the settlement predicate held, retirement. A definite install refusal is rolled back
  by the archived original's own handle (ROLLING_BACK, at most three items).
Any record write that fails stops every further change; recovery decides from the record.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import time
from contextlib import ExitStack, nullcontext
from dataclasses import dataclass, field
from pathlib import Path

import catalog
import fsguard as fg
import pdf_correspondence as pc
import platform_services as ps
import safe_io
import safe_move as sm

STAGING = [".cache", "replacement-staging"]
OUTPUT_NAME, SNAPSHOT_NAME = "output.pdf", "snapshot.pdf"
DOC_WAIT, GAP_WAIT, BINDING_WAIT = 2.0, 5.0, 5.0  # seconds (bounded; measured, D6)
PDF_FOLDERS = ("books", "papers", "theses")
_OUT_FINAL = {"removed_verified", "released_reoccupied", "absent_after_authorization",
              "reoccupied_after_authorization"}  # fmt: skip


class Refused(Exception):
    """Nothing was changed (no record was written)."""

    def __init__(self, reason: str, message: str):
        self.reason, self.message = reason, message
        super().__init__(f"{reason}: {message}")


@dataclass
class Outcome:
    """One of five: "unchanged" (nothing changed), "rolled_back" (the original back in place,
    verified), "installed_pending" (the new PDF in place, the entry not reconciled yet),
    "committed", "unresolved" (recovery is needed; the record says what is known)."""

    kind: str
    message: str
    archive_path: str | None = None
    record: str | None = None
    reason: str = ""
    page: int | None = None
    timings: dict = field(default_factory=dict)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _unique(found) -> bool:
    return len(found) == 1 and found[0][1].links == 1


# --- catalog evidence ----------------------------------------------------------------------------


class CatalogBinding:
    """The replacement's catalog evidence, from the strictly parsed active catalog and
    tombstone file only (never a .bak)."""

    def __init__(self, catalog_path: Path):
        self.path = Path(catalog_path)

    def rows(self) -> list[dict]:
        return catalog.verified_rows(self.path)[1]

    def stones(self) -> dict:
        stones, status = catalog.peek_retired_strict(self.path)
        if status == "missing":
            return {}
        if status != "ok":
            raise catalog.CatalogUnverified(f"retired-documents.json is {status}")
        return stones

    def scope_of(self, rel: str) -> tuple[str, str | None]:
        hits = [r for r in self.rows() if r.get("file") == rel]
        if len(hits) > 1:
            raise catalog.CatalogUnverified(f"two entries name {rel}")
        return ("document", hits[0]["id"]) if hits else ("slot", None)

    def replacement_binding(self, data: dict) -> bool:
        try:
            rows, stones = self.rows(), self.stones()
        except catalog.CatalogUnverified, OSError:
            return False
        scope, slot = data["scope"], data["live_slot"]
        rel = f"{slot['folder']}/{slot['name']}"
        if scope["kind"] == "document":
            row = next((r for r in rows if r["id"] == scope["doc_id"]), None)
            return (row is not None and row.get("file") == rel == scope["row_file"]
                    and scope["doc_id"] not in stones)  # fmt: skip
        return not any(r.get("file") == rel for r in rows)

    def observation(self, data: dict) -> dict:
        try:
            rows, stones = self.rows(), self.stones()
        except (catalog.CatalogUnverified, OSError) as e:
            return {"catalog": f"unverifiable {type(e).__name__}"}
        slot = data["live_slot"]
        rel = f"{slot['folder']}/{slot['name']}"
        doc = data["scope"].get("doc_id")
        row = next((r for r in rows if doc and r["id"] == doc), None)
        cat = data["reconcile"]["catalog"]
        return {
            "row": row
            and {k: row.get(k) for k in ("id", "file", *(cat or {}).get("after", {}))},  # fmt: skip
            "tomb": bool(doc and doc in stones),
            "slot_rows": sorted(r["id"] for r in rows if r.get("file") == rel),
        }


# --- staging (Round 4 C4) -------------------------------------------------------------------------


class StagedFile:
    """A staged file created with CREATE_NEW inside an owned attempt folder; its creating
    handle (no sharing) owns it. Payloads go through platform_services read_all/write_all on
    that handle: no Python stream wrapper ever owns it."""

    def __init__(self, handle, path: str, ident: fg.Identity):
        self.handle, self.path, self.identity = handle, path, ident

    @classmethod
    def create(cls, owned: fg.OwnedDir, name: str) -> StagedFile:
        path = fg.join(owned.final, fg.check_part(name))
        try:
            h = fg._open(path, ps.GENERIC_READ | ps.GENERIC_WRITE | ps.DELETE, 0, ps.CREATE_NEW,
                         ps.FLAG_OPEN_REPARSE_POINT)  # fmt: skip
        except ps.NativeError as e:
            raise fg.FsRefused("exists" if e.code in (80, 183) else "refused",
                               f"{fg.shown(path)}: {e}") from None  # fmt: skip
        try:
            ident = fg.identity(h)
            if ident.reparse or ident.is_dir or not fg.same_path(ident.dos_path, path):
                raise fg.FsRefused("unsafe-destination", f"{fg.shown(path)} isn't plain")
        except BaseException:
            fg.cleanup_through_handle(h, path)
            raise
        return cls(h, path, ident)

    def write(self, data: bytes) -> None:
        fg._api().write_all(self.handle, data)
        fg._api().flush(self.handle)

    def take(self):
        handle, self.handle = self.handle, None
        return handle

    def close(self) -> None:
        fg._close(self.take())


class Staging:
    """The held chain root -> .cache -> replacement-staging (created, if missing, by handle
    and held through that handle, C4.3) and this attempt's owned folder (C4.4)."""

    def __init__(self, library: Path, op: str):
        self.root = fg.HeldDir(str(library), follow=True)
        self.chain = None
        self.dir: fg.OwnedDir | None = None
        self.files: dict[str, StagedFile] = {}
        try:
            plan = fg.preflight_chain(self.root, STAGING)
            while plan.missing:
                parent, name = plan.held[-1], plan.missing[0]
                parent.revalidate()
                try:
                    h = ps.create_dir_handle(parent.handle, name, delete_access=False)
                except ps.DirCreateRefused as e:
                    raise fg.FsRefused("changed", f"{name} appeared meanwhile ({e})") from None
                plan.held.append(fg.HeldDir.adopt(h, parent=parent, name=name))
                plan.missing.pop(0)
            self.chain = plan
            self.dir = fg.OwnedDir.create(plan.held[-1], op)
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        for f in self.files.values():
            f.close()
        if self.dir is not None:
            self.dir.close()
        if self.chain is not None:
            self.chain.close()
        self.root.close()


def _read_stable(path: Path) -> bytes:
    try:
        with fg.stable_open(str(path)) as f:
            return f.read_all()
    except FileNotFoundError:
        raise Refused("missing", f"{path.name} isn't there") from None
    except (ps.NativeError, fg.ChangedWhileReading) as e:
        raise Refused("busy", f"{path.name} is being written ({e}); nothing was changed") from None


# --- the forward transaction ---------------------------------------------------------------


def slot_of(library: Path, live: Path) -> tuple[str, str]:
    """(folder, name) of a PDF directly in books/, papers/ or theses/; Refused otherwise."""
    try:
        rel = Path(os.path.abspath(live)).relative_to(Path(os.path.abspath(library)))
    except ValueError:
        raise Refused("outside", f"{live} isn't in the library") from None
    parts = rel.parts
    if len(parts) != 2 or parts[0] not in PDF_FOLDERS or not parts[1].lower().endswith(".pdf"):
        raise Refused("outside", f"{rel.as_posix()} isn't a PDF directly in "
                                 "books/, papers/ or theses/")  # fmt: skip
    fg.check_part(parts[1])
    return parts[0], parts[1]


def replace_live_pdf(library, catalog_path, live, purpose: str, *, compute=None, validate=None,
                     incoming=None, t1_after: dict | None = None, filing=None,
                     stamp: int | None = None) -> Outcome:  # fmt: skip
    """The dormant transaction (no production caller in Batch 2). T2: `compute(snapshot) ->
    bytes` and `validate(original, rebuilt) -> digest` (raises pc.NotVerifiable). T1 (OD-13,
    unreachable): `incoming` (a PDF in the library) and `t1_after` (the catalog values to set),
    with `validate` deciding the policy."""
    return _Txn(
        Path(library),
        Path(catalog_path),
        Path(live),
        purpose,
        compute,
        validate,
        Path(incoming) if incoming else None,
        t1_after,
        filing,
        stamp,
    ).run()


class _Txn:
    def __init__(self, library, catalog_path, live, purpose, compute, validate, incoming,
                 t1_after, filing, stamp):  # fmt: skip
        if purpose not in fg.REPLACE_PURPOSES:
            raise ValueError(purpose)
        self.library, self.catalog_path, self.live, self.purpose = (library, catalog_path,
                                                                     live, purpose)  # fmt: skip
        self.compute, self.validate, self.incoming = compute, validate, incoming
        self.t1_after, self.filing = t1_after, filing
        self.stamp = int(time.time()) if stamp is None else stamp
        self.binding = CatalogBinding(catalog_path)
        self.timings: dict = {}
        self.rec = None

    # results
    def _out(self, kind, message, **kw) -> Outcome:
        rec = fg.shown(self.rec.ops.path(self.rec.name)) if self.rec else None
        return Outcome(kind, message, record=rec, timings=self.timings, **kw)

    def run(self) -> Outcome:
        try:
            self.folder, self.name = slot_of(self.library, self.live)
            rel = f"{self.folder}/{self.name}"
            try:
                kind, self.doc_id = self.binding.scope_of(rel)
            except (catalog.CatalogUnverified, OSError) as e:
                raise Refused("catalog", f"catalog.csv can't be verified ({e}); nothing was "
                                         "changed") from None  # fmt: skip
            self.scope = ({"kind": "document", "doc_id": self.doc_id, "row_file": rel}
                          if kind == "document" else
                          {"kind": "slot", "folder": self.folder, "name": self.name})  # fmt: skip
            if self.purpose == "t1" and kind != "document":
                raise Refused("scope", "a better copy replaces only a registered document")
            self.op = fg.new_op()
            with ExitStack() as stack:
                return self._staged(stack)
        except Refused as e:
            return Outcome("unchanged", e.message, reason=e.reason, timings=self.timings)
        except pc.NotVerifiable as e:
            return Outcome("unchanged", f"the new copy couldn't be verified page for page "
                           f"({e}); the PDF was left as it is", reason="not-verifiable",
                           page=e.page, timings=self.timings)  # fmt: skip
        except fg.FsRefused as e:
            return Outcome("unchanged", f"{e.detail or e}; nothing was changed",
                           reason=e.reason, timings=self.timings)  # fmt: skip

    def _staged(self, stack: ExitStack) -> Outcome:
        if self.purpose == "t1":
            self.staging = None
            original = _read_stable(self.live)
            rebuilt = _read_stable(self.incoming)
            digest = self.validate(original, rebuilt)
        else:
            self.staging = Staging(self.library, self.op)
            stack.callback(self._close_staging)
            fg.hook("replace:after_staging", txn=self)
            snap = StagedFile.create(self.staging.dir, SNAPSHOT_NAME)
            self.staging.files["snapshot"] = snap
            with safe_io.lock_for(self.live):  # (never halfway through a marks save)
                original = _read_stable(self.live)
            snap.write(original)
            rebuilt = self.compute(original)
            digest = self.validate(original, rebuilt)
            out = StagedFile.create(self.staging.dir, OUTPUT_NAME)
            out.write(rebuilt)
            self.out_identity, self.out_path = out.identity, out.path
            out.close()  # (P5 can't coexist with a writer: identity and hash verified at step 5)
        self.original_sha, self.rebuilt_sha = _sha(original), _sha(rebuilt)
        self.original_size, self.rebuilt_size = len(original), len(rebuilt)
        self.digest = digest
        return self._mutate()

    def _close_staging(self) -> None:
        """At the end. If no record can be durable (refused before INTENT), this attempt's
        own staged objects are removed through their owned, identity-verified handles
        (addendum rev. 3 §9, C4.6); otherwise they stay for the record's settlement."""
        st = self.staging
        if st is None:
            return
        try:
            if not getattr(self, "may_be_durable", False) and st.dir is not None:
                snap = st.files.get("snapshot")
                if snap is not None and snap.handle is not None:
                    fg.cleanup_through_handle(snap.take(), snap.path)
                out_path = getattr(self, "out_path", None)
                if out_path:
                    try:
                        h = fg._open(out_path, ps.GENERIC_READ | ps.DELETE | ps.SYNCHRONIZE,
                                     ps.SHARE_READ, ps.OPEN_EXISTING,
                                     ps.FLAG_OPEN_REPARSE_POINT)  # fmt: skip
                    except ps.NativeError:
                        h = None
                    if h is not None:
                        if fg.identity(h).same(self.out_identity):
                            fg.cleanup_through_handle(h, out_path)
                        else:
                            fg._close(h)  # (not ours any more: untouched)
                fg.cleanup_through_handle(st.dir.take(), st.dir.final)
        finally:
            st.close()

    def _mutate(self) -> Outcome:
        t0 = time.perf_counter()
        with self.filing or nullcontext():
            self.timings["filing_wait"] = time.perf_counter() - t0
            t_filing = time.perf_counter()
            try:
                return self._doc_locked()
            finally:
                self.timings["filing_hold"] = time.perf_counter() - t_filing

    def _doc_locked(self) -> Outcome:
        with fg.Operations(self.library) as lock_ops:
            lock = None
            if self.doc_id:
                lock = fg.DocTxnLock(lock_ops, self.doc_id)
                t = time.perf_counter()
                try:
                    lock.acquire(DOC_WAIT)
                except fg.GapTimeout:
                    self.timings["doc_wait"] = time.perf_counter() - t
                    raise Refused("busy", "another operation holds this document; try again "
                                          "later (nothing was changed)") from None  # fmt: skip
                self.timings["doc_wait"] = time.perf_counter() - t
            try:
                with safe_io.lock_for(self.live):
                    t = time.perf_counter()
                    with sm.placement_session(self.library) as sess:
                        self.timings["archive_wait"] = time.perf_counter() - t
                        t_arch = time.perf_counter()
                        try:
                            return self._in_session(sess)
                        finally:
                            self.timings["archive_hold"] = time.perf_counter() - t_arch
            finally:
                if lock is not None:
                    lock.release()

    def _in_session(self, sess) -> Outcome:
        srcs = []
        try:
            live_src = sess.open_source(str(self.live), "file")
            srcs.append(live_src)
            if self.purpose == "t1":
                new_src = sess.open_source(str(self.incoming), "file")
                srcs.append(new_src)  # (owned for cleanup at once, before any check can raise)
            else:
                # The narrow, attempt-bound, one-use issuance: this operation's attempt, the
                # approved output, its identity, one link and its hash, checked before any
                # binding; a refusal closes the new handle itself and revokes the authority,
                # which is later bound to the record and its install item (Review Round 2 H5)
                try:
                    self.authority = sm.StagedAuthority.establish(
                        self.staging.dir, op=self.op,
                        expect_identity=self.out_identity.as_record(),
                        expect_sha256=self.rebuilt_sha, dest_dir=str(self.live.parent),
                        dest_name=self.name)  # fmt: skip
                    new_src = sess.open_staged(self.authority)
                except fg.FsRefused as e:
                    raise Refused("changed", f"the staged copy can't be used ({e.detail}); "
                                  "nothing was changed") from None  # fmt: skip
                srcs.append(new_src)
            t_p5 = time.perf_counter()
            if live_src.sha256 != self.original_sha:
                raise Refused(
                    "pdf-changed",
                    f"{self.name} changed while its new copy was "
                    "being made (marks saved meanwhile?), so it was left as it is",
                )
            # (a staged copy's hash was verified through this same, continuously held handle
            # by open_staged; an incoming T1 copy is hashed here)
            if self.purpose == "t1" and new_src.sha256 != self.rebuilt_sha:
                raise Refused("changed", "the new copy changed; nothing was changed")
            fg.hook("replace:pre_gap", txn=self)
            t = time.perf_counter()
            with fg.live_gap(sess.ops, GAP_WAIT) as gap:
                self.timings["gap_wait"] = time.perf_counter() - t
                self.timings["pre_gap_p5"] = time.perf_counter() - t_p5
                t_gap = time.perf_counter()
                try:
                    t = time.perf_counter()
                    with fg.binding_lock(sess.ops, BINDING_WAIT):
                        self.timings["binding_wait"] = time.perf_counter() - t
                        t_bind = time.perf_counter()
                        try:
                            return self._locked(sess, gap, live_src, new_src)
                        finally:
                            self.timings["binding_hold"] = time.perf_counter() - t_bind
                finally:
                    self.timings["gap_hold"] = time.perf_counter() - t_gap
        except fg.GapTimeout as e:
            raise Refused("busy", f"{e}; nothing was changed") from None
        finally:
            for s in srcs:
                if s.handle is not None:
                    sm.close_source(s)

    # the authoritative pre-INTENT recheck (addendum rev. 3 §8 step 7), then the record
    def _recheck(self, sess, live_src, new_src) -> None:
        slot_path = fg.join(sess.root.final, self.folder, self.name)
        if not fg.still_verified(live_src, slot_path, live_src.identity.as_record()):
            raise Refused("changed", f"{self.name} changed; nothing was changed")
        if self.purpose != "t1" and not fg.still_verified(
            new_src, self.out_path, self.out_identity.as_record()
        ):
            raise Refused("changed", "the staged copy moved; nothing was changed")
        rel = f"{self.folder}/{self.name}"
        try:
            kind, doc = self.binding.scope_of(rel)
            stones = self.binding.stones()
        except (catalog.CatalogUnverified, OSError) as e:
            raise Refused("catalog", f"catalog.csv can't be verified ({e})") from None
        if (kind, doc) != (self.scope["kind"], self.doc_id) or (doc and doc in stones):
            raise Refused("changed", "the document's catalog entry changed meanwhile")
        ops, mine = sess.ops, None
        for name in ops.names():
            if fg.LOCK_RE.match(name) or name == fg.MAP_NAME:
                continue
            m = fg.REMNANT_RE.match(name)
            parsed = fg.parse_record_name(m["record"] if m else name)
            if parsed is None:
                raise Refused("operations", f"{name} in the operations folder has no known "
                                            "scope; nothing was changed")  # fmt: skip
            if m:
                continue  # (a remnant of a known record: its own record's checks apply)
            if parsed.kind == "rename":
                continue
            data, status = ops.read(name)
            if parsed.doc_id and parsed.doc_id == self.doc_id:
                raise Refused("operations", f"an operation on this document isn't finished "
                                            f"({name}); nothing was changed")  # fmt: skip
            if fg.is_replacement(data) and status == "ok" and fg.same_path(
                    data.get("live_slot", {}).get("path", ""), slot_path):  # fmt: skip
                raise Refused("operations", f"an operation on this PDF isn't finished "
                                            f"({name}); nothing was changed")  # fmt: skip
        del mine

    def _record(self, sess, live_src, new_src) -> dict:
        slot_path = fg.shown(fg.join(sess.root.final, self.folder, self.name))
        data = {
            "format": fg.FORMAT, "op": self.op, "kind": "place", "transaction": "replace",
            "purpose": self.purpose, "state": "INTENT", "scope": self.scope,
            "live_slot": {"folder": self.folder, "name": self.name, "path": slot_path},
            "original": {"identity": live_src.identity.as_record(), "size": self.original_size,
                         "sha256": self.original_sha,
                         "evidence": _sha(f"original:{self.original_sha}".encode())},
            "replacement": {"identity": new_src.identity.as_record(), "size": self.rebuilt_size,
                            "sha256": self.rebuilt_sha, "evidence": self.digest},
            "archive": {"parts": [self.folder] if self.purpose == "t1" else ["books"],
                        "stamp": self.stamp if self.purpose == "ocr" else None,
                        "path": None, "name": None},
            "items": [{"role": "preserve", "ordinal": 1}],
            "reconcile": {"catalog": None}, "cleanup": [],
            "generated": [], "effects": [], "history": [],
        }  # fmt: skip
        if self.doc_id:
            data["doc_id"] = self.doc_id
        if self.purpose == "t1":
            data["replacement"]["origin"] = {
                "kind": "incoming",
                "path": fg.shown(new_src.identity.dos_path),
            }
            row = next(r for r in self.binding.rows() if r["id"] == self.doc_id)
            data["reconcile"]["catalog"] = {
                "before": {k: row.get(k, "") for k in self.t1_after},
                "after": dict(self.t1_after),
                "state": "pending",
            }
        else:
            snap = self.staging.files["snapshot"]
            d = self.staging.dir
            data["source_fingerprint"] = self.original_sha
            data["replacement"]["origin"] = {
                "kind": "staging", "attempt": self.op, "dir": fg.shown(d.final),
                "dir_identity": d.identity.as_record(), "path": fg.shown(self.out_path),
                "snapshot": {"path": fg.shown(snap.path), "identity": snap.identity.as_record()},
            }  # fmt: skip
            data["cleanup"] = [
                {"kind": "output", "path": fg.shown(self.out_path),
                 "identity": new_src.identity.as_record(), "state": "planned"},
                {"kind": "snapshot", "path": fg.shown(snap.path),
                 "identity": snap.identity.as_record(), "state": "planned"},
                {"kind": "dir", "path": fg.shown(d.final), "identity": d.identity.as_record(),
                 "state": "planned"},
            ]  # fmt: skip
        return data

    def _locked(self, sess, gap, live_src, new_src) -> Outcome:
        self._recheck(sess, live_src, new_src)
        data = self._record(sess, live_src, new_src)
        name = (f"place-{self.doc_id}-{self.op}.json" if self.doc_id
                else f"place-{self.op}.json")  # fmt: skip
        self.rec = rec = fg.RecordCtl(sess.ops, name, data, gap)
        fg.hook("replace:before_intent", txn=self)
        names = fg.archive_name_sequence(self.purpose, self.name, data["archive"]["stamp"])
        self.may_be_durable = True  # (from here a record may exist: staging stays for it)
        pres = sess.archive_move(live_src, data["archive"]["parts"],
                                 name_policy=lambda _n: iter(names),
                                 record=rec.sub(data["items"][0]), gap=gap)  # fmt: skip
        if pres.reason == "record":
            return self._stopped(pres)
        if pres.outcome != "moved":
            if pres.record is None:  # refused before INTENT: nothing durable
                self.may_be_durable = False
                self.rec = None
                return self._out("unchanged", f"{pres.detail or pres.reason}; nothing was "
                                 "changed", reason=pres.reason)  # fmt: skip
            if pres.outcome == "refused":  # the original verified in place
                return self._settle(sess, gap, live_src, new_src, "unmoved")
            return self._unresolved("INTENT", f"preserving the original: {pres.detail}")
        last = data["items"][0]["destination"]["attempts"][-1]
        fg.hook("replace:after_preserve", txn=self)
        slot_path = data["live_slot"]["path"]
        if fg.exists_no_follow(slot_path):
            return self._unresolved("INTENT", "the PDF's place was taken after the original "
                                              "was preserved")  # fmt: skip
        data["archive"]["path"], data["archive"]["name"] = last["path"], last["name"]
        data["state"] = "INSTALLING"
        data["items"].append({"role": "install", "ordinal": 1})
        if self.purpose != "t1":
            try:
                self.authority.bind(rec, data["items"][-1])
            except fg.FsRefused:  # (the install never started: return the original)
                return self._rollback_without_install(sess, gap, live_src, new_src)
        inst = sess.place_by_handle(new_src, str(self.live.parent), self.name,
                                    record=rec.sub(data["items"][-1]), gap=gap)  # fmt: skip
        if inst.reason == "record":
            return self._stopped(inst)
        if inst.outcome == "moved":
            data["state"] = "INSTALLED"
            if not self._publish():
                return self._stopped(None)
            fg.hook("replace:after_installed", txn=self)
            if self.purpose == "t1":
                got = self._reconcile_t1(data)
                if got != "verified":
                    return got
            return self._settle(sess, gap, live_src, new_src, "commit")
        if inst.outcome == "refused" and inst.record is None and inst.reason:
            # Refused before its INTENT (Review Round 3 High 1): nothing of it is durable
            return self._rollback_without_install(sess, gap, live_src, new_src)
        if inst.outcome == "refused" and inst.record is not None:
            return self._rollback(sess, gap, live_src, new_src)
        return self._unresolved("INSTALLING", f"installing the new copy: {inst.detail}")

    def _rollback_without_install(self, sess, gap, live_src, new_src) -> Outcome:
        """An install that never started (its authority's binding, or its placement before
        INTENT, refused): its item is still the unpublished placeholder, so it is dropped and
        the rollback runs from the verified preserve, the legal ROLLING_BACK shape with no
        install (Implementation Review Round 3 High 1). Anything else stays unresolved."""
        data = self.rec.data
        item = data["items"][-1]
        started = (item.get("role") != "install" or set(item) - {"role", "ordinal"}
                   or any(g.get("owner", {}).get("role") == "install"
                          for g in data.get("generated", [])))  # fmt: skip
        if started:
            return self._unresolved("INSTALLING", "the install's refusal can't be accounted for")
        data["items"].pop()
        return self._rollback(sess, gap, live_src, new_src)

    def _rollback(self, sess, gap, live_src, new_src) -> Outcome:
        data = self.rec.data
        k = len(fg._items_of(data, "rollback")) + 1
        if k > fg.MAX_ROLLBACKS:
            return self._unresolved("ROLLING_BACK", "three returns were tried")
        data["state"] = "ROLLING_BACK"
        data["items"].append({"role": "rollback", "ordinal": k})
        fg.hook("replace:before_rollback", txn=self)
        back = sess.place_by_handle(live_src, str(self.live.parent), self.name,
                                    record=self.rec.sub(data["items"][-1]), gap=gap)  # fmt: skip
        if back.reason == "record":
            return self._stopped(back)
        if back.outcome == "moved":
            return self._settle(sess, gap, live_src, new_src, "rollback")
        why = back.detail or back.reason
        if back.record is None:
            # Refused before its INTENT: nothing of the return is durable, so nothing is
            # published (its placeholder would be an invalid record); the last published,
            # legal record stays, and recovery decides from it (as recovery's own
            # _return_original does; Review Round 3 High 1)
            data["items"].pop()
            return self._out("unresolved", f"returning the original was refused ({why}); it "
                             "stays closed until myLibrary can finish it (see "
                             f"{fg.shown(self.rec.ops.path(self.rec.name))})",
                             reason="unresolved")  # fmt: skip
        return self._unresolved("ROLLING_BACK", f"returning the original: {why}")

    def _reconcile_t1(self, data):
        cat = data["reconcile"]["catalog"]
        cat["state"] = "authorized"
        if not self._publish():
            return self._stopped(None)
        got = catalog.patch_verified(self.catalog_path, self.doc_id, data["scope"]["row_file"],
                                     cat["before"], cat["after"])  # fmt: skip
        row = next((r for r in self.binding.rows() if r["id"] == self.doc_id), None)
        if (
            got in ("applied", "already")
            and row
            and all(row.get(k) == v for k, v in cat["after"].items())
        ):
            cat["state"] = "verified"
            return "verified"
        return self._unresolved("INSTALLED", "the document's catalog entry changed meanwhile")

    def _publish(self) -> bool:
        try:
            self.rec.publish()
            return True
        except fg.RecordNotWritten as e:
            self.stop_outcome = e.outcome
            return False

    def _stopped(self, result) -> Outcome:
        """A record write failed: no further change of any kind; recovery decides."""
        outcome = (result.observations.get("record_outcome") if result is not None
                   else getattr(self, "stop_outcome", None))  # fmt: skip
        return self._out("unresolved", f"an operation record couldn't be written ({outcome}); "
                         "it stopped there and myLibrary finishes it at the next start",
                         reason="record")  # fmt: skip

    def _unresolved(self, phase: str, reason: str) -> Outcome:
        data = self.rec.data
        if phase != "SETTLING":  # (the SETTLING phase keeps its outcome: Review Round 1 H2)
            data.pop("outcome", None)
        data["phase"], data["state"] = phase, "UNRESOLVED"
        data["unresolved"] = {"reason": reason, "digest": _sha(reason.encode())}
        self._publish()
        return self._out("unresolved", f"{reason}; it stays closed until myLibrary can finish "
                         f"it (see {fg.shown(self.rec.ops.path(self.rec.name))})",
                         reason="unresolved")  # fmt: skip

    # SETTLING: cleanup (C2/C4), then the terminal state after the predicate held (C3)
    def _settle(self, sess, gap, live_src, new_src, outcome: str) -> Outcome:
        data = self.rec.data
        data["state"], data["outcome"] = "SETTLING", outcome
        if outcome == "commit" and data["cleanup"]:
            data["cleanup"][0]["state"] = "installed"
        if not self._publish():
            return self._stopped(None)
        fg.hook("replace:settling", txn=self)
        for entry in data["cleanup"]:
            if entry["state"] == "installed":
                continue
            handle = self._take(entry, new_src)
            entry["state"] = "authorized"
            if not self._publish():
                fg._close(handle)
                return self._stopped(None)
            fg.hook("replace:before_delete", txn=self, entry=entry)
            entry["state"] = _cleanup_result(handle, entry)
            fg.hook("replace:after_delete", txn=self, entry=entry)
            if not self._publish():
                return self._stopped(None)
            if entry["state"] not in fg.CLEANUP_FINAL_AUX:
                return self._unresolved("SETTLING", f"cleaning up {entry['kind']}: "
                                                    f"{entry['state']}")  # fmt: skip
        terminal = {"commit": "COMMITTED", "rollback": "ROLLED_BACK", "unmoved": "REFUSED_UNMOVED"}
        candidate = copy.deepcopy(data)
        candidate["state"] = terminal[outcome]
        live_ev = data["replacement"] if outcome == "commit" else data["original"]
        candidate["live"] = {"path": data["live_slot"]["path"], "identity": live_ev["identity"]}
        held = (
            {"live": (new_src, self.rebuilt_sha), "archive": (live_src, self.original_sha)}
            if outcome == "commit"
            else {"live": (live_src, self.original_sha)}
        )
        if self.purpose == "t1" and outcome != "commit":
            held["incoming"] = (new_src, self.rebuilt_sha)
        if not fg.replacement_settled(candidate, self.binding, sess.root, held=held):
            return self._unresolved("SETTLING", "the result couldn't be verified")
        fg.hook("replace:before_terminal", txn=self)
        self.rec.data = candidate
        if not self._publish():
            return self._stopped(None)
        fg.hook("replace:before_retire", txn=self)
        try:
            fg.retire_if_clean(sess.ops, self.rec.name, gap)
        except OSError:
            pass  # (retained: the next start retires it)
        kinds = {"commit": "committed", "rollback": "rolled_back", "unmoved": "unchanged"}
        messages = {
            "commit": f"the new PDF is in place; the original is kept in archive/"
                      f"{'/'.join(data['archive']['parts'])}/{data['archive']['name']}",
            "rollback": "the new copy couldn't be put in place, so the original is back where "
                        "it was (verified); the new copy wasn't used",
            "unmoved": "the original couldn't be preserved, so nothing was replaced",
        }  # fmt: skip
        return self._out(kinds[outcome], messages[outcome], archive_path=data["archive"]["path"])

    def _take(self, entry: dict, new_src):
        """The owned handle for a cleanup entry, transferred to the cleanup (C4.6)."""
        if entry["kind"] == "output":  # (the session P5 handle: its binding and authority end)
            return sm.transfer_source(new_src)
        if entry["kind"] == "snapshot":
            return self.staging.files["snapshot"].take()
        return self.staging.dir.take()


def _cleanup_result(handle, entry: dict) -> str:
    """Delete through the owned handle (the helper closes it) and classify (addendum rev. 3
    §6): absence alone is never deletion."""
    if handle is None:
        return "uncertain"
    states = fg.cleanup_through_handle(handle, entry["path"])
    if states["removal"] == "verified":
        return "removed_verified"
    if states["requested"] and states["pending_confirmed"] and states["closed"]:
        ev = _peek(entry["path"])
        if ev is not None and not ev.identity.matches(entry["identity"]):
            return "released_reoccupied"
    return "uncertain"


def _peek(path: str):
    try:
        return fg.read_evidence(path)
    except OSError, ps.NativeError:
        return None


# --- recovery (harness-registered in Batch 2; Round 4 C1-C3) ------------------------------


def make_resolver(catalog_path: Path):
    """The replacement resolver for safe_move.recover(resolvers={"replace": ...}). Batch 2:
    registered by tests only; production start-up keeps replacement records (H4)."""
    binding = CatalogBinding(catalog_path)

    def resolve(ctx, name: str, data: dict) -> str:
        return _Recovery(ctx, name, data, binding).run()

    return resolve


class _Recovery:
    def __init__(self, ctx, name, data, binding):
        self.ctx, self.name, self.binding = ctx, name, binding
        self.rec = fg.RecordCtl(ctx.ops, name, data, ctx.gap)
        self.data = data
        self.messages = ctx.report.messages

    def say(self, text: str) -> None:
        self.messages.append(f"{self.name}: {text}")

    # authority: the binding lock for the whole pass (C3), entered once into the pass's stack
    def _binding(self) -> bool:
        ctx = self.ctx
        if getattr(ctx, "_replace_binding", False):
            return True
        try:
            ctx.stack.enter_context(fg.binding_lock(ctx.ops, BINDING_WAIT))
        except (fg.GapTimeout, fg.FsRefused) as e:
            self.say(f"in progress (the catalog-binding lock: {e}); nothing changed")
            return False
        ctx._replace_binding = True
        return True

    def run(self) -> str:
        if not self._binding():
            return "kept"
        if problem := self._contained():
            self.say(f"kept as it is ({problem}); not acted on")
            return "kept"
        try:
            for _ in range(12):  # (each step is one authorized transition; bounded)
                state = self.data["state"]
                if state in fg.REPLACE_TERMINAL:
                    return self._terminal()
                phase = self.data.get("phase", state)
                # The holds a step takes stay held through its publications and moves, then
                # are released (H3); a probe is never authority on its own
                with ExitStack() as self.step:
                    self.held = {}
                    step = getattr(self, f"_{phase.lower()}")()
                if step == "again":
                    continue
                if step is None:  # (no authorized transition: C2)
                    return self._still_unresolved(phase)
                return step
            return "kept"
        except fg.RecordNotWritten:
            raise  # (the pass stops: safe_move reports it)

    def _contained(self) -> str:
        """Mutation targets bound to this library (addendum rev. 3 §2), checked before any
        candidate is located; escape observations may be anywhere."""
        root = fg.shown(self.ctx.sess.root.final)
        d = self.data

        def inside(path, *parts) -> bool:
            base = os.path.normcase(fg.join(root, *parts)).casefold()
            p = os.path.normcase(path or "").casefold()
            return p == base or p.startswith(base + "\\")

        slot = d["live_slot"]
        if not fg.same_path(slot["path"], fg.join(root, slot["folder"], slot["name"])):
            return "the live slot isn't in this library"
        for it in d["items"][:1]:
            if not all(inside(a["path"], "archive", *d["archive"]["parts"])
                       for a in it["destination"]["attempts"]):  # fmt: skip
                return "a preserve attempt outside the archive folder"
        origin = d["replacement"]["origin"]
        if origin["kind"] == "staging" and not inside(origin["dir"], *STAGING):
            return "staging outside the library's staging folder"
        return ""

    # evidence: a probe only locates; a decision rests on held objects (Review Round 1 H3)
    def _candidates(self) -> list[str]:
        d, out = self.data, []
        out += [d["live_slot"]["path"], d["archive"]["path"],
                d["replacement"]["origin"].get("path")]  # fmt: skip
        for it in d["items"]:
            out.append((it.get("source") or {}).get("location"))
            out += [a["path"] for a in (it.get("destination") or {}).get("attempts", [])]
            out += list(it.get("escapes", []))
            comp = it.get("compensation") or {}
            out.append(comp.get("target"))
            out += [a["path"] for a in comp.get("attempts", [])]
            out.append(it.get("last_verified"))
        seen, unique = set(), []
        for p in out:
            if p and os.path.normcase(p).casefold() not in seen:
                seen.add(os.path.normcase(p).casefold())
                unique.append(p)
        return unique

    def _find(self, which: str):
        return sm.locate_with_identity(self.data[which]["identity"], self._candidates())

    def _probe_only_at(self, which: str, path) -> bool:
        """An observation only (never authority): the identity found at exactly `path`."""
        found = self._find(which)
        return bool(path) and _unique(found) and fg.same_path(found[0][0], path)

    def _hold(self, which: str, path, *, move: bool = False):
        """`which`'s recorded identity held at exactly `path`: opened with P5 (nobody else can
        write, rename or delete it while held), its final path, identity and single link read
        through that handle, before and after the step's synchronization point. For an object
        this step may move, the session's own source (the same handle then moves it). Held in
        the step's stack until the step's publications and moves are done. None if not."""
        if not path:
            return None
        key = (which, os.path.normcase(path).casefold())
        ident = self.data[which]["identity"]
        held = self.held.get(key)
        if held is not None:
            return held if fg.still_verified(held, path, ident) else None
        try:
            h = (self.ctx.sess.open_source(path, "file") if move
                 else fg.hold_verified(path, "file", ident))  # fmt: skip
        except OSError, fg.FsRefused, ps.NativeError:
            return None
        if h is None:
            return None
        self.step.callback(sm.close_source if move else (lambda h: h.close()), h)
        if not fg.still_verified(h, path, ident):
            return None
        fg.hook("replace:recovery_held", recovery=self, which=which, path=path)
        if not fg.still_verified(h, path, ident):
            return None
        self.held[key] = h
        return h

    def _guard_alive(self, item) -> bool:
        for g in self.data.get("generated", []):
            own = g.get("owner") or {}
            if (own.get("role"), own.get("ordinal")) == (item["role"], item["ordinal"]) and g.get(
                    "path") and fg.exists_no_follow(g["path"]):  # fmt: skip
                return True
        return False

    def _reconstruct(self, item, which: str, *, move: bool = False):
        """Round 4 C1 / addendum §3.1, under held authority: (decision, held object or None).
        A history state is reconstructed only from the item's exact durable authorization and
        an object held at exactly the place it allows: "FORWARD_VERIFIED", "REFUSED_UNMOVED",
        "RETURNED_VERIFIED"; "compensate" when a first compensation is authorized (the guarded
        compensation verifies the object itself at its action boundary); else (None, None)."""
        state = item.get("state")
        src_loc = (item.get("source") or {}).get("location")
        attempts = (item.get("destination") or {}).get("attempts", [])
        comp = item.get("compensation") or {}
        if self._guard_alive(item):
            return None, None
        if state == "FORWARD_VERIFIED" and attempts:
            h = self._hold(which, attempts[-1]["path"], move=move)
            return (state, h) if h is not None else (None, None)
        if state in ("REFUSED_UNMOVED", "RETURNED_VERIFIED"):
            h = self._hold(which, src_loc, move=move)
            return (state, h) if h is not None else (None, None)
        if state in ("ESCAPE_OBSERVED", "COMPENSATION_INTENT", "COMPENSATION_ATTEMPTED"):
            if comp.get("attempts"):  # (b) an exact return was durably authorized
                target = comp["attempts"][-1]["path"]
                if fg.same_path(target, comp.get("target") or "") and fg.same_path(
                        target, src_loc or ""):  # fmt: skip
                    h = self._hold(which, target, move=move)
                    if h is not None:
                        return "RETURNED_VERIFIED", h
                return None, None  # (still at the escape, or elsewhere: never a second try)
            escapes = item.get("escapes") or []
            if escapes and self._probe_only_at(which, escapes[-1]):
                return "compensate", None
            return None, None
        if state in ("INTENT", "GUARD_BOUND", "FORWARD_ATTEMPTED") and not item.get("escapes"):
            h = self._hold(which, src_loc, move=move) if src_loc else None
            if h is not None:
                return "REFUSED_UNMOVED", h
            if state == "FORWARD_ATTEMPTED" and attempts:
                h = self._hold(which, attempts[-1]["path"], move=move)
                if h is not None:
                    return "FORWARD_VERIFIED", h
        return None, None

    def _set_item(self, item, state: str, held) -> None:
        """The item's state from the held object (its final path read through the handle)."""
        item["state"] = state
        item["last_verified"] = fg.shown(held.current().dos_path)
        self.data.setdefault("history", []).append([f"{item['role']}:{state}", time.time()])

    def _compensate(self, item, which: str) -> bool:
        """A first compensation (C1.2 (a)), through safe_move's guarded helper, which opens and
        verifies the object at the escape path at its own action boundary."""
        where = item["escapes"][-1]
        report = sm.check_destination_parts(self.ctx.sess, item["source"]["parts"],
                                            item["source"]["name"])  # fmt: skip
        if report:
            self.say(f"the object is at {where}; it can't be returned now ({report})")
            return False
        try:
            src = fg.open_source(where, "file")
        except (OSError, fg.FsRefused) as e:
            self.say(f"{where} can't be opened ({e})")
            return False
        try:
            if not src.identity.matches(self.data[which]["identity"]) or src.identity.links != 1:
                return False
            item["last_verified"] = fg.shown(src.identity.dos_path)
            if item.get("compensation"):  # (an earlier, unattempted announcement: kept)
                item.setdefault("compensation_history", []).append(
                    copy.deepcopy(item["compensation"]))  # fmt: skip
            result = sm.MoveResult("refused")
            try:
                sm._compensate(self.ctx.sess, src, self.rec.sub(item), result, retire=False)
            except sm._Stop:
                pass
            if result.observations.get("record_outcome"):
                raise fg.RecordNotWritten(
                    result.observations["record_outcome"],
                    self.name,
                    result.detail,
                    result.observations.get("record_cleanup"),
                )
            return result.reason == "escaped-returned"
        finally:
            src.close()

    def _publish(self) -> None:
        self.rec.publish()  # (RecordNotWritten stops the pass)

    def _slot_absent(self) -> bool:
        return not fg.exists_no_follow(self.data["live_slot"]["path"])

    # phases ---------------------------------------------------------------------------------
    def _intent(self):
        d, p = self.data, self.data["items"][0]
        got, held = self._reconstruct(p, "original", move=True)
        if got == "compensate":
            return "again" if self._compensate(p, "original") else None
        origin = d["replacement"]["origin"]["path"]
        if got in ("REFUSED_UNMOVED", "RETURNED_VERIFIED"):  # P1 / P1b
            if self._hold("replacement", origin) is None:
                return None
            self._set_item(p, got, held)
            return self._begin_settling("unmoved")
        if got == "FORWARD_VERIFIED":  # P2: rollback first
            if not self._slot_absent() or self._hold("replacement", origin) is None:
                return None
            self._set_item(p, got, held)
            last = p["destination"]["attempts"][-1]
            d["archive"]["path"], d["archive"]["name"] = last["path"], last["name"]
            return self._return_original(held)
        return None

    def _installing(self):
        d = self.data
        i = fg._items_of(d, "install")[0]
        original = self._hold("original", d["archive"]["path"], move=True)
        if original is None:
            return None
        got, held = self._reconstruct(i, "replacement")
        if got == "compensate":
            return "again" if self._compensate(i, "replacement") else None
        if got == "FORWARD_VERIFIED":  # I1
            self._set_item(i, got, held)
            d["state"] = "INSTALLED"
            self._clear_unresolved()
            self._publish()
            return "again"
        if got in ("REFUSED_UNMOVED", "RETURNED_VERIFIED") and self._slot_absent():  # I2 / I2b
            self._set_item(i, got, held)
            return self._return_original(original)
        return None

    def _installed(self):
        d = self.data
        if (self._hold("replacement", d["live_slot"]["path"]) is None
                or self._hold("original", d["archive"]["path"]) is None):  # fmt: skip
            return None
        cat = d["reconcile"]["catalog"]
        if cat is not None and cat["state"] != "verified":  # N2/N3 (T1, under the binding lock)
            if cat["state"] == "pending":
                cat["state"] = "authorized"
                self._clear_unresolved()
                self._publish()
            got = catalog.patch_verified(
                self.binding.path, d["doc_id"], d["scope"]["row_file"], cat["before"], cat["after"]
            )
            if got == "changed":
                return None
            cat["state"] = "verified"
        return self._begin_settling("commit")

    def _rolling_back(self):
        d = self.data
        r = fg._items_of(d, "rollback")[-1]
        got, held = self._reconstruct(r, "original", move=True)
        if got == "compensate":
            return "again" if self._compensate(r, "original") else None
        if got == "FORWARD_VERIFIED":  # B1
            self._set_item(r, got, held)
            return self._begin_settling("rollback")
        if got in ("REFUSED_UNMOVED", "RETURNED_VERIFIED") and self._slot_absent():
            # B2a/B2b/B-ret: the return didn't take effect (or was returned to the archive)
            if r.get("state") != got:
                self._set_item(r, got, held)
            return self._return_original(held)
        return None  # (B4/B5: occupied, or the original isn't held only in the archive)

    def _return_original(self, src):
        """Open rollback item k+1 (k < 3, restart-durable) and return the original by the held
        session source (one publication: the item's INTENT carries the parent). The source's
        identity, final path and single link are rechecked at this action boundary."""
        d = self.data
        k = len(fg._items_of(d, "rollback")) + 1
        if k > fg.MAX_ROLLBACKS:
            return None
        fg.hook("replace:before_return", recovery=self, src=src)
        if not fg.still_verified(src, d["archive"]["path"], d["original"]["identity"]):
            return None
        snapshot = copy.deepcopy(d)
        self._clear_unresolved()
        d["state"] = "ROLLING_BACK"
        d["items"].append({"role": "rollback", "ordinal": k})
        slot = d["live_slot"]
        back = self.ctx.sess.place_by_handle(
            src, fg.join(self.ctx.sess.root.final, slot["folder"]), slot["name"],
            record=self.rec.sub(d["items"][-1]), gap=self.ctx.gap)  # fmt: skip
        if back.reason == "record":
            raise fg.RecordNotWritten(back.observations.get("record_outcome") or "uncertain",
                                      self.name, back.detail)  # fmt: skip
        if back.record is None:  # refused before its INTENT: nothing durable, nothing changed
            self.data.clear()
            self.data.update(snapshot)
            return None
        if back.outcome == "moved":
            return self._begin_settling("rollback")
        return None

    def _clear_unresolved(self) -> None:
        self.data.pop("phase", None)
        self.data.pop("unresolved", None)

    def _begin_settling(self, outcome: str):
        d = self.data
        self._clear_unresolved()
        d["state"], d["outcome"] = "SETTLING", outcome
        if outcome == "commit" and d["cleanup"]:
            d["cleanup"][0]["state"] = "installed"
        self._publish()
        return "again"

    def _settling(self):
        d = self.data
        outcome = d["outcome"]
        if outcome == "commit":
            live = self._hold("replacement", d["live_slot"]["path"])
            arch = self._hold("original", d["archive"]["path"])
            if live is None or arch is None:
                return None
        else:
            live = self._hold("original", d["live_slot"]["path"])
            arch = None
            if live is None:
                return None
        if d["cleanup"]:
            done = self._cleanup()
            if done is not True:
                return done
        terminal = {"commit": "COMMITTED", "rollback": "ROLLED_BACK",
                    "unmoved": "REFUSED_UNMOVED"}[outcome]  # fmt: skip
        candidate = copy.deepcopy(d)
        candidate.pop("phase", None)
        candidate.pop("unresolved", None)
        candidate["state"] = terminal
        who = d["replacement"] if outcome == "commit" else d["original"]
        candidate["live"] = {"path": d["live_slot"]["path"], "identity": who["identity"]}
        held = {"live": (live, live.sha256)}  # (hashed through the held handles themselves)
        if arch is not None:
            held["archive"] = (arch, arch.sha256)
        if d["purpose"] == "t1" and outcome != "commit":
            inc = self._hold("replacement", d["replacement"]["origin"]["path"])
            if inc is None:
                return None
            held["incoming"] = (inc, inc.sha256)
        if not fg.replacement_settled(candidate, self.binding, self.ctx.sess.root, held=held):
            return None
        self.data.clear()
        self.data.update(candidate)
        self._publish()
        return "again"

    def _cleanup(self):
        """C2.3 / C4.6: each entry re-inspected in order (the folder last); a positively owned
        identity retried through a fresh DELETE-capable, identity-verified hold; results
        published. An entry that can't be settled now stops the pass for this record."""
        d = self.data
        try:
            plan = fg.preflight_chain(self.ctx.sess.root, STAGING)
        except fg.FsRefused as e:
            if e.reason in ("busy", "identity-unverifiable"):
                return None  # (an inspection failure settles nothing: Review Round 2 H1)
            plan = None
        try:
            parent = plan.leaf if plan is not None else None
            for entry in d["cleanup"]:
                if entry["state"] in fg.CLEANUP_FINAL_AUX:
                    continue
                result = self._clean_one(entry, parent)
                if result is None:
                    return None  # (re-inspected next pass; nothing written)
                if result != entry["state"]:
                    entry["state"] = result
                    self._clear_unresolved()
                    self._publish()
                if result not in fg.CLEANUP_FINAL_AUX:
                    return None
            return True
        finally:
            if plan is not None:
                plan.close()

    def _clean_one(self, entry: dict, parent) -> str | None:
        """One cleanup entry (Review Round 1 H1). Absence is accounted for only when the
        entry's authorization was already durable when the absence was observed; every handle
        is owned by an exit stack from the moment it is acquired, so no exception or failed
        publication can leak it; nothing is deleted without a durable authorization of that
        exact identity first. Returns the entry's new state, or None (re-inspect later)."""
        authorized = entry["state"] in ("authorized", "uncertain")  # (durable before now)
        aux = entry["kind"] != "output"
        changed = "kept_unverified" if aux else "parent_changed"
        if parent is None:
            return changed
        with ExitStack() as stack:
            # Typed (Review Round 2 H1): only a verified different identity is reoccupation;
            # a busy or unverifiable folder is inspected again later, nothing written
            verdict, owned = fg.OwnedDir.inspect(
                parent, self.data["op"], self.data["replacement"]["origin"]["dir_identity"]
            )
            if verdict in ("busy", "unverifiable"):
                return None
            if owned is not None:
                stack.callback(owned.close)
            if entry["kind"] == "dir":
                if verdict == "absent":
                    return "absent_after_authorization" if authorized else "missing_unexplained"
                if verdict == "different":
                    return "reoccupied_after_authorization" if authorized else changed
                if not authorized:
                    entry["state"] = "authorized"
                    self._publish()  # (a failure: the stack closes the folder's handle)
                return _cleanup_result(owned.take(), entry)
            if verdict == "absent":
                return "absent_after_authorization" if authorized else "missing_unexplained"
            if verdict == "different":
                return changed
            path = fg.join(owned.final, os.path.basename(entry["path"]))
            if not fg.same_path(path, entry["path"]):
                return changed
            holder = []
            try:
                holder.append(fg._open(path, ps.GENERIC_READ | ps.DELETE | ps.SYNCHRONIZE,
                                       ps.SHARE_READ, ps.OPEN_EXISTING,
                                       ps.FLAG_OPEN_REPARSE_POINT))  # fmt: skip
            except ps.NativeError as e:
                if fg._not_found(e):
                    return "absent_after_authorization" if authorized else "missing_unexplained"
                return None  # (busy or unreadable: re-inspected next pass, nothing written)
            stack.callback(lambda: holder and fg._close(holder.pop()))
            try:
                ident = fg.identity(holder[0])
            except ps.NativeError:
                return None  # (the stack closes it)
            if not ident.matches(entry["identity"]) or ident.reparse or ident.is_dir:
                return "reoccupied_after_authorization" if authorized else "missing_unexplained"
            if not authorized:
                entry["state"] = "authorized"
                self._publish()  # (a failure: the stack closes the file's handle)
            return _cleanup_result(holder.pop(), entry)

    def _terminal(self) -> str:
        """C3: settled now (holds kept in the pass's stack through remnant reconciliation and
        retirement), with a finalizer that revalidates just before retiring."""
        holds = fg.replacement_holds(self.data, self.binding, self.ctx.sess.root)
        if holds is None:
            self.say("terminal but its evidence doesn't hold now; kept and reported (the PDF "
                     "stays closed)")  # fmt: skip
            return "kept"
        self.ctx.stack.callback(fg.close_holds, holds)
        name, binding = self.name, self.binding
        held = _held_map(self.data, holds)  # (the same handles: hashed through themselves)

        def finalize(ctx) -> None:
            # Immediately before retiring: the authoritative record re-read and re-validated,
            # and the full predicate re-run on the continuously held objects (identity, final
            # path, one link; their content was hashed through these handles and no writer
            # could open them since) and the catalog binding, under the binding lock still held
            data, status = ctx.ops.read(name)
            if status != "ok" or fg.validate_record(name, data, status):
                ctx.report.messages.append(f"{name}: changed before retirement; kept")
                return
            if not fg.replacement_settled(data, binding, ctx.sess.root, held=held):
                ctx.report.messages.append(f"{name}: no longer settled "
                                           f"({fg.SETTLE_PROBLEM[0]}); kept")  # fmt: skip
                return
            try:
                fg.retire_record(ctx.ops, name, ctx.gap)
                ctx.report.retired.append(name)
            except OSError as e:
                ctx.report.messages.append(f"{name}: couldn't be retired ({e}); kept")

        self.ctx.finalizers[self.name] = finalize
        return "resolved"

    # C2: no authorized transition: the digest suppresses redundant publications only
    def _still_unresolved(self, phase: str) -> str:
        digest = self._digest()
        d = self.data
        if d.get("state") == "UNRESOLVED" and d.get("phase") == phase and (
                d.get("unresolved") or {}).get("digest") == digest:  # fmt: skip
            self.say(f"unresolved ({phase}); evidence unchanged; nothing written")
            return "kept"
        d.pop("outcome", None) if phase != "SETTLING" else None
        d["phase"], d["state"] = phase, "UNRESOLVED"
        d["unresolved"] = {"reason": f"recovery couldn't finish the {phase} step from the "
                                     "evidence found", "digest": digest}  # fmt: skip
        self._publish()
        self.say(f"unresolved ({phase}); kept, the PDF stays closed")
        return "kept"

    def _digest(self) -> str:
        """C2.2: every decision-relevant observation."""
        d, obs = self.data, {}
        for path in self._candidates():
            ev = _peek(path)
            obs[os.path.normcase(path).casefold()] = None if ev is None else [
                ev.identity.vol64, ev.identity.file_id.hex(), ev.identity.links,
                ev.identity.size, ev.sha256]  # fmt: skip
        obs["guards"] = sorted((g.get("name"), bool(g.get("path") and fg.exists_no_follow(
            g["path"]))) for g in d.get("generated", []))  # fmt: skip
        obs["catalog"] = self.binding.observation(d)
        for e in d.get("cleanup", []):
            ev = _peek(e["path"])
            obs["cleanup:" + e["kind"]] = None if ev is None else ev.identity.file_id.hex()
        names = self.ctx.ops.names()
        verdicts, _status = fg.read_map(self.ctx.ops)
        for r in fg.associated_remnants(self.ctx.ops, self.name, names):
            ev = fg.remnant_evidence(self.ctx.ops, r)
            obs["remnant:" + r] = [ev and ev.get("sha256"), r in verdicts]
        return _sha(json.dumps(obs, sort_keys=True, default=str).encode())


def _held_map(data: dict, holds: list) -> dict:
    """replacement_holds' handles by role, with the hashes they were verified against."""
    if data["outcome"] == "commit":
        keys = [("live", data["replacement"]), ("archive", data["original"])]
    else:
        keys = [("live", data["original"])]
        if data["purpose"] == "t1":
            keys.append(("incoming", data["replacement"]))
    return {k: (h, ev["sha256"]) for (k, ev), h in zip(keys, holds, strict=True)}


# --- isolated adapters (dormant; Batch 3 switches the real callers, gate A9) ----------------------


def ocr_adapter(library, catalog_path, live, *, filing=None, progress=None) -> Outcome:
    """The OCR job, the OCR CLI and the scan prompts at activation: the actual project OCR
    construction (ocr_pdf.text_layer_bytes) staged and installed by the transaction."""
    import ocr_pdf

    live = Path(live)
    return replace_live_pdf(library, catalog_path, live, "ocr",
                            compute=lambda data: ocr_pdf.text_layer_bytes(data, live, progress),
                            validate=pc.validate_ocr, filing=filing)  # fmt: skip


def bookmarks_adapter(library, catalog_path, live, marks, *, filing=None) -> Outcome:
    """The bookmarks CLI at activation (add_bookmarks.bookmarked_bytes)."""
    import add_bookmarks

    return replace_live_pdf(library, catalog_path, Path(live), "bookmarks",
                            compute=lambda data: add_bookmarks.bookmarked_bytes(data, marks),
                            validate=lambda a, b: pc.validate_bookmarks(a, b, marks),
                            filing=filing)  # fmt: skip


def describe(outcome: Outcome) -> str:
    """The bilingual one-line summary a caller shows ("nothing was changed" only when true)."""
    heads = {"unchanged": "未更改 (Nothing was changed)", "committed": "已替换 (Replaced)",
             "rolled_back": "已恢复原文件 (Original restored)",
             "installed_pending": "已放入，待完成 (In place, not finished)",
             "unresolved": "需要恢复 (Needs recovery)"}  # fmt: skip
    text = f"{heads.get(outcome.kind, outcome.kind)}: {outcome.message}"
    if outcome.page:
        text += f" (page {outcome.page})"
    return text
