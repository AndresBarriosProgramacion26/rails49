# /// script
# requires-python = ">=3.12"
# ///
"""Keep every folder on the one version of each rails49/r49 package that
r49.toml names: `@rails49/r49` from npm and `rails49-r49` from PyPI.

Usage, from anywhere in the checkout:
    python3 scripts/r49_pin.py check            fail where a file names
                                                another version
    python3 scripts/r49_pin.py move <version>   set both packages to
                                                <version> in r49.toml and in
                                                every file that names one,
                                                then lock each lockfile again

The files are found, not listed: every tracked or untracked, not ignored,
file except Markdown and this tool's tests is read. A pnpm-workspace.yaml
catalog or package.json entry, a `rails49-r49==` requirement (pyproject.toml,
an inline script's metadata, a `--with` in a shell script), and each version
a pnpm-lock.yaml or uv.lock records count. `move` rewrites the first kind and runs
`pnpm install --lockfile-only` or `uv lock` beside each lockfile.
"""

import argparse
import re
import subprocess
import sys
import tomllib
from collections.abc import Callable
from pathlib import Path

from checkout import ROOT, files, text

PINS = "r49.toml"
# Files not read: the pin file, and these tests' fixtures.
SKIP = {PINS, "scripts/test_r49_pin.py"}
NPM = "@rails49/r49"
PYPI = "rails49-r49"
VERSION = r"[\^~]?\d[\w.+-]*"
# A version written by hand: what `move` rewrites.
WRITTEN = {
    NPM: re.compile(rf"""(['"]{re.escape(NPM)}['"]:[ \t]*['"]?)({VERSION})"""),
    PYPI: re.compile(rf"({re.escape(PYPI)}==)({VERSION})"),
}
# The versions pnpm records: package keys, and an entry's specifier and version.
PNPM_KEY = re.compile(rf"'{re.escape(NPM)}@([^'(]+)'")
PNPM_ENTRY = re.compile(
    rf"'{re.escape(NPM)}':\n\s+specifier: ([^\n]+)\n\s+version: ([^\n(]+)"
)
LOCK_COMMANDS = {
    "pnpm-lock.yaml": ["pnpm", "install", "--lockfile-only"],
    "uv.lock": ["uv", "lock"],
}

Run = Callable[..., object]


def pins(root: Path) -> dict[str, str]:
    return tomllib.loads((root / PINS).read_text())


def uv_lock_versions(data: object) -> list[str]:
    """Each version and `==` specifier a uv.lock records for rails49-r49."""
    found = []
    if isinstance(data, dict):
        if data.get("name") == PYPI:
            for key in ("version", "specifier"):
                if key in data:
                    found.append(data[key].removeprefix("=="))
        for value in data.values():
            found += uv_lock_versions(value)
    elif isinstance(data, list):
        for value in data:
            found += uv_lock_versions(value)
    return found


def versions(path: Path) -> dict[str, list[str]]:
    """The versions of each package the file names."""
    found = text(path)
    if found is None:
        return {}
    named = {
        package: [m.group(2) for m in pattern.finditer(found)]
        for package, pattern in WRITTEN.items()
    }
    if path.name == "pnpm-lock.yaml":
        named[NPM] += PNPM_KEY.findall(found)
        for specifier, version in PNPM_ENTRY.findall(found):
            if specifier.strip() != "'catalog:'":
                named[NPM].append(specifier.strip())
            named[NPM].append(version.strip())
    if path.name == "uv.lock":
        named[PYPI] += uv_lock_versions(tomllib.loads(found))
    return {package: found for package, found in named.items() if found}


def check(root: Path) -> list[str]:
    """One line for each file that names a version r49.toml does not."""
    pinned = pins(root)
    problems = []
    for path in files(root, SKIP):
        for package, found in versions(path).items():
            other = sorted(set(found) - {pinned[package]})
            if other:
                name = path.relative_to(root)
                problems.append(
                    f"{name}: {package} {', '.join(other)}, but {PINS} names {pinned[package]}"
                )
    return problems


def move(root: Path, version: str, run: Run = subprocess.run) -> None:
    """Set both packages to `version`: in r49.toml, in each file that names
    one by hand, then in each lockfile by its lock command."""
    pin_file = root / PINS
    pin_text = pin_file.read_text()
    for package in pins(root):
        pin_text = re.sub(
            rf'^("{re.escape(package)}" = )"[^"]*"',
            rf'\g<1>"{version}"',
            pin_text,
            flags=re.MULTILINE,
        )
    pin_file.write_text(pin_text)
    lockfiles = []
    for path in files(root, SKIP):
        if path.name in LOCK_COMMANDS:
            if versions(path):
                lockfiles.append(path)
            continue
        old = text(path)
        if old is None:
            continue
        moved = old
        for pattern in WRITTEN.values():
            moved = pattern.sub(lambda m: m.group(1) + version, moved)
        if moved != old:
            path.write_text(moved)
    for path in lockfiles:
        run(LOCK_COMMANDS[path.name], cwd=path.parent, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check")
    commands.add_parser("move").add_argument("version")
    args = parser.parse_args()
    if args.command == "move":
        move(ROOT, args.version)
    problems = check(ROOT)
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
