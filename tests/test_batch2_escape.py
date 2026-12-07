"""B46 Batch 2, R5-R7, R25, R29 (Implementation Review Round 1): preserve, install and rollback
escapes (an injected tripwire, as the frozen plan's escape tests), each killed for real at its
durable boundaries: the escape observed, before the exact return attempt is durable, after it
but before the return rename, after the return rename but before RETURNED_VERIFIED, and inside
recovery. Settlement only where the evidence authorizes it; otherwise preservation, refusal and
stable no-op rechecks; never a second compensation for one placement."""

import json
import os

import fsguard as fg
import pytest
from fsguard_support import kill, lp, ops_dir
from test_batch2_kill import run_until
from test_pdf_replacement_txn import (
    NAME,
    ORIGINAL,
    archived,
    live_or_none,
    rebuilt,
    record,
    records,
    recover,
    register,
    staging,
)


@pytest.fixture
def lib(tmp_path):
    lib = tmp_path / "lib"
    (lp(lib) / "books").mkdir(parents=True)
    (lp(lib) / "books" / NAME).write_bytes(ORIGINAL)
    register(lib)
    return lib


def everything(lib) -> list[bytes]:
    """Every PDF-sized object the library holds now (live, archive, staging)."""
    out = [b for b in [live_or_none(lib)] if b is not None] + list(archived(lib).values())
    st = lp(lib) / ".cache" / "replacement-staging"
    if st.exists():
        for d in os.listdir(st):
            for f in os.listdir(st / d):
                if f != "snapshot.pdf":  # (a byte copy made for OCR, not the object itself)
                    out.append((st / d / f).read_bytes())
    return out


def item_history_ok(data: dict) -> None:
    owners = {(it["role"], it["ordinal"]) for it in data["items"]}
    for g in data["generated"]:
        assert (g["owner"]["role"], g["owner"]["ordinal"]) in owners  # item-owned guards
    for it in data["items"]:
        comp = it.get("compensation") or {}
        assert len(comp.get("attempts", [])) <= 1  # never a second compensation attempt


def stable(lib) -> None:
    before = (fg.PUBLICATIONS["count"],
              {n: (ops_dir(lib) / n).read_bytes() for n in records(lib)})  # fmt: skip
    recover(lib)
    after = (fg.PUBLICATIONS["count"], {n: (ops_dir(lib) / n).read_bytes() for n in records(lib)})
    assert after == before  # zero publications, parent bytes unchanged


def settle(lib, passes=3):
    reports = [recover(lib) for _ in range(passes)]
    return reports


# (mode, point, nth, expectation): "original" = settled with the original live and the record
# retired; "rolled" likewise via a rollback; "unresolved:<phase>" = kept, preserved, stable
CASES = [
    ("escape-preserve", "_before_compensate", 1, "original"),  # escape durable
    ("escape-preserve", "_before_revalidate", 2, "original"),  # before the exact attempt
    ("escape-preserve", "_before_rename", 2, "unresolved:INTENT"),  # exact attempt, not done
    ("escape-preserve", "_after_rename", 2, "original"),  # returned, not verified
    ("escape-install", "_before_compensate", 1, "rolled"),  # escape durable (owner gone)
    ("escape-rollback", "_before_compensate", 1, "rolled"),
    ("escape-rollback", "_before_revalidate", 4, "rolled"),
    ("escape-rollback", "_before_rename", 4, "unresolved:ROLLING_BACK"),
    ("escape-rollback", "_after_rename", 3, "rolled"),
]


@pytest.mark.parametrize("mode,point,nth,expect", CASES,
                         ids=[f"{c[0]}-{c[1]}-{c[2]}" for c in CASES])  # fmt: skip
def test_r29_escape_killed_at_each_boundary(lib, mode, point, nth, expect):
    kill(run_until(lib, mode, point, "", nth))
    (name,) = records(lib)
    item_history_ok(record(lib))
    settle(lib)
    assert everything(lib).count(ORIGINAL) == 1  # the original exists exactly once
    if expect in ("original", "rolled"):
        assert live_or_none(lib) == ORIGINAL and records(lib) == [] and staging(lib) == []
    else:
        data = record(lib)
        assert (data["state"], data["phase"]) == ("UNRESOLVED", expect.split(":")[1])
        item_history_ok(data)
        assert rebuilt(ORIGINAL) in everything(lib)  # every candidate preserved
        stable(lib)


def test_r25_install_escape_in_the_forward_path_stays_unresolved_and_preserved(lib):
    """The forward install escape can't be compensated into the still-owned staging folder:
    retained, both objects preserved, refusal and stable no-op rechecks (never forced)."""
    out = run_to_end(lib, "escape-install")
    assert "RESULT unresolved" in out
    data = record(lib)
    assert (data["state"], data["phase"]) == ("UNRESOLVED", "INSTALLING")
    install = [it for it in data["items"] if it["role"] == "install"][0]
    assert install["escapes"] and install["state"] == "UNRESOLVED"
    item_history_ok(data)
    assert live_or_none(lib) == rebuilt(ORIGINAL)  # the replacement where it landed
    assert archived(lib) == {NAME: ORIGINAL}  # the original preserved
    settle(lib)
    assert record(lib)["phase"] == "INSTALLING"  # never settled without authority
    stable(lib)


def test_r25_rollback_escape_returned_then_recovery_returns_it(lib):
    out = run_to_end(lib, "escape-rollback")
    assert "RESULT unresolved" in out
    data = record(lib)
    rollback = [it for it in data["items"] if it["role"] == "rollback"]
    assert rollback[0]["state"] == "RETURNED_VERIFIED" and rollback[0]["escapes"]
    item_history_ok(data)
    settle(lib)
    assert live_or_none(lib) == ORIGINAL and records(lib) == [] and staging(lib) == []


@pytest.mark.parametrize("point,nth", [("_after_rename", 1), ("_before_rename", 1)])
def test_r7_recovery_killed_inside_a_compensation(lib, point, nth):
    kill(run_until(lib, "escape-preserve", "_before_compensate", "", 1))
    kill(run_until(lib, "recover", point, "", nth))  # inside the recovery's compensation
    settle(lib)
    assert everything(lib).count(ORIGINAL) == 1
    if records(lib):  # an exact return attempt was durable and not done: kept, never retried
        data = record(lib)
        assert data["state"] == "UNRESOLVED"
        item_history_ok(data)
        stable(lib)
    else:
        assert live_or_none(lib) == ORIGINAL and staging(lib) == []


def run_to_end(lib, mode) -> str:
    """The child with a hook point that is never reached: it runs to its end."""
    import subprocess

    from fsguard_support import HERE, PYTHON, child_env

    done = subprocess.run([PYTHON, "-u", str(HERE / "batch2_child.py"), mode, "never:reached",
                           "", "1"], env=child_env(lib), capture_output=True, text=True,
                          timeout=120)  # fmt: skip
    assert done.returncode == 0, done.stderr
    return done.stdout


def test_escape_records_parse(lib):
    kill(run_until(lib, "escape-preserve", "_before_compensate", "", 1))
    (name,) = records(lib)
    data = json.loads((ops_dir(lib) / name).read_bytes())
    assert fg.validate_record(name, data, "ok") == ""


# Implementation Review Round 2: recovery killed inside its compensation of the install's
# escape, at each boundary: before the exact return is authorized durably, after that and
# before the return's rename, and after the rename before RETURNED_VERIFIED
INSTALL_BOUNDARIES = [("_before_compensate", 1, "authorization not durable"),
                      ("_before_rename", 1, "authorized, not renamed"),
                      ("_after_rename", 1, "renamed, not verified")]  # fmt: skip


@pytest.mark.parametrize("point,nth,boundary", INSTALL_BOUNDARIES,
                         ids=[b[2] for b in INSTALL_BOUNDARIES])  # fmt: skip
def test_r7_recovery_killed_inside_the_install_compensation(lib, point, nth, boundary):
    kill(run_until(lib, "escape-install", "_before_compensate", "", 1))
    escaped = record(lib)
    install = [it for it in escaped["items"] if it["role"] == "install"][0]
    assert install["escapes"] and not install.get("compensation")
    kill(run_until(lib, "recover", point, "", nth))  # inside recovery's compensation
    (name,) = records(lib)
    data = json.loads((ops_dir(lib) / name).read_bytes())
    assert fg.validate_record(name, data, "ok") == ""  # parent integrity
    item_history_ok(data)
    install = [it for it in data["items"] if it["role"] == "install"][0]
    comp = install.get("compensation") or {}
    if boundary == "authorization not durable":
        assert not comp.get("attempts")
    else:
        assert install["state"] in ("COMPENSATION_ATTEMPTED", "COMPENSATION_INTENT")
    assert install["source"]["identity"] == escaped["replacement"]["identity"]  # unchanged
    assert everything(lib).count(ORIGINAL) == 1
    assert rebuilt(ORIGINAL) in everything(lib)  # every candidate preserved
    settle(lib)
    assert everything(lib).count(ORIGINAL) == 1
    if records(lib):  # an exact return attempt durable and not done: kept, never retried
        data = record(lib)
        assert data["state"] == "UNRESOLVED"
        item_history_ok(data)
        for it in data["items"]:
            comps = [it.get("compensation") or {}, *it.get("compensation_history", [])]
            assert sum(len(c.get("attempts", [])) for c in comps) <= 1  # no repeat
        assert rebuilt(ORIGINAL) in everything(lib)
        stable(lib)
    else:
        assert live_or_none(lib) == ORIGINAL and staging(lib) == []
