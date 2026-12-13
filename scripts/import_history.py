# /// script
# requires-python = ">=3.12"
# ///
"""Append the history of another repository to this branch, in a folder.

Usage, from the root of a clean checkout:
    uv run scripts/import_history.py <path to a clone> [--note TEXT]

The folder takes the clone's directory name, which is also the repository's
name under rails49. Every commit reachable from the clone's `main` is replayed
in order on top of the current branch: each new commit holds the branch's
tree with the folder set to that commit's tree, and keeps its author,
committer, both dates and its message. A bare `#n` in a message becomes
`rails49/<repo>#n`. No tag is fetched. The history must be a line: each
commit has the one before it as a parent, and a merge's other parents must
already be in the history before it. Such a merge is replayed as one commit
with its own tree. Any other history is refused before anything is written.
Last, a row naming the source commit is added to IMPORTS.md in a commit of
its own; `--note` is appended to that commit's message.
"""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

ORG = "rails49"
IMPORTS = "IMPORTS.md"
IMPORTS_HEADER = """# Imported repositories

Each folder below holds the history of a former repository, imported by
`scripts/import_history.py` from the commit named here.

| Folder | Repository | Commit |
|---|---|---|
"""
BARE_REFERENCE = re.compile(rb"(?<![\w/.#&-])#(\d+)\b")
PERSON = re.compile(rb"^(.*) <(.*)> (\d+) ([+-]\d{4})$")


def rewrite_message(message: bytes, repo: str) -> bytes:
    """Return the message with each bare `#n` naming rails49/<repo>."""
    return BARE_REFERENCE.sub(f"{ORG}/{repo}#".encode() + rb"\1", message)


def git(
    *args: str, input: bytes | None = None, env: dict[str, str] | None = None
) -> bytes:
    return subprocess.run(
        ["git", *args],
        input=input,
        env={**os.environ, **(env or {})},
        check=True,
        capture_output=True,
    ).stdout


def person_env(role: str, line: bytes) -> dict[str, str]:
    match = PERSON.match(line)
    if match is None:
        raise SystemExit(f"cannot read {role} line: {line!r}")
    name, email, seconds, zone = (part.decode() for part in match.groups())
    prefix = f"GIT_{role.upper()}_"
    return {
        prefix + "NAME": name,
        prefix + "EMAIL": email,
        prefix + "DATE": f"@{seconds} {zone}",
    }


def check_linear(commits: list[str]) -> None:
    """Refuse a commit that does not follow the one before it.

    Each commit must have the previous one as a parent, and every other
    parent must be an ancestor of the previous one.
    """
    for previous, sha in zip(commits, commits[1:]):
        parents = git("rev-list", "--parents", "-n1", sha).decode().split()[1:]
        others = [parent for parent in parents if parent != previous]
        if len(others) == len(parents) or any(
            subprocess.run(
                ["git", "merge-base", "--is-ancestor", parent, previous]
            ).returncode
            for parent in others
        ):
            subject = git("log", "-1", "--format=%s", sha).decode().strip()
            raise SystemExit(f"{sha} ({subject}) brings commits that are not before it")


def replay(commits: list[str], folder: str) -> str:
    """Write one commit per source commit on top of HEAD; return the last."""
    base = [line for line in git("ls-tree", "-z", "HEAD").split(b"\0") if line]
    parent = git("rev-parse", "HEAD").decode().strip()
    for sha in commits:
        raw = git("cat-file", "commit", sha)
        header, _, message = raw.partition(b"\n\n")
        fields = dict(
            line.split(b" ", 1)
            for line in header.split(b"\n")
            if not line.startswith(b" ")
        )
        entry = b"040000 tree " + fields[b"tree"] + b"\t" + folder.encode()
        tree = (
            git("mktree", "-z", input=b"\0".join([*base, entry]) + b"\0")
            .decode()
            .strip()
        )
        env = person_env("author", fields[b"author"]) | person_env(
            "committer", fields[b"committer"]
        )
        parent = (
            git(
                "commit-tree",
                tree,
                "-p",
                parent,
                input=rewrite_message(message, folder),
                env=env,
            )
            .decode()
            .strip()
        )
    return parent


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "source", type=Path, help="path to a clone; its directory name is the folder"
    )
    parser.add_argument(
        "--note", default="", help="paragraph appended to the IMPORTS.md commit message"
    )
    args = parser.parse_args()
    folder = args.source.resolve().name

    if git("status", "--porcelain"):
        raise SystemExit("the working tree is not clean")
    if git("ls-tree", "HEAD", folder):
        raise SystemExit(f"{folder} is already in HEAD")

    ref = f"refs/import/{folder}"
    git("fetch", "-q", "--no-tags", str(args.source), f"main:{ref}")
    try:
        head = git("rev-parse", ref).decode().strip()
        commits = git("rev-list", "--reverse", "--topo-order", ref).decode().split()
        check_linear(commits)
        old = git("rev-parse", "HEAD").decode().strip()
        new = replay(commits, folder)
        git("update-ref", "HEAD", new, old)
        git("reset", "-q", "--hard")
    finally:
        git("update-ref", "-d", ref)

    imports = Path(IMPORTS)
    text = imports.read_text() if imports.exists() else IMPORTS_HEADER
    imports.write_text(text + f"| {folder} | {ORG}/{folder} | {head} |\n")
    git("add", IMPORTS)
    message = f"Import {ORG}/{folder} into {folder}/" + (
        f"\n\n{args.note}" if args.note else ""
    )
    git("commit", "-q", "-m", message)
    print(f"{folder}: {len(commits)} commits from {head}")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        sys.exit(f"{' '.join(error.cmd)}: {error.stderr.decode().strip()}")
