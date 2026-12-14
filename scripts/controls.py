#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# ///
"""The control check: fail on a generic control that the UI of control,
occupancy, dccex or look builds itself instead of taking from Shoelace.

Usage, from anywhere in the checkout:
    uv run scripts/controls.py

It reads every TypeScript and JavaScript file git lists (tracked, or
untracked and not ignored) under SOURCES, test files (`*.test.*`, `*.spec.*`) left out. It flags a
plain `<button`, `<input`, `<select` or `<textarea` followed by whitespace or
`>`, and a `role="…"` of one of ROLES. A flagged line passes if the line
directly above it holds `// own control:`. It prints each one that does not
pass as `<file>:<line>: <what>`.
"""

import re
import sys
from pathlib import Path

from checkout import ROOT, files

SOURCES = ("control/ui/src/", "occupancy/ui/src/", "dccex/ui/src/", "look/src/")
SCRIPT = (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs")
ROLES = (
    "button",
    "switch",
    "checkbox",
    "radio",
    "tab",
    "tablist",
    "slider",
    "menu",
    "menuitem",
    "dialog",
)
CONTROL = re.compile(
    r"<(?:button|input|select|textarea)(?=[\s>])|role=[\"'](?:" + "|".join(ROLES) + r")[\"']"
)
TEST = re.compile(r"\.(?:test|spec)\.[^/]+$")
MARK = "// own control:"


def check(root: Path) -> list[str]:
    """Each control that is not marked, as '<file>:<line>: <what>', in file and line order."""
    offences = []
    for path in files(root, ()):
        name = path.relative_to(root).as_posix()
        if not name.startswith(SOURCES) or not name.endswith(SCRIPT) or TEST.search(name):
            continue
        text = path.read_text()
        lines = text.splitlines()
        for match in CONTROL.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            if line > 1 and MARK in lines[line - 2]:
                continue
            offences.append(f"{name}:{line}: {match.group()}")
    return offences


def main() -> int:
    offences = check(ROOT)
    for offence in offences:
        print(offence)
    if offences:
        print(f"Controls that are not Shoelace and not marked: {len(offences)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
