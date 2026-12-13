"""`scripts/deploy.sh`, with a fake `ssh` on the `PATH` that runs the box's half here."""

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
OCCUPANCY_ENV = Path("/etc/rails49/occupancy.env")


@pytest.mark.skipif(OCCUPANCY_ENV.exists(), reason=f"{OCCUPANCY_ENV} is on this machine")
def test_a_box_with_no_occupancy_env_stops_with_a_sentence_naming_it(tmp_path: Path) -> None:
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    ssh = bin_ / "ssh"
    ssh.write_text('#!/bin/sh\nexec bash -c "$2"\n')
    ssh.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith("OCCUPANCY_")}
    done = subprocess.run(
        [str(ROOT / "scripts" / "deploy.sh")],
        env=env | {"HOME": str(tmp_path), "PATH": f"{bin_}{os.pathsep}{env['PATH']}"},
        capture_output=True,
        text=True,
    )
    assert done.returncode != 0
    assert f"this box has no {OCCUPANCY_ENV}" in done.stderr


@pytest.mark.parametrize(
    ("box", "args", "to", "branch"),
    [
        (None, [], "rails49", "main"),
        ("user@box", [], "user@box", "main"),
        (None, ["try-a-model"], "rails49", "try-a-model"),
    ],
)
def test_the_box_is_the_ssh_alias_rails49_unless_occupancy_service_box_names_one(
    tmp_path: Path, box: str | None, args: list[str], to: str, branch: str
) -> None:
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    called = tmp_path / "called"
    ssh = bin_ / "ssh"
    ssh.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > "{called}"\n')
    ssh.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith("OCCUPANCY_")}
    env |= {"PATH": f"{bin_}{os.pathsep}{env['PATH']}"}
    if box is not None:
        env["OCCUPANCY_SERVICE_BOX"] = box

    subprocess.run(
        [str(ROOT / "scripts" / "deploy.sh"), *args], env=env, check=True, capture_output=True
    )

    host, command = called.read_text().splitlines()
    assert host == to
    assert command.split()[-1] == branch


ORIGIN = "https://github.com/rails49/rails49"


def git(where: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *args],
        cwd=where,
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


def test_the_box_builds_both_images_from_one_checkout_at_the_head_of_the_branch(
    tmp_path: Path,
) -> None:
    """The box holds one checkout of the one repository at `~/rails49`, and
    compose runs from its `occupancy/deploy` folder, so the images' build
    contexts, `occupancy`, `classifier`, `detector` and `look`, come from the
    same commit.

    The fake `ssh` saves the program the box runs, which is run here with the
    origin and the settings file pointed at what this machine has."""
    origin = tmp_path / "origin.git"
    seed = tmp_path / "seed"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    (seed / "occupancy" / "deploy").mkdir(parents=True)
    (seed / "occupancy" / "deploy" / "compose.yaml").write_text("")
    (seed / "detector").mkdir()
    (seed / "detector" / "file").write_text("before\n")
    git(seed, "init", "-q", "-b", "main")
    git(seed, "add", ".")
    git(seed, "commit", "-q", "-m", "before")
    git(seed, "push", "-q", str(origin), "main")
    home = tmp_path / "home"
    home.mkdir()
    git(home, "clone", "-q", str(origin), "rails49")
    (seed / "detector" / "file").write_text("after\n")
    git(seed, "commit", "-q", "-am", "after")
    git(seed, "push", "-q", str(origin), "main")
    head = git(seed, "rev-parse", "HEAD")

    bin_ = tmp_path / "bin"
    bin_.mkdir()
    saved = tmp_path / "remote.sh"
    called = tmp_path / "called"
    (bin_ / "ssh").write_text(f'#!/bin/sh\ncat > "{saved}"\n')
    (bin_ / "docker").write_text(
        "#!/bin/sh\n"
        f'printf "%s\\n%s\\n%s\\n" "$(pwd -P)" "$OCCUPANCY_SERVICE_COMMIT" "$*" > "{called}"\n'
    )
    for tool in ("ssh", "docker"):
        (bin_ / tool).chmod(0o755)
    settings = tmp_path / "occupancy.env"
    settings.write_text("")
    env = {k: v for k, v in os.environ.items() if not k.startswith("OCCUPANCY_")}
    env |= {"HOME": str(home), "PATH": f"{bin_}{os.pathsep}{env['PATH']}"}
    subprocess.run(
        [str(ROOT / "scripts" / "deploy.sh")],
        env=env,
        check=True,
        capture_output=True,
    )
    program = saved.read_text()
    assert program.count(ORIGIN) == 1 and program.count(str(OCCUPANCY_ENV)) == 3
    saved.write_text(
        program.replace(ORIGIN, str(origin)).replace(str(OCCUPANCY_ENV), str(settings))
    )

    ran = subprocess.run(["bash", str(saved), "main"], env=env, capture_output=True, text=True)

    assert ran.returncode == 0, ran.stderr
    where, commit, args = called.read_text().splitlines()
    assert Path(where) == (home / "rails49" / "occupancy" / "deploy").resolve()
    assert commit == head
    assert (home / "rails49" / "detector" / "file").read_text() == "after\n"
    assert "up -d --build" in args
