"""The deploy, run: the box's half against a checkout made under `tmp_path`.

A fake `ssh` saves the heredoc, and it is run here under `bash` with a fake
`docker` that writes down where it was run, the commit it was handed and its
arguments. The checkout on the box is one clone of the one repository at
`~/rails49`, and the stack is built from its `control` folder, so a sibling
folder an image takes (`../look`) comes from the same commit.
"""

import os
import shutil
import stat
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEPLOY = ROOT / "scripts/deploy.sh"


def executable(path: Path, script: str) -> None:
    path.write_text(script)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def git(where: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *args],
        cwd=where,
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


def test_the_box_builds_control_from_one_checkout_at_the_commit_it_pulled(
    tmp_path: Path,
) -> None:
    upstream = tmp_path / "upstream"
    (upstream / "control/scripts").mkdir(parents=True)
    (upstream / "look").mkdir()
    shutil.copy(ROOT / "scripts/store-root.sh", upstream / "control/scripts")
    (upstream / "look/file").write_text("before\n")
    git(upstream, "init", "-q", "-b", "main")
    git(upstream, "add", ".")
    git(upstream, "commit", "-q", "-m", "before")
    home = tmp_path / "home"
    home.mkdir()
    git(home, "clone", "-q", str(upstream), "rails49")
    (upstream / "look/file").write_text("after\n")
    git(upstream, "commit", "-q", "-am", "after")
    head = git(upstream, "rev-parse", "HEAD")

    binaries = tmp_path / "bin"
    binaries.mkdir()
    saved = tmp_path / "remote.sh"
    called = tmp_path / "called"
    executable(binaries / "ssh", f'#!/usr/bin/env bash\ncat > "{saved}"\n')
    executable(
        binaries / "docker",
        "#!/usr/bin/env bash\n"
        f'printf "%s\\n%s\\n%s\\n" "$PWD" "$CONTROL_COMMIT" "$*" > "{called}"\n',
    )
    env = {
        k: v for k, v in os.environ.items() if not k.startswith(("TC49_", "CONTROL_"))
    }
    env |= {"HOME": str(home), "PATH": f"{binaries}{os.pathsep}{env['PATH']}"}
    subprocess.run([str(DEPLOY)], env=env, check=True, capture_output=True)

    ran = subprocess.run(
        ["bash", str(saved)], env=env, capture_output=True, text=True, check=False
    )

    assert ran.returncode == 0, ran.stderr
    where, commit, args = called.read_text().splitlines()
    assert Path(where) == home / "rails49/control"
    assert commit == head
    assert (home / "rails49/look/file").read_text() == "after\n"
    assert "-f deploy/compose.yaml" in args and "up -d --build" in args
