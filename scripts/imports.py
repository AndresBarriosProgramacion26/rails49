#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# ///
"""The import check: fail on an import between two folders that
allowed-imports.toml does not allow.

Usage, from anywhere in the checkout:
    python3 scripts/imports.py

It reads every Python, TypeScript and JavaScript file git lists (tracked, or
untracked and not ignored), test files included. An import between folders
is:
- a Python import of a top-level package a sibling folder provides: the last
  part of each `packages` entry of a `[tool.hatch.build.targets.wheel]` table
  in the sibling's pyproject.toml files, else the project name with `-` as `_`;
- a TypeScript or JavaScript import of a package a sibling folder names in one
  of its package.json files, or of a relative path that leads into a sibling.

An import is allowed if the sibling is in the folder's `takes`, and, where
`modules.<sibling>` narrows it, if the import is one of those modules or
inside one. It prints each import that is not allowed, with the file.
"""

import ast
import json
import posixpath
import re
import subprocess
import sys
import tomllib
from pathlib import Path

ALLOWED = "allowed-imports.toml"
ROOT = Path(__file__).resolve().parent.parent
PYTHON = (".py",)
SCRIPT = (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs")
SPECIFIER = re.compile(
    r"""\b(?:from|import)\s*['"]([^'"]+)['"]|\b(?:import|require)\s*\(\s*['"]([^'"]+)['"]\s*\)"""
)


def files(root: Path) -> list[str]:
    return subprocess.run(
        ["git", "-C", str(root), "ls-files", "-co", "--exclude-standard"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()


def provided(root: Path, paths: list[str], table: dict) -> tuple[dict, dict]:
    """The Python and the JavaScript package names, each mapped to the folder
    that provides it."""
    python: dict[str, str] = {}
    script: dict[str, str] = {}
    for path in paths:
        folder = path.split("/", 1)[0]
        if folder not in table or not (root / path).exists():
            continue
        name = posixpath.basename(path)
        if name == "pyproject.toml":
            manifest = tomllib.loads((root / path).read_text())
            wheel = manifest.get("tool", {}).get("hatch", {}).get("build", {})
            packages = wheel.get("targets", {}).get("wheel", {}).get("packages")
            if packages is None and "name" in manifest.get("project", {}):
                packages = [manifest["project"]["name"].replace("-", "_")]
            for package in packages or []:
                python[posixpath.basename(package)] = folder
        elif name == "package.json" and "/node_modules/" not in path:
            package = json.loads((root / path).read_text()).get("name")
            if package:
                script[package] = folder
    return python, script


def python_imports(text: str) -> list[str]:
    """Every absolute import, as dotted names; `from a import b` gives `a.b`."""
    names = []
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names += [f"{node.module}.{alias.name}" for alias in node.names]
    return names


def script_imports(text: str) -> list[str]:
    return [a or b for a, b in SPECIFIER.findall(text)]


def package_of(specifier: str) -> str:
    parts = specifier.split("/")
    return "/".join(parts[:2]) if specifier.startswith("@") else parts[0]


def allows(entry: dict, sibling: str, name: str) -> bool:
    if sibling not in entry.get("takes", []):
        return False
    modules = entry.get("modules", {}).get(sibling)
    if modules is None:
        return True
    return any(name == m or name.startswith(m + ".") for m in modules)


def check(root: Path) -> list[str]:
    """Each import between folders that is not allowed, as
    '<file> imports <name>', sorted."""
    table = tomllib.loads((root / ALLOWED).read_text())
    paths = files(root)
    python, script = provided(root, paths, table)
    offences = []
    for path in paths:
        folder = path.split("/", 1)[0]
        if folder not in table or not (root / path).exists():
            continue
        found: list[tuple[str, str]] = []  # sibling, import
        if path.endswith(PYTHON):
            for name in python_imports((root / path).read_text()):
                sibling = python.get(name.split(".")[0])
                if sibling and sibling != folder:
                    found.append((sibling, name))
        elif path.endswith(SCRIPT):
            for specifier in script_imports((root / path).read_text()):
                if specifier.startswith("."):
                    target = posixpath.normpath(posixpath.join(posixpath.dirname(path), specifier))
                    sibling = target.split("/", 1)[0]
                    if sibling in table and sibling != folder:
                        found.append((sibling, specifier))
                else:
                    sibling = script.get(package_of(specifier))
                    if sibling and sibling != folder:
                        found.append((sibling, specifier))
        for sibling, name in found:
            if not allows(table[folder], sibling, name):
                offences.append(f"{path} imports {name}")
    return sorted(set(offences))


def main() -> int:
    offences = check(ROOT)
    for offence in offences:
        print(offence)
    if offences:
        print(f"Imports not allowed by {ALLOWED}: {len(offences)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
