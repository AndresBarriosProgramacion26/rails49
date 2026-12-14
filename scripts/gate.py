#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# ///
"""The root gate: run the tests of the root scripts, the import check and the
control check, then the gate of each folder a change touches and of each
folder that takes one of those.

Usage, from anywhere in the checkout:
    uv run scripts/gate.py [--base REF]   the root gate, for the difference
                                          against the merge base of REF
                                          (default main) and the work tree
    uv run scripts/gate.py --root         run the root checks only
    uv run scripts/gate.py --select       read changed paths on stdin, print
                                          the folders to gate as JSON
    uv run scripts/gate.py --folder F     run folder F's gate
    --rerun                               run each folder's gate even if it
                                          passed before on the same files

Which folder takes which is read from allowed-imports.toml, whose header
says what `image_from` selects. A folder's gate is the `gate:` line of its
AGENTS.md, else its `scripts/check.sh`; a folder with neither has no gate.
A gate runs with bash from its folder, and the seconds it took are printed.

A folder gate that passes is recorded with a hash of the files it reads: every
file of the folder and of each folder it takes, not of its `image_from`, that
git tracks or that is untracked and not ignored, the root files that select
every folder, r49.toml, and the workflows that select the folder. A folder
whose hash matches a recorded pass prints "passed before, not run" and counts
as passed. The record is in the git common directory, shared by every
worktree, and keeps the last few passes of each folder. The hash covers files,
not installed packages: after changing those, run with --rerun. The root
checks run every time.
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Iterable
from pathlib import Path

from checkout import ALLOWED, ROOT, allowed

# A change to one of these root files selects every folder.
EVERY = {ALLOWED, "scripts/gate.py", ".github/workflows/ci.yml"}
# The release workflow and the image workflow of each stack it calls: a change
# to one touches installation, whose gate lints them, and the stack, whose
# tests read its image workflow.
RELEASE = ".github/workflows/release.yml"
IMAGES = re.compile(r"^\.github/workflows/images-(.+)\.yml$")
# The folder of a stack whose name is not a folder's.
STACK_FOLDER = {"occupancy-service": "occupancy"}
GATE_LINE = re.compile(r"^gate:\s*(.+)$", re.MULTILINE)
R49_PIN = "r49.toml"
# The record of passes, in the git common directory, and how many it keeps of
# each folder.
RECORD = "gate-passes.json"
KEPT = 8
# The root checks: the root scripts' tests, ruff, Black and Pyright, the
# import check and the control check. The root gate runs them first; CI runs them with --root in its
# `select` job.
ROOT_TESTS = (
    "uv run --no-project --with pytest pytest -p no:cacheprovider -q scripts"
    " && uv run --no-project --with ruff ruff check -q --line-length 100"
    " --config 'src = [\"scripts\"]' scripts"
    " && uv run --no-project --with black black --check -q --line-length 100 scripts"
    " && uv run --no-project --with pytest --with pyright pyright scripts"
    " && uv run scripts/imports.py"
    " && uv run scripts/controls.py"
)


def folders(root: Path) -> list[str]:
    return sorted(allowed(root))


def select(paths: Iterable[str], root: Path) -> list[str]:
    """The folders whose gates run for these changed paths: each folder
    touched, and each folder that takes one of them."""
    table = allowed(root)
    touched: set[str] = set()
    for path in paths:
        if path in EVERY:
            return sorted(table)
        folder = path.split("/", 1)[0]
        if "/" in path and folder in table:
            touched.add(folder)
        images = IMAGES.match(path)
        if path == RELEASE or images:
            touched.add("installation")
        if images:
            stack = STACK_FOLDER.get(images.group(1), images.group(1))
            if stack in table:
                touched.add(stack)
    takers = {name for name, entry in table.items() if touched & set(entry.get("takes", []))}
    return sorted(touched | takers)


def gate_command(folder: Path) -> str | None:
    agents = folder / "AGENTS.md"
    if agents.exists():
        found = GATE_LINE.search(agents.read_text())
        if found:
            return found.group(1).strip()
    if os.access(folder / "scripts" / "check.sh", os.X_OK):
        return "./scripts/check.sh"
    return None


def git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args], check=True, capture_output=True, text=True
    ).stdout


def fingerprint(name: str, root: Path) -> str:
    """A hash of the files folder NAME's gate reads, as they are in the work tree."""
    takes = allowed(root).get(name, {}).get("takes", [])
    listed = git(
        root, "ls-files", "--cached", "--others", "--exclude-standard", "-z", "--", name, *takes
    ).split("\0")
    workflows = [
        f".github/workflows/{path.name}"
        for path in (root / ".github" / "workflows").glob("*.yml")
        if name in select([f".github/workflows/{path.name}"], root)
    ]
    digest = hashlib.sha256()
    for path in sorted({*listed, *EVERY, R49_PIN, *workflows} - {""}):
        if (root / path).is_file():
            content = hashlib.sha256((root / path).read_bytes()).hexdigest()
            digest.update(f"{path}\0{content}\n".encode())
    return digest.hexdigest()


def record_file(root: Path) -> Path:
    common = git(root, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    return Path(common) / RECORD


def passes(root: Path) -> dict[str, list[str]]:
    path = record_file(root)
    return json.loads(path.read_text()) if path.exists() else {}


def remember(name: str, digest: str, root: Path) -> None:
    record = passes(root)
    record[name] = [d for d in record.get(name, []) if d != digest][1 - KEPT :] + [digest]
    path = record_file(root)
    temp = path.with_name(f"{RECORD}.{os.getpid()}")
    temp.write_text(json.dumps(record))
    temp.replace(path)


def run_gates(names: Iterable[str], root: Path, rerun: bool = False) -> list[str]:
    """Run each folder's gate from its folder, unless it passed before on the
    same files; return the folders that failed."""
    failed = []
    # `uv run scripts/gate.py` points VIRTUAL_ENV at the script's environment;
    # a gate's own `uv run` targets its folder's `.venv` and would warn.
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    for name in names:
        command = gate_command(root / name)
        if command is None:
            print(f"== {name}: no gate", flush=True)
            continue
        digest = fingerprint(name, root)
        if not rerun and digest in passes(root).get(name, []):
            print(f"== {name}: passed before, not run", flush=True)
            continue
        print(f"== {name}: {command}", flush=True)
        start = time.monotonic()
        done = subprocess.run(["bash", "-c", command], cwd=root / name, env=env, check=False)
        seconds = time.monotonic() - start
        if done.returncode == 0:
            remember(name, digest, root)
            print(f"== {name}: passed in {seconds:.0f} s", flush=True)
        else:
            failed.append(name)
            print(f"== {name}: failed in {seconds:.0f} s", flush=True)
    return failed


def changed(base: str, root: Path) -> list[str]:
    merge_base = git(root, "merge-base", base, "HEAD").strip()
    return git(root, "diff", "--name-only", merge_base).split()


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(description=str(__doc__).splitlines()[0])
    parser.add_argument("--base", default="main")
    parser.add_argument("--root", action="store_true")
    parser.add_argument("--select", action="store_true")
    parser.add_argument("--folder")
    parser.add_argument("--rerun", action="store_true")
    args = parser.parse_args(argv)

    if args.select:
        print(json.dumps(select(sys.stdin.read().split(), root)))
        return 0
    if args.folder:
        failed = run_gates([args.folder], root, args.rerun)
    else:
        print(f"== root: {ROOT_TESTS}", flush=True)
        tests = subprocess.run(["bash", "-c", ROOT_TESTS], cwd=root, check=False)
        failed = [] if tests.returncode == 0 else ["root"]
        if not args.root:
            names = select(changed(args.base, root), root)
            print(f"Folders to gate: {' '.join(names) or 'none'}", flush=True)
            failed += run_gates(names, root, args.rerun)
    if failed:
        print(f"Gates failed: {' '.join(failed)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
