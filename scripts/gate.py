#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# ///
"""The root gate: run the tests of the root scripts and the import check,
then the gate of each folder a change touches and of each folder that takes
one of those.

Usage, from anywhere in the checkout:
    uv run scripts/gate.py [--base REF]   the root gate, for the difference
                                          against the merge base of REF
                                          (default main) and the work tree
    uv run scripts/gate.py --root         run the root checks only
    uv run scripts/gate.py --select       read changed paths on stdin, print
                                          the folders to gate as JSON
    uv run scripts/gate.py --folder F     run folder F's gate

Which folder takes which is read from allowed-imports.toml. A folder's gate
is the `gate:` line of its AGENTS.md, else its `scripts/check.sh`; a folder
with neither has no gate. A gate runs with bash from its folder.
"""

import argparse
import json
import os
import re
import subprocess
import sys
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
GATE_LINE = re.compile(r"^gate:\s*(.+)$", re.MULTILINE)
# The root checks: the root scripts' tests, ruff, Black and Pyright, and the
# import check. The root gate runs them first; CI runs them with --root in its
# `select` job.
ROOT_TESTS = (
    "uv run --no-project --with pytest pytest -p no:cacheprovider -q scripts"
    " && uv run --no-project --with ruff ruff check -q --line-length 100"
    " --config 'src = [\"scripts\"]' scripts"
    " && uv run --no-project --with black black --check -q --line-length 100 scripts"
    " && uv run --no-project --with pytest --with pyright pyright scripts"
    " && uv run scripts/imports.py"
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
        if images and images.group(1) in table:
            touched.add(images.group(1))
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


def run_gates(names: Iterable[str], root: Path) -> list[str]:
    """Run each folder's gate from its folder; return the folders that failed."""
    failed = []
    # `uv run scripts/gate.py` points VIRTUAL_ENV at the script's environment;
    # a gate's own `uv run` targets its folder's `.venv` and would warn.
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    for name in names:
        command = gate_command(root / name)
        if command is None:
            print(f"== {name}: no gate", flush=True)
            continue
        print(f"== {name}: {command}", flush=True)
        done = subprocess.run(["bash", "-c", command], cwd=root / name, env=env, check=False)
        if done.returncode != 0:
            failed.append(name)
    return failed


def changed(base: str, root: Path) -> list[str]:
    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(root), *args], check=True, capture_output=True, text=True
        ).stdout

    merge_base = git("merge-base", base, "HEAD").strip()
    return git("diff", "--name-only", merge_base).split()


def main() -> int:
    parser = argparse.ArgumentParser(description=str(__doc__).splitlines()[0])
    parser.add_argument("--base", default="main")
    parser.add_argument("--root", action="store_true")
    parser.add_argument("--select", action="store_true")
    parser.add_argument("--folder")
    args = parser.parse_args()

    if args.select:
        print(json.dumps(select(sys.stdin.read().split(), ROOT)))
        return 0
    if args.folder:
        failed = run_gates([args.folder], ROOT)
    else:
        print(f"== root: {ROOT_TESTS}", flush=True)
        tests = subprocess.run(["bash", "-c", ROOT_TESTS], cwd=ROOT, check=False)
        failed = [] if tests.returncode == 0 else ["root"]
        if not args.root:
            names = select(changed(args.base, ROOT), ROOT)
            print(f"Folders to gate: {' '.join(names) or 'none'}", flush=True)
            failed += run_gates(names, ROOT)
    if failed:
        print(f"Gates failed: {' '.join(failed)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
