"""B46 Batch 2, R4 extended (Implementation Review Rounds 1 and 2): every reachable record
publication of each scenario (commit, rollback, compensation and refused-unmoved, UNRESOLVED,
recovery, dormant T1 reconciliation; Round 2: recovery's T1 reconciliation, recovery's
compensation of the preserve and of the install, the replacement's remnant-map publication
before retirement) fails once, under each RecordNotWritten outcome. After the failure
nothing unauthorized happens (no rename, deletion, catalog write, reconciliation or retirement);
then recovery settles or keeps the record, and a further pass changes nothing."""

import json
import os

import catalog
import fsguard as fg
import pdf_replacement as pr
import pytest
import safe_move as sm
from fsguard_support import kill, lp, ops_dir
from test_batch2_kill import run_until
from test_pdf_replacement_txn import (
    NAME,
    ORIGINAL,
    _occupy_install,
    archived,
    live_or_none,
    rebuilt,
    record,
    records,
    recover,
    register,
    run,
)

OUTCOMES = ["NOT_PUBLISHED", "PUBLISHED_THEN_FAILED", "UNCERTAIN"]


def clear_hooks() -> None:
    # (fg.HOOKS is process-global: a scenario's hooks must never leak into the next run)
    for k in [k for k in fg.HOOKS if k.startswith(("replace:", "_"))]:
        fg.HOOKS.pop(k, None)


@pytest.fixture(autouse=True)
def no_leaked_hooks():
    clear_hooks()
    yield
    clear_hooks()


def fresh(root):
    lib = root / "lib"
    (lp(lib) / "books").mkdir(parents=True)
    (lp(lib) / "books" / NAME).write_bytes(ORIGINAL)
    return lib


def objects(lib) -> list[bytes]:
    return [b for b in [live_or_none(lib)] if b is not None] + list(archived(lib).values())


# --- scenarios: (setup(lib) -> None, act(lib) -> None) ------------------------------------------


def s_commit(lib):
    register(lib)
    return lambda: run(lib)


def s_rollback(lib):
    register(lib)
    _occupy_install(lib, then_free=True)
    return lambda: run(lib)


def s_unresolved(lib):
    register(lib)
    _occupy_install(lib, then_free=False)
    return lambda: run(lib)


def s_compensation(lib, monkeypatch):
    register(lib)
    real = fg.verify_landed
    calls = {"n": 0}

    def tripwire(src, leaf, name):
        landed = real(src, leaf, name)
        calls["n"] += 1
        if calls["n"] == 1:  # the preserve escapes; its compensation returns it: unmoved
            raise fg.Escaped(fg.shown(landed.dos_path))
        return landed

    monkeypatch.setattr(fg, "verify_landed", tripwire)
    return lambda: run(lib)


def s_recovery(lib):
    register(lib)
    kill(run_until(lib, "txn", "_after_rename", "", 1))  # P2: recovery rolls back, settles
    return lambda: recover(lib)


def s_t1(lib):
    register(lib)
    (lp(lib) / "books" / "incoming.pdf").write_bytes(b"%PDF-1.4 a better copy\n")

    def act():
        return pr.replace_live_pdf(lib, lib / "catalog.csv", lib / "books" / NAME, "t1",
                                   incoming=lib / "books" / "incoming.pdf",
                                   validate=lambda a, b: "b" * 64,
                                   t1_after={"pages": "42"})  # fmt: skip

    return act


def s_recovery_t1(lib):
    """Recovery's T1 reconciliation: the transaction killed right after INSTALLED (catalog
    pending); recovery authorizes, writes the catalog, verifies and settles."""
    register(lib)
    (lp(lib) / "books" / "incoming.pdf").write_bytes(T1_COPY)
    kill(run_until(lib, "t1", "replace:after_installed", "", 1))
    assert record(lib)["reconcile"]["catalog"]["state"] == "pending"
    return lambda: recover(lib)


def s_recovery_compensation(lib):
    """Recovery's own first compensation of the preserve's escape (killed before it)."""
    register(lib)
    kill(run_until(lib, "escape-preserve", "_before_compensate", "", 1))
    return lambda: recover(lib)


def s_recovery_install_compensation(lib):
    """Recovery's compensation of the install's escape (the owner gone: killed before it)."""
    register(lib)
    kill(run_until(lib, "escape-install", "_before_compensate", "", 1))
    return lambda: recover(lib)


def s_remnant_map(lib):
    """A committed replacement retained by an associated remnant: recovery publishes the
    verdict map (once) before it retires the record."""
    register(lib)

    def remnant(txn, **_):
        (ops_dir(lib) / f".{txn.rec.name}.{'c' * 32}.tmp").write_bytes(b"")

    fg.HOOKS["replace:before_retire"] = remnant
    assert run(lib).kind == "committed"
    fg.HOOKS.pop("replace:before_retire")
    assert records(lib)
    return lambda: recover(lib)


def s_binding_refused(lib, monkeypatch):
    """Round 3 High 1: the staged authority's binding refused before the install starts; the
    original is returned by the guarded rollback through legal records."""
    register(lib)

    def refused(self, rec, item):
        self.revoke()
        raise fg.FsRefused("changed", "injected binding refusal")

    monkeypatch.setattr(sm.StagedAuthority, "bind", refused)
    return lambda: run(lib)


T1_COPY = b"%PDF-1.4 a better copy" + bytes([10])
SCENARIOS = {"commit": s_commit, "rollback": s_rollback, "unresolved": s_unresolved,
             "compensation": s_compensation, "recovery": s_recovery, "t1": s_t1,
             "recovery_t1": s_recovery_t1, "recovery_compensation": s_recovery_compensation,
             "recovery_install_compensation": s_recovery_install_compensation,
             "remnant_map": s_remnant_map, "binding_refused": s_binding_refused}  # fmt: skip
ROUND1 = ["commit", "rollback", "unresolved", "compensation", "recovery", "t1"]
ROUND2 = ["recovery_t1", "recovery_compensation", "recovery_install_compensation", "remnant_map"]
WITH_MONKEYPATCH = {"compensation", "binding_refused"}


def counted(rec: str) -> bool:
    """The publications swept: the replacement's record, and the verdict map."""
    return rec.startswith("place-") or rec == fg.MAP_NAME


def prepare(name, lib, monkeypatch):
    clear_hooks()  # (each run starts with only its own scenario's hooks)
    fn = SCENARIOS[name]
    return fn(lib, monkeypatch) if name in WITH_MONKEYPATCH else fn(lib)


class Guard:
    """After the injected failure: any rename, deletion (other than a guard's own close),
    catalog write or retirement is recorded as a violation."""

    def __init__(self, monkeypatch):
        self.failed, self.violations = False, []
        for mod, attr in ((fg, "rename_by_handle"), (fg, "retire_record"),
                          (catalog, "_write"), (catalog, "patch_verified")):  # fmt: skip
            self.wrap(monkeypatch, mod, attr)
        real_cleanup = fg.cleanup_through_handle

        def cleanup(handle, path):
            if self.failed and ".myLibrary-guard-" not in str(path):
                self.violations.append(f"cleanup_through_handle {path}")
            return real_cleanup(handle, path)

        monkeypatch.setattr(fg, "cleanup_through_handle", cleanup)

    def wrap(self, monkeypatch, mod, attr):
        real = getattr(mod, attr)

        def guarded(*a, **k):
            if self.failed:
                self.violations.append(attr)
            return real(*a, **k)

        monkeypatch.setattr(mod, attr, guarded)


def publications(name, root, monkeypatch) -> list[str]:
    """The clean run's replacement-record publications (the inventory)."""
    lib = fresh(root)
    act = prepare(name, lib, monkeypatch)
    real, seen = fg._p11_publish, []

    def spy(ops, rec, data):
        if rec == fg.MAP_NAME:
            seen.append(f"MAP verdicts={len(json.loads(data)['verdicts'])}")
        elif rec.startswith("place-"):
            d = json.loads(data)
            items = ",".join(f"{i['role']}{i['ordinal']}:{i.get('state')}" for i in d["items"])
            clean = ",".join(f"{e['kind']}:{e['state']}" for e in d.get("cleanup", []))
            seen.append(
                f"{d['state']}{'/' + d['phase'] if 'phase' in d else ''} [{items}] "
                f"[{clean}] cat={(d['reconcile']['catalog'] or {}).get('state')}"
            )
        return real(ops, rec, data)

    monkeypatch.setattr(fg, "_p11_publish", spy)
    act()
    monkeypatch.setattr(fg, "_p11_publish", real)
    return seen


@pytest.mark.parametrize("scenario", list(SCENARIOS))
def test_r4_every_publication_of_every_scenario(tmp_path, monkeypatch, scenario):
    inventory = publications(scenario, tmp_path / "clean", monkeypatch)
    assert inventory, scenario
    for outcome in OUTCOMES:
        for n in range(1, len(inventory) + 1):
            with monkeypatch.context() as mp:
                lib = fresh(tmp_path / f"{outcome}-{n}")
                act = prepare(scenario, lib, mp)
                guard = Guard(mp)
                real, calls = fg._p11_publish, {"n": 0}

                def failing(ops, rec, data, n=n, outcome=outcome, real=real, calls=calls,
                            guard=guard):  # fmt: skip
                    if counted(rec):
                        calls["n"] += 1
                        if calls["n"] == n:
                            if outcome != "NOT_PUBLISHED":
                                real(ops, rec, data)
                            guard.failed = True
                            raise fg.RecordNotWritten(outcome, rec, "injected")
                    return real(ops, rec, data)

                mp.setattr(fg, "_p11_publish", failing)
                act()
                assert guard.failed, (scenario, outcome, n)
                assert guard.violations == [], (scenario, outcome, n, guard.violations)
            if scenario == "binding_refused":  # every durable record legal (Round 3 High 1)
                for name in records(lib):
                    data = json.loads((ops_dir(lib) / name).read_bytes())
                    assert fg.validate_record(name, data, "ok") == "", (outcome, n, data)
            # restart: recovery settles or keeps it; nothing is ever lost; then stable
            for _ in range(3):
                recover(lib)
            before = fg.PUBLICATIONS["count"]
            rep = recover(lib)
            assert fg.PUBLICATIONS["count"] == before, (scenario, outcome, n, rep.messages)
            if scenario in ("t1", "recovery_t1"):
                assert objects(lib).count(ORIGINAL) == 1, (scenario, outcome, n)
                row = next(iter(catalog.load(lib / "catalog.csv").values()))
                if records(lib) == [] and live_or_none(lib) != ORIGINAL:
                    assert row["pages"] == "42"  # committed: reconciled
                if scenario == "recovery_t1":  # (killed after INSTALLED: only forward)
                    assert records(lib) == [] and live_or_none(lib) == T1_COPY, (outcome, n)
                    assert row["pages"] == "42"  # written once, idempotently verified
            else:
                assert objects(lib).count(ORIGINAL) == 1, (scenario, outcome, n)
                # (the rollback scenarios' third-party occupant is never touched)
                allowed = (ORIGINAL, rebuilt(ORIGINAL), None, b"someone else's file")
                assert live_or_none(lib) in allowed
            if records(lib):
                data = record(lib)
                assert data["state"] in ("UNRESOLVED", *fg.REPLACE_TERMINAL)
                one_compensation_attempt(data)
            if scenario == "binding_refused":  # never installed: the original, retired
                assert live_or_none(lib) == ORIGINAL and records(lib) == [], (outcome, n)
            if scenario == "remnant_map":  # retired only after its remnant's verdict
                assert records(lib) == [], (outcome, n)
                assert live_or_none(lib) == rebuilt(ORIGINAL)
                with fg.Operations(lib) as ops:
                    assert fg.read_map(ops)[1] == "ok"


def one_compensation_attempt(data: dict) -> None:
    """A failed publication never authorizes another return: at most one attempted
    compensation per item, counting the earlier announcements kept in its history."""
    for it in data["items"]:
        comps = [it.get("compensation") or {}, *it.get("compensation_history", [])]
        assert sum(len(c.get("attempts", [])) for c in comps) <= 1, it


def test_round1_inventory_is_unchanged(tmp_path, monkeypatch):
    """The Round 1 scenarios still have their 109 publications (327 failure runs)."""
    total = sum(len(publications(s, tmp_path / s, monkeypatch)) for s in ROUND1)
    assert total == 109


def test_accepted_round1_and_round2_boundaries_are_unchanged(tmp_path, monkeypatch):
    """The independently accepted matrix: 145 boundaries (435 failure runs)."""
    total = sum(len(publications(s, tmp_path / s, monkeypatch)) for s in ROUND1 + ROUND2)
    assert total == 145


def test_remnant_map_is_published_once_before_retirement(tmp_path, monkeypatch):
    pubs = publications("remnant_map", tmp_path / "clean", monkeypatch)
    assert sum(p.startswith("MAP") for p in pubs) == 1


def test_recovery_t1_write_took_effect_then_verification_failed(tmp_path, monkeypatch):
    """The catalog write took effect, then the publication that records its verification
    failed: after restart the durable record and catalog agree, the write isn't repeated
    (idempotent: "already"), and a conflicting later change is never overwritten."""
    for conflict in (False, True):
        lib = fresh(tmp_path / f"conflict-{conflict}")
        act = s_recovery_t1(lib)
        real, writes = fg._p11_publish, []
        real_patch = catalog.patch_verified

        def failing(ops, rec, data, real=real):
            if rec.startswith("place-"):
                d = json.loads(data)
                if d["reconcile"]["catalog"]["state"] == "verified":
                    raise fg.RecordNotWritten("NOT_PUBLISHED", rec, "injected")
            return real(ops, rec, data)

        def patch(*a, writes=writes, real_patch=real_patch):
            got = real_patch(*a)
            writes.append(got)
            return got

        with monkeypatch.context() as mp:
            mp.setattr(fg, "_p11_publish", failing)
            mp.setattr(catalog, "patch_verified", patch)
            act()
            assert writes == ["applied"]
            data = record(lib)
            assert data["reconcile"]["catalog"]["state"] == "authorized"  # not verified
            row = next(iter(catalog.load(lib / "catalog.csv").values()))
            assert row["pages"] == "42"  # the write took effect
            if conflict:
                catalog.set_field(lib / "catalog.csv", row["id"], "pages", "99")
        with monkeypatch.context() as mp:
            mp.setattr(catalog, "patch_verified", patch)
            for _ in range(3):
                recover(lib)
        row = next(iter(catalog.load(lib / "catalog.csv").values()))
        if conflict:
            assert writes[1:] and set(writes[1:]) == {"changed"}
            assert row["pages"] == "99"  # never overwritten
            data = record(lib)  # kept: the later evidence conflicts
            assert data["reconcile"]["catalog"]["state"] == "authorized"
            before = fg.PUBLICATIONS["count"]
            recover(lib)
            assert fg.PUBLICATIONS["count"] == before
        else:
            assert writes[1:] == ["already"]  # verified, not written again
            assert row["pages"] == "42" and records(lib) == []
            assert live_or_none(lib) == T1_COPY


def write_inventory(root, monkeypatch, out_path) -> None:
    """(For the evidence: tests/../ called by a helper script, not by pytest.)"""
    lines = []
    for scenario in SCENARIOS:
        for i, pub in enumerate(publications(scenario, root / scenario, monkeypatch), 1):
            lines.append(f"{scenario}\t{i}\t{pub}")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
