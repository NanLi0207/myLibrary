"""A child process for the B46 Phase 0 crash and cross-process tests (not a test module).

    python fsguard_child.py <scenario> [args...]

The library is $FSGUARD_CHILD_LIBRARY (a temporary test library). A scenario runs one
foundation operation with a hook that, at the named point, prints READY and then waits for one
line on stdin: the parent either kills this process for real (TerminateProcess) or writes a
line to let it go on. An optional match restricts the hook to calls whose context mentions it
(a record name, a target path).
"""

import os
import site
import sys
from pathlib import Path

for _dir in filter(None, os.environ.get("FSGUARD_CHILD_SITE", "").split(os.pathsep)):
    site.addsitedir(_dir)  # (the venv's packages, for production modules)

import fsguard as fg  # noqa: E402 (after the site setup above)
import fsguard_support as fs  # noqa: E402 (after the site setup above)
import safe_move as sm  # noqa: E402 (after the site setup above)
import synthetic_txn as st  # noqa: E402 (after the site setup above)

LIB = Path(os.environ["FSGUARD_CHILD_LIBRARY"])


def block_at(registry: dict, point: str, match: str = "", nth: int = 1) -> None:
    seen = {"n": 0}
    previous = registry.get(point)  # (chained: an injected attack at the same point runs first)

    def wait(**ctx):
        if previous is not None:
            previous(**ctx)
        if match and not any(match in str(v) for v in ctx.values()):
            return
        seen["n"] += 1
        if seen["n"] != nth:
            return
        print("READY", flush=True)
        sys.stdin.readline()

    registry[point] = wait


def hook_registry(point: str) -> dict:
    return st.HOOKS if point.startswith(("t3:", "catalog.", "backup:")) else fg.HOOKS


def escape_through_junction(outside: Path) -> None:
    """X3-X5: a real escape. At the forward rename, the (injected) suppression releases the
    leaf's guard and the empty leaf is turned into a junction to `outside`, so the rename by
    the held leaf's final path lands outside and P7 fires."""
    done = {"n": 0}

    def before_rename(plan, src, target, guard):
        if done["n"]:
            return
        done["n"] = 1
        guard.release()
        err = fs.convert_to_junction(Path(fg.shown(plan.leaf.final)), outside)
        assert err == 0, err

    fg.HOOKS["_before_rename"] = before_rename


def main(argv: list[str]) -> None:
    scenario, args = argv[0], argv[1:]
    if scenario == "place":  # place <point> <match> <nth> <source rel> <parts...>
        point, match, nth, source, *parts = args
        block_at(hook_registry(point), point, match, int(nth))
        res = sm.archive_move(LIB / source, parts, library=LIB)
        print("RESULT", res.outcome, res.reason)
    elif scenario == "place-scoped":  # place-scoped <point> <match> <nth> <doc> <source> <parts>
        point, match, nth, doc, source, *parts = args
        block_at(hook_registry(point), point, match, int(nth))
        res = sm.archive_move(LIB / source, parts, library=LIB, doc_id=doc)
        print("RESULT", res.outcome, res.reason)
    elif scenario == "addbook-remove":  # addbook-remove <point> <match> <nth> <doc>
        point, match, nth, doc = args
        os.environ["MYLIBRARY_LIBRARY"] = str(LIB)  # (the production module, on this library)
        import add_book

        block_at(fg.HOOKS, point, match, int(nth))
        try:
            add_book.remove_book(doc, dry_run=False, yes=True)
            print("RESULT committed")
        except OSError as e:
            print("RESULT", type(e).__name__, e)
    elif scenario == "escape":  # escape <point> <match> <nth> <outside> <source rel> <parts...>
        point, match, nth, outside, source, *parts = args
        escape_through_junction(Path(outside))
        block_at(fg.HOOKS, point, match, int(nth))
        res = sm.archive_move(LIB / source, parts, library=LIB)
        print("RESULT", res.outcome, res.reason)
    elif scenario == "p11":  # p11 <point> <record name>
        point, name = args
        block_at(fg.HOOKS, point)
        with fg.Operations(LIB) as ops:
            data = {"format": fg.FORMAT, "kind": "place", "state": "INTENT",
                    "op": fg.parse_record_name(name).op}  # fmt: skip
            fg.durable_record(ops, name, data)
    elif scenario == "gap-hold":
        with fg.Operations(LIB) as ops, fg.live_gap(ops):
            print("READY", flush=True)
            sys.stdin.readline()
    elif scenario == "doclock-hold":  # doclock-hold <doc>
        with fg.Operations(LIB) as ops:
            lock = fg.DocTxnLock(ops, args[0])
            lock.acquire()
            print("READY", flush=True)
            sys.stdin.readline()
            lock.release()
    elif scenario == "remove":  # remove <point> <match> <nth> <doc>
        point, match, nth, doc = args
        block_at(hook_registry(point), point, match, int(nth))
        res = st.remove_document(LIB, doc)
        print("RESULT", res.outcome, res.message)
    elif scenario == "recover":  # recover <point> <match> <nth>
        point, match, nth = args
        if point != "-":
            block_at(hook_registry(point), point, match, int(nth))
        rep = st.recover(LIB)
        print("RESULT", len(rep.retired), rep.mutations)
    else:
        raise SystemExit(f"unknown scenario {scenario}")


if __name__ == "__main__":
    main(sys.argv[1:])
