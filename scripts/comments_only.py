"""Check selected Python files against the merge base with origin/main."""

import argparse
import ast
import subprocess
import sys
from pathlib import Path


def code_tree(source: bytes) -> str:
    tree = ast.parse(source, type_comments=True)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if ast.get_docstring(node, clean=False) is not None:
                node.body.pop(0)
        elif isinstance(node, ast.TypeIgnore):
            # A moved line is not a different directive.
            node.lineno = 0
    return ast.dump(tree, include_attributes=False)


def git(*args: str, cwd: Path | None = None) -> bytes:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True).stdout


def failures(root: Path, base: str, paths: list[str]) -> list[str]:
    errors = []
    for arg in paths:
        relative = Path(arg)
        if relative.is_absolute() or ".." in relative.parts or relative.suffix != ".py":
            errors.append(f"{arg}: expected a repository-relative Python path")
            continue
        path = root / relative
        try:
            if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root):
                raise ValueError("working file missing or not a regular file in this repository")
            old = git("show", f"{base}:{relative.as_posix()}", cwd=root)
            if code_tree(old) != code_tree(path.read_bytes()):
                errors.append(f"{arg}: Python syntax tree differs")
        except subprocess.CalledProcessError:
            errors.append(f"{arg}: file was not present at the merge base")
        except (OSError, SyntaxError, UnicodeError, ValueError) as exc:
            errors.append(f"{arg}: {exc}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+")
    args = parser.parse_args(argv)
    try:
        root = Path(git("rev-parse", "--show-toplevel").decode().strip()).resolve()
        base = git("merge-base", "HEAD", "origin/main", cwd=root).decode().strip()
    except subprocess.CalledProcessError as exc:
        print(exc.stderr.decode(errors="replace").strip(), file=sys.stderr)
        return 1
    errors = failures(root, base, args.files)
    for error in errors:
        print(error, file=sys.stderr)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
