"""B46's guarded placement (the shared contract, version 10): moving an object into the
library's archive, installing or returning one, through its own open handle, under a durable
operation record, with a guarded destination, no-clobber renames, a tripwire and guarded
compensation; and the start-up recovery that resolves interrupted records, reconciles record
remnants and retires records through the retirement procedure.

Phase 0: the foundation only. No production caller uses it yet (add_book.move_to_archive,
remove_book, replace_pdf, ocr_pdf.replace_pdf and recover_operations are unchanged); synthetic
callers in tests exercise it. There is no fallback: no plain rename, no copy-and-delete, no
overwrite; unsupported or unverifiable volumes are refused before any change.

Imports fsguard (and through it safe_io and platform_services) only.
"""

from __future__ import annotations

import itertools
import os
import re
import threading
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import fsguard as fg
import platform_services as ps
import safe_io

ALIASES = frozenset({"books", "papers", "theses", "notes", "examples"})  # top-level aliases
MAX_NAMES = 999


class ReentrantPlacement(RuntimeError):
    """A thread already inside a placement session started another one (ARCHIVE_LOCK is not
    reentrant; compensation runs inside the session, never through the public functions)."""


ARCHIVE_LOCK = threading.Lock()
_archive_owner: dict = {"thread": None}


@dataclass
class MoveResult:
    outcome: Literal["moved", "refused", "uncertain"]
    target: Path | None = None
    effects: list = field(default_factory=list)
    created_dirs: list = field(default_factory=list)
    reason: str = ""
    detail: str = ""
    last_verified: Path | None = None
    exposure: list = field(default_factory=list)
    record: Path | None = None
    observations: dict = field(default_factory=dict)


@dataclass
class DestinationReport:
    ok: bool
    reason: str = ""
    detail: str = ""
    missing: list = field(default_factory=list)


def archive_names(name: str) -> Iterator[str]:
    """The name, then <stem>-2<suffix>, -3, ..."""
    yield name
    stem, suffix = os.path.splitext(name)
    for n in range(2, MAX_NAMES + 1):
        yield f"{stem}-{n}{suffix}"


def removed_names(name: str, today: str | None = None) -> Iterator[str]:
    """The archive's existing names (add_book.archive_target): the name, then
    <stem>-removed-<date><suffix>, then <stem>-removed-<date>-2<suffix>, -3, ..."""
    from datetime import date

    yield name
    stem, suffix = os.path.splitext(name)
    base = f"{stem}-removed-{today or date.today().isoformat()}"
    yield f"{base}{suffix}"
    for n in range(2, MAX_NAMES + 1):
        yield f"{base}-{n}{suffix}"


def keep_names(keep: str, style: Callable[[int], str]) -> Callable[[str], Iterator[str]]:
    """`keep` first, then style(2), style(3), ... (T2's existing suffix styles)."""

    def names(_name: str) -> Iterator[str]:
        yield keep
        for n in range(2, MAX_NAMES + 1):
            yield style(n)

    return names


def exposure_statement(exposure: list, returned: bool) -> str:
    where = ", ".join(str(p) for p in exposure)
    state = ("it was returned to its place (verified)" if returned
             else "it may still be there")  # fmt: skip
    return (f"the object was visible at {where} between the rename and the return; {state}; "
            "a verified return can't prove that nothing read or copied it meanwhile")  # fmt: skip


def _default_library() -> Path:
    import paths

    return paths.LIBRARY


# --- the session ------------------------------------------------------------------------------


@dataclass
class SourceBinding:
    """What a placement session verified when it opened an object through the library's held
    chain (and updates after each verified landing). The authority is the session's own
    registry, keyed by the exact handle and holding the exact OpenedSource and its identity: a
    SourceBinding made or copied by a caller, or moved to another handle, authorizes nothing."""

    session: Session
    location: str  # final path, read through the handle when the binding was made or updated
    home_parts: list
    name: str
    source: object = None  # the exact OpenedSource this binding was issued for
    handle: object = None
    identity_key: tuple = ()
    # B46 Batch 2 (open_staged): set only for a replacement's staged output; that authority,
    # bound to one install, is the only use the binding allows
    authority: StagedAuthority | None = None


STAGED_OUTPUT = "output.pdf"  # the one approved child of a replacement attempt


@dataclass(eq=False)
class StagedAuthority:
    r"""B46 Batch 2 (dormant; Implementation Review Round 2 H5): the one-use authority for one
    replacement attempt's staged output, established by the creating attempt and consumed by
    exactly one placement. It binds:
    - the creating attempt: its still-held OwnedDir (identity and name = the operation id
      `op`); one authority per attempt, ever (`attempt.authority`);
    - the exact approved child <attempt>\output.pdf, its expected identity and SHA-256;
    - the exact destination (folder parts below the library and leaf name);
    - the issuing Session and the exact OpenedSource it issued (open_staged);
    - the exact authoritative replacement record (its RecordCtl name and data object) and its
      exact install item (the item object), bound once by the transaction (bind) after the
      install item exists and before its placement.
    Lifecycle: created -> issued (open_staged) -> bound (bind) -> consumed (the placement that
    uses it, before any effect); `revoked` from any state but consumed: a refused issuance or
    binding, close_source, transfer_source, the session's end. Nothing reissues it: a
    consumed or revoked authority, or a second one for the same attempt, is refused. It is
    never used for archive moves, compensation (bound to its record instead) or returns."""

    attempt: object
    op: str
    expect_identity: dict
    expect_sha256: str
    dest_dir: str
    dest_name: str
    child: str = STAGED_OUTPUT
    state: str = "created"
    session: Session | None = None
    source: object = None
    dest_parts: list | None = None
    record_name: str | None = None
    record_data: dict | None = None
    item: dict | None = None

    @classmethod
    def establish(cls, attempt: fg.OwnedDir, *, op: str, expect_identity: dict,
                  expect_sha256: str, dest_dir, dest_name: str) -> StagedAuthority:  # fmt: skip
        if not isinstance(attempt, fg.OwnedDir):
            raise fg.FsRefused("changed", "the staging folder isn't owned")
        if not re.fullmatch(r"[0-9a-f]{32}", op or "") or attempt.name != op:
            raise fg.FsRefused("changed", "the staging folder isn't this operation's attempt")
        with attempt.lock:
            if attempt.handle is None:
                raise fg.FsRefused("changed", "the staging folder isn't owned any more")
            if not attempt.created:  # (a reopened hold never issues: Round 3 High 2)
                why = "only the attempt that created the folder authorizes"
                raise fg.FsRefused("changed", why)
            if attempt.authority is not None:
                why = "this attempt's staged copy was already authorized"
                raise fg.FsRefused("changed", why)
            auth = cls(attempt, op, dict(expect_identity), expect_sha256, str(dest_dir),
                       fg.check_part(dest_name))  # fmt: skip
            attempt.authority = auth
        return auth

    def revoke(self) -> None:
        with self.attempt.lock:  # (never after consumption; never racing it: Round 4)
            if self.state != "consumed":
                self.state = "revoked"

    def bind(self, rec: fg.RecordCtl, item: dict) -> None:
        """The transaction binds its authoritative record and install item, once. Anything
        that doesn't match the issued source, the attempt and the destination revokes it. The
        check and the change are one transition under the ownership's lock (Round 4)."""
        with self.attempt.lock:
            self._bind(rec, item)

    def _bind(self, rec: fg.RecordCtl, item: dict) -> None:
        try:
            if (self.state != "issued" or self.session is None or not self.session.open
                    or not self.ownership_holds()):  # fmt: skip
                raise fg.FsRefused("changed", "the staged copy's authority isn't active")
            d = rec.data
            origin = d["replacement"]["origin"]
            folder = d["live_slot"]["folder"].split("/")
            if not (
                rec.ops.key == self.session.ops.key
                and d.get("transaction") == "replace" and d.get("op") == self.op
                and rec.name in (f"place-{self.op}.json", f"place-{d.get('doc_id')}-{self.op}.json")
                and any(i is item for i in d["items"]) and item.get("role") == "install"
                and set(item) <= {"role", "ordinal"}
                and d["replacement"]["identity"] == self.source.identity.as_record()
                and self.source.identity.matches(self.expect_identity)
                and d["replacement"]["sha256"] == self.expect_sha256
                and origin["attempt"] == self.op
                and origin["dir_identity"] == self.attempt.identity.as_record()
                and fg.same_path(origin["path"], fg.join(self.attempt.final, self.child))
                and folder == self.dest_parts and d["live_slot"]["name"] == self.dest_name
            ):  # fmt: skip
                raise fg.FsRefused("changed", "the record doesn't match the staged copy")
        except fg.FsRefused:
            self.revoke()
            raise
        except (KeyError, TypeError, AttributeError) as e:
            self.revoke()
            detail = f"the record doesn't match the staged copy ({e})"
            raise fg.FsRefused("changed", detail) from None
        self.record_name, self.record_data, self.item = rec.name, rec.data, item
        self.state = "bound"

    def admit_and_pin(self, sess: Session, src, rec: fg.RecordCtl | None, parts,
                      names: list) -> bool:  # fmt: skip
        """Review Round 4: admission, the ownership pin and consumption as one transition
        under the ownership's lock, which close() and take() also take. Exactly two outcomes:
        a release that got the lock first has revoked this authority, so admission fails
        before any publication or effect (and a revoked authority is never consumed); or the
        hold is verified, pinned and the authority consumed, after which close() and take()
        refuse until the placement unpins it (in its `finally`). The lock is released before
        the placement goes on: the pin, not the lock, keeps the ownership through the effect."""
        attempt = self.attempt
        with attempt.lock:
            if not self.admits(sess, src, rec, parts, names):
                return False
            attempt.pinned = True
            self.state = "consumed"
            return True

    def admits(self, sess: Session, src, rec: fg.RecordCtl | None, parts, names: list) -> bool:
        """At the consumption boundary: the exact binding, and the ownership it depends on
        still continuously held (Review Round 3 High 2). Called with the ownership's lock
        held (admit_and_pin)."""
        return (
            self.state == "bound" and self.session is sess and sess.open and self.source is src
            and rec is not None and rec.name == self.record_name
            and rec.data is self.record_data and rec.slot is self.item
            and list(parts) == self.dest_parts and names == [self.dest_name]
            and self.ownership_holds()
        )  # fmt: skip

    def ownership_holds(self) -> bool:
        """The attempt's original ownership handle is still held (never closed or transferred:
        either would have revoked this authority) and is still the attempt folder, and the
        issued source is still its one approved child: the expected identity, at that final
        path, with one link, read through the source's own continuously held handle (P5:
        no writer since its content was hashed through it)."""
        attempt, src = self.attempt, self.source
        if attempt.handle is None or attempt.authority is not self or src is None:
            return False
        try:
            now = fg.identity(attempt.handle)
        except ps.NativeError:
            return False
        if not now.same(attempt.identity) or not fg.same_path(now.dos_path, attempt.final):
            return False
        return fg.still_verified(src, fg.join(attempt.final, self.child), self.expect_identity)


class Session:
    """A placement session: ARCHIVE_LOCK and critical() taken once, the library's operations
    folder held. Its methods never acquire ARCHIVE_LOCK."""

    def __init__(self, ops: fg.Operations, library: Path):
        self.ops, self.library, self.open = ops, library, True
        self._issued: dict = {}  # handle -> SourceBinding, made only by open_source()

    def binding_of(self, src: fg.OpenedSource) -> SourceBinding | None:
        """The binding this open session issued for this exact handle object, or None."""
        binding = self._issued.get(src.handle) if self.open and src.handle else None
        if (binding is None or binding.source is not src or binding.handle != src.handle
                or binding.identity_key != src.identity.key):  # fmt: skip
            return None
        return binding

    @property
    def root(self) -> fg.HeldDir:
        return self.ops.root

    def open_staged(self, auth: StagedAuthority) -> fg.OpenedSource:
        r"""B46 Batch 2, the narrow staged-source extension (dormant; the replacement transaction
        only; owner-approved, Implementation Review Rounds 1 and 2 H5). Issues, once, a P5
        source for the one approved staged output of one replacement attempt, under its
        StagedAuthority (created, never issued before):
        - the attempt: the authority's still-held, DELETE-capable ownership handle of
          .cache\replacement-staging\<op> of this library (identity and final path re-read
          through it), named by the active operation id;
        - the object: exactly <attempt>\output.pdf, a plain file opened no-follow, whose final
          path, recorded identity, single link and SHA-256 (read through the new handle) are
          the expected ones, all checked before any binding exists;
        - the destination: its folder is resolved here, inside this library;
        - the use: only the one placement the bound authority admits (_place_locked).
        Any refusal closes the new handle at once (nothing leaks) and revokes the authority."""
        if not isinstance(auth, StagedAuthority):
            raise fg.FsRefused("changed", "not a staged copy's authority")
        with auth.attempt.lock:
            if auth.state != "created":
                raise fg.FsRefused("changed", "the staged copy's authority was already used")
            auth.state = "issuing"
        try:
            src = self._open_staged(auth)
        except BaseException:
            auth.revoke()
            raise
        with auth.attempt.lock:  # (Round 4: a release while issuing has revoked it)
            if (auth.state == "issuing" and auth.attempt.handle is not None
                    and auth.attempt.authority is auth):  # fmt: skip
                auth.session, auth.source, auth.state = self, src, "issued"
                return src
        close_source(src)
        auth.revoke()
        raise fg.FsRefused("changed", "the staging folder was released while its copy was issued")

    def _open_staged(self, auth: StagedAuthority) -> fg.OpenedSource:
        owned, op, name = auth.attempt, auth.op, auth.child
        expect_identity, expect_sha256 = auth.expect_identity, auth.expect_sha256
        auth.dest_parts = self._parts(auth.dest_dir)
        if not auth.dest_parts:
            raise fg.FsRefused("unsafe-destination", "the destination is the library itself")
        with owned.lock:  # (read through the handle only while it can't be released)
            if owned.handle is None or owned.authority is not auth or owned.name != op:
                raise fg.FsRefused("changed", "the staging folder isn't owned any more")
            try:
                now = fg.identity(owned.handle)
            except ps.NativeError as e:
                raise fg.FsRefused("identity-unverifiable", str(e)) from None
        if not now.same(owned.identity) or not fg.same_path(now.dos_path, owned.final):
            raise fg.FsRefused("changed", "the staging folder changed")
        path = fg.join(owned.final, fg.check_part(name))
        parts = self._parts(path)
        if (
            len(parts) != 4
            or [p.casefold() for p in parts[:2]]
            != [
                ".cache",
                "replacement-staging",
            ]
            or parts[2] != op
        ):
            raise fg.FsRefused("unsafe-destination", f"{fg.shown(path)} isn't a staged file")
        src = fg.open_source(path, "file")
        try:
            ident = src.identity
            if not fg.same_path(ident.dos_path, path):
                raise fg.FsRefused("changed", f"{fg.shown(path)} isn't where it was staged")
            if not ident.matches(expect_identity) or ident.links != 1:
                raise fg.FsRefused("changed", f"{fg.shown(path)} isn't the staged copy")
            if src.sha256 != expect_sha256:
                raise fg.FsRefused("changed", f"{fg.shown(path)} changed after it was staged")
        except BaseException:
            src.close()
            raise
        src.chain, src._issuer = None, self
        self._issued[src.handle] = SourceBinding(self, src.identity.dos_path, list(parts[:-1]),
                                                 src.name, src, src.handle, src.identity.key,
                                                 authority=auth)  # fmt: skip
        return src

    def open_source(self, path, kind: str | None = None) -> fg.OpenedSource:
        """P5 for an object inside the library, with the source policy (A1): the library root
        and a top-level alias may be links; every folder below, and the leaf itself, must not
        be. The opened source keeps its home chain held; close it with close_source()."""
        parts = self._parts(path)
        if not parts:
            raise fg.FsRefused("unsafe-destination", "the library itself can't be moved")
        try:
            chain = fg.preflight_chain(self.root, parts[:-1], follow_first=parts[0] in ALIASES)
        except fg.FsRefused as e:
            raise fg.SourceRedirected(e.detail) from None
        if chain.missing:
            chain.close()
            raise FileNotFoundError(2, "not found", str(path))
        home = chain.held[-1]
        leaf = fg.join(home.final, parts[-1])
        try:
            if kind is None:
                kind = _kind_of(leaf)
            src = fg.open_source(leaf, kind, home)
        except BaseException:
            chain.close()
            raise
        src.chain, src._issuer = chain, self  # (_issuer: for cleanup only, never authority)
        self._issued[src.handle] = SourceBinding(
            self,
            src.identity.dos_path,
            list(parts[:-1]),
            src.name,
            src,
            src.handle,
            src.identity.key,
        )
        return src

    def _parts(self, path) -> list[str]:
        here = Path(os.path.abspath(path))
        try:
            rel = here.relative_to(Path(os.path.abspath(self.library)))
        except ValueError:
            # Another spelling of the same place (an 8.3 short name, say): compared by their
            # real forms. Only names the parts; the held chain still decides containment
            try:
                rel = safe_io.real_path(here).relative_to(safe_io.real_path(self.library))
            except ValueError, OSError:
                raise fg.FsRefused("unsafe-destination",
                                   f"{here} is outside the library") from None  # fmt: skip
        return [fg.check_part(p) for p in rel.parts]

    def archive_move(self, source, parts, *, name_policy=archive_names, precheck=None,
                     record: fg.RecordCtl | None = None, gap: fg.GapSession | None = None,
                     doc_id: str | None = None) -> MoveResult:  # fmt: skip
        return self._run(source, ["archive", *parts], name_policy, precheck, record, gap, doc_id)

    def place_by_handle(self, source, dest_dir, name: str, *, precheck=None,
                        record: fg.RecordCtl | None = None, gap: fg.GapSession | None = None,
                        doc_id: str | None = None) -> MoveResult:  # fmt: skip
        try:
            parts = self._parts(dest_dir)
        except fg.FsRefused as e:
            return MoveResult("refused", reason=e.reason, detail=e.detail)
        return self._run(source, parts, lambda _n: iter([name]), precheck, record, gap, doc_id)

    def _run(self, source, parts, name_policy, precheck, record, gap, doc_id) -> MoveResult:
        result = MoveResult("refused")
        opened_here = None
        try:
            if isinstance(source, fg.OpenedSource):
                src = source
            else:
                src = opened_here = self.open_source(source)
        except fg.SourceRedirected as e:
            return MoveResult("refused", reason="source-redirected", detail=(
                f"{e.detail}, so myLibrary won't move it into the archive: nothing was changed. "
                "Remove the link yourself if you no longer need it, or move the real files into "
                "the library first."))  # fmt: skip
        except fg.FsRefused as e:
            return MoveResult("refused", reason=e.reason, detail=e.detail)
        except FileNotFoundError as e:
            return MoveResult("refused", reason="changed", detail=f"{e.filename} isn't there")
        try:
            names = name_policy(src.name)
            _place_locked(self, src, parts, names, mode="place", rec=record, gap=gap,
                          precheck=precheck, result=result, doc_id=doc_id)  # fmt: skip
        finally:
            if opened_here is not None:
                close_source(opened_here)
        result.created_dirs = [Path(e.path) for e in result.effects
                               if e.kind == "created-dir" and e.confirmed]  # fmt: skip
        return result


def _binding(src: fg.OpenedSource, sess: Session) -> SourceBinding | None:
    """The binding `sess` itself issued for this exact handle, or None (never read from the
    source object: whatever a caller sets there proves nothing)."""
    return sess.binding_of(src)


def _forget(src: fg.OpenedSource) -> None:
    issuer = getattr(src, "_issuer", None)
    if issuer is not None and src.handle is not None:
        if (b := issuer._issued.get(src.handle)) is not None and b.source is src:
            del issuer._issued[src.handle]  # (a recycled handle value is never trusted)
            if b.authority is not None:
                b.authority.revoke()


def transfer_source(src: fg.OpenedSource):
    """Hand a source's handle to a consumer (cleanup_through_handle closes it): its binding,
    and a staged authority, end first; the source object forgets the handle."""
    _forget(src)
    handle, src.handle = src.handle, None
    return handle


def close_source(src: fg.OpenedSource) -> None:
    _forget(src)
    try:
        src.close()
    finally:
        chain = getattr(src, "chain", None)
        if chain is not None:
            chain.close()


def _kind_of(path: str) -> str:
    flags = ps.FLAG_OPEN_REPARSE_POINT | ps.FLAG_BACKUP_SEMANTICS
    try:
        h = fg._open(path, ps.FILE_READ_ATTRIBUTES, 7, ps.OPEN_EXISTING, flags)
    except ps.NativeError as e:
        if fg._not_found(e):
            raise FileNotFoundError(2, "not found", path) from None
        raise fg.FsRefused("identity-unverifiable", f"{fg.shown(path)}: {e}") from None
    try:
        ident = fg.identity(h)
    finally:
        fg._close(h)
    if ident.reparse:
        raise fg.SourceRedirected(f"{fg.shown(path)} is a link (or junction)")
    return "dir" if ident.is_dir else "file"


def _check_order(gap=None) -> None:
    """The public entry points take ARCHIVE_LOCK (and a scoped placement its DocTxnLock first):
    a caller holding LIVE_GAP or PRESERVATION_MAP, or passing a gap, would acquire them in
    reverse order. Refused before any lower-order lock is tried. A gap is reused only through
    a placement session that took ARCHIVE_LOCK first (Session.archive_move/place_by_handle)."""
    if _archive_owner["thread"] == threading.get_ident():  # (the more specific refusal: RL1)
        raise ReentrantPlacement("a placement is already running in this thread")
    if gap is not None:
        raise fg.LockOrderViolation(
            "a GapSession is passed only inside a placement session (ARCHIVE_LOCK first)"
        )
    if fg.holds_upper_locks():
        raise fg.LockOrderViolation("ARCHIVE_LOCK can't be taken while holding LIVE_GAP")


@contextmanager
def placement_session(library=None) -> Iterator[Session]:
    """ARCHIVE_LOCK (non-reentrant: a nested session in the owning thread raises
    ReentrantPlacement at once) and critical(), once. Refused (LockOrderViolation) in a thread
    that holds LIVE_GAP or PRESERVATION_MAP."""
    if _archive_owner["thread"] == threading.get_ident():
        raise ReentrantPlacement("a placement is already running in this thread")
    _check_order()
    library = Path(library) if library is not None else _default_library()
    with ARCHIVE_LOCK:
        _archive_owner["thread"] = threading.get_ident()
        fg.mark_archive_owner(True)
        try:
            with safe_io.critical(), fg.Operations(library) as ops:
                sess = Session(ops, library)
                try:
                    yield sess
                finally:
                    sess.open = False  # (its bindings are stale from now on)
                    for b in sess._issued.values():
                        if b.authority is not None:
                            b.authority.revoke()
                    sess._issued.clear()
        finally:
            fg.mark_archive_owner(False)
            _archive_owner["thread"] = None


@contextmanager
def _document_owner(library, doc_id: str | None, standalone: bool):
    """A scoped standalone placement owns its document's DocTxnLock for its whole lifecycle
    (before INTENT through retirement accounting), taken before ARCHIVE_LOCK: recovery's
    try_acquire then sees an active writer. Unscoped and transaction placements: nothing."""
    if not (doc_id and standalone):
        yield
        return
    library = Path(library) if library is not None else _default_library()
    with fg.Operations(library) as ops:
        with fg.DocTxnLock(ops, doc_id):
            yield


def archive_move(source, parts, *, name_policy=archive_names, precheck=None, record=None,
                 gap=None, library=None, doc_id=None) -> MoveResult:  # fmt: skip
    """Move `source` (a path inside the library) into archive/<parts>. Public: never with a
    `gap` (use a placement session for that), never in a thread holding LIVE_GAP."""
    _check_order(gap)
    try:
        with _document_owner(library, doc_id, record is None), placement_session(library) as s:
            return s.archive_move(source, parts, name_policy=name_policy, precheck=precheck,
                                  record=record, gap=gap, doc_id=doc_id)  # fmt: skip
    except PermissionError as e:  # a frozen library (safe_io.FrozenLocation)
        return MoveResult("refused", reason="unsafe-destination", detail=str(e))


def place_by_handle(source, dest_dir, name, *, precheck=None, record=None, gap=None,
                    library=None, doc_id=None) -> MoveResult:  # fmt: skip
    _check_order(gap)
    try:
        with _document_owner(library, doc_id, record is None), placement_session(library) as s:
            return s.place_by_handle(source, dest_dir, name, precheck=precheck, record=record,
                                     gap=gap, doc_id=doc_id)  # fmt: skip
    except PermissionError as e:
        return MoveResult("refused", reason="unsafe-destination", detail=str(e))


def check_destination(parts, *, source_volume: int | None = None,
                      library=None) -> DestinationReport:  # fmt: skip
    """Read-only: would archive/<parts> be a safe destination now?"""
    library = Path(library) if library is not None else _default_library()
    try:
        root = fg.HeldDir(str(library), follow=True)
    except (FileNotFoundError, fg.FsRefused) as e:
        return DestinationReport(False, getattr(e, "reason", "changed"), str(e))
    try:
        bound = ps.bind_local_ntfs(root.final)
        plan = fg.preflight_chain(root, ["archive", *parts])
        try:
            vols = {d.identity.vol64 for d in plan.held} | {bound.vol64}
            if source_volume is not None:
                vols.add(source_volume)
            if len(vols) != 1:
                return DestinationReport(False, "cross-volume", "another drive")
            return DestinationReport(True, missing=list(plan.missing))
        finally:
            plan.close()
    except ps.VolumeRefused as e:
        reason = "unsafe-destination" if e.reason == "unsafe-archive" else e.reason
        return DestinationReport(False, reason, e.detail)
    except fg.FsRefused as e:
        return DestinationReport(False, e.reason, e.detail)
    finally:
        root.close()


# --- the placement sequence -------------------------------------------------------------------


class _Stop(Exception):
    """Ends the sequence with the result already filled in."""


def _new_record(sess: Session, src: fg.OpenedSource, doc_id: str | None) -> fg.RecordCtl:
    op = fg.new_op()
    name = f"place-{doc_id}-{op}.json" if doc_id else f"place-{op}.json"
    data = {"format": fg.FORMAT, "op": op, "kind": "place", "state": "INTENT",
            "generated": [], "effects": [], "history": []}  # fmt: skip
    if doc_id:
        data["doc_id"] = doc_id
    return fg.RecordCtl(sess.ops, name, data)


def _next_numbers(rec: fg.RecordCtl, count: int) -> list[int]:
    used = [int(fg.GUARD_RE.match(e["name"])[2]) for e in rec.data.get("generated", [])
            if fg.GUARD_RE.match(e.get("name", ""))]  # fmt: skip
    start = max(used, default=0) + 1
    if start + count - 1 > 999:
        raise fg.FsRefused("changed", "too many guards for one record")
    return list(range(start, start + count))


def _publish(rec: fg.RecordCtl, result: MoveResult, moved: bool) -> None:
    try:
        rec.publish()
    except fg.RecordNotWritten as e:
        result.outcome = "uncertain" if moved else "refused"
        result.reason, result.record = "record", Path(fg.shown(rec.ops.path(rec.name)))
        result.detail = (f"the operation record couldn't be written ({e.outcome}); "
                         "it stopped here")  # fmt: skip
        result.observations["record_outcome"] = e.outcome
        result.observations["record_cleanup"] = e.cleanup
        raise _Stop() from None


def _merge(result: MoveResult, effects: list) -> None:
    for e in effects:
        if e not in result.effects:
            result.effects.append(e)


def _place_locked(sess: Session, src: fg.OpenedSource, parts: list[str], names, *, mode: str,
                  rec: fg.RecordCtl | None, gap: fg.GapSession | None, precheck,
                  result: MoveResult, doc_id: str | None) -> None:  # fmt: skip
    """The placement sequence (contract steps 1-9). Fills `result`; never raises for an
    outcome. mode "compensate" runs steps 1 and 4-9 for a return already announced by a
    durable COMPENSATION_INTENT; it never compensates again."""
    standalone = rec is None
    plan = guard = pinned = None
    gap_cm = None
    effects = result.effects
    try:
        # 1. Preflight, read-only
        try:
            bound = ps.bind_local_ntfs(sess.root.final)
        except ps.VolumeRefused as e:
            reason = "unsafe-destination" if e.reason == "unsafe-archive" else e.reason
            result.outcome, result.reason, result.detail = "refused", reason, (
                f"archive moves need the library on a local NTFS drive ({e.detail}): "
                "nothing was changed")  # fmt: skip
            raise _Stop() from None
        try:
            now = src.current()
        except ps.NativeError as e:
            _refuse(result, "identity-unverifiable", str(e))
        if not now.same(src.identity) or now.reparse:
            _refuse(result, "changed", "the object to move changed")
        binding = None
        if mode == "compensate":
            # The exceptional path: the object may be outside the library; it is bound to the
            # authoritative record instead, by its recorded identity and last verified place
            if not now.matches(rec.slot["source"]["identity"]):
                _refuse(result, "changed", "the object isn't the one the record names")
            if not fg.same_path(now.dos_path, rec.slot.get("last_verified") or ""):
                _refuse(result, "changed", "the object isn't where it was last verified")
        else:
            binding = _binding(src, sess)
            if binding is None:
                _refuse(
                    result,
                    "changed",
                    "the object wasn't opened by this placement session "
                    "inside the library, so it isn't moved: nothing was changed",
                )
            if not fg.same_path(now.dos_path, binding.location):
                _refuse(result, "changed", "the object isn't at its expected place")
            if binding.authority is not None:
                # One placement only: the exact record, install item and destination its
                # authority was bound to; consumed before any effect (Review Round 2 H5)
                names = list(itertools.islice(names, 2))
                auth = binding.authority
                fg.hook("staged:before_admission", authority=auth)
                # Admission, the ownership pin and consumption are one transition under the
                # ownership's lock (Review Round 4); from here the pin keeps the attempt held
                # through the placement's effect, and `finally` unpins it
                if mode != "place" or not auth.admit_and_pin(sess, src, rec, parts, names):
                    _refuse(result, "changed", "a staged copy is placed only by its own "
                            "replacement's install: nothing was changed")  # fmt: skip
                pinned = auth.attempt
                fg.hook("staged:admitted", authority=auth)
                names = iter(names)
        if rec is not None and rec.ops.key != sess.ops.key:
            _refuse(result, "record", "the operation record belongs to another library")
        for session in {id(g): g for g in (gap, getattr(rec, "gap", None)) if g}.values():
            try:
                session.authorize(sess.ops)  # the active session of this library, this thread
            except fg.GapOwnership as e:
                _refuse(result, "record", f"the LIVE_GAP session isn't this library's ({e})")
        if doc_id and standalone and fg._doc_owner.get((sess.ops.key, doc_id)) != (
                threading.get_ident()):  # fmt: skip
            _refuse(result, "busy", "a document's placement needs its transaction lock")
        try:
            plan = fg.preflight_chain(sess.root, parts, follow_first=parts[0] in ALIASES)
        except fg.FsRefused as e:
            _refuse(result, e.reason, e.detail)
        vols = {d.identity.vol64 for d in plan.held}
        if vols != {bound.vol64} or now.vol64 != bound.vol64:
            _refuse(result, "cross-volume", f"{fg.shown(now.dos_path)} is on a different drive "
                    "than the destination, so it can't be moved there safely: nothing was "
                    "changed")  # fmt: skip

        # 2. INTENT (a compensation's announcement is its durable COMPENSATION_INTENT)
        if mode == "place":
            if rec is None:
                # A standalone placement (scoped or not) owns LIVE_GAP from before its INTENT
                # through retirement accounting, so recovery in any process waits for it
                # (owner decision, 2026-11-30); the one session is reused throughout
                if gap is None:
                    gap_cm = fg.live_gap(sess.ops)
                    gap = gap_cm.__enter__()
                rec = _new_record(sess, src, doc_id)
            if gap is not None:
                rec.gap = gap
            guards = _next_numbers(rec, len(plan.missing) + 1)
            rec.plan_generated(fg.guard_name(rec.op, n) for n in guards)
            rec.slot.update({
                "source": {"identity": src.identity.as_record(), "kind": src.kind,
                           "name": binding.name, "parts": list(binding.home_parts),
                           "location": fg.shown(now.dos_path)},
                "destination": {"parts": list(parts), "planned_dirs": list(plan.missing),
                                "guards": guards, "attempts": []},
                "last_verified": fg.shown(now.dos_path), "escapes": [], "compensation": None,
            })  # fmt: skip
            rec.set_state("INTENT")
            _publish(rec, result, moved=False)
            result.record = Path(fg.shown(sess.ops.path(rec.name)))
            fg.hook("_after_intent", rec=rec)
        else:
            guards = rec.slot["compensation"]["guards"]

        # 3. LIVE_GAP for a library PDF's record (the caller's session, or one of our own)
        if rec.gap is None and fg.needs_gap(rec.name):
            gap_cm = fg.live_gap(sess.ops)
            rec.gap = gap_cm.__enter__()
        numbers = iter(guards)

        # 4. Missing folders, each recorded
        missing_guards = [next(numbers) for _ in plan.missing]
        try:
            fg.create_missing(plan, rec, missing_guards, effects)
        except fg.RecordNotWritten as e:
            _record_failed(result, rec, e, moved=False)
        except fg.FsRefused as e:
            _refuse(result, e.reason, e.detail)
        except fg.FsUncertain as e:
            _uncertain(result, rec, f"creating a folder: {e.detail}", moved=False)

        # 5. Guard the leaf
        try:
            guard = fg.DestGuard(plan.leaf, rec, next(numbers), effects)
        except fg.RecordNotWritten as e:
            _record_failed(result, rec, e, moved=False)
        except fg.FsRefused as e:
            _refuse(result, e.reason, e.detail)
        except fg.FsUncertain as e:
            _uncertain(result, rec, e.detail, moved=False)

        # 6-8. Choose a name, revalidate, announce, rename (183: the next name)
        leaf = plan.leaf
        for name in names:
            target = fg.join(leaf.final, name)
            if fg.exists_no_follow(target):  # (a link, even a dangling one, counts as taken)
                if mode == "compensate":
                    _refuse(result, "exists", f"{fg.shown(target)} is taken")
                continue
            fg.hook("_before_revalidate", plan=plan, src=src, target=target, guard=guard)
            try:
                plan.revalidate_all()
                if not src.current().same(src.identity):
                    raise fg.FsRefused("changed", "the object to move changed")
            except fg.FsRefused as e:
                _refuse(result, e.reason, e.detail)
            except ps.NativeError as e:
                _refuse(result, "identity-unverifiable", str(e))
            attempt = {"name": name, "path": fg.shown(target)}
            if mode == "compensate":
                rec.slot["compensation"]["attempts"].append(attempt)
            else:
                rec.slot["destination"]["attempts"].append(attempt)
                rec.set_state("FORWARD_ATTEMPTED")
            _publish(rec, result, moved=False)
            if precheck is not None:
                try:
                    precheck(src, target)
                except Exception as e:
                    _refused_unmoved(result, rec, src, "precheck", f"{type(e).__name__}: {e}",
                                     mode)  # fmt: skip
            fg.hook("_before_rename", plan=plan, src=src, target=target, guard=guard)
            try:
                fg.rename_by_handle(src, leaf, name)
            except fg.FsRefused as e:
                if e.reason == "exists" and mode == "place":
                    result.observations.setdefault("collisions", []).append(fg.shown(target))
                    continue
                _refused_unmoved(result, rec, src, e.reason, e.detail, mode)
            except fg.FsUncertain as e:
                unconfirmed = fg.Effect("rename", fg.shown(target), e.detail, confirmed=False)
                effects.append(unconfirmed)
                rec.add_effect(unconfirmed)
                _uncertain(result, rec, e.detail, moved=True)
            moved = fg.Effect("moved", fg.shown(target), confirmed=True)
            effects.append(moved)
            rec.add_effect(moved)
            fg.hook("_after_rename", plan=plan, src=src, target=target)
            break
        else:
            _refused_unmoved(result, rec, src, "exists", "every candidate name is taken", mode)

        # 9. The tripwire
        try:
            landed = fg.verify_landed(src, leaf, name)
        except fg.FsUncertain as e:
            _uncertain(result, rec, e.detail, moved=True)
        except fg.Escaped as esc:
            _escaped(sess, src, rec, guard, esc, mode, result)
            guard = None
            return
        rec.slot["last_verified"] = fg.shown(landed.dos_path)
        rec.set_state("FORWARD_VERIFIED" if mode == "place" else "RETURNED_VERIFIED")
        _publish(rec, result, moved=True)
        guard.release()
        guard = None
        result.outcome, result.reason = "moved", ""
        result.target = result.last_verified = Path(fg.shown(landed.dos_path))
        # The object's new home: a later placement in this session (a return) starts from
        # here, and its compensation would bring it back here
        src.name = name
        if mode == "place" and (issued := sess.binding_of(src)) is not None:
            issued.location, issued.home_parts, issued.name = landed.dos_path, list(parts), name
        if standalone and mode == "place":
            result.observations["_retire"] = rec
    except _Stop:
        pass
    finally:
        if pinned is not None:
            with pinned.lock:
                pinned.pinned = False
        try:
            if guard is not None:
                guard.release()
            if plan is not None:
                plan.close()
            _merge(result, effects)
            # A terminal standalone record retires once its guards are closed (a record that
            # lists a live guard is never removed while the guard still exists), and before
            # LIVE_GAP is released (retirement accounting is part of the owned lifecycle)
            if (done := result.observations.pop("_retire", None)) is not None and standalone:
                fg.hook("_before_retire", rec=done)
                _retire(sess, done, result)
        finally:
            if gap_cm is not None:
                gap_cm.__exit__(None, None, None)
                if rec is not None:
                    rec.gap = None


def _refuse(result: MoveResult, reason: str, detail: str) -> None:
    result.outcome, result.reason, result.detail = "refused", reason, detail
    raise _Stop()


def _record_failed(result, rec, e: fg.RecordNotWritten, moved: bool) -> None:
    result.outcome = "uncertain" if moved else "refused"
    result.reason, result.record = "record", Path(fg.shown(rec.ops.path(rec.name)))
    result.detail = f"the operation record couldn't be written ({e.outcome}); it stopped here"
    result.observations["record_outcome"] = e.outcome
    result.observations["record_cleanup"] = e.cleanup
    raise _Stop()


def _uncertain(result: MoveResult, rec: fg.RecordCtl, detail: str, moved: bool) -> None:
    """Stop with "uncertain"; announce UNRESOLVED (best effort: a failure is reported)."""
    result.outcome, result.reason = "uncertain", "uncertain"
    result.detail = f"{detail}; recovery is incomplete"
    result.record = Path(fg.shown(rec.ops.path(rec.name)))
    rec.set_state("UNRESOLVED")
    try:
        rec.publish()
    except fg.RecordNotWritten as e:
        result.observations["record_outcome"] = e.outcome
        result.observations["record_cleanup"] = e.cleanup
    raise _Stop()


def _refused_unmoved(result, rec, src, reason: str, detail: str, mode: str) -> None:
    """A definite refusal of the rename (or the precheck): verify the object by identity where
    it was, then REFUSED_UNMOVED (a compensation's refusal is left to its caller)."""
    try:
        now = src.current()
        where = rec.slot.get("last_verified") if mode == "compensate" else (
            rec.slot["source"]["location"])  # fmt: skip
        unmoved = now.same(src.identity) and fg.same_path(now.dos_path, where)
    except ps.NativeError:
        unmoved = False
    if not unmoved:
        _uncertain(result, rec, f"{detail}; the object couldn't be verified in place", False)
    result.outcome, result.reason, result.detail = "refused", reason, detail
    if mode == "place":
        rec.set_state("REFUSED_UNMOVED")
        _publish(rec, result, moved=False)
        result.observations["_retire"] = rec  # (after the guard is closed)
    raise _Stop()


def _escaped(sess, src, rec, guard, esc: fg.Escaped, mode: str, result: MoveResult) -> None:
    rec.slot["escapes"].append(esc.observed)
    try:  # where the object is now, read through its handle
        here = fg.shown(src.current().dos_path)
    except ps.NativeError:
        here = esc.observed
    rec.slot["last_verified"] = here
    result.exposure.append(Path(esc.observed))
    result.last_verified = Path(here)
    result.record = Path(fg.shown(rec.ops.path(rec.name)))
    if guard is not None:
        guard.release()
    if mode == "compensate":
        result.outcome, result.reason = "uncertain", "escaped"
        result.detail = "the return escaped too; recovery is incomplete"
        return  # (the caller announces UNRESOLVED; an escape is never compensated twice)
    rec.set_state("ESCAPE_OBSERVED")
    try:
        _publish(rec, result, moved=True)
        _compensate(sess, src, rec, result)
    except _Stop:
        pass


def _compensate(sess: Session, src, rec: fg.RecordCtl, result: MoveResult,
                retire: bool = True) -> None:  # fmt: skip
    """Guarded, non-recursive compensation after a durable COMPENSATION_INTENT."""
    fg.hook("_before_compensate", src=src, rec=rec)
    parts = list(rec.slot["source"]["parts"])
    guards = _next_numbers(rec, len(parts) + 1)
    rec.plan_generated(fg.guard_name(rec.op, n) for n in guards)
    rec.slot["compensation"] = {"target": rec.slot["source"]["location"], "parts": parts,
                                "name": rec.slot["source"]["name"], "guards": guards,
                                "attempts": []}  # fmt: skip
    rec.set_state("COMPENSATION_INTENT")
    _publish(rec, result, moved=True)
    rec.set_state("COMPENSATION_ATTEMPTED")
    _publish(rec, result, moved=True)
    back = MoveResult("refused")
    _place_locked(sess, src, parts, iter([rec.slot["source"]["name"]]), mode="compensate",
                  rec=rec, gap=rec.gap, precheck=None, result=back, doc_id=None)  # fmt: skip
    _merge(result, back.effects)
    result.exposure.extend(p for p in back.exposure if p not in result.exposure)
    result.observations["compensation"] = {"outcome": back.outcome, "reason": back.reason,
                                           "detail": back.detail}  # fmt: skip
    if back.reason == "record":
        # A publication failed inside the compensation: no further mutation at all; the
        # outcome and its cleanup evidence go up to the caller (and to the recovery pass)
        result.outcome, result.reason = "uncertain", "record"
        result.observations["record_outcome"] = back.observations.get("record_outcome")
        result.observations["record_cleanup"] = back.observations.get("record_cleanup")
        result.detail = (
            f"the compensation's operation record couldn't be written "
            f"({result.observations['record_outcome']}); recovery is incomplete"
        )
        raise _Stop()
    if back.outcome == "moved":
        rec.set_state("RETURNED_VERIFIED")
        _publish(rec, result, moved=True)
        result.outcome, result.reason = "refused", "escaped-returned"
        result.last_verified = back.target
        result.detail = exposure_statement(result.exposure, returned=True)
        if retire:  # (in recovery, only the pass's retirement procedure retires)
            result.record = None if _retire_quiet(sess, rec) else result.record
        return
    rec.set_state("UNRESOLVED")
    try:
        rec.publish()
    except fg.RecordNotWritten as e:
        result.observations["record_outcome"] = e.outcome
        result.observations["record_cleanup"] = e.cleanup
    result.outcome, result.reason = "uncertain", "escaped"
    result.detail = (exposure_statement(result.exposure, returned=False)
                     + "; recovery is incomplete")  # fmt: skip


def _retire(sess: Session, rec: fg.RecordCtl, result: MoveResult) -> None:
    if _retire_quiet(sess, rec):
        result.record = None
    else:
        result.observations["retirement"] = "left to recovery"


def _retire_quiet(sess: Session, rec: fg.RecordCtl) -> bool:
    if rec.slot is not rec.data or rec.gap is None:  # (a transaction's caller retires; and
        return False  # retirement happens only inside the LIVE_GAP session)
    try:
        return fg.retire_if_clean(sess.ops, rec.name, rec.gap)
    except OSError:
        return False


# --- recovery ---------------------------------------------------------------------------------


@dataclass
class RecoveryReport:
    messages: list = field(default_factory=list)
    resolved: list = field(default_factory=list)
    kept: list = field(default_factory=list)
    retired: list = field(default_factory=list)
    in_progress: list = field(default_factory=list)
    stopped: str = ""
    stop_outcome: str | None = None
    stop_cleanup: dict | None = None
    map: fg.MapReport | None = None
    mutations: int = 0


@dataclass
class RecoveryCtx:
    sess: Session
    ops: fg.Operations
    gap: fg.GapSession
    report: RecoveryReport
    # B46 Batch 2 (Round 4 C3): what a resolver keeps through the pass's remnant
    # reconciliation and retirement (its locks and held evidence), closed after the
    # retirement loop, inside LIVE_GAP; and per-record finalizers replacing the generic
    # retirement for that record. Standalone and T3 resolvers use neither.
    stack: ExitStack = field(default_factory=ExitStack)
    finalizers: dict = field(default_factory=dict)


REPLACEMENT_KEPT = ("a replacement operation record (an OCR or bookmarks transaction) was "
                    "found; this version doesn't carry those out yet, so it is kept as it is "
                    "and nothing was changed")  # fmt: skip


def recover(library=None, resolvers: dict | None = None) -> RecoveryReport:
    """One recovery pass (at start, before serving): for every record, under the lock order
    (its document's DocTxnLock by try_acquire: refused = an active writer, left alone), then
    ARCHIVE_LOCK, then LIVE_GAP: resolve it from verified current evidence; reconcile record
    remnants (at most one verdict-map publication); retire every resolved record whose
    associated remnants all have verdicts in the reread, published map. Repeatable."""
    _check_order()  # (DocTxnLock, ARCHIVE_LOCK and LIVE_GAP are all taken below, in order)
    resolvers = {"place": resolve_place, **(resolvers or {})}
    report = RecoveryReport()
    library = Path(library) if library is not None else _default_library()
    before = fg.PUBLICATIONS["count"]
    held_locks = []
    with fg.Operations(library) as probe:
        names = [n for n in probe.names() if fg.parse_record_name(n)]
        for doc in sorted({p.doc_id for n in names if (p := fg.parse_record_name(n)).doc_id}):
            lock = fg.DocTxnLock(probe, doc)
            if lock.try_acquire():  # refused: an active writer (its records are left alone)
                held_locks.append(lock)
        held_docs = {lock.doc_id for lock in held_locks}
        try:
            with placement_session(library) as sess, fg.live_gap(sess.ops) as gap:
                ctx = RecoveryCtx(sess, sess.ops, gap, report)
                with ctx.stack:
                    # Listed again now: an active unscoped writer owned LIVE_GAP until it was
                    # done
                    current = [n for n in sess.ops.names() if fg.parse_record_name(n)]
                    _recovery_pass(ctx, current, held_docs, resolvers)
        finally:
            for lock in held_locks:
                lock.release()
    report.mutations = fg.PUBLICATIONS["count"] - before
    return report


def _recovery_pass(ctx: RecoveryCtx, names: list[str], held_docs: set, resolvers) -> None:
    report, ops = ctx.report, ctx.ops
    resolved: set[str] = set()
    for name in names:
        parsed = fg.parse_record_name(name)
        if parsed.doc_id and parsed.kind != "rename" and parsed.doc_id not in held_docs:
            report.in_progress.append(name)
            report.messages.append(f"{name}: in progress (another writer holds its document)")
            continue
        data, status = ops.read(name)
        if status == "missing":  # listed under LIVE_GAP, gone before it was read: not retired
            report.kept.append(name)  # by the retirement procedure (which needs LIVE_GAP)
            report.messages.append(f"{name}: vanished without the retirement procedure; "
                                   "reported")  # fmt: skip
            continue
        problem = fg.validate_record(name, data, status)
        if problem:
            report.kept.append(name)
            report.messages.append(f"{name}: kept as it is ({problem}); not acted on")
            continue
        if fg.is_replacement(data):
            # B46 Batch 2: a replacement transaction's record goes only to its own resolver
            # (registered explicitly; none in production yet), never to the standalone one
            resolver = resolvers.get("replace")
            if resolver is None:
                report.kept.append(name)
                report.messages.append(f"{name}: {REPLACEMENT_KEPT}")
                continue
        else:
            resolver = resolvers.get(parsed.kind)
        if resolver is None:
            report.kept.append(name)
            report.messages.append(f"{name}: kept (no recovery for {parsed.kind} here)")
            continue
        try:
            outcome = resolver(ctx, name, data)
        except fg.RecordNotWritten as e:
            report.kept.append(name)
            report.stopped = f"{name}: a record write failed ({e.outcome}); the pass stopped"
            report.stop_outcome, report.stop_cleanup = e.outcome, e.cleanup
            report.messages.append(report.stopped)
            return
        if outcome == "resolved":
            resolved.add(name)
            report.resolved.append(name)
        else:
            report.kept.append(name)
    report.map = rmap = fg.reconcile_remnants(ops, ctx.gap, resolved)
    for remnant in rmap.pending:
        report.messages.append(f"{remnant}: unreadable now (pending evidence); kept, and the "
                               "records it may belong to aren't retired")  # fmt: skip
    for remnant in rmap.unverdicted:
        report.messages.append(f"{remnant}: no authoritative record explains it; kept, and "
                               "the records it may belong to aren't retired")  # fmt: skip
    if not rmap.authorizes:
        report.messages.append(f"{fg.MAP_NAME}: {rmap.status} {rmap.outcome or ''}: no "
                               "retirement in this pass")  # fmt: skip
        return
    current = ops.names()
    for name in sorted(resolved):
        remnants = fg.associated_remnants(ops, name, current)
        evidence = {r: fg.remnant_evidence(ops, r) for r in remnants}
        if all(r in rmap.verdicts and fg._matches(rmap.verdicts[r], evidence[r])
               for r in remnants):  # fmt: skip
            finalize = ctx.finalizers.get(name)
            if finalize is not None:  # (its own revalidation, then retirement: Round 4 C3)
                finalize(ctx)
                continue
            try:
                fg.retire_record(ops, name, ctx.gap)
                report.retired.append(name)
            except OSError as e:
                report.messages.append(f"{name}: couldn't be retired ({e}); kept")
        else:
            report.messages.append(f"{name}: resolved, retained until its remnants have "
                                   "verdicts")  # fmt: skip


def locate(identity: dict, candidates: list[str]) -> list[str]:
    """The candidate paths (distinct) whose object, read without following links, has this
    recorded identity."""
    return [path for path, _ in locate_with_identity(identity, candidates)]


def locate_with_identity(identity: dict, candidates: list[str]) -> list[tuple[str, fg.Identity]]:
    """locate(), with the identity read at each match (its link count included)."""
    found, seen = [], set()
    for path in candidates:
        if not path:
            continue
        key = os.path.normcase(path).casefold()
        if key in seen:
            continue
        seen.add(key)
        try:
            ev = fg.read_evidence(path) if os.path.isabs(path) else None
        except OSError, ps.NativeError:
            continue
        # Containment: the object is "at" a path only if its handle's final path is that path
        # (a path that runs through a link or junction reaches somewhere else)
        if (
            ev is not None
            and ev.identity.matches(identity)
            and fg.same_path(ev.identity.dos_path, path)
        ):
            found.append((path, ev.identity))
    return found


def unique_link(ident: fg.Identity) -> bool:
    """One candidate path is not one link: an object with another hard link anywhere (listed
    or not) can't be shown to be only where it was found, so recovery never settles it."""
    return ident.links == 1


def resolve_place(ctx: RecoveryCtx, name: str, data: dict, slot: dict | None = None) -> str:
    """Recovery of one placement (a place- record, or `slot` inside a transaction's record):
    exactly one identity match among every location the record allows decides; zero or
    several keep it UNRESOLVED. Returns "resolved" (terminal, verified now) or "kept"."""
    rec = fg.RecordCtl(ctx.ops, name, data, ctx.gap, slot)
    s = rec.slot
    if "source" not in s:  # an INTENT that never got its fields can't name an object
        return _mark_unresolved(rec)
    ident = s["source"]["identity"]
    original = s["source"]["location"]
    attempts = [a["path"] for a in (s.get("destination") or {}).get("attempts", [])]
    comp = s.get("compensation") or {}
    escapes = list(s.get("escapes", []))
    candidates = [original, *attempts, *escapes, comp.get("target"), s.get("last_verified")]
    found = locate_with_identity(ident, candidates)
    state = s.get("state")
    if len(found) != 1:
        return _mark_unresolved(rec)
    where, found_identity = found[0]
    fg.hook("recovery:after_locate", name=name, where=where)
    if not unique_link(found_identity):
        ctx.report.messages.append(f"{name}: the object at {where} has "
                                   f"{found_identity.links} links; kept")  # fmt: skip
        return _mark_unresolved(rec)
    settled = None
    if fg.same_path(where, original):
        settled = "RETURNED_VERIFIED" if escapes else "REFUSED_UNMOVED"
    elif any(fg.same_path(where, a) for a in attempts):
        settled = "FORWARD_VERIFIED"
    if settled is not None:
        held = hold_verified(where, s["source"]["kind"], ident)
        if held is None:  # changed, busy or another link since it was found
            ctx.report.messages.append(f"{name}: the object at {where} couldn't be held and "
                                       "verified again; kept")  # fmt: skip
            return _mark_unresolved(rec)
        try:
            return _settle(rec, settled, where, state, held, ident)
        finally:
            held.close()
    # Outside (an escape path): one guarded return, after a durable COMPENSATION_INTENT
    report = check_destination_parts(ctx.sess, s["source"]["parts"], s["source"]["name"])
    if report:
        ctx.report.messages.append(f"{name}: the object is at {where}; it can't be returned "
                                   f"now ({report}); kept")  # fmt: skip
        return _mark_unresolved(rec)
    try:
        src = fg.open_source(where, s["source"]["kind"])
    except (OSError, fg.FsRefused) as e:
        ctx.report.messages.append(f"{name}: {where} can't be opened ({e}); kept")
        return _mark_unresolved(rec)
    try:
        if not src.identity.matches(ident) or not unique_link(src.identity):
            return _mark_unresolved(rec)
        s["last_verified"] = fg.shown(src.identity.dos_path)
        if where not in s["escapes"]:
            s["escapes"].append(where)
        result = MoveResult("refused")
        try:
            _compensate(ctx.sess, src, rec, result, retire=False)
        except _Stop:
            pass
        if result.observations.get("record_outcome"):
            raise fg.RecordNotWritten(
                result.observations["record_outcome"],
                name,
                result.detail,
                result.observations.get("record_cleanup"),
            )
        if result.reason == "escaped-returned":
            return "resolved"
        return "kept"
    finally:
        src.close()


def check_destination_parts(sess: Session, parts: list[str], name: str) -> str:
    """Read-only: "" if the original slot could take the object back now, else why not."""
    try:
        plan = fg.preflight_chain(
            sess.root, parts, follow_first=bool(parts) and parts[0] in ALIASES
        )
    except fg.FsRefused as e:
        return e.reason
    try:
        if plan.missing:
            return "missing folder"
        if fg.exists_no_follow(fg.join(plan.leaf.final, name)):
            return "occupied"
        return ""
    finally:
        plan.close()


# The held check recovery and terminal admission share (one definition, in fsguard: it must
# not import safe_move): P5 open, then the recorded identity, the same final path, one link
hold_verified = fg.hold_verified
still_verified = fg.still_verified


def _settle(rec: fg.RecordCtl, final: str, where: str, state: str,
            held: fg.OpenedSource, identity: dict) -> str:  # fmt: skip
    """Publish the terminal state from the held, verified object (checked again just before
    the publication); a failed recheck keeps the record unresolved."""
    if state != final or not fg.same_path(rec.slot.get("last_verified") or "", where):
        fg.hook("recovery:before_settle_publish", where=where)
        if not still_verified(held, where, identity):
            return _mark_unresolved(rec)
        rec.slot["last_verified"] = where
        rec.set_state(final)
        rec.publish()
    return "resolved"


def _mark_unresolved(rec: fg.RecordCtl) -> str:
    if rec.slot.get("state") != "UNRESOLVED":
        rec.set_state("UNRESOLVED")
        rec.publish()
    return "kept"
