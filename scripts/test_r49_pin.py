"""Tests of scripts/r49_pin.py.

Run from the repository root:
    uv run --no-project --with pytest pytest -p no:cacheprovider scripts
"""

import subprocess
from pathlib import Path

import pytest

from r49_pin import check, move

PINS = '"@rails49/r49" = "0.6.0"\n"rails49-r49" = "0.6.0"\n'

# One file of each kind that names a version, as the folders hold them.
TREE = {
    "r49.toml": PINS,
    "a/pnpm-workspace.yaml": 'packages:\n  - "ui"\ncatalog:\n  "@rails49/r49": 0.6.0\n',
    "a/ui/package.json": '{"dependencies": {"@rails49/r49": "catalog:"}}\n',
    "a/pnpm-lock.yaml": (
        "catalogs:\n  default:\n    '@rails49/r49':\n      specifier: 0.6.0\n      version: 0.6.0\n\n"
        "importers:\n  .:\n    devDependencies:\n      '@rails49/r49':\n"
        "        specifier: 'catalog:'\n        version: 0.6.0\n\n"
        "packages:\n  '@rails49/r49@0.6.0':\n    resolution: {integrity: sha512-x}\n"
    ),
    "a/bin/test.sh": "uv run --with pytest==9.2.0 --with rails49-r49==0.6.0 pytest\n",
    "a/bin/tool.py": '# /// script\n# dependencies = [\n#   "rails49-r49==0.6.0",\n# ]\n# ///\n',
    "b/pyproject.toml": '[project]\nname = "b"\ndependencies = [\n    "rails49-r49==0.6.0",\n]\n',
    "b/uv.lock": (
        "version = 1\n\n"
        '[[package]]\nname = "b"\nsource = { editable = "." }\n'
        'dependencies = [\n    { name = "rails49-r49" },\n]\n\n'
        "[package.metadata]\n"
        'requires-dist = [{ name = "rails49-r49", specifier = "==0.6.0" }]\n\n'
        '[[package]]\nname = "rails49-r49"\nversion = "0.6.0"\n'
        'sdist = { url = "https://files.example.org/rails49_r49-0.6.0.tar.gz" }\n'
    ),
    "b/README.md": "Pinned at `rails49-r49==0.5.0` before.\n",
}


def tree(root: Path, changes: dict[str, str] | None = None) -> Path:
    """A git work tree holding TREE with `changes` applied."""
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    for path, text in {**TREE, **(changes or {})}.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text)
    return root


def test_a_tree_that_names_the_pinned_versions_passes(tmp_path: Path) -> None:
    assert check(tree(tmp_path)) == []


@pytest.mark.parametrize(
    ("path", "old", "package"),
    [
        ("a/pnpm-workspace.yaml", '"@rails49/r49": 0.6.0', "@rails49/r49"),
        ("a/ui/package.json", '"catalog:"', "@rails49/r49"),
        ("a/pnpm-lock.yaml", "'@rails49/r49@0.6.0'", "@rails49/r49"),
        ("a/pnpm-lock.yaml", "specifier: 0.6.0", "@rails49/r49"),
        ("a/pnpm-lock.yaml", "        version: 0.6.0", "@rails49/r49"),
        ("a/bin/test.sh", "rails49-r49==0.6.0", "rails49-r49"),
        ("a/bin/tool.py", "rails49-r49==0.6.0", "rails49-r49"),
        ("b/pyproject.toml", "rails49-r49==0.6.0", "rails49-r49"),
        ("b/uv.lock", 'specifier = "==0.6.0"', "rails49-r49"),
        ("b/uv.lock", 'version = "0.6.0"', "rails49-r49"),
    ],
)
def test_a_file_that_names_another_version_fails(
    tmp_path: Path, path: str, old: str, package: str
) -> None:
    new = old.replace("0.6.0", "0.5.0").replace('"catalog:"', '"0.5.0"')
    root = tree(tmp_path, {path: TREE[path].replace(old, new)})
    assert check(root) == [f"{path}: {package} 0.5.0, but r49.toml names 0.6.0"]


def test_an_untracked_file_is_read_and_an_ignored_one_is_not(tmp_path: Path) -> None:
    root = tree(
        tmp_path,
        {
            ".gitignore": "build/\n",
            "build/pyproject.toml": TREE["b/pyproject.toml"].replace("0.6.0", "0.5.0"),
        },
    )
    assert check(root) == []
    (root / "c").mkdir()
    (root / "c/pyproject.toml").write_text(
        TREE["b/pyproject.toml"].replace("0.6.0", "0.5.0")
    )
    assert check(root) == [
        "c/pyproject.toml: rails49-r49 0.5.0, but r49.toml names 0.6.0"
    ]


def test_the_repository_names_one_version_of_each() -> None:
    assert check(Path(__file__).resolve().parent.parent) == []


def test_move_rewrites_each_written_version_and_locks_each_lockfile_again(
    tmp_path: Path,
) -> None:
    root = tree(tmp_path)
    ran: list[tuple[list[str], Path]] = []
    move(root, "0.7.0", run=lambda command, cwd, check: ran.append((command, cwd)))

    assert (root / "r49.toml").read_text() == PINS.replace("0.6.0", "0.7.0")
    for path in [
        "a/pnpm-workspace.yaml",
        "a/bin/test.sh",
        "a/bin/tool.py",
        "b/pyproject.toml",
    ]:
        assert (root / path).read_text() == TREE[path].replace("0.6.0", "0.7.0"), path
    for path in ["a/ui/package.json", "a/pnpm-lock.yaml", "b/uv.lock", "b/README.md"]:
        assert (root / path).read_text() == TREE[path], path
    assert ran == [
        (["pnpm", "install", "--lockfile-only"], root / "a"),
        (["uv", "lock"], root / "b"),
    ]
