# PREEMPT_RT on a Raspberry Pi 5 under a ROS 2 control loop

Code, measurement harness, analysis scripts and derived results of a study that compares three
Linux preemption models (PREEMPT_VOLUNTARY, PREEMPT and the merged PREEMPT_RT model) on a
Raspberry Pi 5 running a fixed-period ROS 2 control loop, cooled and thermally throttled, with an
x86-64 laptop as a secondary platform. The raw data (about 23 GB) are archived on
Zenodo (https://doi.org/10.5281/zenodo.24939353).

This repository is a release export of the author's private working repository (source commit
`1590f4f`, see `RELEASE.txt`). It has a fresh history. Some files were left out or redacted;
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

Download the `data-*.tar.xz` files from Zenodo (https://doi.org/10.5281/zenodo.24939353) into the repository root, then:

```sh
for f in data-*.tar.xz; do tar -xJf "$f"; done      # creates data/raw/<block>/...
python3 release/verify.py                           # checks every file (see below)
```

| Tarball | Contents (blocks under `data/raw/`) |
|---|---|
| `data-campaign.tar.xz` | The main campaign: three kernels x cooled/throttled x blocks a and b (RQ1, RQ3). |
| `data-energy.tar.xz` | Energy pilots and blocks (RQ2), with the session folders (room logs, chain logs). |
| `data-e2.tar.xz` | E2: the merged PREEMPT_RT model (6.12) against the pre-merge patch (6.6), with pilots. |
| `data-e3-iomix.tar.xz` | The iomix checks 1 and 2 and E3 (DDS transport) pilots, main sequence and part 2. |
| `data-e4.tar.xz` | E4: deeper throttling at a 60 C firmware limit, with the pilots at 60 and 65 C. |
| `data-e5a.tar.xz` | E5a: CPU isolation on the RT kernel, with pilots. |
| `data-x86.tar.xz` | The x86 replication E1 and its setup, final check and kexec start records. |
| `data-baseline-pilots.tar.xz` | The baseline noise block and the other pilots (cooling, freeze, handshake, HAT, preheat, profiles, stress, temperature limit, QoS sweep). |
| `data-diagnostics.tar.xz` | Diagnostics: fan calibration and levels, the SSH-stall and travel checks, UPS HAT records, the recovery-stick records. |

`release/verify.py` checks every file against `SHA256SUMS-release.txt`, every file that is not
redacted against the checksums recorded at measurement time (the Pi-side `SHA256SUMS` in each run
directory and `data/checksums/laptop-files-SHA256SUMS.txt`), and, for each redacted file, that its
original checksum (in `REDACTIONS.tsv`) is the one recorded at measurement time.

## Regenerate `data/derived/`

The data scripts use only the Python standard library (Python 3.12). `analysis/figures.py` also
needs matplotlib; the check used `python3-matplotlib` 3.6.3 from Ubuntu 24.04 (`requirements.txt`).
Run from the repository root, in this order (later commands read earlier outputs):

```sh
python3 analysis/derive.py baseline-rt-cooled-1 campaign-preempt-cooled-a campaign-preempt-cooled-b campaign-preempt-throttled-a campaign-preempt-throttled-b campaign-rt-cooled-a campaign-rt-cooled-b campaign-rt-throttled-a campaign-rt-throttled-b campaign-voluntary-cooled-a campaign-voluntary-cooled-b campaign-voluntary-throttled-a campaign-voluntary-throttled-b
python3 analysis/derive.py --out data/derived/runs-e2.csv baseline-rt-cooled-1 e2-k612-cooled-1 e2-k612-cooled-2 e2-k612-cooled-3 e2-k612-cooled-4 e2-k66-cooled-1 e2-k66-cooled-2 e2-k66-cooled-3 e2-k66-cooled-4 e2-k612-throttled-1 e2-k612-throttled-2 e2-k66-throttled-1 e2-k66-throttled-2
python3 analysis/derive.py --out data/derived/runs-e4.csv baseline-rt-cooled-1 campaign-voluntary-cooled-a campaign-voluntary-cooled-b campaign-voluntary-throttled-a campaign-voluntary-throttled-b campaign-preempt-cooled-a campaign-preempt-cooled-b campaign-preempt-throttled-a campaign-preempt-throttled-b campaign-rt-cooled-a campaign-rt-cooled-b campaign-rt-throttled-a campaign-rt-throttled-b e2-k612-throttled-1 e2-k612-throttled-2 e4-60-rt-1 e4-60-rt-2 e4-60-preempt-1 e4-60-preempt-2 e4-60-voluntary-1 e4-60-voluntary-2
python3 analysis/derive.py --out data/derived/runs-e5a.csv baseline-rt-cooled-1 campaign-rt-cooled-a campaign-rt-cooled-b e2-k612-cooled-1 e2-k612-cooled-2 e2-k612-cooled-3 e2-k612-cooled-4 e5a-a-1 e5a-b-1 e5a-b-2 e5a-a-2
python3 analysis/fan_levels.py
python3 analysis/baseline.py baseline-rt-cooled-1
python3 analysis/gate.py baseline-rt-cooled-1
python3 analysis/compare.py
python3 analysis/campaign_uv_check.py
python3 analysis/stress_breakdown.py
python3 analysis/kconfig_diff.py
python3 analysis/e2_compare.py --runs data/derived/runs-e2.csv
python3 analysis/stress_breakdown.py --set e2
python3 analysis/iomix_check.py data/raw/iomix-check-20261119T1357
python3 analysis/iomix_check.py data/raw/iomix-check2-20261123T2118 --rule2
python3 analysis/iomix_check.py data/raw/e3-pilot-20261125T1845 --rule3 --gate
python3 analysis/iomix_check.py data/raw/e3-pilot2-20261125T1919 --rule3 --gate
python3 analysis/iomix_check.py data/raw/e3-main-20261125T1946 --rule3 --method subnet
python3 analysis/iomix_check.py data/raw/e3-part2-20261126T0634 --rule3 --method subnet --kernel preempt --part1 data/raw/e3-main-20261125T1946
python3 harness/e4_sequence.py gate
python3 analysis/e4_compare.py --runs data/derived/runs-e4.csv
python3 harness/e5a_sequence.py gate
python3 analysis/e5a_compare.py
python3 analysis/energy.py pilot pilot-energy-1
python3 analysis/energy.py pilot pilot-energy-2
python3 analysis/energy.py pilot pilot-energy-3
python3 analysis/energy.py pilot pilot-energy-pmic-1 --source pmic
python3 analysis/energy.py block --glob 'energy-4-r*' --source pmic
python3 analysis/energy4_descriptives.py
python3 analysis/x86_compare.py data/raw/x86-e1-2026-11-29/x86-sequence-20261129T153840/runs
python3 analysis/stress_breakdown.py --set x86
python3 analysis/x86_run_summary.py data/raw/x86-final-2026-11-22/final-check-20261122T022512/check-x86-20261122T022155 data/derived/x86-check-20261122T022155-summary.md
python3 analysis/x86_run_summary.py data/raw/x86-setup-2026-11-22/dryrun-now-x86-20261121T201318/dryrun-now-x86-20261121T201318 data/derived/x86-dryrun-now-20261121T201318-summary.md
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

See `CITATION.cff`. Data: Zenodo (https://doi.org/10.5281/zenodo.24939353).

## Provenance

`docs/provenance.md` lists, for each rule file, when it was committed and when the first data it
governs were committed, from the private history.
