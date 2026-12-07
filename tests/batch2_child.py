"""A child process for the B46 Batch 2 replacement crash tests (not a test module).

    python batch2_child.py <mode> <point> <match> <nth>

mode "txn": runs the dormant replacement transaction on $FSGUARD_CHILD_LIBRARY/books/<NAME>;
mode "rollback": the same, with the install's slot taken once and freed before the rollback;
mode "recover": one recovery pass with the replacement resolver registered;
mode "t1": the dormant T1 replacement from books/incoming.pdf (catalog reconciliation);
modes "escape-preserve", "escape-install", "escape-rollback": an injected escape.
At the nth call of hook `point` whose context mentions `match`, it prints READY and waits for a
line on stdin: the parent kills it for real (TerminateProcess) or lets it go on."""

import os
import site
import sys
from pathlib import Path

for _dir in filter(None, os.environ.get("FSGUARD_CHILD_SITE", "").split(os.pathsep)):
    site.addsitedir(_dir)

import fsguard as fg  # noqa: E402
import pdf_replacement as pr  # noqa: E402
import platform_services as ps  # noqa: E402
import safe_move as sm  # noqa: E402

LIB = Path(os.environ["FSGUARD_CHILD_LIBRARY"])
NAME = "doe-2001-scan.pdf"


def block_at(point: str, match: str, nth: int) -> None:
    seen = {"n": 0}
    previous = fg.HOOKS.get(point)

    def wait(**ctx):
        if previous is not None:
            previous(**ctx)
        if match and not any(match in str(v) for v in ctx.values()):
            return
        seen["n"] += 1
        if seen["n"] == nth:
            print("READY", flush=True)
            sys.stdin.readline()

    fg.HOOKS[point] = wait


def occupy_install_then_free() -> None:
    slot = ps.long_path(str(LIB / "books" / NAME))
    state = {"n": 0}

    def at_rename(**ctx):
        target = str(ctx.get("target", ""))
        if target.lower().endswith("\\books\\" + NAME) and state["n"] == 1:
            with open(slot, "wb") as f:
                f.write(b"someone else's file")
        if target.lower().endswith("\\books\\" + NAME):
            state["n"] += 1

    fg.HOOKS["_before_rename"] = at_rename

    def free(**_):
        if os.path.exists(slot):
            os.remove(slot)

    fg.HOOKS["replace:before_rollback"] = free


def escape_at(k: int) -> None:
    """The k-th tripwire check reports an escape (the injected tripwire, as the frozen plan's
    escape tests do): the object really landed at its target, which is reported as the escape
    path, so its guarded compensation returns it."""
    real = fg.verify_landed
    calls = {"n": 0}

    def tripwire(src, leaf, name):
        landed = real(src, leaf, name)
        calls["n"] += 1
        if calls["n"] == k:
            raise fg.Escaped(fg.shown(landed.dos_path))
        return landed

    fg.verify_landed = tripwire


def main(argv: list[str]) -> None:
    mode, point, match, nth = argv[0], argv[1], argv[2], int(argv[3])
    if mode in ("rollback", "escape-rollback"):
        occupy_install_then_free()
    if mode == "escape-preserve":
        escape_at(1)
    elif mode == "escape-install":
        escape_at(2)
    elif mode == "escape-rollback":
        escape_at(2)  # (the install's rename is refused before its tripwire: 183)
    block_at(point, match, nth)
    if mode == "recover":
        rep = sm.recover(LIB, {"replace": pr.make_resolver(LIB / "catalog.csv")})
        print("RESULT", rep.retired, rep.kept)
        return
    if mode == "t1":  # (dormant T1, from books/incoming.pdf, with a catalog reconciliation)
        out = pr.replace_live_pdf(LIB, LIB / "catalog.csv", LIB / "books" / NAME, "t1",
                                  incoming=LIB / "books" / "incoming.pdf",
                                  validate=lambda a, b: "b" * 64,
                                  t1_after={"pages": "42"})  # fmt: skip
        print("RESULT", out.kind, out.reason)
        return
    out = pr.replace_live_pdf(LIB, LIB / "catalog.csv", LIB / "books" / NAME, "ocr",
                              compute=lambda d: d + b"%rebuilt\n",
                              validate=lambda a, b: "a" * 64, stamp=1700000000)  # fmt: skip
    print("RESULT", out.kind, out.reason)


if __name__ == "__main__":
    main(sys.argv[1:])
