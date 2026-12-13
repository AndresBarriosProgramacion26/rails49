"""Every package.json that names `typescript` or `vitest` names the same range
for it (#1696).

occupancy keeps its TypeScript until #1696 settles it: its lint loads
typescript-eslint, which does not take TypeScript 7.
"""

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ("typescript", "vitest")
SECTIONS = ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies")
# (folder, package) pairs whose range need not match the others'.
EXCEPTIONS = {("occupancy", "typescript")}


def ranges(manifests: dict[str, dict]) -> dict[str, dict[str, str]]:
    """The range each manifest names for each of PACKAGES, keyed by package and
    then by the manifest's path, leaving out the exceptions."""
    found: dict[str, dict[str, str]] = {p: {} for p in PACKAGES}
    for path, manifest in manifests.items():
        folder = path.split("/")[0]
        for section in SECTIONS:
            for package, spec in manifest.get(section, {}).items():
                if package in found and (folder, package) not in EXCEPTIONS:
                    found[package][path] = spec
    return found


def disagreements(manifests: dict[str, dict]) -> dict[str, dict[str, str]]:
    """The packages named with more than one range, with every range named."""
    return {p: r for p, r in ranges(manifests).items() if len(set(r.values())) > 1}


def manifests() -> dict[str, dict]:
    paths = subprocess.run(
        ["git", "ls-files", "*package.json"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.split()
    return {p: json.loads((ROOT / p).read_text()) for p in paths}


def test_one_range_for_typescript_and_one_for_vitest() -> None:
    found = manifests()
    assert ranges(found)["typescript"] and ranges(found)["vitest"]
    assert disagreements(found) == {}


def test_two_ranges_disagree() -> None:
    found = {
        "look/package.json": {"devDependencies": {"typescript": "^7.0.2", "vitest": "^5.1.2"}},
        "control/ui/package.json": {"dependencies": {"vitest": "^3.0.5"}},
    }
    assert disagreements(found) == {
        "vitest": {"look/package.json": "^5.1.2", "control/ui/package.json": "^3.0.5"}
    }


def test_an_exception_is_left_out() -> None:
    found = {
        "look/package.json": {"devDependencies": {"typescript": "^7.0.2"}},
        "occupancy/package.json": {"devDependencies": {"typescript": "^5.4.5"}},
    }
    assert disagreements(found) == {}
