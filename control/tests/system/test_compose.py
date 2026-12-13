"""What `deploy/compose.yaml` has to say, and what it may not (ADR-0059,
decision 5).

An app comes up alone: started by nothing, waiting for whatever it reads
rather than being ordered after it, and the two process suites beside this
one hold each of them to that against a real broker. The file that starts
them can undo it in one line — a `depends_on` puts the order back into the
deployment, and an app then waits on a store's container being up rather than
on the store answering, which is not the same thing and is not what any of
them was written to survive.

So the file is read here and seven rules are asserted on what it says: one
service per app, no app run twice, nothing ordered, no service naming a
railroad, no service claiming a device, the two bindings of the layout
interface sharing no profile, and the deploy asking only for profiles the
file declares. The device rule is what
makes one file both boxes': `docker compose up` on a machine with no steel
under it starts nothing that reaches for a cable, because nothing here reaches
for one at all. The services that did were translators, and no translator is
this repository's — each lives in a repository of its own, as the one that
spoke to the command station does in
[`rails49/dccex`](https://github.com/rails49/rails49/tree/main/dccex) (#587, #595).

Three more hold the images: every built service is named by the commit, every
build is told the commit, and nothing is mounted from the clone but
configuration (#1216).

One more holds the saved copy of the placements: the dispatcher, the
scheduler and the layout interface mount the `saved` volume and pass its path
as `--saved`, and nothing else mounts it (#1586).
"""

import re
from itertools import pairwise
from pathlib import Path
from typing import Any, cast

import yaml

from tests.system.test_app_boundaries import APPS

ROOT = Path(__file__).resolve().parents[2]

COMPOSE = ROOT / "deploy/compose.yaml"

ASKS = ("scripts/deploy.sh", "docs/DEPLOY.md")
"""The files that ask compose for profiles by name: the deploy and the page
that gives the same sequence to anyone running it by hand."""

DEPLOY = ASKS[0]
"""The ask a box actually runs, and so the one held to starting a binding."""

PROFILE = re.compile(r"--profile[\s=]+([A-Za-z0-9][A-Za-z0-9_.-]*)")
"""How either file asks for one: `--profile <name>` or `--profile=<name>`, the
name read as compose reads it, so punctuation after it in prose is not part of
it."""

MODULE = "tc49."
"""What a service's command says to run one of ours: `python -m tc49.<app>`,
the command line each app's `__main__` parses."""

FACE = ("tc49", "serve")
"""The one app started by name rather than by module: the store's face is a
subcommand of the `tc49` script, which is what a wheel installs (ADR-0014)."""

RAILROAD = "--railroad"
"""The flag that named a railroad on every app's command line until #731,
filled from `TC49_RAILROAD` in a box's env file. Which railroad a box comes up
on is the store's record now (ADR-0072, decision 5), and nothing here may
name one."""

SOFTWARE = "layout"
"""The profile every box asks for: the software of a running railroad, which
is the same on a box wired to a command station and on one standing in for
it. A binding of the layout interface in this profile is a binding on both
boxes, which is what the rule below refuses."""


def services() -> dict[str, dict[str, Any]]:
    """The file's services, by name."""
    document = cast(dict[str, Any], yaml.safe_load(COMPOSE.read_text()))
    found = cast(dict[str, dict[str, Any]], document["services"])
    assert found, "no services in deploy/compose.yaml"
    return found


def words(service: dict[str, Any]) -> list[str]:
    """What a service runs, whichever of the two keys says it. A list rather
    than a string throughout: a shell form would put an app's flags at the
    mercy of a shell that is not there."""
    run: list[str] = []
    for key in ("entrypoint", "command"):
        said = service.get(key)
        if isinstance(said, list):
            run += [str(word) for word in cast(list[Any], said)]
    return run


def app_of(service: dict[str, Any]) -> str | None:
    """The app a service runs, or `None` where it runs something else — a
    stock image, or a `tc49` subcommand that is not an app."""
    run = words(service)
    for before, word in pairwise(run):
        if before == "-m" and word.startswith(MODULE):
            return word[len(MODULE) :]
        if (before, word) == FACE:
            return "store"
    return None


def running() -> dict[str, list[str]]:
    """Which services run which app, by app."""
    found: dict[str, list[str]] = {}
    for name, service in services().items():
        app = app_of(service)
        if app is not None:
            found.setdefault(app, []).append(name)
    return found


def asked_by(name: str) -> set[str]:
    """Every profile a file asks compose for, by name."""
    return set(PROFILE.findall((ROOT / name).read_text()))


def declared() -> set[str]:
    """Every profile some service in the file declares."""
    return {
        str(profile)
        for service in services().values()
        for profile in service.get("profiles", [])
    }


def test_one_service_per_app() -> None:
    """Every app is a container of its own (ADR-0059, decision 5), so every
    app has a service here. The list is `test_app_boundaries`'s, which is
    already held against the tree, so a package that arrives without a way to
    deploy it fails one check and not two."""
    missing = sorted(app for app in APPS if app not in running())
    assert not missing, f"no compose service runs {missing}"


def test_a_service_that_runs_an_app_names_one() -> None:
    """A command line here and a package in `src/tc49/` are one thing said
    twice, and a rename that moves only one of them leaves a service that
    exits on its first start."""
    unknown = sorted(app for app in running() if app not in APPS)
    assert not unknown, f"not an app: {unknown}"


def test_no_app_is_run_by_two_services() -> None:
    """One app, one process (ADR-0059): two services running the same app
    would be two of its client ids on one broker, and two clients sharing one
    id disconnect each other (decision 7)."""
    twice = {app: names for app, names in running().items() if len(names) > 1}
    assert not twice, f"one app run by two services: {twice}"


def test_nothing_depends_on_anything() -> None:
    """The rule the apps are written to: an app is started against nothing
    and waits (ADR-0059, decision 5), so the order compose would impose is
    both unnecessary and untrue — a container that is up is not a store that
    answers."""
    ordered = sorted(
        name for name, service in services().items() if "depends_on" in service
    )
    assert not ordered, (
        f"{ordered} depend on another service; every app waits for what it"
        " reads instead"
    )


def test_no_service_names_a_railroad() -> None:
    """The store records which railroad is loaded and the binding of the
    layout interface starts on it (ADR-0072, decision 5): a service passing
    `--railroad` would start an app on the railroad an env file named rather
    than on the one its rails were built to, and the app refuses the flag
    anyway. Nor is `TC49_RAILROAD` read anywhere in the file."""
    naming = sorted(
        name for name, service in services().items() if RAILROAD in words(service)
    )
    assert not naming, f"{naming} pass {RAILROAD}; the store records the railroad"
    assert "TC49_RAILROAD" not in "".join(
        line
        for line in COMPOSE.read_text().splitlines()
        if not line.lstrip().startswith("#")
    ), "deploy/compose.yaml reads TC49_RAILROAD; nothing names a railroad at deploy time"


def test_nothing_claims_a_device() -> None:
    """A service that claims a device claims one the box it comes up on may
    not have, and nothing here answers for what is wired to a box: the
    services that did were translators and a device mirror, and each of those
    is a repository of its own (#595). Read off the file rather than off a
    name, so a `devices:` written back fails here whatever it is called."""
    loose = sorted(
        name for name, service in services().items() if service.get("devices")
    )
    assert not loose, f"{loose} claim a device; no service here owns hardware"


def test_the_two_bindings_share_no_profile() -> None:
    """`layout` and `simulator` are two bindings of one interface and one role
    writes it (ADR-0035), so each is asked for by a profile of its own and a
    box asks for exactly one of them: `steel` where a command station is
    wired, `sim` where nothing is. Neither may be the profile every box asks
    for either — the layout interface among the software is the layout
    interface on the box standing in for steel, which is the same two writers
    by another route (#604)."""
    found = services()
    bindings = {
        name: list(found[name].get("profiles", [])) for name in ("layout", "simulator")
    }
    loose = {name: said for name, said in bindings.items() if len(said) != 1}
    assert not loose, f"{loose}: a binding is asked for by one profile and no other"
    asked = {name: said[0] for name, said in bindings.items()}
    shared = sorted(name for name, profile in asked.items() if profile == SOFTWARE)
    assert not shared, (
        f"{shared} in the `{SOFTWARE}` profile, which every box asks for; a box"
        " with no steel under it would start both bindings"
    )
    assert asked["layout"] != asked["simulator"], (
        f"layout and simulator share the profile `{asked['layout']}`; the box"
        " that asks for it would start both bindings"
    )


def test_the_simulator_takes_its_delays_from_the_env_file() -> None:
    """A box sets how long a simulated move takes in its env file, and one
    that sets nothing runs at 5 s: compose fills each flag from its variable,
    and `5` where the variable is unset or empty (#1229)."""
    run = words(services()["simulator"])
    flags = dict(pairwise(run))

    assert flags.get("--transit") == "${TC49_SIM_TRANSIT_S:-5}"
    assert flags.get("--clear") == "${TC49_SIM_CLEAR_S:-5}"


def test_the_deploy_asks_for_declared_profiles() -> None:
    """A profile no service declares is not an error: compose starts every
    other service and exits 0 (#616). So a renamed or misspelled `steel`
    deploys a railroad with no layout interface under it and reports success,
    which is what the names being read off both files refuses. The profiles
    asked for here and the `profiles:` lists there are one thing said twice,
    and the page is held to it beside the script because somebody running the
    sequence by hand asks with whatever it says."""
    known = declared()
    for name in ASKS:
        unknown = sorted(asked_by(name) - known)
        assert not unknown, (
            f"{name} asks for {unknown}, which no service in deploy/compose.yaml"
            " declares; compose starts the rest and exits 0"
        )
    found = services()
    wanted = asked_by(DEPLOY)
    started = sorted(
        name
        for name in ("layout", "simulator")
        if wanted.intersection(found[name].get("profiles", []))
    )
    assert len(started) == 1, (
        f"{DEPLOY} asks for {sorted(wanted)}, which starts {started}; a box"
        " runs exactly one binding of the layout interface"
    )


def test_a_profile_is_read_as_compose_reads_its_name() -> None:
    """Prose around the flag is not part of the name (#621)."""
    assert PROFILE.findall("passes `--profile sim` instead.") == ["sim"]
    assert PROFILE.findall("--profile=steel") == ["steel"]


IMAGES = {
    "deploy/app.Dockerfile": "ghcr.io/rails49/control:${CONTROL_COMMIT:-dev}",
    "deploy/web.Dockerfile": "ghcr.io/rails49/control-web:${CONTROL_COMMIT:-dev}",
}
"""The two images this stack builds, each named by the commit it was built
from and `dev` where nobody named one (rails49/.github#71 decision 2, #1216).
A box running a release pulls them; a deploy builds them under the commit."""


def test_every_built_service_is_named_by_the_commit() -> None:
    """`image:` beside `build:`, so a release's images and a box's own build
    of the same commit are the same name."""
    built = {name: s for name, s in services().items() if "build" in s}
    assert built, "no service here is built"
    wrong = {
        name: s.get("image")
        for name, s in built.items()
        if s.get("image") != IMAGES.get(s["build"]["dockerfile"])
    }
    assert not wrong, f"named otherwise: {wrong}"


def test_every_build_is_told_the_commit() -> None:
    """The image carries the commit as a label too (dccex ADR-0005 d.4), from
    the variable its name is built from, and empty where none was named."""
    for name, service in services().items():
        if "build" in service:
            assert service["build"].get("args") == {
                "CONTROL_COMMIT": "${CONTROL_COMMIT:-}"
            }, name
    for dockerfile in IMAGES:
        text = (ROOT / dockerfile).read_text()
        assert "ARG CONTROL_COMMIT=\n" in text, dockerfile
        assert "org.opencontainers.image.revision=$CONTROL_COMMIT" in text, dockerfile
        assert (
            "org.opencontainers.image.source=https://github.com/rails49/rails49" in text
        ), dockerfile


def test_no_service_mounts_code_from_the_clone() -> None:
    """The UI is built into `control-web` (rails49/.github#71 decision 6), so
    a box needs no node or pnpm. What a service mounts from the clone is
    configuration, which is a box file."""
    mounts = [
        str(volume)
        for service in services().values()
        for volume in service.get("volumes", [])
    ]
    assert not [m for m in mounts if m.startswith("../")], mounts


TAKE_SAVED = ("dispatcher", "layout", "scheduler")
"""The services that keep the saved copy of the placements on the `saved`
volume (#1586): the two owners of the saved rows and the layout interface,
which reads them. The simulator does not."""


def test_the_apps_that_take_saved_mount_the_saved_volume() -> None:
    """Each of the three mounts `saved` at one path and passes that path as
    `--saved`, so the copy outlives the broker and the box. No other service
    mounts it."""
    mounts = {
        name: [
            str(volume).split(":")[1]
            for volume in service.get("volumes", [])
            if str(volume).split(":")[0] == "saved"
        ]
        for name, service in services().items()
    }
    assert sorted(name for name, at in mounts.items() if at) == list(TAKE_SAVED)
    paths = {name: mounts[name] for name in TAKE_SAVED}
    assert all(len(at) == 1 for at in paths.values()), paths
    assert len({at[0] for at in paths.values()}) == 1, paths
    for name in TAKE_SAVED:
        flags = dict(pairwise(words(services()[name])))
        assert flags.get("--saved") == paths[name][0], name
