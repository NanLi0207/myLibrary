"""B46's filesystem-safety primitives (the shared contract, version 10): handle-bound identity,
held folders, guarded destinations, durable operation records, positive provenance of the files
myLibrary generates, the verdict map for record remnants, the retirement procedure, and the
locks that order them (LIVE_GAP with its thread-bound GapSession, DocTxnLock).

Every primitive acts through an open handle whose identity was checked, never through a
pathname looked up again. Anything that can't be verified is refused (FsRefused) or reported as
uncertain (FsUncertain, RecordNotWritten with its outcome); nothing here falls back to a plain
rename, copy or delete. Only a verified local NTFS volume is supported (platform_services P1).

Imports only safe_io and platform_services (contract: "Ownership"). Phase 0: no production
caller uses this module yet; the placement sequence is in safe_move.py.

Process-crash ordering is tested; power-loss durability rests on documented Windows semantics
and is not verified.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import platform_services as ps
import safe_io

FORMAT = 1


def _api():
    return ps.WIN  # looked up at each call: the tests' seam


# --- hook points for deterministic fault injection (tests only; empty in production) --------------

HOOKS: dict = {}


def hook(_point: str, **context) -> None:
    """Run the test hook registered under `_point`, if any (it may raise or block)."""
    if (action := HOOKS.get(_point)) is not None:
        action(**context)


# --- errors and effects (P8) ----------------------------------------------------------------------


class FsRefused(OSError):
    """A definite refusal: nothing was changed by the refused step. `reason` is one of
    MoveResult's reasons; `effects` lists what earlier steps did."""

    def __init__(self, reason: str, detail: str = "", effects: list | None = None):
        self.reason, self.detail, self.effects = reason, detail, list(effects or [])
        super().__init__(f"{reason}: {detail}" if detail else reason)


class SourceRedirected(FsRefused):
    """The object to move is a link or junction (or sits below a redirected folder)."""

    def __init__(self, detail: str = ""):
        super().__init__("source-redirected", detail)


class FsUncertain(OSError):
    """An OS call whose effect can't be established. `effects` lists confirmed effects."""

    def __init__(self, detail: str, effects: list | None = None):
        self.detail, self.effects = detail, list(effects or [])
        super().__init__(detail)


class Escaped(Exception):
    """P7: the moved object isn't where the rename put it; `observed` is where its handle says
    it is (read through the handle)."""

    def __init__(self, observed: str):
        self.observed = observed
        super().__init__(f"the object is at {observed}")


NOT_PUBLISHED, PUBLISHED_THEN_FAILED, UNCERTAIN = (
    "NOT_PUBLISHED", "PUBLISHED_THEN_FAILED", "UNCERTAIN",
)  # fmt: skip


class RecordNotWritten(OSError):
    """A P11 publication failed. `outcome` (NOT_PUBLISHED, PUBLISHED_THEN_FAILED, UNCERTAIN) is
    decided from evidence read after the failure; the caller makes no further mutation of its
    transaction and never assumes which state is durable (recovery reads the record)."""

    def __init__(self, outcome: str, name: str, detail: str, cleanup: dict | None = None):
        self.outcome, self.name, self.detail, self.cleanup = outcome, name, detail, cleanup
        super().__init__(f"{name}: {outcome} ({detail})")


class ReentrantGap(RuntimeError):
    """A thread that owns LIVE_GAP tried to acquire it again (P11o)."""


class GapOwnership(RuntimeError):
    """GapSession.publish from a closed session or from a thread that doesn't own it."""


class GapTimeout(TimeoutError):
    """LIVE_GAP or a DocTxnLock couldn't be acquired in time."""


class ReentrantLock(RuntimeError):
    """A thread tried to take a non-reentrant lock it already holds."""


class LockOrderViolation(RuntimeError):
    """A lock was requested out of the one global order (DocTxnLock, then ARCHIVE_LOCK, then
    LIVE_GAP, then PRESERVATION_MAP): refused before trying the lower-order lock, never left to
    wait (a wait in reverse order can stall valid operations until a timeout)."""


_archive_holders: set[int] = set()  # threads holding safe_move's ARCHIVE_LOCK (it tells us)


def mark_archive_owner(held: bool) -> None:
    """safe_move.placement_session reports ARCHIVE_LOCK here (fsguard never imports it)."""
    (_archive_holders.add if held else _archive_holders.discard)(threading.get_ident())


def holds_upper_locks() -> bool:
    """Whether this thread holds LIVE_GAP or PRESERVATION_MAP (for any library)."""
    me = threading.get_ident()
    return me in _gap_owner.values() or me in _map_owner.values()


def holds_archive_lock() -> bool:
    return threading.get_ident() in _archive_holders


class NotAdmitted(OSError):
    """P14: the PDF may not be served or backed up now; `reason` is "operations-damaged",
    "unresolved" or "changed"."""

    def __init__(self, reason: str, detail: str = ""):
        self.reason, self.detail = reason, detail
        super().__init__(f"{reason}: {detail}" if detail else reason)


@dataclass
class Effect:
    """One effect of an OS call: `confirmed` = the call returned success; `recorded` = a P11
    write containing it is durable. A result always carries every effect."""

    kind: str
    path: str
    detail: str = ""
    confirmed: bool = False
    recorded: bool = False

    def as_record(self) -> dict:
        return {"kind": self.kind, "path": self.path, "detail": self.detail,
                "confirmed": self.confirmed}  # fmt: skip


# --- paths ----------------------------------------------------------------------------------------


def shown(final: str) -> str:
    r"""A final path without its \\?\ prefix, for records and messages."""
    if final.startswith("\\\\?\\UNC\\"):
        return "\\\\" + final[8:]
    return final[4:] if final.startswith("\\\\?\\") else final


def join(final: str, name: str) -> str:
    return final.rstrip("\\") + "\\" + name


def same_path(a: str, b: str) -> bool:
    return os.path.normcase(shown(a)).casefold() == os.path.normcase(shown(b)).casefold()


_BAD_PART = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def check_part(part: str) -> str:
    """One path component as given to a chain: a plain name, never a separator, drive, '.',
    '..', or a name Windows would change (trailing dot or space)."""
    if not part or part in (".", "..") or _BAD_PART.search(part) or part[-1] in ". ":
        raise FsRefused("unsafe-destination", f"invalid path component {part!r}")
    return part


# --- identity (P2) --------------------------------------------------------------------------------


@dataclass(frozen=True)
class Identity:
    vol64: int
    file_id: bytes
    attributes: int
    reparse_tag: int
    size: int
    links: int
    delete_pending: bool
    is_dir: bool
    dos_path: str
    guid_path: str

    @property
    def key(self) -> tuple[int, bytes]:
        return self.vol64, self.file_id

    @property
    def reparse(self) -> bool:
        return bool(self.attributes & ps.ATTRIBUTE_REPARSE_POINT)

    def same(self, other) -> bool:
        return other is not None and self.key == other.key

    def as_record(self) -> dict:
        return {"vol64": f"{self.vol64:#018x}", "file_id128": self.file_id.hex()}

    def matches(self, recorded: dict | None) -> bool:
        return bool(recorded) and recorded_key(recorded) == self.key


def recorded_key(recorded: dict) -> tuple[int, bytes]:
    return int(recorded["vol64"], 16), bytes.fromhex(recorded["file_id128"])


def identity(handle) -> Identity:
    """P2: everything about the object behind `handle`, through the handle only."""
    api = _api()
    vol, fid = api.file_id_info(handle)
    attrs, tag = api.attribute_tag_info(handle)
    size, links, pending, is_dir = api.standard_info(handle)
    dos = api.final_path(handle, ps.VOLUME_NAME_DOS)
    guid = api.final_path(handle, ps.VOLUME_NAME_GUID)
    return Identity(vol, fid, attrs, tag, size, links, pending, is_dir, dos, guid)


def _close(handle) -> None:
    if handle is not None:
        _api().close_handle(handle)


def _open(path: str, access: int, share: int, disposition: int, flags: int):
    return _api().create_file(ps.long_path(path), access, share, disposition, flags)


def _not_found(e: OSError) -> bool:
    return getattr(e, "code", None) in ps.NOT_FOUND_ERRORS


def _busy(e: OSError) -> bool:
    return getattr(e, "code", None) == ps.ERROR_SHARING_VIOLATION


# --- cleanup states -------------------------------------------------------------------------------


def cleanup_through_handle(handle, path: str) -> dict:
    """Remove the object behind `handle` through that handle only: request deletion, confirm
    it is pending through the same handle, close, then check the last verified name is gone.
    Returns the four states; `removal` is "verified" only if all of them hold."""
    api = _api()
    states = {"requested": False, "pending_confirmed": False, "closed": False,
              "removal": "uncertain"}  # fmt: skip
    try:
        api.set_disposition(handle, True)
        states["requested"] = True
        states["pending_confirmed"] = api.standard_info(handle)[2]
    except OSError:
        pass
    try:
        api.close_handle(handle)
        states["closed"] = True
    except OSError:
        pass
    if all(states[k] is True for k in ("requested", "pending_confirmed", "closed")):
        if not exists_no_follow(path):
            states["removal"] = "verified"
    return states


def exists_no_follow(path: str) -> bool:
    """Whether a name exists (a link counts; nothing followed). Unknown answers count as
    present, so a caller never takes a failed query for absence."""
    flags = ps.FLAG_OPEN_REPARSE_POINT | ps.FLAG_BACKUP_SEMANTICS
    try:
        h = _open(path, 0, 7, ps.OPEN_EXISTING, flags)
    except OSError as e:
        return not _not_found(e)
    _close(h)
    return True


# --- held folders (P3) and chains (P4a/P4b) -------------------------------------------------------


class HeldDir:
    """P3: a folder held open (list + read attributes, share READ|WRITE, no DELETE share), so it
    can't be renamed or deleted while held. No reparse point is followed unless `follow` (only
    for the library root and top-level aliases). `final` is its final path from the handle."""

    def __init__(self, path: str, *, follow: bool = False, parent: HeldDir | None = None,
                 name: str | None = None):  # fmt: skip
        self.follow = follow
        flags = ps.FLAG_BACKUP_SEMANTICS | (0 if follow else ps.FLAG_OPEN_REPARSE_POINT)
        access = ps.FILE_LIST_DIRECTORY | ps.FILE_READ_ATTRIBUTES
        try:
            self.handle = _open(path, access, ps.SHARE_READ | ps.SHARE_WRITE,
                                ps.OPEN_EXISTING, flags)  # fmt: skip
        except ps.NativeError as e:
            if _not_found(e):
                raise FileNotFoundError(2, "not found", path) from None
            if _busy(e):
                raise FsRefused("busy", f"{shown(path)} is in use") from None
            raise FsRefused("identity-unverifiable", f"{shown(path)}: {e}") from None
        try:
            self.identity = identity(self.handle)
            if self.identity.reparse and not follow:
                raise FsRefused("unsafe-destination", f"{shown(path)} is a link or junction")
            if not self.identity.is_dir:
                raise FsRefused("unsafe-destination", f"{shown(path)} isn't a folder")
            if parent is not None and not follow:
                expected = join(parent.final, name)
                if not same_path(self.identity.dos_path, expected):
                    raise FsRefused(
                        "unsafe-destination", f"{shown(expected)} leads to another place"
                    )
        except ps.NativeError as e:
            self.close()
            raise FsRefused("identity-unverifiable", f"{shown(path)}: {e}") from None
        except BaseException:
            self.close()
            raise
        self.final = self.identity.dos_path

    def revalidate(self) -> None:
        """Through the handle: the same object, still a plain folder, at the same place."""
        try:
            now = identity(self.handle)
        except ps.NativeError as e:
            raise FsRefused("identity-unverifiable", f"{shown(self.final)}: {e}") from None
        if (
            not now.same(self.identity)
            or not now.is_dir
            or now.delete_pending
            or (now.reparse and not self.follow)
            or not same_path(now.dos_path, self.final)
        ):
            raise FsRefused("unsafe-destination", f"{shown(self.final)} changed")  # fmt: skip

    def close(self) -> None:
        handle, self.handle = getattr(self, "handle", None), None
        _close(handle)


@dataclass
class ChainPlan:
    """P4a's answer: the held existing components (root first) and the missing ones."""

    held: list[HeldDir]
    missing: list[str]
    parts: list[str]

    @property
    def leaf(self) -> HeldDir | None:
        return None if self.missing else self.held[-1]

    def revalidate_all(self) -> None:
        for d in self.held:
            d.revalidate()

    def close(self) -> None:
        for d in reversed(self.held[1:]):  # (the root belongs to the caller)
            d.close()


def preflight_chain(root: HeldDir, parts, *, follow_first: bool = False) -> ChainPlan:
    """P4a, read-only: hold every existing component below `root` and check each is the plain
    expected child (the first may be followed when `follow_first`: a top-level alias). Creates
    nothing, writes nothing."""
    parts = [check_part(p) for p in parts]
    held, cur = [root], root
    try:
        for i, part in enumerate(parts):
            hook("_before_hold", path=join(cur.final, part))
            try:
                nxt = HeldDir(join(cur.final, part), follow=follow_first and i == 0,
                              parent=cur, name=part)  # fmt: skip
            except FileNotFoundError:
                return ChainPlan(held, parts[i:], parts)
            held.append(nxt)
            cur = nxt
    except BaseException:
        ChainPlan(held, [], parts).close()
        raise
    return ChainPlan(held, [], parts)


def create_missing(plan: ChainPlan, rec: RecordCtl, guard_numbers, effects: list) -> None:
    """P4b: only after the record's durable INTENT lists every planned folder and guard. For
    each missing folder: guard the parent (P9), revalidate it, mkdir; the confirmed folder is
    appended to `effects` at once, then recorded (P11). Stops at the first failure."""
    numbers = iter(guard_numbers)
    while plan.missing:
        parent, name = plan.held[-1], plan.missing[0]
        guard = DestGuard(parent, rec, next(numbers), effects)
        try:
            parent.revalidate()
            target = join(parent.final, name)
            hook("_before_mkdir", parent=parent, path=target)
            try:
                os.mkdir(target if target.startswith("\\\\?\\") else ps.long_path(target))
            except FileExistsError:
                raise FsRefused("changed", f"{shown(target)} appeared meanwhile") from None
            except OSError as e:
                raise FsUncertain(f"creating {shown(target)}: {e}", effects) from None
            created = Effect("created-dir", shown(target), confirmed=True)
            effects.append(created)
            rec.add_effect(created)
            rec.publish()  # RecordNotWritten: stop; the folder stays reported as created
            plan.held.append(HeldDir(target, parent=parent, name=name))
            plan.missing.pop(0)
        finally:
            guard.release()


# --- guards (P9) ----------------------------------------------------------------------------------

GUARD_RE = re.compile(r"^\.myLibrary-guard-([0-9a-f]{32})-([0-9]{1,3})$")
TEMP_RE = re.compile(r"^\.myLibrary-tmp-([0-9a-f]{32})-([0-9]{1,3})\.tmp$")


def guard_name(op: str, n: int) -> str:
    return f".myLibrary-guard-{op}-{n}"


def temp_name(op: str, n: int) -> str:
    return f".myLibrary-tmp-{op}-{n}.tmp"


def is_generated_name(name: str) -> bool:
    return bool(GUARD_RE.match(name) or TEMP_RE.match(name))


class DestGuard:
    """P9: a hidden, DELETE_ON_CLOSE file held in a destination folder, so the folder can't be
    turned into a junction (145) while it exists; others can't delete or rename it (32). Relied
    on only after its final path, volume and GUARD_BOUND record are verified."""

    def __init__(self, leaf: HeldDir, rec: RecordCtl, n: int, effects: list):
        self.leaf, self.rec, self.handle, self.states = leaf, rec, None, None
        self.name = guard_name(rec.op, n)
        entry = rec.generated_entry(self.name)
        if entry is None:
            raise RuntimeError(f"guard {self.name} isn't listed in the durable INTENT")
        hook("_before_guard", leaf=leaf, name=self.name)
        path = join(leaf.final, self.name)
        flags = ps.FLAG_OPEN_REPARSE_POINT | ps.FLAG_DELETE_ON_CLOSE | ps.ATTRIBUTE_HIDDEN
        access = ps.GENERIC_READ | ps.DELETE | ps.SYNCHRONIZE
        try:
            self.handle = _open(path, access, ps.SHARE_READ, ps.CREATE_NEW, flags)
        except ps.NativeError as e:
            raise FsRefused("unsafe-destination", f"no guard in {shown(leaf.final)}: {e}") from None
        try:
            ident = identity(self.handle)
        except ps.NativeError as e:
            self._cleanup(path, effects, "guard")
            raise FsUncertain(f"guard identity: {e}", effects) from None
        self.path = ident.dos_path
        hook("_guard_created", guard=self, path=ident.dos_path)
        if not same_path(ident.dos_path, path) or ident.vol64 != leaf.identity.vol64:
            # The leaf was redirected before the guard existed: the (empty) guard landed
            # elsewhere. Detected before any payload; removed through its own handle only.
            states = self._cleanup(ident.dos_path, effects, "guard-outside")
            raise FsRefused(
                "unsafe-destination",
                f"{shown(leaf.final)} was redirected: an empty marker file was created at "
                f"{shown(ident.dos_path)} and its removal is {states['removal']}",
                effects,
            )
        try:
            leaf.revalidate()
        except FsRefused:
            self._cleanup(self.path, effects, "guard")
            raise
        effects.append(Effect("guard", shown(self.path), confirmed=True))
        entry.update(path=shown(self.path), identity=ident.as_record(), state="bound")
        if rec.slot.get("state") in (None, "INTENT", "GUARD_BOUND"):
            rec.set_state("GUARD_BOUND")  # (a compensation's guard keeps its durable state)
        try:
            rec.publish()
        except RecordNotWritten:
            self._cleanup(self.path, effects, "guard")
            raise
        hook("_after_guard", guard=self)

    def _cleanup(self, path: str, effects: list, kind: str) -> dict:
        handle, self.handle = self.handle, None
        self.states = cleanup_through_handle(handle, path)
        effects.append(Effect(kind, shown(path), json.dumps(self.states),
                              confirmed=self.states["removal"] == "verified"))  # fmt: skip
        return self.states

    def release(self) -> dict | None:
        if self.handle is None:
            return self.states
        states = self._cleanup(self.path, [], "guard")
        if (entry := self.rec.generated_entry(self.name)) is not None:
            entry["state"] = "closed" if states["removal"] == "verified" else "close-uncertain"
        return states


# --- sources (P5), the rename (P6) and the tripwire (P7) ------------------------------------------


class OpenedSource:
    """P5: an object about to be moved, opened so no other process can write, rename or delete
    it (share READ only, DELETE access, no reparse follow)."""

    def __init__(self, handle, kind: str, home: HeldDir | None, name: str, ident: Identity):
        self.handle, self.kind, self.home, self.name = handle, kind, home, name
        self.identity = ident

    @classmethod
    def open(cls, path: str, kind: str, home: HeldDir | None = None) -> OpenedSource:
        if kind == "dir":
            access = (ps.FILE_LIST_DIRECTORY | ps.FILE_READ_ATTRIBUTES | ps.DELETE
                      | ps.SYNCHRONIZE)  # fmt: skip
            flags = ps.FLAG_OPEN_REPARSE_POINT | ps.FLAG_BACKUP_SEMANTICS
        else:
            access = ps.GENERIC_READ | ps.DELETE | ps.SYNCHRONIZE
            flags = ps.FLAG_OPEN_REPARSE_POINT
        try:
            handle = _open(path, access, ps.SHARE_READ, ps.OPEN_EXISTING, flags)
        except ps.NativeError as e:
            if _not_found(e):
                raise FileNotFoundError(2, "not found", path) from None
            if _busy(e) or e.code == ps.ERROR_ACCESS_DENIED:
                raise FsRefused("busy", f"{shown(path)} is in use") from None
            raise FsRefused("identity-unverifiable", f"{shown(path)}: {e}") from None
        try:
            ident = identity(handle)
        except ps.NativeError as e:
            _close(handle)
            raise FsRefused("identity-unverifiable", f"{shown(path)}: {e}") from None
        if ident.reparse:
            _close(handle)
            raise SourceRedirected(f"{shown(path)} is a link (or junction)")
        if ident.is_dir != (kind == "dir"):
            _close(handle)
            raise FsRefused("changed", f"{shown(path)} isn't a {kind}")
        return cls(handle, kind, home, os.path.basename(shown(ident.dos_path)), ident)

    @classmethod
    def adopt(cls, handle, kind: str, home: HeldDir | None) -> OpenedSource:
        ident = identity(handle)
        return cls(handle, kind, home, os.path.basename(shown(ident.dos_path)), ident)

    def current(self) -> Identity:
        return identity(self.handle)

    def read_all(self) -> bytes:
        return _api().read_all(self.handle)

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.read_all()).hexdigest()

    def close(self) -> None:
        handle, self.handle = self.handle, None
        _close(handle)


open_source = OpenedSource.open


def still_verified(held: OpenedSource, path: str, identity: dict) -> bool:
    """The held object, read again through its handle: the recorded identity, the same final
    path (containment), and exactly one link (another hard link anywhere means it can't be
    shown to be only where it was found)."""
    try:
        now = held.current()
    except ps.NativeError:
        return False
    return now.matches(identity) and same_path(now.dos_path, path) and now.links == 1


def hold_verified(path: str, kind: str, identity: dict) -> OpenedSource | None:
    """Open the object at `path` with P5 (no other process can write, rename or delete it
    while held) and verify it through that handle (still_verified). None if any of that fails;
    the caller closes what it gets back. Recovery and terminal admission both use this."""
    try:
        held = open_source(path, kind)
    except OSError, FsRefused:
        return None
    if still_verified(held, path, identity):
        return held
    held.close()
    return None


DEFINITE = {
    ps.ERROR_ALREADY_EXISTS: "exists", ps.ERROR_FILE_EXISTS: "exists",
    ps.ERROR_NOT_SAME_DEVICE: "cross-volume", ps.ERROR_SHARING_VIOLATION: "busy",
    ps.ERROR_ACCESS_DENIED: "busy",
}  # fmt: skip


def rename_by_handle(src: OpenedSource, dest_leaf: HeldDir, name: str) -> None:
    """P6 (internal to the placement sequence only): rename through the source's own handle,
    never replacing, onto the held leaf's final path. Definite errors raise FsRefused;
    anything else raises FsUncertain."""
    target = join(dest_leaf.final, check_part(name))
    try:
        _api().set_rename(src.handle, ps.long_path(target))
    except ps.NativeError as e:
        if e.code in DEFINITE:
            raise FsRefused(DEFINITE[e.code], f"{shown(target)}: {e}") from None
        raise FsUncertain(f"rename to {shown(target)}: {e}") from None
    except Exception as e:
        raise FsUncertain(f"rename to {shown(target)}: {e}") from None


def verify_landed(src: OpenedSource, dest_leaf: HeldDir, name: str) -> Identity:
    """P7, a tripwire: the handle's final path and identity must be the target's."""
    try:
        now = src.current()
    except ps.NativeError as e:
        raise FsUncertain(f"the moved object can't be located: {e}") from None
    if not now.same(src.identity):
        raise FsUncertain("the handle no longer shows the bound object")
    if not same_path(now.dos_path, join(dest_leaf.final, name)):
        raise Escaped(shown(now.dos_path))
    return now


# --- evidence (P10) and stable reading (P12) ------------------------------------------------------


@dataclass
class Evidence:
    identity: Identity
    size: int
    sha256: str | None
    data: bytes | None = field(default=None, repr=False)


def read_evidence(path: str, *, keep_data: bool = False) -> Evidence:
    """P10: identity, and for files bytes and SHA-256, through a handle that takes no access
    away from anyone (share READ|WRITE|DELETE, no reparse follow). Raises NativeError (e.g. 32
    when another handle denies reads) or FileNotFoundError."""
    flags = ps.FLAG_OPEN_REPARSE_POINT | ps.FLAG_BACKUP_SEMANTICS
    try:
        h = _open(path, ps.GENERIC_READ, 7, ps.OPEN_EXISTING, flags)
    except ps.NativeError as e:
        if _not_found(e):
            raise FileNotFoundError(2, "not found", path) from None
        raise
    try:
        ident = identity(h)
        if ident.is_dir or ident.reparse:
            return Evidence(ident, ident.size, None)
        data = _api().read_all(h)
        return Evidence(ident, len(data), hashlib.sha256(data).hexdigest(),
                        data if keep_data else None)  # fmt: skip
    finally:
        _close(h)


class ChangedWhileReading(OSError):
    pass


class StableFile:
    def __init__(self, handle, ident: Identity):
        self.handle, self.identity, self.size = handle, ident, ident.size

    def read_all(self) -> bytes:
        return _api().read_all(self.handle)

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.read_all()).hexdigest()


@contextmanager
def stable_open(path: str):
    """P12: read a file whose content can't change while held: refused (32) while any writer
    has it open; while held, no new writer can open it. Identity and size are re-read through
    the same handle at the end and must be unchanged."""
    try:
        h = _open(path, ps.GENERIC_READ | ps.SYNCHRONIZE, ps.SHARE_READ | ps.SHARE_DELETE,
                  ps.OPEN_EXISTING, ps.FLAG_OPEN_REPARSE_POINT)  # fmt: skip
    except ps.NativeError as e:
        if _not_found(e):
            raise FileNotFoundError(2, "not found", path) from None
        raise
    try:
        ident = identity(h)
        if ident.reparse or ident.is_dir:
            raise ChangedWhileReading(f"{shown(path)} isn't a plain file")
        f = StableFile(h, ident)
        yield f
        end = identity(h)
        if not end.same(ident) or end.size != ident.size:
            raise ChangedWhileReading(f"{shown(path)} changed while it was read")
    finally:
        _close(h)


# --- the operations folder, record names and records ----------------------------------------------

DOC = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
OP = r"[0-9a-f]{32}"
RECORD_NAMES = [
    ("place", re.compile(rf"^place-(?:(?P<doc>{DOC})-)?(?P<op>{OP})\.json$")),
    ("remove", re.compile(rf"^remove-(?P<doc>{DOC})-(?P<op>{OP})\.json$")),
    ("marks-first-save", re.compile(rf"^marks-(?P<doc>{DOC})\.json$")),
    ("copy", re.compile(rf"^copy-(?P<op>{OP})\.json$")),
    ("rename", re.compile(rf"^rename-(?P<doc>{DOC})\.json$")),
]
MAP_NAME = "remnants.json"
LOCK_RE = re.compile(rf"^(?:doc-{DOC}|live-gap|preserved-originals)\.lock$")
REMNANT_RE = re.compile(r"^\.(?P<record>.+)\.(?P<hex>[0-9a-f]{32})\.tmp$")

STATES = {
    "place": {"INTENT", "GUARD_BOUND", "FORWARD_ATTEMPTED", "FORWARD_VERIFIED",
              "ESCAPE_OBSERVED", "COMPENSATION_INTENT", "COMPENSATION_ATTEMPTED",
              "RETURNED_VERIFIED", "UNRESOLVED", "REFUSED_UNMOVED"},
    "remove": {"INTENT", "RETIRING", "RETIRED", "MOVING", "MOVED_ALL", "CATALOG_REMOVING",
               "COMMITTED", "ROLLING_BACK", "ROLLED_BACK", "UNRESOLVED"},
    "copy": {"PREPARED", "TEMP_CREATED", "TEMP_BOUND", "WRITTEN_VERIFIED", "PUBLISH_ATTEMPTED",
             "PUBLISHED_VERIFIED", "CLEANUP_REQUESTED", "CLEANUP_VERIFIED", "UNRESOLVED"},
    "marks-first-save": {"PREPARED", "TEMP_CREATED", "TEMP_BOUND", "WRITTEN_VERIFIED",
                         "PRESERVE_ATTEMPTED", "ESCAPE_OBSERVED", "COMPENSATION_INTENT",
                         "COMPENSATION_ATTEMPTED", "PRESERVE_VERIFIED", "INSTALL_ATTEMPTED",
                         "INSTALL_VERIFIED", "ROLLBACK_ATTEMPTED", "ROLLBACK_VERIFIED",
                         "UNRESOLVED", "COMMITTED"},
}  # fmt: skip
TERMINAL = {"FORWARD_VERIFIED", "RETURNED_VERIFIED", "REFUSED_UNMOVED", "COMMITTED",
            "ROLLED_BACK", "PUBLISHED_VERIFIED", "CLEANUP_VERIFIED"}  # fmt: skip


@dataclass(frozen=True)
class RecordName:
    kind: str
    doc_id: str | None
    op: str | None


def parse_record_name(name: str) -> RecordName | None:
    for kind, pattern in RECORD_NAMES:
        if m := pattern.match(name):
            groups = m.groupdict()
            return RecordName(kind, groups.get("doc"), groups.get("op"))
    return None


def needs_gap(name: str) -> bool:
    """P11o: records concerning a library PDF (and the verdict map, which PDF admission reads)
    are published only while LIVE_GAP is owned."""
    if name == MAP_NAME:
        return True
    parsed = parse_record_name(name)
    return bool(parsed and parsed.doc_id and parsed.kind != "rename")


def new_op() -> str:
    return uuid.uuid4().hex


class Operations:
    """The library's held `.myLibrary/operations/` folder (created if missing, as a plain
    folder below the library root). Use as a context manager; closes its handles."""

    def __init__(self, library):
        self.library = Path(library)
        safe_io._refuse_frozen(self.library / ".myLibrary" / "operations")
        self.root = HeldDir(str(self.library), follow=True)
        try:
            plan = preflight_chain(self.root, [".myLibrary", "operations"])
            while plan.missing:
                parent = plan.held[-1]
                target = join(parent.final, plan.missing[0])
                try:
                    os.mkdir(target)
                except FileExistsError:
                    pass
                plan.held.append(HeldDir(target, parent=parent, name=plan.missing[0]))
                plan.missing.pop(0)
            self.chain = plan
            self.held = plan.held[-1]
        except BaseException:
            self.root.close()
            raise
        self.final = self.held.final
        self.key = os.path.normcase(shown(self.final)).casefold()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self) -> None:
        if getattr(self, "chain", None):
            self.chain.close()
            self.chain = None
        self.root.close()

    def path(self, name: str) -> str:
        return join(self.final, name)

    def names(self) -> list[str]:
        return sorted(os.listdir(ps.long_path(self.final)))

    def read(self, name: str) -> tuple[dict | None, str]:
        """(data, "ok"), (None, "missing"), (None, "damaged") or (None, "unreadable"). A
        record held exclusively for the microseconds of its publication is waited for. The
        one reader of authoritative records and the verdict map (recovery, admission,
        provenance, reconciliation, retirement): decoded strictly (safe_io.strict_loads), so a
        repeated key at any depth or NaN/Infinity is "damaged", never a parser's choice.
        Remnant content is not read here (remnant_evidence keeps v10's own reading)."""
        for attempt in range(safe_io.TRIES):
            try:
                ev = read_evidence(self.path(name), keep_data=True)
            except FileNotFoundError:
                return None, "missing"
            except ps.NativeError as e:
                if _busy(e) and attempt < safe_io.TRIES - 1:
                    time.sleep(0.01 * (attempt + 1))
                    continue
                return None, "unreadable"
            if ev.data is None:
                return None, "damaged"
            try:
                data = safe_io.strict_loads(ev.data.decode("utf-8"))
            except ValueError:  # (UnicodeDecodeError included)
                return None, "damaged"
            return (data, "ok") if isinstance(data, dict) else (None, "damaged")
        return None, "unreadable"

    def open_lock(self, name: str):
        """A lock file of this folder (created if missing), opened for byte-range locking."""
        if not LOCK_RE.match(name):
            raise ValueError(name)
        path = self.path(name)
        h = _open(path, ps.GENERIC_READ | ps.GENERIC_WRITE, ps.SHARE_READ | ps.SHARE_WRITE,
                  ps.OPEN_ALWAYS, ps.FLAG_OPEN_REPARSE_POINT)  # fmt: skip
        try:
            ident = identity(h)
            if ident.reparse or ident.is_dir or not same_path(ident.dos_path, path):
                raise FsRefused("unsafe-destination", f"lock file {name} isn't plain")
        except BaseException:
            _close(h)
            raise
        return h

    def flush_folder(self) -> None:
        h = _open(self.final, ps.GENERIC_WRITE, 7, ps.OPEN_EXISTING, ps.FLAG_BACKUP_SEMANTICS)
        try:
            _api().flush(h)
        finally:
            _close(h)


def encode(data: dict) -> bytes:
    return json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8")


# --- P11: durable publication ---------------------------------------------------------------------

PUBLICATIONS = {"count": 0}  # (tests: every successful publication and retirement counts)


def _p11_publish(ops: Operations, name: str, data: bytes) -> None:
    """P11's lifecycle in the held operations folder. Raises RecordNotWritten(outcome)."""
    if not (name == MAP_NAME or parse_record_name(name)):
        raise ValueError(f"not a record name: {name}")
    api = _api()
    tmp = f".{name}.{uuid.uuid4().hex}.tmp"
    tmp_path, target = ops.path(tmp), ops.path(name)
    access = ps.GENERIC_READ | ps.GENERIC_WRITE | ps.DELETE | ps.SYNCHRONIZE
    try:
        handle = _open(tmp_path, access, 0, ps.CREATE_NEW, ps.FLAG_OPEN_REPARSE_POINT)  # 1
    except OSError as e:
        raise RecordNotWritten(NOT_PUBLISHED, name, f"temp not created: {e}") from None
    step = "create"
    try:
        tmp_ident = identity(handle)
        hook("p11:after_create", name=name, tmp=tmp_path)
        step = "disposition"
        api.set_disposition(handle, True)  # 2
        hook("p11:after_disposition", name=name, tmp=tmp_path)
        step = "write"
        api.write_all(handle, data)  # 3
        api.flush(handle)
        hook("p11:after_write", name=name, tmp=tmp_path)
        step = "clear"
        api.set_disposition(handle, False)  # 4
        hook("p11:after_clear", name=name, tmp=tmp_path)
    except BaseException as e:
        states = cleanup_through_handle(handle, tmp_path)
        if isinstance(e, KeyboardInterrupt | SystemExit):
            raise
        raise RecordNotWritten(NOT_PUBLISHED, name, f"failed at {step}: {e}", states) from None
    try:  # 5
        hook("p11:rename", name=name, tmp=tmp_path)
        api.set_rename_ex(
            handle,
            ps.long_path(target),
            ps.RENAME_FLAG_REPLACE_IF_EXISTS | ps.RENAME_FLAG_POSIX_SEMANTICS,
        )
    except ps.NativeError as e:
        outcome = _after_rename_failure(handle, tmp_ident, tmp_path, target)
        if outcome == NOT_PUBLISHED:
            states = cleanup_through_handle(handle, tmp_path)
            raise RecordNotWritten(NOT_PUBLISHED, name, f"rename refused: {e}", states) from None
        _close_quietly(handle)
        raise RecordNotWritten(outcome, name, f"rename: {e}") from None
    except BaseException as e:
        _close_quietly(handle)  # an exception with an unknown effect: no cleanup
        if isinstance(e, KeyboardInterrupt | SystemExit):
            raise
        raise RecordNotWritten(UNCERTAIN, name, f"rename raised: {e}") from None
    # Published: from here on nothing is ever done to this object but closing the handle
    try:
        hook("p11:after_rename", name=name, tmp=tmp_path)
        ops.flush_folder()  # 6
        hook("p11:after_flush", name=name, tmp=tmp_path)
        back = api.read_all(handle)  # 7
        if back != data:
            raise OSError("read-back differs")
    except BaseException as e:
        outcome = PUBLISHED_THEN_FAILED if _is_at(handle, tmp_ident, target) else UNCERTAIN
        _close_quietly(handle)
        if isinstance(e, KeyboardInterrupt | SystemExit):
            raise
        raise RecordNotWritten(outcome, name, f"after publication: {e}") from None
    try:
        api.close_handle(handle)
    except OSError:
        pass
    PUBLICATIONS["count"] += 1


def _close_quietly(handle) -> None:
    try:
        _api().close_handle(handle)
    except OSError:
        pass


def _is_at(handle, tmp_ident: Identity, target: str) -> bool:
    try:
        if same_path(_api().final_path(handle, ps.VOLUME_NAME_DOS), target):
            return True
        return read_evidence(target).identity.same(tmp_ident)
    except Exception:
        return False


def _after_rename_failure(handle, tmp_ident: Identity, tmp_path: str, target: str) -> str:
    """The outcome of a definite error from step 5, from evidence read now."""
    try:
        final = _api().final_path(handle, ps.VOLUME_NAME_DOS)
        try:
            at_target = read_evidence(target).identity
        except FileNotFoundError:
            at_target = None
    except Exception:
        return UNCERTAIN
    if same_path(final, target) or (at_target is not None and at_target.same(tmp_ident)):
        return PUBLISHED_THEN_FAILED
    return NOT_PUBLISHED if same_path(final, tmp_path) else UNCERTAIN


# --- LIVE_GAP and its GapSession (P11o) -----------------------------------------------------------

_gap_locks: dict[str, threading.Lock] = {}
_gap_owner: dict[str, int] = {}
_registry_lock = threading.Lock()
GAP_WAIT = 120.0  # seconds
GAP_ACQUISITIONS = {"count": 0}


def _gap_lock(key: str) -> threading.Lock:
    with _registry_lock:
        return _gap_locks.setdefault(key, threading.Lock())


def owns_gap(ops: Operations) -> bool:
    return _gap_owner.get(ops.key) == threading.get_ident()


_SESSION_TOKEN = object()  # only live_gap() can make a GapSession
_active_sessions: dict[str, GapSession] = {}


class GapSession:
    """The proof of owning LIVE_GAP, made only by live_gap() after both locks (in-process and
    OS) are held, registered as the folder's one active session, bound to the acquiring thread.
    `publish` never acquires anything; every lock-owned helper checks `authorize`."""

    def __init__(self, ops: Operations, _token=None):
        if _token is not _SESSION_TOKEN:
            raise GapOwnership("a GapSession is made only by live_gap()")
        self.ops, self.owner, self.open = ops, threading.get_ident(), True

    def authorize(self, ops: Operations | None = None) -> None:
        """Raise GapOwnership unless this is the exact active session of its operations folder,
        still open, used by its owning thread while that thread holds LIVE_GAP, and (when
        given) for the same operations folder."""
        if not self.open:
            raise GapOwnership("this GapSession is closed")
        if threading.get_ident() != self.owner:
            raise GapOwnership("this GapSession belongs to another thread")
        if (_active_sessions.get(self.ops.key) is not self
                or _gap_owner.get(self.ops.key) != self.owner):  # fmt: skip
            raise GapOwnership("this GapSession isn't the active owner of LIVE_GAP")
        if ops is not None and ops.key != self.ops.key:
            raise GapOwnership("this GapSession belongs to another operations folder")

    def publish(self, name: str, data: dict | bytes) -> None:
        self.authorize()
        _p11_publish(self.ops, name, data if isinstance(data, bytes) else encode(data))


def require_gap(gap, ops: Operations) -> None:
    """For lock-owned helpers (reconciliation, the validator): `gap` must authorize `ops`."""
    if not isinstance(gap, GapSession):
        raise GapOwnership("a GapSession from live_gap() is required")
    gap.authorize(ops)


def _poll_lock(api, handle, deadline: float) -> bool:
    while not api.try_lock(handle):
        if time.monotonic() > deadline:
            return False
        time.sleep(0.005)
    return True


@contextmanager
def live_gap(ops: Operations, timeout: float | None = None):
    """Acquire LIVE_GAP (the in-process lock, then the OS lock on live-gap.lock) and yield a
    GapSession bound to this thread. A thread that already owns it gets ReentrantGap."""
    if owns_gap(ops):
        raise ReentrantGap("this thread already owns LIVE_GAP")
    if threading.get_ident() in _map_owner.values():
        raise LockOrderViolation("LIVE_GAP comes before PRESERVATION_MAP, never after it")
    deadline = time.monotonic() + (GAP_WAIT if timeout is None else timeout)
    lock = _gap_lock(ops.key)
    if not lock.acquire(timeout=max(0.0, deadline - time.monotonic())):
        raise GapTimeout("LIVE_GAP is held by another thread")
    session, handle, locked = None, None, False
    api = _api()
    try:
        handle = ops.open_lock("live-gap.lock")
        locked = _poll_lock(api, handle, deadline)
        if not locked:
            raise GapTimeout("LIVE_GAP is held by another process")
        GAP_ACQUISITIONS["count"] += 1
        _gap_owner[ops.key] = threading.get_ident()
        session = GapSession(ops, _SESSION_TOKEN)
        _active_sessions[ops.key] = session
        yield session
    finally:
        if session is not None:
            session.open = False
            if _active_sessions.get(ops.key) is session:
                del _active_sessions[ops.key]
            _gap_owner.pop(ops.key, None)
        try:
            if locked:
                api.unlock(handle)
        finally:
            try:
                _close(handle)
            finally:
                lock.release()


_map_locks: dict[str, threading.Lock] = {}
_map_owner: dict[str, int] = {}


@contextmanager
def preservation_map(ops: Operations, timeout: float | None = None):
    """PRESERVATION_MAP, the last level of the lock order (after LIVE_GAP): the in-process lock,
    then the OS lock on preserved-originals.lock, for the read-modify-write of
    .myLibrary/preserved-originals.json (B47). Not reentrant."""
    if _map_owner.get(ops.key) == threading.get_ident():
        raise ReentrantLock("this thread already holds PRESERVATION_MAP")
    deadline = time.monotonic() + (GAP_WAIT if timeout is None else timeout)
    with _registry_lock:
        lock = _map_locks.setdefault(ops.key, threading.Lock())
    if not lock.acquire(timeout=max(0.0, deadline - time.monotonic())):
        raise GapTimeout("PRESERVATION_MAP is held by another thread")
    handle, locked = None, False
    api = _api()
    try:
        handle = ops.open_lock("preserved-originals.lock")
        locked = _poll_lock(api, handle, deadline)
        if not locked:
            raise GapTimeout("PRESERVATION_MAP is held by another process")
        _map_owner[ops.key] = threading.get_ident()
        yield
    finally:
        _map_owner.pop(ops.key, None)
        try:
            if locked:
                api.unlock(handle)
        finally:
            try:
                _close(handle)
            finally:
                lock.release()


def durable_record(ops: Operations, name: str, data: dict | bytes) -> None:
    """P11o (a): publish a record. A PDF-scoped one acquires LIVE_GAP itself, which raises
    ReentrantGap in a thread that already owns it; others publish without it."""
    if needs_gap(name):
        if owns_gap(ops):
            raise ReentrantGap(f"{name} needs LIVE_GAP, which this thread already owns")
        with live_gap(ops) as gap:
            gap.publish(name, data)
        return
    _p11_publish(ops, name, data if isinstance(data, bytes) else encode(data))


class RecordCtl:
    """One operation record being written. A placement inside a transaction writes its own
    state into `slot` (an item of the transaction's record); every publication writes the
    whole record, through the caller's GapSession when one is given."""

    def __init__(self, ops: Operations, name: str, data: dict, gap: GapSession | None = None,
                 slot: dict | None = None):  # fmt: skip
        self.ops, self.name, self.data, self.gap = ops, name, data, gap
        self.slot = data if slot is None else slot
        self._effects: list[Effect] = []

    @property
    def op(self) -> str:
        return self.data["op"]

    def sub(self, slot: dict) -> RecordCtl:
        view = RecordCtl(self.ops, self.name, self.data, self.gap, slot)
        view._effects = self._effects
        return view

    def generated_entry(self, name: str) -> dict | None:
        for entry in self.data.setdefault("generated", []):
            if entry.get("name") == name:
                return entry
        return None

    def plan_generated(self, names) -> None:
        for n in names:
            if self.generated_entry(n) is None:
                self.data["generated"].append({"name": n, "kind": "guard", "path": None,
                                               "identity": None, "state": "planned"})  # fmt: skip

    def add_effect(self, effect: Effect) -> None:
        self._effects.append(effect)
        self.data.setdefault("effects", []).append(effect.as_record())

    def set_state(self, state: str) -> None:
        self.slot["state"] = state
        self.data.setdefault("history", []).append([state, time.time()])

    def publish(self) -> None:
        if self.gap is not None:
            self.gap.authorize(self.ops)  # (the session must be this record's library's)
            self.gap.publish(self.name, self.data)
        else:
            durable_record(self.ops, self.name, self.data)
        for effect in self._effects:
            effect.recorded = True


def retire_record(ops: Operations, name: str, gap: GapSession) -> None:
    """Retirement step 7: delete the record file through a verified handle, then flush the
    folder. Raises OSError on any doubt (the record then stays). Only while LIVE_GAP is owned
    (`gap`, the retirement procedure's one extra lock): every reader that holds LIVE_GAP (PDF
    admission, recovery) then never sees a legitimate retirement half-way, so a record that
    vanishes while such a reader looks at it was not retired by this procedure."""
    require_gap(gap, ops)
    path = ops.path(name)
    h = _open(path, ps.DELETE | ps.FILE_READ_ATTRIBUTES, 7, ps.OPEN_EXISTING,
              ps.FLAG_OPEN_REPARSE_POINT)  # fmt: skip
    try:
        ident = identity(h)
        if ident.reparse or ident.is_dir or not same_path(ident.dos_path, path):
            raise FsRefused("changed", f"{name} isn't a plain record file")
    except BaseException:
        _close(h)
        raise
    states = cleanup_through_handle(h, path)
    if states["removal"] != "verified":
        raise FsUncertain(f"retiring {name}: {states}")
    ops.flush_folder()
    PUBLICATIONS["count"] += 1


def associated_remnants(ops: Operations, name: str, names: list[str] | None = None) -> list:
    return [n for n in (ops.names() if names is None else names)
            if (m := REMNANT_RE.match(n)) and m["record"] == name]  # fmt: skip


def retire_if_clean(ops: Operations, name: str, gap: GapSession) -> bool:
    """Run time: a transaction in its terminal state retires at once (inside its LIVE_GAP
    session) if its record has no associated remnants; otherwise retirement is left to
    recovery."""
    if associated_remnants(ops, name):
        return False
    retire_record(ops, name, gap)
    return True


# --- DocTxnLock (P13) -----------------------------------------------------------------------------

_doc_locks: dict[tuple[str, str], threading.Lock] = {}
_doc_owner: dict[tuple[str, str], int] = {}


class DocTxnLock:
    """P13: an in-process lock plus an OS byte-range lock on doc-<doc_id>.lock. try_acquire()
    without waiting tells an active owner (refused) from a crashed one (granted: the OS
    releases the byte lock at process death)."""

    def __init__(self, ops: Operations, doc_id: str):
        if not re.fullmatch(DOC, doc_id):
            raise ValueError(doc_id)
        self.ops, self.doc_id, self.key = ops, doc_id, (ops.key, doc_id)
        with _registry_lock:
            self.lock = _doc_locks.setdefault(self.key, threading.Lock())
        self.handle = None

    def try_acquire(self) -> bool:
        return self._acquire(0.0)

    def acquire(self, timeout: float | None = None) -> None:
        # (GAP_WAIT read now, not when this was defined: the configured wait applies)
        if not self._acquire(GAP_WAIT if timeout is None else timeout):
            raise GapTimeout(f"document {self.doc_id} is busy")

    def _acquire(self, timeout: float) -> bool:
        if holds_archive_lock() or holds_upper_locks():
            raise LockOrderViolation("a document's lock comes before ARCHIVE_LOCK and LIVE_GAP")
        if _doc_owner.get(self.key) == threading.get_ident():
            raise ReentrantLock(f"this thread already holds the lock of {self.doc_id}")
        deadline = time.monotonic() + timeout
        got = self.lock.acquire(timeout=timeout) if timeout > 0 else self.lock.acquire(False)
        if not got:
            return False
        try:
            self.handle = self.ops.open_lock(f"doc-{self.doc_id}.lock")
            if not _poll_lock(_api(), self.handle, deadline):
                _close(self.handle)
                self.handle = None
                self.lock.release()
                return False
        except BaseException:
            if self.handle is not None:
                _close(self.handle)
                self.handle = None
            self.lock.release()
            raise
        _doc_owner[self.key] = threading.get_ident()
        return True

    def release(self) -> None:
        if self.handle is None:
            return
        _doc_owner.pop(self.key, None)
        try:
            _api().unlock(self.handle)
        finally:
            try:
                _close(self.handle)
            finally:
                self.handle = None
                self.lock.release()

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc):
        self.release()


# --- the verdict map and remnant reconciliation ---------------------------------------------------


def read_map(ops: Operations) -> tuple[dict, str]:
    """The authoritative verdict map (absent = empty): (entries, "ok"/"missing"/"damaged"/
    "unreadable"). A map that can't be read is never treated as empty."""
    data, status = ops.read(MAP_NAME)
    if status == "missing":
        return {}, "missing"
    if status != "ok":
        return {}, status
    entries = data.get("verdicts")
    if data.get("format") != FORMAT or not isinstance(entries, dict):
        return {}, "damaged"
    if not all(isinstance(k, str) and REMNANT_RE.match(k) and _valid_verdict(v)
               for k, v in entries.items()):  # fmt: skip
        return {}, "damaged"  # (a malformed entry is never read as a verdict, nor as absent)
    return entries, "ok"


def _valid_verdict(v) -> bool:
    return (isinstance(v, dict) and valid_identity(v)
            and isinstance(v.get("size"), int) and not isinstance(v["size"], bool)
            and v["size"] >= 0 and _is(v.get("sha256"), _HEX64)
            and v.get("verdict") == "unpublished-superseded"
            and isinstance(v.get("record"), str))  # fmt: skip


def remnant_evidence(ops: Operations, name: str) -> dict | None:
    """Identity, size and SHA-256 of a remnant read through P10 now; None if unreadable."""
    try:
        ev = read_evidence(ops.path(name), keep_data=True)
    except OSError, ps.NativeError:
        return None
    if ev.sha256 is None:
        return None
    entry = {**ev.identity.as_record(), "size": ev.size, "sha256": ev.sha256}
    try:  # (v10's remnant reading, not the strict authoritative decoder: a remnant is never
        # authority itself; its content only may name an op, and unparseable names none)
        content = json.loads(ev.data.decode("utf-8"))
        entry["content_op"] = content.get("op") if isinstance(content, dict) else None
    except ValueError:
        entry["content_op"] = None
    return entry


def _matches(entry: dict, evidence: dict | None) -> bool:
    return bool(evidence) and all(entry.get(k) == evidence[k]
                                  for k in ("vol64", "file_id128", "size", "sha256"))  # fmt: skip


@dataclass
class MapReport:
    verdicts: dict
    status: str
    published: bool = False
    outcome: str | None = None
    pending: list = field(default_factory=list)  # unreadable: no verdict (pending-evidence)
    unverdicted: list = field(default_factory=list)  # readable, but nothing establishes one

    @property
    def authorizes(self) -> bool:
        """Whether this pass may retire records on the strength of the published map."""
        return self.status in ("ok", "missing") and self.outcome is None


def reconcile_remnants(ops: Operations, gap: GapSession, resolved: set[str]) -> MapReport:
    """One reconciliation inside the pass's GapSession: reread the authoritative map; keep each
    entry whose remnant still matches its identity, size and hash (also after its governing
    record was legitimately retired); grant `unpublished-superseded` only from independent
    authoritative evidence (rule 4): the governing committed record is in `resolved` (resolved
    and its final state verified in this pass) and the remnant, if it parses, names its op; a
    verdict-map temp once the authoritative map validates. Publishes at most once, and only if
    the verdict set changed; then rereads."""
    require_gap(gap, ops)
    entries, status = read_map(ops)
    if status not in ("ok", "missing"):
        return MapReport(entries, status)
    names = ops.names()
    report = MapReport({}, status)
    new = {}
    for name in names:
        m = REMNANT_RE.match(name)
        if not m:
            continue
        evidence = remnant_evidence(ops, name)
        if evidence is None:
            report.pending.append(name)
            continue
        if name in entries and _matches(entries[name], evidence):
            new[name] = entries[name]
            continue
        record = m["record"]
        verdict = None
        if record == MAP_NAME:
            verdict = "unpublished-superseded"  # its governing record is the map, which reads
        elif parse_record_name(record) is not None and record in resolved:
            governing, _ = ops.read(record)
            op = governing.get("op") if governing else None
            if evidence["content_op"] in (None, op):
                verdict = "unpublished-superseded"
        if verdict is None:
            report.unverdicted.append(name)
            continue
        evidence.pop("content_op", None)
        new[name] = {**evidence, "record": record, "verdict": verdict}
    if new != entries:
        hook("map:before_publish", new=new)
        try:
            gap.publish(MAP_NAME, {"format": FORMAT, "verdicts": new})
            report.published = True
        except RecordNotWritten as e:
            report.outcome = e.outcome
            report.verdicts, report.status = read_map(ops)
            return report
    report.verdicts, report.status = read_map(ops)
    return report


def remnant_vetoes(ops: Operations, verdicts: dict, names: list[str]) -> list[tuple[str, str]]:
    """(remnant, scope) for every remnant without a matching verdict: scope is a document id,
    "global" (unknown scope, or a verdict-map temp) or "operation" (a known non-PDF record)."""
    out = []
    for name in names:
        m = REMNANT_RE.match(name)
        if not m:
            continue
        if name in verdicts and _matches(verdicts[name], remnant_evidence(ops, name)):
            continue
        parsed = parse_record_name(m["record"])
        if m["record"] == MAP_NAME or parsed is None:
            out.append((name, "global"))
        elif parsed.doc_id:
            out.append((name, parsed.doc_id))
        else:
            out.append((name, "operation"))
    return out


# --- validation of records, the scoped validator and PDF admission (P14) --------------------------


_HEX16 = re.compile(r"^0x[0-9a-f]{16}$")
_HEX32 = re.compile(r"^[0-9a-f]{32}$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


def _is(value, pattern) -> bool:
    return isinstance(value, str) and bool(pattern.match(value))


def _state_in(value, allowed) -> bool:
    """A state field is a string from `allowed` (a list or dict is never hashed into a set
    test: malformed input gets a controlled refusal, not a TypeError)."""
    return isinstance(value, str) and value in allowed


def valid_identity(d) -> bool:
    """A recorded identity: {"vol64": "0x<16 hex>", "file_id128": "<32 hex>"}."""
    return isinstance(d, dict) and _is(d.get("vol64"), _HEX16) and _is(d.get("file_id128"), _HEX32)


def digest(obj) -> str:
    """The SHA-256 a record keeps of exact catalog evidence (a row, a tombstone entry)."""
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode("utf-8")).hexdigest()


def _strs(value) -> bool:
    return isinstance(value, list) and all(isinstance(x, str) for x in value)


def _attempts(value) -> bool:
    return isinstance(value, list) and all(
        isinstance(a, dict) and isinstance(a.get("name"), str) and isinstance(a.get("path"), str)
        for a in value
    )


def check_place_slot(s: dict) -> str:
    """Empty if a placement's own fields (a place- record, or a transaction item's slot) are
    complete for its state; otherwise what is missing."""
    state = s.get("state")
    if not _state_in(state, STATES["place"]):
        return "unknown placement state"
    src, dest = s.get("source"), s.get("destination")
    if not (
        isinstance(src, dict)
        and valid_identity(src.get("identity"))
        and src.get("kind") in ("file", "dir")
        and isinstance(src.get("name"), str)
        and _strs(src.get("parts"))
        and isinstance(src.get("location"), str)
    ):
        return "incomplete source"
    if not (
        isinstance(dest, dict)
        and _strs(dest.get("parts"))
        and _strs(dest.get("planned_dirs"))
        and _attempts(dest.get("attempts"))
    ):
        return "incomplete destination"
    if not (isinstance(s.get("last_verified"), str) and _strs(s.get("escapes"))):
        return "incomplete location evidence"
    if state in ("FORWARD_ATTEMPTED", "FORWARD_VERIFIED") and not dest["attempts"]:
        return f"{state} without an attempted name"
    if state == "ESCAPE_OBSERVED" and not s["escapes"]:
        return "ESCAPE_OBSERVED without an escape path"
    comp = s.get("compensation")
    needs_comp = state in ("COMPENSATION_INTENT", "COMPENSATION_ATTEMPTED") or (
        state == "RETURNED_VERIFIED" and s["escapes"]
    )
    if needs_comp and not (
        isinstance(comp, dict)
        and isinstance(comp.get("target"), str)
        and _strs(comp.get("parts"))
        and isinstance(comp.get("name"), str)
        and _attempts(comp.get("attempts"))
    ):
        return f"{state} without compensation evidence"
    return ""


def _check_generated(data: dict) -> str:
    entries = data.get("generated", [])
    if not isinstance(entries, list):
        return "malformed generated list"
    for entry in entries:
        if not (
            isinstance(entry, dict)
            and isinstance(entry.get("name"), str)
            and (entry.get("identity") is None or valid_identity(entry["identity"]))
            and (entry.get("path") is None or isinstance(entry["path"], str))
        ):
            return "malformed generated entry"
    return ""


REMOVE_TOMBSTONED = {"RETIRED", "MOVING", "MOVED_ALL", "CATALOG_REMOVING", "COMMITTED"}
REMOVE_ALL_MOVED = {"MOVED_ALL", "CATALOG_REMOVING", "COMMITTED"}
# A document's complete candidate set (document_removal.candidate_places), each with its one
# kind: every remove- record accounts for each exactly once, moved ("items") or verified absent
# ("absent", with its library-relative place); the binding of places to the document is
# checked by the T3 resolver (document_removal._binding_problem), which knows the library
REMOVE_KINDS = {"pdf": "file", "notes": "dir", "examples": "dir"}
REMOVE_CANDIDATES = tuple(REMOVE_KINDS)
ITEM_STATES = {
    "PENDING", "MOVE_ATTEMPTED", "MOVED_VERIFIED", "RETURN_ATTEMPTED", "RETURNED_VERIFIED",
    "UNRESOLVED",
}  # fmt: skip


def _check_item(it) -> str:
    if not (
        isinstance(it, dict)
        and isinstance(it.get("key"), str)
        and it.get("kind") in ("file", "dir")
        and _strs(it.get("parts"))
        and isinstance(it.get("source"), str)
        and _strs(it.get("home_parts"))
        and isinstance(it.get("name"), str)
        and valid_identity(it.get("identity"))
        and _state_in(it.get("state"), ITEM_STATES)
        and isinstance(it.get("placement"), dict)
        and isinstance(it.get("return"), dict)
        and (it.get("target") is None or isinstance(it["target"], str))
    ):
        return "incomplete item evidence"
    for slot in (it["placement"], it["return"]):
        if slot and (problem := check_place_slot(slot)):
            return f"item {it['key']}: {problem}"
    return ""


def _check_absent(items: list, absent) -> str:
    if not isinstance(absent, list):
        return "no absent-candidate list"
    for it in items:
        if REMOVE_KINDS.get(it["key"]) != it["kind"]:
            return f"item {it['key']} isn't a removal candidate of its kind"
    for a in absent:
        if not (
            isinstance(a, dict)
            and a.get("key") in REMOVE_KINDS
            and a.get("kind") == REMOVE_KINDS[a["key"]]
            and _strs(a.get("rel"))
            and len(a["rel"]) >= 2
            and isinstance(a.get("source"), str)
            and a["source"]
        ):
            return "incomplete absent-candidate evidence"
    keys = [it["key"] for it in items] + [a["key"] for a in absent]
    if sorted(keys) != sorted(REMOVE_CANDIDATES):
        return "the candidates moved and absent aren't exactly the complete set"
    return ""


def _check_remove(data: dict) -> str:
    """T3's record (B46 section 4): exact catalog evidence, every item's identity and state,
    the tombstone from RETIRED on, and archived targets from MOVED_ALL on."""
    state = data["state"]
    cat = data.get("catalog")
    if not (
        isinstance(cat, dict)
        and isinstance(cat.get("row"), dict)
        and _is(cat.get("row_sha256"), _HEX64)
        and cat["row_sha256"] == digest(cat["row"])
    ):
        return "no exact catalog row evidence"
    if not isinstance(data.get("event"), str):
        return "no event"
    items = data.get("items")
    if not isinstance(items, list):
        return "no items"
    for it in items:
        if problem := _check_item(it):
            return problem
    # Every record accounts for the complete candidate set, moved or verified absent (empty
    # items: a row-only removal); there is no form without the absent list
    if problem := _check_absent(items, data.get("absent")):
        return problem
    tomb = data.get("tombstone")
    if state in REMOVE_TOMBSTONED or tomb is not None:
        if not (
            isinstance(tomb, dict)
            and isinstance(tomb.get("entry"), dict)
            and tomb["entry"].get("doc_id") == data.get("doc_id")
            and tomb["entry"].get("event") == data["event"]
            and _is(tomb.get("sha256"), _HEX64)
            and tomb["sha256"] == digest(tomb["entry"])
        ):
            return f"{state} without exact tombstone evidence"
    if state in REMOVE_ALL_MOVED:
        for it in items:
            if it["state"] != "MOVED_VERIFIED" or not it.get("target") or not it["placement"]:
                return f"{state} without archived evidence for {it['key']}"
    return ""


def validate_record(name: str, data: dict | None, status: str) -> str:
    """Empty if the record is valid and complete for its kind and state; otherwise why it can't
    be trusted (it then fails closed like damage)."""
    parsed = parse_record_name(name)
    if parsed is None:
        return "unknown name"
    if status != "ok":
        return status
    if parsed.kind == "rename":
        return "" if data.get("op") == "rename" and data.get("id") == parsed.doc_id else "malformed"
    if data.get("format") != FORMAT or data.get("kind") != parsed.kind:
        return "unknown format"
    if not _state_in(data.get("state"), STATES[parsed.kind]):
        return "unknown state"
    if not _is(data.get("op"), _HEX32) or (parsed.op and data["op"] != parsed.op):
        return "op differs from name"
    if parsed.doc_id and data.get("doc_id") != parsed.doc_id:
        return "document differs from name"
    if problem := _check_generated(data):
        return problem
    if parsed.kind == "place":
        return check_place_slot(data)
    if parsed.kind == "remove":
        return _check_remove(data)
    live = data.get("live")
    if live is not None and not (
        isinstance(live, dict)
        and isinstance(live.get("path"), str)
        and valid_identity(live.get("identity"))
    ):
        return "malformed live evidence"
    return ""


def removal_settled(data: dict, catalog, root: HeldDir | None = None) -> bool:
    """A COMMITTED removal is settled only from verified evidence, never from its state label or
    a missing row alone: the row absent, the exact recorded tombstone present, and every archived
    item held at its recorded target with its identity, final path and one link (recovery's own
    held check, hold_verified), held through the decision. `catalog` answers
    has(doc_id), has_tombstone(entry) and binds(data, root) (every candidate the record
    accounts for is the recorded document's, each archived target the one its placement
    evidence names; with the library's held `root`, also on the document's archive leaf)."""
    if catalog is None or data.get("state") != "COMMITTED" or _check_remove(data):
        return False
    # Every archived object is held (P5) and verified as recovery verifies it (identity, final
    # path at the bound target, one link) before the catalog evidence is read, and checked
    # again through the same handles just before the answer: nothing can move, gain a link or
    # be replaced under the decision. Every handle is closed whatever the outcome.
    held = []
    try:
        for it in data["items"]:
            h = hold_verified(it["target"], it["kind"], it["identity"])
            if h is None:
                return False
            held.append((h, it))
        if not catalog.binds(data, root):
            return False
        if catalog.has(data["doc_id"]) or not catalog.has_tombstone(data["tombstone"]["entry"]):
            return False
        return all(still_verified(h, it["target"], it["identity"]) for h, it in held)
    except Exception:
        return False
    finally:
        for h, _it in held:
            h.close()


def _occupant_record(parsed: RecordName, data: dict, catalog, root=None) -> bool | None:
    """Whether a valid record of the document lets its PDF be served: True/False, or None when
    that depends on the live occupant (a terminal record naming the allowed identity)."""
    if parsed.kind == "remove":
        return removal_settled(data, catalog, root)
    if _state_in(data.get("state"), TERMINAL) and (data.get("live") or {}).get("identity"):
        return None
    return False


def check_operations(ops: Operations, gap: GapSession, doc_id: str | None, *,
                     catalog=None) -> list[dict]:  # fmt: skip
    """The scoped validator (inside LIVE_GAP). With a doc_id: P14's check for that document;
    with None: the backup's operations check (every document). Raises NotAdmitted. Returns
    the document's records whose verdict depends on the live occupant (P14 checks those after
    its open)."""
    require_gap(gap, ops)
    names = ops.names()
    pending = []
    for name in names:
        if LOCK_RE.match(name) or name == MAP_NAME or REMNANT_RE.match(name):
            continue
        data, status = ops.read(name)
        # (a record that vanished since the listing, while this reader holds LIVE_GAP, wasn't
        # retired by the retirement procedure, which runs only inside LIVE_GAP: "missing" is a
        # problem like any other, and the veto stays)
        problem = validate_record(name, data, status)
        if problem:
            raise NotAdmitted("operations-damaged", f"{name}: {problem}")
        parsed = parse_record_name(name)
        if doc_id is None:  # the backup: no unresolved record, no unsettled document
            if data.get("state") == "UNRESOLVED" or (
                parsed.doc_id and not _occupant_record(parsed, data, catalog, ops.root)
            ):
                raise NotAdmitted("unresolved", name)
        elif parsed.doc_id == doc_id:
            verdict = _occupant_record(parsed, data, catalog, ops.root)
            if verdict is False:
                raise NotAdmitted("unresolved", name)
            if verdict is None:
                pending.append(data)
    verdicts, status = read_map(ops)
    if status not in ("ok", "missing"):
        raise NotAdmitted("operations-damaged", f"{MAP_NAME}: {status}")
    for remnant, scope in remnant_vetoes(ops, verdicts, names):
        if scope == "global" or doc_id is None or scope == doc_id:
            raise NotAdmitted("operations-damaged" if scope == "global" else "unresolved",
                              f"remnant {remnant}")  # fmt: skip
    return pending


@contextmanager
def admitted_pdf_open(ops: Operations, doc_id: str, path: str, *, expect: Identity | None = None,
                      catalog=None):  # fmt: skip
    """P14: the only way the PDF route and the backup open a library PDF. Under LIVE_GAP: the
    scoped validator, then stable_open inside the lock, then the occupant check. The lock is
    released after the open; the handle stays valid for reading."""
    stack = None
    with live_gap(ops) as gap:
        pending = check_operations(ops, gap, doc_id, catalog=catalog)
        stack = stable_open(path)
        f = stack.__enter__()
        try:
            for data in pending:
                if not f.identity.matches(data["live"]["identity"]):
                    raise NotAdmitted("unresolved", "the PDF isn't the one its record allows")
            if expect is not None and not f.identity.same(expect):
                raise NotAdmitted("changed", "the PDF isn't the one the inventory saw")
        except BaseException:
            stack.__exit__(None, None, None)
            raise
    try:
        yield f
    except BaseException as e:
        stack.__exit__(type(e), e, e.__traceback__)
        raise
    else:
        stack.__exit__(None, None, None)


# --- positive provenance of generated files (backup classification) -------------------------------


@dataclass
class Classification:
    kind: str  # "proven", "ordinary", "vanished", "refused"
    is_dir: bool = False
    size: int = 0
    detail: str = ""


def classify_generated(ops: Operations, path: str) -> Classification:
    """For a name matching the generated-name grammar, before any other type or metadata query:
    "proven" only if an active, valid record lists this exact path with the identity recorded
    from its creating handle and the object now there has it; "ordinary" if it exists and isn't
    proven; "vanished" if it isn't found when opened (the caller re-inventories); "refused" if
    it can't be opened for another reason or a record that might claim it can't be read."""
    flags = ps.FLAG_OPEN_REPARSE_POINT | ps.FLAG_BACKUP_SEMANTICS
    try:
        h = _open(path, ps.FILE_READ_ATTRIBUTES, 7, ps.OPEN_EXISTING, flags)
    except ps.NativeError as e:
        if _not_found(e):
            return Classification("vanished")
        return Classification("refused", detail=f"{shown(path)} can't be opened: {e}")
    try:
        ident = identity(h)
    except ps.NativeError as e:
        return Classification("refused", detail=f"{shown(path)}: {e}")
    finally:
        _close(h)
    ordinary = Classification("ordinary", ident.is_dir, ident.size)
    if ident.is_dir or ident.reparse:
        return ordinary
    for name in ops.names():
        if LOCK_RE.match(name) or name == MAP_NAME or REMNANT_RE.match(name):
            continue
        data, status = ops.read(name)
        if validate_record(name, data, status):  # (vanished meanwhile: refused, retried later)
            return Classification("refused", detail=f"record {name} can't be read ({status})")
        for entry in data.get("generated") or []:
            if (entry.get("path") and same_path(entry["path"], ident.dos_path)
                    and ident.matches(entry.get("identity"))):  # fmt: skip
                return Classification("proven", False, ident.size)
    return ordinary
