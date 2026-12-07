#!/usr/bin/env python3
"""Zenodo package of the release (Phase 3.4): reproducible xz tarballs of data/raw by block group,
their checksums, README-data.md and the repository zip.

    python release/zenodo.py tarballs --raw <dir>/data/raw --export <export dir> --out <zenodo dir>
    python release/zenodo.py package  --export <export dir> --out <zenodo dir>

`tarballs` writes data-<group>.tar.xz, one per group below, each unpacking to
data/raw/<block>/... It checks every file against the export's SHA256SUMS-release.txt while it
reads it. The tar stream is reproducible: entries sorted by path, mtime = the source commit date
(RELEASE.txt), owner and group 0 with empty names, mode 0644 for files and 0755 for folders, PAX
format (Python tarfile). It is compressed with `xz -6` (version and command recorded). The SHA-256
of each uncompressed tar stream is recorded too, so the content can be checked independently of
the xz build: `xz -dc data-<group>.tar.xz | sha256sum`.

`package` (after the export has its fresh git history) adds the repository zip (`git archive` of
the export's HEAD), copies of the release lists, verify.py and LICENSE-data, README-data.md and
TARBALLS.sha256 (SHA-256 of every other file in the package, `sha256sum -c` format).
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time
import zipfile
from datetime import datetime
from pathlib import Path

# (group, block patterns, description). A block belongs to the first group whose pattern matches.
GROUPS: list[tuple[str, list[str]]] = [
    ("campaign", ["campaign-*"]),
    ("energy", ["energy-*", "pilot-energy-*"]),
    ("e2", ["e2-*"]),
    ("e3-iomix", ["e3-*", "iomix-check-*", "iomix-check2-*"]),
    ("e4", ["e4-*", "pilot-e4-*"]),
    ("e5a", ["e5a-*", "pilot-e5a-*"]),
    ("x86", ["x86-*"]),
    ("baseline-pilots", ["baseline-rt-cooled-1", "pilot-*"]),
    ("diagnostics", ["diag-*", "fan-calibration", "ups-hat", "stick-recovery"]),
]
DESCRIPTION = {
    "campaign": "The main campaign: three kernels x cooled/throttled x blocks a and b (RQ1, RQ3).",
    "energy": "Energy pilots and blocks (RQ2), with the session folders (room logs, chain logs).",
    "e2": "E2: the merged PREEMPT_RT model (6.12) against the pre-merge patch (6.6), with pilots.",
    "e3-iomix": "The iomix checks 1 and 2 and E3 (DDS transport) pilots, main sequence and part 2.",
    "e4": "E4: deeper throttling at a 60 C firmware limit, with the pilots at 60 and 65 C.",
    "e5a": "E5a: CPU isolation on the RT kernel, with pilots.",
    "x86": "The x86 replication E1 and its setup, final check and kexec start records.",
    "baseline-pilots": "The baseline noise block and the other pilots (cooling, freeze, handshake, HAT, "
                       "preheat, profiles, stress, temperature limit, QoS sweep).",
    "diagnostics": "Diagnostics: fan calibration and levels, the SSH-stall and travel checks, UPS HAT "
                   "records, the recovery-stick records.",
}
XZ_ARGS = ["-6", "-T", "16", "--block-size=16MiB"]  # output does not depend on -T (>= 2)


def group_of(block: str) -> str | None:
    for g, pats in GROUPS:
        if any(fnmatch.fnmatchcase(block, p) for p in pats):
            return g
    return None


def release_info(export: Path) -> dict[str, str]:
    info = {}
    for line in (export / "RELEASE.txt").read_text(encoding="utf-8").splitlines():
        if ": " in line and not line.startswith(" "):
            k, v = line.split(": ", 1)
            info[k] = v
    return info


class HashingWriter:
    """File-like sink for tarfile's stream mode: hashes and counts what it forwards."""

    def __init__(self, f):
        self.f, self.h, self.n = f, hashlib.sha256(), 0

    def write(self, b: bytes) -> int:
        self.h.update(b)
        self.n += len(b)
        self.f.write(b)
        return len(b)


def tarinfo(name: str, mtime: int, size: int = 0, is_dir: bool = False) -> tarfile.TarInfo:
    ti = tarfile.TarInfo(name)
    ti.mtime, ti.uid, ti.gid, ti.uname, ti.gname = mtime, 0, 0, "", ""
    if is_dir:
        ti.type, ti.mode = tarfile.DIRTYPE, 0o755
    else:
        ti.type, ti.mode, ti.size = tarfile.REGTYPE, 0o644, size
    return ti


def build_tarball(raw: Path, blocks: list[str], dest: Path, mtime: int, sums: dict[str, str]) -> dict:
    xz = shutil.which("xz") or sys.exit("xz not found")
    tmp = dest.with_suffix(dest.suffix + ".part")
    files = nbytes = 0
    with tmp.open("wb") as out:
        proc = subprocess.Popen([xz, *XZ_ARGS, "-c"], stdin=subprocess.PIPE, stdout=out)
        hw = HashingWriter(proc.stdin)
        with tarfile.open(fileobj=hw, mode="w|", format=tarfile.PAX_FORMAT) as tf:
            for b in blocks:
                top = raw / b
                for dp, dns, fns in os.walk(top):
                    dns.sort()
                    rel_dir = Path(dp).relative_to(raw.parent.parent).as_posix()
                    tf.addfile(tarinfo(rel_dir, mtime, is_dir=True))
                    for fn in sorted(fns):
                        p = Path(dp) / fn
                        rel = p.relative_to(raw.parent.parent).as_posix()
                        data = p.read_bytes()
                        if sums.get(rel) != hashlib.sha256(data).hexdigest():
                            proc.kill()
                            sys.exit(f"{rel}: not in SHA256SUMS-release.txt or different")
                        tf.addfile(tarinfo(rel, mtime, len(data)), io.BytesIO(data))
                        files += 1
                        nbytes += len(data)
        proc.stdin.close()
        if proc.wait() != 0:
            sys.exit(f"xz failed for {dest.name}")
    os.replace(tmp, dest)
    h = hashlib.sha256()
    with dest.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return {"file": dest.name, "blocks": blocks, "files": files, "data_bytes": nbytes,
            "tar_bytes": hw.n, "tar_sha256": hw.h.hexdigest(), "xz_bytes": dest.stat().st_size,
            "xz_sha256": h.hexdigest()}


def cmd_tarballs(a) -> int:
    raw, out, export = a.raw.resolve(), a.out.resolve(), a.export.resolve()
    if raw.name != "raw" or raw.parent.name != "data":
        sys.exit("--raw must be a .../data/raw folder")
    out.mkdir(parents=True, exist_ok=True)
    info = release_info(export)
    mtime = int(datetime.fromisoformat(info["source commit date"]).timestamp())
    sums = {}
    for line in (export / "SHA256SUMS-release.txt").read_text(encoding="utf-8").splitlines():
        h, p = line.split("  ", 1)
        sums[p] = h
    blocks = sorted(p.name for p in raw.iterdir() if p.is_dir())
    loose = sorted(p.name for p in raw.iterdir() if p.is_file())
    by_group: dict[str, list[str]] = {g: [] for g, _ in GROUPS}
    for b in blocks:
        g = group_of(b)
        if g is None:
            sys.exit(f"block {b} matches no group")
        by_group[g].append(b)
    if loose != [".gitkeep"]:
        sys.exit(f"unexpected loose files in data/raw: {loose}")
    xz_version = subprocess.run(["xz", "--version"], capture_output=True, text=True).stdout.splitlines()[0]
    results = []
    only = set(a.only.split(",")) if a.only else None
    for g, _ in GROUPS:
        if only and g not in only:
            continue
        t = time.monotonic()
        print(f"{g}: {len(by_group[g])} blocks ...", flush=True)
        r = build_tarball(raw, by_group[g], out / f"data-{g}.tar.xz", mtime, sums)
        r["group"], r["seconds"] = g, round(time.monotonic() - t)
        print(f"  {r['files']} files, {r['data_bytes'] / 1e9:.2f} GB -> {r['xz_bytes'] / 1e9:.2f} GB, "
              f"{r['seconds']} s", flush=True)
        results.append(r)
    covered = sum(r["files"] for r in results)
    if not only and covered + 1 != len(sums):
        sys.exit(f"tarballs hold {covered} files + .gitkeep, release list has {len(sums)}")
    meta = {"mtime": mtime, "mtime_iso": info["source commit date"], "xz": xz_version,
            "xz_args": XZ_ARGS, "python": sys.version.split()[0], "tarballs": results}
    if only:
        # rebuilt some groups: keep the other groups' entries from the earlier full build
        old = json.loads((out.parent / "tarballs.json").read_text(encoding="utf-8"))
        for k in ("mtime", "xz", "xz_args"):
            if old[k] != meta[k]:
                sys.exit(f"tarballs.json: {k} was {old[k]!r}, now {meta[k]!r}; rebuild every group")
        new = {r["group"]: r for r in results}
        meta["tarballs"] = [new.get(t["group"], t) for t in old["tarballs"]]
        covered = sum(t["files"] for t in meta["tarballs"])
        if covered + 1 != len(sums):
            sys.exit(f"tarballs hold {covered} files + .gitkeep, release list has {len(sums)}")
    (out.parent / "tarballs.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    return 0


TITLE = "PREEMPT_RT on a Raspberry Pi 5 under a ROS 2 control loop: raw measurement data"

README_DATA = """\
# {title}

Raw measurement data of a study that compares three Linux preemption models (PREEMPT_VOLUNTARY,
PREEMPT and the merged PREEMPT_RT model) on a Raspberry Pi 5 running a fixed-period ROS 2 control
loop, cooled and thermally throttled, with an x86-64 laptop as a secondary platform.

Author: Akkshar Ranjan (Vellore Institute of Technology). Licence: CC BY 4.0 (`LICENSE-data`).
{cite}
Code, analysis scripts and derived results: {github} (also in `{zipname}` here). The code is MIT
licensed.

## Files

| File | Contents | Files inside | Data | Compressed |
|---|---|---|---|---|
{rows}
| `{zipname}` | The code repository (release export, source commit `{commit_short}`) | | | {zip_mb} |
| `SHA256SUMS-release.txt` | SHA-256 of every file under `data/raw/` in this release | | | |
| `REDACTIONS.tsv` | Every redacted file: rule, count, SHA-256 before and after | | | |
| `EXCLUDED.tsv` | Every file left out, with the reason | | | |
| `verify.py` | Checks the unpacked data (copy of `release/verify.py`) | | | |
| `TARBALLS.sha256` | SHA-256 of every other file in this record | | | |

Total: {nfiles} data files, {data_gb} GB unpacked, {xz_gb} GB compressed.

## Unpack and check

Unpack the code zip, then unpack every tarball inside the code folder, so the data land in
`data/raw/`:

```sh
sha256sum -c TARBALLS.sha256
unzip {zipname} && cd preempt-rt-ros2
for f in ../data-*.tar.xz; do tar -xJf "$f"; done
python3 release/verify.py
```

`verify.py` checks every file against `SHA256SUMS-release.txt`; every file that is not redacted
against the checksums recorded at measurement time (the Pi-side `SHA256SUMS` in each run folder
and `data/checksums/laptop-files-SHA256SUMS.txt` in the code); and, for each redacted file, that
its original checksum in `REDACTIONS.tsv` is the one recorded at measurement time.

The tarballs are reproducible: entries sorted by path, mtime {mtime_iso}, owner and group 0,
mode 0644/0755, PAX format, written by `release/zenodo.py` and compressed with `{xz_cmd}`
({xz_version}). On a 93 MB sample, this command gave the same output with 2, 8 and 20 threads
and with xz 5.4.5 and 5.8.3. SHA-256 of each uncompressed tar stream
(`xz -dc <file> | sha256sum`):

{tar_sums}

## Layout

Each block folder holds one folder per run, named `<block>-<condition>-<NNN>-<UTC start>` for the
Pi blocks. A Pi run folder holds, among others: `manifest.env` (kernel, command line, versions,
temperatures, phase times), `params.env`, `STATUS`, `cyclictest-hist.txt` and `cyclictest.json`
(kernel layer), `ros2-loop.csv` and `ros2-sink.csv` (application layer), `logic.vcd` and
`logic-cmd.txt` (the external logic analyser), `watchdog.csv` (telemetry every 0.5 s),
`stress-phase*.txt`, and `SHA256SUMS` (written on the Pi at the end of the run). Files that the
laptop added afterwards (the analyser capture, markers) are covered by
`data/checksums/laptop-files-SHA256SUMS.txt` in the code repository. The scripts in `analysis/`
read these files; `README.md` in the code lists the commands that regenerate every derived table.

## Redaction

The public copy differs from the private raw data in {n_red_files} files (user name, computer
name and a place name replaced, room-log notes blanked) and leaves out {n_exc} files (x86 boot journals and one
recovery-system configuration file), listed in `REDACTIONS.tsv` and `EXCLUDED.tsv` and explained in
`docs/REDACTION.md` in the code. No derived number depends on them: the regeneration check
(`docs/regeneration-check.md`) recomputed every derived file from this redacted copy. Four derived
files were committed before a later change to their script; the check shows that the script
version that wrote each one reproduces it from this copy.
"""


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def cmd_package(a) -> int:
    out, export = a.out.resolve(), a.export.resolve()
    meta = json.loads((out.parent / "tarballs.json").read_text(encoding="utf-8"))
    info = release_info(export)
    commit_short = info["source commit"][:7]
    head = subprocess.run(["git", "-C", str(export), "rev-parse", "HEAD"], check=True,
                          capture_output=True, text=True).stdout.strip()
    status = subprocess.run(["git", "-C", str(export), "status", "--porcelain"], check=True,
                            capture_output=True, text=True).stdout
    if status.strip():
        sys.exit("export has uncommitted changes; commit them first")
    zipname = "preempt-rt-ros2.zip"
    # core.eol=lf as well: with "* text=auto", git archive on Windows would otherwise write CRLF
    subprocess.run(["git", "-C", str(export), "-c", "core.autocrlf=false", "-c", "core.eol=lf", "archive",
                    "--format=zip", "--prefix=preempt-rt-ros2/", "-o", str(out / zipname), "HEAD"], check=True)
    # every member must be byte-identical to its git blob (what GitHub serves)
    blobs = {}
    for line in subprocess.run(["git", "-C", str(export), "ls-tree", "-r", "HEAD"], check=True,
                               capture_output=True, text=True).stdout.splitlines():
        entry, path = line.split("\t", 1)
        blobs["preempt-rt-ros2/" + path] = entry.split()[2]
    with zipfile.ZipFile(out / zipname) as zf:
        members = [m for m in zf.infolist() if not m.is_dir()]
        for m in members:
            data = zf.read(m)
            if hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() != blobs.get(m.filename):
                sys.exit(f"zip member differs from its git blob: {m.filename}")
    if len(members) != len(blobs):
        sys.exit(f"zip has {len(members)} files, HEAD has {len(blobs)}")
    print(f"zip: {len(members)} files, each identical to its git blob", flush=True)
    for name in ("SHA256SUMS-release.txt", "REDACTIONS.tsv", "EXCLUDED.tsv", "LICENSE-data"):
        shutil.copyfile(export / name, out / name)
    shutil.copyfile(export / "release" / "verify.py", out / "verify.py")
    tb = meta["tarballs"]
    rows = "\n".join(f"| `{t['file']}` | {DESCRIPTION[t['group']]} Blocks: {', '.join(t['blocks'])}. | "
                     f"{t['files']} | {t['data_bytes'] / 1e9:.2f} GB | {t['xz_bytes'] / 1e9:.2f} GB |" for t in tb)
    red = (export / "REDACTIONS.tsv").read_text(encoding="utf-8").splitlines()[1:]
    red_raw = {l.split("\t")[0] for l in red if l.startswith("data/raw/")}
    exc = [l for l in (export / "EXCLUDED.tsv").read_text(encoding="utf-8").splitlines()[1:]
           if l.startswith("data/raw/") and "Tier 1" in l]
    text = README_DATA.format(
        title=TITLE,
        github="https://github.com/Akkshar/preempt-rt-ros2", zipname=zipname, rows=rows,
        commit_short=commit_short, zip_mb=f"{(out / zipname).stat().st_size / 1e6:.1f} MB",
        nfiles=sum(t["files"] for t in tb), data_gb=f"{sum(t['data_bytes'] for t in tb) / 1e9:.2f}",
        xz_gb=f"{sum(t['xz_bytes'] for t in tb) / 1e9:.2f}", mtime_iso=meta["mtime_iso"],
        xz_cmd="xz " + " ".join(meta["xz_args"]), xz_version=meta["xz"],
        tar_sums="\n".join(f"    {t['tar_sha256']}  {t['file'][:-3]}" for t in tb),
        n_red_files=len(red_raw), n_exc=len(exc),
        cite=(f"\nCite as: Ranjan, A. ({meta['mtime_iso'][:4]}). {TITLE} [Data set]. Zenodo. "
              f"https://doi.org/{a.doi}\n" if a.doi else ""))
    (out / "README-data.md").write_text(text, encoding="utf-8", newline="\n")
    names = sorted(p.name for p in out.iterdir() if p.is_file() and p.name != "TARBALLS.sha256"
                   and not p.name.endswith(".part"))
    (out / "TARBALLS.sha256").write_text("".join(f"{sha256_file(out / n)}  {n}\n" for n in names),
                                         encoding="utf-8", newline="\n")
    print(f"package: {len(names) + 1} files; export HEAD {head}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("tarballs")
    t.add_argument("--raw", type=Path, required=True)
    t.add_argument("--export", type=Path, required=True)
    t.add_argument("--out", type=Path, required=True)
    t.add_argument("--only", help="comma list of groups (testing)")
    p = sub.add_parser("package")
    p.add_argument("--export", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--doi", default="", help="DOI of the Zenodo record, once reserved")
    a = ap.parse_args(argv)
    return cmd_tarballs(a) if a.cmd == "tarballs" else cmd_package(a)


if __name__ == "__main__":
    sys.exit(main())
