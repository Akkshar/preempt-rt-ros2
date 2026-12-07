#!/usr/bin/env python3
"""Check the unpacked raw data of this release. Standard library only.

    python3 release/verify.py [--root .] [--tarballs <folder with TARBALLS.sha256>] [--workers 4]

Run from the code repository root after unpacking the data-*.tar.xz files (data/raw/<block>/...).
Three checks:

1. Release list: every file in SHA256SUMS-release.txt exists with that SHA-256, and data/raw/
   holds no other file.
2. Checksums recorded at measurement time: every entry of the Pi-side SHA256SUMS in each run
   folder and of data/checksums/laptop-files-SHA256SUMS.txt.
   - A file that is not redacted must match the recorded SHA-256 exactly.
   - A redacted file (REDACTIONS.tsv) must have its "before" SHA-256 equal to the recorded value,
     and its current content equal to its "after" SHA-256.
   - A file left out (EXCLUDED.tsv) must be absent.
3. Optional (--tarballs): every file listed in that folder's TARBALLS.sha256.

Exit 0 if every check passes, 1 otherwise.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_sums(p: Path) -> list[tuple[str, str]]:
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        h, name = line.split(None, 1)
        out.append((h.lower(), name.lstrip("*")))
    return out


def read_tsv(p: Path) -> list[dict[str, str]]:
    lines = p.read_text(encoding="utf-8").splitlines()
    head = lines[0].split("\t")
    return [dict(zip(head, l.split("\t"))) for l in lines[1:] if l.strip()]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", type=Path, default=Path("."), help="code repository root (default: .)")
    ap.add_argument("--tarballs", type=Path, help="folder holding TARBALLS.sha256 and the files it lists")
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args(argv)
    root = a.root.resolve()
    raw = root / "data" / "raw"
    fails: list[str] = []

    release = read_sums(root / "SHA256SUMS-release.txt")
    redacted: dict[str, tuple[set[str], str]] = {}
    for r in read_tsv(root / "REDACTIONS.tsv"):
        before, after = redacted.get(r["path"], (set(), r["sha256_after"]))
        before.add(r["sha256_before"])
        redacted[r["path"]] = (before, after)
    excluded = {r["path"] for r in read_tsv(root / "EXCLUDED.tsv") if r["path"].startswith("data/raw/")}

    on_disk = sorted(Path(dp, f).relative_to(root).as_posix()
                     for dp, _, fs in os.walk(raw) for f in fs) if raw.is_dir() else []
    print(f"hashing {len(on_disk)} files under data/raw ...", flush=True)
    with ThreadPoolExecutor(a.workers) as ex:
        actual = dict(zip(on_disk, ex.map(lambda p: sha256_file(root / p), on_disk)))

    # 1. release list
    listed = {p for _, p in release}
    ok1 = 0
    for h, p in release:
        if p not in actual:
            fails.append(f"release list: missing {p}")
        elif actual[p] != h:
            fails.append(f"release list: SHA-256 differs {p}")
        else:
            ok1 += 1
    for p in sorted(set(actual) - listed):
        fails.append(f"release list: extra file {p}")
    print(f"1. release list: {ok1}/{len(release)} files match", flush=True)

    # 2. checksums recorded at measurement time
    recorded: list[tuple[str, str, str]] = []  # (path, sha256, source)
    for sums in sorted(p for p in actual if p.endswith("/SHA256SUMS")):
        base = sums.rsplit("/", 1)[0]
        for h, rel in read_sums(root / sums):
            recorded.append((os.path.normpath(base + "/" + rel).replace("\\", "/"), h, sums))
    laptop = root / "data" / "checksums" / "laptop-files-SHA256SUMS.txt"
    for h, p in read_sums(laptop):
        recorded.append((p, h, "data/checksums/laptop-files-SHA256SUMS.txt"))
    n_exact = n_red = n_exc = 0
    for p, h, src in recorded:
        if p in excluded:
            if p in actual:
                fails.append(f"recorded: {p} is listed as left out but present")
            else:
                n_exc += 1
        elif p in redacted:
            before, after = redacted[p]
            if h not in before:
                fails.append(f"recorded: {p}: 'before' SHA-256 in REDACTIONS.tsv is not the one in {src}")
            elif actual.get(p) != after:
                fails.append(f"recorded: {p}: redacted content differs from its 'after' SHA-256")
            else:
                n_red += 1
        elif p not in actual:
            fails.append(f"recorded: missing {p} (listed in {src})")
        elif actual[p] != h:
            fails.append(f"recorded: SHA-256 differs {p} (listed in {src})")
        else:
            n_exact += 1
    print(f"2. measurement-time checksums: {len(recorded)} entries; {n_exact} exact, "
          f"{n_red} redacted with matching original, {n_exc} left out", flush=True)
    covered = {p for p, _, _ in recorded}
    uncovered = [p for p in actual if p not in covered and not p.endswith("/SHA256SUMS")]
    print(f"   {len(uncovered)} files under data/raw have no measurement-time checksum "
          f"(checked by the release list only)", flush=True)

    # 3. tarballs
    if a.tarballs:
        tb = read_sums(a.tarballs / "TARBALLS.sha256")
        ok3 = 0
        for h, name in tb:
            p = a.tarballs / name
            if not p.exists():
                fails.append(f"tarballs: missing {name}")
            elif sha256_file(p) != h:
                fails.append(f"tarballs: SHA-256 differs {name}")
            else:
                ok3 += 1
        print(f"3. package files: {ok3}/{len(tb)} match", flush=True)

    for f in fails[:50]:
        print("FAIL", f)
    if len(fails) > 50:
        print(f"... and {len(fails) - 50} more")
    print("RESULT:", "PASS" if not fails else f"FAIL ({len(fails)} problems)")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
