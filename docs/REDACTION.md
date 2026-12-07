# Redaction

The private repository's `data/raw/` is never edited. This release starts from the committed files
of source commit `1590f4f` (each checked against its git blob id) and changes only the
exported copy. Two tiers:

## Tier 1: files left out

| Files | Count | Why |
|---|---|---|
| `data/raw/stick-recovery/nvme-user-data` | 1 | cloud-init user data of the recovery system; holds account details and an SSH public key |
| x86 boot journals (`data/raw/x86-*/**/journal-*.txt`, `kernel-boot*.txt`) | 15 | x86 boot journal; holds the Wi-Fi network name, access-point MAC addresses and USB serial numbers |

The x86 boot journals were collected while setting up the laptop. No analysis script reads them.
The cloud-init user data belonged to the recovery USB system, not to any measurement.

## Tier 2: text replaced in the exported copy

| Rule | Replacement | Files | Replacements |
|---|---|---|---|
| computer-name | `laptop` | 1 | 1 |
| computer-name (inside .gz) | `laptop` | 5 | 7 |
| location | `[location]` | 6 | 6 |
| room-log note blanked (rows) | empty | 3 | 3 |
| username | `user` | 316 | 325 |
| username (inside .gz) | `user` | 13 | 26737 |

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
