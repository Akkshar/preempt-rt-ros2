#!/usr/bin/env python3
"""Synthetic test of analysis/laptop_checksums.py. Builds a small git repo in a temp dir, never data/raw.

    python3 analysis/test_laptop_checksums.py
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import laptop_checksums as lc  # noqa: E402

FAILS = 0
OUT = "data/checksums/laptop-files-SHA256SUMS.txt"


def check(name: str, ok: bool) -> None:
    global FAILS
    print(("ok   " if ok else "FAIL ") + name)
    FAILS += not ok


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
                    "-c", "core.autocrlf=false", "-C", str(repo), *args], check=True, capture_output=True)


def put(repo: Path, rel: str, data: bytes) -> bytes:
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return data


def make_repo(root: Path) -> Path:
    """Two blocks. Block a: run folder with a Pi SHA256SUMS (one listed file is not committed).
    Block b: a block-level SHA256SUMS whose names reach into a run folder and have no './'."""
    repo = root / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    a = "data/raw/blk-a/run-001"
    sa = put(repo, f"{a}/STATUS", b"VALID\n")
    ca = put(repo, f"{a}/cyclictest.json", b'{"max": 41}\n')
    put(repo, f"{a}/SHA256SUMS", (f"{sha(sa)}  ./STATUS\n{sha(ca)}  ./cyclictest.json\n"
                                  f"{sha(b'gone')}  ./not-committed.bin\n").encode())
    put(repo, f"{a}/logic.vcd", b"$date laptop\n" * 50)
    put(repo, f"{a}/logic.log", b"sigrok log\n")
    put(repo, "data/raw/blk-a/block-log.jsonl", b'{"run": 1}\n')
    b = "data/raw/blk-b"
    ib = put(repo, f"{b}/info.env", b"A=1\n")
    rb = put(repo, f"{b}/run-001/STATUS", b"VALID\n")
    put(repo, f"{b}/SHA256SUMS", f"{sha(ib)} *info.env\n{sha(rb)}  ./run-001/STATUS\n".encode())
    put(repo, f"{b}/run-001/logic-cmd.txt", b"sigrok-cli ...\n")
    put(repo, "data/raw/.gitkeep", b"")
    put(repo, "data/derived/other.csv", b"x\n")   # outside data/raw: must be ignored
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "test data")
    return repo


def run(repo: Path, *extra: str) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
        code = lc.main(["--repo", str(repo), "--date", "2026-01-02", *extra])
    return code, buf.getvalue()


def listing(repo: Path) -> dict[str, str]:
    return {p.relative_to(repo).as_posix(): sha(p.read_bytes())
            for p in sorted((repo / "data/raw").rglob("*")) if p.is_file()}


def body(path: Path) -> list[str]:
    return [ln for ln in path.read_text().splitlines() if not ln.startswith("#")]


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        repo = make_repo(Path(td))
        before = listing(repo)
        code, text = run(repo, "--verify-pi")
        out = repo / OUT
        check("clean run exits 0", code == 0)
        lines = body(out)
        paths = [ln.split("  ", 1)[1] for ln in lines]
        a, b = "data/raw/blk-a/run-001", "data/raw/blk-b"
        want = sorted([f"{a}/SHA256SUMS", f"{a}/logic.vcd", f"{a}/logic.log", "data/raw/blk-a/block-log.jsonl",
                       f"{b}/SHA256SUMS", f"{b}/run-001/logic-cmd.txt", "data/raw/.gitkeep"])
        check("laptop list = files no SHA256SUMS lists (SHA256SUMS files included)", paths == want)
        check("Pi-covered files are not listed",
              not any(p.endswith(("STATUS", "cyclictest.json", "info.env")) for p in paths))
        check("file outside data/raw is not listed", not any("derived" in p for p in paths))
        check("each hash is the sha256 of the file", all(
            ln.split("  ")[0] == sha((repo / ln.split("  ", 1)[1]).read_bytes()) for ln in lines))
        head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        first = out.read_text().splitlines()[:11]
        check("header: all comment lines", all(ln.startswith("#") for ln in first))
        check("header has HEAD commit, date and counts",
              f"# git HEAD: {head}" in first and "# date (UTC): 2026-01-02" in first
              and "# files from 'git ls-files data/raw': 11" in first
              and "# files covered by a Pi SHA256SUMS (not listed below): 4" in first
              and "# files listed below: 7" in first
              and "# Pi SHA256SUMS entries for files that are not committed: 1" in first)
        check("counts reconcile: 4 Pi + 7 laptop = 11", "reconcile: 4 Pi-covered + 7 laptop = 11 (git ls-files: 11)" in text)
        check("verify-pi: 4 checked, 0 mismatches", "verify-pi: 4 files checked, 0 mismatches" in text)
        check("uncommitted Pi entry is reported", "not committed: data/raw/blk-a/run-001/not-committed.bin" in text)
        check("nothing under data/raw changed", listing(repo) == before)

        first_bytes = out.read_bytes()
        run(repo, "--verify-pi")
        check("second run is byte-identical", out.read_bytes() == first_bytes)
        run(repo)
        check("run without --verify-pi gives the same file", out.read_bytes() == first_bytes)

        if shutil.which("sha256sum"):
            p = subprocess.run(["sha256sum", "-c", OUT], cwd=repo, capture_output=True, text=True)
            check("sha256sum -c accepts the file", p.returncode == 0 and p.stdout.count(": OK") == 7)
        else:
            print("skip sha256sum -c (not installed)")

        # A changed Pi-covered file is reported and not fixed.
        (repo / a / "cyclictest.json").write_bytes(b"tampered\n")
        code, text = run(repo, "--verify-pi", "--allow-dirty")
        check("tampered Pi file: exit 1", code == 1)
        check("tampered Pi file: named in report", f"MISMATCH {a}/cyclictest.json" in text and "1 mismatches" in text)
        check("tampered file left as it was", (repo / a / "cyclictest.json").read_bytes() == b"tampered\n")
        code, _ = run(repo)
        check("dirty data/raw is refused (exit 2)", code == 2)
        (repo / a / "cyclictest.json").write_bytes(b'{"max": 41}\n')

        # A bad SHA256SUMS line stops the run before anything is written.
        out.unlink()
        put(repo, f"{a}/SHA256SUMS", b"not a checksum line\n")
        code, _ = run(repo, "--allow-dirty")
        check("malformed SHA256SUMS: exit 2, nothing written", code == 2 and not out.exists())
        code, _ = run(repo, "--out", "data/raw/x.txt", "--allow-dirty")
        check("output inside data/raw is refused", code == 2 and not (repo / "data/raw/x.txt").exists())

    check("unescape handles \\\\ and \\n", lc.unescape("a\\\\b\\nc") == "a\\b\nc")
    print("FAILED" if FAILS else "all passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
