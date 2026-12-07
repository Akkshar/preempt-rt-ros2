#!/usr/bin/env python3
"""Give the release export a fresh git history: one commit, public identity, no private history.

    python release/fresh_history.py --export <export dir> --modes <export-modes.txt>
        --name "Akkshar Ranjan" --email <public address> [--message <first line>]

Creates <export>/.git (refuses if it exists), sets the identity and core.autocrlf=false in the
new repository's own config, stages every file of the export by name (a path list, no -A),
restores the executable bit of the files listed in <modes>, and commits with author and committer
taken only from --name/--email (environment variables override any global git identity). Then
checks: author and committer are exactly the given identity; every committed blob equals the file
on disk (no line-ending conversion happened); the commit holds every file of the export.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys
from pathlib import Path


def git(export: Path, *args: str, env: dict | None = None, inp: str | None = None) -> str:
    return subprocess.run(["git", "-C", str(export), *args], check=True, capture_output=True, text=True,
                          encoding="utf-8", env=env, input=inp).stdout


def blob_id(p: Path) -> str:
    b = p.read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(b) + b).hexdigest()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--export", type=Path, required=True)
    ap.add_argument("--modes", type=Path, required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--email", required=True)
    ap.add_argument("--message", default="Public release of the preempt-rt-ros2 study")
    a = ap.parse_args(argv)
    export = a.export.resolve()
    if (export / ".git").exists():
        sys.exit(f"{export}/.git exists; this script only creates a fresh history")
    files = sorted(Path(dp, f).relative_to(export).as_posix() for dp, _, fs in os.walk(export) for f in fs)
    info = {l.split(": ", 1)[0]: l.split(": ", 1)[1] for l in (export / "RELEASE.txt").read_text("utf-8").splitlines()
            if ": " in l and not l.startswith(" ")}

    git(export, "init", "-q", "-b", "main")
    for k, v in (("user.name", a.name), ("user.email", a.email), ("core.autocrlf", "false"),
                 ("core.safecrlf", "false"), ("commit.gpgsign", "false")):
        git(export, "config", "--local", k, v)
    git(export, "add", "--pathspec-from-file=-", "--pathspec-file-nul", inp="\0".join(files) + "\0")
    for p in a.modes.read_text("utf-8").split():
        git(export, "update-index", "--chmod=+x", "--", p)
    env = {**os.environ, "GIT_AUTHOR_NAME": a.name, "GIT_AUTHOR_EMAIL": a.email,
           "GIT_COMMITTER_NAME": a.name, "GIT_COMMITTER_EMAIL": a.email}
    msg = (f"{a.message}\n\nRelease export of source commit {info['source commit'][:7]} of the private "
           f"working repository\n(see RELEASE.txt). Raw data: the Zenodo record named in README.md.\n")
    git(export, "commit", "-q", "--no-verify", "-F", "-", env=env, inp=msg)

    who = git(export, "log", "-1", "--format=%an <%ae>|%cn <%ce>").strip()
    want = f"{a.name} <{a.email}>"
    if who != f"{want}|{want}":
        sys.exit(f"identity check failed: {who}")
    committed = {}
    for line in git(export, "ls-files", "-s").splitlines():
        meta, path = line.split("\t", 1)
        committed[path] = meta.split()[1]
    missing = sorted(set(files) - set(committed))
    converted = sorted(p for p, oid in committed.items() if blob_id(export / p) != oid)
    if missing or converted:
        sys.exit(f"missing from commit: {missing[:10]}; changed by git on commit: {converted[:10]}")
    head = git(export, "rev-parse", "HEAD").strip()
    raw = git(export, "cat-file", "-p", "HEAD")
    print(raw.split("\n\n", 1)[0])
    print(f"HEAD {head}: {len(committed)} files, identity {want}, blobs equal the files on disk")
    return 0


if __name__ == "__main__":
    sys.exit(main())
