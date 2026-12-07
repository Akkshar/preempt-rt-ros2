#!/usr/bin/env python3
"""Checksums for the committed data/raw files that no Pi-side SHA256SUMS covers.

The Pi writes a SHA256SUMS file in each run folder. It lists the files the Pi made.
The laptop adds more files (logic.vcd, logic-cmd.txt, logic.log, block-log.jsonl,
marker files). Nobody checksummed those, and the SHA256SUMS files themselves are
not listed either. This script hashes all of them.

What it does:
  1. Lists the committed files: git ls-files data/raw.
  2. Parses every SHA256SUMS among them. Names are relative to the folder that holds
     the SHA256SUMS. Format: <sha256>  <name>.
  3. Hashes every committed file that no SHA256SUMS lists.
  4. Writes data/checksums/laptop-files-SHA256SUMS.txt in "sha256sum -c" format.
     Paths are relative to the repository root. Comment lines come first.

With --verify-pi it also hashes the files the Pi lists and compares each hash with
its SHA256SUMS line. It reports every mismatch and changes nothing.

It reads data/raw and never writes there. It refuses to run if data/raw has
uncommitted changes, so the hashes always describe the committed files.
Standard library only. Nothing contacts the Raspberry Pi.

    python3 analysis/laptop_checksums.py                 # write the checksum file
    python3 analysis/laptop_checksums.py --verify-pi     # also check the Pi hashes
    python3 analysis/laptop_checksums.py --background    # low priority (Windows)

Exit code: 0 ok, 1 hash mismatch found (the file is still written), 2 error.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import os
import posixpath
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

RAW = "data/raw"
OUT = "data/checksums/laptop-files-SHA256SUMS.txt"
SUMS = "SHA256SUMS"
# sha256sum line: optional "\" (escaped name), 64 hex digits, a space, then " " (text) or "*" (binary).
LINE = re.compile(r"^(?P<esc>\\)?(?P<hash>[0-9a-f]{64}) [ *](?P<name>.+)$")


class Fail(Exception):
    """A problem that stops the run (exit code 2)."""


def git(repo: Path, *args: str) -> bytes:
    p = subprocess.run(["git", "-C", str(repo), *args], capture_output=True)
    if p.returncode:
        raise Fail(f"git {' '.join(args)} failed: {p.stderr.decode(errors='replace').strip()}")
    return p.stdout


def tracked_files(repo: Path) -> list[str]:
    raw = git(repo, "ls-files", "-z", "--", RAW)
    names = [n.decode("utf-8") for n in raw.split(b"\0") if n]
    if not names:
        raise Fail(f"git ls-files {RAW} lists nothing")
    return sorted(names)


def unescape(name: str) -> str:
    """Undo the escaping that sha256sum uses when a name has a backslash or a newline."""
    return re.sub(r"\\(.)", lambda m: "\n" if m.group(1) == "n" else m.group(1), name)


def parse_sums(sums_path: str, text: str) -> list[tuple[str, str]]:
    """Return (repo-relative path, sha256) for every line of one SHA256SUMS file."""
    folder = posixpath.dirname(sums_path)
    out = []
    for no, line in enumerate(text.split("\n"), 1):
        if not line:
            continue
        m = LINE.match(line)
        if not m or "\r" in m["name"]:
            raise Fail(f"{sums_path}:{no}: not a sha256sum line: {line[:80]!r}")
        name = unescape(m["name"]) if m["esc"] else m["name"]
        rel = posixpath.normpath(name)
        if rel == ".." or rel.startswith(("../", "/")):
            raise Fail(f"{sums_path}:{no}: name leaves its folder: {name!r}")
        out.append((posixpath.join(folder, rel), m["hash"]))
    return out


def read_pi_sums(repo: Path, tracked: list[str]) -> tuple[dict[str, list[tuple[str, str]]], int]:
    """Map path -> [(sha256, SHA256SUMS file)] over every committed SHA256SUMS. Also return their count."""
    entries: dict[str, list[tuple[str, str]]] = {}
    sums_files = [p for p in tracked if posixpath.basename(p) == SUMS]
    for s in sums_files:
        try:
            text = (repo / s).read_bytes().decode("utf-8")
        except UnicodeDecodeError as e:
            raise Fail(f"{s}: not UTF-8 ({e})") from e
        for path, digest in parse_sums(s, text):
            entries.setdefault(path, []).append((digest, s))
    return entries, len(sums_files)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    buf = bytearray(1 << 20)
    view = memoryview(buf)
    with open(path, "rb", buffering=0) as f:
        while n := f.readinto(buf):
            h.update(view[:n])
    return h.hexdigest()


def hash_all(repo: Path, paths: list[str], workers: int, label: str) -> dict[str, str]:
    """Hash every path (relative to repo). A missing file stops the run."""
    result: dict[str, str] = {}
    done = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        try:
            for path, digest in zip(paths, pool.map(lambda p: sha256_file(repo / p), paths)):
                result[path] = digest
                done += 1
                if done % 1000 == 0:
                    print(f"  {label}: {done}/{len(paths)}", file=sys.stderr, flush=True)
        except OSError as e:
            raise Fail(f"cannot read {e.filename or '?'}: {e.strerror or e}") from e
    return result


def line_for(path: str, digest: str) -> str:
    if any(c in path for c in "\\\r\n"):
        raise Fail(f"cannot write a sha256sum line for this name: {path!r}")
    return f"{digest}  {path}"


def render(head: str, tree: str, date: str, out_rel: str, counts: dict[str, int], lines: list[str]) -> str:
    header = [
        "# Checksums of the committed data/raw files that no Pi-side SHA256SUMS covers.",
        "# The Pi SHA256SUMS files themselves are included here.",
        f"# git HEAD: {head}",
        f"# data/raw tree at HEAD: {tree}",
        f"# date (UTC): {date}",
        f"# files from 'git ls-files {RAW}': {counts['tracked']}",
        f"# Pi SHA256SUMS files: {counts['sums_files']}",
        f"# files covered by a Pi SHA256SUMS (not listed below): {counts['pi']}",
        f"# files listed below: {counts['laptop']}",
        f"# Pi SHA256SUMS entries for files that are not committed: {counts['pi_uncommitted']}",
        f"# Check from the repository root: sha256sum -c {out_rel}",
    ]
    return "\n".join(header + lines) + "\n"


def lower_priority() -> None:
    """Windows: ask for background priority (CPU and disk) so a capture is not disturbed."""
    if sys.platform == "win32":
        import ctypes
        k32 = ctypes.windll.kernel32
        k32.SetPriorityClass(k32.GetCurrentProcess(), 0x00100000)  # PROCESS_MODE_BACKGROUND_BEGIN


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--repo", type=Path, default=Path(__file__).resolve().parent.parent, help="repository root")
    ap.add_argument("--out", default=OUT, help=f"output file, relative to the repo (default {OUT})")
    ap.add_argument("--date", help="date to write in the header, YYYY-MM-DD (default: today, UTC)")
    ap.add_argument("--verify-pi", action="store_true", help="also hash the Pi-listed files and compare")
    ap.add_argument("--workers", type=int, default=4, help="files hashed at the same time (default 4)")
    ap.add_argument("--background", action="store_true", help="lower CPU and disk priority (Windows)")
    ap.add_argument("--allow-dirty", action="store_true", help="do not refuse when data/raw has uncommitted changes")
    args = ap.parse_args(argv)
    try:
        return run(args)
    except Fail as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


def run(args: argparse.Namespace) -> int:
    repo = args.repo.resolve()
    out = (repo / args.out).resolve()
    if out == (repo / RAW).resolve() or (repo / RAW).resolve() in out.parents:
        raise Fail("refusing to write inside data/raw")
    if args.background:
        lower_priority()

    head = git(repo, "rev-parse", "HEAD").decode().strip()
    tree = git(repo, "rev-parse", f"HEAD:{RAW}").decode().strip()
    if not args.allow_dirty:
        dirty = git(repo, "status", "--porcelain", "--untracked-files=no", "--", RAW).decode().strip()
        if dirty:
            raise Fail(f"{RAW} has uncommitted changes, so the hashes would not describe the commit:\n{dirty[:500]}")
    date = args.date or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")

    tracked = tracked_files(repo)
    tracked_set = set(tracked)
    entries, n_sums = read_pi_sums(repo, tracked)
    pi_files = [p for p in tracked if p in entries]
    laptop_files = [p for p in tracked if p not in entries]
    pi_uncommitted = sorted(p for p in entries if p not in tracked_set)
    if len(pi_files) + len(laptop_files) != len(tracked):
        raise Fail("counts do not add up")  # cannot happen; kept as a guard

    print(f"{len(tracked)} committed files, {n_sums} SHA256SUMS, {len(pi_files)} Pi-covered, "
          f"{len(laptop_files)} laptop-only, {len(pi_uncommitted)} Pi entries not committed", file=sys.stderr, flush=True)

    laptop_hash = hash_all(repo, laptop_files, args.workers, "laptop files")
    mismatches = []
    if args.verify_pi:
        pi_hash = hash_all(repo, pi_files, args.workers, "Pi files")
        for p in pi_files:
            for digest, sums in entries[p]:
                if pi_hash[p] != digest:
                    mismatches.append((p, digest, pi_hash[p], sums))

    # The file list must not have moved while we hashed.
    if tracked_files(repo) != tracked or git(repo, "rev-parse", f"HEAD:{RAW}").decode().strip() != tree:
        raise Fail(f"{RAW} changed while hashing; nothing written")

    counts = {"tracked": len(tracked), "sums_files": n_sums, "pi": len(pi_files),
              "laptop": len(laptop_files), "pi_uncommitted": len(pi_uncommitted)}
    text = render(head, tree, date, args.out.replace("\\", "/"), counts,
                  [line_for(p, laptop_hash[p]) for p in laptop_files])
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, out)

    print(f"wrote {out.relative_to(repo).as_posix()}: {len(laptop_files)} lines")
    print(f"reconcile: {len(pi_files)} Pi-covered + {len(laptop_files)} laptop = "
          f"{len(pi_files) + len(laptop_files)} (git ls-files: {len(tracked)})")
    if pi_uncommitted:
        print(f"Pi SHA256SUMS entries for files that are not committed: {len(pi_uncommitted)}")
        for p in pi_uncommitted[:20]:
            print(f"  not committed: {p}")
    if args.verify_pi:
        print(f"verify-pi: {len(pi_files)} files checked, {len(mismatches)} mismatches")
        for p, want, got, sums in mismatches:
            print(f"MISMATCH {p}\n  listed {want} in {sums}\n  actual {got}")
    return 1 if mismatches else 0


if __name__ == "__main__":
    sys.exit(main())
