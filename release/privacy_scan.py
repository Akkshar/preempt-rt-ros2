#!/usr/bin/env python3
"""Privacy scan for the release export. Reports pattern labels, paths and counts, never the values.

    python release/privacy_scan.py --patterns <private.tsv> <dir> [<dir> ...]

The pattern file is private and never part of the export or the repository. One pattern per line,
tab-separated:

    label <TAB> action <TAB> regex <TAB> anchor

- regex: a Python regular expression, matched case-insensitively on the raw bytes;
- anchor: a lower-case literal that every match contains (a fast pre-filter; the regex runs only on
  files whose lower-cased bytes contain the anchor in UTF-8 or UTF-16LE form);
- action: "replace:<token>" (export.py replaces matches with <token>) or "gate" (never replaced:
  a hit stops the export, and a person decides).

The scan reads every file under each directory (the .git folder too, if present), decompresses
.gz files, and also checks the relative paths themselves. Exit status: 0 = zero hits, 1 = hits,
2 = usage error.
"""
from __future__ import annotations

import argparse
import gzip
import os
import re
import sys
import zlib
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Pattern:
    label: str
    action: str
    regex: str
    anchor: str

    @property
    def rx(self) -> re.Pattern[bytes]:
        return re.compile(self.regex.encode(), re.IGNORECASE)

    @property
    def token(self) -> str | None:
        return self.action.split(":", 1)[1] if self.action.startswith("replace:") else None


def load_patterns(path: Path) -> list[Pattern]:
    pats = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) != 4:
            raise SystemExit(f"{path}:{n}: expected 4 tab-separated fields")
        label, action, regex, anchor = parts
        if not (action == "gate" or action.startswith("replace:")):
            raise SystemExit(f"{path}:{n}: action must be 'gate' or 'replace:<token>'")
        if anchor != anchor.lower() or not anchor:
            raise SystemExit(f"{path}:{n}: anchor must be a non-empty lower-case literal")
        pats.append(Pattern(label, action, regex, anchor))
    if not pats:
        raise SystemExit(f"{path}: no patterns")
    return pats


def count_hits(data: bytes, pats: list[Pattern]) -> dict[str, int]:
    """label -> number of matches in data (UTF-8/bytes form; UTF-16LE text is checked by anchor)."""
    low = data.lower()
    hits: dict[str, int] = {}
    for p in pats:
        a8 = p.anchor.encode()
        if a8 in low:
            n = len(p.rx.findall(data))
            if n:
                hits[p.label] = hits.get(p.label, 0) + n
        a16 = p.anchor.encode("utf-16-le")
        if a16 in low:  # wide text: count anchor occurrences (conservative)
            hits[p.label + " (utf-16)"] = hits.get(p.label + " (utf-16)", 0) + low.count(a16)
    return hits


def file_payloads(path: Path) -> list[tuple[str, bytes]]:
    """(suffix, bytes) to scan: the file itself, plus its decompressed content if it is gzip."""
    data = path.read_bytes()
    out = [("", data)]
    if data[:2] == b"\x1f\x8b":
        try:
            out.append(("[gunzip]", gzip.decompress(data)))
        except (OSError, EOFError, zlib.error) as e:
            out.append(("[gunzip-failed]", repr(e).encode()))
    return out


_PATS: list[Pattern] = []


def _init(pats: list[Pattern]) -> None:
    global _PATS
    _PATS = pats


def _scan_one(args: tuple[str, str]) -> list[tuple[str, str, int]]:
    root, rel = args
    found = []
    for k, v in count_hits(rel.encode("utf-8", "surrogateescape"), _PATS).items():
        found.append((rel + " [path]", k, v))
    for suffix, data in file_payloads(Path(root) / rel):
        if suffix == "[gunzip-failed]":
            found.append((rel + " " + suffix, "unreadable gzip", 1))
            continue
        for k, v in count_hits(data, _PATS).items():
            found.append((rel + (" " + suffix if suffix else ""), k, v))
    return found


def scan_dirs(dirs: list[Path], pats: list[Pattern], workers: int = 8) -> tuple[int, list[tuple[str, str, int]]]:
    """Return (files scanned, [(path, label, count)]) over every file under dirs."""
    jobs = []
    for d in dirs:
        for dp, dns, fns in os.walk(d):
            dns.sort()
            for fn in sorted(fns):
                full = Path(dp) / fn
                jobs.append((str(d), full.relative_to(d).as_posix()))
    hits: list[tuple[str, str, int]] = []
    with ProcessPoolExecutor(max_workers=workers, initializer=_init, initargs=(pats,)) as ex:
        for res in ex.map(_scan_one, jobs, chunksize=16):
            hits.extend(res)
    return len(jobs), hits


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--patterns", type=Path, required=True, help="private pattern file (see module doc)")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--report", type=Path, help="also write the report to this file")
    ap.add_argument("dirs", type=Path, nargs="+")
    a = ap.parse_args(argv)
    pats = load_patterns(a.patterns)
    for d in a.dirs:
        if not d.is_dir():
            print(f"not a directory: {d}", file=sys.stderr)
            return 2
    n, hits = scan_dirs(a.dirs, pats, a.workers)
    lines = [f"privacy scan: {len(pats)} patterns, labels {sorted({p.label for p in pats})}",
             f"directories: {[str(d) for d in a.dirs]}", f"files scanned: {n}",
             f"hits: {sum(c for _, _, c in hits)} in {len({p for p, _, _ in hits})} files"]
    lines += [f"  {c:6d}  {lab:24s} {p}" for p, lab, c in sorted(hits)]
    lines.append("RESULT: " + ("PASS (zero hits)" if not hits else "FAIL"))
    text = "\n".join(lines) + "\n"
    print(text, end="")
    if a.report:
        a.report.write_text(text, encoding="utf-8")
    return 0 if not hits else 1


if __name__ == "__main__":
    sys.exit(main())
