#!/usr/bin/env python3
"""Build the public release export from one commit of the private repository (Phase 3.1-3.2).

    python release/export.py --commit <rev> --patterns <private.tsv> --out <dir> [--doi <doi>]

Reads the commit with `git archive` (line-ending conversion off) and checks every file against its
git blob id, so the export starts from the committed bytes. It never writes to the repository:
data/raw here is never edited; only the extracted copy is redacted. Under <dir> it writes:

  export/                  the public repository tree: allowlisted files, redacted, plus the
                           generated README.md, LICENSE, LICENSE-data, CITATION.cff,
                           requirements.txt, RELEASE.txt, REDACTIONS.tsv, EXCLUDED.tsv,
                           SHA256SUMS-release.txt, docs/REDACTION.md, docs/provenance.md
                           and the release tools (release/*.py, from the working tree)
  work/data/raw/           the redacted copy of data/raw (input of the regeneration check and
                           of the Zenodo tarballs)
  reference/data/derived/  data/derived exactly as committed (for the regeneration check)
  export-modes.txt         files that are executable in the commit (for the fresh history)
  privacy-scan.txt         the gate's report (labels, paths and counts; never the values)

Redaction rules (docs/REDACTION.md, generated here, explains them for readers):
  Tier 1, files left out: the x86 boot journals (Wi-Fi network name, access-point MAC addresses,
  USB serial numbers) and the recovery system's cloud-init user data.
  Tier 2, text replaced: every "replace:<token>" pattern of the private pattern file (user name,
  computer name), in every exported file, inside .gz files too; the `note` column of the
  energy room logs is blanked.
Gate: the privacy scan (release/privacy_scan.py, every pattern) of export/ and work/ must find
zero hits, or the export exits 1.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import privacy_scan  # noqa: E402
import zenodo  # noqa: E402  (tarball groups, shared with the README)

REPO = HERE.parent
AUTHOR = "Akkshar Ranjan"
AFFILIATION = "Vellore Institute of Technology"
GITHUB = "https://github.com/Akkshar/preempt-rt-ros2"
DATA_TITLE = "PREEMPT_RT on a Raspberry Pi 5 under a ROS 2 control loop: raw measurement data"

# ---- allowlist ------------------------------------------------------------------------------
# Order matters: the first matching rule decides. Anything that matches no rule is left out
# ("not on the allowlist") and listed, so a new file never goes public by default.
RULES: list[tuple[str, str, str]] = [  # (regex on the path, verdict, reason)
    (r"setup/x86-charge-cap\.sh|setup/tests/test-charge-cap\.sh", "exclude",
     "laptop battery maintenance written after E1; not part of the study"),
    (r"CLAUDE\.md|\.claude/.*", "exclude", "assistant configuration and working notes (private)"),
    (r"\.obsidian/.*", "exclude", "notebook app settings (private)"),
    (r"notebook/.*", "exclude", "lab notebook (private working notes)"),
    (r"paper/journal/.*|paper/ieee-access/.*", "exclude",
     "manuscript sources; private until the paper is published"),
    (r"paper/(paper\.tex|paper\.pdf|abstract\.md|introduction\.md|method\.md|results\.md|discussion\.md"
     r"|conclusion\.md|related-work\.md)", "exclude", "manuscript drafts; private until the paper is published"),
    (r"paper/(proposal|litreview-notes|journal-extension-plan|x86-replication-plan)\.md", "exclude",
     "planning notes (private)"),
    (r"data/raw/x86-[^/]+/(.+/)?(journal-[^/]*|kernel-boot[^/]*)\.txt", "exclude",
     "Tier 1: x86 boot journal; holds the Wi-Fi network name, access-point MAC addresses and USB serial numbers"),
    (r"data/raw/stick-recovery/nvme-user-data", "exclude",
     "Tier 1: cloud-init user data of the recovery system; holds account details and an SSH public key"),
    (r"data/raw/.*", "raw", ""),
    (r"\.gitattributes|\.gitignore", "repo", ""),
    (r"(analysis|harness|workloads|setup|kernel)/.*", "repo", ""),
    (r"data/(derived|checksums)/.*", "repo", ""),
    (r"paper/(analysis-rule|experiment-sequence|[a-z0-9-]+-rule)\.md", "repo", ""),
]
RULES_RX = [(re.compile(rx), v, why) for rx, v, why in RULES]
ROOM_LOG = re.compile(r"data/raw/[^/]+-sessions/room-log\.csv")

# Rule file -> the data/raw blocks it governs (for docs/provenance.md).
RULE_BLOCKS = {
    "paper/analysis-rule.md": ["baseline-rt-cooled-1", "campaign-*"],
    "paper/energy-rule.md": ["pilot-energy-*", "energy-*"],
    "paper/iomix-check-rule.md": ["iomix-check-20261119T1357"],
    "paper/iomix-check2-rule.md": ["iomix-check2-*"],
    "paper/x86-rule.md": ["x86-e1-*"],
    "paper/e2-patch-rule.md": ["e2-*"],
    "paper/e3-transport-rule.md": ["e3-pilot-*", "e3-pilot2-*", "e3-main-*"],
    "paper/e3-part2-rule.md": ["e3-part2-*"],
    "paper/e4-throttling-rule.md": ["pilot-e4-*", "e4-*"],
    "paper/e5a-isolation-rule.md": ["pilot-e5a-*", "e5a-*"],
}


def classify(path: str) -> tuple[str, str]:
    for rx, verdict, why in RULES_RX:
        if rx.fullmatch(path):
            return verdict, why
    return "exclude", "not on the allowlist"


# ---- helpers --------------------------------------------------------------------------------

def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def git_blob_id(b: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(b) + b).hexdigest()


def git(*args: str, text: bool = True) -> str:
    return subprocess.run(["git", "-C", str(REPO), *args], check=True, capture_output=True,
                          text=text, encoding="utf-8" if text else None).stdout


def replace_patterns(pats: list[privacy_scan.Pattern]) -> list[tuple[str, re.Pattern[bytes], bytes, bytes]]:
    return [(p.label, p.rx, p.token.encode(), p.anchor.encode()) for p in pats if p.token is not None]


def redact_text(data: bytes, reps) -> tuple[bytes, Counter]:
    low = data.lower()
    counts: Counter = Counter()
    for label, rx, token, anchor in reps:
        if anchor in low:
            data, n = rx.subn(token, data)
            if n:
                counts[label] += n
                low = data.lower()
    return data, counts


def blank_room_notes(data: bytes) -> tuple[bytes, int]:
    text = data.decode("utf-8")
    nl = "\r\n" if "\r\n" in text else "\n"
    rows = list(csv.reader(io.StringIO(text, newline="")))
    i = rows[0].index("note")
    n = 0
    for r in rows[1:]:
        if len(r) > i and r[i]:
            r[i] = ""
            n += 1
    out = io.StringIO(newline="")
    csv.writer(out, lineterminator=nl).writerows(rows)
    return out.getvalue().encode("utf-8"), n


def redact(path: str, data: bytes, reps) -> tuple[bytes, Counter]:
    """Tier 2 on one file; returns (new bytes, Counter(rule -> count))."""
    counts: Counter = Counter()
    if path.endswith(".gz") and data[:2] == b"\x1f\x8b":
        inner, c = redact_text(gzip.decompress(data), reps)
        if c:
            data = gzip.compress(inner, compresslevel=9, mtime=0)
            counts.update({f"{k} (inside .gz)": v for k, v in c.items()})
    else:
        data, c = redact_text(data, reps)
        counts.update(c)
    if ROOM_LOG.fullmatch(path):
        data, n = blank_room_notes(data)
        if n:
            counts["room-log note blanked (rows)"] += n
    return data, counts


def group_of(path: str) -> str:
    """EXCLUDED.tsv lists private folders as one line each, other left-out files by path."""
    for prefix in (".claude/", ".obsidian/", "notebook/", "paper/journal/", "paper/ieee-access/"):
        if path.startswith(prefix):
            return prefix
    return path


def fnmatch_block(block: str, pats: list[str]) -> bool:
    import fnmatch
    return any(fnmatch.fnmatchcase(block, p) for p in pats)


# ---- generated documents --------------------------------------------------------------------

def provenance_md(commit: str, raw_blocks: list[str]) -> str:
    """Each rule file's commit dates against the first data commit of its blocks (private history)."""
    def log(*paths: str) -> list[tuple[str, str]]:
        out = git("log", "--format=%h %cI", commit, "--", *paths).split("\n")
        return [tuple(l.split(" ", 1)) for l in out if l.strip()]  # newest first

    L = ["# Provenance: rule files and data", "",
         "Generated by `release/export.py` from the private repository's history (that history is",
         "not public: it is about 7 GiB and holds personal data). Commit ids below refer to it.",
         "Dates are commit dates (ISO 8601, with the laptop's UTC offset).", "",
         "For each rule file: when it was first committed, and when the first raw data of the blocks",
         "it governs were committed. A rule committed before its data was written before those data",
         "were seen. Later commits to a rule file are listed with their count; each rule file records",
         "its own amendments and deviations in its text.", "",
         "| rule file | blocks | rule first committed | first data commit | rule commits after first data |",
         "|---|---|---|---|---|"]
    notes = []
    for rule, pats in RULE_BLOCKS.items():
        rlog = log(rule)
        blocks = [b for b in raw_blocks if fnmatch_block(b, pats)]
        if not rlog or not blocks:
            notes.append(f"- {rule}: no history or no matching blocks found.")
            continue
        r_first = rlog[-1]
        # first commit that added any file under these blocks
        dlog = git("log", "--diff-filter=A", "--format=%h %cI", commit, "--",
                   *[f"data/raw/{b}" for b in blocks]).split("\n")
        dlog = [tuple(l.split(" ", 1)) for l in dlog if l.strip()]
        d_first = dlog[-1]
        when = datetime.fromisoformat
        after = [c for c in rlog if when(c[1]) > when(d_first[1])]
        before = "yes" if when(r_first[1]) < when(d_first[1]) else "**no**"
        nb = f"{len(blocks)} block" + ("s" if len(blocks) != 1 else "")
        L.append(f"| `{rule}` | {', '.join(pats)} ({nb}) | {r_first[1]} ({r_first[0]}) | "
                 f"{d_first[1]} ({d_first[0]}) | {len(after)} |")
        notes.append(f"- `{rule}`: committed before its first data: {before}.")
    L += ["", "Checks:", ""] + notes
    L += ["", "Notes:", "",
          "- `paper/analysis-rule.md` covers the baseline and the campaign. Its status line says it was",
          "  first committed while the baseline was running and before any baseline result was looked at.",
          "- `paper/experiment-sequence.md` is the agreed order of the experiments of 26-29 November,",
          "  not an analysis rule, so it is not listed.",
          "- Comparing commit times shows the order of commits only. The rule files' own status lines",
          "  give the agreement dates."]
    return "\n".join(L) + "\n"


README = """\
# PREEMPT_RT on a Raspberry Pi 5 under a ROS 2 control loop

Code, measurement harness, analysis scripts and derived results of a study that compares three
Linux preemption models (PREEMPT_VOLUNTARY, PREEMPT and the merged PREEMPT_RT model) on a
Raspberry Pi 5 running a fixed-period ROS 2 control loop, cooled and thermally throttled, with an
x86-64 laptop as a secondary platform. The raw data (about {raw_gb} GB) are archived on
{data_ref}.

This repository is a release export of the author's private working repository (source commit
`{commit_short}`, see `RELEASE.txt`). It has a fresh history. Some files were left out or redacted;
`docs/REDACTION.md` says which and why. No reported number depends on them: the regeneration check
in `docs/regeneration-check.md` recomputed every file in `data/derived/` from the redacted raw data.
Four files in `data/derived/` were committed before a later change to their script, so the current
scripts add columns or sections to them; the check lists them and shows that the script version
that wrote each one reproduces it from the redacted data.

## What is here

| Path | Contents |
|---|---|
| `analysis/` | Parsers, statistics and figures (`*.py`) and their tests (`test_*.py`). |
| `harness/` | Run orchestration on the Pi and the laptop, the safety watchdog, block definitions (`harness/blocks/`), the x86 sequencer (`harness/x86/`). Start with `harness/README.md`. |
| `workloads/ros2_loop/` | The ROS 2 control-loop and sink nodes (C++). |
| `kernel/` | Kernel build scripts and, per build, the configuration, source commit, toolchain, kernel release string, package checksums and the build log. |
| `setup/` | Pi and x86 setup scripts and the recorded software versions. |
| `paper/*-rule.md` | The analysis rules. Each was first committed before its experiment's data (`docs/provenance.md`). |
| `paper/experiment-sequence.md` | The agreed order of the experiments of 26-29 November 2026. |
| `data/derived/` | Every derived table and summary, regenerated from `data/raw/` by the commands below. |
| `data/checksums/` | SHA-256 of the raw files that the Pi-side `SHA256SUMS` files do not cover. |
| `data/raw/` | Empty here. Unpack the Zenodo tarballs into it. |
| `release/` | The tools that built this release, `release/verify.py` (checks the raw data) and `release/regen_check.py` (the regeneration check). |
| `REDACTIONS.tsv`, `EXCLUDED.tsv` | Every redacted file (rule, count, SHA-256 before and after) and every left-out path. |
| `SHA256SUMS-release.txt` | SHA-256 of every file under `data/raw/` in this release. |

Not here: the manuscript (until the paper is published), the lab notebook, planning notes, the
assistant configuration, and the files listed in `EXCLUDED.tsv`.

## Get the raw data

Download the `data-*.tar.xz` files from {data_ref} into the repository root, then:

```sh
for f in data-*.tar.xz; do tar -xJf "$f"; done      # creates data/raw/<block>/...
python3 release/verify.py                           # checks every file (see below)
```

| Tarball | Contents (blocks under `data/raw/`) |
|---|---|
{tar_rows}

`release/verify.py` checks every file against `SHA256SUMS-release.txt`, every file that is not
redacted against the checksums recorded at measurement time (the Pi-side `SHA256SUMS` in each run
directory and `data/checksums/laptop-files-SHA256SUMS.txt`), and, for each redacted file, that its
original checksum (in `REDACTIONS.tsv`) is the one recorded at measurement time.

## Regenerate `data/derived/`

The data scripts use only the Python standard library (Python 3.12). `analysis/figures.py` also
needs matplotlib; the check used `python3-matplotlib` 3.6.3 from Ubuntu 24.04 (`requirements.txt`).
Run from the repository root, in this order (later commands read earlier outputs):

```sh
{commands}
```

`python3 release/regen_check.py --tree . --reference <dir>` runs the same list, times each command
and compares every output with a reference copy of `data/derived/`. Its result for this release is
in `docs/regeneration-check.md`, with the run times on the author's laptop.

Figures: `python3 analysis/figures.py --out <dir>` (add `--style ieee` for the IEEE layout).

Tests run on Linux without the Pi (the regeneration check ran all of them in WSL):

```sh
for t in analysis/test_*.py harness/tests/test_*.py; do python3 "$t" || echo "FAIL $t"; done
for t in harness/tests/test-*.sh; do bash "$t" || echo "FAIL $t"; done
```

`harness/x86/tests/test-x86.sh` also needs root, stress-ng, cyclictest and the ROS 2 loop built in
WSL (see its header).

## Kernels

The three main Pi kernels are built from the Raspberry Pi vendor tree `rpi-6.12.y` (Linux
6.12.105), cross-compiled in WSL2 Ubuntu 24.04 (`kernel/build.sh rt|preempt|voluntary`;
`kernel/rebuild-all.sh` stages the script and builds all three). They differ in the chosen
preemption model and in the options that Kconfig changes as a consequence. The E2 kernel is `rpi-6.6.y` with the out-of-tree PREEMPT_RT patch (`kernel/build-e2.sh`). The x86
kernels are linux-stable v6.12.105 with Ubuntu 24.04's generic configuration as the base
(`kernel/build-x86.sh`). Each build's record is in `kernel/<model>/v2/` (`kernel/e2/`,
`kernel/x86/<model>/v2/`): `source-commit`, `toolchain`, `kernelrelease`, the full configuration,
`build.log.gz`, and the checksum of the package that was installed. The scripts expect the source
trees under `~/rt-study/` in WSL; `kernel/rebuild-all*.sh` name the repository path, so edit
`REPO=` first.

## Running the measurements

The harness, its parameters (`harness/params*.env`) and the run procedure are described in
`harness/README.md`. Hardware used:

- Raspberry Pi 5 (8 GB) with the Raspberry Pi Active Cooler;
- Waveshare UPS HAT (E) with four 21700 cells (Molicel P45B), under the Pi;
- Geekworm X1015 PCIe-to-M.2 board with a 128 GB NVMe drive (Ubuntu Server 24.04 boots from it);
- an 8-channel USB logic analyser (FX2, `fx2lafw` driver, `sigrok-cli`) on GPIO27 (pin 13);
- a Windows 11 laptop running `harness/campaign.py`, connected by Ethernet; the same laptop runs
  Ubuntu 24.04 for the x86 replication (`harness/x86/`, `paper/x86-rule.md`).

Software versions on the Pi are in `setup/pi-versions-2026-10-10.txt`; each run's
`manifest.env` records the kernel, command line, tool versions and temperatures it ran with.

## Licences

- Code (`analysis/`, `harness/`, `workloads/`, `setup/`, the scripts in `kernel/`, `release/`):
  MIT, see `LICENSE`.
- Data (`data/raw/` on Zenodo, `data/derived/`, `data/checksums/`) and the build records in
  `kernel/`: CC BY 4.0, see `LICENSE-data`.
- `kernel/x86/ubuntu-config-6.8.0-146-generic.gz` is Ubuntu's kernel configuration, included as
  the base of the x86 builds; it keeps its original terms.

## Citation

See `CITATION.cff`. Data: {data_ref}.

## Provenance

`docs/provenance.md` lists, for each rule file, when it was committed and when the first data it
governs were committed, from the private history.
"""

REDACTION_MD = """\
# Redaction

The private repository's `data/raw/` is never edited. This release starts from the committed files
of source commit `{commit_short}` (each checked against its git blob id) and changes only the
exported copy. Two tiers:

## Tier 1: files left out

| Files | Count | Why |
|---|---|---|
{tier1_rows}

The x86 boot journals were collected while setting up the laptop. No analysis script reads them.
The cloud-init user data belonged to the recovery USB system, not to any measurement.

## Tier 2: text replaced in the exported copy

| Rule | Replacement | Files | Replacements |
|---|---|---|---|
{tier2_rows}

- The user name of the author's accounts (Windows, WSL, the Pi and the x86 Ubuntu install) is
  replaced by `user`, for example in the analyser command lines (`logic-cmd.txt`), file paths in
  logs and build logs, and a few scripts.
- The Windows computer name (also the WSL host name in the build logs) is replaced by `laptop`.
- A place name in free-text notes is replaced by `[location]`: the description of block
  `pilot-energy-1` (in `harness/blocks/` and in its raw folder) and two UPS HAT notes. It was
  also in two room-log notes, which are blanked anyway. No analysis script reads these notes.
- The `note` column of the energy room logs (`data/raw/energy-*-sessions/room-log.csv`) is
  blanked. The notes were free-text personal remarks. The columns that `analysis/energy.py` reads
  (rounds, fan, AC, window, changed rounds) are unchanged.
- Gzip files are decompressed, changed and recompressed (`gzip`, level 9, no name, mtime 0).

Kept on purpose: the Pi's Ethernet MAC address (in the kernel command line of every
`manifest.env`), and the host names `rt-testbed` (Pi) and `rtx86` (x86 laptop), which the setup
scripts in this repository assign, and the UUID of the x86 laptop's root partition (in the x86
manifests and logs).

## Effect on checksums

A redacted file no longer matches the checksum recorded at measurement time.
`REDACTIONS.tsv` lists, for every redacted file, its SHA-256 before and after. `release/verify.py`
checks that each "before" value is the one the Pi's `SHA256SUMS` or
`data/checksums/laptop-files-SHA256SUMS.txt` recorded, and that each "after" value is the file in
this release. Files that are not redacted must match the recorded checksums exactly. Redacted
scripts (for example `harness/campaign.py`) also no longer match the `harness_sha256` values
recorded in the runs' manifests.

## Effect on results

None. `docs/regeneration-check.md` reruns every analysis command on the redacted data and
compares each output with the private repository's `data/derived/`.
"""


def tar_rows() -> str:
    return "\n".join(f"| `data-{g}.tar.xz` | {zenodo.DESCRIPTION[g]} |" for g, _ in zenodo.GROUPS)


def _write(exp: Path, rel: str, text: str) -> None:
    p = exp / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(text.encode("utf-8"))


def write_docs(exp: Path, work: Path, commit: str, doi: str) -> None:
    """README.md, CITATION.cff and docs/provenance.md (rewritable later, e.g. once the DOI is known)."""
    import regen_check  # noqa: E402  (command list, shared with the README)
    sums = (exp / "SHA256SUMS-release.txt").read_text(encoding="utf-8").splitlines()
    paths = [l.split("  ", 1)[1] for l in sums if l.strip()]
    raw_bytes = sum((work / p).stat().st_size for p in paths)
    raw_blocks = sorted({p.split("/")[2] for p in paths if p.count("/") >= 3})
    data_ref = (f"Zenodo (https://doi.org/{doi})" if doi else
                "Zenodo (the DOI is added here when the record is published)")
    _write(exp, "README.md", README.format(
        raw_gb=f"{raw_bytes / 1e9:.0f}", data_ref=data_ref, commit_short=commit[:7],
        tar_rows=tar_rows(), commands="\n".join(regen_check.command_lines())))
    doi_line = f'    doi: "{doi}"' if doi else '    notes: "DOI to be added when the Zenodo record is published."'
    _write(exp, "CITATION.cff", f"""cff-version: 1.2.0
message: "If you use this code or data, please cite it as below."
title: "PREEMPT_RT on a Raspberry Pi 5 under a ROS 2 control loop: code and analysis"
type: software
authors:
  - family-names: "Ranjan"
    given-names: "Akkshar"
    affiliation: "{AFFILIATION}"
license: MIT
repository-code: "{GITHUB}"
references:
  - type: data
    title: "{DATA_TITLE}"
    authors:
      - family-names: "Ranjan"
        given-names: "Akkshar"
    license: CC-BY-4.0
    publisher:
      name: Zenodo
{doi_line}
""")
    _write(exp, "docs/provenance.md", provenance_md(commit, raw_blocks))


def refresh_tools(exp: Path) -> None:
    """Copy release/*.py into an existing export again and update their lines in RELEASE.txt."""
    added = {}
    for f in sorted(HERE.glob("*.py")):
        dest = exp / "release" / f.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(f, dest)
        added[f"release/{f.name}"] = sha256(f.read_bytes())
    lines = (exp / "RELEASE.txt").read_text(encoding="utf-8").splitlines()
    i = lines.index("added from the working tree (not yet in the source commit):")
    j = i + 1
    while j < len(lines) and lines[j].startswith("  ") and "  release/" in lines[j]:
        j += 1
    lines[i + 1:j] = [f"  {h}  {p}" for p, h in added.items()]
    (exp / "RELEASE.txt").write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    print(f"refreshed {len(added)} tools in {exp / 'release'}")


# ---- main -----------------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--commit", required=True)
    ap.add_argument("--patterns", type=Path, required=True, help="private pattern file (never exported)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--doi", default="", help="Zenodo DOI of the data record, once known")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--update", action="store_true",
                    help="run again into an existing --out (after a pattern change): rewrite only the files "
                         "whose content changes; move export/.git aside first")
    ap.add_argument("--refresh-tools", action="store_true",
                    help="only copy release/*.py into <out>/export again (after a fix); run the privacy scan after")
    a = ap.parse_args(argv)

    out = a.out.resolve()
    if a.refresh_tools:
        refresh_tools(out / "export")
        info = {l.split(": ", 1)[0]: l.split(": ", 1)[1] for l in
                (out / "export" / "RELEASE.txt").read_text(encoding="utf-8").splitlines()
                if ": " in l and not l.startswith(" ")}
        write_docs(out / "export", out / "work", info["source commit"], a.doi)
        print("rewrote README.md, CITATION.cff, docs/provenance.md; run the privacy scan again")
        return 0
    if REPO in out.parents or out == REPO:
        sys.exit("--out must be outside the repository")
    if a.update:
        if not ((out / "export").is_dir() and (out / "work" / "data" / "raw").is_dir()):
            sys.exit(f"--update needs an earlier export in {out}")
        if (out / "export" / ".git").exists():
            sys.exit("--update: move export/.git aside first (the history is made again afterwards)")
    elif out.exists() and any(out.iterdir()):
        sys.exit(f"{out} exists and is not empty")
    pats = privacy_scan.load_patterns(a.patterns)
    reps = replace_patterns(pats)
    commit = git("rev-parse", "--verify", a.commit + "^{commit}").strip()
    commit_short = commit[:7]
    commit_date = git("show", "-s", "--format=%cI", commit).strip()
    tree = git("rev-parse", commit + "^{tree}").strip()
    raw_tree = git("rev-parse", commit + ":data/raw").strip()
    blob_of = {}
    for line in git("ls-tree", "-r", "--full-tree", commit).splitlines():
        meta, path = line.split("\t", 1)
        mode, kind, oid = meta.split()
        blob_of[path] = (mode, kind, oid)

    exp, work, ref = out / "export", out / "work", out / "reference"
    for d in (exp, work / "data" / "raw", ref / "data" / "derived"):
        d.mkdir(parents=True, exist_ok=True)

    redactions = []      # (path, rule, count, sha_before, sha_after)
    excluded_groups: dict[str, list[str]] = defaultdict(list)
    excluded_raw = []    # (path, reason, sha256)
    release_sums = {}    # data/raw path -> sha256 (as released)
    pi_sums: dict[str, bytes] = {}
    executables = []
    counts = Counter()
    changed: list[str] = []  # --update: files whose content changed (written again)
    seen: set[Path] = set()

    def put(dest: Path, data: bytes) -> None:
        seen.add(dest)
        if a.update and dest.is_file() and dest.read_bytes() == data:
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        if a.update:
            changed.append(dest.relative_to(out).as_posix())

    print(f"git archive {commit_short} ...", flush=True)
    proc = subprocess.Popen(["git", "-C", str(REPO), "-c", "core.autocrlf=false", "-c", "core.eol=lf",
                             "archive", "--format=tar", commit], stdout=subprocess.PIPE)
    with tarfile.open(fileobj=proc.stdout, mode="r|") as tf:
        for m in tf:
            if m.isdir() or m.name == "pax_global_header" or m.type == tarfile.XGLTYPE:
                continue
            if not m.isfile():
                sys.exit(f"unexpected tar member type {m.type!r}: {m.name}")
            path = m.name
            data = tf.extractfile(m).read()
            mode, kind, oid = blob_of[path]
            if kind != "blob" or git_blob_id(data) != oid:
                sys.exit(f"archive content of {path} does not match its git blob {oid}")
            if mode == "100755":
                executables.append(path)
            if path.endswith("/SHA256SUMS") and path.startswith("data/raw/"):
                pi_sums[path] = data
            if path.startswith("data/derived/"):
                put(ref / path, data)
            verdict, why = classify(path)
            counts[verdict] += 1
            if verdict == "exclude":
                if path.startswith("data/raw/"):
                    excluded_raw.append((path, why, sha256(data)))
                else:
                    excluded_groups[why].append(path)
                continue
            new, c = redact(path, data, reps)
            if c:
                before, after = sha256(data), sha256(new)
                for rule, n in sorted(c.items()):
                    redactions.append((path, rule, n, before, after))
            if verdict == "raw":
                dest = work / path
                release_sums[path] = sha256(new)
                if path == "data/raw/.gitkeep":
                    put(exp / path, new)
            else:
                dest = exp / path
                # --update: the work tree holds a copy of the code; keep it the same as the export
                if a.update and (work / path).is_file() and not path.startswith("data/derived/"):
                    put(work / path, new)
            put(dest, new)
            if counts["raw"] % 1000 == 0 and verdict == "raw":
                print(f"  raw files written: {counts['raw']}", flush=True)
    if proc.wait() != 0:
        sys.exit("git archive failed")
    print(f"members: {dict(counts)}", flush=True)
    if a.update:
        print(f"--update: {len(changed)} files written again", flush=True)
        for c in changed:
            print(f"  {c}", flush=True)
        generated = {"README.md", "LICENSE", "LICENSE-data", "CITATION.cff", "requirements.txt",
                     "RELEASE.txt", "REDACTIONS.tsv", "EXCLUDED.tsv", "SHA256SUMS-release.txt",
                     "docs/REDACTION.md", "docs/provenance.md", "docs/regeneration-check.md"}
        stale = [p for p in (work / "data" / "raw").rglob("*") if p.is_file() and p not in seen]
        stale += [p for p in exp.rglob("*") if p.is_file() and p not in seen
                  and p.relative_to(exp).as_posix() not in generated
                  and p.relative_to(exp).parts[0] not in (".git", "release")]
        for p in stale:
            print(f"  not in the commit (left in place, check it): {p}", flush=True)

    # Pi SHA256SUMS entries whose file was never committed (cannot be in the release).
    all_paths = set(blob_of)
    for sums_path, data in sorted(pi_sums.items()):
        base = sums_path.rsplit("/", 1)[0]
        for line in data.decode("utf-8").splitlines():
            if not line.strip():
                continue
            h, rel = line.split(None, 1)
            rel = rel.lstrip("*")
            p = os.path.normpath(base + "/" + rel).replace("\\", "/")
            if p not in all_paths:
                excluded_raw.append((p, f"listed in {sums_path.split('/')[-2]}/SHA256SUMS but never committed "
                                        "to the private repository", h))

    # release tools from the working tree
    added = {}
    for f in sorted(HERE.glob("*.py")):
        dest = exp / "release" / f.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(f, dest)
        added[f"release/{f.name}"] = sha256(f.read_bytes())

    # generated files
    def write(rel: str, text: str) -> None:
        _write(exp, rel, text)

    year = commit_date[:4]
    write("LICENSE", f"""MIT License

Copyright (c) {year} {AUTHOR}

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
""")
    write("LICENSE-data", f"""Data licence

Copyright (c) {year} {AUTHOR}

The data of this study are licensed under the Creative Commons Attribution 4.0
International License (CC BY 4.0): the raw data (data/raw/, published on Zenodo),
the derived data (data/derived/), the checksum lists (data/checksums/,
SHA256SUMS-release.txt) and the kernel build records under kernel/ (configurations,
build logs, source commits, toolchains, package checksums).

Summary: https://creativecommons.org/licenses/by/4.0/
Legal code: https://creativecommons.org/licenses/by/4.0/legalcode

Exception: kernel/x86/ubuntu-config-6.8.0-146-generic.gz is Ubuntu's kernel
configuration and keeps its original terms.

The code in this repository is licensed separately under the MIT License (LICENSE).
""")
    write("requirements.txt", "# Only analysis/figures.py needs a package outside the standard library.\n"
                              "# The regeneration check used python3-matplotlib 3.6.3 (Ubuntu 24.04).\n"
                              "matplotlib==3.6.3\n")
    built = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rel = [f"source repository: private (preempt-rt-ros2)",
           f"source commit: {commit}", f"source commit date: {commit_date}",
           f"source tree: {tree}", f"source data/raw tree: {raw_tree}",
           f"built (UTC): {built}", f"built by: release/export.py (Python {sys.version.split()[0]})",
           f"files from the commit: repo {counts['repo']}, raw {counts['raw']}, left out {counts['exclude']}",
           f"redacted files: {len({r[0] for r in redactions})}",
           "added from the working tree (not yet in the source commit):"]
    rel += [f"  {h}  {p}" for p, h in added.items()]
    rel += ["generated: README.md LICENSE LICENSE-data CITATION.cff requirements.txt RELEASE.txt",
            "  REDACTIONS.tsv EXCLUDED.tsv SHA256SUMS-release.txt docs/REDACTION.md docs/provenance.md",
            "  docs/regeneration-check.md (written by release/regen_check.py)"]
    write("RELEASE.txt", "\n".join(rel) + "\n")

    red_lines = ["path\trule\tcount\tsha256_before\tsha256_after"]
    red_lines += [f"{p}\t{r}\t{n}\t{b}\t{af}" for p, r, n, b, af in sorted(redactions)]
    write("REDACTIONS.tsv", "\n".join(red_lines) + "\n")
    exc_lines = ["path\tfiles\treason\tsha256"]
    exc_lines += [f"{p}\t1\t{why}\t{h}" for p, why, h in sorted(excluded_raw)]
    for why, paths in sorted(excluded_groups.items()):
        groups = Counter(group_of(p) for p in paths)
        exc_lines += [f"{g}\t{n}\t{why}\t-" for g, n in sorted(groups.items())]
    write("EXCLUDED.tsv", "\n".join(exc_lines) + "\n")
    write("SHA256SUMS-release.txt", "".join(f"{h}  {p}\n" for p, h in sorted(release_sums.items())))

    t1 = Counter()
    for p, why, _ in excluded_raw:
        if why.startswith("Tier 1"):
            key = "x86 boot journals (`data/raw/x86-*/**/journal-*.txt`, `kernel-boot*.txt`)" \
                if "journal" in why else "`data/raw/stick-recovery/nvme-user-data`"
            t1[(key, why.split(": ", 1)[1])] += 1
    tier1 = "\n".join(f"| {k} | {n} | {w} |" for (k, w), n in sorted(t1.items()))
    t2_files, t2_n = defaultdict(set), Counter()
    for p, r, n, _, _ in redactions:
        t2_files[r].add(p)
        t2_n[r] += n
    token = {p.label: p.token for p in pats if p.token}
    tier2 = "\n".join(
        f"| {r} | {('`' + token[r.split(' ')[0]] + '`') if r.split(' ')[0] in token else 'empty'} | "
        f"{len(t2_files[r])} | {t2_n[r]} |" for r in sorted(t2_files))
    write("docs/REDACTION.md", REDACTION_MD.format(commit_short=commit_short, tier1_rows=tier1, tier2_rows=tier2))
    write_docs(exp, work, commit, a.doi)
    (out / "export-modes.txt").write_text("".join(f"{p}\n" for p in executables), encoding="utf-8")

    # gate
    print("privacy scan ...", flush=True)
    n, hits = privacy_scan.scan_dirs([exp, work], pats, a.workers)
    lines = [f"privacy scan of {exp} and {work}: {n} files, {len(pats)} patterns",
             f"labels: {sorted({p.label for p in pats})}"]
    lines += [f"  {c:6d}  {lab:24s} {p}" for p, lab, c in sorted(hits)]
    lines.append("RESULT: " + ("PASS (zero hits)" if not hits else f"FAIL ({len(hits)} file/label hits)"))
    (out / "privacy-scan.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:2] + lines[-1:]))
    not_listed = excluded_groups.get("not on the allowlist", [])
    if not_listed:
        print(f"note: {len(not_listed)} files not on the allowlist were left out: {not_listed}")
    print(f"redactions: {len(redactions)} rows over {len({r[0] for r in redactions})} files; "
          f"left out: {len(excluded_raw)} raw entries, {sum(len(v) for v in excluded_groups.values())} other files")
    return 0 if not hits else 1


if __name__ == "__main__":
    sys.exit(main())
