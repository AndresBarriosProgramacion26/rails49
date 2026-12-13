"""The built page, inside the image that will serve it.

Everything else about the UI reads the sources. This runs them: the image is
built the way a box builds it, the server in it is started, and the page is
fetched over HTTP the way a browser fetches it.

The reason is `rails49/installation`#15. Its page was rendered by a script the
suite read and reasoned about, and it ran green everywhere except the one
place it ran for real — a regex GNU awk accepts and the busybox awk in
`nginx:alpine` rejects took the page down on the first box it reached. A suite
that reads the files cannot tell two programs of the same name apart.

Here the programs are node and nginx, and neither is on the box: the node that
builds the page exists for the length of a build and the nginx that serves it
is the image (`deploy/ui.Dockerfile`). So the only honest place to check that
the page is built and served is inside it, and this is the check that goes
there. It is also where the page's TypeScript is type-checked at all, the
build running `tsc --noEmit` before `vite`.

**This is not part of the gate.** It carries the `docker` marker, which
`scripts/check.sh` does not collect, and the workflow runs it in a job of its
own that the pull request requires (#54, #56). Where it runs, a missing daemon
is a **failure**: the check that proves the page is built and served cannot be
allowed to disappear from a required gate without turning it red, which is
what it did in every run recorded before that split. Run by hand on a machine
with no daemon it still skips and says why, because a laptop without Docker
cannot be made to run this by going red.
"""

import http.client
import json
import os
import re
import shutil
import subprocess
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import cast

import pytest

from tests.ui.paths import ROOT

pytestmark = pytest.mark.docker

DOCKERFILE = "deploy/ui.Dockerfile"

#: Long enough for a cold build: both base images may have to be pulled and
#: the node stage installs from the lock file.
BUILD_SECONDS = 900

#: How long nginx gets to answer once its container is running.
START_SECONDS = 30

#: Where the commit is written on the image itself, which is the place
#: ADR-0005 d.4 asks for so that the name is not the only copy of it.
REVISION = "org.opencontainers.image.revision"


def no_daemon() -> str | None:
    """Why this cannot run here, or `None` if it can."""
    if shutil.which("docker") is None:
        return "no docker on the path"
    answered = subprocess.run(
        ["docker", "info", "--format", "{{.ServerVersion}}"],
        capture_output=True,
        text=True,
        check=False,
    )
    if answered.returncode != 0:
        return "no docker daemon answering"
    return None


def docker(*argument: str, seconds: int = 60, env: dict[str, str] | None = None) -> str:
    """One `docker` command, carrying what it said if it failed.

    `env` means what it means on the compose check's `compose()`, and is here
    for the same caller: `None` inherits this process's environment, which is
    what every command in this file and in the mirror-serves check runs in, and
    a dict is the environment the command is started in instead. The compose
    check passes its `environment()`, because the list it drops is what *every*
    command it runs is supposed to be without and not only the `docker compose`
    ones (#113).
    """
    done = subprocess.run(
        ["docker", *argument],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=seconds,
        check=False,
    )
    assert done.returncode == 0, f"docker {argument[0]} failed:\n{done.stderr}"
    return done.stdout.strip()


def served(port: int, path: str) -> tuple[int, str]:
    """One request to the running container, as a browser would make it."""
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request("GET", path)
        answer = connection.getresponse()
        return answer.status, answer.read().decode()
    finally:
        connection.close()


def published(container: str) -> int:
    """The host port the daemon put in front of the container's 80."""
    mapping = docker("port", container, "80")
    match = re.search(r":(\d+)\s*$", mapping.splitlines()[0])
    assert match is not None, f"no host port in {mapping!r}"
    return int(match.group(1))


def wait_until_answering(port: int) -> None:
    """A container that never answers fails here, with what the last attempt
    got, rather than in whichever assertion happened to run first."""
    deadline = time.monotonic() + START_SECONDS
    last = "nothing"
    while time.monotonic() < deadline:
        try:
            status, _ = served(port, "/")
        except OSError as refused:  # not listening yet
            last = str(refused)
        else:
            if status == 200:
                return
            last = f"status {status}"
        time.sleep(0.2)
    raise AssertionError(f"the page never answered: {last}")


@dataclass(frozen=True)
class Serving:
    """The image, built and answering: what every assertion below is about."""

    #: What the build was tagged, so a claim about the artefact itself — what
    #: it carries rather than what it serves — is asked of the image.
    tag: str
    #: The host port the daemon put in front of the container's 80.
    port: int


@pytest.fixture(scope="module")
def serving() -> Iterator[Serving]:
    """The image built, run, and answering: the image, and the port to ask it
    on.

    One build and one container for the whole module. The build is the
    expensive part of this check and it is the same artefact every assertion
    below is about.
    """
    why = no_daemon()
    if why is not None:
        # Where this is required — the workflow's docker job — the daemon is
        # part of what was promised, so its absence is the check failing and
        # not the check excusing itself (#54).
        if os.environ.get("CI"):
            pytest.fail(f"this job requires a Docker daemon: {why}")
        pytest.skip(f"the page cannot be served here: {why}")

    tag = f"dccex-ui:check-{uuid.uuid4().hex[:8]}"
    docker(
        "build",
        *("-f", DOCKERFILE, "--build-context", "look=../look", "-t", tag, "."),
        seconds=BUILD_SECONDS,
    )
    container = ""
    try:
        container = docker("run", "-d", "-p", "127.0.0.1:0:80", tag)
        port = published(container)
        wait_until_answering(port)
        yield Serving(tag=tag, port=port)
    finally:
        if container:
            subprocess.run(
                ["docker", "rm", "-f", container], capture_output=True, check=False
            )
        subprocess.run(
            ["docker", "image", "rm", "-f", tag], capture_output=True, check=False
        )


def carried(image: str) -> dict[str, str]:
    """Every label on the built image, as `docker inspect` gives them.

    The whole map rather than one value: a label that is not there and a label
    that is empty are the same string through `{{index .Config.Labels …}}`,
    and the difference between them is the claim below.
    """
    return cast(
        dict[str, str],
        json.loads(docker("inspect", "--format", "{{json .Config.Labels}}", image)),
    )


def named(page: str, pattern: str) -> str:
    """The path of one built file the served page names."""
    match = re.search(pattern, page)
    assert match is not None, f"the page names no {pattern}"
    return match.group(1)


def test_the_image_serves_the_page_it_built(serving: Serving) -> None:
    """A clean clone, no `control` beside it and no node on the machine: a
    browser asking for `/` gets this UI's page."""
    status, page = served(serving.port, "/")
    assert status == 200
    assert "<dccex-app></dccex-app>" in page
    assert "/assets/" in page, "the page names nothing that was built"


def test_the_band_and_the_rail_are_in_what_was_built(serving: Serving) -> None:
    """look's band and rail, in the artefact rather than in the sources.

    A page that compiled and drew neither would pass every other check here.
    """
    _, page = served(serving.port, "/")
    status, module = served(serving.port, named(page, r'src="([^"]*\.js)"'))
    assert status == 200
    for element in ["look-band", "look-rail", "look-power"]:
        assert element in module, f"{element} is not in the built page"


def test_looks_stylesheet_is_served(serving: Serving) -> None:
    """`look.css`, bundled: the chrome's tokens and Shoelace's themes."""
    _, page = served(serving.port, "/")
    status, stylesheet = served(serving.port, named(page, r'href="([^"]*\.css)"'))
    assert status == 200
    for carried in ["--band:", "--sl-color-primary-600:"]:
        assert carried in stylesheet, f"{carried} is not in what is served"


def test_a_glyph_is_served_from_the_pages_own_origin(serving: Serving) -> None:
    """Shoelace fetches its glyphs from `/shoelace` on the page's origin
    (`ui/src/main.ts`), and nginx serves what the build copied there. A glyph
    that is not there is a 404, not the page."""
    status, glyph = served(serving.port, "/shoelace/assets/icons/power.svg")
    assert status == 200
    assert glyph.lstrip().startswith("<svg"), "the glyph is not an SVG"
    status, _ = served(serving.port, "/shoelace/assets/icons/no-such-glyph.svg")
    assert status == 404


def test_a_path_the_page_owns_is_the_page(serving: Serving) -> None:
    """One page and one document. Everything on the origin that is not the
    face's prefix is the page's (ADR-0004 d.2), so a reload on a path the page
    put in the bar is the page again rather than a 404 from under it."""
    status, page = served(serving.port, "/anything")
    assert status == 200
    assert "<dccex-app></dccex-app>" in page


def test_a_build_given_no_commit_claims_none(serving: Serving) -> None:
    """The clean clone's build: `docker build` with nothing passed, which is
    what `up --build` does where `DCCEX_COMMIT` is unset.

    The label is there and it is empty. An image nobody named a commit for
    says so in the place ADR-0005 d.4 asks the commit to be said, and it says
    nothing else: a `dev`, an `unknown` or a `local` there would read like a
    commit reference and be none, where an empty revision cannot be read as
    anything but nobody having named one (#57). `dev` is still said — in the
    name, where it is true, and `tests/ui/test_compose_serves.py` is what
    holds it.
    """
    on_it = carried(serving.tag)
    assert REVISION in on_it, f"the image carries no revision at all: {on_it}"
    assert on_it[REVISION] == "", (
        f"a build that was given no commit claims {on_it[REVISION]!r} as the one"
        " it was built from"
    )
